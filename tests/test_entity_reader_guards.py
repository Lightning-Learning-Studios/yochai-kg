"""Entity tools: type filter, merged-away skip, empty-name skip, null-safe order.

No live database. A fake `read` records the Cypher and parameters, and a small
in-memory evaluator applies the same filter and ordering the Cypher asks for,
so the tests check both the query text and the behaviour a caller sees.
"""
import pytest

from gateway import tools

EXCLUDED = {"citation", "language_token", "argument"}

# Mixed rows as Neo4j would see them before the WHERE clause.
ROWS = [
    {"entity_id": "e-b", "type": "person", "name": "Hillel", "importance": None, "merged_into": None},
    {"entity_id": "e-a", "type": "person", "name": "Shammai", "importance": None, "merged_into": None},
    {"entity_id": "e-c", "type": "theme", "name": "Humility", "importance": 0.9, "merged_into": None},
    {"entity_id": "e-d", "type": "concept", "name": "Peace", "importance": 0.9, "merged_into": None},
    {"entity_id": "t-1", "type": "language_token", "name": "", "importance": 0.99, "merged_into": None},
    {"entity_id": "c-1", "type": "citation", "name": "", "importance": 0.98, "merged_into": None},
    {"entity_id": "a-1", "type": "argument", "name": "", "importance": 0.97, "merged_into": None},
    {"entity_id": "m-1", "type": "person", "name": "Hillel the Elder", "importance": 0.95, "merged_into": "e-b"},
    {"entity_id": "x-1", "type": "teaching", "name": "", "importance": 0.5, "merged_into": None},
]


def _evaluate(params):
    """Apply the predicate and ORDER BY the tools ask Neo4j for."""
    keep = [
        r for r in ROWS
        if r["type"] in params["entity_types"]
        and r["merged_into"] is None
        and (not params["require_name"] or r["name"] != "")
    ]
    keep.sort(key=lambda r: (-(r["importance"] or 0), r["entity_id"]))
    return keep[: params["n"]]


class FakeRead:
    def __init__(self, shape):
        self.calls = []
        self.shape = shape

    async def __call__(self, cypher, params=None):
        self.calls.append((cypher, dict(params or {})))
        return [self.shape(r) for r in _evaluate(params)]


@pytest.fixture
def passage_read(monkeypatch):
    fake = FakeRead(lambda r: {"type": r["type"], "name": r["name"], "name_hebrew": None,
                               "description": None, "importance": r["importance"],
                               "entity_id": r["entity_id"]})
    monkeypatch.setattr(tools, "read", fake)
    return fake


@pytest.fixture
def search_read(monkeypatch):
    fake = FakeRead(lambda r: {"entity_id": r["entity_id"], "name": r["name"], "entity_type": r["type"],
                               "score": r["importance"]})
    monkeypatch.setattr(tools, "read", fake)
    return fake


@pytest.fixture
def related_read(monkeypatch):
    fake = FakeRead(lambda r: {"entity_id": r["entity_id"], "name": r["name"], "entity_type": r["type"],
                               "relationship": "DEVELOPS", "confidence": r["importance"],
                               "evidence_count": 1})
    monkeypatch.setattr(tools, "read", fake)
    return fake


def test_ordinary_types_are_every_type_but_the_three_nameless_kinds():
    assert set(tools.ORDINARY_ENTITY_TYPES) == set(tools.ENTITY_TYPES) - EXCLUDED
    assert len(tools.ORDINARY_ENTITY_TYPES) == 11


def test_resolve_entity_types_defaults_and_normalises():
    assert tools.resolve_entity_types(None) == tools.ORDINARY_ENTITY_TYPES
    assert tools.resolve_entity_types([]) == tools.ORDINARY_ENTITY_TYPES
    assert tools.resolve_entity_types([" Citation ", "citation", "PERSON"]) == ["citation", "person"]
    assert tools.resolve_entity_types(["", None]) == tools.ORDINARY_ENTITY_TYPES


# ---- query text -------------------------------------------------------------

def _assert_guarded(cypher, var):
    assert f"{var}.entity_type IN $entity_types" in cypher
    assert f"{var}.merged_into IS NULL" in cypher
    assert f"coalesce({var}.name, '') <> ''" in cypher
    # The filter sits in WHERE, before ORDER BY and LIMIT.
    assert cypher.index("$entity_types") < cypher.index("ORDER BY") < cypher.index("LIMIT $n")


