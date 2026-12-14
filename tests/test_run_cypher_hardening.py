"""run_cypher hardening: names for unnamed RETURN values, carriage returns, server-side
timeout, concurrency slots, plan size limits, early stop on size, safe errors, trailing
semicolons, and keywords used as names. Uses the fake driver from test_cypher_guard."""
import asyncio

import pytest
from neo4j.exceptions import Neo4jError, ServiceUnavailable
from test_cypher_guard import READ_PLAN, FakeDriver, op

from gateway import config, neo4j_client, tools
from gateway import cypher_guard as guard


@pytest.fixture
def drv(monkeypatch):
    fake = FakeDriver()

    async def _get_driver():
        return fake

    monkeypatch.setattr(neo4j_client, "get_driver", _get_driver)
    monkeypatch.setattr(tools, "_SLOTS", None)
    return fake


def run(coro):
    return asyncio.run(coro)


def neo4j_error(code, message):
    return Neo4jError._hydrate_neo4j(code=code, message=message)


def plan_with(est_root=1.0, *children):
    node = op("ProduceResults", "x", *children)
    node["args"]["EstimatedRows"] = est_root
    return node


def est(name, rows, details="", *children):
    node = op(name, details, *children)
    node["args"]["EstimatedRows"] = float(rows)
    return node


def alias_error(offset):
    return neo4j_error("Neo.ClientError.Statement.SyntaxError",
                       f"Expression in CALL {{ RETURN ... }} must be aliased (use AS) "
                       f"(line 2, column 25 (offset: {offset}))\n\"MATCH (g:Galaxy) RETURN g.name\"\n   ^")


# --- 1: unnamed RETURN values ------------------------------------------------------
def test_add_alias_names_the_value_with_its_own_text():
    w = guard.wrap("MATCH (g:Galaxy) RETURN g.name, g . x ORDER BY g.name")
    pos = w.index("g.name")
    w2 = guard.add_alias(w, pos, ["g.name", "g . x"])
    assert "RETURN g.name AS `g.name`, g . x ORDER BY" in w2
    w3 = guard.add_alias(w2, w2.index("g . x"), ["g.name", "g . x"])
    assert "g . x AS `g . x` ORDER BY" in w3


def test_add_alias_prefers_the_longest_matching_column():
    w = guard.wrap("MATCH (g:Galaxy) RETURN g.name + 1, g.name AS n")
    out = guard.add_alias(w, w.index("g.name + 1"), ["g.name", "g.name + 1"])
    assert "g.name + 1 AS `g.name + 1`," in out


def test_add_alias_escapes_backticks_and_refuses_no_match():
    w = guard.wrap("MATCH (g:Galaxy) RETURN g.`name`")
    assert "AS `g.``name```" in guard.add_alias(w, w.index("g.`name`"), ["g.`name`"])
    assert guard.add_alias(w, w.index("g.`name`"), ["other"]) is None
    assert guard.add_alias(w, 10_000, ["g.`name`"]) is None


def test_alias_error_offset_parsing():
    assert guard.alias_error_offset(alias_error(42).message) == 42
    assert guard.alias_error_offset("Variable `x` not defined (line 1, column 8 (offset: 7))") is None


def test_unnamed_return_value_is_named_and_runs(drv):
    q = "MATCH (g:Galaxy) RETURN g.name"
    wrapped = guard.wrap(q)
    offset = len(neo4j_client.EXPLAIN_PREFIX) + wrapped.index("g.name")
    drv.errors = [alias_error(offset), None, None, None]  # wrapped EXPLAIN, plain EXPLAIN, retry, run
    drv.columns = ["g.name"]
    drv.rows = [{"g.name": "a"}]
    out = run(tools.run_cypher(q))
    assert out["rows"] == [{"g.name": "a"}]
    sent = [c["cypher"] for c in drv.calls]
    assert sent[1] == neo4j_client.EXPLAIN_PREFIX + q  # column names from the plain plan
    assert sent[2] == neo4j_client.EXPLAIN_PREFIX + sent[3]  # the named query is planned before it runs
    assert "RETURN g.name AS `g.name`\n}" in sent[3]


def test_unnamed_value_that_cannot_be_named_gets_help(drv):
    drv.errors = [alias_error(30)]
    drv.columns = ["nothing-matches"]
    out = run(tools.run_cypher("MATCH (g:Galaxy) RETURN g.name"))
    assert out == {"error": guard.ALIAS_HELP}
    assert all(c["cypher"].startswith("EXPLAIN ") for c in drv.calls)


