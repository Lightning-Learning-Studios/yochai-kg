"""Experimental MLX comparison with optional aligned query expansion."""
from pathlib import Path
from time import perf_counter

import mlx.core as mx
import numpy as np

from gateway.primary_core import Corpus, english, hebrew, top
from scripts.primary_encoder import Encoder


class Primary(Corpus):
    def __init__(self, directory: Path):
        super().__init__(directory, alignment=True)
        self.collection = np.array([r[0] for r in self.rows])
        self.aligned = self.he.presence.tocsr()
        self.model = Encoder(directory / "model", 144)
        self.embed = Encoder(directory / "dense", 96)
        self.vectors = mx.array(np.load(directory / "vectors.npy"))
        if self.vectors.shape != (len(self.rows), 384):
            raise ValueError("Rebuild the English vectors for this corpus")

    def expand(self, words):
        # Estimate translations separately in each collection. Each aligned
        # segment votes once. Penalize both ubiquitous terms and rare accidents.
        out = {}
        for word in sorted(words):
            idx = self.en.vocab.get(word)
            if idx is None or self.en.df[idx] > 4000:
                continue
            ids = self.en.presence[:, idx].indices
            for name in self.parts:
                subset = ids[self.collection[ids] == name]
                if len(subset) < 3:
                    continue
                columns = self.aligned[subset].indices
                keys, counts = np.unique(columns, return_counts=True)
                strength = counts / np.sqrt((len(subset) + 3) * (self.he.df[keys] + 5))
                for i in np.argsort(-strength)[:3]:
                    if counts[i] < 3 or strength[i] < 0.09:
                        continue
                    term = self.he.tokens[keys[i]]
                    out[term] = max(out.get(term, 0), min(1, 2 * strength[i]))
        return out

    def distinct(self, indices, limit=6):
        refs = []
        for i in indices:
            ref = self.rows[i][1]
            if ref not in refs:
                refs.append(ref)
            if len(refs) == limit:
                break
        return refs

    def search(self, query, *, expand=False):
        start = perf_counter()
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
        lexical = self.distinct(top(scores, 40))
        t1 = perf_counter()
        translations = self.expand(words) if expand else {}
        expanded = scores + 0.3 * self.he.scores(translations)
        ranked = top(expanded, 40)
        expanded_refs = self.distinct(ranked)
        t2 = perf_counter()
        if words and scores.max() > 0:
            dense = np.array((self.vectors @ self.embed([query])[0].astype(mx.float16)).astype(mx.float32))
            prior = expanded / max(expanded.max(), 0.01) + 1.6 * dense
            pool = top(prior, 16) + top(scores, 5) + ranked[:5] + top(dense, 8)
            for group in self.parts.values():
                pool.extend(int(group[i]) for i in top(prior[group], 4))
            pool = list(dict.fromkeys(pool))
            t_dense = perf_counter()
            logits = self.rerank(query, pool, words, quotes)
            combined = logits + 4 * prior[pool]
            ranked = [pool[i] for i in np.argsort(-combined)]
            # A tractate often repeats the Mishnah verbatim. Keep a strong
            # candidate from each collection ahead of redundant parallels.
            leaders = {}
            for i in ranked[:16]:
                leaders.setdefault(self.rows[i][0], i)
            promoted = list(dict.fromkeys(ranked[:3] + top(scores, 1) + list(leaders.values())))
            ranked = promoted + ranked
        else:
            t_dense = t2
            prior = expanded
        final = self.distinct(ranked)
        t3 = perf_counter()
        return [lexical, expanded_refs, final, self.distinct(top(prior, 32))], [
            t1 - start,
            t2 - start,
            t3 - start,
            t_dense - start,
        ]
