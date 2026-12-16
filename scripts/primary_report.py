"""Recompute accuracy and timing tables from the committed primary-search results."""
import csv
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    with (ROOT / path).open(encoding="utf-8") as file:
        return list(csv.DictReader(file, delimiter="\t"))


def summarize(questions, scores, method):
    if len(questions) != 100 or [r["id"] for r in scores] != [str(i) for i in range(1, 101)]:
        raise ValueError("Incomplete results or incorrect order")
    ranks = [int(r[method]) for r in scores]
    times = sorted(float(r[method + "_ms"]) for r in scores)
    hits = [sum(0 < rank <= k for rank in ranks) for k in (1, 3, 6)]
    print(f"| {method} | {' | '.join(map(str, hits))} | {statistics.median(times):.1f} "
          f"| {times[math.ceil(0.95 * len(times)) - 1]:.1f} |")
    return [q for q, rank in zip(questions, ranks, strict=True) if 0 < rank <= 6]


if __name__ == "__main__":
    questions = read("scripts/primary_holdout.tsv")
    local = read("docs/plugin/primary-results.tsv")
    remote = read("docs/plugin/primary-baseline.tsv")
    print("| Method | First | First three | First six | Median ms | P95 ms |")
    print("|---|---:|---:|---:|---:|---:|")
    for method in ("public", "pr"):
        summarize(questions, remote, method)
    for method in ("primary", "expanded", "dense", "reranked_expanded", "reranked"):
        selected = summarize(questions, local, method)
    for key in ("collection", "language"):
        for name in dict.fromkeys(q[key] for q in questions):
            print(name, sum(q[key] == name for q in selected), "/", sum(q[key] == name for q in questions))
