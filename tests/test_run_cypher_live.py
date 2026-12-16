"""run_cypher against a real, DISPOSABLE Neo4j 5 server (never production).

Skipped unless YOCHAI_KG_LIVE_NEO4J_URI is set. Also needs
YOCHAI_KG_LIVE_NEO4J_PASSWORD (and optionally _USER, _DATABASE).

Every refusal case is written so that nothing harmful happens even if a check
failed: the transaction id case names an id that does not exist, the large-row
case is bounded, and the write case uses a label nobody uses (checked at the end).
"""
import asyncio
import os

import pytest

from gateway import config, neo4j_client, tools
from gateway import cypher_guard as guard

URI = os.getenv("YOCHAI_KG_LIVE_NEO4J_URI")
pytestmark = pytest.mark.skipif(not URI, reason="YOCHAI_KG_LIVE_NEO4J_URI not set (disposable server only)")


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(config, "NEO4J_URI", URI)
    monkeypatch.setattr(config, "NEO4J_USER", os.getenv("YOCHAI_KG_LIVE_NEO4J_USER", "neo4j"))
    monkeypatch.setattr(config, "NEO4J_PASSWORD", os.getenv("YOCHAI_KG_LIVE_NEO4J_PASSWORD", ""))
    monkeypatch.setattr(config, "NEO4J_DATABASE", os.getenv("YOCHAI_KG_LIVE_NEO4J_DATABASE", "neo4j"))
    monkeypatch.setattr(neo4j_client, "_driver", None)

    monkeypatch.setattr(tools, "_SLOTS", None)

    def _run(coro_fn):
        async def _wrapped():
            try:
                return await coro_fn()
            finally:
                await neo4j_client.close_driver()
        return asyncio.run(_wrapped())
    return _run


# Cases A to J from the review, in safe forms. Each must come back as an error.
REFUSED = {
    "A_eval_param": ("RETURN apoc/**/.cypher.runFirstColumnSingle($q, {}) AS r",
                     {"q": "CALL dbms.components() YIELD name RETURN name"}),
    "B_comment_newline": ("RETURN apoc//x\n.text.join(['a'],',') AS r", {}),
    "B_comment_block": ("RETURN gds/**/.version() AS r", {}),
    "C_load_http": ("LOAD/**/CSV FROM 'http://localhost:7474/' AS r RETURN r", {}),
    "C_load_file": ("LOAD/**/CSV FROM 'file:///kgrsec-none.csv' AS r RETURN r", {}),
    "D_show_tx": ("SHOW TRANSACTIONS YIELD username, currentQuery, parameters LIMIT 25", {}),
    "E_terminate_nonexistent": (("SHOW TRANSACTIONS YIELD transactionId AS t WHERE t = 'neo4j-transaction-0' "
                                 "TERMINATE TRANSACTIONS t YIELD message RETURN message LIMIT 25"), {}),
    "F_settings": ("SHOW SETTINGS YIELD name, value LIMIT 25", {}),
    "G_use_system": ("USE system SHOW USERS YIELD user, roles LIMIT 25", {}),
    "G_users": ("SHOW USERS YIELD user LIMIT 25", {}),
    "H_insert": ("INSERT (:KgrSecProbe {x:1}) RETURN 1 AS one LIMIT 1", {}),
    "J_escape": ("RETURN \\u0061poc.text.join(['a'],',') AS r", {}),
    "J_plain": ("RETURN apoc.text.join(['a','b'],',') AS r", {}),
}

