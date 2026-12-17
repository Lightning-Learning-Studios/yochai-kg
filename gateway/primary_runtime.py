"""One bounded CPU search runtime per open gateway process."""

from __future__ import annotations

import asyncio
import logging
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

log = logging.getLogger("yochai.primary")


class Saturated(Exception):
    pass


class Workers:
    """Hold capacity until the native job finishes, even after an HTTP timeout."""

    def __init__(self, count, pending=0):
        self.pool = ThreadPoolExecutor(max_workers=count, thread_name_prefix="primary")
        self.slots = asyncio.Semaphore(count + pending)

    async def run(self, fn, *args, timeout):
        if self.slots.locked():
            raise Saturated
        await self.slots.acquire()
        try:
            job = asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)
        except BaseException:
            self.slots.release()
            raise

        def done(future):
            self.slots.release()
            if not future.cancelled():
                future.exception()

        job.add_done_callback(done)
        return await asyncio.wait_for(asyncio.shield(job), timeout)

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)


class Runtime:
    def __init__(self, index, slots=2, deadline=0.6):
        self.index = index
        self.vectors = Workers(2, pending=14)
        self.ranking = Workers(slots)
        self.deadline = deadline
        self.stats = Counter()

    def close(self):
        self.vectors.close()
        self.ranking.close()

    async def search(self, query, limit):
        try:
            candidates = await self.vectors.run(self.index.retrieve, query, timeout=1.0)
        except (Saturated, TimeoutError):
            self.stats["retrieval_busy"] += 1
            return None
        except Exception as exc:  # noqa: BLE001 - isolate native inference failures
            self.stats["retrieval_error"] += 1
            log.warning("Primary retrieval failed (%s)", type(exc).__name__)
            return None
        if candidates is None:
            self.stats["no_match"] += 1
            return []
        order = candidates.order
        if not candidates.pool:
            mode = "lexical"
        elif self.index.model is None:
            mode = "vector"
        else:
            try:
                order = await self.ranking.run(self.index.refine, query, candidates, timeout=self.deadline)
                mode = "reranked"
            except Saturated:
                mode = "vector_busy"
            except TimeoutError:
                mode = "vector_timeout"
            except Exception as exc:  # noqa: BLE001 - isolate native inference failures
                log.warning("Primary reranking failed (%s)", type(exc).__name__)
                mode = "vector_error"
        self.stats[mode] += 1
        return self.index.unique(order, limit)


runtime: Runtime | None = None


def start():
    global runtime
    directory = os.getenv("YOCHAI_PRIMARY_DIR")
    if not directory or runtime is not None:
        return
    from .primary_cpu import Index

    slots = int(os.getenv("YOCHAI_RERANK_WORKERS", "2"))
    deadline = int(os.getenv("YOCHAI_RERANK_MS", "600"))
    if not 1 <= slots <= 16 or not 1 <= deadline <= 5000:
        raise ValueError("Invalid primary search worker count or deadline")
    index = Index(Path(directory), os.getenv("YOCHAI_RERANK", "1") != "0")
    runtime = Runtime(index, slots, deadline / 1000)
    log.info("Primary search ready: %d passages, rerank=%s", len(index.rows), index.model is not None)


def stop():
    global runtime
    if runtime:
        runtime.close()
        runtime = None
