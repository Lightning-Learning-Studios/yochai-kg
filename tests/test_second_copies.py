"""Second copies of a passage: the graph keeps them, and no tool may show one.

A second copy carries `copy_of`, the id of the visible passage with the same words, and has no link
to a book. Offline. A fake read answers from canned rows, matched by a piece of the query text.
"""
import re

import pytest

from gateway import open_restored, tools
from gateway import open_tools as T
from gateway import restored as R
from gateway.neo4j_client import _refuse_writes
from gateway.refs import Catalog, TextInfo

BOOK, WHOLE = "ralbag-on-leviticus", "ralbag-on-the-torah"


class Graph:
    """Answers a query with the rows of the first entry whose text is in the query, else with no rows."""

    def __init__(self, *answers):
        self.answers, self.seen = answers, []

    async def __call__(self, cypher, params=None):
        _refuse_writes(cypher)
        self.seen.append((cypher, params or {}))
        for piece, rows in self.answers:
            if piece in cypher:
                return [dict(r) for r in (rows(params or {}) if callable(rows) else rows)]
        return []


@pytest.fixture(autouse=True)
def catalog():
    c = Catalog([TextInfo(BOOK, "Ralbag on Leviticus", "commentary"), TextInfo(WHOLE, "Ralbag on the Torah", "commentary")])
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


def unit(cid, **more):
    return {"canonical_id": cid, "text_slug": cid.split("_")[0], "hebrew_text": "עברית", "english_text": f"Words of {cid}",
            "en_source": "dicta", "twin": None, "copy": False, **more}


def graph_with_copy(copy, twin):
    rows = {copy: unit(copy, text_slug=f"hidden-copy-of:{BOOK}", twin=twin, copy=True), twin: unit(twin)}
    return ("canonical_id: $id", lambda p: [rows[p["id"]]] if p["id"] in rows else [])


# --- reading a passage ------------------------------------------------------------------
@pytest.mark.parametrize("twin, title, place", [
    (f"{WHOLE}_leviticus_1_1_1", "Ralbag on the Torah", "Ralbag on the Torah, Leviticus 1:1:1"),
    (f"{BOOK}_5_1_1", "Ralbag on Leviticus", "Ralbag on Leviticus 5:1:1"),
])
async def test_the_id_of_a_copy_opens_the_visible_passage(monkeypatch, twin, title, place):
    on_open(monkeypatch, graph_with_copy(f"{BOOK}_1_1_1", twin))
    data = await T.get_passage(f"{BOOK}_1_1_1")
    assert data.found and [s.id for s in data.segments] == [twin]
    assert data.text_title == title and data.reference == place == data.segments[0].reference
    assert twin in data.link and f"is now {place}." in data.message and "wrong book" not in data.message
    assert data.translation_source


async def test_a_copy_without_its_twin_is_not_shown(monkeypatch):
    copy = unit(f"{BOOK}_1_1_1", twin="gone_1_1", copy=True)
    on_open(monkeypatch, ("canonical_id: $id", lambda p: [copy] if p["id"] == copy["canonical_id"] else []))
    assert not (await T.get_passage(copy["canonical_id"])).found


def copies(chapter, *lines):
    return [{**unit(f"{BOOK}_{chapter + 1}_{n}"), "asked": f"{BOOK}_{chapter}_{n}", "copy": True} for n in lines]


async def test_the_address_of_a_place_with_copies_only_opens_the_visible_place_in_order(monkeypatch):
    on_open(monkeypatch, ("hidden.copy_of", [*copies(1, 10, 2), *copies(1, 2)]))
    data = await T.get_passage(f"{BOOK}_1")
    assert [s.id for s in data.segments] == [f"{BOOK}_2_2", f"{BOOK}_2_10"]
    assert data.reference == "Ralbag on Leviticus 2"
    assert "is now Ralbag on Leviticus 2." in data.message


@pytest.mark.parametrize("asked", ["Ralbag on Leviticus 1", "Ralbag on Leviticus 1:1", "Ralbag on Leviticus 1:1:1",
                                   "Ralbag on Leviticus 1:1-2"])
async def test_a_typed_citation_never_opens_a_copy(monkeypatch, asked):
    """The comment on 2:1 must not answer a question about 1:1."""
    graph = on_open(monkeypatch, ("hidden.copy_of", copies(1, 1, 2)),
                    ("canonical_id: $id", lambda p: [unit(p["id"], twin=f"{BOOK}_2_1", copy=True)]))
    data = await T.get_passage(asked)
    assert not data.found and not data.segments and "No passage found" in data.message
    assert not any("hidden.copy_of" in q for q, _ in graph.seen)


