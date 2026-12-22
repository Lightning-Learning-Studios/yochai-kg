# Primary search in the open HTTP gateway

The optional CPU index covers 109,041 passages in 138 books from Tanakh, Mishnah and the Babylonian Talmud. The [earlier experiment](primary-evaluation.md) used MLX. The HTTP service uses ONNX Runtime. It needs no model API or downloads at startup.

## Live graph test on December 17, 2026

If the library returns no results, search now keeps primary excerpts with at least two distinct matching terms. Named searches keep their scope. With a limit of one, the gateway tries primary search only if library recovery returns nothing.

The Railway test service used the same Neo4j database as the public gateway. Each run used the same 100 questions in the same order. We disabled the result cache, restarted the service before each run to clear query embeddings and excluded one warm-up query. Each cell compares commit `29c81c0` with the fix. Client latency includes the network, graph and response parsing.

| Concurrent requests | First hit (%) | First 3 (%) | First 6 (%) | Median ms | P95 ms | Vector fallbacks |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 49 → 51 | 84 → 86 | 87 → 89 | 536 → 468 | 918 → 777 | 0 → 0 |
| 4 | 48 → 48 | 82 → 83 | 86 → 87 | 500 → 487 | 697 → 619 | 24 → 32 |
| 8 | 49 → 49 | 80 → 81 | 84 → 86 | 539 → 491 | 759 → 665 | 37 → 46 |

All 300 requests passed after the fix. Yoma 35b and Kiddushin 31a moved from absent to first at all three loads. Both also ranked first in separate single-result checks. The third empty query now returns passages but still misses Bava Metzia 62a. Three unrelated controls returned no passages.

At four concurrent requests the top six gained three targets and lost two. At eight they gained three and lost one. Worker availability changes which queries get reranking. These short runs reuse the benchmark that exposed the issue. They do not establish a speed improvement or predict performance on new questions.

[Paired ranks and elapsed milliseconds](primary-staging.tsv) use one-based question IDs. Rank zero means absent from the first six.

## Earlier loopback load test

Each row used the same [100 questions](../../scripts/primary_holdout.tsv) once. A hit means that the target reference appeared within the stated number of results. This set was independent of the original experiment design. The service work reused it. It cannot measure quality on commentary questions or general user traffic.

| Search | Concurrent requests | First | First 3 | First 6 | Median ms | P95 ms | P99 ms | Requests/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Primary | 1 | 71 | 86 | 91 | 269 | 387 | 462 | 4.2 |
| Primary | 4 | 61 | 79 | 86 | 37 | 372 | 517 | 45.9 |
| Primary | 8 | 60 | 80 | 85 | 113 | 443 | 603 | 43.1 |
| Reranker off | 1 | 57 | 78 | 84 | 20 | 34 | 44 | 47.7 |
| Reranker off | 4 | 57 | 78 | 84 | 46 | 80 | 99 | 79.9 |
| Reranker off | 8 | 57 | 78 | 84 | 87 | 109 | 113 | 89.4 |
| Combined, library replay | 4 | 45 | 76 | 82 | 32 | 350 | 408 | 59.8 |
| Combined, library replay | 8 | 45 | 76 | 82 | 86 | 357 | 517 | 68.1 |

All 800 requests passed the HTTP, MCP and result checks. Each run used a warm process and loopback HTTP on Linux ARM64 in Docker Desktop on an Apple M4. The container had 4 CPUs and a 900 MiB limit. Peak memory across primary and combined tests was 479 MiB. The client measured time through response parsing. These are short bursts. A separate repeat with the replay script at 8 concurrent requests got 82 hits with a P95 of 622 ms and zero errors. Tail latency varies.

At both 4 and 8 concurrent primary requests, 12 English questions got semantic reranking. The other 68 used the combined word and vector scores because both ranking workers were busy. All 20 Hebrew questions used word search. This explains the lower median under load. With one request at a time all 80 English questions got reranking. The original example “lying for the sake of peace” returned Yevamot 65b first with reranking and second with fallback in a separate check.

The combined test replayed saved first responses from the public gateway. It excluded network and graph execution time. Local graph authentication failed. Check commentary queries separately because primary passages can displace other sources.