async def test_get_entities_in_passage_cypher(passage_read):
    await tools.get_entities_in_passage("bavli-berakhot_su_25")
    cypher, params = passage_read.calls[0]
    _assert_guarded(cypher, "e")
    assert "ORDER BY coalesce(m.importance, 0) DESC, e.entity_id" in cypher
    assert params["entity_types"] == tools.ORDINARY_ENTITY_TYPES
    assert params["require_name"] is True


async def test_search_entities_cypher(search_read):
    await tools.search_entities("Rabbi Akiva")
    cypher, params = search_read.calls[0]
    assert "queryNodes('entity_name_fulltext', $q, {limit: $pool})" in cypher
    assert params["pool"] == max(300, 10 * params["n"])
    _assert_guarded(cypher, "e")
    assert "ORDER BY score DESC, entity_id" in cypher
    assert params["entity_types"] == tools.ORDINARY_ENTITY_TYPES
    assert "etype" not in params


async def test_get_related_entities_cypher(related_read):
    await tools.get_related_entities("e-x", rel_types=["DEVELOPS"])
    cypher, params = related_read.calls[0]
    _assert_guarded(cypher, "o")
    assert "entity_id: e0.merged_into" in cypher
    assert "WITH coalesce(s, e0) AS e" in cypher
    assert "($rel_types IS NULL OR type(r) IN $rel_types)" in cypher
    assert "ORDER BY coalesce(r.confidence, 0) DESC, entity_id, relationship" in cypher
    assert params["rel_types"] == ["DEVELOPS"]
    assert params["entity_types"] == tools.ORDINARY_ENTITY_TYPES


# ---- behaviour --------------------------------------------------------------

async def test_passage_entities_drop_nameless_excluded_and_merged(passage_read):
    out = await tools.get_entities_in_passage("su", limit=25)
    ids = [e["entity_id"] for e in out["entities"]]
    # Highest importance first, ties broken by entity_id, nulls (as 0) last.
    assert ids == ["e-c", "e-d", "e-a", "e-b"]
    assert out["count"] == 4
    assert all(e["name"] for e in out["entities"])
    assert not {e["type"] for e in out["entities"]} & EXCLUDED


async def test_passage_entities_order_is_stable_across_calls(passage_read):
    first = await tools.get_entities_in_passage("su", limit=25)
    second = await tools.get_entities_in_passage("su", limit=25)
    assert first == second


async def test_search_entities_default_hides_nameless_tokens(search_read):
    out = await tools.search_entities("anything")
    assert [e["entity_id"] for e in out["entities"]] == ["e-c", "e-d", "e-a", "e-b"]
    # Response shape is unchanged.
    assert set(out) == {"query", "entity_type", "count", "entities"}


async def test_search_entities_single_type_still_works(search_read):
    out = await tools.search_entities("anything", entity_type="person")
    assert [e["entity_id"] for e in out["entities"]] == ["e-a", "e-b"]
    assert out["entity_type"] == "person"


async def test_search_entities_explicit_opt_in_returns_other_kinds(search_read):
    out = await tools.search_entities("anything", entity_types=["citation", "language_token"])
    # The caller asked for these kinds, so nameless rows come back.
    assert [e["entity_id"] for e in out["entities"]] == ["t-1", "c-1"]
    _, params = search_read.calls[-1]
    assert params["require_name"] is False


async def test_related_entities_skip_merged_and_excluded(related_read):
    out = await tools.get_related_entities("e-x")
    ids = [r["entity_id"] for r in out["related"]]
    assert "m-1" not in ids and "t-1" not in ids and "x-1" not in ids
    assert ids == ["e-c", "e-d", "e-a", "e-b"]
    assert set(out) == {"entity_id", "count", "related"}


async def test_limit_is_still_clamped(passage_read):
    await tools.get_entities_in_passage("su", limit=9999)
    _, params = passage_read.calls[0]
    assert params["n"] == tools.config.MAX_LIMIT


def test_blank_type_list_keeps_default_name_requirement():
    assert tools._entity_params(["  "]) == tools._entity_params(None)
