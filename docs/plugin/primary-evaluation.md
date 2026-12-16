# Primary search experiment

## Protocol locked before writing the new set

The selected method is the local primary index with English vector retrieval and semantic reranking, without query expansion. On the 100 development questions it tied the expanded reranker at 89 hits and used less time. Evaluate all five variants on the same fresh 100 prompts. Do not select the winner on those results.

Use 50 Tanakh, 30 Bavli and 20 Mishnah questions, including 10, 6 and 4 Hebrew prompts respectively. Include at least 30 natural questions ending with a question mark. Mix quotations, paraphrases and narratives. Use each reference only once and exclude targets from all previous sets. Check that the references exist before scoring. Lock the questions before retrieving any ranked results. No post-run exclusions.

The target is 80 of 100 references in the first six distinct results. Use exact verse, mishnah or daf labels. A parallel source or commentary does not count. Also report the first and first three, each collection, language and median and 95th percentile latency. Report time with models and index loaded, including tokenization. Include cold setup separately. Score the public baseline and the PR at 3321b07 on the same prompts using the prior range-aware scorer for their multi-verse excerpts. Their network timings are separate from the local measurements.
