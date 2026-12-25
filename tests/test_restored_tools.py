"""The study-layer tools and the reads that must work before and after the graph repair.

Offline. A fake read answers from canned rows, matched by a piece of the query text.
"""
import re

import pytest
from mcp.server.fastmcp import FastMCP

from gateway import config, open_restored, open_server, tools
from gateway import open_tools as T
from gateway import restored as R
from gateway.neo4j_client import _refuse_writes
from gateway.refs import Catalog, TextInfo

STUDY_TOOLS = {"get_arguments", "get_quoted_sources", "get_quoting_passages", "get_tensions", "search_terms"}


class Graph:
    """Answers a query with the rows of the first entry whose text is in the query, else with no rows."""

    def __init__(self, *answers):
        self.answers = answers
        self.seen = []

    async def __call__(self, cypher, params=None):
        _refuse_writes(cypher)              # every query must pass the same read guard as in production
        self.seen.append((cypher, params or {}))
        for piece, rows in self.answers:
            if piece in cypher:
                rows = rows(params or {}) if callable(rows) else rows
                return [dict(r) for r in rows]
        return []


@pytest.fixture
def catalog():
    c = Catalog([TextInfo("akeidat-yitzchak-on-leviticus", "Akeidat Yitzchak on Leviticus", "commentary"),
                 TextInfo("akeidat-yitzchak-on-genesis", "Akeidat Yitzchak on Genesis", "commentary"),
                 TextInfo("bavli-gittin", "Gittin", "talmud_bavli"), TextInfo("bereishit", "Genesis", "tanakh")])
    T.set_catalog_for_tests(c)
    yield c
    T.set_catalog_for_tests(None)


def on_open(monkeypatch, *answers):
    graph = Graph(*answers)
    monkeypatch.setattr(T, "_read", graph)
    return graph


def on_keyed(monkeypatch, *answers):
    graph = Graph(*answers)
    monkeypatch.setattr(tools, "read", graph)
    return graph


# --- term keys ---------------------------------------------------------------------
@pytest.mark.parametrize("word, key", [("שֶׁמֶן הַבְּרָכָה", "שמנ הברכה"), ("תשובה", "תשובה"), ('רמב"ם', "רמבמ"),
                                       ("תא־שמע", "תא שמע"), ("Teshuvah", "teshuvah"), ("  ", "")])
def test_term_key_matches_the_rule_that_built_the_nodes(word, key):
    assert R.term_key(word) == key


# --- Talmud discussions --------------------------------------------------------------
SUGYA = {"text_slug": "bavli-gittin", "reference": "Gittin 2a", "driving_question": "Q", "conclusion": None,
         "driving_question_hebrew": "מאי", "mishnah_reference": "Gittin 1:1", "conclusion_status": "resolved",
         "closing_line": None}
SUGYOT = [{**SUGYA, "id": "a_closing", "kind": "siyum", "verses": ["bavli-gittin_3_1"]},
          {**SUGYA, "id": "b_tenth", "kind": "halakhic", "verses": ["bavli-gittin_3_10"]},
          {**SUGYA, "id": "c_ninth", "kind": "halakhic", "verses": ["bavli-gittin_3_9", "bavli-gittin_3_10"]}]
PARTS = [{**SUGYA, "id": "c_ninth::bavli-gittin_3_10::part", "part_of": "c_ninth", "kind": "halakhic",
          "first_verse": "bavli-gittin_3_10", "last_verse": "bavli-gittin_3_10", "verses": ["bavli-gittin_3_10"]}]


def move(step, **more):
    return {"sugya_id": "c_ninth", "id": f"m{step}{more.get('part', '')}", "step": step, "move": "question",
            "speaker": None, "layer": None, "marker": None, "marker_translation": None, "summary": f"s{step}",
            "source": None, "part": None, **more}


