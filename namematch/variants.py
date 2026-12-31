"""Spelling variants of names in Latin letters: Schneider and Snyder, Reid and Reed, but not Parker and Barker.

String similarity cannot tell the two kinds apart.  So the places where two words differ (sch > s before n, ei > y between consonants)
are weighed with what genealogists marked as the same or as another name, together with how common both names are: two frequent
names that differ in one letter are mostly two names.  The data is made by ``tools/train_variants.py``.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache

from .evidence import SMALL
from .metrics import double_metaphone, jaro_winkler
from .resources import read_data, run_trees
from .similarity import nicknames
from .spelling import surprise

_VOWELS = frozenset("aeiouy")
_ALIKE = {frozenset(p) for p in "ck kq cs sz ck gk gj dt bp fv vw ij yj xs cz gh ph uw ow mn lr hk hc".split()}


# ------------------------------------------------------------------ where two words differ

def _cost(x, y):
    if x == y:
        return 0.0
    if x in _VOWELS and y in _VOWELS:
        return 0.6
    if frozenset((x, y)) in _ALIKE:
        return 0.7
    return 1.6 if (x in _VOWELS) != (y in _VOWELS) else 1.1


def _gap(word, i):
    c = word[i]
    return 0.45 if c == "h" or i and c == word[i - 1] else 0.7 if c in _VOWELS else 0.9


def segments(a, b):
    """([(letters of a, letters of b, letter before, letter after), ...], cost) for the parts in which two words differ."""
    n, m = len(a), len(b)
    gaps_a, gaps_b = [_gap(a, i) for i in range(n)], [_gap(b, j) for j in range(m)]
    table = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n):
        table[i + 1][0] = table[i][0] + gaps_a[i]
    for j in range(m):
        table[0][j + 1] = table[0][j] + gaps_b[j]
    for i in range(n):
        for j in range(m):
            table[i + 1][j + 1] = min(table[i][j] + _cost(a[i], b[j]), table[i][j + 1] + gaps_a[i], table[i + 1][j] + gaps_b[j])
    out, i, j, end = [], n, m, None             # backwards; end: where the current difference stops
    while i or j:
        both = i and j and abs(table[i][j] - table[i - 1][j - 1] - _cost(a[i - 1], b[j - 1])) < 1e-9
        if both and a[i - 1] == b[j - 1]:
            if end:
                out.append((a[i:end[0]], b[j:end[1]], a[i - 1], a[end[0]:end[0] + 1] or "$"))
                end = None
            i, j = i - 1, j - 1
            continue
        end = end or (i, j)
        if both:
            i, j = i - 1, j - 1
        elif i and abs(table[i][j] - table[i - 1][j] - gaps_a[i - 1]) < 1e-9:
            i -= 1
        else:
            j -= 1
    if end:
        out.append((a[:end[0]], b[:end[1]], "^", a[end[0]:end[0] + 1] or "$"))
    return out[::-1], table[n][m]


def _class(c):
    return c if c in "^$" else "V" if c in _VOWELS else "C"


def changes(a, b, given):
    """Names of everything about the difference of two words that has a weight of its own."""
    found, cost = segments(a, b)
    out = []
    for u, v, before, after in found:
        s = ">".join(sorted((u, v)))
        out += [s, f"{s}|{_class(before)}{_class(after)}", f"{s}|{before}_", f"{s}|_{after}", f"{s}|{before}_{after}"]
        if len(u) > 1 or len(v) > 1:
            out.append("shape " + ">".join(sorted("".join(map(_class, w)) for w in (u, v))))
        else:
            out.append(f"one {_class(before)}{_class(after)}{_class((u + v)[0])}{len(u) + len(v)}")
    out += [f"places {min(len(found), 5)}", f"cost {min(int(2 * cost), 12)}", f"share {int(10 * cost / max(len(a), len(b)))}",
            f"length {min(len(a), len(b), 9)}", f"start {a[0] == b[0]}"]
    return out + ["given " + s for s in out] if given else out


# ------------------------------------------------------------------ two words

def _ranks(text):
    """{name: logarithm of its rank}; names of about the same rank make one line, in alphabetical order."""
    out, start = {}, 0
    for line in text.split("\n"):
        names = line.split()
        out.update(dict.fromkeys(names, math.log(start + len(names) / 2 + 1.5)))
        start += len(names)
    return out


class _Pack:
    def __init__(self):
        data = json.loads(read_data("variants.json"))
        self.weights, self.bias = data["weights"], data["bias"]
        self.surnames, self.given = _ranks(data["surnames"]), _ranks(data["given"])
        self.known = {frozenset(p.split("=")) for p in data["known"].split()}
        self.word_trees, self.name_trees = data["words"], data.get("names")
        self.variants_of = {}
        for a, b in map(sorted, self.known):
            self.variants_of.setdefault(a, []).append(b)
            self.variants_of.setdefault(b, []).append(a)


@lru_cache(maxsize=None)
def pack():
    return _Pack()


UNRANKED = 12.0                 # for names that are not in the lists of frequent ones
KNOWN = 4.0                     # added to the log-odds of a pair in the list of known variants, and the most that it can reach by that


def word_features(a, b, given, edit):
    """Figures on two words; *edit* is the summed weight of the changes."""
    p, (found, cost) = pack(), segments(a, b)
    s, g = [p.surnames.get(w, UNRANKED) for w in (a, b)], [p.given.get(w, UNRANKED) for w in (a, b)]
    x, y = double_metaphone(a), double_metaphone(b)
    return [edit, cost, len(found), float(a[0] == b[0]), float(a[-1] == b[-1]), max(s), min(s), max(g), min(g), jaro_winkler(a, b),
            float(x[0] == y[0]) + (x[1] == y[1]), max(len(a), len(b)), abs(len(a) - len(b)), float(given)]


@lru_cache(maxsize=200_000)
def word_odds(a, b, given=False):
    """Log-odds that two different words (plain letters) are spellings of one name."""
    if a > b:
        a, b = b, a
    p = pack()
    edit = p.bias + sum(p.weights.get(c, 0.0) for c in changes(a, b, given))
    odds = run_trees(p.word_trees, word_features(a, b, given, edit))
    return max(odds, min(KNOWN, odds + KNOWN)) if frozenset((a, b)) in p.known else odds


# ------------------------------------------------------------------ whole names

#: letters of names that this model knows; Vietnamese, Turkish, Polish … names are left to the general model
_WESTERN = re.compile("[\x00-\x7f\xa0-\xbfäöüßéèëïñçåøæ‘’ʼ–]*", re.I)
FEATURES = ("rules", "general", "different", "same", "left short", "left long", "worst", "second worst", "sum", "surname max", "surname min",
            "given max", "given min", "given", "alike", "plain", "rarest same", "initials", "words short", "words long", "moved", "number", "other left", "general worst")


GENERAL, SAME, LEFT, WORST = (FEATURES.index(name) for name in ("general", "same", "left long", "worst"))
UNRELATED = -2.5                # log-odds of two words below which nothing speaks for a variant
IMPLAUSIBLE = -5.0              # log-odds of the general model below which a word that is probably no variant cannot be one


def _nicknames(x, y):
    return y in nicknames().get(x, ())


def compare_names(e):
    """([(word, word, position in the name: is it a given name?), ...], figures) of the words that differ, or None.

    *e* is the pairing of the words by :mod:`namematch.evidence`; words that it could not pair are compared when each side has one left.
    """
    if any(p.kind != "latn" for p in e.a + e.b) or e.joined:
        return None
    a, b = [p.plain for p in e.a], [p.plain for p in e.b]
    n, m = len(a), len(b)
    if min(n, m) < 2 or not all(_WESTERN.fullmatch(p.native) for p in e.a + e.b):
        return None
    pairs = [(p.a, p.b) for p in e.pairs]
    used_a, used_b = {i for p in pairs for i in p[0]}, {j for p in pairs for j in p[1]}
    left_a, left_b = [i for i in range(n) if i not in used_a], [j for j in range(m) if j not in used_b]
    if len(left_a) == len(left_b) == 1:
        pairs.append(((left_a.pop(),), (left_b.pop(),)))
    if left_a and left_b:
        return None                             # different people, or names that differ in more than spelling
    different, same, initials = [], [], 0
    for i, j in pairs:
        x, y = "".join(a[k] for k in i), "".join(b[k] for k in j)
        if min(len(x), len(y)) == 1:
            initials += 1
            if x[:1] != y[:1]:
                return None
        elif x in SMALL and y in SMALL:
            continue
        elif x == y or _nicknames(x, y):
            same.append(x)
        elif not (x.isascii() and y.isascii() and x.isalpha() and y.isalpha()):
            return None
        else:
            different.append((x, y, i[-1] < n - 1 or j[-1] < m - 1))
    if not different:
        return None
    moved = sum(p[1][0] > q[1][0] for p in pairs for q in pairs if p[0][0] < q[0][0])
    return different, same, initials, sorted((len(left_a), len(left_b))), sorted((n, m)), moved


def features(e, found, plain, score, odds, number):
    """Figures on a pair of names (see FEATURES); *score* and *odds* are what the rules and the general model say."""
    different, same, initials, left, words, moved = found
    p = pack()
    rated = sorted((word_odds(x, y, given), x, y, given) for x, y, given in different)
    worst, x, y, given = rated[0]
    s, g = [p.surnames.get(w, UNRANKED) for w in (x, y)], [p.given.get(w, UNRANKED) for w in (x, y)]
    general = min((p.value / p.letters for p in e.pairs if not p.exact), default=0.0) if len(e.pairs) >= len(different) + len(same) else -4.0
    return [score, odds, len(different), len(same), *left, worst, rated[1][0] if len(rated) > 1 else 8.0, sum(r[0] for r in rated),
            max(s), min(s), max(g), min(g), float(given), jaro_winkler(x, y), float(plain), max((surprise(w) for w in same), default=0.0),
            initials, *words, moved, number, float(e.reduced), general]


def log_odds(values):
    """Log-odds that the pair is the same name."""
    return run_trees(pack().name_trees, values)


def unsupported(values):
    """Whether these figures are no reason to raise the score that the general model gave."""
    worst = values[WORST]
    return worst < UNRELATED or worst < 0 and (not values[SAME] or values[GENERAL] < IMPLAUSIBLE) or not values[SAME] and values[LEFT] > 0


def respelled(values):
    """Whether every word is spelled in another way, and fits: John Glenn = Con Qlenn.  That is the spelling of another language."""
    return not values[SAME] and values[GENERAL] > 0


def describe(found, odds):
    """Readable notes on the evidence behind the score."""
    words = ", ".join("{}={} {:+.1f}{}".format(*sorted((x, y)), word_odds(x, y, given), " (known)" if frozenset((x, y)) in pack().known else "")
                      for x, y, given in found[0])
    return [f"spelling variants: {words}", f"variant model: log-odds {odds:+.1f}"]
