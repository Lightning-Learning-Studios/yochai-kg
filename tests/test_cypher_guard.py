"""run_cypher checks: text filter, wrapper and plan walker, with a fake driver."""
import asyncio

import pytest
from neo4j import Query

from gateway import config, neo4j_client, tools
from gateway import cypher_guard as guard


# --- fake driver ---------------------------------------------------------------
def op(name, details="", *children):
    return {"operatorType": f"{name}@neo4j", "args": {"Details": details},
            "identifiers": [], "children": list(children)}


READ_PLAN = op("ProduceResults", "x", op("Limit", "$__gateway_cap",
               op("Projection", "t.title AS x", op("NodeByLabelScan", "t:Text"))))


class FakeSummary:
    def __init__(self, query_type, plan):
        self.query_type = query_type
        self.plan = plan


class FakeRecord:
    def __init__(self, row):
        self._row = row

    def data(self):
        return dict(self._row)


class FakeResult:
    def __init__(self, rows, summary, columns):
        self._rows = rows
        self._summary = summary
        self._columns = columns
        self.consumed = 0

    def keys(self):
        return list(self._columns)

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for r in self._rows:
            self.consumed += 1
            yield FakeRecord(r)

    async def data(self):
        return [dict(r) for r in self._rows]

    async def consume(self):
        return self._summary


class FakeSession:
    def __init__(self, drv, mode, fetch_size):
        self._drv = drv
        self._mode = mode
        self._fetch_size = fetch_size

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def begin_transaction(self, *, timeout):
        self._drv.started += 1
        self._timeout = timeout
        return self

    async def rollback(self):
        self._drv.rolled_back += 1

    async def run(self, cypher, params=None, **kw):
        if isinstance(cypher, Query):
            assert not hasattr(self, "_timeout")  # auto-commit session
            self._timeout = cypher.timeout
            cypher = cypher.text
        assert isinstance(cypher, str)
        d = self._drv
        d.calls.append({"cypher": cypher, "params": dict(params or {}), "mode": self._mode,
                        "timeout": self._timeout, "kwargs": kw,
                        "fetch_size": self._fetch_size})
        if d.delay:
            await asyncio.sleep(d.delay)
        if d.errors:
            err = d.errors.pop(0)
            if err is not None:
                raise err
        explain = cypher.startswith("EXPLAIN ")
        rows = [] if explain else d.rows
        d.result = FakeResult(rows, FakeSummary(d.query_type, d.plan), d.columns)
        return d.result


class FakeDriver:
    def __init__(self):
        self.rows = [{"i": i} for i in range(1000)]
        self.query_type = "r"
        self.plan = READ_PLAN
        self.columns = ["i"]
        self.started = self.rolled_back = 0
        self.calls = []
        self.result = None
        self.delay = 0.0
        self.errors = []  # raised in order by run(); None means "no error this call"

    def session(self, database=None, default_access_mode=None, fetch_size=None):
        return FakeSession(self, default_access_mode, fetch_size)


@pytest.fixture
def drv(monkeypatch):
    fake = FakeDriver()

    async def _get_driver():
        return fake

    monkeypatch.setattr(neo4j_client, "get_driver", _get_driver)
    return fake


def run(coro):
    return asyncio.run(coro)


# --- clean() ---------------------------------------------------------------------
def test_clean_removes_comments_and_strings():
    q = "MATCH (n) // set this\nWHERE n.x = 'delete' /* create */ RETURN `n`"
    assert guard.clean(q) == "MATCH (n)  \nWHERE n.x = ''   RETURN n"


def test_clean_handles_escaped_quotes():
    assert guard.clean(r"RETURN 'it\'s set' AS x") == "RETURN '' AS x"


@pytest.mark.parametrize("q", ["RETURN 'open", "RETURN 1 /* open", "RETURN `open"])
def test_clean_refuses_unterminated(q):
    with pytest.raises(guard.QueryRefused):
        guard.clean(q)


