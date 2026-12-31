"""Screening index: phonetic blocking keys select a small candidate set that is scored with the full pipeline."""
from __future__ import annotations

import heapq
import random
import re
import time
from typing import Any, NamedTuple

from . import variants
from .chinese import is_chinese, likely_starts
from .evidence import pieces
from .foreign import likely_spellings
from .metrics import dialect_fold, double_metaphone, skeleton
from .spelling import likely

_COMMON_KEY = 4000          # a key shared by more names than this says little


class Hit(NamedTuple):
    """One search result."""
    id: int
    name: str
    score: float
    decision: str
    meta: Any = None


class SearchResult(NamedTuple):
    hits: list
    candidates: int         # number of names that were fully scored


def blocking_keys(parsed):
    """Double Metaphone, dialect-fold, 3-letter prefix and consonant-skeleton keys of every reading of a name.

    Organisations also have one key per word meaning (завод = plant).
    """
    keys = {}
    tokens = [t for v in parsed.variants for t in v.tokens]
    if parsed.is_organisation:
        organisation = parsed.as_organisation()
        tokens += organisation.tokens
        keys.update(dict.fromkeys("c:" + c for c in organisation.concepts if c and c != "#"))
    if parsed.config.use_chinese_model and is_chinese(parsed.norm):
        for s in likely_starts(parsed.norm.tokens):
            keys["p:" + s[:3]] = None
            code = double_metaphone(s)[0]
            if code:
                keys["d:" + code] = None
    elif parsed.config.use_evidence_model and not parsed.is_organisation:
        for w in pieces(parsed.norm):
            for s, less in likely(w.kind, w.native, 5):
                if less > -4 and len(s) > 1:
                    keys["p:" + s[:3]] = None
                    code = double_metaphone(s)[0]
                    if code:
                        keys["d:" + code] = None
    for t in tokens:
        spellings = [r.text for r in t.readings]
        if t.fold == "foreign":
            spellings += likely_spellings(t.kind, t.native)
        for s in spellings:
            if len(s) < 2:
                continue
            code = double_metaphone(s)[0]
            if code:
                keys["d:" + code] = None
            keys["f:" + dialect_fold(s)] = None
            keys["p:" + s[:3]] = None
            if t.abjad:
                keys["k:" + skeleton(s)] = None
    return keys


def variant_keys(parsed):
    """Keys of the known variants of each word, for the query only: a search for Snyder also looks under Schneider."""
    if parsed.is_organisation or not parsed.config.use_variant_model:
        return []
    known = variants.pack().variants_of
    words = {v for p in pieces(parsed.norm) if p.kind == "latn" for v in known.get(p.plain, ())}
    return sorted({"f:" + dialect_fold(w) for w in words})


class NameIndex:
    """Searchable list of names. Create it with ``matcher.index(names)``."""

    def __init__(self, matcher, names=()):
        self.matcher = matcher
        self.names, self.metas, self._parsed = [], [], []
        self._postings = {}
        self.extend(names)

    def __len__(self):
        return len(self.names)

    @property
    def key_count(self):
        return len(self._postings)

    def add(self, name, meta=None):
        """Index one name; *meta* (any object) is returned with the hits. Returns the id of the name."""
        i, parsed = len(self.names), self.matcher.parse(name)
        self.names.append(name)
        self.metas.append(meta)
        self._parsed.append(parsed)
        for key in blocking_keys(parsed):
            self._postings.setdefault(key, []).append(i)
        return i

    def extend(self, names):
        for name in names:
            self.add(name)

    def _candidates(self, parsed, limit):
        votes = {}
        for key in dict.fromkeys([*blocking_keys(parsed), *variant_keys(parsed)]):
            posting = self._postings.get(key, ())
            weight = 0.2 if len(posting) > _COMMON_KEY else 1
            for i in posting:
                votes[i] = votes.get(i, 0) + weight
        return heapq.nsmallest(limit, votes, key=lambda i: (-votes[i], i))

    def _score(self, query, ids, top, min_score):
        match, hits = self.matcher.match, []
        for i in ids:
            r = match(query, self._parsed[i])
            if r.score >= min_score:
                hits.append(Hit(i, self.names[i], r.score, r.decision, self.metas[i]))
        return heapq.nsmallest(top, hits, key=lambda h: (-h.score, h.id))

    def search(self, query, top=10, max_candidates=1500, min_score=0.0):
        """Best *top* names for *query* among at most *max_candidates* blocked candidates."""
        parsed = self.matcher.parse(query) if isinstance(query, str) else query
        ids = self._candidates(parsed, max_candidates)
        return SearchResult(self._score(parsed, ids, top, min_score), len(ids))

    def brute_force(self, query, top=10, min_score=0.0):
        """Same as :meth:`search`, but scores every name."""
        parsed = self.matcher.parse(query) if isinstance(query, str) else query
        return SearchResult(self._score(parsed, range(len(self)), top, min_score), len(self))


def benchmark(index, queries=8, max_candidates=1500, seed=5, progress=None):
    """Compare blocked search with brute force on noisy copies of indexed names."""
    rnd = random.Random(seed)

    def perturb(s):
        if not s.isascii() or len(s) < 6:
            return s
        i, mode = rnd.randrange(1, len(s) - 1), rnd.random()
        if mode < 0.4:
            return s[:i] + s[i + 1:]
        if mode < 0.7:
            return s[:i] + s[i + 1] + s[i] + s[i + 2:]
        return re.sub(r"(\w+) (\w+)", r"\2 \1", s, count=1)

    blocked = brute = 0.0
    found = relevant = candidates = top1 = 0
    grey = index.matcher.config.grey_low
    for k in range(queries):
        query = perturb(rnd.choice(index.names))
        if progress:
            progress(k, queries)
        parsed = index.matcher.parse(query)
        start = time.perf_counter()
        fast = index.search(parsed, 10, max_candidates)
        middle = time.perf_counter()
        full = index.brute_force(parsed, 10)
        brute += time.perf_counter() - middle
        blocked += middle - start
        candidates += fast.candidates
        ids = {h.id for h in fast.hits}
        good = [h for h in full.hits if h.score >= grey]
        relevant += len(good)
        found += sum(h.id in ids for h in good)
        top1 += bool(fast.hits and full.hits and fast.hits[0].score >= full.hits[0].score - 1e-9)
    n = max(queries, 1)
    return {
        "names": len(index), "queries": queries, "max_candidates": max_candidates,
        "blocked_ms": 1000 * blocked / n, "brute_force_ms": 1000 * brute / n,
        "speedup": brute / blocked if blocked else None, "average_candidates": candidates / n,
        "recall_top10": found / relevant if relevant else None, "top1_agreement": top1 / n, "relevant_from_score": grey}