MOVES = [move(1), move(1, part="c_ninth::bavli-gittin_3_10::part"), move(2, source="bavli-gittin_3_10"), move(2, id="own2")]
TALMUD = (("(s:Sugya {sugya_id: $id})", lambda p: [s for s in SUGYOT if s["id"] == p["id"]]),
          ("(p:SugyaPart)", PARTS), ("(m:Move)", MOVES), ("(s:Sugya)-[:LOCATED_IN]->(tu:TextUnit)", SUGYOT))


async def test_discussions_follow_reading_order_and_closing_lines_come_last():
    out = await R.discussions(Graph(*TALMUD), verses=["bavli-gittin_3_1", "bavli-gittin_3_9", "bavli-gittin_3_10"])
    assert [d["id"] for d in out if not d["part_of"]] == ["c_ninth", "b_tenth", "a_closing"]


async def test_steps_of_a_part_do_not_mix_with_the_steps_of_its_sugya():
    out = {d["id"]: d for d in await R.discussions(Graph(*TALMUD), sugya_id="c_ninth")}
    assert [m["id"] for m in out["c_ninth"]["moves"]] == ["m1", "own2"]
    part = out["c_ninth::bavli-gittin_3_10::part"]
    assert part["part_of"] == "c_ninth" and [m["step"] for m in part["moves"]] == [1, 2]
    only = await R.discussions(Graph(*TALMUD), sugya_id="c_ninth::bavli-gittin_3_10::part")
    assert [d["id"] for d in only] == ["c_ninth::bavli-gittin_3_10::part"]


async def test_talmud_tools_show_the_hebrew_question_and_the_mishnah(monkeypatch, catalog):
    on_open(monkeypatch, *TALMUD)
    data = await T.get_talmud_discussion("c_ninth")         # an id that does not begin with 'sugya_'
    assert data.found and data.discussions[0].driving_question_hebrew == "מאי"
    assert data.discussions[0].mishnah_reference == "Gittin 1:1"
    on_keyed(monkeypatch, *TALMUD)
    keyed = await tools.get_talmudic_structure("c_ninth")
    assert keyed["sugya"]["driving_question_hebrew"] == "מאי" and keyed["move_count"] == 2
    assert [d["sugya_id"] for d in keyed["discussions_inside"]] == ["c_ninth::bavli-gittin_3_10::part"]


# --- marks a reader must not see through ------------------------------------------------
def test_unverified_and_conflicting_fields_stay_hidden():
    shared = {"side_a": "old a", "side_b": "b", "resolution": "r", "unverified": ["resolution"]}
    here = {"side_a": "a here", "tension_type": "t", "unverified": ["tension_type"]}
    fields = ("side_a", "side_b", "resolution", "tension_type")
    assert R.visible(shared, here, ["side_b"], fields) == {"side_a": "a here"}
    assert R.visible(shared, None, None, fields) == {"side_a": "old a", "side_b": "b"}


async def test_tensions_with_both_sides_come_first():
    row = {"description": None, "conflict": None, "here": {}}
    rows = [{**row, "id": "1", "name": "no sides", "canonical_id": "x_1_1", "shared": {}},
            {**row, "id": "2", "name": "sides", "canonical_id": "x_1_2", "shared": {"side_a": "a", "side_b": "b"}}]
    assert [t["name"] for t in await R.tensions(Graph(("'tension'", rows)), ["x_1_1"], 8)] == ["sides", "no sides"]


async def test_quoted_sources_accept_every_checked_tier_and_drop_repeats():
    base = {"quote": "q", "kind": None, "purpose": None, "formula": None, "canonical_id": "x_1_1", "position": 1}
    rows = [{**base, "id": "1", "reference": "Genesis 1:1", "tier": "F21R",
             "targets": [{"id": "bereishit_1_2", "rank": 2}, {"id": "bereishit_1_1", "rank": 1}]},
            {**base, "id": "2", "reference": "genesis  1:1", "tier": "A", "targets": []}]
    graph = Graph(("HAS_CITATION", rows))
    out = await R.quoted_sources(graph, ["x_1_1"], 8)
    assert [s["target_id"] for s in out] == ["bereishit_1_1"]
    assert graph.seen[0][1]["tiers"] == ["A", "B", "F21R", "F21C"]


