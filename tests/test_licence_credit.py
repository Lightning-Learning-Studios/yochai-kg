"""Licence credit lines for English that requires attribution (CC-BY). Offline."""
from gateway import config
from gateway import open_tools as T
from gateway.refs import Catalog, TextInfo

ENGLISH = ("And this is the beginning of wisdom: a person should first know that the Holy One, blessed be He, "
           "fills the whole world and there is no place empty of Him.")
ATT = ("English: The Beginning of Wisdom, trans. by Rabbi Amiram Markel and Michoel Tzvi Wolkenfeld, 2022. "
       "From Sefaria (sefaria.org). License: CC BY 3.0.")
URL = "https://creativecommons.org/licenses/by/3.0/"
UNIT = {"att": ATT, "url": URL, "en": ENGLISH}


def test_credit_line_replaces_the_generic_source_when_the_english_is_licensed():
    out = T.credit("sefaria", ENGLISH, [UNIT])
    assert out == f"{ATT} License text: {URL}"


def test_no_credit_for_another_translation_of_the_same_passage():
    out = T.credit("dicta", "An older machine English of the same lines.", [UNIT])
    assert "Dicta" in out and "License" not in out


def test_window_with_two_licensed_passages_names_each_once():
    other = {"att": "English: Orchot Tzaddikim, trans. Seymour J. Cohen. License: CC BY 3.0.", "url": URL,
             "en": "Pride is the root of many faults."}
    shown = ENGLISH + " Pride is the root of many faults. " + ENGLISH
    out = T.credit("sefaria", shown, [UNIT, other, UNIT])
    assert out.count("Beginning of Wisdom") == 1 and "Orchot Tzaddikim" in out


def test_off_switch(monkeypatch):
    monkeypatch.setattr(config, "LICENCE_CREDITS", False)
    assert T.credit("sefaria", ENGLISH, [UNIT]).startswith("English from the Sefaria library")


def test_existing_credits_are_unchanged_without_licence_units():
    assert T.credit("sefaria", "text") == T.credit("sefaria", "text", [])
    assert T.credit("sefaria", None, [UNIT]) is None            # no English, so nothing to credit


def test_exact_passage_rows_carry_their_credit():
    catalog = Catalog([TextInfo(slug="reishit-chochmah", title="Reishit Chochmah", genre="kabbalah")])
    row = {"canonical_id": "reishit-chochmah_1_11", "text_slug": "reishit-chochmah", "hebrew_text": "",
           "english_text": ENGLISH, "en_source": "sefaria", "en_attribution": ATT, "en_license_url": URL}
    assert T._tu_credit_units(row) == [UNIT]
    passage = T._tu_passage(row, catalog, [100000])
    assert passage.translation_source == f"{ATT} License text: {URL}"
    plain = T._tu_passage(dict(row, en_attribution=None), catalog, [100000])
    assert plain.translation_source.startswith("English from the Sefaria library")


def test_short_credit_must_match_whole_words():
    assert T.licence_credits("A broadened road.", [{"en": "road", "att": "Road"}]) == ["Road"]
    assert T.licence_credits("A broadened path.", [{"en": "road", "att": "Road"}]) == []
    assert T.licence_credits("A roadside.", [{"en": "road", "att": "Road"}]) == []


def test_repeated_line_does_not_credit_an_unseen_unit():
    units = [{"en": "A line.", "att": "First"}, {"en": "A line.", "att": "Second"}]
    original = "A line. A line."
    excerpt, _ = T._clip(original, [8])
    assert T.licence_credits(excerpt, units, original=original) == ["First"]
    assert T.licence_credits(original, units) == ["First", "Second"]
