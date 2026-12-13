"""run_cypher limits, checked against a fake Neo4j session (no database needed)."""
import asyncio

import pytest

from test_cypher_guard import FakeDriver

from gateway import config, neo4j_client, tools
from gateway import cypher_guard as guard


@pytest.fixture
def driver(monkeypatch):
    fake = FakeDriver()

    async def _get_driver():
        return fake

    monkeypatch.setattr(neo4j_client, "get_driver", _get_driver)
    monkeypatch.setattr(tools, "_SLOTS", None)
    return fake


def runs(driver):
    """The calls that ran a query (the gateway plans each query with EXPLAIN first)."""
    return [c for c in driver.calls if not c["cypher"].startswith("EXPLAIN ")]


def run(coro):
    return asyncio.run(coro)


def test_rows_are_capped_even_when_query_asks_for_more(driver):
    out = run(tools.run_cypher("MATCH (n) RETURN n.i AS i LIMIT 100000", limit=5))
    assert out["row_count"] == 5
    assert len(out["rows"]) == 5
    assert out["truncated"] is True
    # The client stopped reading early instead of pulling every row.
    assert driver.result.consumed <= 6


def test_default_cap_applies_without_limit_argument(driver):
    out = run(tools.run_cypher("MATCH (n) RETURN n"))
    assert out["row_count"] == config.DEFAULT_LIMIT


def test_cap_never_exceeds_max_limit(driver):
    out = run(tools.run_cypher("MATCH (n) RETURN n", limit=10**6))
    assert out["row_count"] == config.MAX_LIMIT


def test_small_result_is_not_truncated(driver):
    driver.rows = [{"i": i} for i in range(3)]
    out = run(tools.run_cypher("MATCH (n) RETURN n", limit=10))
    assert out["row_count"] == 3
    assert out["truncated"] is False
    assert set(out) == {"row_count", "rows", "truncated", "note"}


def test_limit_added_when_query_has_none(driver):
    q = "MATCH (n) RETURN n"
    run(tools.run_cypher(q, limit=7))
    sent = runs(driver)[0]
    # The cap is a server-side parameter on a wrapper around the caller's query.
    assert sent["cypher"] == guard.wrap(q)
    assert sent["cypher"].rstrip().endswith("LIMIT $__gateway_cap")
    assert sent["params"]["__gateway_cap"] == 8  # one extra row tells us the result was cut


def test_word_limit_inside_query_does_not_skip_the_cap(driver):
    run(tools.run_cypher("MATCH (n) WHERE n.note = 'limit' RETURN n", limit=7))
    sent = runs(driver)[0]
    assert sent["cypher"].rstrip().endswith("LIMIT $__gateway_cap")
    assert sent["params"]["__gateway_cap"] == 8


def test_existing_trailing_limit_is_kept(driver):
    run(tools.run_cypher("MATCH (n) RETURN n LIMIT 2", limit=7))
    # The caller's LIMIT stays, and the gateway's cap is added outside it.
    assert runs(driver)[0]["cypher"].count("LIMIT") == 2


def test_query_runs_in_read_mode_with_timeout(driver):
    run(tools.run_cypher("MATCH (n) RETURN n"))
    assert len(driver.calls) == 2  # EXPLAIN, then the run
    for call in driver.calls:
        assert call["mode"] == "READ"
        # The timeout travels inside the query object, so the server enforces it.
        assert call["timeout"] == config.NEO4J_QUERY_TIMEOUT_SECONDS
        assert "timeout" not in call["kwargs"]
        assert "timeout" not in call["params"]


def test_slow_query_times_out(driver, monkeypatch):
    monkeypatch.setattr(config, "NEO4J_QUERY_TIMEOUT_SECONDS", -4.95)  # 0.05 s budget
    driver.delay = 1.0
    out = run(tools.run_cypher("MATCH (n) RETURN n"))
    assert "timed out" in out["error"]


@pytest.mark.parametrize("query", [
    "MATCH (n) DETACH DELETE n",
    "CREATE (n:Text {slug:'x'}) RETURN n",
    "MATCH (n) SET n.x = 1 RETURN n",
    "MERGE (n:Text {slug:'x'}) RETURN n",
    "LOAD CSV FROM 'http://example.com/x.csv' AS r RETURN r",
])
def test_write_clauses_are_rejected_before_any_query(driver, query):
    out = run(tools.run_cypher(query))
    assert "error" in out
    assert driver.calls == []


@pytest.mark.parametrize("query", [
    "CALL dbms.listConfig() YIELD name RETURN name",
    "CALL apoc.help('x') YIELD name RETURN name",
    "CALL `apoc`.`help`('x') YIELD name RETURN name",
    "CALL\n  gds.list() YIELD name RETURN name",
    "RETURN apoc.text.join(['a'], ',') AS s",
    "RETURN apoc.cypher.runFirstColumnSingle('MATCH (n) RETURN 1', {}) AS s",
])
def test_plugin_and_admin_calls_are_rejected(driver, query):
    out = run(tools.run_cypher(query))
    assert "error" in out
    assert driver.calls == []


def test_vector_and_fulltext_calls_are_allowed(driver):
    q = "CALL db.index.fulltext.queryNodes('entity_name_fulltext', 'x') YIELD node RETURN node"
    out = run(tools.run_cypher(q))
    assert "error" not in out


def test_call_subquery_is_allowed(driver):
    out = run(tools.run_cypher("CALL { MATCH (n) RETURN n LIMIT 2 } RETURN n"))
    assert "error" not in out


def test_empty_query_is_an_error(driver):
    assert "error" in run(tools.run_cypher("  ;  "))
