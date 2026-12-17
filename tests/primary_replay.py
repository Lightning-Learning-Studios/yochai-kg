"""Loopback load fixture. Supply saved SearchPassagesResult JSON files in /fixture."""

from pathlib import Path

from gateway import open_server, open_tools
from gateway.models import SearchPassagesResult

responses = {}
for path in Path("/fixture").glob("*.json"):
    result = SearchPassagesResult.model_validate_json(path.read_bytes())
    responses[result.query] = result
if len(responses) != 100:
    raise ValueError("Expected 100 distinct first responses")


async def replay(query, scope, limit):
    if scope or limit != 6:
        raise ValueError("Only unscoped six-result queries are recorded")
    return responses[query]


open_tools._search_once = replay
app = open_server.get_app()