def test_alias_fixing_is_bounded(drv):
    q = "MATCH (g:Galaxy) RETURN g.name"
    off = len(neo4j_client.EXPLAIN_PREFIX) + guard.wrap(q).index("g.name")
    drv.errors = [alias_error(off), None] + [alias_error(off)] * 40
    drv.columns = ["g.name"]
    out = run(tools.run_cypher(q))
    assert out == {"error": guard.ALIAS_HELP}
    assert len(drv.calls) <= guard.MAX_ALIAS_FIXES + 3


# --- A: carriage returns -----------------------------------------------------------
def test_crlf_becomes_lf():
    assert guard.normalize("MATCH (n)\r\nRETURN n") == "MATCH (n)\nRETURN n"


@pytest.mark.parametrize("q", [
    "// x\rRETURN apoc.coll.sum([1,2]) AS s",
    "RETURN 1 AS a // x\r} WITH a CALL { RETURN 2 AS b",
    "RETURN 1 AS a // x\r; RETURN 2 AS b",
    "RETURN 1 AS a\x0b",
    "RETURN 1 AS a\x00",
])
def test_lone_carriage_return_and_control_characters_refused(drv, q):
    out = run(tools.run_cypher(q))
    assert out == {"error": guard.CONTROL_CHAR_REFUSAL}
    assert drv.calls == []


def test_crlf_query_runs(drv):
    drv.rows = [{"x": 1}]
    out = run(tools.run_cypher("MATCH (t:Text) // note\r\nRETURN 1 AS x"))
    assert out["row_count"] == 1
    assert "\r" not in drv.calls[-1]["cypher"]


# --- B: server-side timeout ---------------------------------------------------------
def test_timeout_travels_in_the_query_object_for_explain_and_run(drv):
    run(tools.run_cypher("MATCH (t:Text) RETURN t.title AS x"))
    assert len(drv.calls) == 2
    for c in drv.calls:
        assert c["timeout"] == config.NEO4J_QUERY_TIMEOUT_SECONDS
        assert "timeout" not in c["params"] and c["kwargs"] == {}


def test_curated_read_also_sends_server_timeout(drv):
    drv.rows = [{"a": 1}]
    run(neo4j_client.read("MATCH (t:Text) RETURN t.slug AS a"))
    assert drv.calls[0]["timeout"] == config.NEO4J_QUERY_TIMEOUT_SECONDS
    assert drv.calls[0]["kwargs"] == {}


@pytest.mark.parametrize("code", ["Neo.ClientError.Transaction.TransactionTimedOutClientConfiguration",
                                  "Neo.ClientError.Transaction.TransactionTimedOut"])
def test_server_timeout_error_is_reported_as_timeout(drv, code):
    drv.errors = [None, neo4j_error(code, "The transaction has been terminated.")]
    out = run(tools.run_cypher("MATCH (t:Text) RETURN t.title AS x"))
    assert out == {"error": f"query timed out after {config.NEO4J_QUERY_TIMEOUT_SECONDS:g} seconds"}


# --- C: concurrency ------------------------------------------------------------------
def test_at_most_three_calls_run_at_once_and_the_rest_are_told_to_retry(drv, monkeypatch):
    monkeypatch.setattr(config, "RUN_CYPHER_SLOT_WAIT_SECONDS", 0.2)
    drv.delay = 0.3
    drv.rows = [{"x": 1}]

    async def five():
        return await asyncio.gather(*(tools.run_cypher("MATCH (t:Text) RETURN 1 AS x") for _ in range(5)))

    outs = run(five())
    busy = [o for o in outs if o.get("error") == tools.BUSY_ERROR]
    ok = [o for o in outs if "rows" in o]
    assert len(ok) == config.RUN_CYPHER_MAX_CONCURRENT == 3
    assert len(busy) == 2


def test_slot_is_released_after_errors(drv, monkeypatch):
    monkeypatch.setattr(config, "RUN_CYPHER_SLOT_WAIT_SECONDS", 0.1)
    for _ in range(5):
        drv.errors = [RuntimeError("boom")]
        assert run(tools.run_cypher("RETURN 1 AS x")) == {"error": "query failed (internal error)"}
    drv.errors = []
    drv.rows = [{"x": 1}]
    assert run(tools.run_cypher("RETURN 1 AS x"))["row_count"] == 1


# --- D: plan size limits ---------------------------------------------------------------
LIMITS = (10_000_000, 100_000, 1000)  # estimated, sorted, collected (the defaults)


def test_default_limits():
    assert (config.RUN_CYPHER_MAX_ESTIMATED_ROWS, config.RUN_CYPHER_MAX_SORTED_ROWS,
            config.RUN_CYPHER_MAX_COLLECTED_ROWS) == LIMITS


def test_collect_of_many_nodes_is_refused():
    plan = plan_with(1, est("Limit", 1, "26", est("EagerAggregation", 1, "collect(s) AS c",
                                                  est("Limit", 2000, "2000", est("NodeByLabelScan", 2000, "s:SemanticUnit")))))
    assert guard.plan_size_problems(plan, *LIMITS)


