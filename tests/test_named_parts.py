"""Commentaries on the Torah whose ids repeat the name of the biblical book open by chapter and verse."""
import pytest

from gateway import open_tools as T
from gateway.refs import Catalog, TextInfo


@pytest.fixture(autouse=True)
def catalog():
    T.set_catalog_for_tests(Catalog([TextInfo("torah-temimah-on-genesis", "Torah Temimah on Genesis", "commentary"),
                                     TextInfo("ralbag-on-shemot", "Ralbag on Shemot", "commentary")]))
    yield
    T.set_catalog_for_tests(None)


@pytest.mark.parametrize("slug, prefix, parts", [
    ("torah-temimah-on-genesis", "torah-temimah-on-genesis_1_2_",
     ["torah-temimah-on-genesis_genesis_1_2_", "torah-temimah-on-genesis_genesis_x_1_2_"]),
    ("ralbag-on-shemot", "ralbag-on-shemot_3_", ["ralbag-on-shemot_exodus_3_", "ralbag-on-shemot_exodus_x_3_"]),
    ("ralbag-on-shemot", "ralbag-on-shemot_introduction_", []),
    ("rashi-on-psalms", "rashi-on-psalms_1_", []),
    ("bereishit", "bereishit_1_", []),
])
def test_other_beginnings(slug, prefix, parts):
    assert T._part_prefixes(slug, prefix) == parts


@pytest.mark.parametrize("asked", ["Torah Temimah on Genesis 1", "Torah Temimah on Genesis 1:2"])
async def test_a_citation_opens_a_volume_with_named_parts(monkeypatch, asked):
    async def read(cypher, params=None):
        wanted = [v for k, v in (params or {}).items() if k.startswith("p")]
        ids = [f"torah-temimah-on-genesis_genesis_1_2_{n}" for n in (10, 2)]
        return [{"canonical_id": i, "text_slug": "torah-temimah-on-genesis", "english_text": "Words", "hebrew_text": "עברית",
                 "en_source": "dicta"} for i in ids if "STARTS WITH $p" in cypher and any(i.startswith(w) for w in wanted)]

    monkeypatch.setattr(T, "_read", read)
    data = await T.get_passage(asked)
    assert data.found and data.reference == asked and data.message is None
    assert [s.id.rsplit("_", 1)[1] for s in data.segments] == ["2", "10"]