@pytest.mark.parametrize("asked", ["Ralbag on Leviticus 1", f"{BOOK}_1"])
async def test_copies_never_mix_with_the_visible_passages_of_a_place(monkeypatch, asked):
    """The numbers of a copy can be 1 chapter off: then its text belongs to the next chapter."""
    own = ("misfiled_book IS NULL AND tu.copy_of IS NULL RETURN", [unit(f"{BOOK}_1_2"), unit(f"{BOOK}_1_1")])
    graph = on_open(monkeypatch, ("hidden.copy_of", copies(1, 3)), own)
    data = await T.get_passage(asked)
    assert [s.id for s in data.segments] == [f"{BOOK}_1_1", f"{BOOK}_1_2"]
    assert data.reference == "Ralbag on Leviticus 1" and data.message is None
    assert not any("hidden" in q for q, _ in graph.seen)


def test_a_section_without_a_name_is_not_called_x(catalog):
    assert T._pretty_id(f"{WHOLE}_leviticus_x_4_1", catalog) == "Ralbag on the Torah, Leviticus 4:1"
    assert T._pretty_id(f"{WHOLE}_x_4_1", catalog) == "Ralbag on the Torah 4:1"


async def test_lookups_around_a_copy_ask_for_the_visible_passage(monkeypatch):
    twin = f"{WHOLE}_leviticus_1_1_1"
    for lookup in (T.get_commentaries, T.get_cross_references, open_restored.get_tensions, open_restored.get_arguments):
        graph = on_open(monkeypatch, graph_with_copy(f"{BOOK}_1_1_1", twin))
        await lookup(f"{BOOK}_1_1_1")
        assert [p["ids"] for _, p in graph.seen if "ids" in p] == [[twin]]


# --- lists and searches -----------------------------------------------------------------
def leaves_out(query, var):
    return re.search(rf"\b{var}\.copy_of IS NULL", query)


async def test_every_list_of_passages_leaves_copies_out(monkeypatch):
    async def vector(q):
        return [0.0]

    async def gated(cypher, vec, params):
        return await T._read(cypher, params)

    monkeypatch.setattr(T, "embed_query", vector)
    monkeypatch.setattr(T, "_gated_vector", gated)
    graph = on_open(monkeypatch)
    for slug in (None, BOOK):
        await T._lanes("honour your father and mother", slug)
    lanes = [q for q, _ in graph.seen]
    assert len(lanes) == 6
    for q in lanes:
        assert leaves_out(q, "tu" if "AS tu, score" in q else "su"), q
    for query, var in ((R.QUOTING_PASSAGES, "tu"), (R.TERM_USES, "tu")):
        assert leaves_out(query, var)


async def test_a_search_window_leaves_copies_out(monkeypatch):
    async def lanes(q, slug):
        return [{"su_id": "s", "score": 0.9, "slug": BOOK}], [], [], True

    monkeypatch.setattr(T, "_lanes", lanes)
    graph = on_open(monkeypatch)
    await T.search_passages("offerings")
    assert leaves_out(next(q for q, _ in graph.seen if "su.su_id IN $ids" in q), "tu")


# --- the developer gateway ----------------------------------------------------------------
async def test_keyed_lookup_gives_the_visible_passage(monkeypatch):
    twin = f"{WHOLE}_leviticus_1_1_1"
    row = {"text_title": "t", "text_author": "a", "su_id": "s", "canonical_ref": None}
    rows = {f"{BOOK}_1_1_1": {**unit(f"{BOOK}_1_1_1", twin=twin), **row, "text_title": None}, twin: {**unit(twin), **row}}
    graph = on_keyed(monkeypatch, ("canonical_id: $cid", lambda p: [rows[p["cid"]]] if p["cid"] in rows else []))
    out = await tools.lookup_passage(f"{BOOK}_1_1_1")
    assert out["found"] and out["canonical_id"] == twin and out["moved_from"] == f"{BOOK}_1_1_1"
    # A copy has no link to a book, so the query must not ask for one before it follows the copy.
    assert "OPTIONAL MATCH (tu)-[:BELONGS_TO]->" in graph.seen[0][0]


async def test_keyed_lists_start_from_the_visible_passage(monkeypatch):
    twin = f"{WHOLE}_leviticus_1_1_1"
    for load in (tools.get_connections, tools.get_commentaries_on):
        graph = on_keyed(monkeypatch, ("RETURN tu.copy_of AS twin", [{"twin": twin}]))
        await load(f"{BOOK}_1_1_1")
        assert graph.seen[-1][1]["ref"] == twin
        graph = on_keyed(monkeypatch)
        await load("Bavli-Berakhot")            # the name of a text
        assert graph.seen[-1][1]["ref"] == "bavli-berakhot"


async def test_a_copied_group_leads_to_the_visible_groups(monkeypatch):
    graph = on_keyed(monkeypatch)
    await tools.get_entities_in_passage("x_su_1")
    await tools._unit_ids("x_su_1")
    asked = [q for q, p in graph.seen if p.get("su") == "x_su_1"]
    assert len(asked) == 2 and all("asked.copy_of" in q for q in asked)
