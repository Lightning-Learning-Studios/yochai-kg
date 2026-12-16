"""Measure the public endpoint and the pre-experiment PR on the frozen prompts."""
import asyncio
import csv
import sys
import time
from pathlib import Path

import httpx

from gateway import models as M
from scripts.compare_search import call, revision
from scripts.search_bench import rank

PR = "3321b0742d2e0876784e645d6715de60d8e2ea4d"


async def run(row, client, model):
    async def search(q, scope, limit):
        return M.SearchPassagesResult(**await call(client, "search_passages", query=q, text=scope, limit=limit))

    async def lookup(ref):
        return M.PassageResult(**await call(client, "get_passage", reference=ref))

    start = time.perf_counter()
    first = await search(row["query"], None, 6)
    public = time.perf_counter()
    timed_out = False
    try:
        result = await asyncio.wait_for(model.recover_primary(first, None, 6, search, lookup), 5)
    except TimeoutError:
        result = first
        timed_out = True
    end = time.perf_counter()
    return [rank(first, row["target"]), rank(result, row["target"]),
            round(1000 * (public - start), 2), round(1000 * (end - start), 2), int(timed_out)]


async def main():
    model = revision(PR)
    with Path(__file__).with_name("primary_holdout.tsv").open() as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["id", "public", "pr", "public_ms", "pr_ms", "timeout"])
    async with httpx.AsyncClient(timeout=40, headers={"Accept": "application/json, text/event-stream"}) as client:
        for i in range(0, len(rows), 2):
            pair = await asyncio.gather(*(run(row, client, model) for row in rows[i:i+2]))
            for number, result in enumerate(pair, i+1):
                writer.writerow([number, *result])
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(main())
