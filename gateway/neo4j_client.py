"""Read-only async Neo4j client for the gateway.

Defense in depth: the database itself should be in READ ONLY access mode, but
this client also refuses to send anything that looks like a write clause, so a
self-hoster who forgets the DB toggle still can't mutate the graph through the
gateway.
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase, Query

from . import config
from .cypher_guard import clean

logger = logging.getLogger(__name__)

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
    if _WRITE_CLAUSE.search(clean(cypher)):
        raise ValueError("Write/admin Cypher is not permitted through the gateway")


EXPLAIN_PREFIX = "EXPLAIN "


def _query(text: str) -> Query:
    """A query whose time limit the server enforces.

    The timeout must travel inside a Query object. A timeout= keyword on
    session.run() is sent to the server as a query parameter named timeout,
    and the server then applies no limit at all.
    """
    return Query(text, timeout=config.NEO4J_QUERY_TIMEOUT_SECONDS)


def _client_deadline() -> float:
    # A client-side backstop in case the server or network stalls.
    return config.NEO4J_QUERY_TIMEOUT_SECONDS + 5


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
        async with driver.session(
            database=config.NEO4J_DATABASE,
            default_access_mode="READ",
        ) as session:
            result = await session.run(_query(EXPLAIN_PREFIX + cypher), params or {})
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
    push the total size past max_bytes. Leaving the session then discards the
    rest; the server stops producing rows at that point (measured on a
    rehearsal server: a 214-million-row query closed 0.1 s after the last read).

    Returns (rows, truncated, first_row_too_large).
    """
    driver = await get_driver()

    async def _fetch() -> tuple[list[dict[str, Any]], bool, bool]:
        rows: list[dict[str, Any]] = []
        size = 0
        async with driver.session(
            database=config.NEO4J_DATABASE,
            default_access_mode="READ",
            fetch_size=1,
        ) as session:
            result = await session.run(_query(cypher), params or {})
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
        async with driver.session(
            database=config.NEO4J_DATABASE,
            default_access_mode="READ",
        ) as session:
            result = await session.run(_query(cypher), params or {})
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
