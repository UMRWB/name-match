"""Embedding channel: local hashed phonetic n-gram vectors, plus an adapter for a real embedding server."""
from __future__ import annotations

import math

from .endpoints import post_json
from .metrics import dialect_fold, double_metaphone, skeleton

DIMENSIONS = 384


def fnv1a(text):
    h = 2166136261
    for ch in text:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


def _add_ngrams(vec, text, weight, tag):
    padded = f"^{text}$"
    for n, scale in ((1, 0.5), (2, 1.0), (3, 1.2)):
        for i in range(len(padded) - n + 1):
            h = fnv1a(tag + padded[i:i + n])
            slot = h % DIMENSIONS
            vec[slot] = vec.get(slot, 0.0) + (1 if (h >> 16) & 1 else -1) * weight * scale


def embed(parsed):
    """Sparse unit vector {slot: value} over the transliteration, dialect-fold, metaphone and skeleton forms."""
    if parsed.embedding is None:
        vec = {}
        for t in parsed.variants[0].tokens:
            _add_ngrams(vec, t.text, 1, "p")
            _add_ngrams(vec, dialect_fold(t.text), 0.8, "f")
            code = double_metaphone(t.text)[0]
            if code:
                _add_ngrams(vec, code.lower(), 0.6, "m")
            if t.abjad:
                _add_ngrams(vec, skeleton(t.text), 0.8, "k")
            for a in t.alts:
                _add_ngrams(vec, a.text, 0.7, "p")
                _add_ngrams(vec, dialect_fold(a.text), 0.5, "f")
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        parsed.embedding = {k: v / norm for k, v in vec.items()}
    return parsed.embedding


def local_cosine(a, b):
    """Cosine of the local embeddings of two parsed names, clipped at 0."""
    x, y = embed(a), embed(b)
    if len(x) > len(y):
        x, y = y, x
    return max(0.0, sum(v * y.get(k, 0.0) for k, v in x.items()))


class EmbeddingClient:
    """Client for a multilingual embedding model (for example BGE-M3) that you run yourself.

    *protocol* is ``ollama`` (``/api/embed``) or ``openai`` (``/embeddings``: TEI, vLLM ...).  Names are sent to
    *url* only when :meth:`fetch` or :meth:`similarity` is called.
    """

    DEFAULT_URLS = {"ollama": "http://localhost:11434", "openai": "http://localhost:8080/v1"}

    def __init__(self, protocol="ollama", url=None, model="bge-m3", api_key="", timeout=60):
        if protocol not in self.DEFAULT_URLS:
            raise ValueError("protocol must be 'ollama' or 'openai'")
        self.protocol, self.model, self.api_key, self.timeout = protocol, model, api_key, timeout
        self.url = (url or self.DEFAULT_URLS[protocol]).rstrip("/")
        self._cache = {}

    def fetch(self, texts, batch_size=32):
        """Embed all *texts* that are not cached yet."""
        todo = [t for t in dict.fromkeys(texts) if t not in self._cache]
        for i in range(0, len(todo), batch_size):
            batch = todo[i:i + batch_size]
            body = {"model": self.model, "input": batch}
            if self.protocol == "ollama":
                vectors = post_json(self.url + "/api/embed", body, self.api_key, self.timeout)["embeddings"]
            else:
                rows = post_json(self.url + "/embeddings", body, self.api_key, self.timeout)["data"]
                vectors = [r["embedding"] for r in sorted(rows, key=lambda r: r.get("index", 0))]
            if len(vectors) != len(batch):
                raise ValueError(f"embedding server returned {len(vectors)} vectors for {len(batch)} texts")
            for text, vector in zip(batch, vectors):
                norm = math.sqrt(sum(v * v for v in vector)) or 1.0
                self._cache[text] = [v / norm for v in vector]

    def cosine(self, a, b):
        """Cosine of two already fetched texts (clipped at 0), or None."""
        x, y = self._cache.get(a), self._cache.get(b)
        return max(0.0, sum(p * q for p, q in zip(x, y))) if x and y else None

    def similarity(self, a, b):
        self.fetch([a, b])
        return self.cosine(a, b)

    def test(self):
        """Embed one word and return the vector size."""
        self._cache.pop("test", None)
        self.fetch(["test"])
        return len(self._cache["test"])