def test_grouped_count_over_a_big_label_passes():
    plan = plan_with(26, est("Limit", 26, "26", est("EagerAggregation", 26, "e.entity_type AS t, count(*) AS n",
                                                    est("NodeByLabelScan", 2_570_183, "e:Entity"))))
    assert guard.plan_size_problems(plan, *LIMITS) == []


def sort_plan(rows):
    return plan_with(26, est("Limit", 26, "26", est("Sort", 26, "x ASC", est("Projection", rows, "",
                                                                             est("NodeByLabelScan", rows)))))


def test_sort_is_measured_by_its_input():
    assert guard.plan_size_problems(sort_plan(360_082), *LIMITS)


def test_ordinary_sort_passes():
    # A full sort of the 1,037 Text nodes. The planner keeps a Sort when it reads
    # a returned property after sorting.
    assert guard.plan_size_problems(sort_plan(1037), *LIMITS) == []


def test_collect_subquery_is_measured_by_its_right_side():
    plan = plan_with(1, est("RollUpApply", 1, "c, s", est("EmptyRow", 1), est("Limit", 2000, "2000")))
    assert guard.plan_size_problems(plan, *LIMITS)


def test_huge_expansion_is_refused_and_root_counts_too():
    assert guard.plan_size_problems(plan_with(1, est("VarLengthExpand(All)", 7.4e15)), *LIMITS)
    assert guard.plan_size_problems(plan_with(2e7), *LIMITS)


def test_size_refusal_stops_before_execution(drv):
    drv.plan = plan_with(1, est("EagerAggregation", 1, "collect(n) AS c", est("NodeByLabelScan", 5000)))
    out = run(tools.run_cypher("MATCH (n:SemanticUnit) RETURN collect(n) AS c"))
    assert out["error"].startswith("This query is too large to run here.")
    assert len(drv.calls) == 1 and drv.calls[0]["cypher"].startswith("EXPLAIN ")


def test_size_limits_come_from_config(drv, monkeypatch):
    drv.plan = plan_with(1, est("EagerAggregation", 1, "collect(n) AS c", est("NodeByLabelScan", 5000)))
    monkeypatch.setattr(config, "RUN_CYPHER_MAX_COLLECTED_ROWS", 10_000)
    drv.rows = [{"c": []}]
    assert "rows" in run(tools.run_cypher("MATCH (n:SemanticUnit) RETURN collect(n) AS c"))


def test_transaction_apply_is_not_allowed():
    assert guard.plan_violations("r", plan_with(1, op("TransactionApply", "")))


# --- D: early stop on size ---------------------------------------------------------------
def test_reading_stops_at_the_size_cap(drv):
    drv.rows = [{"blob": "x" * 100_000} for _ in range(25)]
    out = run(tools.run_cypher("MATCH (n) RETURN n.blob AS blob", limit=25))
    assert out["row_count"] == 2 and out["truncated"] is True
    assert drv.result.consumed == 3  # the third row passes the cap; nothing after it is read


def test_reading_stops_one_row_after_the_row_cap(drv):
    out = run(tools.run_cypher("MATCH (n) RETURN n.i AS i", limit=5))
    assert out["row_count"] == 5 and out["truncated"] is True
    assert drv.result.consumed == 6


# --- E: safe errors ------------------------------------------------------------------------
def test_client_error_keeps_code_and_drops_position_query_and_cap(drv):
    drv.errors = [neo4j_error(
        "Neo.ClientError.Statement.SyntaxError",
        "Invalid input 'x' (line 2, column 8 (offset: 22))\n\"CALL () {\nRETURN x\n}\nRETURN *\nLIMIT $__gateway_cap\"")]
    out = run(tools.run_cypher("RETURN 1 AS a"))
    assert out == {"error": "query failed (Neo.ClientError.Statement.SyntaxError): Invalid input 'x'"}


def test_java_class_names_are_removed(drv):
    drv.errors = [None, neo4j_error(
        "Neo.ClientError.Procedure.ProcedureCallFailed",
        "Failed to invoke procedure `db.index.fulltext.queryNodes`: Caused by: "
        "org.apache.lucene.queryparser.classic.ParseException: Cannot parse 'a AND ('")]
    out = run(tools.run_cypher("CALL db.index.fulltext.queryNodes('i', 'a AND (') YIELD node RETURN node"))
    assert "org.apache" not in out["error"] and "ParseException" not in out["error"]
    assert out["error"].startswith("query failed (Neo.ClientError.Procedure.ProcedureCallFailed): ")
    assert "Cannot parse" in out["error"]