async def test_quarantined_entities_and_steps_under_review_are_filtered(monkeypatch, catalog):
    assert "e.repair_quarantine IS NULL" in tools._entity_filter("e")
    graph = on_open(monkeypatch, ("(c:Corridor", [{"id": "c", "total": 3}]))
    await T.get_study_path("Genesis")
    assert "<> 'needs_review'" in graph.seen[-1][0]
    keyed = on_keyed(monkeypatch)
    await tools.get_corridor("c")
    assert "<> 'needs_review'" in keyed.seen[-1][0]
    await tools.list_texts()
    assert "t.repair_quarantine IS NULL" in keyed.seen[-1][0]


# --- passages that moved -------------------------------------------------------------
NEW = {"canonical_id": "akeidat-yitzchak-on-genesis_17_1_16", "text_slug": "akeidat-yitzchak-on-genesis",
       "hebrew_text": "עקדה", "english_text": "The binding", "en_source": "yochai-translation"}
OLD_ID = "akeidat-yitzchak-on-leviticus_17_1_16"
MOVED = (("AS probe", [{"probe": NEW["canonical_id"]}]),
         ("former_canonical_id = $old", lambda p: [NEW] if OLD_ID.startswith(p["old"]) else []))


@pytest.mark.parametrize("asked", [OLD_ID, "Akeidat Yitzchak on Leviticus 17:1:16"])
async def test_an_old_reference_opens_the_passage_at_its_new_place(monkeypatch, catalog, asked):
    on_open(monkeypatch, *MOVED)
    data = await T.get_passage(asked)
    assert data.found and data.segments[0].id == NEW["canonical_id"]
    assert data.reference == "Akeidat Yitzchak on Genesis 17:1:16" == data.segments[0].reference
    assert data.text_title == "Akeidat Yitzchak on Genesis" and "wrong book" in data.message


async def test_a_graph_without_moved_passages_is_probed_once_and_never_scanned(monkeypatch, catalog):
    graph = on_open(monkeypatch)
    await T.get_passage("Genesis 99:1")
    await T.get_passage("Genesis 98:1")
    asked = [q for q, _ in graph.seen]
    assert sum("AS probe" in q for q in asked) == 1
    assert not any("$old" in q for q in asked)


async def test_keyed_lookup_follows_an_old_id_and_shows_a_licence_credit(monkeypatch):
    row = {**NEW, "text_title": "t", "text_author": "a", "su_id": "s", "canonical_ref": None, "twin": None,
           "en_attribution": "Translated by N.", "en_license_url": "https://example.org/by"}
    on_keyed(monkeypatch, ("tu.former_canonical_id = $cid", [row]))
    out = await tools.lookup_passage(OLD_ID)
    assert out["canonical_id"] == NEW["canonical_id"] and out["moved_from"] == OLD_ID
    assert out["english_credit"] == ["Translated by N. https://example.org/by"]


async def test_ids_with_word_parts_are_ids(catalog):
    assert catalog.parse("bavli-gittin_part-one_3_1").kind == "id"
    assert catalog.parse("Genesis 22:2").kind == "verse"


