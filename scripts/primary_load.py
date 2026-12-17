"""Loopback HTTP load test against an isolated gateway. Never targets the public endpoint."""

import argparse
import asyncio
import csv
import json
import math
import statistics
import time
from collections import Counter
from pathlib import Path

import httpx

from gateway.models import SearchPassagesResult
from scripts.search_bench import rank


async def query(client, prompt, primary_only=True):
    start = time.perf_counter()
    response = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "search_passages", "arguments": {"query": prompt, "primary_only": primary_only, "limit": 6}},
        },
    )
    response.raise_for_status()
    reply = response.json()["result"]
    if reply.get("isError"):
        raise RuntimeError(reply["content"][0]["text"])
    result = SearchPassagesResult(**reply["structuredContent"])
    elapsed = (time.perf_counter() - start) * 1000
    if not (result.query == prompt and result.count == len(result.passages) <= 6):
        raise ValueError("Invalid count or query")
    if len({p.reference for p in result.passages}) != result.count:
        raise ValueError("Duplicate reference")
    if sum(len(p.english or "") + len(p.hebrew or "") for p in result.passages) > 14000:
        raise ValueError("Response exceeds excerpt budget")
    for p in result.passages:
        if not (
            p.link and p.id and p.id in p.link and (p.english or p.hebrew) and (not p.english or p.translation_source)
        ):
            raise ValueError("Invalid passage metadata")
    return result, elapsed


async def run(client, rows, width, path, primary_only):
    async def counts():
        return Counter((await client.get("/healthz")).json()["primary"]["counts"])

    before = await counts()
    gate = asyncio.Semaphore(width)

    async def measure(i, row):
        async with gate:
            try:
                reply, latency = await query(client, row["query"], primary_only)
                return [
                    i,
                    rank(reply, row["target"]),
                    round(latency, 2),
                    "",
                    "|".join(p.reference for p in reply.passages),
                ]
            except (ValueError, KeyError, RuntimeError, httpx.HTTPError) as exc:
                return [i, 0, 0, type(exc).__name__, ""]

    start = time.perf_counter()
    results = await asyncio.gather(*(measure(i, row) for i, row in enumerate(rows, 1)))
    elapsed = time.perf_counter() - start
    delta = await counts() - before
    times = sorted(r[2] for r in results if not r[3])
    with path.with_suffix(".tsv").open("w") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(["id", "rank", "ms", "error", "references"])
        writer.writerows(results)
    if not times:
        raise RuntimeError("All requests failed")
    stats = {
        "concurrency": width,
        "errors": len(rows) - len(times),
        "modes": delta,
        "hits": [sum(0 < r[1] <= k for r in results) for k in (1, 3, 6)],
        "p50": round(statistics.median(times), 1),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "p99": times[math.ceil(0.99 * len(times)) - 1],
        "qps": round(len(times) / elapsed, 2),
    }
    print(json.dumps(stats), flush=True)
    path.with_suffix(".json").write_text(json.dumps(stats) + "\n")
    if stats["errors"]:
        raise RuntimeError("Incomplete load run")


async def main(args):
    with Path(__file__).with_name("primary_holdout.tsv").open() as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{args.port}",
        timeout=15,
        trust_env=False,
        headers={"Accept": "application/json, text/event-stream"},
    ) as client:
        await query(client, "welcoming guests")
        for width in args.width:
            await run(client, rows, width, Path(f"{args.output}-{width}"), not args.mixed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=19871)
    parser.add_argument("--width", nargs="+", type=int, default=[1, 4, 8])
    parser.add_argument("--output", required=True)
    parser.add_argument("--mixed", action="store_true", help="Use only with an isolated graph fixture")
    asyncio.run(main(parser.parse_args()))
