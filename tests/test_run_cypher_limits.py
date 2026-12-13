"""run_cypher limits, checked against a fake Neo4j session (no database needed)."""
import asyncio
import re

import pytest
from neo4j.exceptions import CypherSyntaxError

from gateway import config, neo4j_client, tools


class FakeRecord:
    def __init__(self, i):
        self._i = i

    def data(self):
        return {"i": self._i}


class FakeResult:
    def __init__(self, total):
        self._total = total
        self.consumed = 0

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for i in range(self._total):
            self.consumed += 1
            yield FakeRecord(i)

    async def data(self):
        return [{"i": i} for i in range(self._total)]


class FakeSession:
    def __init__(self, driver):
        self._driver = driver

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def run(self, cypher, params, timeout=None):
        d = self._driver
        d.calls.append({"cypher": cypher, "params": params, "timeout": timeout, "mode": d.mode})
        if d.delay:
            await asyncio.sleep(d.delay)
        limits = re.findall(r"\bLIMIT\s+(\d+)", cypher, re.IGNORECASE)
        if d.strict_limit and len(limits) > 1:
            raise CypherSyntaxError("LIMIT given twice")
        total = d.total_rows
        if d.honour_limit and limits:
            total = min(total, int(limits[-1]))
        d.result = FakeResult(total)
        return d.result


class FakeDriver:
    def __init__(self, total_rows=1000, delay=0.0):
        self.total_rows = total_rows
        self.delay = delay
        self.calls = []
        self.mode = None
        self.result = None
        # Off by default: the server ignores LIMIT, to test the client-side cap.
        self.honour_limit = False
        # When on, two LIMITs in one query fail the way a real parse error does.
        self.strict_limit = False

    def session(self, database=None, default_access_mode=None):
        self.mode = default_access_mode
        return FakeSession(self)


@pytest.fixture
def driver(monkeypatch):
    fake = FakeDriver()

    async def _get_driver():
        return fake

    monkeypatch.setattr(neo4j_client, "get_driver", _get_driver)
    return fake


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
    driver.total_rows = 3
    out = run(tools.run_cypher("MATCH (n) RETURN n", limit=10))
    assert out["row_count"] == 3
    assert out["truncated"] is False
    assert set(out) == {"row_count", "rows", "truncated", "note"}


def test_limit_added_when_query_has_none(driver):
    # One row more than the cap, so truncation can be seen.
    run(tools.run_cypher("MATCH (n) RETURN n", limit=7))
    assert driver.calls[0]["cypher"].rstrip().endswith("LIMIT 8")


def test_word_limit_inside_query_does_not_skip_the_cap(driver):
    run(tools.run_cypher("MATCH (n) WHERE n.note = 'limit' RETURN n", limit=7))
    assert driver.calls[0]["cypher"].rstrip().endswith("LIMIT 8")


def test_existing_trailing_limit_is_kept(driver):
    run(tools.run_cypher("MATCH (n) RETURN n LIMIT 2", limit=7))
    assert driver.calls[0]["cypher"].count("LIMIT") == 1
    assert driver.calls[0]["cypher"].endswith("LIMIT 2")


def test_truncated_when_gateway_adds_the_limit(driver):
    # A server that honours LIMIT, and a query with no LIMIT of its own.
    driver.honour_limit = True
    out = run(tools.run_cypher("MATCH (n) RETURN n", limit=5))
    assert out["row_count"] == 5
    assert out["truncated"] is True


def test_large_trailing_limit_is_lowered_on_the_server(driver):
    driver.honour_limit = True
    out = run(tools.run_cypher("MATCH (n) RETURN n LIMIT 100000", limit=5))
    assert driver.calls[0]["cypher"].endswith("LIMIT 6")
    assert driver.calls[0]["cypher"].count("LIMIT") == 1
    assert out["row_count"] == 5
    assert out["truncated"] is True


def test_query_with_its_own_unseen_limit_still_runs(driver):
    # A LIMIT followed by a comment is not seen as trailing. The added LIMIT then
    # makes a parse error, and the query runs again as written.
    driver.honour_limit = True
    driver.strict_limit = True
    out = run(tools.run_cypher("MATCH (n) RETURN n LIMIT 3 // three rows", limit=7))
    assert "error" not in out
    assert out["row_count"] == 3
    assert out["truncated"] is False
    assert len(driver.calls) == 2
    assert driver.calls[1]["cypher"] == "MATCH (n) RETURN n LIMIT 3 // three rows"


def test_real_syntax_error_is_reported_once(driver):
    driver.strict_limit = True
    out = run(tools.run_cypher("MATCH (n) RETURN n LIMIT 1 LIMIT 2"))
    assert "query failed" in out["error"]
    assert len(driver.calls) == 1


def test_query_runs_in_read_mode_with_timeout(driver):
    run(tools.run_cypher("MATCH (n) RETURN n"))
    assert driver.calls[0]["mode"] == "READ"
    assert driver.calls[0]["timeout"] == config.NEO4J_QUERY_TIMEOUT_SECONDS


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
