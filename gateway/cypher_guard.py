"""Checks for caller-written Cypher (the run_cypher tool).

Two layers:

1. Text checks on a cleaned copy of the query (comments and string literals
   removed). These are a fast first filter only.
2. The plan check, which is the main gate. The query is wrapped in a scoped
   CALL subquery and planned with EXPLAIN (nothing runs). The planner must
   report a read-only query, and every operator in the plan must be on the
   allow-list below. Procedures and namespaced functions are checked by name.
   The plan's row estimates must stay under the work and memory limits.

The wrapper also moves the row cap into the database: the outer LIMIT is a
parameter the caller cannot set. Because the cap sits outside the caller's
query, the planner turns a final ORDER BY into a bounded top-k step instead of
a full sort.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

CAP_PARAM = "__gateway_cap"
MAX_QUERY_CHARS = 8_000
MAX_PARAMS_CHARS = 64_000
# At most this many RETURN values are named for the caller (one EXPLAIN each).
MAX_ALIAS_FIXES = 16

# Default plan limits. config.py reads the deployed values from the environment.
DEFAULT_MAX_ESTIMATED_ROWS = 10_000_000
DEFAULT_MAX_SORTED_ROWS = 100_000
DEFAULT_MAX_COLLECTED_ROWS = 1_000

ALLOWED_PROCEDURES = frozenset({"db.index.vector.querynodes", "db.index.fulltext.querynodes"})

# Built-in Cypher function namespaces. Any other dotted function name is refused.
ALLOWED_FUNCTION_NAMESPACES = frozenset({
    "vector", "point", "date", "datetime", "localdatetime", "localtime", "time", "duration",
})
# Single built-in db.* functions that are harmless lookups.
ALLOWED_DB_FUNCTIONS = frozenset({"db.namefromelementid"})

GENERIC_REFUSAL = (
    "This query is not allowed. run_cypher accepts one read-only query that ends in RETURN. "
    "It may call only db.index.vector.queryNodes and db.index.fulltext.queryNodes, and it "
    "may use only built-in Cypher functions."
)
SIZE_REFUSAL = (
    "This query is too large to run here. The planner estimates that it reads more than "
    "{rows:,} rows, sorts more than {sorted:,} rows, or collects more than {collected:,} "
    "rows into one list (collect() or a COLLECT subquery). Narrow the MATCH, add a LIMIT "
    "before the collect or sort, or return properties instead of whole nodes."
)
ALIAS_HELP = (
    "Name every value in RETURN with AS, for example RETURN g.name AS name. "
    "The gateway could not add the names for you in this query."
)
CONTROL_CHAR_REFUSAL = "The query has a control character. Use plain newlines (\\n) between lines."

# Words that are never needed in a read query. Matched as whole words on the
# cleaned text, and not when they follow a dot (property access such as n.set).
#
# _PLAN_COVERED_WORDS are writes and file access. The plan check refuses them
# on its own (query type must be "r", and Create, Merge, Delete, SetProperty,
# LoadCSV and Foreach operators are not on the allow-list). So the text filter
# lets these words through when the query uses them as a name: a map key
# ({set: 1}), a variable with a label or property ((set:X), set.name), a label
# or relationship type (:Set), or an alias (AS set).
#
# _STRICT_WORDS are admin and session words. The plan check does not see all
# of them (some are refused only because the wrapper makes them syntax errors),
# so they are refused in every position.
_PLAN_COVERED_WORDS = (
    "CREATE", "MERGE", "DELETE", "DETACH", "SET", "REMOVE", "FOREACH", "LOAD", "INSERT", "FINISH",
)
_STRICT_WORDS = (
    "DROP", "ALTER", "GRANT", "DENY", "REVOKE", "SHOW", "TERMINATE", "USE", "RENAME",
    "EXPLAIN", "PROFILE",
)
_STRICT_RE = re.compile(r"(?<![.\w$])(" + "|".join(_STRICT_WORDS) + r")(?!\w)", re.IGNORECASE)
_COVERED_RE = re.compile(r"(?<![.\w$])(" + "|".join(_PLAN_COVERED_WORDS) + r")(?!\w)", re.IGNORECASE)
_NAME_BEFORE_RE = re.compile(r"(?:[:.]|(?<![\w$])AS)\s*$", re.IGNORECASE)
_NAME_AFTER_RE = re.compile(r"\s*[:.]")
_LEADING_OPTION_RE = re.compile(r"^\s*CYPHER\b", re.IGNORECASE)
_DOTTED_CALL_RE = re.compile(r"(?<![\w$.])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)+)\s*\(")
# CALL followed by a name (a procedure), with or without parentheses. CALL { and
# CALL (x) { are subqueries and are not matched.
_CALL_NAME_RE = re.compile(r"(?<![\w$.])CALL\s+(?![({])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)*)",
                           re.IGNORECASE)
# Control characters other than tab and newline. A lone carriage return ends a
# // comment for the server, so it must not reach the text filter.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ALIAS_ERROR_RE = re.compile(r"must be aliased.*?\(offset: (\d+)\)", re.DOTALL)
# Aggregations whose memory grows with their input rows, not with their groups.
_COLLECTING_FN_RE = re.compile(r"\b(collect|percentileDisc|percentileCont)\s*\(", re.IGNORECASE)

# Operators a read query needs. Anything else in the plan is refused. Names
# are compared without the "@neo4j" suffix.
_ALLOWED_OPERATORS = frozenset({
    "ProduceResults", "Limit", "Skip", "Projection", "Filter", "Sort", "PartialSort", "Top",
    "PartialTop", "Distinct", "OrderedDistinct", "Aggregation", "OrderedAggregation",
    "EagerAggregation", "Eager", "Optional", "OptionalExpand(All)", "OptionalExpand(Into)",
    "Expand(All)", "Expand(Into)", "VarLengthExpand(All)", "VarLengthExpand(Into)",
    "VarLengthExpand(Pruning)", "VarLengthExpand(Pruning,BFS)", "BFSPruningVarLengthExpand(All)",
    "BFSPruningVarLengthExpand(Into)", "StatefulShortestPath(All)", "StatefulShortestPath(Into)",
    "ShortestPath", "Apply", "SemiApply", "AntiSemiApply", "LetSemiApply", "LetAntiSemiApply",
    "SelectOrSemiApply", "SelectOrAntiSemiApply", "LetSelectOrSemiApply",
    "LetSelectOrAntiSemiApply", "RollUpApply", "ConditionalApply", "AntiConditionalApply",
    "SubqueryForeach", "CartesianProduct", "NodeHashJoin", "ValueHashJoin", "NodeLeftOuterHashJoin",
    "NodeRightOuterHashJoin", "Union", "OrderedUnion", "Argument", "ArgumentTracker",
    "AllNodesScan", "NodeByLabelScan", "NodeByIdSeek", "NodeByElementIdSeek",
    "NodeIndexSeek", "NodeUniqueIndexSeek", "NodeIndexSeekByRange", "NodeUniqueIndexSeekByRange",
    "NodeIndexScan", "NodeIndexContainsScan", "NodeIndexEndsWithScan", "MultiNodeIndexSeek",
    "AssertingMultiNodeIndexSeek", "IntersectionNodeByLabelsScan", "UnionNodeByLabelsScan",
    "SubtractionNodeByLabelsScan", "PartitionedAllNodesScan", "PartitionedNodeByLabelScan",
    "DirectedRelationshipTypeScan", "UndirectedRelationshipTypeScan",
    "DirectedAllRelationshipsScan", "UndirectedAllRelationshipsScan",
    "DirectedRelationshipIndexSeek", "UndirectedRelationshipIndexSeek",
    "DirectedRelationshipIndexScan", "UndirectedRelationshipIndexScan",
    "DirectedRelationshipIndexSeekByRange", "UndirectedRelationshipIndexSeekByRange",
    "DirectedRelationshipIndexContainsScan", "UndirectedRelationshipIndexContainsScan",
    "DirectedRelationshipIndexEndsWithScan", "UndirectedRelationshipIndexEndsWithScan",
    "DirectedRelationshipByIdSeek", "UndirectedRelationshipByIdSeek",
    "DirectedRelationshipByElementIdSeek", "UndirectedRelationshipByElementIdSeek",
    "DirectedUnionRelationshipTypesScan", "UndirectedUnionRelationshipTypesScan",
    "Unwind", "ProjectEndpoints", "CacheProperties", "EmptyRow", "ExhaustiveLimit",
    "Trail", "Repeat(Trail)", "NullifyMetadata", "TriadicSelection", "TriadicBuild", "TriadicFilter",
    "AssertSameNode", "AssertSameRelationship", "ProcedureCall", "CallSubquery",
    "Anti", "NodeCountFromCountStore",
    "RelationshipCountFromCountStore", "PartitionedUnwind", "PartitionedDirectedRelationshipTypeScan",
    "PartitionedUndirectedRelationshipTypeScan", "PartitionedNodeIndexSeek", "PartitionedNodeIndexScan",
})

# Operators that hold their whole input in memory before they emit a row.
_HOLDS_INPUT = frozenset({"Sort", "Eager"})
_AGGREGATIONS = frozenset({"EagerAggregation", "Aggregation", "OrderedAggregation"})


class QueryRefused(ValueError):
    """The query failed a check. The message is safe to show to the caller."""


def normalize(query: str) -> str:
    """Turn CRLF line ends into LF, then refuse any other control character.

    Runs before every other check. The server ends a // comment at a carriage
    return as well as at a newline, so a lone carriage return could hide code
    from the text filter.
    """
    query = query.replace("\r\n", "\n")
    if "\r" in query or _CONTROL_RE.search(query):
        raise QueryRefused(CONTROL_CHAR_REFUSAL)
    return query


def _segments(query: str) -> Iterator[tuple[str, int, int]]:
    """Split the query into (kind, start, end) pieces.

    kind is "code", "comment", "string" or "name" (a backtick-quoted name). An
    unterminated string, comment or name is refused.
    """
    i, n, code_start = 0, len(query), 0
    while i < n:
        ch = query[i]
        nxt = query[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt in ("/", "*"):
            if code_start < i:
                yield "code", code_start, i
            if nxt == "/":
                j = query.find("\n", i)
                end = n if j < 0 else j
            else:
                j = query.find("*/", i + 2)
                if j < 0:
                    raise QueryRefused("The query has an unclosed comment.")
                end = j + 2
            yield "comment", i, end
            i = code_start = end
            continue
        if ch in ("'", '"'):
            if code_start < i:
                yield "code", code_start, i
            j = i + 1
            while j < n and query[j] != ch:
                j += 2 if query[j] == "\\" else 1
            if j >= n:
                raise QueryRefused("The query has an unclosed string.")
            yield "string", i, j + 1
            i = code_start = j + 1
            continue
        if ch == "`":
            if code_start < i:
                yield "code", code_start, i
            j = query.find("`", i + 1)
            if j < 0:
                raise QueryRefused("The query has an unclosed quoted name.")
            yield "name", i, j + 1
            i = code_start = j + 1
            continue
        i += 1
    if code_start < n:
        yield "code", code_start, n


def clean(query: str) -> str:
    """Return the query with comments and string literals removed.

    Strings become '' and comments become a space, so token boundaries stay.
    Backtick-quoted names are unquoted, so `apoc`.x reads as apoc.x. An
    unterminated string or comment is refused.
    """
    out: list[str] = []
    for kind, start, end in _segments(query):
        if kind == "code":
            out.append(query[start:end])
        elif kind == "comment":
            out.append(" ")
        elif kind == "string":
            out.append("''")
        else:
            name = query[start + 1:end - 1]
            # Keep the name as plain text for the checks; refuse odd characters.
            # A hyphen is allowed (`great-question`): it cannot form a dotted
            # function or procedure name.
            if not re.fullmatch(r"[\w -]*", name):
                raise QueryRefused(GENERIC_REFUSAL)
            out.append(name)
    return "".join(out)


def strip_terminator(query: str) -> str:
    """Remove trailing semicolons that only whitespace or comments follow.

    A trailing comment stays in place; the wrapper puts a newline after the
    query, which ends it. Any other semicolon is left for check_text to refuse.
    """
    query = query.strip()
    while True:
        shorter = _strip_one_terminator(query)
        if shorter == query:
            return query
        query = shorter


def _strip_one_terminator(query: str) -> str:
    segs = list(_segments(query))
    for idx in range(len(segs) - 1, -1, -1):
        kind, start, end = segs[idx]
        if kind == "comment":
            continue
        if kind != "code":
            return query
        piece = query[start:end].rstrip()
        if not piece:
            continue
        stripped = piece.rstrip("; \t\n")
        if stripped == piece:
            return query
        cut = start + len(stripped)
        return (query[:cut] + query[start + len(piece):]).strip()
    return query


def _has_write_word(cleaned: str) -> bool:
    """True when a plan-covered word appears as a clause, not as a name."""
    for m in _COVERED_RE.finditer(cleaned):
        if _NAME_BEFORE_RE.search(cleaned[:m.start()]) or _NAME_AFTER_RE.match(cleaned, m.end()):
            continue
        return True
    return False


def _norm_name(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


def _function_allowed(name: str) -> bool:
    name = _norm_name(name)
    if name in ALLOWED_DB_FUNCTIONS or name in ALLOWED_PROCEDURES:
        return True
    return name.split(".", 1)[0] in ALLOWED_FUNCTION_NAMESPACES


def check_text(query: str) -> str:
    """Fast first filter. Returns the cleaned text. Raises QueryRefused."""
    if len(query) > MAX_QUERY_CHARS:
        raise QueryRefused(f"The query is longer than {MAX_QUERY_CHARS} characters.")
    query = normalize(query)
    cleaned = clean(query)
    if "\\" in cleaned or "$" + CAP_PARAM in cleaned:
        raise QueryRefused(GENERIC_REFUSAL)
    if _LEADING_OPTION_RE.search(cleaned) or ";" in cleaned:
        raise QueryRefused(GENERIC_REFUSAL)
    if _STRICT_RE.search(cleaned) or _has_write_word(cleaned):
        raise QueryRefused(GENERIC_REFUSAL)
    for m in _CALL_NAME_RE.finditer(cleaned):
        if _norm_name(m.group(1)) not in ALLOWED_PROCEDURES:
            raise QueryRefused(GENERIC_REFUSAL)
    for m in _DOTTED_CALL_RE.finditer(cleaned):
        if not _function_allowed(m.group(1)):
            raise QueryRefused(GENERIC_REFUSAL)
    depth = 0
    for ch in cleaned:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        if depth < 0:
            raise QueryRefused(GENERIC_REFUSAL)
    if depth != 0:
        raise QueryRefused("The query has unbalanced braces.")
    return cleaned


def check_params(params: dict[str, Any] | None) -> dict[str, Any]:
    params = dict(params or {})
    if any(str(k).startswith("__gateway") for k in params):
        raise QueryRefused("Parameter names starting with __gateway are reserved.")
    if len(repr(params)) > MAX_PARAMS_CHARS:
        raise QueryRefused(f"The parameters are larger than {MAX_PARAMS_CHARS} characters.")
    return params


def wrap(query: str) -> str:
    """Run the caller's query as a scoped subquery with a server-side row cap.

    A subquery accepts only a plain query, so admin commands, USE, EXPLAIN and
    PROFILE become syntax errors. The newline before the closing brace ends any
    trailing line comment. The scoped form CALL () { } imports no variables and
    is the form Neo4j 5 does not flag as deprecated.
    """
    return f"CALL () {{\n{query}\n}}\nRETURN *\nLIMIT ${CAP_PARAM}"


def alias_error_offset(message: str | None) -> int | None:
    """The character offset from a "must be aliased" syntax error, else None."""
    m = _ALIAS_ERROR_RE.search(message or "")
    return int(m.group(1)) if m else None


def add_alias(wrapped: str, pos: int, columns: list[str]) -> str | None:
    """Name one unnamed RETURN value, at the place the server pointed to.

    pos is where the server says an unnamed value starts. columns are the
    column names the server gives the same query without the wrapper; for an
    unnamed value Neo4j uses the value's own text as its name. The longest
    column name that matches the text at pos is the value. " AS `<name>`" is
    put after it, so the caller gets the same column names as without the
    wrapper. Returns None when no column name matches.

    The new text is only a copy of the caller's own text, as a quoted name, and
    the result is planned and checked again like any other query.
    """
    if not 0 <= pos < len(wrapped):
        return None
    best = max((c for c in columns if c and wrapped.startswith(c, pos)), key=len, default=None)
    if best is None:
        return None
    end = pos + len(best)
    return wrapped[:end] + " AS `" + best.replace("`", "``") + "`" + wrapped[end:]


def _operator_name(op: str) -> str:
    return (op or "").split("@", 1)[0]


def _args(node: dict[str, Any]) -> dict[str, Any]:
    return node.get("args") or node.get("arguments") or {}


def _estimate(node: dict[str, Any] | None) -> float:
    if not node:
        return 0.0
    try:
        return float(_args(node).get("EstimatedRows") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def plan_violations(query_type: str | None, plan: dict[str, Any] | None) -> list[str]:
    """Walk an EXPLAIN plan. Returns reasons (for logs), empty when allowed."""
    problems: list[str] = []
    if query_type != "r":
        problems.append(f"query type {query_type!r} is not read-only")
    if not plan:
        problems.append("no plan")
        return problems
    stack = [plan]
    while stack:
        node = stack.pop()
        op = _operator_name(node.get("operatorType", ""))
        details = str(_args(node).get("Details", ""))
        if op not in _ALLOWED_OPERATORS:
            problems.append(f"operator {op}")
        if op == "ProcedureCall":
            m = re.match(r"\s*([\w.]+)\s*\(", details)
            if not m or _norm_name(m.group(1)) not in ALLOWED_PROCEDURES:
                problems.append("procedure not allowed")
        for m in _DOTTED_CALL_RE.finditer(details):
            if not _function_allowed(m.group(1)):
                problems.append(f"function {m.group(1)}")
        stack.extend(node.get("children") or [])
    return problems


def plan_size_problems(
    plan: dict[str, Any] | None,
    max_estimated_rows: float = DEFAULT_MAX_ESTIMATED_ROWS,
    max_sorted_rows: float = DEFAULT_MAX_SORTED_ROWS,
    max_collected_rows: float = DEFAULT_MAX_COLLECTED_ROWS,
) -> list[str]:
    """Check the planner's row estimates. Returns reasons, empty when allowed.

    Three limits:
    - Work: no operator, the root included, may have an estimate above
      max_estimated_rows.
    - Sorting: Sort and Eager hold their whole input on the server, as node
      references and sort keys. Their input may not pass max_sorted_rows. A
      Sort's own estimate already reflects any LIMIT above it, so its input is
      what is measured.
    - Collecting: collect() and percentile aggregations, and RollUpApply
      (COLLECT subqueries and pattern comprehensions, measured on the right
      side), build one list value. Whole nodes in that list are sent to the
      gateway as one record. Their input may not pass max_collected_rows.
    """
    problems: list[str] = []
    if not plan:
        return problems
    stack = [plan]
    while stack:
        node = stack.pop()
        op = _operator_name(node.get("operatorType", ""))
        children = node.get("children") or []
        est = _estimate(node)
        if est > max_estimated_rows:
            problems.append(f"{op} estimated rows {est:.0f}")
        if op in _HOLDS_INPUT and children and _estimate(children[0]) > max_sorted_rows:
            problems.append(f"{op} sorts about {_estimate(children[0]):.0f} rows")
        collected = 0.0
        if op in _AGGREGATIONS and children and _COLLECTING_FN_RE.search(str(_args(node).get("Details", ""))):
            collected = _estimate(children[0])
        elif op == "RollUpApply" and len(children) > 1:
            collected = _estimate(children[1])
        if collected > max_collected_rows:
            problems.append(f"{op} collects about {collected:.0f} rows")
        stack.extend(children)
    return problems