# --- check_text() -----------------------------------------------------------------
@pytest.mark.parametrize("q", [
    "MATCH (t:Text) RETURN t.title",
    "MATCH (t:Text) WHERE t.title <> 'delete set call create merge load show use' RETURN t.title",
    "MATCH (t:Text) WHERE t.note CONTAINS \"call apoc.x\" RETURN t",
    "MATCH (n) RETURN n.set AS s, n.use AS u, n.show AS w",
    "MATCH (t:Text) RETURN t.title LIMIT 3 // first three",
    "CALL db.index.fulltext.queryNodes('canonical_fulltext', 'x') YIELD node RETURN node",
    "CALL db.index.vector.queryNodes('i', 5, $v) YIELD node RETURN node",
    "MATCH (t:Text) CALL { WITH t RETURN t.title AS x } RETURN x",
    "MATCH (t:Text) CALL (t) { RETURN t.title AS x } RETURN x",
    "MATCH (s:SemanticUnit) RETURN vector.similarity.cosine(s.embedding, $v) AS c",
    "RETURN date.truncate('month', date()) AS d, toLower('X') AS l",
    "MATCH (n) WHERE n.name STARTS WITH 'a' RETURN n ORDER BY n.name",
])
def test_honest_queries_pass_text_check(q):
    guard.check_text(q)


@pytest.mark.parametrize("q", [
    "MATCH (n) DETACH DELETE n",
    "CREATE (n:X) RETURN n",
    "MATCH (n) SET n.x = 1 RETURN n",
    "INSERT (:X) RETURN 1",
    "LOAD CSV FROM 'http://example.invalid/' AS r RETURN r",
    "LOAD/**/CSV FROM 'http://example.invalid/' AS r RETURN r",
    "SHOW SETTINGS YIELD name",
    "SHOW TRANSACTIONS YIELD transactionId",
    "TERMINATE TRANSACTIONS 'x'",
    "USE system RETURN 1",
    "EXPLAIN MATCH (n) RETURN n",
    "PROFILE MATCH (n) RETURN n",
    "CYPHER runtime=slotted MATCH (n) RETURN n",
    "CALL dbms.components() YIELD name RETURN name",
    "CALL `db`.`labels`() YIELD label RETURN label",
    "RETURN apoc.text.join(['a'], ',')",
    "RETURN apoc/**/.text.join(['a'], ',')",
    "RETURN apoc//c\n.text.join(['a'], ',')",
    "RETURN `apoc`.text.join(['a'], ',')",
    "RETURN gds.version()",
    "RETURN custom.fn(1)",
    "RETURN \\u0061poc.text.join(['a'], ',')",
    "RETURN 1; RETURN 2",
    "RETURN 1 } MATCH (n) RETURN n",
    "RETURN $__gateway_cap",
])
def test_refused_by_text_check(q):
    with pytest.raises(guard.QueryRefused):
        guard.check_text(q)


def test_long_query_refused():
    with pytest.raises(guard.QueryRefused):
        guard.check_text("RETURN 1 AS x" + " " * guard.MAX_QUERY_CHARS)


def test_reserved_param_name_refused():
    with pytest.raises(guard.QueryRefused):
        guard.check_params({"__gateway_cap": 10**9})


def test_params_are_not_text_checked():
    # Parameter values are data. The plan check covers any function that could use them.
    assert guard.check_params({"q": "MATCH (n) DETACH DELETE n"}) == {"q": "MATCH (n) DETACH DELETE n"}


# --- wrap() -----------------------------------------------------------------------
def test_wrap_puts_cap_on_the_server_and_ends_line_comments():
    w = guard.wrap("MATCH (t:Text) RETURN t.title AS x LIMIT 3 // note")
    assert w.startswith("CALL () {\n")
    assert "// note\n}" in w
    assert w.endswith(f"RETURN *\nLIMIT ${guard.CAP_PARAM}")


# --- plan_violations() ------------------------------------------------------------
def test_read_plan_is_allowed():
    assert guard.plan_violations("r", READ_PLAN) == []


