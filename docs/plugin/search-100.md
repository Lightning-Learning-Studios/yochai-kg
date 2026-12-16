# Independent search evaluation, 16 December 2026

The candidate found the target in the first six results for **45 of 100 questions**. The previous PR found 40. The public service found 28. Five questions gained a hit and none lost one. The earlier 58% figure came from 12 different questions. It is not the baseline for this comparison.

## Target in the first six results

| Set | Questions | Public | Previous PR | Candidate | Gained | Lost |
|---|---:|---:|---:|---:|---:|---:|
| All | 100 | 28 | 40 | 45 | 5 | 0 |
| Tanakh | 50 | 12 | 19 | 23 | 4 | 0 |
| Bavli | 30 | 10 | 13 | 14 | 1 | 0 |
| Mishnah | 20 | 6 | 8 | 8 | 0 | 0 |
| en | 80 | 19 | 29 | 34 | 5 | 0 |
| he | 20 | 9 | 11 | 11 | 0 | 0 |

| Rank cutoff | Public | Previous PR | Candidate |
|---|---:|---:|---:|
| First | 23 | 36 | 39 |
| First three | 24 | 37 | 42 |
| First six | 28 | 40 | 45 |

The gains were Genesis 37:3, Exodus 25:8, Leviticus 19:14, Leviticus 25:10 and Berakhot 10a. Mishnah Rosh Hashanah 3:8 moved from second to third place. No other target dropped in rank. Neither Hebrew nor Mishnah showed a gain in the first six.

Only five pairs changed hit status. The exact two-sided McNemar test gives p = 0.0625. The evidence for a general improvement is limited. The sample contains many familiar passages and 12 of the 20 Mishnah questions target Pirkei Avot. It does not represent the distribution of user requests. A valid parallel passage can still score zero.

## Cost

The previous PR used 86 follow-up calls. The candidate used 137. Mean added time rose from 0.485 to 0.910 seconds per question. Neither version timed out. Three gains needed a second call. Two came from a single call. These results warrant a latency review before rollout.

## Frozen evaluation protocol

Compare the recovery code in PR 17 at `0d8ded9` with the revised code. Freeze both before writing the 100 questions. Use the existing 36 positive examples for development only. No new question may target any of their primary references. Use distinct targets and no text filters. Keep the two existing negative controls separate.

Include 50 questions about Tanakh, 30 about the Babylonian Talmud and 20 about Mishnah. Include 20 in Hebrew. Mix quotations, ordinary questions and paraphrases. Assign one reference per question before collecting results. These are authored examples, not a random sample of user traffic.

The primary measure is the percentage of questions with the specified source in the first six results. Use the unchanged rank function in scripts/search_bench.py. A verse range containing the target counts. A commentary or a different parallel passage does not count. Also report top one, top three, paired gains and losses, and results by collection and language. Count timeouts as a return to the initial ranking. Stop on service errors. Never remove a question after scoring.

Use the same public search response for both versions. Share identical follow-up responses. Record only references, ranks and timing in the repository. Treat this set as development data after the first evaluation. Do not select changes based on its misses and report them as independent gains.

## Reproduction

The search implementation was committed in `3d12914` before the question file was committed in `ea265fb`. All 100 references resolved through direct passage lookup before the comparison. The [questions and answer key](../../scripts/search_100.tsv) use one row per prompt. The [paired results](search-100-results.tsv) use one-based row numbers, excluding the header. A rank of zero means the target was absent from the first six.

Run these commands from a checkout with the full Git history and the gateway dependencies installed.

```sh
python -m scripts.search_report docs/plugin/search-100-results.tsv
python -m scripts.compare_search > /tmp/paired-search.tsv
python -m scripts.search_report /tmp/paired-search.tsv
```

The first command summarizes the saved run without network access. The other commands require the public MCP service to still run the original search. Public results and timings may change. The comparison loads both pinned versions of the search code from Git, so a shallow checkout can lack the required objects.

Each pair starts with one public response. The runner replays identical follow-up calls within each pair and charges the same elapsed time to each version. The time estimate sums the public network round trips for follow-up calls and caps the total at five seconds. It excludes the first search and local CPU time. Server caching can affect these times. This estimates the added cost in this experiment, not production latency.

The candidate can follow a second citation or look up a citation found by a keyword retry. Both attempts share the five-second deadline. When three works cite the same verse and the surrounding text closely matches the query, the candidate can accept a single translated segment with one matching term. This can admit a wrong match. The benchmark checks the target reference, not the relevance of every result.

The development sets now contain 24 and 12 questions. The previous PR found 22 and 7 targets in those sets. The candidate found 22 and 9. Both negative controls remained empty. These questions informed the code changes and do not contribute to the 100-question score.
