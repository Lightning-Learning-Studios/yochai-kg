"""Queries and shaping rules for the detailed study layer, shared by both servers.

This layer sits beside the older entity layer:

  Argument   (TextUnit)-[:HAS_ARGUMENT]->     an argument made in a passage
  Citation   (TextUnit)-[:HAS_CITATION]->     a source that a passage quotes
             (Citation)-[:CITES]->(TextUnit)  the passage it quotes, where it is known
  Term       (TextUnit)-[:USES_TERM]->        a Hebrew or Aramaic term, one node per term
  tension    Entity and its EXTRACTED_FROM    the 2 sides of a disagreement
  SugyaPart  -[:PART_OF]->(Sugya)             an extra discussion inside a mapped sugya

The graph gains data in steps. Every query here also works on a graph that does not have a label,
a relationship type or a property yet: the answer is then empty or a field is missing. It is never
an error. Each caller passes its own `read` function, so each server keeps its own limits.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

Read = Callable[[str, dict[str, Any]], Awaitable[list[dict[str, Any]]]]

# Citation checks a reader may see. A: the Hebrew quote is in the cited source. B: a probable match.
# F21R and F21C: a second check corrected or confirmed the cited source.
CITATION_TIERS = ("A", "B", "F21R", "F21C")
MAX_VERSES = 24            # verses read for one passage
POOL = 400                 # rows read before the final choice in Python


# --- marks on nodes ----------------------------------------------------------------
def reviewed(var: str) -> str:
    """Skip study steps that wait for a person's review."""
    return f"coalesce({var}.review_status, '') <> 'needs_review'"


def well_filed_unit(var: str) -> str:
    """Skip passages printed under the wrong book, and second copies of a passage. Each one names its twin."""
    return f"{var}.misfiled_book IS NULL AND {var}.copy_of IS NULL"


def well_filed_group(var: str) -> str:
    """Skip groups that hold only passages printed under the wrong book, and second copies of a group."""
    return f"coalesce({var}.misfiled_only, false) = false AND {var}.copy_of IS NULL"


def excerpt_of(var: str) -> str:
    """The start of the English. Left out when its licence asks for a credit line, which an excerpt
    does not carry; the caller then shows the Hebrew."""
    return f"CASE WHEN {var}.en_attribution IS NULL THEN left(coalesce({var}.english_text, ''), 320) ELSE '' END"


# --- small helpers -----------------------------------------------------------------
def natural(cid: str | None) -> tuple[tuple[int, int, str], ...]:
    """Reading order for graph ids: '..._9' comes before '..._10'."""
    return tuple((0, int(p), "") if p.isdecimal() else (1, 0, p) for p in str(cid or "").split("_"))


