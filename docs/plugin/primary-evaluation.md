# Primary search experiment

See [HTTP serving and concurrent load tests](primary-production.md) for the CPU implementation.

The local prototype found **91 of 100** expected primary references in its first six results. The target was 80. The public plugin found 33 and PR 17 found 49 on the same questions. The prototype kept all 49 PR hits. One PR recovery timed out and used its initial results.

The search code and scoring rules were frozen in `ad63052`. The 100 new questions and references were then frozen in `b8de1d0`. None of the prompts or targets occur in the earlier benchmarks. The chosen method was the reranker without query expansion.

## Results

| Method | First | First three | First six | Median ms | P95 ms |
|---|---:|---:|---:|---:|---:|
| public | 18 | 28 | 33 | 893.2 | 2486.1 |
| pr | 32 | 46 | 49 | 2153.9 | 4249.2 |
| primary | 50 | 75 | 81 | 2.4 | 13.4 |
| expanded | 55 | 74 | 79 | 16.8 | 79.9 |
| dense | 58 | 80 | 84 | 18.5 | 64.8 |
| reranked_expanded | 71 | 86 | 91 | 112.0 | 246.6 |
| reranked | 72 | 87 | 91 | 97.8 | 201.4 |

The first two rows include public network calls. Rows three through seven measure local search on an Apple M4 with the index loaded. The dense row measures the candidate generation stage, including construction of the reranking pool. The other local rows include the corresponding ranking step.

| Subset | Hits in first six |
|---|---:|
| Tanakh | 46/50 |
| Babylonian Talmud | 28/30 |
| Mishnah | 17/20 |
| English | 72/80 |
| Hebrew | 19/20 |
| Prompts ending in a question mark | 42/47 |

Direct primary search reached 81%. The reranked method added ten hits. Bilingual expansion alone reduced retrieval from 81 to 79. With the reranker, expansion found the same 91 references and raised median latency by 14.2 ms. Use the unexpanded method for the next service trial. For a smaller latency budget, vector retrieval without reranking reached 84% with an 18.5 ms median.

The nine missed targets were Exodus 18:21, Leviticus 19:9, Joshua 24:15, Jonah 4:11, Shabbat 10b, Bava Metzia 62a, Mishnah Berakhot 9:5, Mishnah Bava Metzia 1:1 and Mishnah Peah 8:9. Treat these questions as development data for future changes.

## Protocol locked before writing the new set

The selected method is the local primary index with English vector retrieval and semantic reranking, without query expansion. On the 100 development questions it tied the expanded reranker at 89 hits and used less time. Evaluate all five variants on the same fresh 100 prompts. Do not select the winner on those results.

Use 50 Tanakh, 30 Bavli and 20 Mishnah questions, including 10, 6 and 4 Hebrew prompts respectively. Include at least 30 natural questions ending with a question mark. Mix quotations, paraphrases and narratives. Use each reference only once and exclude targets from all previous sets. Check that the references exist before scoring. Lock the questions before retrieving any ranked results. No post-run exclusions.

The target is 80 of 100 references in the first six distinct results. Use exact verse, mishnah or daf labels. A parallel source or commentary does not count. Also report the first and first three, each collection, language and median and 95th percentile latency. Report time with models and index loaded, including tokenization. Include cold setup separately. Score the public baseline and the PR at 3321b07 on the same prompts using the prior range-aware scorer for their multi-verse excerpts. Their network timings are separate from the local measurements.
## How the experiment works

1. Build an index of the 109,041 bilingual passages in 138 Yochai reader EPUBs. These include 39 Tanakh books, 63 Mishnah tractates and 36 Bavli tractates. Exclude commentaries. Index explicit English quotations in the Bavli as alternate wording for the biblical verses they cite. Resolve each quotation to an indexed verse before using it.
2. Run an English stem and Hebrew word search with BM25. The optional expansion estimates Hebrew and Aramaic equivalents from aligned passages in each collection. It weights words that frequently occur alongside the English term. This is statistical expansion. Some terms are related words rather than direct translations.
3. For English prompts, combine primary word matches with MiniLM vector similarity. Keep candidates from each collection. Score query and passage pairs with a second MiniLM model. Preserve a strong word match and candidates from different collections near the top. Return six distinct references. The English models skip Hebrew-only prompts. Those use Hebrew word search after removing vowel and cantillation marks.

The comparison uses local publication files rather than a live graph connection. The graph and hosted reranker rejected the local credentials. No graph, service or production settings changed. The separate public comparison used the Yochai MCP endpoint and the PR recovery code running locally. These network measurements include round trips and possible server cache hits. They cannot establish production speedups.

## Limits

These are authored questions with one chosen answer each. The same author designed the experiment and wrote the questions after the code freeze. They are independent of tuning, but do not represent a random sample of customer traffic. A different valid source scores zero. A daf match does not prove that the correct line was displayed. The benchmark does not test commentaries, unrelated questions, abstention, or how the reader or chat presents results.

The local prototype returns ranked references. The public plugin also needs excerpts, attribution, links and scope enforcement. Keep the existing search available for other collections. Test a service-side index under concurrent load before rollout. The MLX implementation requires Apple silicon. A Linux deployment would need a different inference backend and fresh timing measurements.

## Reproduce

Use the full Git history, Python 3.13 and Apple silicon. Copy Yochai's reader catalog from the Readiverse repository. Keep downloaded text and model files outside the checkout. The model checksums are in `scripts/primary_assets.py`. The uncompressed JSONL passage file used in this experiment had SHA-256 `4380db47dbe82d791d90a91e9e2660becdd0cecc74711aa60987ce5dfcf7fa9a`.

```sh
python -m scripts.primary_report
python -m pip install -r requirements.txt -r scripts/primary_requirements.txt
D=$(mktemp -d)
cp "$READIVERSE/railway-yochai-service/resources/text_catalog.json" "$D/catalog.json"
python -m scripts.primary_assets "$D"
python -m scripts.primary_encoder "$D"
python -m scripts.primary_bench "$D" scripts/primary_holdout.tsv > "$D/results.tsv"
python -m scripts.primary_baseline > "$D/baseline.tsv"
```

The first command reads the committed files without network access. The last command requires the public service to still use the original search. Row numbers in each result file are one-based and exclude the header. Rank zero means absent from the first six. Local times are cumulative stage measurements. Each query ran once per expansion setting with alternating order. Cold initialization took 14.82 seconds after building the index inputs and precomputing the passage vectors. Local query timings exclude this work. The 95th percentile uses nearest rank.

[Prompts and answer key](../../scripts/primary_holdout.tsv) · [Local ranks, timings and returned references](primary-results.tsv) · [Public and PR comparison](primary-baseline.tsv)
