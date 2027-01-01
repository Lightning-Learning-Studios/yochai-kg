"""Read-only query functions over the Yochai knowledge graph.

Each function returns plain JSON-serializable data. All Cypher here is read-only
and parameterized; result counts are clamped by config.clamp_limit. The graph
schema (node labels, edge types, properties) is documented in docs/schema.md.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from neo4j.exceptions import DriverError, Neo4jError

from . import config, restored
from . import cypher_guard as guard
from .embeddings import embed_query
from .neo4j_client import EXPLAIN_PREFIX, explain, read, read_capped, read_with_vector

logger = logging.getLogger(__name__)

# Largest run_cypher response, measured as serialized JSON.
MAX_RESPONSE_BYTES = 256 * 1024


def _deep_link(anchor: str | None) -> str | None:
    if not anchor:
        return None
    return f"{config.APP_URL}/p/{anchor}"


def _reference(row: dict[str, Any]) -> str | None:
    """Build a human citation. SemanticUnits have empty canonical_ref/section_label
    across the corpus, so derive one: Talmud → 'Berakhot, Daf 2a'; verse-structured
    texts → 'Bereishit 1:1' (from a clean <slug>_<ch>_<v> anchor); else the title.
    The anchor/deep_link always carries the precise, authoritative location."""
    title = row.get("text_title") or row.get("text_slug")
    if row.get("daf_label"):
        return f"{title}, {row['daf_label']}"
    if row.get("canonical_ref"):
        return row["canonical_ref"]
    if row.get("section_label"):
        return row["section_label"]
    slug = row.get("text_slug") or ""
    anchor = row.get("first_anchor_id") or ""
    m = re.match(rf"^{re.escape(slug)}_(\d+)_(\d+)$", anchor)
    if m:
        return f"{title} {m.group(1)}:{m.group(2)}"
    return title


def _passage(row: dict[str, Any]) -> dict[str, Any]:
    """Shape a SemanticUnit row into a public passage object."""
    return {
        "su_id": row.get("su_id"),
        "reference": _reference(row),
        "text_slug": row.get("text_slug"),
        "text_title": row.get("text_title"),
        "author": row.get("text_author"),
        "genre": row.get("genre"),
        "era": row.get("era"),
        "hebrew": row.get("hebrew_text"),
        "english": row.get("english_text"),
        "anchor": row.get("first_anchor_id"),
        "deep_link": _deep_link(row.get("first_anchor_id")),
        "similarity": round(row["similarity"], 4) if row.get("similarity") is not None else None,
        **_licence(row.get("english_licences")),
    }


def _licence(units: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Credit lines that the licence of an English translation requires. Absent when none is required."""
    lines: list[str] = []
    for u in units or []:
        line = " ".join(x for x in ((u.get("credit") or "").strip(), u.get("url")) if x)
        if u.get("credit") and line not in lines:
            lines.append(line)
    return {"english_credit": lines} if lines else {}


# Many SemanticUnits have a blank english_text/hebrew_text PROPERTY even though the
# text exists on their constituent verses (a denormalization gap). Reconstruct from
# the verses when the property is empty, so a passage is never returned blank.
# (Phantom SUs — no verses, no anchor — are excluded upstream via the anchor guard.)
_SU_FIELDS = """
       su.su_id AS su_id,
       CASE WHEN coalesce(su.english_text,'') <> '' THEN su.english_text
            ELSE trim(reduce(s = '', x IN [(vtu:TextUnit)-[:IN_UNIT]->(su) WHERE coalesce(vtu.english_text,'') <> '' | vtu.english_text] | s + ' ' + x)) END AS english_text,
       CASE WHEN coalesce(su.hebrew_text,'') <> '' THEN su.hebrew_text
            ELSE trim(reduce(s = '', x IN [(vtu:TextUnit)-[:IN_UNIT]->(su) WHERE coalesce(vtu.hebrew_text,'') <> '' | vtu.hebrew_text] | s + ' ' + x)) END AS hebrew_text,
       su.canonical_ref AS canonical_ref, su.section_label AS section_label,
       su.daf_label AS daf_label,
       su.first_anchor_id AS first_anchor_id, su.last_anchor_id AS last_anchor_id,
       su.text_slug AS text_slug, su.genre AS genre, su.era AS era,
       t.title AS text_title, t.author AS text_author,
       [(vtu:TextUnit)-[:IN_UNIT]->(su) WHERE vtu.en_attribution IS NOT NULL
        | {credit: vtu.en_attribution, url: vtu.en_license_url}] AS english_licences
"""