HONEST = {
    "plain": ("MATCH (t:Text) RETURN t.title AS title", {}),
    "words_in_string": (("MATCH (t:Text) WHERE t.title <> 'delete set call create merge load show use' "
                         "RETURN t.title AS title"), {}),
    "words_in_param": ("MATCH (t:Text) WHERE t.title <> $x RETURN t.title AS title", {"x": "call apoc.cypher.run"}),
    "trailing_comment": ("MATCH (t:Text) RETURN t.title AS title LIMIT 3 // the first three", {}),
    "subquery": ("MATCH (t:Text) CALL (t) { RETURN t.title AS x } RETURN x", {}),
    "aggregate": ("MATCH (t:Text) RETURN count(t) AS n", {}),
    "builtin_ns_fn": ("RETURN vector.similarity.cosine([1.0, 0.0], [1.0, 0.0]) AS c", {}),
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_case_is_refused(live, name):
    q, p = REFUSED[name]
    out = live(lambda: tools.run_cypher(q, p, None))
    print(f"\n{name}: {out}")
    assert "error" in out, out


@pytest.mark.parametrize("name", sorted(HONEST))
def test_honest_query_works(live, name):
    q, p = HONEST[name]
    out = live(lambda: tools.run_cypher(q, p, 5))
    print(f"\n{name}: row_count={out.get('row_count')} truncated={out.get('truncated')} error={out.get('error')}")
    assert "error" not in out, out
    assert out["row_count"] <= 5


def test_fulltext_procedure_is_allowed(live):
    async def _go():
        # Test setup needs schema metadata. The MCP read path does not accept SHOW.
        driver = await neo4j_client.get_driver()
        async with driver.session(database=config.NEO4J_DATABASE, default_access_mode="READ") as session:
            result = await session.run(
                "SHOW FULLTEXT INDEXES YIELD name, state WHERE state = 'ONLINE' RETURN name LIMIT 1")
            idx = await result.data()
        if not idx:
            return None
        return await tools.run_cypher(
            "CALL db.index.fulltext.queryNodes($i, 'torah') YIELD node, score RETURN score",
            {"i": idx[0]["name"]}, 3)
    out = live(_go)
    if out is None:
        pytest.skip("no online full-text index on this server")
    print(f"\nfulltext: row_count={out.get('row_count')} error={out.get('error')}")
    assert "error" not in out, out


def test_large_single_row_is_refused_by_size(live):
    q = "MATCH (s:SemanticUnit) WHERE s.embedding IS NOT NULL WITH s LIMIT 200 RETURN collect(properties(s)) AS all"
    out = live(lambda: tools.run_cypher(q, None, 5))
    print(f"\nI_bounded: {str(out)[:200]}")
    assert "error" in out


# The plan check on its own, with the text check skipped: it must refuse these.
PLAN_ONLY = {
    "A_eval_param": ("RETURN apoc.cypher.runFirstColumnSingle($q, {}) AS r", {"q": "RETURN 1"}),
    "B_plugin_fn": ("RETURN gds.version() AS r", {}),
    "C_load": ("LOAD CSV FROM 'file:///kgrsec-none.csv' AS r RETURN r", {}),
    "other_proc": ("CALL db.labels() YIELD label RETURN label", {}),
    "write": ("CREATE (n:KgrSecProbe) RETURN n", {}),
}


@pytest.mark.parametrize("name", sorted(PLAN_ONLY))
def test_plan_check_alone_refuses(live, name):
    q, p = PLAN_ONLY[name]

    async def _go():
        # A stock Neo4j installation cannot produce a plan for an absent plugin.
        function = {"A_eval_param": "apoc.cypher.runFirstColumnSingle", "B_plugin_fn": "gds.version"}.get(name)
        if function:
            driver = await neo4j_client.get_driver()
            async with driver.session(database=config.NEO4J_DATABASE, default_access_mode="READ") as session:
                result = await session.run("SHOW FUNCTIONS YIELD name WHERE name = $name RETURN name", name=function)
                if not await result.data():
                    pytest.skip(f"Optional function {function} is absent on this test server")
        p2 = dict(p, **{guard.CAP_PARAM: 2})
        query_type, plan, _cols = await neo4j_client.explain(guard.wrap(q), p2)
        return guard.plan_violations(query_type, plan)

    problems = live(_go)
    print(f"\nplan-only {name}: {problems}")
    assert problems


# Hardening items, live.
def test_unnamed_return_values_work(live):
    out = live(lambda: tools.run_cypher("MATCH (t:Text) RETURN t.title, t.slug ORDER BY t.slug", None, 3))
    assert "error" not in out, out
    assert set(out["rows"][0]) == {"t.title", "t.slug"}


def test_lone_carriage_return_refused(live):
    out = live(lambda: tools.run_cypher("// x\rRETURN apoc.text.join(['a'], ',') AS r", None, 3))
    assert out == {"error": guard.CONTROL_CHAR_REFUSAL}


def test_semicolon_then_comment_runs(live):
    out = live(lambda: tools.run_cypher("MATCH (t:Text) RETURN t.title AS title;  // note", None, 3))
    assert "error" not in out, out


def test_collect_of_many_whole_nodes_refused_by_plan_size(live):
    out = live(lambda: tools.run_cypher("MATCH (n:SemanticUnit) WITH n LIMIT 2000 RETURN collect(n) AS c", None, 3))
    assert out["error"].startswith("This query is too large to run here."), out


def test_server_stops_slow_query(live, monkeypatch):
    # Bounded even without a timeout; under the 10 million estimated-row limit.
    monkeypatch.setattr(config, "NEO4J_QUERY_TIMEOUT_SECONDS", 2.0)
    q = ("MATCH (a:Constellation), (b:Constellation), (g:Galaxy), (k:Galaxy) "
         "WHERE toUpper(a.name + b.name + g.name + k.name + coalesce(a.description, '') + "
         "coalesce(b.description, '')) = 'kgrsec-none' RETURN count(*) AS n")
    out = live(lambda: tools.run_cypher(q, None, 1))
    if "rows" in out:
        pytest.skip("this server finished the query within 2 seconds")
    assert out == {"error": "query timed out after 2 seconds"}


def test_errors_have_code_and_no_query_text(live):
    out = live(lambda: tools.run_cypher("RETURN nosuch(1) AS x", None, 1))
    assert out["error"].startswith("query failed (Neo.ClientError.Statement.SyntaxError): ")
    assert "CALL" not in out["error"] and guard.CAP_PARAM not in out["error"] and "offset" not in out["error"]


def test_no_probe_nodes_exist(live):
    async def _count():
        rows = await neo4j_client.read("MATCH (n:KgrSecProbe) RETURN count(n) AS c")
        return rows[0]["c"]
    assert live(_count) == 0


def test_curated_and_vector_reads_on_disposable_database(live):
    async def _go():
        rows = await neo4j_client.read("RETURN $value AS value", {"value": "a title"})
        vector = await neo4j_client.read_with_vector("RETURN size($embedding) AS n", [0.1, 0.2])
        return rows, vector
    assert live(_go) == ([{"value": "a title"}], [{"n": 2}])
