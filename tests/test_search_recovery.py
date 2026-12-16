"""Offline primary source recovery tests."""
from unittest.mock import AsyncMock

from gateway import models as M
from gateway import open_tools as T
from scripts.search_bench import rank


def result(query, *passages, text=None):
    return M.SearchPassagesResult(query=query, passages=list(passages), count=len(passages), text=text)


def passage(slug, reference, english):
    return M.Passage(id=slug + "_1_1", reference=reference, english=english)


async def test_retry_respects_scope_and_returns_the_original_query(monkeypatch):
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


def test_require_distinct_works_for_a_repeated_reference():
    p = passage("book", "Book 1", "Genesis 1:2 and Genesis 1:2")
    assert T._repeated_citation([p, p]) is None
    assert T._repeated_citation([p, passage("other", "Other 1", "Genesis 1:2")]) == "Genesis 1:2"
    assert T._translation_query("lying down") == "lying down"


def test_benchmark_counts_ranges_without_credit_for_commentaries():
    first = result("justice", passage("rashi", "Rashi on Deuteronomy 16:20", "Justice"),
                   passage("devarim", "Deuteronomy 16:19-20", "Justice"))
    assert rank(first, "Deuteronomy 16:20") == 2
    assert rank(first, "Deuteronomy 16:2") == 0