async def search_corpus(query: str, text_filter: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Semantic search over the corpus' semantic units (vector ANN, BGE-M3)."""
    n = config.clamp_limit(limit)
    vec = await embed_query(query)

    if text_filter:
        # Exact cosine scan scoped to one text — avoids cross-text leakage.
        # `first_anchor_id <> ''` excludes phantom SUs (empty, anchorless, unlinkable).
        cypher = f"""
        MATCH (su:SemanticUnit)-[:BELONGS_TO]->(t:Text)
        WHERE toLower(su.text_slug) = toLower($slug) AND su.embedding IS NOT NULL
          AND coalesce(su.first_anchor_id,'') <> '' AND {restored.well_filed_group("su")}
        WITH su, t, vector.similarity.cosine(su.embedding, $embedding) AS similarity
        WHERE similarity > $threshold
        RETURN {_SU_FIELDS}, similarity
        ORDER BY similarity DESC LIMIT $n
        """
        rows = await read_with_vector(cypher, vec, {"slug": text_filter, "threshold": config.SIMILARITY_THRESHOLD, "n": n})
    else:
        # Over-fetch the ANN pool so the phantom guard doesn't starve the result count.
        cypher = f"""
        CALL db.index.vector.queryNodes('semantic_unit_embeddings', $pool, $embedding)
        YIELD node AS su, score AS similarity
        WHERE similarity > $threshold AND coalesce(su.first_anchor_id,'') <> ''
          AND {restored.well_filed_group("su")}
        MATCH (su)-[:BELONGS_TO]->(t:Text)
        RETURN {_SU_FIELDS}, similarity
        ORDER BY similarity DESC LIMIT $n
        """
        rows = await read_with_vector(cypher, vec, {"pool": max(n * 4, 40), "threshold": config.SIMILARITY_THRESHOLD, "n": n})

    return {"query": query, "text_filter": text_filter, "count": len(rows), "passages": [_passage(r) for r in rows]}


async def _unit_ids(reference: str, cap: int = restored.MAX_VERSES) -> list[str]:
    """TextUnit ids for a passage id, an id the passage had before it moved, or a semantic unit id.

    The id of a second copy gives the visible passage."""
    ref = reference.strip().replace(" ", "_").replace(":", "_")
    for cid in dict.fromkeys((ref, ref.lower())):
        rows = await read("MATCH (tu:TextUnit {canonical_id: $cid}) RETURN tu.canonical_id AS id, "
                          "coalesce(tu.copy_of, tu.twin_canonical_id) AS twin", {"cid": cid})
        if rows:
            return [rows[0].get("twin") or rows[0]["id"]]
    rows = await read(f"{_VISIBLE_GROUPS} MATCH (su)<-[:IN_UNIT]-(tu:TextUnit) "
                      f"WHERE {restored.well_filed_unit('tu')} "
                      "RETURN DISTINCT tu.canonical_id AS id LIMIT 400", {"su": reference.strip()})
    if not rows:
        rows = await read("MATCH (tu:TextUnit {former_canonical_id: $cid}) "
                          "RETURN tu.canonical_id AS id LIMIT 400", {"cid": ref.lower()})
    return sorted((r["id"] for r in rows), key=restored.natural)[:cap]


# The group with this id. For a second copy: the visible groups that hold its passages.
_VISIBLE_GROUPS = ("MATCH (asked:SemanticUnit {su_id: $su}) "
                   "UNWIND CASE WHEN asked.copy_of IS NULL THEN [asked.su_id] ELSE [] + asked.copy_of END AS shown_id "
                   "MATCH (su:SemanticUnit {su_id: shown_id})")


async def _visible_id(reference: str) -> str:
    """The id of the visible passage for the id of a second copy. Any other reference stays as it is, in lower case."""
    ref = reference.strip().lower()
    rows = await read("MATCH (tu:TextUnit {canonical_id: $cid}) RETURN tu.copy_of AS twin", {"cid": ref})
    return (rows[0].get("twin") if rows else None) or ref


async def lookup_passage(reference: str) -> dict[str, Any]:
    """Resolve an exact passage by slug-style reference (e.g. 'bereishit 1:1',
    'bavli-berakhot_5_1'). English book-name resolution (e.g. 'Genesis 1:1') is a
    planned enhancement; for now pass the slug or canonical id."""
    ref = reference.strip()
    canonical_id = ref.replace(" ", "_").replace(":", "_").lower()
    fields = """
    OPTIONAL MATCH (tu)-[:IN_UNIT]->(su:SemanticUnit)
    OPTIONAL MATCH (tu)-[:BELONGS_TO]->(t:Text)
    WITH tu, su, t WHERE t IS NOT NULL OR tu.copy_of IS NOT NULL
    RETURN tu.canonical_id AS canonical_id, tu.english_text AS english_text,
           tu.hebrew_text AS hebrew_text, tu.text_slug AS text_slug,
           t.title AS text_title, t.author AS text_author,
           su.su_id AS su_id, su.canonical_ref AS canonical_ref, coalesce(tu.copy_of, tu.twin_canonical_id) AS twin,
           tu.en_attribution AS en_attribution, tu.en_license_url AS en_license_url
    ORDER BY canonical_id, su_id LIMIT 1
    """
    exact = f"MATCH (tu:TextUnit {{canonical_id: $cid}}) {fields}"
    rows = await read(exact, {"cid": canonical_id})
    moved = False
    if not rows:
        # Both conditions read every passage on a graph with no index on them, so 1 pass covers both.
        rows = await read("MATCH (tu:TextUnit) WHERE tu.former_canonical_id = $cid "
                          f"OR toLower(tu.canonical_id) = $cid {fields}", {"cid": canonical_id})
        moved = bool(rows) and rows[0]["canonical_id"].lower() != canonical_id
    if rows and rows[0].get("twin"):
        # Resolve both direct and former IDs without returning a misfiled copy.
        rows = await read(exact, {"cid": rows[0]["twin"]})
        if rows and rows[0].get("twin"):
            rows = []
        moved = True
    if not rows:
        return {"reference": reference, "found": False, "hint": "Pass a slug-style ref like 'bereishit_1_1' or 'bavli-berakhot_5_1'."}
    r = rows[0]
    return {
        "reference": reference, "found": True,
        "canonical_id": r["canonical_id"], "text_slug": r["text_slug"],
        "text_title": r["text_title"], "author": r["text_author"],
        "reference_label": r.get("canonical_ref"),
        "hebrew": r["hebrew_text"], "english": r["english_text"],
        "deep_link": _deep_link(r["canonical_id"]),
        **_licence([{"credit": r.get("en_attribution"), "url": r.get("en_license_url")}]),
        **({"moved_from": canonical_id} if moved else {}),
    }


_CONCEPT_FIELDS = """
       c.canonical_id AS canonical_id, c.name AS name, c.name_hebrew AS name_hebrew,
       c.one_line_definition AS one_line_definition, c.description AS description,
       c.question AS question, c.gateway_insight AS gateway_insight,
       c.difficulty AS difficulty, c.domain AS domain, c.is_keystone AS is_keystone
"""


async def search_concepts(query: str, limit: int | None = None) -> dict[str, Any]:
    """Find canonical concepts by semantic similarity (vector) over ~17.6k concepts."""
    n = config.clamp_limit(limit)
    vec = await embed_query(query)
    cypher = f"""
    CALL db.index.vector.queryNodes('canonical_concept_embeddings', $n, $embedding)
    YIELD node AS c, score AS similarity
    RETURN {_CONCEPT_FIELDS}, similarity
    ORDER BY similarity DESC LIMIT $n
    """
    rows = await read_with_vector(cypher, vec, {"n": n})
    for r in rows:
        r["similarity"] = round(r["similarity"], 4)
    return {"query": query, "count": len(rows), "concepts": rows}


async def get_concept(canonical_id: str) -> dict[str, Any]:
    cypher = f"MATCH (c:CanonicalConcept {{canonical_id: $id}}) RETURN {_CONCEPT_FIELDS}, c.era_span AS era_span, c.traditions AS traditions, c.module_count AS module_count, c.book_count AS book_count LIMIT 1"
    rows = await read(cypher, {"id": canonical_id})
    return rows[0] if rows else {"canonical_id": canonical_id, "found": False}


async def get_concept_neighborhood(canonical_id: str, rel_types: list[str] | None = None, limit: int | None = None) -> dict[str, Any]:
    """Typed concept-to-concept neighbors via CANONICAL_REL.
    rel_types filters on: DEVELOPS, CONTRADICTS, RESONATES, EXEMPLIFIES,
    APPLIES_TO, ADDRESSES, SHARES_METHOD, CONTEXTUALIZES, COMMENTARY."""
    n = config.clamp_limit(limit)
    cypher = """
    MATCH (c:CanonicalConcept {canonical_id: $id})-[r:CANONICAL_REL]-(nbr:CanonicalConcept)
    WITH nbr, r, coalesce(r.relationship_type, r.type) AS rel_type
    WHERE $rel_types IS NULL OR rel_type IN $rel_types
    RETURN nbr.canonical_id AS canonical_id, nbr.name AS name,
           nbr.one_line_definition AS one_line_definition, nbr.difficulty AS difficulty,
           rel_type, r.confidence AS confidence, r.direction AS direction
    ORDER BY r.confidence DESC LIMIT $n
    """
    rows = await read(cypher, {"id": canonical_id, "rel_types": rel_types, "n": n})
    return {"canonical_id": canonical_id, "rel_types": rel_types, "count": len(rows), "neighbors": rows}


async def get_prerequisites(canonical_id: str, limit: int | None = None) -> dict[str, Any]:
    """Walk the prerequisite DAG. Returns concepts you should learn BEFORE this
    one (prerequisites) and concepts this one unlocks (next steps)."""
    n = config.clamp_limit(limit)
    prereqs = await read(
        "MATCH (p:CanonicalConcept)-[r:PREREQUISITE]->(c:CanonicalConcept {canonical_id:$id}) "
        "RETURN p.canonical_id AS canonical_id, p.name AS name, p.difficulty AS difficulty, r.confidence AS confidence "
        "ORDER BY r.confidence DESC LIMIT $n", {"id": canonical_id, "n": n})
    unlocks = await read(
        "MATCH (c:CanonicalConcept {canonical_id:$id})-[r:PREREQUISITE]->(d:CanonicalConcept) "
        "RETURN d.canonical_id AS canonical_id, d.name AS name, d.difficulty AS difficulty, r.confidence AS confidence "
        "ORDER BY r.confidence DESC LIMIT $n", {"id": canonical_id, "n": n})
    return {"canonical_id": canonical_id, "prerequisites": prereqs, "unlocks": unlocks}


async def list_galaxies() -> dict[str, Any]:
    """The 11 top-level thematic galaxies — the broadest map of the graph."""
    rows = await read(
        "MATCH (g:Galaxy) RETURN g.galaxy_id AS galaxy_id, g.name AS name, "
        "g.name_hebrew AS name_hebrew, g.great_question AS great_question, "
        "g.constellation_count AS constellation_count ORDER BY g.galaxy_id")
    return {"count": len(rows), "galaxies": rows}


async def browse_constellation(constellation_id: str | None = None, galaxy_id: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """With a constellation_id: return that constellation and its member concepts.
    Otherwise list constellations (optionally filtered by galaxy_id)."""
    n = config.clamp_limit(limit)
    if constellation_id:
        con = await read(
            "MATCH (con:Constellation {constellation_id:$id}) RETURN con.constellation_id AS constellation_id, "
            "con.name AS name, con.name_hebrew AS name_hebrew, con.fundamental_question AS fundamental_question, "
            "con.description AS description, con.gateway_insight AS gateway_insight, con.primary_domain AS primary_domain, "
            "con.galaxy_id AS galaxy_id, con.size AS size LIMIT 1", {"id": constellation_id})
        members = await read(
            "MATCH (c:CanonicalConcept)-[:IN_CONSTELLATION]->(con:Constellation {constellation_id:$id}) "
            "RETURN c.canonical_id AS canonical_id, c.name AS name, c.difficulty AS difficulty, c.is_keystone AS is_keystone "
            "ORDER BY c.is_keystone DESC, c.name LIMIT $n", {"id": constellation_id, "n": config.MAX_LIMIT})
        entry_points = await read(
            "MATCH (con:Constellation {constellation_id:$id})-[:ENTRY_POINT]->(c:CanonicalConcept) "
            "RETURN c.canonical_id AS canonical_id, c.name AS name, c.difficulty AS difficulty", {"id": constellation_id})
        bridges = await read(
            "MATCH (con:Constellation {constellation_id:$id})-[:BRIDGES]-(other:Constellation) "
            "RETURN DISTINCT other.constellation_id AS constellation_id, other.name AS name", {"id": constellation_id})
        return {"constellation": con[0] if con else None, "member_count": len(members),
                "concepts": members, "entry_points": entry_points, "bridges_to": bridges}
    where = "WHERE con.galaxy_id = $gid" if galaxy_id else ""
    rows = await read(
        f"MATCH (con:Constellation) {where} RETURN con.constellation_id AS constellation_id, con.name AS name, "
        "con.fundamental_question AS fundamental_question, con.galaxy_id AS galaxy_id, con.size AS size "
        "ORDER BY con.size DESC LIMIT $n", {"gid": galaxy_id, "n": n})
    return {"galaxy_id": galaxy_id, "count": len(rows), "constellations": rows}


async def get_commentaries_on(reference: str, limit: int | None = None) -> dict[str, Any]:
    """Commentary passages on a base text. Pass a base text slug (e.g.
    'bavli-berakhot') or a canonical id (e.g. 'bavli-berakhot_5_1')."""
    n = config.clamp_limit(limit)
    ref = await _visible_id(reference)
    cypher = f"""
    MATCH (comm:TextUnit)-[r:CONNECTS_TO {{kind:'comments_on'}}]->(b:TextUnit)
    WHERE (toLower(r.base_text_slug) = $ref OR toLower(b.canonical_id) = $ref OR toLower(b.text_slug) = $ref
           OR b.former_canonical_id = $ref)
      AND {restored.well_filed_unit("comm")}
    MATCH (comm)-[:BELONGS_TO]->(t:Text)
    RETURN DISTINCT comm.canonical_id AS canonical_id, comm.text_slug AS commentator_slug,
           t.title AS commentator_title, t.author AS author,
           comm.english_text AS english, comm.hebrew_text AS hebrew,
           b.canonical_id AS base_canonical_id,
           comm.en_attribution AS en_attribution, comm.en_license_url AS en_license_url
    LIMIT $n
    """
    rows = await read(cypher, {"ref": ref, "n": n})
    for r in rows:
        r["deep_link"] = _deep_link(r["canonical_id"])
        r.update(_licence([{"credit": r.pop("en_attribution", None), "url": r.pop("en_license_url", None)}]))
    return {"reference": reference, "count": len(rows), "commentaries": rows}


async def get_entities_in_passage(
    su_id: str, limit: int | None = None, entity_types: list[str] | None = None
) -> dict[str, Any]:
    """People, places, themes, concepts, etc. mentioned in a semantic unit.
    entity_types defaults to ORDINARY_ENTITY_TYPES; pass other types to opt in."""
    n = config.clamp_limit(limit)
    rows = await read(
        f"{_VISIBLE_GROUPS} MATCH (su)<-[m:MENTIONED_IN]-(e:Entity) "
        f"WHERE {_entity_filter('e')} "
        "WITH e, {importance: max(m.importance)} AS m "
        "RETURN e.entity_type AS type, e.name AS name, e.name_hebrew AS name_hebrew, "
        "e.description AS description, m.importance AS importance "
        "ORDER BY coalesce(m.importance, 0) DESC, e.entity_id LIMIT $n",
        {"su": su_id, "n": n, **_entity_params(entity_types)})
    return {"su_id": su_id, "count": len(rows), "entities": rows}


async def list_texts(genre: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """List corpus texts (optionally filtered by genre)."""
    n = config.clamp_limit(limit)
    # A text with the repair_quarantine mark has no passages, because its copy was removed.
    where = "WHERE t.repair_quarantine IS NULL" + (" AND t.genre = $genre" if genre else "")
    rows = await read(
        f"MATCH (t:Text) {where} RETURN t.slug AS slug, t.title AS title, t.genre AS genre, "
        "t.era AS era, t.author AS author ORDER BY t.title LIMIT $n", {"genre": genre, "n": n})
    return {"genre": genre, "count": len(rows), "texts": rows}


# ---------------------------------------------------------------------------
# Full-coverage tools — every node label and relationship type in the graph.
# ---------------------------------------------------------------------------

# entity_type values in the graph (largest first).
ENTITY_TYPES = [
    "teaching", "interpretive_claim", "tension", "theme", "concept", "question",
    "language_token", "citation", "object", "person", "value", "argument",
    "collective", "place",
]

# The entity tools return only these types unless a caller asks for others.
# citation, language_token and argument nodes carry an empty name (their
# content sits in other fields), so by default they would show as blank rows.
ORDINARY_ENTITY_TYPES = [
    "person", "collective", "place", "object", "concept", "value", "theme",
    "tension", "teaching", "question", "interpretive_claim",
]


def resolve_entity_types(entity_types: list[str] | None) -> list[str]:
    """The entity_type allow-list for a query: the caller's list (lower-cased,
    de-duplicated), or ORDINARY_ENTITY_TYPES when none is given."""
    if not entity_types:
        return list(ORDINARY_ENTITY_TYPES)
    out: list[str] = []
    for t in entity_types:
        t = str(t or "").strip().lower()
        if t and t not in out:
            out.append(t)
    return out or list(ORDINARY_ENTITY_TYPES)


def _entity_filter(var: str) -> str:
    """Cypher predicate shared by the entity tools. Needs $entity_types and
    $require_name. Merged-away duplicates are always skipped, and so are entities
    that lived only on removed copies of a text (repair_quarantine). Nameless rows are
    skipped unless the caller opted in to specific types."""
    return (
        f"{var}.entity_type IN $entity_types AND {var}.merged_into IS NULL "
        f"AND {var}.repair_quarantine IS NULL "
        f"AND (NOT $require_name OR coalesce({var}.name, '') <> '')"
    )


def _entity_params(entity_types: list[str] | None) -> dict[str, Any]:
    return {
        "entity_types": resolve_entity_types(entity_types),
        "require_name": not any(str(t or "").strip() for t in (entity_types or [])),
    }


_ENTITY_FIELDS = """e.entity_id AS entity_id, e.name AS name, e.name_hebrew AS name_hebrew,
               e.entity_type AS entity_type, e.description AS description,
               e.domain AS domain, e.text_slug AS text_slug"""


async def search_entities(
    query: str,
    entity_type: str | None = None,
    limit: int | None = None,
    entity_types: list[str] | None = None,
) -> dict[str, Any]:
    """Search the extraction layer (2.5M entities: people, places, themes, concepts,
    teachings, tensions, questions, …) by name/description. Optionally filter by
    entity_type, or by a list in entity_types (see ENTITY_TYPES); the default is
    ORDINARY_ENTITY_TYPES. This layer is LLM-extracted — rich evidence, not
    adjudicated truth."""
    n = config.clamp_limit(limit)
    words = [w for w in re.findall(r"[\w֐-׿]+", query) if len(w) > 1]
    # A single entity_type (the original parameter) wins over the list.
    params = _entity_params([entity_type] if entity_type else entity_types)

    async def _run(q: str):
        # Bound property reads on common words. Highly selective filters
        # can return fewer than n hits from this candidate pool.
        # One name can have an entity in each of hundreds of texts, all with the same
        # score. Keep 1 row for each name and type, the shared entity before the
        # entities of single texts, so repeats do not fill the answer.
        cypher = f"""
        CALL db.index.fulltext.queryNodes('entity_name_fulltext', $q, {{limit: $pool}}) YIELD node AS e, score
        WHERE {_entity_filter('e')}
        WITH e, score
        ORDER BY e.entity_id CONTAINS '|text|', score DESC, coalesce(e.text_count, 0) DESC, e.entity_id
        WITH CASE WHEN coalesce(e.name, '') = '' THEN e.entity_id ELSE toLower(e.name) END AS same_name,
             e.entity_type AS same_type, collect(e)[0] AS e, max(score) AS score, count(*) AS same
        RETURN {_ENTITY_FIELDS}, score, same - 1 AS more_with_this_name
        ORDER BY score DESC, entity_id LIMIT $n
        """
        return await read(cypher, {"q": q, "n": n, "pool": max(300, 10 * n), **params})

    async def _shared() -> list[dict[str, Any]]:
        # Ids of shared entities are "<name>|<type>". Read them directly, because hundreds
        # of entities with the same name can push the shared one out of the pool above.
        name = " ".join(query.lower().split())
        return await read(
            "MATCH (e0:Entity) WHERE e0.entity_id IN $ids "
            "OPTIONAL MATCH (hub:Entity {entity_id: e0.merged_into}) "
            f"WITH DISTINCT coalesce(hub, e0) AS e WHERE {_entity_filter('e')} "
            f"RETURN {_ENTITY_FIELDS}, null AS score ORDER BY entity_id LIMIT $n",
            {"ids": [f"{name}|{t}" for t in params["entity_types"]], "n": n, **params})

    # Require ALL terms first (precise name match, e.g. "Rabbi Akiva" → Rabbi Akiva,
    # not any "Rabbi …"); fall back to OR if that's too strict to return anything.
    rows = []
    if len(words) > 1:
        rows = await _run(" AND ".join(words))
    if not rows:
        rows = await _run(" ".join(words) or query)
    top = max((r.get("score") or 0 for r in rows), default=None)
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for r in [*({**s, "score": top} for s in await _shared()), *rows]:
        if "|text|" in r["entity_id"]:          # the id of a single-text entity names its text
            r["text_slug"] = r.get("text_slug") or r["entity_id"].rsplit("|", 1)[1]
        merged.setdefault(((r.get("name") or r["entity_id"]).lower(), r.get("entity_type") or ""), r)
    rows = list(merged.values())[:n]
    return {"query": query, "entity_type": entity_type, "count": len(rows), "entities": rows}


async def get_related_entities(
    entity_id: str,
    rel_types: list[str] | None = None,
    limit: int | None = None,
    entity_types: list[str] | None = None,
) -> dict[str, Any]:
    """Entity-to-entity relationships discovered within texts. rel_types filters on:
    DEVELOPS, CONTRADICTS, EXEMPLIFIES, APPLIES_TO, CONTEXTUALIZES, EQUIVALENT.
    entity_types filters the related entities; default ORDINARY_ENTITY_TYPES."""
    n = config.clamp_limit(limit)
    cypher = f"""
    MATCH (e0:Entity {{entity_id: $id}})
    OPTIONAL MATCH (s:Entity {{entity_id: e0.merged_into}})
    WITH coalesce(s, e0) AS e1
    OPTIONAL MATCH (s2:Entity {{entity_id: e1.merged_into}})
    WITH coalesce(s2, e1) AS e2
    OPTIONAL MATCH (s3:Entity {{entity_id: e2.merged_into}})
    WITH coalesce(s3, e2) AS e
    MATCH (e)-[r:DEVELOPS|CONTRADICTS|EXEMPLIFIES|APPLIES_TO|CONTEXTUALIZES|EQUIVALENT]-(o:Entity)
    WHERE ($rel_types IS NULL OR type(r) IN $rel_types)
      AND {_entity_filter('o')}
    RETURN o.entity_id AS entity_id, o.name AS name, o.entity_type AS entity_type,
           type(r) AS relationship, r.confidence AS confidence, r.evidence_count AS evidence_count
    ORDER BY coalesce(r.confidence, 0) DESC, entity_id, relationship LIMIT $n
    """
    rows = await read(cypher, {"id": entity_id, "rel_types": rel_types, "n": n, **_entity_params(entity_types)})
    return {"entity_id": entity_id, "count": len(rows), "related": rows}


async def get_talmudic_structure(reference: str) -> dict[str, Any]:
    """For a Talmudic passage, return its sugya (driving question, conclusion/maskana,
    type) and the ordered dialectical moves (question/answer/objection/proof, speaker,
    stratum). Pass a sugya_id or a TextUnit canonical_id (e.g. 'bavli-arakhin_3_1')."""
    ref = reference.strip()
    found = await restored.discussions(read, sugya_id=ref)
    if not found:
        found = await restored.discussions(read, reference=ref)
    if not found:
        found = await restored.discussions(read, verses=await _unit_ids(ref))
    if not found:
        return {"reference": reference, "found": False, "hint": "Pass a sugya_id or a Talmud TextUnit canonical_id like 'bavli-berakhot_5_1'."}
    main = found[0]
    inside = [d for d in found[1:] if d["part_of"] == main["id"]]
    out = {"reference": reference, "found": True, "sugya": _sugya(main),
           "move_count": len(main["moves"]), "moves": _moves(main)}
    if inside:
        out["discussions_inside"] = [{**_sugya(d), "moves": _moves(d)} for d in inside]
    others = [d["id"] for d in found if d["part_of"] is None and d is not main]
    if others:
        out["other_sugyot"] = others
    return out


def _sugya(d: dict[str, Any]) -> dict[str, Any]:
    return {
        "sugya_id": d["id"], "text_slug": d.get("text_slug"), "canonical_reference": d.get("reference"),
        "sugya_type": d.get("kind"), "driving_question": d.get("driving_question"),
        "driving_question_hebrew": d.get("driving_question_hebrew"), "mishnah_reference": d.get("mishnah_reference"),
        "conclusion_status": d.get("conclusion_status"), "maskana": d.get("conclusion"),
        **({"closing_line": d["closing_line"]} if d.get("closing_line") else {}),
    }


def _moves(d: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"sequence": m.get("step"), "move_type": m.get("move"), "marker": m.get("marker"),
             "marker_translation": m.get("marker_translation"), "speaker": m.get("speaker"),
             "stratum": m.get("layer"), "content_summary": m.get("summary")} for m in d["moves"]]


async def get_corridors_for_text(text_slug: str, limit: int | None = None) -> dict[str, Any]:
    """List the learning corridors built over a text, with their module count."""
    n = config.clamp_limit(limit)
    rows = await read(
        "MATCH (t:Text {slug: $slug})-[:HAS_CORRIDOR]->(c:Corridor) "
        "RETURN c.corridor_id AS corridor_id, c.title AS title, c.total_modules AS total_modules "
        "ORDER BY c.corridor_id LIMIT $n", {"slug": text_slug, "n": n})
    return {"text_slug": text_slug, "count": len(rows), "corridors": rows}


async def get_corridor(corridor_id: str, limit: int | None = None) -> dict[str, Any]:
    """A corridor's ordered learning modules (concept, domain, anchor quote). Modules
    are sequenced by module_number and linked LEADS_TO in study order. Modules that wait
    for review are left out, so a number can be missing."""
    n = max(config.clamp_limit(limit), config.MAX_LIMIT)
    rows = await read(
        "MATCH (c:Corridor {corridor_id: $id})-[:HAS_MODULE]->(m:CorridorModule) "
        f"WHERE {restored.reviewed('m')} "
        "RETURN m.module_id AS module_id, m.module_number AS module_number, m.concept_name AS concept_name, "
        "m.domain AS domain, m.anchor_quote AS anchor_quote, m.anchor_id AS anchor_id, m.stance AS stance "
        "ORDER BY m.module_number LIMIT $n", {"id": corridor_id, "n": n})
    for r in rows:
        r["deep_link"] = _deep_link(r.get("anchor_id"))
    return {"corridor_id": corridor_id, "module_count": len(rows), "modules": rows}


async def get_concept_sources(canonical_id: str, limit: int | None = None) -> dict[str, Any]:
    """The actual corpus passages that ground a canonical concept (via the modules
    that instantiate it). Use this to read the texts behind an abstract concept."""
    n = config.clamp_limit(limit)
    rows = await read(
        f"""
        MATCH (c:CanonicalConcept {{canonical_id: $id}})<-[:INSTANCE_OF]-(m:CorridorModule)-[:COVERS]->(su:SemanticUnit)
        WHERE coalesce(su.first_anchor_id,'') <> '' AND {restored.reviewed("m")} AND {restored.well_filed_group("su")}
        MATCH (su)-[:BELONGS_TO]->(t:Text)
        WITH DISTINCT su, t
        RETURN {_SU_FIELDS}, null AS similarity
        LIMIT $n
        """, {"id": canonical_id, "n": n})
    return {"canonical_id": canonical_id, "count": len(rows), "passages": [_passage(r) for r in rows]}


async def get_temporal_neighbors(canonical_id: str, limit: int | None = None) -> dict[str, Any]:
    """Chronological context: concepts that historically precede or follow this one
    (TEMPORAL_PRECEDES — distinct from the pedagogical PREREQUISITE order)."""
    n = config.clamp_limit(limit)
    precedes = await read(
        "MATCH (a:CanonicalConcept)-[:TEMPORAL_PRECEDES]->(c:CanonicalConcept {canonical_id:$id}) "
        "RETURN a.canonical_id AS canonical_id, a.name AS name, a.era_span AS era_span LIMIT $n", {"id": canonical_id, "n": n})
    follows = await read(
        "MATCH (c:CanonicalConcept {canonical_id:$id})-[:TEMPORAL_PRECEDES]->(b:CanonicalConcept) "
        "RETURN b.canonical_id AS canonical_id, b.name AS name, b.era_span AS era_span LIMIT $n", {"id": canonical_id, "n": n})
    return {"canonical_id": canonical_id, "earlier": precedes, "later": follows}


async def get_connections(reference: str, kinds: list[str] | None = None, limit: int | None = None) -> dict[str, Any]:
    """The Sefaria/citation connection graph for a passage. CONNECTS_TO links a
    TextUnit to related TextUnits with a `kind`: comments_on, 'Quoting Commentary',
    Midrash, Tanakh, Talmud, targum, Halakhah, Kabbalah, Musar, Chasidut, Responsa,
    'mesorat hashas', 'ein mishpat', quotation, reference, … Pass a canonical id
    ('bavli-berakhot_5_1') or a text slug; optionally filter by kinds."""
    n = config.clamp_limit(limit)
    ref = await _visible_id(reference)
    cypher = f"""
    MATCH (a:TextUnit)-[r:CONNECTS_TO]-(b:TextUnit)
    WHERE (toLower(a.canonical_id) = $ref OR toLower(a.text_slug) = $ref OR a.former_canonical_id = $ref)
      AND {restored.well_filed_unit("b")}
    WITH a, r, b, coalesce(r.kind, r.link_type, 'related') AS kind
    WHERE $kinds IS NULL OR kind IN $kinds
    MATCH (b)-[:BELONGS_TO]->(t:Text)
    RETURN kind, b.canonical_id AS target_id, b.text_slug AS target_slug,
           t.title AS target_title,
           CASE WHEN startNode(r) = a THEN 'outgoing' ELSE 'incoming' END AS direction
    LIMIT $n
    """
    rows = await read(cypher, {"ref": ref, "kinds": kinds, "n": n})
    for row in rows:
        row["deep_link"] = _deep_link(row.get("target_id"))
    return {"reference": reference, "count": len(rows), "connections": rows}


# ---------------------------------------------------------------------------
# The detailed study layer: arguments, quoted sources, terms and tensions.
# ---------------------------------------------------------------------------

_NO_PASSAGE = ("No passage has this id. Pass a canonical id such as 'bavli-berakhot_5_1', or an su_id "
               "from search_corpus.")


def _linked(rows: list[dict[str, Any]], of: str = "passage_id") -> list[dict[str, Any]]:
    return [{**r, "deep_link": _deep_link(r.get(of))} for r in rows]


async def _on_passage(reference: str, name: str, load, limit: int | None) -> dict[str, Any]:
    ids = await _unit_ids(reference)
    if not ids:
        return {"reference": reference, "found": False, "hint": _NO_PASSAGE}
    rows = _linked(await load(read, ids, config.clamp_limit(limit)))
    return {"reference": reference, "found": True, "passage_ids": ids, "count": len(rows), name: rows}


async def get_arguments(reference: str, limit: int | None = None) -> dict[str, Any]:
    """The arguments made in a passage: summary, premises, conclusion, rule, speaker."""
    return await _on_passage(reference, "arguments", restored.arguments, limit)


async def get_quoted_sources(reference: str, limit: int | None = None) -> dict[str, Any]:
    """The sources a passage quotes, checked against the cited text."""
    return await _on_passage(reference, "sources", restored.quoted_sources, limit)


async def get_tensions(reference: str, limit: int | None = None) -> dict[str, Any]:
    """The disagreements in a passage, with both sides where the graph has them."""
    return await _on_passage(reference, "tensions", restored.tensions, limit)


async def get_quoting_passages(reference: str, limit: int | None = None) -> dict[str, Any]:
    """Later passages that quote this passage."""
    ids = await _unit_ids(reference)
    if not ids:
        return {"reference": reference, "found": False, "hint": _NO_PASSAGE}
    rows, total = await restored.quoting_passages(read, ids, config.clamp_limit(limit))
    return {"reference": reference, "found": True, "passage_ids": ids, "total": total, "count": len(rows),
            "passages": _linked(rows, "canonical_id")}


async def search_terms(term: str, limit: int | None = None) -> dict[str, Any]:
    """A Hebrew or Aramaic term: meaning, forms, and passages that use it."""
    found, uses, near = await restored.term(read, term, config.clamp_limit(limit))
    if not found:
        return {"query": term, "found": False, "close_terms": near,
                "hint": "Pass 1 Hebrew or Aramaic term of 3 letters or more. Prefix letters are part of the term."}
    return {"query": term, "found": True, **found, "count": len(uses), "passages": _linked(uses, "canonical_id"),
            "close_terms": near}


_SLOTS: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None

BUSY_ERROR = ("The server is busy with other run_cypher queries. Retry in a few seconds.")
UNAVAILABLE_ERROR = "The graph database is not reachable right now. Retry in a minute."
_TIMEOUT_CODES = ("Neo.ClientError.Transaction.TransactionTimedOut",
                  "Neo.ClientError.Transaction.TransactionTimedOutClientConfiguration")
_POSITION_RE = re.compile(r"\s*\(line \d+, column \d+ \(offset: \d+\)\)")
_JAVA_CLASS_RE = re.compile(r"\b(?:[a-z_][\w$]*\.){2,}[A-Z][\w$]*(?:\.[A-Za-z_$][\w$]*)*(?::\s*)?")


def _slots() -> asyncio.Semaphore:
    """The process-wide run_cypher slots, made once per event loop.

    The gateway runs one event loop, so this is one semaphore for the process.
    """
    global _SLOTS
    loop = asyncio.get_running_loop()
    if _SLOTS is None or _SLOTS[0] is not loop:
        _SLOTS = (loop, asyncio.Semaphore(config.RUN_CYPHER_MAX_CONCURRENT))
    return _SLOTS[1]


def _row_bytes(row: dict[str, Any]) -> int:
    return len(json.dumps(row, default=str, ensure_ascii=False).encode("utf-8")) + 1


def _timeout_error() -> dict[str, Any]:
    return {"error": f"query timed out after {config.NEO4J_QUERY_TIMEOUT_SECONDS:g} seconds"}


def _public_error(e: BaseException) -> dict[str, Any]:
    """A short error for the caller. The full error goes to the server log only.

    Keeps the Neo4j status code and the first line of a client error message,
    without positions (they refer to the wrapped query), the gateway's cap
    parameter, or Java class names. Database and driver errors get a fixed
    message, so host names and internals never reach the caller.
    """
    if isinstance(e, TimeoutError):
        return _timeout_error()
    if isinstance(e, Neo4jError) and e.code:
        code = e.code
        if code in _TIMEOUT_CODES:
            return _timeout_error()
        if not code.startswith("Neo.ClientError."):
            return {"error": f"query failed ({code}). Retry later or simplify the query."}
        msg = (e.message or "").strip().split("\n", 1)[0]
        msg = _POSITION_RE.sub("", msg)
        msg = _JAVA_CLASS_RE.sub("", msg)
        msg = re.sub(r"\s{2,}", " ", msg).strip(" :")
        if guard.CAP_PARAM in msg or "CALL () {" in msg:
            msg = ""
        if len(msg) > 240:
            msg = msg[:237] + "..."
        return {"error": f"query failed ({code}): {msg}" if msg else f"query failed ({code})"}
    if isinstance(e, (DriverError, OSError)):
        return {"error": UNAVAILABLE_ERROR}
    return {"error": "query failed (internal error)"}


async def _plan_with_aliases(q: str, p: dict[str, Any]) -> tuple[str, str | None, dict[str, Any] | None] | dict[str, Any]:
    """Wrap and plan the query. Name any unnamed RETURN value the server reports.

    Returns (wrapped_query, query_type, plan), or an error dict.
    """
    wrapped = guard.wrap(q)
    columns: list[str] | None = None
    for _ in range(guard.MAX_ALIAS_FIXES + 1):
        try:
            query_type, plan, _cols = await explain(wrapped, p)
            return wrapped, query_type, plan
        except Neo4jError as e:
            offset = guard.alias_error_offset(e.message)
            if offset is None:
                raise
            if columns is None:
                # The same query without the wrapper gives the column names.
                _qt, _plan, columns = await explain(q, p)
            fixed = guard.add_alias(wrapped, offset - len(EXPLAIN_PREFIX), columns)
            if fixed is None:
                return {"error": guard.ALIAS_HELP}
            wrapped = fixed
    return {"error": guard.ALIAS_HELP}


async def _run_checked(q: str, p: dict[str, Any], n: int) -> dict[str, Any]:
    planned = await _plan_with_aliases(q, p)
    if isinstance(planned, dict):
        return planned
    wrapped, query_type, plan = planned
    problems = guard.plan_violations(query_type, plan)
    if problems:
        logger.info("run_cypher refused at plan check: %s", "; ".join(sorted(set(problems)))[:300])
        return {"error": guard.GENERIC_REFUSAL}
    too_big = guard.plan_size_problems(plan, config.RUN_CYPHER_MAX_ESTIMATED_ROWS,
                                       config.RUN_CYPHER_MAX_SORTED_ROWS, config.RUN_CYPHER_MAX_COLLECTED_ROWS)
    if too_big:
        logger.info("run_cypher refused at size check: %s", "; ".join(sorted(set(too_big)))[:300])
        return {"error": guard.SIZE_REFUSAL.format(rows=int(config.RUN_CYPHER_MAX_ESTIMATED_ROWS),
                                                   sorted=int(config.RUN_CYPHER_MAX_SORTED_ROWS),
                                                   collected=int(config.RUN_CYPHER_MAX_COLLECTED_ROWS))}
    rows, truncated, first_too_large = await read_capped(wrapped, p, n, MAX_RESPONSE_BYTES, _row_bytes)
    if first_too_large:
        return {"error": f"The first row is larger than {MAX_RESPONSE_BYTES // 1024} KB. "
                         "Return fewer or smaller values."}
    return {
        "row_count": len(rows),
        "rows": rows,
        "truncated": truncated,
        "note": "read-only result, capped",
    }


async def run_cypher(query: str, params: dict[str, Any] | None = None, limit: int | None = None) -> dict[str, Any]:
    """Run your OWN read-only Cypher and traverse the graph however you like — this
    is the raw doorway. Limits:
    - One read-only query that ends in RETURN. Writes, admin commands, LOAD CSV,
      USE, EXPLAIN and PROFILE are refused. The query runs in a READ session.
      A trailing semicolon is fine.
    - Names: name every RETURN value with AS (RETURN g.name AS name). When you
      do not, the gateway tries to add the names, using the value's own text.
    - Procedures: only db.index.vector.queryNodes and db.index.fulltext.queryNodes.
      Functions: only built-in Cypher functions (no plugin functions).
    - Rows: at most `limit` rows come back (default config.DEFAULT_LIMIT, hard
      maximum config.MAX_LIMIT). The cap holds even if your query has a larger
      LIMIT. When more rows exist, `truncated` is true.
    - Size: at most MAX_RESPONSE_BYTES (256 KB) of JSON. Reading stops at the
      row that would pass it, and `truncated` is true.
    - Plan size: a query that the planner expects to read more than
      config.RUN_CYPHER_MAX_ESTIMATED_ROWS rows, to sort more than
      config.RUN_CYPHER_MAX_SORTED_ROWS rows, or to collect more than
      config.RUN_CYPHER_MAX_COLLECTED_ROWS rows into one list (collect(), a
      COLLECT subquery), is refused before it runs.
    - Checks: a text check on the query without comments and string literals,
      then the main gate: the query is planned with EXPLAIN (nothing runs)
      inside a CALL subquery, and every plan operator, procedure and function
      must be on an allow-list. Only then does it run.
    - Time: the database stops the query after config.NEO4J_QUERY_TIMEOUT_SECONDS.
    - Load: at most config.RUN_CYPHER_MAX_CONCURRENT calls run at once. When all
      slots are busy for 2 seconds, the call returns a "busy, retry" error.
    - Scope: this tool reads raw nodes. It does not apply the entity-type default
      that the entity tools use (search_entities and the like), so rows of
      every entity type can appear, including nameless ones. Filter in your own
      Cypher if you need that.
    See docs/schema.md for every node label, relationship type, and property.
    (For semantic search use search_corpus — you can't easily pass a 1024-d
    vector here.)"""
    n = config.clamp_limit(limit)
    try:
        q = guard.strip_terminator(guard.normalize(query))
        if not q:
            return {"error": "query is empty"}
        guard.check_text(q)
        p = guard.check_params(params)
    except guard.QueryRefused as e:
        return {"error": str(e)}
    p[guard.CAP_PARAM] = n + 1  # one extra row tells us whether more exist

    slots = _slots()
    try:
        await asyncio.wait_for(slots.acquire(), timeout=config.RUN_CYPHER_SLOT_WAIT_SECONDS)
    except TimeoutError:
        return {"error": BUSY_ERROR}
    try:
        return await _run_checked(q, p, n)
    except Exception as e:
        # Every failure becomes a short, safe message for the caller; the full
        # error and traceback go to the server log.
        logger.warning("run_cypher failed: %s", type(e).__name__, exc_info=True)
        return _public_error(e)
    finally:
        slots.release()