# --- entity search -------------------------------------------------------------------
async def test_the_shared_entity_leads_and_repeats_are_dropped(monkeypatch):
    def entity(eid, score=None):
        return {"entity_id": eid, "name": "Rabbi Akiva", "name_hebrew": None, "entity_type": "person",
                "description": None, "domain": None, "text_slug": None, "score": score}

    on_keyed(monkeypatch, ("db.index.fulltext", [entity("rabbi akiva|person|text|bavli-gittin", 9.0)]),
             ("e0.entity_id IN $ids", [entity("rabbi akiva|person")]))
    out = await tools.search_entities("Rabbi Akiva")
    assert [e["entity_id"] for e in out["entities"]] == ["rabbi akiva|person"]
    on_keyed(monkeypatch, ("db.index.fulltext", [entity("rabbi akiva|person|text|bavli-gittin", 9.0)]))
    out = await tools.search_entities("Rabbi Akiva")
    assert out["entities"][0]["text_slug"] == "bavli-gittin"


# --- the tool lists --------------------------------------------------------------------
async def test_study_tools_are_off_on_the_open_server_and_on_for_keys():
    from gateway.server import mcp as keyed

    assert STUDY_TOOLS <= {t.name for t in await keyed.list_tools()}
    if not config.OPEN_STUDY_TOOLS:
        assert not STUDY_TOOLS & {t.name for t in await open_server.mcp.list_tools()}


async def test_study_tools_meet_the_directory_rules(monkeypatch):
    server = FastMCP("t")
    monkeypatch.setattr(open_server, "mcp", server)
    open_restored.register(open_server.tool)
    listed = await server.list_tools()
    assert {t.name for t in listed} == STUDY_TOOLS
    for t in listed:
        assert re.fullmatch(r"[a-z][a-z_]+", t.name) and t.title and t.annotations.readOnlyHint is True
        assert t.description.startswith("Use this when") and len(t.description) <= 400
        assert t.outputSchema["type"] == "object"
        assert all(p.get("description") for p in t.inputSchema["properties"].values())


@pytest.mark.parametrize("name", sorted(STUDY_TOOLS))
async def test_a_graph_without_this_layer_gives_a_clear_answer(monkeypatch, catalog, name):
    unit = {**NEW, "canonical_id": "bereishit_1_1", "text_slug": "bereishit", "twin": None, "id": "bereishit_1_1"}
    on_open(monkeypatch, ("canonical_id: $id", [unit]))
    on_keyed(monkeypatch, ("canonical_id: $cid", [unit]))
    arg = "תשובה" if name == "search_terms" else "bereishit_1_1"
    data = await getattr(open_restored, name)(arg)
    assert data.found is False and data.message
    keyed = await getattr(tools, name)(arg)
    assert keyed.get("count", 0) == 0


async def test_quoting_passages_spread_over_texts(monkeypatch, catalog):
    unit = {**NEW, "canonical_id": "bereishit_1_1", "text_slug": "bereishit", "twin": None}
    row = {"kind": "tanakh", "purpose": "proof", "quote": "q", "tier": "B", "english": "", "hebrew": "עברית"}
    rows = [{**row, "text_slug": "bavli-gittin", "total": 5, "canonical_id": f"bavli-gittin_3_{i}"} for i in (10, 9)]
    rows.append({**row, "text_slug": NEW["text_slug"], "total": 1, "canonical_id": NEW["canonical_id"]})
    on_open(monkeypatch, ("canonical_id: $id", [unit]), (":CITES", rows))
    data = await open_restored.get_quoting_passages("Genesis 1:1")
    assert [p.id for p in data.passages] == ["bavli-gittin_3_9", NEW["canonical_id"], "bavli-gittin_3_10"]
    assert data.total == 6 and data.passages[0].probable and data.passages[0].excerpt == "עברית"


@pytest.mark.parametrize("asked, old, target", [
    (OLD_ID, OLD_ID, NEW["canonical_id"]),
    ("Akeidat Yitzchak on Leviticus 17:1:16", OLD_ID, NEW["canonical_id"]),
    ("Akeidat Yitzchak on Leviticus 17:1", OLD_ID.rsplit("_", 1)[0], NEW["canonical_id"].rsplit("_", 1)[0]),
])
async def test_exact_references_use_the_twin_and_its_credit(monkeypatch, catalog, asked, old, target):
    wrong = {**NEW, "canonical_id": old, "text_slug": old.split("_")[0], "twin": target}
    right = {**NEW, "canonical_id": target, "en_attribution": "English by A. License: CC BY."}
    on_open(monkeypatch, ("canonical_id: $id", lambda p: [wrong] if p["id"] == old else [right]))
    result = await T.get_passage(asked)
    assert result.segments[0].id == target
    assert result.translation_source == right["en_attribution"]
    assert result.text_title == "Akeidat Yitzchak on Genesis"


