"""Contract and failure cases for the optional open-server CPU index."""
import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from gateway import models as M
from gateway import open_tools as tools
from gateway import primary_runtime as runtime

ROW = ("Tanakh", "Genesis 1:3", "bereishit_1_3", "Let there be light", "יהי אור", "sefaria")


class Index:
    model = True

    def retrieve(self, query):
        return SimpleNamespace(order=[1], pool=[1, 2])

    def refine(self, query, candidates):
        return [2, 1]

    def unique(self, order, limit):
        return order[:limit]


async def test_vector_fallback_on_disabled_and_failed_model():
    index = Index()
    engine = runtime.Runtime(index)
    try:
        assert await engine.search("light", 1) == [2]
        index.model = None
        assert await engine.search("light", 1) == [1]
        index.model = True

        def fail(*args):
            raise RuntimeError("model error")

        index.refine = fail
        assert await engine.search("light", 1) == [1]
        assert engine.stats == {"reranked": 1, "vector": 1, "vector_error": 1}
    finally:
        engine.close()


async def test_timeout_keeps_native_slot_until_worker_finishes():
    release = threading.Event()
    entered = threading.Event()
    index = Index()

    def slow(*args):
        entered.set()
        release.wait(5)
        return [2]

    index.refine = slow
    engine = runtime.Runtime(index, slots=1, deadline=0.1)
    try:
        assert await engine.search("light", 1) == [1]
        assert entered.is_set()
        assert await engine.search("next", 1) == [1]
        assert engine.stats == {"vector_timeout": 1, "vector_busy": 1}
    finally:
        release.set()
        engine.close()


async def test_cancel_does_not_create_new_capacity():
    entered, release = threading.Event(), threading.Event()

    def slow():
        entered.set()
        release.wait(5)

    workers = runtime.Workers(1)
    try:
        job = asyncio.create_task(workers.run(slow, timeout=3))
        assert await asyncio.to_thread(entered.wait, 2)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        with pytest.raises(runtime.Saturated):
            await workers.run(slow, timeout=1)
    finally:
        release.set()
        workers.close()


async def test_primary_mode_keeps_credits_links_and_caps(monkeypatch):
    rows = [("Bavli", f"Shabbat {i}a", f"bavli-shabbat_{2*i-1}_1", "word " * 900, "אור " * 900, "dicta")
            for i in range(2, 14)]
    engine = SimpleNamespace(search=AsyncMock(return_value=rows))
    monkeypatch.setattr(runtime, "runtime", engine)
    token = tools.current_client.set("claude")
    try:
        result = await tools.search_passages("  light  ", limit=19, primary_only=True)
    finally:
        tools.current_client.reset(token)
    engine.search.assert_awaited_once_with("light", 12)
    assert result.count == 12
    assert sum(len(p.english) + len(p.hebrew) for p in result.passages) <= tools.RESPONSE_CHARS
    for hit in result.passages:
        assert hit.truncated and "Dicta" in hit.translation_source
        assert hit.id in hit.link and "utm_content=claude" in hit.link
    with pytest.raises(ValueError):
        await tools.search_passages("light", "Genesis", primary_only=True)


async def test_library_scope_and_empty_result_guard(monkeypatch):
    result = M.SearchPassagesResult(query="ab", count=0)
    library = AsyncMock(return_value=result)
    engine = SimpleNamespace(search=AsyncMock(return_value=[ROW]))
    monkeypatch.setattr(tools, "_search_once", library)
    monkeypatch.setattr(runtime, "runtime", engine)
    assert await tools.search_passages("ab", "Rashi") is result
    engine.search.assert_not_awaited()
    assert await tools.search_passages("ab") is result
    engine.search.assert_awaited_once()
    engine.search.return_value = None
    with pytest.raises(tools.Busy):
        await tools.search_passages("ab", primary_only=True)
    assert await tools.search_passages("ab") is result


async def test_blend_preserves_library_leader_and_deduplicates(monkeypatch):
    first = M.Passage(reference="Commentary", id="a", english="light")
    same = M.Passage(reference=ROW[1], id=ROW[2], english=ROW[3])
    library = AsyncMock(return_value=M.SearchPassagesResult(query="light", count=2, passages=[first, same]))
    monkeypatch.setattr(tools, "_search_once", library)
    monkeypatch.setattr(runtime, "runtime", SimpleNamespace(search=AsyncMock(return_value=[ROW])))
    found = await tools.search_passages("light")
    assert [p.reference for p in found.passages] == ["Commentary", ROW[1]]
    library.side_effect = tools.Busy()
    partial = await tools.search_passages("light")
    assert partial.count == 1 and partial.message and partial.passages[0].reference == ROW[1]


@pytest.mark.parametrize("limit", [1, 6])
async def test_empty_library_keeps_supported_primary_matches(monkeypatch, limit):
    query = "Where is the light called day?"
    first = M.SearchPassagesResult(query=query, count=0, message="No matches")
    hit = ("Tanakh", "Genesis 1:5", "bereishit_1_5", "God called the light day", "", "sefaria")
    engine = SimpleNamespace(search=AsyncMock(return_value=[hit, ROW][:limit]))
    monkeypatch.setattr(tools, "_search_once", AsyncMock(return_value=first))
    monkeypatch.setattr(runtime, "runtime", engine)
    result = await tools.search_passages(query, limit=limit)
    assert result.query == query and result.count == 1 and not result.message
    assert [p.reference for p in result.passages] == [hit[1]]
    assert result.passages[0].translation_source and result.passages[0].link
    engine.search.return_value = [ROW]
    assert await tools.search_passages(query, limit=limit) is first
    engine.search.return_value = []
    assert await tools.search_passages(query, limit=limit) is first


async def test_empty_library_matches_unpointed_hebrew(monkeypatch):
    query = "ויאמר אלהים"
    first = M.SearchPassagesResult(query=query, count=0)
    hit = ("Tanakh", "Genesis 1:3", "bereishit_1_3", "", "וַיֹּאמֶר אֱלֹהִים", None)
    engine = SimpleNamespace(search=AsyncMock(return_value=[hit]))
    monkeypatch.setattr(tools, "_search_once", AsyncMock(return_value=first))
    monkeypatch.setattr(runtime, "runtime", engine)
    assert await tools.search_passages(query, "Rashi") is first
    engine.search.assert_not_awaited()
    result = await tools.search_passages(query)
    assert result.count == 1 and result.passages[0].hebrew == hit[4]
