"""Offline primary source recovery tests."""
import runpy
from unittest.mock import AsyncMock

from gateway import models as M
from gateway import open_tools as T
from scripts.search_bench import rank


def result(query, *passages, text=None):
    return M.SearchPassagesResult(query=query, passages=list(passages), count=len(passages), text=text)


def passage(slug, reference, english):
    return M.Passage(id=slug + "_1_1", reference=reference, english=english)


async def test_search_skips_recovery_by_default(monkeypatch):
    monkeypatch.delenv("YOCHAI_SEARCH_RECOVERY", raising=False)
    defaults = runpy.run_path(T.config.__file__)
    monkeypatch.setattr(T.config, "OPEN_SEARCH_RECOVERY", defaults["OPEN_SEARCH_RECOVERY"])
    first = result("lying for the sake of peace")
    search = AsyncMock(return_value=first)
    recover = AsyncMock()
    monkeypatch.setattr(T, "_search_once", search)
    monkeypatch.setattr(T, "recover_primary", recover)
    assert await T.search_passages(first.query, limit=1) is first
    search.assert_awaited_once_with(first.query, None, 1)
    recover.assert_not_awaited()


async def test_retry_respects_scope_and_returns_the_original_query(monkeypatch):
    monkeypatch.setenv("YOCHAI_SEARCH_RECOVERY", "1")
    enabled = runpy.run_path(T.config.__file__)
    monkeypatch.setattr(T.config, "OPEN_SEARCH_RECOVERY", enabled["OPEN_SEARCH_RECOVERY"])
    first = result("lying for the sake of peace", text="Yevamot")
    hit = passage("bavli-yevamot", "Yevamot 65b", "depart from the truth to preserve peace")
    search = AsyncMock(side_effect=[first, result("alternate", hit)])
    monkeypatch.setattr(T, "_search_once", search)
    found = await T.search_passages(first.query, "Yevamot", 1)
    assert found.query == first.query and found.text == first.text and found.passages == [hit]
    assert search.await_count == 2
    search.assert_awaited_with("depart from the truth for the sake of peace", "Yevamot", 6)


async def test_keep_strong_answer_and_do_not_cross_text_boundaries():
    hit = passage("bavli-shabbat", "Shabbat 31a", "hateful to your fellow")
    first = result("hateful to your fellow", hit)
    unused = AsyncMock()
    assert await T.recover_primary(first, None, 6, unused, unused) is first
    comment = passage("rashi-on-shabbat", "Rashi on Shabbat 31a", hit.english)
    scoped = result(first.query, comment, text="Rashi on Shabbat")
    assert await T.recover_primary(scoped, scoped.text, 6, unused, unused) is scoped
    unused.assert_not_awaited()


async def test_follow_commentary_verify_text_and_keep_credit():
    comment = passage("chizkuni", "Chizkuni, Deuteronomy 6:4:2", "comment")
    comment.hebrew = "שמע ישראל"
    first = result("שמע ישראל", comment)
    verse = M.Passage(reference="Deuteronomy 6:4", id="devarim_6_4", hebrew="שְׁמַ֖עיִשְׂרָאֵ֑ל")
    source = M.PassageResult(reference=verse.reference, found=True, segments=[verse], translation_source="Example")
    lookup = AsyncMock(return_value=source)
    after = await T.recover_primary(first, None, 1, AsyncMock(), lookup)
    lookup.assert_awaited_once_with(verse.reference)
    assert after.count == 1 and after.passages[0].translation_source == "Example"
    assert verse.translation_source is None
    source.segments = [verse.model_copy(update={"hebrew": "ישראל"})]
    assert await T.recover_primary(first, None, 1, AsyncMock(), lookup) is first


async def test_weak_keyword_retry_can_fail_without_losing_results():
    first = result("where do I find welcoming guests")
    retry = AsyncMock(side_effect=T.Busy())
    assert await T.recover_primary(first, None, 6, retry, AsyncMock()) is first
    retry.assert_awaited_once_with("welcoming guests", None, 6)


def citation_target(passages, terms):
    choices = T._citation_options(passages, terms)
    return choices[0][0] if choices else None


def test_require_distinct_works_for_a_repeated_reference():
    p = passage("book", "Book 1", "Genesis 1:2 and Genesis 1:2")
    assert citation_target([p, p], {"light", "dark"}) is None
    assert citation_target([p, passage("other", "Other 1", "Genesis 1:2")], {"light", "dark"}) == "Genesis 1:2"
    assert T._translation_query("lying down") == "lying down"


def test_benchmark_counts_ranges_without_credit_for_commentaries():
    first = result("justice", passage("rashi", "Rashi on Deuteronomy 16:20", "Justice"),
                   passage("devarim", "Deuteronomy 16:19-20", "Justice"))
    assert rank(first, "Deuteronomy 16:20") == 2
    assert rank(first, "Deuteronomy 16:2") == 0


