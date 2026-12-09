"""Configuration for the Yochai Open KG MCP gateway.

All secrets come from environment variables — see .env.example. Nothing here
is ever written to the graph; the gateway is read-only by construction.
"""
from __future__ import annotations

import os

# --- Neo4j (read-only) -------------------------------------------------------
# Point this at a read-only database. Enterprise Edition: `ALTER DATABASE neo4j SET
# ACCESS READ ONLY`. Community Edition: `server.databases.read_only=neo4j` in
# neo4j.conf. The gateway never issues writes.
NEO4J_URI = os.getenv("NEO4J_YOCHAI_URI", "")
NEO4J_USER = os.getenv("NEO4J_YOCHAI_USERNAME", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_YOCHAI_PASSWORD", "")
NEO4J_DATABASE = os.getenv("NEO4J_YOCHAI_DATABASE", "neo4j")

# Keep the gateway's pool small so public traffic can never starve the
# connection budget of the production chat service sharing the instance.
NEO4J_MAX_POOL = int(os.getenv("GATEWAY_NEO4J_MAX_POOL", "12"))
NEO4J_QUERY_TIMEOUT_SECONDS = float(os.getenv("GATEWAY_NEO4J_QUERY_TIMEOUT_SECONDS", "10"))

# --- run_cypher resource limits ------------------------------------------------
# At most this many run_cypher calls run at once in one gateway process. A call
# that cannot get a slot within RUN_CYPHER_SLOT_WAIT_SECONDS is told to retry.
RUN_CYPHER_MAX_CONCURRENT = int(os.getenv("GATEWAY_RUN_CYPHER_MAX_CONCURRENT", "3"))
RUN_CYPHER_SLOT_WAIT_SECONDS = float(os.getenv("GATEWAY_RUN_CYPHER_SLOT_WAIT_SECONDS", "2"))
# Plan limits, from the planner's row estimates (see cypher_guard.plan_size_problems).
# Work: no plan operator may expect more rows than this. The largest label in the
# graph has about 2.6 million nodes, so a scan of any one label passes.
RUN_CYPHER_MAX_ESTIMATED_ROWS = float(os.getenv("GATEWAY_RUN_CYPHER_MAX_ESTIMATED_ROWS", "10000000"))
# Sorting: a full sort may not take in more rows than this. A sort holds node
# references and sort keys, so 100,000 rows stay small, while a sort of every
# SemanticUnit (360,000) or TextUnit (1 million) is refused.
RUN_CYPHER_MAX_SORTED_ROWS = float(os.getenv("GATEWAY_RUN_CYPHER_MAX_SORTED_ROWS", "100000"))
# Collecting: collect() and COLLECT subqueries may not take in more rows than this.
# The list leaves the server as one record. Whole SemanticUnit nodes carry a
# 1024-number embedding, so 1,000 of them are already tens of megabytes.
RUN_CYPHER_MAX_COLLECTED_ROWS = float(os.getenv("GATEWAY_RUN_CYPHER_MAX_COLLECTED_ROWS", "1000"))

# --- Embeddings (DeepInfra BGE-M3, 1024-dim) ---------------------------------
DEEPINFRA_API_URL = "https://api.deepinfra.com/v1/inference/BAAI/bge-m3"
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY", "")
EMBEDDING_DIMENSION = 1024

# --- Retrieval defaults (match production Yochai) ----------------------------
SIMILARITY_THRESHOLD = float(os.getenv("GATEWAY_SIMILARITY_THRESHOLD", "0.40"))
DEFAULT_LIMIT = int(os.getenv("GATEWAY_DEFAULT_LIMIT", "8"))
MAX_LIMIT = int(os.getenv("GATEWAY_MAX_LIMIT", "25"))  # hard cap on every tool's result count

# --- Deep links --------------------------------------------------------------
APP_URL = os.getenv("YOCHAI_APP_URL", "https://yochai.lightningstudios.ai")

# --- Gateway auth (free API keys) --------------------------------------------
# Comma-separated allowlist of accepted keys. When REQUIRE_API_KEY is false
# (default, for local dev) all requests are allowed.
REQUIRE_API_KEY = os.getenv("GATEWAY_REQUIRE_API_KEY", "false").lower() in {"1", "true", "yes"}
API_KEYS = {k.strip() for k in os.getenv("GATEWAY_API_KEYS", "").split(",") if k.strip()}

# --- HTTP server -------------------------------------------------------------
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))


def clamp_limit(requested: int | None) -> int:
    """Clamp any caller-supplied limit into [1, MAX_LIMIT]."""
    if not requested or requested < 1:
        return DEFAULT_LIMIT
    return min(int(requested), MAX_LIMIT)