def clip(value: Any, limit: int) -> str | None:
    text = " ".join(str(value or "").split())
    if not text:
        return None
    if len(text) <= limit:
        return text
    return (text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") or text[: limit - 1]) + "…"


_NO_SPEAKER = {"stam", "anonymous", "anonymous editor", "unknown", "none", "n/a", "the text", "text"}


def speaker(value: Any) -> str | None:
    """A named speaker, or None for the anonymous voice of the text."""
    name = clip(value, 120)
    return None if not name or name.lower().strip(" .()") in _NO_SPEAKER else name


def _number(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _list(value: Any) -> list[Any]:
    if value in (None, ""):
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _by_text(rows: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    """1 passage from each text before a second from the same text. The texts with most hits lead."""
    rows = sorted(rows, key=lambda r: (-_number(r.get("total")), r.get("text_slug") or "", natural(r.get("canonical_id"))))
    groups: dict[Any, list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(r.get("text_slug"), []).append(r)
    out: list[dict[str, Any]] = []
    for depth in range(max((len(g) for g in groups.values()), default=0)):
        out.extend(g[depth] for g in groups.values() if len(g) > depth)
    return out[:n]


# --- ids that moved ----------------------------------------------------------------
# Some passages moved to the right book and got a new id. The old id stays in former_canonical_id.
MOVED_PROBE = "MATCH (tu:TextUnit) WHERE tu.former_canonical_id IS NOT NULL RETURN tu.canonical_id AS probe LIMIT 1"


# --- arguments ---------------------------------------------------------------------
ARGUMENTS = """
MATCH (tu:TextUnit)-[:HAS_ARGUMENT]->(a:Argument)
WHERE tu.canonical_id IN $ids AND coalesce(a.summary, '') <> ''
WITH DISTINCT a
RETURN a.argument_id AS id, a.summary AS summary, a.argument_type AS kind, a.hermeneutic_rule AS rule,
       a.premises AS premises, a.conclusion AS conclusion, a.attributed_to AS speaker,
       a.canonical_id AS canonical_id, a.position AS position
ORDER BY canonical_id, coalesce(position, 0), id LIMIT $pool
"""


async def arguments(read: Read, ids: list[str], n: int) -> list[dict[str, Any]]:
    rows = await read(ARGUMENTS, {"ids": ids[:MAX_VERSES], "pool": POOL})
    rows = sorted(rows, key=lambda r: (natural(r.get("canonical_id")), _number(r.get("position")), str(r["id"])))
    return [{
        "id": r["id"], "passage_id": r.get("canonical_id"), "summary": clip(r.get("summary"), 400),
        "kind": r.get("kind") or None, "rule": r.get("rule") or None, "speaker": speaker(r.get("speaker")),
        "premises": [p for p in (clip(x, 240) for x in _list(r.get("premises"))[:4]) if p],
        "conclusion": clip(r.get("conclusion"), 300),
    } for r in rows[:n]]


# --- sources a passage quotes ------------------------------------------------------
QUOTED_SOURCES = """
MATCH (tu:TextUnit)-[:HAS_CITATION]->(c:Citation)
WHERE tu.canonical_id IN $ids AND c.attribution_tier IN $tiers AND coalesce(c.target_reference, '') <> ''
WITH DISTINCT c
RETURN c.citation_id AS id, c.target_reference AS reference, c.target_text_snippet AS quote,
       c.citation_type AS kind, c.citation_purpose AS purpose, c.citation_formula AS formula,
       c.canonical_id AS canonical_id, c.position AS position, c.attribution_tier AS tier,
       [(c)-[r:CITES]->(t:TextUnit) | {id: t.canonical_id, rank: r.rank}] AS targets
ORDER BY canonical_id, coalesce(position, 0), id LIMIT $pool
"""


async def quoted_sources(read: Read, ids: list[str], n: int) -> list[dict[str, Any]]:
    rows = await read(QUOTED_SOURCES, {"ids": ids[:MAX_VERSES], "tiers": list(CITATION_TIERS), "pool": POOL})
    rows = sorted(rows, key=lambda r: (natural(r.get("canonical_id")), _number(r.get("position")), str(r["id"])))
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        same = (" ".join(str(r["reference"]).lower().split()), " ".join(str(r.get("quote") or "").split())[:60])
        if same in seen:
            continue
        seen.add(same)
        targets = [t for t in _list(r.get("targets")) if t.get("id")]
        targets.sort(key=lambda t: (_number(t.get("rank")), natural(t["id"])))
        out.append({
            "id": r["id"], "passage_id": r.get("canonical_id"), "reference": clip(r["reference"], 160),
            "quote": clip(r.get("quote"), 300), "kind": r.get("kind") or None, "purpose": r.get("purpose") or None,
            "formula": clip(r.get("formula"), 60), "target_id": targets[0]["id"] if targets else None,
            "probable": r.get("tier") == "B",
        })
        if len(out) >= n:
            break
    return out


# --- passages that quote this passage ----------------------------------------------
QUOTING_PASSAGES = f"""
MATCH (b:TextUnit)<-[:CITES]-(c:Citation)
WHERE b.canonical_id IN $ids AND c.attribution_tier IN $tiers
MATCH (tu:TextUnit)-[h:HAS_CITATION]->(c)
WHERE coalesce(h.primary, true) AND NOT tu.canonical_id IN $ids AND {well_filed_unit('tu')}
WITH tu, collect(c)[0] AS cite ORDER BY tu.canonical_id
WITH tu.text_slug AS text_slug, count(*) AS total, collect({{unit: tu, cite: cite}})[0..3] AS top
ORDER BY total DESC, text_slug LIMIT $texts
UNWIND top AS x
RETURN text_slug, total, x.unit.canonical_id AS canonical_id, x.cite.citation_type AS kind,
       x.cite.citation_purpose AS purpose, x.cite.target_text_snippet AS quote, x.cite.attribution_tier AS tier,
       {excerpt_of('x.unit')} AS english, left(coalesce(x.unit.hebrew_text, ''), 200) AS hebrew
"""
QUOTING_TEXTS = 100


async def quoting_passages(read: Read, ids: list[str], n: int) -> tuple[list[dict[str, Any]], int]:
    """(passages, how many passages quote these verses). The count covers the 100 texts that quote most."""
    rows = await read(QUOTING_PASSAGES,
                      {"ids": ids[:MAX_VERSES], "tiers": list(CITATION_TIERS), "texts": QUOTING_TEXTS})
    totals = {r.get("text_slug"): _number(r.get("total")) for r in rows}
    return _by_text(rows, n), sum(totals.values())


# --- terms -------------------------------------------------------------------------
_FINALS = str.maketrans({"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"})
_ABBREVIATION_MARKS = "׳״'\"`’”‘“"


def term_key(word: str) -> str:
    """The key of a Term node: no vowel points or marks, medial letters, lower case.

    This must stay equal to the rule that built the nodes, or a lookup finds nothing."""
    s = unicodedata.normalize("NFKD", word or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[־\-‐–]", " ", s)
    s = "".join(ch for ch in s if ch not in _ABBREVIATION_MARKS)
    s = re.sub(r"[\d_]", "", re.sub(r"[^\w\s]", "", s))
    return " ".join(s.split()).translate(_FINALS).lower()


TERM = """
MATCH (t:Term) WHERE t.key STARTS WITH $key
RETURN t.key AS term_key, t.surface_forms AS forms, t.definition AS definition, t.token_type AS kind,
       t.semantic_field AS field, t.use_count AS uses, t.text_count AS texts,
       t.discourse_marker AS discourse_marker, t.abbreviation AS abbreviation
ORDER BY CASE WHEN term_key = $key THEN 0 ELSE 1 END, coalesce(uses, 0) DESC, term_key LIMIT 6
"""
TERM_USES = f"""
MATCH (t:Term {{key: $key}})<-[u:USES_TERM]-(tu:TextUnit)
WHERE coalesce(u.primary, true) AND {well_filed_unit('tu')}
WITH tu, u LIMIT $scan
WITH tu, collect(u)[0] AS usage_record ORDER BY tu.canonical_id
WITH tu.text_slug AS text_slug, count(*) AS total, collect({{unit: tu, usage_record: usage_record}})[0..3] AS top
ORDER BY total DESC, text_slug LIMIT $texts
UNWIND top AS x
RETURN text_slug, total, x.unit.canonical_id AS canonical_id, x.usage_record.text AS form, x.usage_record.definition AS definition,
       {excerpt_of('x.unit')} AS english, left(coalesce(x.unit.hebrew_text, ''), 200) AS hebrew
"""
TERM_SCAN = 2000           # a common term has many thousands of uses; read a bounded sample


async def term(read: Read, word: str, n: int) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[str]]:
    """(the term, passages that use it, close terms). A close term begins with the same letters."""
    key = term_key(word)
    if sum(ch.isalpha() for ch in key) < 3:         # the graph holds no shorter terms
        return None, [], []
    rows = await read(TERM, {"key": key})
    near = [str((_list(r.get("forms")) or [r["term_key"]])[0]) for r in rows if r["term_key"] != key][:5]
    found = next((r for r in rows if r["term_key"] == key), None)
    if not found:
        return None, [], near
    uses = await read(TERM_USES, {"key": key, "scan": TERM_SCAN, "texts": QUOTING_TEXTS})
    forms = [str(f) for f in _list(found.get("forms"))]
    return {
        "term": (forms or [key])[0], "forms": forms[:8], "definition": clip(found.get("definition"), 400),
        "kind": found.get("kind") or None, "field": found.get("field") or None, "uses": found.get("uses"),
        "texts": found.get("texts"), "discourse_marker": found.get("discourse_marker") or None,
        "abbreviation": found.get("abbreviation") or None,
    }, _by_text(uses, n), near


# --- tensions ----------------------------------------------------------------------
_TENSION_FIELDS = ("tension_type", "side_a", "side_a_holders", "side_b", "side_b_holders", "resolution",
                   "resolution_status")
_TENSION_MAP = "{" + ", ".join("." + f for f in (*_TENSION_FIELDS, "unverified")) + "}"
TENSIONS = f"""
MATCH (e:Entity)-[x:EXTRACTED_FROM]->(tu:TextUnit)
WHERE tu.canonical_id IN $ids AND e.entity_type = 'tension' AND e.merged_into IS NULL
  AND e.repair_quarantine IS NULL AND coalesce(e.name, '') <> ''
RETURN e.entity_id AS id, e.name AS name, e.description AS description, tu.canonical_id AS canonical_id,
       e.conflict AS conflict, e {_TENSION_MAP} AS shared, x {_TENSION_MAP} AS here
ORDER BY canonical_id, id LIMIT $pool
"""


def visible(shared: dict[str, Any] | None, here: dict[str, Any] | None, conflict: Any,
            fields: Iterable[str]) -> dict[str, Any]:
    """The fields a reader may see. The passage's own record wins over the shared entity.

    A field named in `unverified` did not pass its check, so it is left out. A field named in
    `conflict` has different values in different passages, so the shared value is not used."""
    shared, here = shared or {}, here or {}
    hidden_here = set(_list(here.get("unverified")))
    hidden_shared = set(_list(shared.get("unverified"))) | set(_list(conflict))
    out: dict[str, Any] = {}
    for f in fields:
        if here.get(f) not in (None, "", []):
            if f not in hidden_here:
                out[f] = here[f]
        elif shared.get(f) not in (None, "", []) and f not in hidden_shared:
            out[f] = shared[f]
    return out


def both_sides(tension: dict[str, Any]) -> bool:
    return bool(tension.get("side_a") and tension.get("side_b"))


async def tensions(read: Read, ids: list[str], n: int) -> list[dict[str, Any]]:
    rows = await read(TENSIONS, {"ids": ids[:MAX_VERSES], "pool": POOL})
    best: dict[str, dict[str, Any]] = {}
    for r in sorted(rows, key=lambda r: (natural(r.get("canonical_id")), str(r["id"]))):
        got = visible(r.get("shared"), r.get("here"), r.get("conflict"), _TENSION_FIELDS)
        item = {
            "id": r["id"], "passage_id": r.get("canonical_id"), "name": clip(r.get("name"), 200),
            "description": clip(r.get("description"), 400), "kind": got.get("tension_type"),
            "side_a": clip(got.get("side_a"), 300),
            "side_a_holders": [str(h) for h in _list(got.get("side_a_holders"))][:6],
            "side_b": clip(got.get("side_b"), 300),
            "side_b_holders": [str(h) for h in _list(got.get("side_b_holders"))][:6],
            "resolution": clip(got.get("resolution"), 300), "resolution_status": got.get("resolution_status"),
        }
        # The same tension can sit on 2 verses. Keep the first record, or the first with both sides.
        if r["id"] not in best or (both_sides(item) and not both_sides(best[r["id"]])):
            best[r["id"]] = item
    out = sorted(best.values(), key=lambda t: not both_sides(t))     # stable: reading order inside each group
    return out[:n]


# --- Talmud discussions ------------------------------------------------------------
_SUGYA_FIELDS = """
       s.sugya_id AS id, s.text_slug AS text_slug, s.canonical_reference AS reference, s.sugya_type AS kind,
       s.driving_question AS driving_question, s.driving_question_hebrew AS driving_question_hebrew,
       s.mishnah_reference AS mishnah_reference, s.maskana AS conclusion, s.conclusion_status AS conclusion_status,
       s.hadran_text AS closing_line, [(s)-[:LOCATED_IN]->(v:TextUnit) | v.canonical_id] AS verses
"""
SUGYOT_ON_VERSES = f"""
MATCH (s:Sugya)-[:LOCATED_IN]->(tu:TextUnit) WHERE tu.canonical_id IN $ids
WITH DISTINCT s
RETURN {_SUGYA_FIELDS} ORDER BY id LIMIT 100
"""
SUGYA_BY_ID = f"MATCH (s:Sugya {{sugya_id: $id}}) RETURN {_SUGYA_FIELDS} LIMIT 1"
SUGYOT_BY_REFERENCE = f"""
MATCH (s:Sugya) WHERE toLower(s.canonical_reference) = toLower($reference)
RETURN {_SUGYA_FIELDS} ORDER BY id LIMIT 100
"""
SUGYA_PARTS = """
MATCH (p:SugyaPart)-[:PART_OF]->(s:Sugya) WHERE s.sugya_id IN $ids
RETURN p.part_id AS id, s.sugya_id AS part_of, p.text_slug AS text_slug, p.canonical_reference AS reference,
       p.sugya_type AS kind, p.driving_question AS driving_question,
       p.driving_question_hebrew AS driving_question_hebrew, p.mishnah_reference AS mishnah_reference,
       p.maskana AS conclusion, p.conclusion_status AS conclusion_status, p.hadran_text AS closing_line,
       p.first_verse AS first_verse, p.last_verse AS last_verse,
       [(p)-[:LOCATED_IN]->(v:TextUnit) | v.canonical_id] AS verses
ORDER BY id LIMIT 100
"""
MOVES = """
MATCH (m:Move)-[:PART_OF]->(s:Sugya) WHERE s.sugya_id IN $ids
RETURN s.sugya_id AS sugya_id, m.move_id AS id, m.sequence AS step, m.move_type AS move, m.speaker AS speaker,
       m.stratum AS layer, m.marker AS marker, m.marker_translation AS marker_translation,
       m.content_summary AS summary, m.source_canonical_id AS source, m.sugya_part AS part
ORDER BY sugya_id, step, id LIMIT 1000
"""


def is_closing(row: dict[str, Any]) -> bool:
    """A hadran line that closes a chapter. It is not a discussion, so it sorts last."""
    return (row.get("kind") or "") == "siyum"


def _part_verses(part: dict[str, Any]) -> list[str]:
    return _list(part.get("verses")) or [v for v in (part.get("first_verse"), part.get("last_verse")) if v]


def _first(row: dict[str, Any], among: set[str] | None = None) -> str | None:
    verses = _part_verses(row)
    verses = [v for v in verses if among and v in among] or verses
    return min(verses, key=natural) if verses else None


def _owner(move: dict[str, Any], parts: list[dict[str, Any]]) -> str | None:
    """The id of the part a move belongs to, or None when it belongs to the sugya itself."""
    if any(p["id"] == move.get("part") for p in parts):
        return move["part"]
    source = move.get("source")
    hits = [p["id"] for p in parts if source and source in _part_verses(p)]
    return hits[0] if len(hits) == 1 else None


async def discussions(read: Read, *, verses: list[str] | None = None, sugya_id: str | None = None,
                      reference: str | None = None, cap: int = 3) -> list[dict[str, Any]]:
    """Mapped discussions in reading order, each with `at` (its first verse), `part_of` and `moves`.

    Give verse ids, a discussion id, or a reference such as 'Berakhot 2a'. A discussion that sits
    inside another one comes after it, with its own steps, so the steps of 2 discussions never mix."""
    among: set[str] | None = None
    if sugya_id:
        found = await read(SUGYA_BY_ID, {"id": sugya_id})
        if not found and "::" in sugya_id:          # the id of a part begins with the id of its sugya
            found = await read(SUGYA_BY_ID, {"id": sugya_id.rsplit("::", 2)[0]})
    elif reference:
        found = await read(SUGYOT_BY_REFERENCE, {"reference": reference})
    else:
        among = set(verses or [])
        found = await read(SUGYOT_ON_VERSES, {"ids": sorted(among)}) if among else []
    found = [{**s, "at": _first(s, among), "part_of": None} for s in found]
    found.sort(key=lambda s: (is_closing(s), natural(s["at"]), s["id"]))
    found = found[:cap]
    if not found:
        return []
    ids = [s["id"] for s in found]
    parts = [{**p, "at": _first(p)} for p in await read(SUGYA_PARTS, {"ids": ids})]
    parts.sort(key=lambda p: (is_closing(p), natural(p["at"]), p["id"]))
    moves = await read(MOVES, {"ids": ids})
    out: list[dict[str, Any]] = []
    for s in found:
        inside = [p for p in parts if p["part_of"] == s["id"]]
        steps: dict[str | None, list[dict[str, Any]]] = {}
        for m in moves:
            if m["sugya_id"] == s["id"]:
                steps.setdefault(_owner(m, inside), []).append(m)
        for d in (s, *inside):
            own = steps.get(d["id"] if d["part_of"] else None, [])
            out.append({**d, "moves": sorted(
                own, key=lambda m: (_number(m.get("step")), natural(m.get("source")), str(m.get("id"))))})
    if sugya_id and sugya_id not in ids:            # the caller named a part
        out = [d for d in out if d["id"] == sugya_id]
    return out