[Mode counts and timings](primary-load.json) · [Paired ranks and milliseconds](primary-load.tsv). IDs start at 1 in prompt order. Rank 0 means a miss. P95 and P99 use nearest rank.

## Build and run

The default Railway build stays unchanged. Use one HTTP process per container. Build the bundle offline with more memory than the serving limit. Use a new directory for each build. Publish only a complete bundle from a trusted builder. Mount it read-only.

```sh
docker build -f Dockerfile.primary -t yochai-primary .
ROOT=$(mktemp -d)
docker run --rm --user "$(id -u):$(id -g)" -v "$ROOT:/data" yochai-primary \
  python -m scripts.build_primary /data/cache /data/v1
docker run --rm -v "$ROOT/v1:/primary:ro" -v "$PWD/tests/primary_smoke.py:/app/smoke.py:ro" \
  yochai-primary python smoke.py
docker run --rm --cpus=4 --memory=900m --env-file "$GATEWAY_ENV" \
  -e YOCHAI_PRIMARY_DIR=/primary -v "$ROOT/v1:/primary:ro" \
  -p 127.0.0.1:19871:8080 -e PORT=8080 yochai-primary
```

Set GATEWAY_ENV to the normal open gateway environment file. The builder reads the checked-in catalog and downloads public EPUBs and checksum-pinned models. The default build computes passage vectors on CPU. The measured bundle used `--reuse-frozen` with the original MLX experiment directory as the cache. That option checks both input hashes and compares every passage in order. The CPU smoke test builds a small index, removes the reranker and corrupts the vectors on purpose. The missing model warning is expected. Retest the full bundle on the target architecture after any rebuild.

## Operation

Search recovery is off by default. Set `YOCHAI_SEARCH_RECOVERY=1` and restart the gateway to enable alternate wording and citation lookup. Recovery can add up to two graph calls per search. It has a five-second timeout. Set the variable to `0` or remove it and restart to disable recovery. The CPU index and search recovery have independent settings.

- Set `YOCHAI_PRIMARY_DIR` before startup to enable the index and expose `primary_only` on search_passages. Invalid core assets fail startup. Unset the variable and restart to restore the previous search path.
- With `primary_only=true`, the gateway skips the graph. A named text cannot use this flag. Named searches stay within the requested book. A single-result request tries the library first. Other unscoped searches run both paths concurrently. If the library finds nothing, the gateway keeps only primary excerpts that match at least two distinct query terms after normalization. If the library reports busy, the response identifies partial coverage.
- Two retrieval workers accept up to 14 waiting jobs. Retrieval has a 1 s deadline. When retrieval is unavailable the combined search uses library recovery. Primary-only requests report busy.
- `YOCHAI_RERANK_WORKERS` defaults to 2 with no queue. `YOCHAI_RERANK_MS` defaults to 600 per ranking attempt. A busy worker pool, timeout or model failure leaves the vector and word order intact. Cancellation holds capacity until native work ends. Set `YOCHAI_RERANK=0` and restart to force fallback.
- Check `/healthz` for model availability and per-process counts. Track vector_busy, vector_timeout, vector_error, retrieval_busy and retrieval_error alongside latency and accuracy. A faster median can indicate less reranking.

## Repeat the load test

Use an isolated loopback container. For this test only, add `-e OPEN_RATE_PER_MINUTE=1000` to the run command before the image name. Install requirements.txt in the client environment.

```sh
python -m scripts.primary_load --output "$ROOT/primary" --width 1 4 8
# Restart with YOCHAI_RERANK=0 for the next run.
python -m scripts.primary_load --output "$ROOT/vector" --width 1 4 8
```

For combined replay, save one SearchPassagesResult JSON per question in a private directory. Use the first six library results for each query. Mount that directory at /fixture and tests/primary_replay.py at /app/replay.py. Start the image with reranking enabled and the command `python -m uvicorn replay:app --host 0.0.0.0 --port 8080`. Run `python -m scripts.primary_load --mixed --output "$ROOT/mixed" --width 4 8` against this fixture only. The repository excludes the recorded excerpts.
