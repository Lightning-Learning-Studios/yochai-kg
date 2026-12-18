# Quickstart — connect your agent

The gateway speaks the **Model Context Protocol (MCP)**. Any MCP-capable agent
(Claude Desktop, Claude API, Cursor, your own) can use it as a toolset.

## Option A — hosted endpoint (recommended)

Point your client at the public Streamable-HTTP endpoint and (if enabled) pass your
free API key.

**Claude Desktop / MCP client config:**
```json
{
  "mcpServers": {
    "yochai-kg": {
      "type": "http",
      "url": "https://<gateway-host>/mcp",
      "headers": { "x-api-key": "YOUR_FREE_KEY" }
    }
  }
}
```

Get a free key: see the repo README ("Getting an API key").

## Option B — run it yourself

You'll need a Neo4j server (5.23 or later) that holds a copy of the graph, and a DeepInfra
key for query embeddings. The public graph runs on a self-hosted Neo4j 5 Community server,
and the gateway reaches it with a plain `bolt://` address. The gateway needs only Neo4j's
built-in vector and full-text indexes. It needs no plugins.

```bash
git clone https://github.com/Lightning-Learning-Studios/yochai-kg
cd yochai-kg
python -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env   # fill in NEO4J_* and DEEPINFRA_API_KEY
# stdio (Claude Desktop):
yochai-kg-gateway
# or hosted HTTP:
MCP_TRANSPORT=http PORT=8000 yochai-kg-gateway
```

**Claude Desktop (stdio) config:**
```json
{
  "mcpServers": {
    "yochai-kg": {
      "command": "yochai-kg-gateway",
      "env": { "NEO4J_YOCHAI_URI": "bolt://...", "NEO4J_YOCHAI_PASSWORD": "...", "DEEPINFRA_API_KEY": "..." }
    }
  }
}
```

## The tools

| Tool | Use it to… |
| --- | --- |
| `search_corpus(query, text_filter?, limit?)` | Find passages by meaning |
| `lookup_passage(reference)` | Get an exact passage (`bereishit_1_1`) |
| `get_commentaries_on(reference)` | Pull commentary on a base text |
| `get_connections(reference, kinds?)` | The full Sefaria/citation connection graph for a passage |
| `run_cypher(query, params?)` | Run your **own** read-only Cypher — traverse the graph freely |
| `list_texts(genre?)` | Browse the corpus |
| `search_concepts(query)` / `get_concept(id)` | Explore the ~17.6k canonical concepts |
| `get_concept_neighborhood(id, rel_types?)` | See how a concept relates to others |
| `get_concept_sources(id)` | Read the passages behind a concept |
| `get_prerequisites(id)` | Build a learning order (prerequisite DAG) |
| `get_temporal_neighbors(id)` | Place a concept chronologically |
| `list_galaxies()` / `browse_constellation(id?)` | Navigate the thematic map |
| `get_talmudic_structure(reference)` | Sugya + dialectical moves of a Talmud passage |
| `get_corridors_for_text(slug)` / `get_corridor(id)` | Walk a built learning sequence |
| `get_entities_in_passage(su_id, entity_types?)` | See who/what a passage mentions |
| `search_entities(query, entity_type?, entity_types?)` | Search the 2.5M-node extraction layer |
| `get_related_entities(entity_id, rel_types?, entity_types?)` | Entity-to-entity relations within texts |

## The free-query tool: `run_cypher`

`run_cypher(query, params?, limit?)` runs Cypher that you write. It is the way to reach
anything the curated tools do not cover. It has these limits:

