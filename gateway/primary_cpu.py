"""CPU retrieval. No runtime network access or model downloads."""

import json
import logging
import mmap
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .primary_core import _STOP, Corpus, Postings, english, hebrew, top
from .primary_encoder import Encoder
from .primary_files import digest, verify_model

log = logging.getLogger("yochai.primary")


@dataclass
class Candidates:
    order: list[int]
    pool: list[int]
    prior: np.ndarray
    quotes: dict[int, str]
    first_word_match: int


class Rows:
    def __init__(self, directory):
        self.offsets = np.load(directory / "offsets.npy", allow_pickle=False)
        with (directory / "passages.jsonl").open("rb") as f:
            self.data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)

    def __len__(self):
        return len(self.offsets) - 1

    def __getitem__(self, i):
        a, b = self.offsets[i : i + 2]
        return json.loads(self.data[a:b])


class Index(Corpus):
    def __init__(self, directory: Path, rerank: bool):
        manifest = json.loads((directory / "manifest.json").read_text())
        files = {p.name for p in directory.iterdir() if p.is_file() and p.name != "manifest.json"}
        if (
            manifest["format"] != 2
            or files != set(manifest["files"])
            or any(digest(directory / file) != manifest["files"][file] for file in files)
        ):
            raise ValueError("Invalid primary index manifest")
        verify_model(directory, "dense")
        self.rows = Rows(directory)
        meta = json.loads((directory / "metadata.json").read_text())
        self.quotes = meta["quotes"]
        self.parts = {k: np.asarray(v) for k, v in meta["parts"].items()}
        _STOP.update(meta["stop"])
        self.en = Postings.load(directory, "en", len(self.rows))
        self.he = Postings.load(directory, "he", len(self.rows))
        self.aliases = Postings.load(directory, "aliases", len(self.quotes))
        self.vectors = np.load(directory / "vectors.npy", mmap_mode="r", allow_pickle=False)
        if (
            len(self.rows) != manifest["rows"]
            or self.vectors.shape != (len(self.rows), 384)
            or self.vectors.dtype != np.float32
            or not np.isfinite(self.vectors).all()
            or len(self.rows[0]) != 6
            or not all(len(group) for group in self.parts.values())
        ):
            raise ValueError("Incomplete primary corpus or mismatched vectors")
        self.embed = Encoder(directory / "dense", 96)
        self.embed(["warm up"])
        self.model = None
        if rerank:
            try:
                verify_model(directory, "model")
                model = Encoder(directory / "model", 144)
                model([("warm up", "inference")])
                self.model = model
            except Exception:
                log.exception("Reranker unavailable, using vectors")

    def retrieve(self, query):
        words = set(english(query))
        original = set(hebrew(query))
        weights = dict.fromkeys(sorted(words), 1.0)
        scores = self.en.scores(weights) + self.he.scores(dict.fromkeys(sorted(original), 1.0))
        quotes = {}
        if words:
            alias_scores = self.aliases.scores(weights)
            for j in top(alias_scores, 24):
                i, text = self.quotes[j]
                if i not in quotes:
                    quotes[i] = text
                    scores[i] = max(scores[i], alias_scores[j])
        lexical = top(scores, 40)
        if not lexical:
            return None
        if not words:
            return Candidates(lexical, [], scores, quotes, lexical[0])
        dense = self.vectors @ self.embed([query])[0]
        # Never turn an unrelated query into a list of arbitrary word matches.
        if dense.max() < 0.35 and len(words) >= 2:
            return None
        prior = scores / max(scores.max(), 0.01) + 1.6 * dense
        order = top(prior, 40)
        pool = order[:16] + lexical[:5] + top(dense, 8)
        for group in self.parts.values():
            pool.extend(int(group[i]) for i in top(prior[group], 4))
        return Candidates(order, list(dict.fromkeys(pool)), prior, quotes, lexical[0])

    def refine(self, query, candidates):
        pool = candidates.pool
        logits = self.rerank(query, pool, set(english(query)), candidates.quotes)
        combined = logits + 4 * candidates.prior[pool]
        ranked = [pool[i] for i in np.argsort(-combined)]
        leaders = {}
        for i in ranked[:16]:
            leaders.setdefault(self.rows[i][0], i)
        return ranked[:3] + [candidates.first_word_match] + list(leaders.values()) + ranked + candidates.order

    def unique(self, order, limit):
        by_ref = {}
        for i in order:
            row = self.rows[i]
            by_ref.setdefault(row[1], row)
            if len(by_ref) == limit:
                break
        return list(by_ref.values())
