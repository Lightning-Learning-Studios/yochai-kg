"""Experimental in-memory search for the bilingual primary corpus."""

import functools
import json
import re
import unicodedata
from pathlib import Path
from time import perf_counter

import mlx.core as mx
import numpy as np
import snowballstemmer
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer

from scripts.primary_encoder import Encoder

_stemmer = snowballstemmer.stemmer("english")
_STOP = (
    ENGLISH_STOP_WORDS
    - {"fire", "name", "alone", "cry", "forty", "hundred", "first", "last", "one", "two", "three", "give", "find"}
) | {
    "rabbi",
    "said",
    "say",
    "says",
    "according",
    "passage",
    "teach",
    "source",
    "verse",
    "written",
    "does",
    "did",
    "shall",
    "like",
    "would",
    "sages",
    "taught",
    "talmud",
    "mishnah",
    "mishna",
}
_MARKS = re.compile("[\u0591-\u05bd\u05bf\u05c1-\u05c2\u05c4-\u05c5\u05c7]")
_HE = re.compile("[א-ת]+")
_EN = re.compile("[a-z]+")


@functools.lru_cache(maxsize=100000)
def stem(word):
    return _stemmer.stemWord(word)


def english(text):
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return [stem(w) for w in _EN.findall(plain) if len(w) > 1 and w not in _STOP]


def hebrew(text):
    return [w for w in _HE.findall(_MARKS.sub("", text)) if len(w) > 1]


class Postings:
    def __init__(self, texts, analyze):
        vectorizer = CountVectorizer(analyzer=analyze, dtype=np.float32)
        matrix = vectorizer.fit_transform(texts)
        self.vocab = vectorizer.vocabulary_
        self.tokens = vectorizer.get_feature_names_out()
        length = np.asarray(matrix.sum(axis=1)).ravel()
        mat = matrix.tocsc()
        self.df = np.diff(mat.indptr)
        self.idf = np.log((mat.shape[0] + 1) / (self.df + 0.5))
        self.presence = mat.copy()
        self.presence.data.fill(1)
        norm = 0.45 + 0.55 * length / max(1, length.mean())
        mat.data *= 2.2 / (mat.data + 1.2 * norm[mat.indices])
        self.bm25 = mat

    def scores(self, weighted):
        score = np.zeros(self.bm25.shape[0], dtype=np.float32)
        for word, weight in weighted.items():
            idx = self.vocab.get(word)
            if idx is not None:
                start, end = self.bm25.indptr[idx : idx + 2]
                score[self.bm25.indices[start:end]] += self.bm25.data[start:end] * self.idf[idx] * weight
        return score


def top(scores, n):
    n = min(len(scores), n)
    if n == 0:
        return []
    ids = np.argpartition(-scores, n - 1)[:n]
    return sorted((int(i) for i in ids if scores[i] > 0), key=lambda i: (-scores[i], i))


class Primary:
    def __init__(self, directory: Path):
        with (directory / "passages.jsonl").open() as f:
            self.rows = [json.loads(line) for line in f]
        self.en = Postings((r[3] for r in self.rows), english)
        self.he = Postings((r[4] for r in self.rows), hebrew)
        self.parts = {}
        for group in ("Tanakh", "Bavli", "Mishnah"):
            ids = np.array([i for i, row in enumerate(self.rows) if row[0] == group])
            self.parts[group] = ids
        self.collection = np.array([r[0] for r in self.rows])
        self.aligned = self.he.presence.tocsr()
        # The Bavli often preserves a second English rendering of a biblical
        # verse. Use only explicit quoted text and a resolved verse number.
        by_ref = {r[1]: i for i, r in enumerate(self.rows) if r[0] == "Tanakh"}
        quote = re.compile(r"“([^”]{12,350})”\s*\(([^()]+? [0-9]+:[0-9]+)\)")
        self.quotes = list(
            dict.fromkeys((by_ref[ref], text) for r in self.rows for text, ref in quote.findall(r[3]) if ref in by_ref)
        )
        self.aliases = Postings((text for _, text in self.quotes), english)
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

    def rerank(self, query, ids, words, quotes):
        def window(i):
            text = quotes.get(i, "") + " " + self.rows[i][3]
            if len(text) <= 460:
                return text
            chunks = [text[j : j + 460] for j in range(0, len(text), 300)]
            return max(chunks, key=lambda s: len(words.intersection(english(s))))

        return self.model([(query, window(i)) for i in ids])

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
