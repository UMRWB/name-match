"""Screening index: phonetic blocking keys select a small candidate set that is scored with the full pipeline."""
from __future__ import annotations

import heapq
import math
import random
import re
import time
from array import array
from functools import lru_cache
from typing import Any, NamedTuple

from . import variants
from .chinese import is_chinese, likely_starts
from .evidence import hopeless, pieces
from .foreign import likely_spellings
from .metrics import dialect_fold, double_metaphone, jaro, jaro_winkler, skeleton
from .spelling import likely

CANDIDATES = 100            # names scored per query, unless told otherwise
_WIDER = 200                # names that share most keys with the query; the most similar of them are scored
_COMMON = 0.05              # a key that a larger share of the names has says little, and is not looked up in long lists
_SHORT = 400                # keys with no more names than this are always looked up
_FAR = 0.15                 # names with a smaller share of the best candidate's weight are not scored

#: consonants that spellings of one name confuse share a class; vowels, h, w after them and y have none
_CLASS = str.maketrans({**{c: k for k, cs in {"k": "cgkqx", "j": "j", "p": "bp", "f": "fvw", "t": "dt", "s": "sz", "n": "mn", "r": "lr"}.items() for c in cs},
                        **dict.fromkeys("aeiouyh", "")})
_REPEATED = re.compile(r"(.)\1+")


@lru_cache(maxsize=100_000)
def _sound_keys(word):
    """Parts of a Latin word: its consonant classes as a whole and in threes, and its letters in threes."""
    sounds = _sounds(word)
    out = ["c" + word[0] + sounds] if sounds else []
    sounds, letters = f"^{sounds}$", f"^{word}$"
    out += ["t" + sounds[i:i + 3] for i in range(len(sounds) - 2)]
    out += ["g" + letters[i:i + 3] for i in range(len(letters) - 2)]
    return tuple(out)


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


def _sounds(word):
    return _REPEATED.sub(r"\1", word.translate(_CLASS))


def outline(parsed):
    """The most probable Latin words of a few readings of a name: enough for a rough comparison."""
    readings = {}
    if parsed.config.use_evidence_model:
        words = [w.plain if w.kind == "latn" else next((s for s, _ in likely(w.kind, w.native, 5)), "") for w in pieces(parsed.norm)]
        readings[tuple(filter(None, words))] = None
    for v in parsed.variants[:4]:
        readings[tuple(t.text for t in v.tokens if t.text)] = None
    return tuple(r for r in readings if r)


@lru_cache(maxsize=200_000)
def _alike(a, b):
    x, y = _sounds(a), _sounds(b)
    return max(jaro_winkler(a, b), 0.95 * jaro(x, y) if len(x) > 1 and len(y) > 1 else 0.0)


def _rough(a, b):
    """Similarity of two readings: every word of the shorter one with its best partner, or the consonants of the whole names."""
    if len(a) > len(b):
        a, b = b, a
    found = sum(max([_alike(x, y) for y in b]) * len(x) for x in a) / sum(map(len, a))
    return max(found, 0.95 * jaro(_sounds("".join(a)), _sounds("".join(b)))) if len(b) > 1 else found


def likeness(a, b):
    """Rough similarity of two outlines."""
    return max([_rough(x, y) for x in a for y in b], default=1.0)


def blocking_keys(parsed):
    """Double Metaphone, dialect-fold, prefix, skeleton, consonant-class and letter keys of every reading of a name.

    Organisations also have one key per word meaning (завод = plant).
    """
    keys, words = {}, {}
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
            for s, less in likely(w.kind, w.native, 5) if w.kind != "latn" else ((w.plain, 0.0),):
                if less > -4 and len(s) > 1:
                    words[s] = None
                    keys["p:" + s[:3]] = None
                    code = double_metaphone(s)[0]
                    if code:
                        keys["d:" + code] = None
    for t in tokens:
        spellings = [r.text for r in t.readings]
        if t.fold == "foreign":
            spellings += likely_spellings(t.kind, t.native)
        words.update(dict.fromkeys(spellings[:6]))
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
    for w in words:
        if w:
            keys.update(dict.fromkeys(_sound_keys(w)))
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
        self.names, self.metas, self._parsed, self._outlines = [], [], [], []
        self._postings, self._sizes = {}, array("f")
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
        self._outlines.append(outline(parsed))
        keys, postings = blocking_keys(parsed), self._postings
        for key in keys:
            if key in postings:
                postings[key].append(i)
            else:
                postings[key] = array("I", (i,))
        self._sizes.append(math.sqrt(len(keys) or 1))
        return i

    def extend(self, names):
        for name in names:
            self.add(name)

    def _candidates(self, parsed, limit):
        """Ids of the *limit* names that are closest to the query by their keys and by a rough comparison."""
        near = self._sharing(parsed, max(limit, _WIDER))
        if len(near) <= limit:
            return near
        words = outline(parsed)
        rank = {i: 0.0015 * place - likeness(words, self._outlines[i]) for place, i in enumerate(near)}
        return sorted(near, key=rank.get)[:limit]

    def _sharing(self, parsed, limit):
        """Ids of the names that share most keys with the query, best first; a rare key weighs more than a common one."""
        postings = [p for p in map(self._postings.get, dict.fromkeys([*blocking_keys(parsed), *variant_keys(parsed)])) if p]
        postings.sort(key=len)
        most, votes, n, sizes = max(_SHORT, _COMMON * len(self)), {}, len(self), self._sizes
        get = votes.get
        for posting in postings:
            if len(posting) > most and len(votes) >= limit:
                break
            weight = math.log(n / len(posting)) + 0.1
            for i in posting:
                votes[i] = get(i, 0.0) + weight
        best = heapq.nsmallest(limit, ((-v / sizes[i], i) for i, v in votes.items()))
        return [i for v, i in best if v <= _FAR * best[0][0]]

    def _score(self, query, ids, top, min_score):
        match, hits = self.matcher.match, []
        for i in ids:
            r = match(query, self._parsed[i])
            if r.score >= min_score:
                hits.append(Hit(i, self.names[i], r.score, r.decision, self.metas[i]))
        return heapq.nsmallest(top, hits, key=lambda h: (-h.score, h.id))

    def _promising(self, query, ids, top):
        """The candidates without those whose words do not fit the query, but at least *top* of them."""
        if not self.matcher.config.use_evidence_model:
            return ids
        good, bad = [], []
        for i in ids:
            (bad if hopeless(query, self._parsed[i]) else good).append(i)
        return good + bad[:max(0, top - len(good))]

    def search(self, query, top=10, max_candidates=CANDIDATES, min_score=0.0):
        """Best *top* names for *query* among its *max_candidates* most similar ones by letters and sounds."""
        parsed = self.matcher.parse(query) if isinstance(query, str) else query
        ids = self._candidates(parsed, max(max_candidates, 2 * top))
        return SearchResult(self._score(parsed, self._promising(parsed, ids, top), top, min_score), len(ids))

    def brute_force(self, query, top=10, min_score=0.0):
        """Same as :meth:`search`, but scores every name."""
        parsed = self.matcher.parse(query) if isinstance(query, str) else query
        return SearchResult(self._score(parsed, range(len(self)), top, min_score), len(self))


def benchmark(index, queries=8, max_candidates=CANDIDATES, seed=5, progress=None):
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