async def test_ranges_and_search_windows_exclude_misfiled_units(monkeypatch, catalog):
    async def lanes(q, slug):
        return [{"su_id": "s", "score": 0.99, "slug": "bereishit"}], [], [], True

    graph = on_open(monkeypatch)
    monkeypatch.setattr(T, "_lanes", lanes)
    await T._units(catalog.parse("Genesis 1:1-3"))
    await T.search_passages("misfiled test")
    for clause in ("tu.canonical_id IN $ids", "su.su_id IN $ids"):
        query = next(q for q, _ in graph.seen if clause in q)
        assert "tu.misfiled_book IS NULL" in query


async def test_missing_twin_never_returns_the_wrong_copy(monkeypatch, catalog):
    wrong = {**NEW, "canonical_id": OLD_ID, "twin": NEW["canonical_id"]}
    on_open(monkeypatch, ("canonical_id: $id", lambda p: [wrong] if p["id"] == OLD_ID else []))
    assert await T._units(catalog.parse(OLD_ID)) == []
    on_keyed(monkeypatch, ("canonical_id: $cid", lambda p: [wrong] if p["cid"] == OLD_ID else []))
    assert not (await tools.lookup_passage(OLD_ID))["found"]


def _fixture_unit(params):
    cid = params["id"]
    return [{**NEW, "canonical_id": cid, "text_slug": cid.split("_")[0], "english_text": cid}]


async def test_talmud_lines_on_one_page_keep_separate_results(monkeypatch, catalog):
    graph = on_open(monkeypatch, ("canonical_id: $id", _fixture_unit))
    for line in (1, 2, 1):
        result = await T.get_passage(f"Gittin 2a:{line}")
        assert result.segments[0].id == f"bavli-gittin_3_{line}"
    assert len(graph.seen) == 2


@pytest.mark.parametrize("lookup", [T.get_commentaries, T.get_cross_references, T.get_talmud_discussion])
async def test_related_lookups_cache_by_line(monkeypatch, catalog, lookup):
    graph = on_open(monkeypatch, ("canonical_id: $id", _fixture_unit))
    for line in (1, 2, 1):
        await lookup(f"Gittin 2a:{line}")
    assert [p["ids"] for _, p in graph.seen if "ids" in p] == [["bavli-gittin_3_1"], ["bavli-gittin_3_2"]]


async def test_hirsch_books_with_the_same_title_do_not_share_passages(monkeypatch, catalog):
    T.set_catalog_for_tests(Catalog([TextInfo(f"hirsch-on-{book}", "Rav Hirsch on Torah", "commentary")
                                     for book in ("genesis", "numbers")]))
    on_open(monkeypatch, ("canonical_id: $id", _fixture_unit))
    for cid in ("hirsch-on-genesis_1_1_1", "hirsch-on-numbers_1_1_1"):
        assert (await T.get_passage(cid)).segments[0].id == cid


async def test_missing_terms_echo_only_the_current_input(monkeypatch, catalog):
    on_open(monkeypatch)
    for word in ("1234", "5678", "חכמה", "חָכְמָה"):
        result = await open_restored.search_terms(word)
        assert not result.found and result.term == word


async def test_hyphenated_discussion_id_reopens(monkeypatch, catalog):
    sid = "sugya-shevuot-39-44"
    row = {**SUGYA, "id": sid, "kind": "halakhic", "verses": ["bavli-shevuot_39_2"]}
    on_open(monkeypatch, ("(s:Sugya {sugya_id: $id})", lambda p: [row] if p["id"] == sid else []))
    result = await T.get_talmud_discussion(sid)
    assert result.found and result.discussions[0].id == sid