def test_message_naming_the_cap_is_dropped(drv):
    drv.errors = [neo4j_error("Neo.ClientError.Statement.TypeError", "Expected $__gateway_cap to be an Integer")]
    out = run(tools.run_cypher("RETURN 1 AS a"))
    assert out == {"error": "query failed (Neo.ClientError.Statement.TypeError)"}


def test_database_error_message_is_hidden(drv):
    drv.errors = [neo4j_error("Neo.DatabaseError.General.UnknownError", "java.lang.NullPointerException at x.y.Z")]
    out = run(tools.run_cypher("RETURN 1 AS a"))
    assert "java" not in out["error"] and "Neo.DatabaseError.General.UnknownError" in out["error"]


def test_driver_error_hides_host_name(drv, caplog):
    drv.errors = [ServiceUnavailable("Couldn't connect to internal-neo4j.railway.internal:7687")]
    out = run(tools.run_cypher("RETURN 1 AS a"))
    assert out == {"error": tools.UNAVAILABLE_ERROR}
    assert "internal-neo4j" in caplog.text  # the full error is in the server log


# --- F: trailing semicolons ----------------------------------------------------------------
@pytest.mark.parametrize("q,expected", [
    ("RETURN 1 AS x;", "RETURN 1 AS x"),
    ("RETURN 1 AS x ;; ", "RETURN 1 AS x"),
    ("RETURN 1 AS x;  // trailing note", "RETURN 1 AS x  // trailing note"),
    ("RETURN 1 AS x; /* a */ ; // b", "RETURN 1 AS x /* a */ // b"),
    ("RETURN ';' AS x", "RETURN ';' AS x"),
    ("RETURN 1 AS x // ends in ;", "RETURN 1 AS x // ends in ;"),
])
def test_strip_terminator(q, expected):
    assert guard.strip_terminator(q) == expected


def test_semicolon_then_comment_runs(drv):
    drv.rows = [{"name": "a"}]
    out = run(tools.run_cypher("MATCH (g:Galaxy) RETURN g.name AS name;  // trailing note"))
    assert out["row_count"] == 1
    assert ";" not in drv.calls[-1]["cypher"]


def test_semicolon_between_statements_still_refused(drv):
    assert "error" in run(tools.run_cypher("RETURN 1 AS a; RETURN 2 AS b;"))
    assert drv.calls == []


# --- G: scoped subquery ---------------------------------------------------------------------
def test_wrapper_uses_scoped_call():
    assert guard.wrap("RETURN 1 AS x").startswith("CALL () {\n")


# --- H: keywords used as names ----------------------------------------------------------------
@pytest.mark.parametrize("q", [
    "RETURN {set: 1, delete: 2} AS m",
    "MATCH (set:Galaxy) RETURN set.name AS n",
    "MATCH (n:Create) RETURN n.x AS x",
    "MATCH ()-[r:MERGE]->() RETURN count(r) AS c",
    "RETURN 1 AS set",
    "MATCH (gds:Galaxy) RETURN gds.name AS n",
    "MATCH (apoc:Galaxy) RETURN apoc.name AS n",
    "MATCH (g:Galaxy) RETURN g.`great-question` AS q",
])
def test_keywords_as_names_pass_text_check(q):
    guard.check_text(q)


@pytest.mark.parametrize("q", [
    "MATCH (n) SET n.x = 1 RETURN n",
    "MATCH (n) SET n:Label RETURN n",
    "MATCH (n) REMOVE n.x RETURN n",
    "MATCH (n) DETACH DELETE n",
    "CREATE (n:X) RETURN n",
    "MERGE (n:X) RETURN n",
    "WITH 1 AS a SET x.y = 1 RETURN a",
    "RETURN {show: 1} AS m",
    "MATCH (use:Galaxy) RETURN use.name AS n",
    "CALL apoc.help YIELD name RETURN name",
    "CALL db.labels YIELD label RETURN label",
    "RETURN gds.version() AS v",
    "RETURN apoc.coll.sum([1]) AS s",
    "RETURN `apoc.coll`.sum([1]) AS s",
])
def test_clauses_and_admin_words_still_refused(q):
    with pytest.raises(guard.QueryRefused):
        guard.check_text(q)


def test_plan_ignores_variable_named_like_a_plugin():
    plan = plan_with(1, op("Projection", "gds.name AS n", op("NodeByLabelScan", "gds:Galaxy")))
    assert guard.plan_violations("r", plan) == []


def test_plan_still_refuses_plugin_function_call():
    plan = plan_with(1, op("Projection", "gds.version() AS v"))
    assert guard.plan_violations("r", plan)


def test_read_plan_fixture_still_passes():
    assert guard.plan_violations("r", READ_PLAN) == []
