"""Summarize a paired run. Input rows use the frozen question file's 1-based positions."""
import csv
import math
import statistics
import sys
from pathlib import Path


def load(path):
    with Path(__file__).with_name("search_100.tsv").open(encoding="utf-8") as file:
        questions = list(csv.DictReader(file, delimiter="\t"))
    with Path(path).open(encoding="utf-8") as file:
        scores = list(csv.DictReader(file, delimiter="\t"))
    if len(questions) != 100 or [r["id"] for r in scores] != [str(i) for i in range(1, 101)]:
        raise ValueError("Expected 100 complete results in question order")
    return [dict(question, **score) for question, score in zip(questions, scores, strict=True)]


def hits(rows, column, k=6):
    return {r["id"] for r in rows if 0 < int(r[column]) <= k}


def report(rows):
    print("| Set | Questions | Public | Previous PR | Candidate | Gained | Lost |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    groups = [("All", rows)]
    for key in ("collection", "language"):
        for name in dict.fromkeys(r[key] for r in rows):
            groups.append((name, [r for r in rows if r[key] == name]))
    for name, group in groups:
        a, b = hits(group, "before"), hits(group, "after")
        print(f"| {name} | {len(group)} | {len(hits(group, 'public'))} | {len(a)} | {len(b)} "
              f"| {len(b - a)} | {len(a - b)} |")
    print()
    for k in (1, 3, 6):
        print(f"Top {k}", [len(hits(rows, key, k)) for key in ("public", "before", "after")])
    a, b = hits(rows, "before"), hits(rows, "after")
    print("Gained", sorted(map(int, b - a)), "Lost", sorted(map(int, a - b)))
    # Exact two-sided McNemar test, conditioning on the number of discordant pairs.
    n = len(a ^ b)
    smaller = min(len(a - b), len(b - a))
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(smaller + 1)) / 2**n)
    print(f"Paired p-value {p:.4g}")
    for version in ("before", "after"):
        calls = sum(int(r[version + "_calls"]) for r in rows)
        timeouts = sum(int(r[version + "_timeout"]) for r in rows)
        seconds = statistics.mean(float(r[version + "_seconds"]) for r in rows)
        print(f"{version} {calls} calls, {timeouts} timeouts, {seconds:.3f}s mean extra time")


if __name__ == "__main__":
    report(load(sys.argv[1]))