async def test_switch_rechecks_a_cached_missing_passage(monkeypatch, catalog):
    now = T.time.monotonic()
    monkeypatch.setattr(T.time, "monotonic", lambda: now)
    before = on_open(monkeypatch)
    assert not (await T.get_passage(OLD_ID)).found
    now += 45
    assert not (await T.get_passage(OLD_ID)).found
    assert sum("AS probe" in q for q, _ in before.seen) == 1
    on_open(monkeypatch, *MOVED)
    now += 16
    result = await T.get_passage(OLD_ID)
    assert result.found and result.segments[0].id == NEW["canonical_id"]


async def test_transient_probe_failure_does_not_hide_a_move(monkeypatch, catalog):
    now = T.time.monotonic()
    monkeypatch.setattr(T.time, "monotonic", lambda: now)

    def unavailable(params):
        raise T.Busy("temporarily unavailable")

    on_open(monkeypatch, ("AS probe", unavailable))
    assert not (await T.get_passage(OLD_ID)).found
    on_open(monkeypatch, *MOVED)
    now += 60
    assert (await T.get_passage(OLD_ID)).found


HIRSCH_SLUG = "hirsch-on-exodus"
HIRSCH_ID = f"{HIRSCH_SLUG}_25_39_14"


@pytest.mark.parametrize("text", ["The מנורה", "חכמה ובינה = גביע = cup.", "אמר רבי עקיבא זה כלל גדול בתורה means this."])
async def test_hirsch_english_keeps_hebrew_quotes(monkeypatch, catalog, text):
    row = {"canonical_id": HIRSCH_ID, "text_slug": HIRSCH_SLUG, "english_text": text, "en_source": "yochai-translation"}
    T.set_catalog_for_tests(Catalog([TextInfo(HIRSCH_SLUG, "Rav Hirsch on Exodus", "commentary")]))
    on_open(monkeypatch, ("canonical_id: $id", [row]))
    result = await T.get_passage(HIRSCH_ID)
    assert result.found and result.segments[0].english == text
    assert HIRSCH_ID in result.link and result.translation_source
    assert T._su_passage(row, [5000]).english == text
    assert open_restored._using({**row, "english": text}, catalog)["excerpt"] == text


@pytest.mark.parametrize("text", ["אמר רבי עקיבא", "[[FAILED TO TRANSLATE]] The מנורה", "אברהם יצחק יעקב 123"])
def test_hirsch_still_rejects_non_translations(text):
    assert T.clean_english(text, slug=HIRSCH_SLUG) is None


def test_hebrew_majority_filter_still_applies_outside_hirsch():
    assert T.clean_english("The מנורה", slug="shemot") is None


@pytest.mark.parametrize("lane", ["phrase", "vector"])
async def test_hirsch_search_window_keeps_mixed_english(monkeypatch, catalog, lane):
    text = "The מנורה"
    unit = {"id": HIRSCH_ID, "slug": HIRSCH_SLUG, "en": text, "he": "", "src": "yochai-translation"}
    hit = {"su_id": "s", "slug": HIRSCH_SLUG, "score": 1.0}

    async def lanes(q, slug):
        if lane == "phrase":
            return [], [], [{**unit, "quote": True, "cover": 1.0}], True
        return [hit], [], [], True

    monkeypatch.setattr(T, "_lanes", lanes)
    on_open(monkeypatch, ("su.su_id IN $ids", [{**hit, "units": [unit], "text_slug": HIRSCH_SLUG,
                                                "text_title": "Hirsch", "text_author": "Hirsch", "era": None}]))
    result = await T.search_passages("menorah")
    assert result.count == 1 and result.passages[0].english == text
