"""Paired evaluation before rollout. Run python -m scripts.compare_search > results.tsv."""
import asyncio
import csv
import importlib.util
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from gateway import models as M
from scripts.search_bench import rank

QUESTIONS = Path(__file__).with_name("search_100.tsv")
BASE = "0d8ded9ac0f5b7ec17313cc729e5c1e6565419e9"
CANDIDATE = "3d129147bb86a184cc40f6a5e986a8164be10926"


def revision(commit):
    """Use only the two pinned gateway versions, with the same model types."""
    code = subprocess.check_output(["git", "show", f"{commit}:gateway/open_tools.py"])
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "version.py"
        path.write_bytes(code)
        spec = importlib.util.spec_from_file_location("gateway.version", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


async def call(client, name, **args):
    response = await client.post("https://mcp.yochai.wiki/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args},
    })
    response.raise_for_status()
    result = response.json()["result"]
    if result.get("isError"):
        raise RuntimeError(result["content"][0]["text"])
    return result["structuredContent"]


async def compare(client, row, versions):
    # Cache only within this pair. Charge the same network time for a replay.
    cache = {}
    elapsed = 0.0
    calls = 0

    async def request(name, **args):
        nonlocal elapsed, calls
        key = (name, tuple(args.items()))
        if key not in cache:
            start = time.monotonic()
            data = await call(client, name, **args)
            cache[key] = (data, time.monotonic() - start)
        data, cost = cache[key]
        elapsed += cost
        calls += 1
        if elapsed > 5:
            raise TimeoutError
        return data

    async def search(q, scope, limit):
        return M.SearchPassagesResult(**await request("search_passages", query=q, text=scope, limit=limit))

    async def lookup(ref):
        return M.PassageResult(**await request("get_passage", reference=ref))

    data = await call(client, "search_passages", query=row["query"], text=None, limit=6)
    first = M.SearchPassagesResult(**data)
    result = [rank(first, row["target"])]
    for version in versions:
        elapsed = 0.0
        calls = 0
        try:
            after = await version.recover_primary(first.model_copy(deep=True), None, 6, search, lookup)
        except TimeoutError:
            after = first
        result.extend([rank(after, row["target"]), calls, round(min(elapsed, 5), 3), int(elapsed > 5)])
    return result


async def main():
    versions = [revision(BASE), revision(CANDIDATE)]
    with QUESTIONS.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["id", "public", "before", "before_calls", "before_seconds", "before_timeout",
                     "after", "after_calls", "after_seconds", "after_timeout"])
    async with httpx.AsyncClient(timeout=40, headers={"Accept": "application/json, text/event-stream"}) as client:
        for i in range(0, len(rows), 2):
            pair = await asyncio.gather(*(compare(client, row, versions) for row in rows[i:i + 2]))
            for number, result in enumerate(pair, i + 1):
                writer.writerow([number, *result])
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(main())
