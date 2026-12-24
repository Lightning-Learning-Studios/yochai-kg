"""Use the HTTP transport and a simulated Create service. No live credentials."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from starlette.testclient import TestClient

from apikeys import store
from gateway import config, create, server

SKILL, VERSION = str(uuid4()), str(uuid4())
DRAFT = {"id": SKILL, "creatorId": "me", "versionId": VERSION, "title": "Ask", "fullInstructions": "Ask why."}
ARGS = {"skill_id": SKILL, "version_id": VERSION}


@pytest.fixture
def service(monkeypatch):
    calls = []

    async def request(self, method, url, *, headers, json):
        calls.append((method, url, headers, json))
        path = url.removeprefix(create._API)
        assert url.startswith(create._API + "/")
        if path == "/creators/me":
            data = {"id": "me"}
        elif path == "/methods" and method == "GET":
            data = {"methods": [DRAFT, {"creatorId": "other", "title": "Another skill"}]}
        else:
            data = DRAFT
        return httpx.Response(200, json=data, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx.AsyncClient, "request", request)
    return calls


@pytest.fixture
def tools():
    app = FastMCP()
    create.register_create_tools(app)
    return app


def test_http_session_and_key_isolation(monkeypatch, service):
    monkeypatch.setattr(server, "mcp", FastMCP(stateless_http=False, json_response=True))
    monkeypatch.setattr(config, "REQUIRE_API_KEY", True)
    monkeypatch.setattr(config, "API_KEYS", {"static"})
    monkeypatch.setattr(store, "configured", lambda: True)
    monkeypatch.setattr(store, "validate_key", AsyncMock(side_effect=lambda k: {"alice": "1", "bob": "2"}.get(k)))
    monkeypatch.setattr(store, "record_usage_soon", lambda *a, **kw: None)
    with TestClient(server.build_http_app(), base_url="http://localhost:8000") as client:
        headers = {"accept": "application/json, text/event-stream", "x-api-key": "alice"}

        def rpc(method, params, key="alice"):
            return client.post(
                "/mcp",
                headers={**headers, "x-api-key": key},
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )

        init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}
        assert rpc("initialize", init, "").status_code == 401
        headers["mcp-session-id"] = rpc("initialize", init).headers["mcp-session-id"]
        call = {"name": "list_my_skills", "arguments": {}}
        assert rpc("tools/call", call, "bob").status_code == 404
        assert rpc("tools/call", call, "static").status_code == 404
        assert not service
        result = rpc("tools/call", call).json()["result"]
        assert "structuredContent" in result, result
        assert [row["id"] for row in result["structuredContent"]["skills"]] == [SKILL]
        assert "alice" not in json.dumps(result)
        assert len(service) == 2 and all(r[2]["x-api-key"] == "alice" for r in service)
        blocked = rpc("tools/call", {"name": "submit_skill", "arguments": ARGS}).json()["result"]
        assert blocked["isError"] and "Confirmation unavailable" in blocked["content"][0]["text"]
        assert len(service) == 3 and service[-1][0] == "GET"
        headers.pop("mcp-session-id")
        headers["mcp-session-id"] = rpc("initialize", init, "static").headers["mcp-session-id"]
        assert rpc("tools/call", call, "static").json()["result"]["isError"]
        assert len(service) == 3


async def test_public_and_local_servers_have_no_create_tools(tools):
    from gateway import open_server

    names = {t.name for t in await tools.list_tools()}
    assert len(names) == 8
    for app in (open_server.mcp, server.mcp):
        assert names.isdisjoint(t.name for t in await app.list_tools())


@pytest.fixture
def context():
    ctx = SimpleNamespace(
        request_context=SimpleNamespace(request=SimpleNamespace(state=SimpleNamespace(create_key="test"))),
        session=SimpleNamespace(check_client_capability=lambda _: True),
        elicit=AsyncMock(),
    )
    return ctx


async def test_versioned_routes(tools, context, service):
    content = {"title": "Ask", "outcome": "Learn", "audience": "Class", "steps": ["Read", "Ask"]}
    rid = str(uuid4())

    async def call(name, **args):
        return await tools._tool_manager.call_tool(name, args, context=context)

    await call("create_skill", content=content, request_id=rid)
    assert service[-1][2]["Idempotency-Key"] == rid
    assert service[-1][3]["steps"] == ["Read", "Ask"]
    await call("update_skill", skill_id=SKILL, expected_version_id=VERSION, content=content)
    assert service[-1][1].endswith(f"/methods/{SKILL}/versions")
    assert service[-1][3]["expectedVersionId"] == VERSION
    assert "attachments" not in service[-1][3]
    await call("run_skill", **ARGS)
    assert service[-1][1].endswith(f"/methods/{SKILL}/runs")
    assert service[-1][3] == {"versionId": VERSION}
    await call("get_run_status", run_id=rid)
    assert service[-1][1].endswith(f"/method-runs/{rid}")
    await call("get_submission_status", skill_id=SKILL)
    assert service[-1][0] == "GET" and service[-1][1].endswith("/submissions")


@pytest.mark.parametrize("action,approve", [("accept", True), ("accept", False), ("decline", False), ("cancel", False)])
async def test_submission_requires_confirmation(tools, context, service, action, approve):
    context.elicit.return_value = SimpleNamespace(action=action, data=create.Confirmation(approve=approve))
    submit = tools._tool_manager.call_tool("submit_skill", ARGS, context=context)
    if approve:
        await submit
        assert service[-1][1].endswith(f"/methods/{SKILL}/submissions")
        assert service[-1][3] == {"versionId": VERSION}
    else:
        with pytest.raises(ToolError, match="cancelled"):
            await submit
        assert all(r[0] == "GET" for r in service)
    assert VERSION in context.elicit.call_args.args[0]


async def test_stale_and_unconfirmed_submission(tools, context, service):
    context.elicit.side_effect = TimeoutError()
    with pytest.raises(ToolError, match="current skill"):
        await tools._tool_manager.call_tool("submit_skill", {**ARGS, "version_id": str(uuid4())}, context=context)
    context.elicit.assert_not_called()
    with pytest.raises(ToolError, match="Confirmation unavailable"):
        await tools._tool_manager.call_tool("submit_skill", ARGS, context=context)
    assert all(r[0] == "GET" for r in service)


@pytest.mark.parametrize("status", [307, 401, 403, 409, 422, 500])
async def test_no_error_body_or_redirect(monkeypatch, context, status):
    request = AsyncMock(
        return_value=httpx.Response(
            status,
            text="private",
            headers={"location": "https://example.org"},
            request=httpx.Request("GET", create._API),
        )
    )
    monkeypatch.setattr(httpx.AsyncClient, "request", request)
    with pytest.raises(ToolError) as error:
        await create._api(context, "/methods")
    assert "private" not in str(error.value)
    request.assert_awaited_once()


async def test_mcp_confirmation_round_trip(monkeypatch, tools):
    from mcp.shared.memory import create_connected_server_and_client_session
    from mcp.types import ElicitResult

    api = AsyncMock(side_effect=[DRAFT, {"status": "in-review"}])
    monkeypatch.setattr(create, "_api", api)

    async def confirm(ctx, params):
        assert VERSION in params.message
        assert params.requestedSchema["properties"]["approve"]["type"] == "boolean"
        return ElicitResult(action="accept", content={"approve": True})

    async with create_connected_server_and_client_session(tools, elicitation_callback=confirm) as client:
        response = await client.call_tool("submit_skill", ARGS)
    assert not response.isError
    assert response.structuredContent == {"status": "in-review"}
    assert api.call_args.args[1:] == (f"/methods/{SKILL}/submissions", {"versionId": VERSION})
