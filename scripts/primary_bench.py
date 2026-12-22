"""Score frozen primary retrieval methods. Pass the external asset folder and question file."""

import csv
import sys
import time
from pathlib import Path

from scripts.primary_search import Primary


def evaluate(directory, prompts):
    with prompts.open() as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    start = time.perf_counter()
    index = Primary(directory)
    print(f"Loaded {len(index.rows)} passages in {time.perf_counter() - start:.2f}s", file=sys.stderr)
    labels = {row[1] for row in index.rows}
    missing = [row["target"] for row in rows if row["target"] not in labels]
    if missing:
        raise ValueError(f"Unresolved labels: {missing}")
    index.search("welcoming guests")
    index.search("שלום בעולם")
    methods = ["primary", "expanded", "reranked", "dense", "reranked_expanded"]
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["id", *methods, *(m + "_ms" for m in methods), "returned_refs"])
    for number, row in enumerate(rows, 1):
        # Alternate order to distribute warming effects between the two runs.
        runs = {}
        for use_expansion in (bool(number % 2), not bool(number % 2)):
            runs[use_expansion] = index.search(row["query"], expand=use_expansion)
        results, times = runs[False]
        translated, costs = runs[True]
        results[1], times[1] = translated[1], costs[1]
        results.append(translated[2])
        times.append(costs[2])
        target = row["target"]
        ranks = [refs.index(target) + 1 if target in refs else 0 for refs in results]
        writer.writerow([number, *ranks, *(round(t * 1000, 2) for t in times), " | ".join(results[2])])
        sys.stdout.flush()


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]), Path(sys.argv[2]))
