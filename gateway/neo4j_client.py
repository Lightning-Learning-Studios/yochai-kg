"""Neo4j access for the two MCP gateways.

Public tools run fixed queries in auto-commit READ sessions. The developer
gateway uses rollback-only transactions and checks caller queries with EXPLAIN.
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase, AsyncTransaction, Query

from . import config
from .cypher_guard import check_text

logger = logging.getLogger(__name__)
# The tools also read labels and properties that an older graph does not have. The answer is then
# empty, which is correct, so the database's "unknown name" notices are not logged for each query.
logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)

_driver: AsyncDriver | None = None

# Refuse obvious write/admin clauses. The gateway only ships parameterized read
# queries, but this guards against accidental/malicious write Cypher.
_WRITE_CLAUSE = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH\s+DELETE|SET|REMOVE|DROP|CALL\s*\{[^}]*\b(CREATE|MERGE|SET|DELETE)\b|"
    r"LOAD\s+CSV|FOREACH|CREATE\s+(INDEX|CONSTRAINT)|ALTER|GRANT|DENY|REVOKE|INSERT|TERMINATE|RENAME)\b",
    re.IGNORECASE,
)


async def get_driver() -> AsyncDriver:
    global _driver
    if _driver is not None:
        return _driver
    if not config.NEO4J_PASSWORD:
        raise ValueError("NEO4J_YOCHAI_PASSWORD is not set")
    _driver = AsyncGraphDatabase.driver(
        config.NEO4J_URI,
        auth=(config.NEO4J_USER, config.NEO4J_PASSWORD),
        max_connection_pool_size=config.NEO4J_MAX_POOL,
        connection_acquisition_timeout=20.0,
    )
    logger.info("Neo4j driver created (read-only gateway, pool=%d)", config.NEO4J_MAX_POOL)
    return _driver


async def close_driver() -> None:
    global _driver
    if _driver is not None:
        await _driver.close()
        _driver = None


def _refuse_writes(cypher: str) -> None:
    """Refuse write/admin clauses. Checked on the text without comments and
    string literals, so a word such as 'set' inside a string is not a clause."""
    # Apply the same procedure and function restrictions as the developer
    # gateway before opening a session. Values travel separately as parameters.
    cleaned = check_text(cypher)
    if not re.match(r"\s*(?:MATCH|OPTIONAL MATCH|CALL|WITH|UNWIND|RETURN)\b", cleaned, re.IGNORECASE):
        raise ValueError("Expected a graph read")
    if _WRITE_CLAUSE.search(cleaned):
        raise ValueError("Write/admin Cypher is not permitted through the gateway")


EXPLAIN_PREFIX = "EXPLAIN "


@asynccontextmanager
async def _read_transaction(driver: AsyncDriver, *, fetch_size: int = 1000) -> AsyncIterator[AsyncTransaction]:
    """Never use auto-commit or commit on successful context exit."""
    async with driver.session(
        database=config.NEO4J_DATABASE, default_access_mode="READ", fetch_size=fetch_size,
    ) as session:
        tx = await session.begin_transaction(timeout=config.NEO4J_QUERY_TIMEOUT_SECONDS)
        try:
            yield tx
        finally:
            # Drop even a successful transaction, including a partially consumed result.
            await tx.rollback()


def _client_deadline() -> float:
    # A client-side backstop in case the server or network stalls.
    return config.NEO4J_QUERY_TIMEOUT_SECONDS + 5


async def public_read(cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Run a fixed public tool query without an explicit transaction round trip."""
    _refuse_writes(cypher)
    driver = await get_driver()

    async def _fetch() -> list[dict[str, Any]]:
        async with driver.session(database=config.NEO4J_DATABASE, default_access_mode="READ") as session:
            query = Query(cypher, timeout=config.NEO4J_QUERY_TIMEOUT_SECONDS)
            result = await session.run(query, params or {})
            return await result.data()

    return await asyncio.wait_for(_fetch(), timeout=_client_deadline())


async def explain(
    cypher: str, params: dict[str, Any] | None = None
) -> tuple[str | None, dict[str, Any] | None, list[str]]:
    """Plan a query with EXPLAIN in a READ session. Nothing is executed.

    Returns (query_type, plan, columns): query_type is "r" for a read-only
    query, plan is the operator tree as a dict, and columns are the result
    column names. Used only by run_cypher, which checks the query's text before
    and the plan after; it does not apply _refuse_writes, because that filter
    also refuses words such as "set" used as a map key, and the plan check
    covers writes.
    """
    driver = await get_driver()

    async def _plan() -> tuple[str | None, dict[str, Any] | None, list[str]]:
        async with _read_transaction(driver) as tx:
            result = await tx.run(EXPLAIN_PREFIX + cypher, params or {})
            columns = list(result.keys())
            summary = await result.consume()
            return summary.query_type, summary.plan, columns

    return await asyncio.wait_for(_plan(), timeout=_client_deadline())


async def read_capped(
    cypher: str,
    params: dict[str, Any] | None,
    max_rows: int,
    max_bytes: int,
    row_size: Callable[[dict[str, Any]], int],
) -> tuple[list[dict[str, Any]], bool, bool]:
    """Stream a plan-checked run_cypher query and stop early.

    Records are pulled one at a time (fetch_size=1). Reading stops when
    max_rows rows are kept and one more arrives, or when the next row would
    push the total size past max_bytes. The transaction rolls back when the
    reader stops, even when some rows remain unread.

    Returns (rows, truncated, first_row_too_large).
    """
    driver = await get_driver()

    async def _fetch() -> tuple[list[dict[str, Any]], bool, bool]:
        rows: list[dict[str, Any]] = []
        size = 0
        async with _read_transaction(driver, fetch_size=1) as tx:
            result = await tx.run(cypher, params or {})
            async for record in result:
                if len(rows) >= max_rows:
                    return rows, True, False
                row = record.data()
                row_bytes = row_size(row)
                if size + row_bytes > max_bytes:
                    return rows, True, not rows
                rows.append(row)
                size += row_bytes
        return rows, False, False

    return await asyncio.wait_for(_fetch(), timeout=_client_deadline())


async def read(
    cypher: str,
    params: dict[str, Any] | None = None,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    """Run a read-only Cypher query in a READ session (the curated tools).

    max_rows, when given, stops reading after that many rows and discards the
    rest, whatever the query's own LIMIT says. The server stops the query after
    the query timeout; the whole call, including the row fetch, must also
    finish within the query timeout plus a 5 second grace.
    """
    _refuse_writes(cypher)
    driver = await get_driver()

    async def _fetch() -> list[dict[str, Any]]:
        async with _read_transaction(driver) as tx:
            result = await tx.run(cypher, params or {})
            if max_rows is None:
                return await result.data()
            rows: list[dict[str, Any]] = []
            async for record in result:
                rows.append(record.data())
                if len(rows) >= max_rows:
                    break
            return rows

    return await asyncio.wait_for(_fetch(), timeout=_client_deadline())


async def read_with_vector(
    cypher: str, embedding: list[float], params: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    p = dict(params or {})
    p["embedding"] = embedding
    return await read(cypher, p)
