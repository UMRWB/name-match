"""The last check of a pair that looks alike: is it a person, or the most similar stranger of a long list?

The other models are trained on pairs of names.  A search compares one name with thousands of others and keeps the most similar ones, so
that the strangers among its hits are more alike than any pair in such a training set.  This model is trained on those hits
(``tools/fit_strangers.py``).  It weighs the same evidence again, together with the scores of the other models.
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import chinese, evidence, variants
from .resources import read_data, run_trees

#: pairs below this score are not looked at again
GATE = 0.6
#: added to the log-odds: with it about as many true pairs are found as without this check, and less than a third of the false alarms of searches
SHIFT = 0.9
#: flattens the scores below the match threshold, so that as many true pairs as before get at least a review
REVIEW = 0.7
KINDS = ("latn", "han", "hang", "kana", "cyrl", "arab", "hebr")
EXTRA = ("score", "odds", "arabic odds", "variant odds", "script a", "script b", "weak words", "share", "common a", "common b", "lone word", "titles", "places")
FEATURES = evidence.FEATURES + EXTRA


def _common(words):
    """Rank (natural logarithm) of the most frequent surname or given name among the Latin words of a name."""
    p = variants.pack()
    return min((min(p.surnames.get(w.plain, variants.UNRANKED), p.given.get(w.plain, variants.UNRANKED)) for w in words if w.kind == "latn"), default=-1.0)


def _kind(words):
    return KINDS.index(words[0].kind) if words[0].kind in KINDS else len(KINDS)


def features(pa, pb, best, raw, score, arabic_odds=None, variant_odds=None):
    """Figures on a pair (see FEATURES), or None when there is no evidence to weigh; the same for both orders of the names."""
    e = best.evidence or evidence.evidence(pa, pb)
    if e is None or not e.a or not e.b:
        return None
    letters = sum(p.letters for p in e.pairs)
    size = sum(w.size for w in e.a), sum(w.size for w in e.b)
    kinds, common = sorted((_kind(e.a), _kind(e.b))), sorted((_common(e.a), _common(e.b)))
    return evidence.features(e, best, pa, pb, raw) + [
        score, best.odds, -20.0 if arabic_odds is None else arabic_odds, -20.0 if variant_odds is None else variant_odds, *kinds,
        sum(p.value < p.letters * 0.3 for p in e.pairs), letters / max(1, max(size)), *common, float(min(len(e.a), len(e.b)) == 1),
        bool(pa.norm.titles) + bool(pb.norm.titles), bool(pa.norm.places[1]) + bool(pb.norm.places[1])]


@lru_cache(maxsize=None)
def _trees():
    data = json.loads(read_data("strangers_trees.json"))
    return data["start"], data["trees"]


def log_odds(values):
    """Log-odds that the pair is one person."""
    return run_trees(_trees(), values) + SHIFT


def to_score(odds, exact=False):
    """Even odds are the usual match threshold; an *exact* reading that the model believes stays at 1."""
    if odds > 0 and exact:
        return 1.0
    return chinese.to_score(odds, 0.5) if odds >= 0 else chinese.to_score(odds * REVIEW)