def test_citation_aliases_count_independent_works_even_after_an_earlier_excerpt():
    excerpts = [
        passage("one", "Book 1", "Earlier text"),
        passage("one", "Book 2", "See Vayikra 3:1"),
        passage("two", "Other 1", "See Leviticus 3:1"),
    ]
    assert citation_target(excerpts, {"offering", "peace"}) == "Leviticus 3:1"


def test_rank_citations_near_the_quote_and_preserve_multiword_names():
    text = "Genesis 1:1 " + "x" * 200 + " buying a field (Bava Batra 42a)"
    assert citation_target([passage("one", "One", text)], {"buying", "field"}) == "Bava Batra 42a"
    text = "Mishnah 2:1 of Avos, choose a straight path"
    assert citation_target([passage("one", "One", text)], {"path", "choose"}) == "Pirkei Avot 2:1"


async def test_keyword_retry_keeps_two_sources_and_budget():
    first = result("the gates of prayer", passage("late", "Comment", "gates"))
    a = passage("bavli-one", "One 4a", "gates of prayer")
    b = passage("mishnah-two", "Two 1:1", "the gates of prayer")
    retry = AsyncMock(return_value=result("gates prayer", a, a, b))
    found = await T.recover_primary(first, None, 2, retry, AsyncMock())
    retry.assert_awaited_once_with("gates prayer", None, 6)
    assert found.passages == [a, b]
    a.english += " " * (T.RESPONSE_CHARS - len(a.english))
    found = await T.recover_primary(first, None, 6, retry, AsyncMock())
    assert found.passages == [a]


async def test_verse_quoted_by_primary_text_does_not_replace_it():
    talmud = passage("bavli-one", "One 2b", "bright light (Genesis 1:3)")
    first = result("bright light", talmud)
    verse = passage("bereishit", "Genesis 1:3", "bright light")
    lookup = AsyncMock(return_value=M.PassageResult(reference=verse.reference, found=True, segments=[verse]))
    found = await T.recover_primary(first, None, 6, AsyncMock(), lookup)
    assert found.passages == [talmud, verse]


def test_feminine_pronoun_requires_the_pointed_form():
    assert T._word_hits("הִ֑וא", {"היא"}) == 1
    assert T._word_hits("הוא", {"היא"}) == 0


async def test_promote_a_late_hit_only_once():
    hit = passage("bavli-one", "One 4a", "gates of prayer")
    comments = [passage(f"late-{i}", f"Comment {i}", "gates") for i in range(3)]
    first = result("the gates of prayer", *comments, hit)
    retry = AsyncMock(return_value=result("gates prayer", hit))
    found = await T.recover_primary(first, None, 6, retry, AsyncMock())
    assert found.passages == [hit, *comments]
    assert first.passages == [*comments, hit]


async def test_follow_a_citation_from_the_keyword_retry():
    first = result("Where is it written that rivers run uphill?")
    comment = passage("gloss", "Gloss on Genesis 1:3:1", "rivers run uphill")
    retry = AsyncMock(return_value=result("rivers run uphill", comment))
    hit = passage("bereishit", "Genesis 1:3", "rivers run uphill")
    lookup = AsyncMock(return_value=M.PassageResult(reference=hit.reference, found=True, segments=[hit]))
    found = await T.recover_primary(first, None, 6, retry, lookup)
    retry.assert_awaited_once_with("rivers run uphill", None, 6)
    lookup.assert_awaited_once_with("Genesis 1:3")
    assert found.passages == [hit] and found.query == first.query


async def test_translation_exception_requires_three_works_and_some_source_evidence():
    comments = [passage(f"work-{i}", "Work", "rivers run uphill (Genesis 1:3)") for i in range(3)]
    hit = passage("bereishit", "Genesis 1:3", "rivers flow upwards")
    lookup = AsyncMock(return_value=M.PassageResult(reference=hit.reference, found=True, segments=[hit]))
    for count in (2, 3):
        first = result("rivers run uphill", *comments[:count])
        found = await T.recover_primary(first, None, 6, AsyncMock(), lookup)
        assert (hit in found.passages) == (count == 3)
    hit.english = "different words"
    assert await T.recover_primary(first, None, 6, AsyncMock(), lookup) is first


async def test_failed_lookups_stop_after_two_attempts():
    comments = [passage(f"work-{i}", f"Gloss on Genesis 1:{i}:1", "rivers run uphill") for i in range(1, 4)]
    first = result("rivers run uphill", *comments)
    lookup = AsyncMock(return_value=M.PassageResult(reference="Genesis 1:1", found=False))
    assert await T.recover_primary(first, None, 6, AsyncMock(), lookup) is first
    assert lookup.await_count == 2
