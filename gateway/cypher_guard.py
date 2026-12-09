"""Checks for caller-written Cypher (the run_cypher tool).

Two layers:

1. Text checks on a cleaned copy of the query (comments and string literals
   removed). These are a fast first filter only.
2. The plan check, which is the main gate. The query is wrapped in a CALL
   subquery and planned with EXPLAIN (nothing runs). The planner must report a
   read-only query, and every operator in the plan must be on the allow-list
   below. Procedures and namespaced functions are checked by name.

The wrapper also moves the row cap into the database: the outer LIMIT is a
parameter the caller cannot set.
"""
from __future__ import annotations

import re
from typing import Any

CAP_PARAM = "__gateway_cap"
MAX_QUERY_CHARS = 8_000
MAX_PARAMS_CHARS = 64_000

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

# Words that are never needed in a read query. Matched as whole words on the
# cleaned text, and not when they follow a dot (property access such as n.set).
_DENY_WORDS = (
    "CREATE", "MERGE", "DELETE", "DETACH", "SET", "REMOVE", "DROP", "FOREACH", "LOAD",
    "INSERT", "ALTER", "GRANT", "DENY", "REVOKE", "SHOW", "TERMINATE", "USE", "RENAME",
    "EXPLAIN", "PROFILE", "FINISH",
)
_DENY_RE = re.compile(r"(?<![.\w$])(" + "|".join(_DENY_WORDS) + r")(?!\w)", re.IGNORECASE)
_LEADING_OPTION_RE = re.compile(r"^\s*CYPHER\b", re.IGNORECASE)
_PLUGIN_NS_RE = re.compile(r"(?<![\w$])(apoc|gds|dbms)\s*\.", re.IGNORECASE)
_DOTTED_CALL_RE = re.compile(r"(?<![\w$.])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)+)\s*\(")
_CALL_NAME_RE = re.compile(r"(?<![\w$.])CALL\s+([A-Za-z_][\w.\s]*?)\s*\(", re.IGNORECASE)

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
    "TransactionApply", "Anti", "NodeCountFromCountStore",
    "RelationshipCountFromCountStore", "PartitionedUnwind", "PartitionedDirectedRelationshipTypeScan",
    "PartitionedUndirectedRelationshipTypeScan", "PartitionedNodeIndexSeek", "PartitionedNodeIndexScan",
})


class QueryRefused(ValueError):
    """The query failed a check. The message is safe to show to the caller."""


def clean(query: str) -> str:
    """Return the query with comments and string literals removed.

    Strings become '' and comments become a space, so token boundaries stay.
    Backtick-quoted names are unquoted, so `apoc`.x reads as apoc.x. An
    unterminated string or comment is refused.
    """
    out: list[str] = []
    i, n = 0, len(query)
    while i < n:
        ch = query[i]
        nxt = query[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            j = query.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
            continue
        if ch == "/" and nxt == "*":
            j = query.find("*/", i + 2)
            if j < 0:
                raise QueryRefused("The query has an unclosed comment.")
            i = j + 2
            out.append(" ")
            continue
        if ch in ("'", '"'):
            j = i + 1
            while j < n and query[j] != ch:
                j += 2 if query[j] == "\\" else 1
            if j >= n:
                raise QueryRefused("The query has an unclosed string.")
            out.append("''")
            i = j + 1
            continue
        if ch == "`":
            j = query.find("`", i + 1)
            if j < 0:
                raise QueryRefused("The query has an unclosed quoted name.")
            name = query[i + 1:j]
            # Keep the name as plain text for the checks; refuse odd characters.
            if not re.fullmatch(r"[\w ]*", name):
                raise QueryRefused(GENERIC_REFUSAL)
            out.append(name)
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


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
    cleaned = clean(query)
    if "\\" in cleaned or "$" + CAP_PARAM in cleaned:
        raise QueryRefused(GENERIC_REFUSAL)
    if _LEADING_OPTION_RE.search(cleaned) or ";" in cleaned:
        raise QueryRefused(GENERIC_REFUSAL)
    if _DENY_RE.search(cleaned) or _PLUGIN_NS_RE.search(cleaned):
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
    """Run the caller's query as a subquery with a server-side row cap.

    A subquery accepts only a plain query, so admin commands, USE, EXPLAIN and
    PROFILE become syntax errors. The newline before the closing brace ends any
    trailing line comment.
    """
    return f"CALL {{\n{query}\n}}\nRETURN *\nLIMIT ${CAP_PARAM}"


def _operator_name(op: str) -> str:
    return (op or "").split("@", 1)[0]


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
        args = node.get("args") or node.get("arguments") or {}
        details = str(args.get("Details", ""))
        if op not in _ALLOWED_OPERATORS:
            problems.append(f"operator {op}")
        if op == "ProcedureCall":
            m = re.match(r"\s*([\w.]+)\s*\(", details)
            if not m or _norm_name(m.group(1)) not in ALLOWED_PROCEDURES:
                problems.append("procedure not allowed")
        if _PLUGIN_NS_RE.search(details):
            problems.append("plugin function")
        for m in _DOTTED_CALL_RE.finditer(details):
            if not _function_allowed(m.group(1)):
                problems.append(f"function {m.group(1)}")
        stack.extend(node.get("children") or [])
    return problems
