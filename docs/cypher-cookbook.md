# Cypher Cookbook

These are read-only queries behind the gateway tools. You can send each one to the hosted
gateway with the `run_cypher` tool, or run it on your own copy of the graph.

Each block is one query. Every `RETURN` value has a name, given with `AS`. The gateway
adds missing names when it can, but named values always work. See
[quickstart-mcp.md](./quickstart-mcp.md#the-free-query-tool-run_cypher) for the limits of
`run_cypher`.

> Make the database read-only first. On Neo4j Enterprise Edition, run
> `ALTER DATABASE neo4j SET ACCESS READ ONLY;`. On Community Edition, which has no
> `ALTER DATABASE`, set `server.databases.read_only=neo4j` in `neo4j.conf` and restart.

### Semantic passage search (what `search_corpus` runs)
```cypher
CALL db.index.vector.queryNodes('semantic_unit_embeddings', 8, $embedding)
YIELD node AS su, score AS similarity
WHERE similarity > 0.40
MATCH (su)-[:BELONGS_TO]->(t:Text)
RETURN su.canonical_ref AS ref, t.title AS text, su.english_text AS en, similarity
ORDER BY similarity DESC
```
`$embedding` is a 1024-number BGE-M3 vector of the query. The gateway's `search_corpus`
tool makes it for you. With `run_cypher` you must supply it as a parameter.

### Exact passage by reference
```cypher
MATCH (tu:TextUnit) WHERE toLower(tu.canonical_id) = 'bavli-berakhot_5_1'
MATCH (tu)-[:BELONGS_TO]->(t:Text)
RETURN tu.hebrew_text AS hebrew, tu.english_text AS english, t.title AS title
```
No row can mean that the id belongs to a second copy. Then `tu.copy_of` names the visible passage.

### Concept neighborhood (typed relations)
```cypher
MATCH (c:CanonicalConcept {canonical_id:'cluster_15840'})-[r:CANONICAL_REL]-(nbr:CanonicalConcept)
WITH nbr, coalesce(r.relationship_type, r.type) AS rel_type, r.confidence AS conf
RETURN rel_type, nbr.name AS neighbor, conf ORDER BY conf DESC LIMIT 20
```

### Prerequisite DAG (learning order)
```cypher
MATCH (p:CanonicalConcept)-[:PREREQUISITE]->(c:CanonicalConcept {canonical_id:'cluster_15840'})
RETURN p.name AS name, p.difficulty AS difficulty   // study these first
```

### The thematic map: galaxies
```cypher
MATCH (g:Galaxy)
RETURN g.name AS name, g.great_question AS great_question, g.constellation_count AS constellations
ORDER BY g.galaxy_id
```

### The thematic map: concepts in one constellation
```cypher
MATCH (c:CanonicalConcept)-[:IN_CONSTELLATION]->(con:Constellation {constellation_id:$id})
RETURN c.name AS name, c.difficulty AS difficulty ORDER BY c.is_keystone DESC
```

### Commentaries on a base text
```cypher
MATCH (comm:TextUnit)-[r:CONNECTS_TO {kind:'comments_on'}]->(b:TextUnit)
WHERE r.base_text_slug = 'bavli-berakhot'
MATCH (comm)-[:BELONGS_TO]->(t:Text)
RETURN DISTINCT t.title AS commentary, comm.english_text AS english LIMIT 20
```

### Entities in a passage
```cypher
MATCH (su:SemanticUnit {su_id:$su_id})<-[m:MENTIONED_IN]-(e:Entity)
RETURN e.entity_type AS type, e.name AS name, e.description AS description
ORDER BY m.importance DESC
```

See [schema.md](./schema.md) for the full label/relationship/property inventory.