@pytest.mark.parametrize("qt", ["rw", "w", "s", None])
def test_non_read_query_type_refused(qt):
    assert guard.plan_violations(qt, READ_PLAN)


def test_missing_plan_refused():
    assert guard.plan_violations("r", None)


def test_allowed_procedure_passes():
    plan = op("ProduceResults", "", op("ProcedureCall",
              "db.index.fulltext.queryNodes($autostring_0, $autostring_1) :: (node :: NODE)"))
    assert guard.plan_violations("r", plan) == []


@pytest.mark.parametrize("details", [
    "dbms.listConfig() :: (name :: STRING)",
    "db.labels() :: (label :: STRING)",
    "apoc.load.json($autostring_0) :: (value :: MAP)",
    "",
])
def test_other_procedures_refused(details):
    plan = op("ProduceResults", "", op("ProcedureCall", details))
    assert guard.plan_violations("r", plan)


@pytest.mark.parametrize("details", [
    "apoc.text.join($autolist_0, $autostring_1) AS r",
    "apoc.cypher.runFirstColumnSingle($q, {}) AS r",
    "gds.version() AS v",
    "custom.anything($x) AS v",
])
def test_plugin_functions_refused_deep_in_plan(details):
    plan = op("ProduceResults", "r", op("Limit", "", op("Filter", "", op("Projection", details))))
    assert guard.plan_violations("r", plan)


def test_builtin_namespaced_function_allowed():
    plan = op("ProduceResults", "", op("Projection", "vector.similarity.cosine($a, $b) AS s"))
    assert guard.plan_violations("r", plan) == []


@pytest.mark.parametrize("name", ["LoadCSV", "ShowTransactions", "TerminateTransactions",
                                  "ShowSettings", "Create", "SomethingNew"])
def test_operators_outside_allow_list_refused(name):
    plan = op("ProduceResults", "", op(name, ""))
    assert guard.plan_violations("r", plan)


# --- run_cypher() end to end with the fake driver -----------------------------------
def test_explain_first_then_run_both_in_read_mode(drv):
    out = run(tools.run_cypher("MATCH (t:Text) RETURN t.title AS x", limit=5))
    assert [c["cypher"].startswith("EXPLAIN ") for c in drv.calls] == [True, False]
    assert {c["mode"] for c in drv.calls} == {"READ"}
    assert {c["timeout"] for c in drv.calls} == {config.NEO4J_QUERY_TIMEOUT_SECONDS}
    assert all(c["kwargs"] == {} for c in drv.calls)  # no timeout= sent as a query parameter
    assert drv.calls[1]["cypher"] == guard.wrap("MATCH (t:Text) RETURN t.title AS x")
    assert drv.started == drv.rolled_back == 2  # plan and early return at the row cap
    assert drv.calls[1]["fetch_size"] == 1
    assert drv.calls[1]["params"][guard.CAP_PARAM] == 6
    assert out["row_count"] == 5 and out["truncated"] is True
    assert drv.result.consumed <= 6
    assert set(out) == {"row_count", "rows", "truncated", "note"}


def test_cap_never_exceeds_max_limit(drv):
    out = run(tools.run_cypher("MATCH (n) RETURN n", limit=10**6))
    assert out["row_count"] == config.MAX_LIMIT
    assert drv.calls[1]["params"][guard.CAP_PARAM] == config.MAX_LIMIT + 1


def test_plan_refusal_stops_before_execution(drv):
    drv.plan = op("ProduceResults", "r", op("Projection", "apoc.text.join($a, $b) AS r"))
    out = run(tools.run_cypher("RETURN 1 AS r"))
    assert out == {"error": guard.GENERIC_REFUSAL}
    assert len(drv.calls) == 1 and drv.calls[0]["cypher"].startswith("EXPLAIN ")


def test_write_query_type_stops_before_execution(drv):
    drv.query_type = "rw"
    out = run(tools.run_cypher("RETURN 1 AS r"))
    assert "error" in out and len(drv.calls) == 1


