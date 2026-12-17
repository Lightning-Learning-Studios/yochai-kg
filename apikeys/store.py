"""Supabase-backed store for API key requests (PostgREST via httpx).

Uses the service-role key, so it bypasses RLS. Never expose the service-role key
to clients — this runs server-side only.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
import time

import httpx

log = logging.getLogger(__name__)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
TABLE = "yochai_kg_api_keys"

_TIMEOUT = 10.0


def _headers(extra: dict | None = None) -> dict:
    h = {
        "apikey": SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    if extra:
        h.update(extra)
    return h


def _base() -> str:
    return f"{SUPABASE_URL}/rest/v1/{TABLE}"


def configured() -> bool:
    return bool(SUPABASE_URL and SERVICE_ROLE_KEY)


def new_key() -> str:
    return "yk_" + secrets.token_hex(24)


async def create_request(email: str, name: str | None, intended_use: str | None) -> dict:
    """Insert a pending key request and return the created row."""
    payload = {"email": email, "name": name, "intended_use": intended_use, "api_key": new_key(), "status": "pending"}
    async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
        r = await c.post(_base(), headers=_headers({"Prefer": "return=representation"}), json=payload)
        r.raise_for_status()
        return r.json()[0]


async def set_status(request_id: str, status: str, decided_by: str | None = None, slack_ts: str | None = None) -> dict | None:
    patch: dict = {"status": status}
    if status in ("active", "denied"):
        patch["decided_at"] = "now()"
        patch["decided_by"] = decided_by
    if slack_ts:
        patch["slack_ts"] = slack_ts
    async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
        r = await c.patch(f"{_base()}?id=eq.{request_id}", headers=_headers({"Prefer": "return=representation"}), json=patch)
        r.raise_for_status()
        rows = r.json()
        return rows[0] if rows else None


# --- key validation -------------------------------------------------------------
# The key never goes into a web address. The gateway hashes it here and sends only
# the SHA-256 hash, in a POST body, to validate_yochai_kg_api_key()
# (migrations/004_api_key_hash.sql). Upstream request logs record addresses, not
# bodies, and the hash cannot be turned back into a key.
VALIDATE_RPC = "validate_yochai_kg_api_key"
# Results are cached in memory by hash, so a busy key costs one lookup a minute.
# A revoked key therefore keeps working for at most _CACHE_TTL_OK seconds.
_CACHE_TTL_OK = 60.0
_CACHE_TTL_MISS = 10.0
_CACHE_MAX = 4096
_cache: dict[str, tuple[float, str | None]] = {}  # key hash -> (expires at, key id or None)


class KeyLookupUnavailable(Exception):
    """The key store could not answer. The caller should reply 503, not 401."""


def key_hash(api_key: str) -> str:
    """Lowercase hex SHA-256 of the key; matches the database's key_hash column."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def clear_cache() -> None:
    _cache.clear()


def _cache_put(digest: str, key_id: str | None) -> None:
    if len(_cache) >= _CACHE_MAX:
        now = time.monotonic()
        for k in [k for k, (exp, _) in _cache.items() if exp <= now]:
            _cache.pop(k, None)
        while len(_cache) >= _CACHE_MAX:  # still full: drop the oldest entries
            _cache.pop(next(iter(_cache)))
    ttl = _CACHE_TTL_OK if key_id else _CACHE_TTL_MISS
    _cache[digest] = (time.monotonic() + ttl, key_id)


async def validate_key(api_key: str) -> str | None:
    """Return the key's row id if the key exists and is active, else None.

    Raises KeyLookupUnavailable when the key store cannot answer. Log lines and
    errors name only the HTTP status or the error type, never the key, its hash
    or the request address.

    Usage stats are NOT written here; the caller reports each request through
    record_usage_soon() once the response status and latency are known.
    """
    if not api_key or not configured():
        return None
    digest = key_hash(api_key)
    hit = _cache.get(digest)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.post(
                f"{SUPABASE_URL}/rest/v1/rpc/{VALIDATE_RPC}",
                headers=_headers(),
                json={"p_key_hash": digest},
            )
    except httpx.HTTPError as e:
        log.error("key lookup failed: %s", type(e).__name__)
        raise KeyLookupUnavailable from None
    if r.status_code != 200:
        if r.status_code == 404:
            log.error("key lookup failed: %s is missing; apply migrations/004_api_key_hash.sql", VALIDATE_RPC)
        else:
            log.error("key lookup failed: HTTP %s", r.status_code)
        raise KeyLookupUnavailable
    try:
        # PostgREST answers a scalar function with the bare JSON value: an id or null.
        key_id = r.json() if r.content.strip() else None
    except ValueError:
        log.error("key lookup failed: response is not JSON")
        raise KeyLookupUnavailable from None
    key_id = key_id if isinstance(key_id, str) and key_id else None
    _cache_put(digest, key_id)
    return key_id


# --- usage tracking -----------------------------------------------------------
# One call per authenticated /mcp request. The RPC (migrations/002_api_usage.sql)
# bumps request_count + last_used_at in one atomic UPDATE and appends a
# metadata-only row to yochai_kg_api_usage. Never stores tool arguments or results.
USAGE_RPC = "record_yochai_kg_api_usage"
_USAGE_TIMEOUT = 5.0
_pending: set[asyncio.Task] = set()  # strong refs so tasks are not GC'd mid-flight


async def record_usage(
    key_id: str,
    *,
    http_method: str,
    rpc_method: str | None = None,
    tool_name: str | None = None,
    client_name: str | None = None,
    session_id: str | None = None,
    status_code: int | None = None,
    latency_ms: int | None = None,
) -> None:
    """Record one request against a key. Swallows every error: usage stats must
    never affect the request they describe."""
    if not key_id or not configured():
        return
    body = {
        "p_key_id": key_id,
        "p_http_method": http_method,
        "p_rpc_method": rpc_method,
        "p_tool_name": tool_name,
        "p_client_name": client_name,
        "p_session_id": session_id,
        "p_status_code": status_code,
        "p_latency_ms": latency_ms,
    }
    try:
        async with httpx.AsyncClient(timeout=_USAGE_TIMEOUT) as c:
            r = await c.post(f"{SUPABASE_URL}/rest/v1/rpc/{USAGE_RPC}", headers=_headers(), json=body)
            if r.status_code == 404:
                # RPC not deployed yet (migration pending): keep last_used_at fresh as before.
                await c.patch(
                    f"{_base()}?id=eq.{key_id}",
                    headers=_headers({"Prefer": "return=minimal"}),
                    json={"last_used_at": "now()"},
                )
            elif r.status_code >= 300:
                log.warning("usage record failed: %s %s", r.status_code, r.text[:200])
    except Exception as e:  # noqa: BLE001 — best-effort by design
        # The error type only: some httpx errors quote the request address.
        log.warning("usage record error: %s", type(e).__name__)


def record_usage_soon(key_id: str, **fields) -> None:
    """Fire-and-forget wrapper around record_usage()."""
    try:
        task = asyncio.get_running_loop().create_task(record_usage(key_id, **fields))
    except RuntimeError:  # no running loop
        return
    _pending.add(task)
    task.add_done_callback(_pending.discard)
