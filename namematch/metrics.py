"""String metrics and phonetic keys."""
from __future__ import annotations

import re
from functools import lru_cache

from .metaphone import double_metaphone

__all__ = ["jaro", "jaro_winkler", "levenshtein", "double_metaphone", "metaphone_match", "dialect_fold", "skeleton"]


def jaro(s, t):
    if s == t:
        return 1.0
    ls, lt = len(s), len(t)
    if not ls or not lt:
        return 0.0
    window = max(0, max(ls, lt) // 2 - 1)
    used = [False] * lt
    left = []
    for i, ch in enumerate(s):
        for j in range(max(0, i - window), min(lt, i + window + 1)):
            if not used[j] and t[j] == ch:
                used[j] = True
                left.append(ch)
                break
    m = len(left)
    if not m:
        return 0.0
    right = [t[j] for j in range(lt) if used[j]]
    transposed = sum(a != b for a, b in zip(left, right)) // 2
    return (m / ls + m / lt + (m - transposed) / m) / 3


def jaro_winkler(s, t, prefix_weight=0.1):
    score = jaro(s, t)
    if score <= 0.7:
        return score
    prefix = 0
    for a, b in zip(s[:4], t[:4]):
        if a != b:
            break
        prefix += 1
    return score + prefix * prefix_weight * (1 - score)


def levenshtein(a, b):
    if not a or not b:
        return len(a) or len(b)
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def metaphone_match(a, b):
    a1, a2 = double_metaphone(a)
    b1, b2 = double_metaphone(b)
    if len(a1) < 2 or len(b1) < 2:
        return False
    return a1 == b1 or bool(a2 and a2 == b1) or bool(b2 and b2 == a1) or bool(a2 and a2 == b2)


def rules(*pairs):
    """Compile ordered (pattern, replacement) pairs into one cached string -> string function."""
    compiled = [(re.compile(p).sub, r) for p, r in pairs]

    @lru_cache(maxsize=200_000)
    def apply(s):
        for sub, repl in compiled:
            s = sub(repl, s)
        return s
    return apply


_fold = rules(
    (r"^(tsz|tz|ts|zh|ch|c|z|j|q)", "C"), (r"^(hs|sh|x|s)", "S"), (r"^(kh|k|g)", "K"), (r"^(ph|p|b)", "P"),
    (r"^(th|t|d)", "T"), (r"aa", "a"), (r"(eung|eong|oeng|iang|ieng|yeung)", "ieng"), (r"(ung|ong)", "ong"),
    (r"(ee|ie)", "i"), (r"oo", "u"), (r"y", "i"), (r"(ey|ay)", "ai"), (r"ou", "o"), (r"(.)\1+", r"\1"), (r"h$", ""))


@lru_cache(maxsize=200_000)
def dialect_fold(s):
    """Collapse Pinyin, Wade-Giles, Cantonese / HK, Hokkien and Slavic spellings of the same syllable."""
    return _fold(s).lower()


#: consonant skeleton, for scripts that do not write short vowels
skeleton = rules((r"ph", "f"), (r"[aeiouy]", ""), (r"(.)\1+", r"\1"))