def test_text_refusal_sends_nothing(drv):
    out = run(tools.run_cypher("SHOW SETTINGS YIELD name"))
    assert "error" in out and drv.calls == []


def test_honest_query_with_keywords_in_strings_runs(drv):
    drv.rows = [{"x": "a"}]
    out = run(tools.run_cypher("MATCH (t:Text) WHERE t.title <> 'set delete call' RETURN t.title AS x"))
    assert out["row_count"] == 1 and len(drv.calls) == 2


def test_trailing_comment_and_semicolon(drv):
    drv.rows = [{"x": 1}]
    out = run(tools.run_cypher("MATCH (t:Text) RETURN 1 AS x LIMIT 3 // three ;;"))
    assert "error" not in out
    assert drv.calls[1]["cypher"].count("LIMIT") == 2  # caller's own, plus the server-side cap


def test_response_size_is_capped(drv):
    drv.rows = [{"blob": "x" * 100_000} for _ in range(10)]
    out = run(tools.run_cypher("MATCH (n) RETURN n.blob AS blob", limit=10))
    assert out["row_count"] == 2 and out["truncated"] is True


def test_single_oversized_row_is_an_error(drv):
    drv.rows = [{"blob": "x" * (tools.MAX_RESPONSE_BYTES + 10)}]
    out = run(tools.run_cypher("MATCH (n) RETURN n.blob AS blob"))
    assert "larger than" in out["error"]


def test_empty_query(drv):
    assert "error" in run(tools.run_cypher("  ;  "))


@pytest.mark.parametrize("query", [
    "MATCH (n:Text) SET n.title = $title RETURN n",
    "CREATE (n:Text) RETURN n",
    "MATCH (n:Text) DELETE n",
    "SHOW DATABASES",
    "CALL db.labels() YIELD label RETURN label",
])
async def test_curated_operations_refused_before_opening_a_transaction(drv, query):
    with pytest.raises(ValueError):
        await neo4j_client.read(query)
    with pytest.raises(ValueError):
        await neo4j_client.read_with_vector(query, [0.1])
    with pytest.raises(ValueError):
        await neo4j_client.public_read(query)
    assert drv.started == 0 and not drv.calls


async def test_curated_reads_keep_parameters_separate_and_always_rollback(drv):
    drv.rows = [{"title": "Torah"}]
    statement = "MATCH (t:Text) WHERE t.title = $title RETURN t.title AS title"
    params = {"title": "create or delete"}
    assert await neo4j_client.read(statement, params) == drv.rows
    assert drv.calls[0]["cypher"] == statement and drv.calls[0]["params"] == params
    await neo4j_client.read_with_vector(
        "CALL db.index.vector.queryNodes('idx', 1, $embedding) YIELD node RETURN node", [0.1])
    assert drv.started == drv.rolled_back == 2


async def test_failed_or_cancelled_read_rolls_back(drv):
    for error in (RuntimeError("read failed"), asyncio.CancelledError()):
        drv.errors = [error]
        with pytest.raises(type(error)):
            await neo4j_client.read("RETURN 1")
    assert drv.started == drv.rolled_back == 2


async def test_public_lookups_and_vector_queries_use_guarded_auto_commit(drv):
    from gateway import open_tools

    drv.rows = [{"title": "Torah"}]
    statement = "MATCH (t:Text) WHERE t.title = $title RETURN t.title AS title"
    params = {"title": "create or delete"}
    assert await open_tools._read(statement, params) == drv.rows
    vector_query = "CALL db.index.vector.queryNodes('idx', $n, $embedding) YIELD node RETURN node"
    assert await open_tools._gated_vector(vector_query, [0.1], {"n": 1}) == drv.rows
    assert drv.started == drv.rolled_back == 0
    assert len(drv.calls) == 2
    assert drv.calls[0]["params"] == params
    assert drv.calls[1]["params"] == {"embedding": [0.1], "n": 1}
    for call in drv.calls:
        assert call["mode"] == "READ"
        assert call["timeout"] == config.NEO4J_QUERY_TIMEOUT_SECONDS
        assert not call["kwargs"]
