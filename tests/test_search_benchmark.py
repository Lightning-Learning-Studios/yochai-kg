"""Offline safeguards for the paired primary-reference benchmark."""
import csv
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock

from scripts import compare_search as bench
from scripts.search_bench import CASES, CHECKS


def test_questions_are_disjoint_and_balanced():
    with bench.QUESTIONS.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    queries = {r["query"].casefold() for r in rows}
    targets = {r["target"] for r in rows}
    assert len(rows) == len(queries) == len(targets) == 100
    assert queries.isdisjoint(q.casefold() for q, _, _ in CASES + CHECKS)
    assert targets.isdisjoint(ref for _, _, ref in CASES + CHECKS)
    assert Counter(r["collection"] for r in rows) == {"Tanakh": 50, "Bavli": 30, "Mishnah": 20}
    assert Counter(r["language"] for r in rows) == {"en": 80, "he": 20}


async def test_share_identical_requests_and_charge_both_versions(monkeypatch):
    async def recover(first, scope, limit, search, lookup):
        assert first.query == "test"
        first.query = "mutated locally"
        return await search("second", scope, limit)

    stub = SimpleNamespace(recover_primary=recover)
    call = AsyncMock(side_effect=[
        {"query": "test", "count": 0},
        {"query": "second", "count": 1, "passages": [{"reference": "Genesis 1:1", "id": "bereishit_1_1"}]},
    ])
    monkeypatch.setattr(bench, "call", call)
    ticks = iter([1.0, 2.5])
    monkeypatch.setattr(bench, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    result = await bench.compare(None, {"query": "test", "target": "Genesis 1:1"}, [stub, stub])
    assert call.await_count == 2
    assert result == [0, 1, 1, 1.5, 0, 1, 1, 1.5, 0]


async def test_late_retry_falls_back_to_first_results(monkeypatch):
    async def recover(first, scope, limit, search, lookup):
        return await search("late", scope, limit)

    call = AsyncMock(side_effect=[
        {"query": "test", "count": 1, "passages": [{"reference": "Genesis 1:1", "id": "bereishit_1_1"}]},
        {"query": "late", "count": 0},
    ])
    monkeypatch.setattr(bench, "call", call)
    ticks = iter([0.0, 5.1])
    monkeypatch.setattr(bench, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    result = await bench.compare(None, {"query": "test", "target": "Genesis 1:1"},
                                 [SimpleNamespace(recover_primary=recover)])
    assert result == [1, 1, 1, 5, 1]


def test_saved_evaluation_is_complete_and_respects_budgets():
    from scripts.search_report import load

    rows = load(bench.QUESTIONS.parents[1] / "docs/plugin/search-100-results.tsv")
    for row in rows:
        assert all(0 <= int(row[key]) <= 6 for key in ("public", "before", "after"))
        for key, limit in (("before", 1), ("after", 2)):
            assert 0 <= int(row[key + "_calls"]) <= limit
            assert 0 <= float(row[key + "_seconds"]) <= 5
            if int(row[key + "_timeout"]):
                assert row[key] == row["public"]
