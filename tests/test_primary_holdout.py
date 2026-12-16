"""These tests check the saved evaluation without loading the local GPU models."""
import csv
from collections import Counter
from pathlib import Path

from scripts.search_bench import CASES, CHECKS

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    with (ROOT / path).open(encoding="utf-8") as file:
        return list(csv.DictReader(file, delimiter="\t"))


def test_holdout_has_no_repeat_targets_or_prompts():
    old = read("scripts/search_100.tsv")
    new = read("scripts/primary_holdout.tsv")
    previous = [(r["query"], r["target"]) for r in old] + [(q, t) for q, _, t in CASES + CHECKS]
    assert len(new) == len({r["target"] for r in new}) == len({r["query"] for r in new}) == 100
    assert {r["target"] for r in new}.isdisjoint(t for _, t in previous)
    assert {r["query"].casefold() for r in new}.isdisjoint(q.casefold() for q, _ in previous)
    assert Counter((r["collection"], r["language"]) for r in new) == {
        ("Tanakh", "en"): 40, ("Tanakh", "he"): 10,
        ("Bavli", "en"): 24, ("Bavli", "he"): 6,
        ("Mishnah", "en"): 16, ("Mishnah", "he"): 4,
    }
    assert sum(r["query"].endswith("?") for r in new) >= 30


def test_saved_ranks_match_the_actual_returned_references():
    prompts = read("scripts/primary_holdout.tsv")
    results = read("docs/plugin/primary-results.tsv")
    assert len(results) == 100
    for i, (q, r) in enumerate(zip(prompts, results, strict=True), 1):
        assert int(r["id"]) == i
        refs = r["returned_refs"].split(" | ")
        assert len(refs) == len(set(refs)) <= 6
        expected = refs.index(q["target"]) + 1 if q["target"] in refs else 0
        assert int(r["reranked"]) == expected
        for method in ("primary", "expanded", "dense", "reranked", "reranked_expanded"):
            assert 0 <= int(r[method]) <= 6
            assert float(r[method + "_ms"]) >= 0
