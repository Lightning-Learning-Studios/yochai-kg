"""Shared lexical index and neural candidate windows for primary texts."""

import functools
import json
import re
import threading
import unicodedata
from pathlib import Path

import numpy as np
import snowballstemmer

_local = threading.local()
_STOP = set()


def build_stopwords():
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

    return (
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
    if not hasattr(_local, "stemmer"):
        _local.stemmer = snowballstemmer.stemmer("english")
    return _local.stemmer.stemWord(word)


def english(text):
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return [stem(w) for w in _EN.findall(plain) if len(w) > 1 and w not in _STOP]


def hebrew(text):
    return [w for w in _HE.findall(_MARKS.sub("", text)) if len(w) > 1]


class Postings:
    def __init__(self, texts, analyze, alignment=False):
        from sklearn.feature_extraction.text import CountVectorizer

        vectorizer = CountVectorizer(analyzer=analyze, dtype=np.float32)
        matrix = vectorizer.fit_transform(texts)
        self.vocab = vectorizer.vocabulary_
        if alignment:
            self.tokens = vectorizer.get_feature_names_out()
        length = np.asarray(matrix.sum(axis=1)).ravel()
        mat = matrix.tocsc()
        self.df = np.diff(mat.indptr)
        self.idf = np.log((mat.shape[0] + 1) / (self.df + 0.5))
        if alignment:
            self.presence = mat.copy()
            self.presence.data.fill(1)
        norm = 0.45 + 0.55 * length / max(1, length.mean())
        mat.data *= 2.2 / (mat.data + 1.2 * norm[mat.indices])
        self.size = mat.shape[0]
        self.indptr = mat.indptr
        self.indices = mat.indices
        self.data = mat.data

    def save(self, directory, name):
        for key in ("indptr", "indices", "idf", "data"):
            np.save(directory / f"{name}-{key}.npy", getattr(self, key))
        terms = sorted(self.vocab, key=self.vocab.get)
        (directory / f"{name}.json").write_text(json.dumps(terms, ensure_ascii=False))

    @classmethod
    def load(cls, directory, name, size):
        obj = cls.__new__(cls)
        obj.size = size
        for key in ("indptr", "indices", "idf", "data"):
            setattr(obj, key, np.load(directory / f"{name}-{key}.npy", mmap_mode="r", allow_pickle=False))
        terms = json.loads((directory / f"{name}.json").read_text())
        obj.vocab = {t: i for i, t in enumerate(terms)}
        return obj

    def scores(self, weighted):
        score = np.zeros(self.size, dtype=np.float32)
        for word, weight in weighted.items():
            idx = self.vocab.get(word)
            if idx is not None:
                start, end = self.indptr[idx : idx + 2]
                score[self.indices[start:end]] += self.data[start:end] * self.idf[idx] * weight
        return score


def top(scores, n):
    n = min(len(scores), n)
    if n == 0:
        return []
    ids = np.argpartition(-scores, n - 1)[:n]
    return sorted((int(i) for i in ids if scores[i] > 0), key=lambda i: (-scores[i], i))


class Corpus:
    def __init__(self, directory: Path, alignment=False):
        _STOP.update(build_stopwords())
        with (directory / "passages.jsonl").open() as f:
            self.rows = [json.loads(line) for line in f]
        self.en = Postings((r[3] for r in self.rows), english, alignment)
        self.he = Postings((r[4] for r in self.rows), hebrew, alignment)
        self.parts = {}
        for group in ("Tanakh", "Bavli", "Mishnah"):
            ids = np.array([i for i, row in enumerate(self.rows) if row[0] == group])
            self.parts[group] = ids
        # The Bavli often preserves a second English rendering of a biblical
        # verse. Use only explicit quoted text and a resolved verse number.
        by_ref = {r[1]: i for i, r in enumerate(self.rows) if r[0] == "Tanakh"}
        quote = re.compile(r"“([^”]{12,350})”\s*\(([^()]+? [0-9]+:[0-9]+)\)")
        self.quotes = list(
            dict.fromkeys((by_ref[ref], text) for r in self.rows for text, ref in quote.findall(r[3]) if ref in by_ref)
        )
        self.aliases = Postings((text for _, text in self.quotes), english)

    def rerank(self, query, ids, words, quotes):
        def window(i):
            text = quotes.get(i, "") + " " + self.rows[i][3]
            if len(text) <= 460:
                return text
            chunks = [text[j : j + 460] for j in range(0, len(text), 300)]
            return max(chunks, key=lambda s: len(words.intersection(english(s))))

        return self.model([(query, window(i)) for i in ids])


def pack(directory):
    """Build read-only arrays offline. Only the serving process maps them."""
    corpus = Corpus(directory)
    for name in ("en", "he", "aliases"):
        getattr(corpus, name).save(directory, name)
    offsets = [0]
    with (directory / "passages.jsonl").open("rb") as f:
        for line in f:
            offsets.append(offsets[-1] + len(line))
    np.save(directory / "offsets.npy", np.array(offsets, dtype=np.int64))
    meta = {"quotes": corpus.quotes, "parts": {k: v.tolist() for k, v in corpus.parts.items()}, "stop": sorted(_STOP)}
    (directory / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False))
