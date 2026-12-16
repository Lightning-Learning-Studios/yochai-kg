"""Compare the public baseline with local recovery. Run python -m scripts.search_bench before rollout."""
import argparse
import asyncio
import re
import statistics
import time

import httpx

from gateway import models as M
from gateway import open_tools as tools

# Exact primary source prefixes. A commentary does not count as a hit.
CASES = [
    ("lying for the sake of peace", None, "Yevamot 65b"),
    ("lying for the sake of peace", "Yevamot", "Yevamot 65b"),
    ("may I lie to keep the peace", None, "Yevamot 65b"),
    ("alter the truth for the sake of peace", None, "Yevamot 65b"),
    ("saving a life overrides Shabbat", None, "Yoma 85b"),
    ("the oven of Akhnai", None, "Bava Metzia 59b"),
    ("embarrassing someone in public is like shedding blood", None, "Bava Metzia 58b"),
    ("the world stands on three things", None, "Pirkei Avot 1:2"),
    ("love your neighbor as yourself", None, "Leviticus 19:18"),
    ("honor your father and your mother", None, "Exodus 20:12"),
    ("if I am not for myself who is for me", None, "Pirkei Avot 1:14"),
    ("what is hateful to you do not do to your fellow", None, "Shabbat 31a"),
    ("visiting the sick takes away one sixtieth of the illness", None, "Nedarim 39b"),
    ("welcoming guests is greater than receiving the divine presence", None, "Shabbat 127a"),
    ("לא בשמים היא", None, "Deuteronomy 30:12"),
    ("שמע ישראל", None, "Deuteronomy 6:4"),
    # Additional queries set aside until the fallback rules were fixed.
    ("do not stand idly by the blood of your neighbor", None, "Leviticus 19:16"),
    ("justice justice shall you pursue", None, "Deuteronomy 16:20"),
    ("the beginning of wisdom is fear of the Lord", None, "Proverbs 9:10"),
    ("the reward for a mitzvah is a mitzvah", None, "Pirkei Avot 4:2"),
    ("all Israel are responsible for one another", None, "Shevuot 39a"),
    ("a time to be born and a time to die", None, "Ecclesiastes 3:2"),
    ("the Torah is not in heaven", None, "Deuteronomy 30:12"),
    ("who is rich one who is happy with his portion", None, "Pirkei Avot 4:1"),
    ("quantum microprocessor lithography", None, None),
    ("zqxvplm trwqzz", "Yevamot", None),
]


# Additional queries selected before running the revised recovery code on them.
CHECKS = [
    ("Am I my brother's keeper", None, "Genesis 4:9"),
    ("an eye for an eye a tooth for a tooth", None, "Exodus 21:24"),
    ("you shall be holy for I am holy", None, "Leviticus 19:2"),
    ("choose life so that you and your children may live", None, "Deuteronomy 30:19"),
    ("a soft answer turns away wrath", None, "Proverbs 15:1"),
    ("who is wise one who learns from everyone", None, "Pirkei Avot 4:1"),
    ("the day is short and the work is great", None, "Pirkei Avot 2:15"),
    ("everything is in the hands of heaven except fear of heaven", None, "Berakhot 33b"),
    ("these and those are the words of the living God", None, "Eruvin 13b"),
    ("ואהבת לרעך כמוך", None, "Leviticus 19:18"),
    ("צדק צדק תרדף", None, "Deuteronomy 16:20"),
    ("אין חדש תחת השמש", None, "Ecclesiastes 1:9"),
]


def rank(result, target):
    for i, passage in enumerate(result.passages, 1):
        ref = passage.reference
        if ref == target or ref.startswith(target + "-"):
            return i
        # A verse in a returned range counts. A commentary on the same verse does not.
        span = re.fullmatch(r"(.+:)([0-9]+)-([0-9]+)", ref)
        if span and target.startswith(span[1]):
            verse = target[len(span[1]):]
            if verse.isdigit() and int(span[2]) <= int(verse) <= int(span[3]):
                return i
    return 0


async def main(cases):
    # The control must be a deployment of the original search without this fallback.
    async with httpx.AsyncClient(timeout=40, headers={"Accept": "application/json, text/event-stream"}) as client:
        async def call(name, **args):
            response = await client.post("https://mcp.yochai.wiki/mcp", json={
                "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args},
            })
            response.raise_for_status()
            result = response.json()["result"]
            if result.get("isError"):
                raise RuntimeError(result["content"][0]["text"])
            return result["structuredContent"]

        async def search(q, scope, limit):
            return M.SearchPassagesResult(**await call("search_passages", query=q, text=scope, limit=limit))

        async def lookup(ref):
            return M.PassageResult(**await call("get_passage", reference=ref))

        ranks, costs = [], []
        print("| Query | Target | Before | After | Added seconds |", flush=True)
        print("|---|---|---:|---:|---:|")
        for q, scope, target in cases:
            first = await search(q, scope, 6)
            start = time.monotonic()
            try:
                after = await asyncio.wait_for(tools.recover_primary(first, scope, 6, search, lookup), 5)
            except TimeoutError:
                after = first
            costs.append(time.monotonic() - start)
            if target:
                a, b = rank(first, target), rank(after, target)
                ranks.append((a, b))
            else:
                a, b = first.count, after.count
            print(f"| {q}{' (' + scope + ')' if scope else ''} | {target or 'control, result count'} "
                  f"| {a} | {b} | {costs[-1]:.2f} |", flush=True)
        print()
        for k in (1, 3, 6):
            print(f"Top {k}", [sum(0 < r <= k for r in col) for col in zip(*ranks)], "out of", len(ranks))
        print("Mean added seconds", round(statistics.mean(costs), 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--additional", action="store_true", help="Run the separate validation set")
    asyncio.run(main(CHECKS if parser.parse_args().additional else CASES))
