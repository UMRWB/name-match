"""Organisation names: legal-form stripping and weighted symmetric token matching (no surname / given roles)."""
from __future__ import annotations

import re
from functools import lru_cache

from .normalize import Normalized
from .resources import core
from .scripts import primary_script, script_counts
from .similarity import Component, Sim
from .tokens import Alt, Token
from .transliterate import transliterate

_ZERO = Sim(0.0, "none")
_GENERIC_WEIGHT = 0.25
_ACRONYM_SCORE = 0.88


@lru_cache(maxsize=None)
def _vocabulary():
    org = core()["org"]
    forms = frozenset(filter(None, org["forms"].split("|")))
    return (forms, max(len(f.split(" ")) for f in forms), frozenset(org["generic"].split(" ")),
            frozenset(org["keywords"].split(" ")), org["gloss"])


def strip_legal_forms(tokens):
    """(core tokens, removed legal forms). Nothing is removed when only legal forms would be left."""
    forms, longest, *_ = _vocabulary()
    kept, removed, i = [], [], 0
    while i < len(tokens):
        for k in range(min(longest, len(tokens) - i), 0, -1):
            candidate = " ".join(tokens[i:i + k])
            if candidate in forms:
                removed.append(candidate)
                i += k
                break
        else:
            kept.append(tokens[i])
            i += 1
    return (kept, removed) if kept else (list(tokens), [])


def looks_like_organisation(tokens):
    keywords = _vocabulary()[3]
    return any(len(f) >= 3 or " " in f for f in strip_legal_forms(tokens)[1]) or any(t in keywords for t in tokens)


def organisation_tokens(words, cfg):
    """Transliterate word by word; Cyrillic words also get English translations of common organisation terms."""
    gloss, out = _vocabulary()[4], []
    for w in words:
        counts = script_counts(w)
        norm = Normalized(w, w, w, [w], counts, primary_script(counts), "auto")
        for t in transliterate(norm, cfg).tokens:
            if cfg.use_slavic and t.cyrillic:
                extra = [Alt("gloss", re.sub("[^a-z]", "", e), 0.93)
                         for stem, english in gloss.items() if t.native.startswith(stem) for e in english.split("/")]
                if extra:
                    t = Token(t.text, t.alts + tuple(extra), src=t.src, native=t.native)
            out.append(t)
    return out


def _directed(xs, ys, sim):
    """Weighted share of *xs* that is found in *ys*, and the alignment."""
    generic = _vocabulary()[2]
    total = weight = 0.0
    rows = []
    for x in xs:
        best, partner = _ZERO, None
        for y in ys:
            r = sim(x, y)
            if r.score > best.score:
                best, partner = r, y
        w = _GENERIC_WEIGHT if x.text in generic else 1.0
        total += w * best.score
        weight += w
        rows.append((x, partner or Token("—"), best))
    return (total / weight if weight else 0.0), rows


def _is_acronym(short, longer):
    generic = _vocabulary()[2]
    if len(short) != 1 or len(longer) < 2 or not 2 <= len(short[0].text) <= 8:
        return False
    return short[0].text in ("".join(t.text[:1] for t in longer if t.text not in generic),
                             "".join(t.text[:1] for t in longer))


def score_organisations(ta, tb, sim):
    """(Component, recall A in B, recall B in A, acronym rule fired)."""
    if not ta or not tb:
        return Component(0.0, "organisation core tokens"), 0.0, 0.0, False
    ab, rows = _directed(ta, tb, sim)
    ba, back = _directed(tb, ta, sim)
    score = 2 * ab * ba / (ab + ba) if ab + ba else 0.0
    acronym = score < _ACRONYM_SCORE and (_is_acronym(ta, tb) or _is_acronym(tb, ta))
    if acronym:
        score = _ACRONYM_SCORE
    unmatched = [x for x, _, r in back if r.score < 0.5]
    return Component(score, "organisation core tokens", rows, unmatched, max(0, len(tb) - len(ta))), ab, ba, acronym