| Limit | Behaviour |
| --- | --- |
| Shape | Send one read query that ends in `RETURN`. Writes, admin commands, `LOAD CSV`, `USE`, `EXPLAIN` and `PROFILE` are refused. The query runs in a read transaction. A trailing semicolon is fine. |
| Names | Give every `RETURN` value a name with `AS`, for example `RETURN g.name AS name`. If you leave a name out, the gateway adds one when it can. The added name is the value's own text, such as `g.name`. |
| Procedures and functions | Only `db.index.vector.queryNodes` and `db.index.fulltext.queryNodes` may be called. Only built-in Cypher functions may be used. |
| Size | A response holds at most 256 KB of JSON. The gateway stops reading at the row that would pass this size, and `truncated` is `true`. |
| Rows | You get at most `limit` rows. The default is 8 and the maximum is 25. A larger `LIMIT` inside your query does not raise the cap. When more rows exist, `truncated` is `true`. |
| Plan size | The gateway refuses a query before it runs if the database expects it to read more than 10 million rows. It also refuses a query that sorts more than 100,000 rows, or collects more than 1,000 rows into one list with `collect()` or a `COLLECT` subquery. Add a `LIMIT` before the sort or the `collect()`, or return properties instead of whole nodes. |
| Time | The database stops a query that runs longer than 10 seconds, and you get an `error`. |
| Load | At most 3 `run_cypher` calls run at the same time. If all 3 are busy for 2 seconds, you get a "busy, retry" `error`. Wait a few seconds and send the query again. |
| Access | There are no separate roles. Any caller that passes the gateway's API key check can use it. |

The response is `{row_count, rows, truncated, note}`, or `{error}` when the query is refused or fails.
An error from the database keeps its Neo4j status code, for example `Neo.ClientError.Statement.SyntaxError`.
Words such as `set` or `delete` inside a string or a parameter value are fine. They are
also fine as a map key or a name, for example `{set: 1}`. They are refused when they are
a clause of the query.

```cypher
MATCH (c:Constellation)-[:IN_GALAXY]->(g:Galaxy)
RETURN g.name AS galaxy, count(c) AS constellations
ORDER BY constellations DESC
```

The [Cypher cookbook](./cypher-cookbook.md) has more examples that work with `run_cypher`.

`run_cypher` reads raw nodes and applies no filtering of its own beyond the limits above.
The curated entity tools (`search_entities`, `get_entities_in_passage`,
`get_related_entities`) may hide some entity types by default. `run_cypher` does not, so
rows of every entity type can appear, including types with empty names. Add your own
`WHERE` clause if you want a filtered view.

## A first conversation

> "Use yochai-kg to find three passages on *teshuvah* (repentance), then show me one
> concept that develops the idea and what you'd need to understand first."

A capable agent will `search_corpus("teshuvah repentance")`, `search_concepts("teshuvah")`,
`get_concept_neighborhood(...)`, and `get_prerequisites(...)` — and cite each passage with its
deep link. For repeatable, high-quality outputs (a dvar torah, a source sheet, a learning
outline), load a **skill** from [`/skills`](../skills/README.md).

> Everything returned is derived study material with a link back to the source. Verify against
> the primary text. This is a chavruta, not a posek — see [disclaimer.md](./disclaimer.md).

## Yochai Create

Use the authenticated HTTP endpoint from the [Yochai API guide](https://yochai-kg-access-613409150384.us-east1.run.app/docs).
In Yochai Settings, open API Access. If your key only reads the graph, select **Enable Create access**.
Update the private MCP configuration with the new key and reconnect.
Keep the key out of chat and source control. It can act as your account.

Try asking your agent to save a private skill from a recent lesson and show you a preview with another passage.

| Tool | Purpose |
| --- | --- |
| `list_my_skills` | Find your drafts and published skills. |
| `get_skill` | Read a skill and its current version. |
| `create_skill` | Save a private draft. Use the same request UUID when you retry the same save. |
| `update_skill` | Save a complete revision with the expected version ID. This withdraws pending review. |
| `run_skill` | Create a run record and get the instructions for a preview in your agent. |
| `get_run_status` | Check the run and any recorded output. |
| `submit_skill` | Request confirmation for a specific version and submit it for review. |
| `get_submission_status` | Check the review history and feedback. |

Yochai chat provides the input for a recorded run. A local preview uses the agent and leaves the run record unchanged.
Check the draft before you confirm submission. Use a client that shows MCP confirmation forms to you.
If your client cannot request confirmation, submit from **My Skills** in Yochai. A reviewer decides whether to publish the version.

The gateway registers these tools on the HTTP server when `GATEWAY_REQUIRE_API_KEY=true`.
Each call needs a personal key. Static allowlist keys cannot access Create.
The gateway sends the key to the documented Create API host. The API checks account permissions for each request.
