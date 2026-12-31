"""Weighs all evidence for two names in any pair of scripts.

The words of both names are paired so that the learned spelling models (:mod:`namematch.spelling`) explain them best.  The result,
the score of the rules and what is left over become features of small decision trees, fitted on names that the spelling models
were not learned from (``tools/fit_evidence.py``).
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import NamedTuple

from . import chinese, spelling
from .eastasian import initial_sound_law
from .metrics import jaro_winkler
from .normalize import fold_text
from .resources import cjk_pack, read_data, run_trees
from .similarity import nicknames
from .spelling import JOINED, Piece, compare, surprise
from .tables import PARTICLES, PREFIXES
from .transliterate import pinyin_syllables

MAX_WORDS = 7
SKIP = 1.5                      # what a word costs that has no partner
SMALL = frozenset(PARTICLES) | frozenset(PREFIXES) | frozenset(
    "of the von van de der den di da do dos das del della du la le el al i y e et und zu zur bin ibn ben bint ap ab".split())
_ABJAD = ("arab", "hebr")

FEATURES = (
    "rules", "rules calibrated", "rules surname", "rules given", "rules swapped",
    "total", "per letter", "worst word", "second worst", "best word", "worst stretch", "pairs", "left a", "left b", "letters left a",
    "letters left b", "moved", "first", "last", "first a", "last a", "first b", "last b", "rarity", "rarest", "known", "other",
    "initials", "number", "reduced", "joined", "words a", "words b", "letters", "abjad", "class",
    "plain", "no spaces", "exact words", "han", "rest value", "rest alike", "hanja", "worst start")


def pieces(norm):
    """Words of a normalised name in their original letters, given name first after a comma."""
    raw = {}
    for w in spelling.split(norm.nfkc or norm.raw):
        raw.setdefault(fold_text(w), w)
    tokens = list(norm.tokens)
    if norm.family_size:
        tokens = tokens[norm.family_size:] + tokens[:norm.family_size]
    out = []
    for t in tokens:
        kind = spelling.kind_of(t)
        if not kind:
            continue
        w = raw.get(t, t)
        if kind == "latn":
            plain = spelling.latin(w)
            if plain:
                out.append(Piece(kind, spelling.clean(kind, w), plain))
        else:
            out.append(Piece(kind, spelling.clean(kind, w)))
    if len(out) == 1 and out[0].kind == "hang":
        out = [Piece("hang", w) for w in spelling.korean_parts(out[0].native)]
    return out[:MAX_WORDS]


#: initials are written as the names of the English letters in India: எம். எல். = M. L.
_LETTER_NAMES = {s: k for k, v in {
    "a": "a e", "b": "bi be bee", "c": "si sea see ce", "d": "di dee", "e": "i ee", "f": "ef aef", "g": "ji gi jee", "h": "ech eich each hech",
    "i": "ai aay", "j": "je jay jey ge gay", "k": "ke kae kei kay", "l": "el ael yel", "m": "em aem am yem eam", "n": "en an aen yen ean",
    "o": "o oh", "p": "pi pee", "q": "kyu kyoo", "r": "ar aar or", "s": "es as ace yes is", "t": "ti tee", "u": "yu you yoo", "v": "vi vee",
    "w": "dablyu dabalyu dblyu dabliu dblu", "x": "eks aks", "y": "vai wai", "z": "jed zed jaed"}.items() for s in v.split()}


@lru_cache(maxsize=20_000)
def _spelled_letter(kind, native):
    """The Latin initial that a short word of an Indian script stands for, or None."""
    if kind not in spelling.INDIC_LETTERS or len(native) > 8:
        return None
    return next((_LETTER_NAMES[s] for s, less in spelling.likely(kind, native)[:3] if less > -2 and s in _LETTER_NAMES), None)


def _initial(a, b):
    """True when one word is the initial of the other."""
    for x, y in ((a, b), (b, a)):
        letter = None if x.kind == "latn" else _spelled_letter(x.kind, x.native)
        if letter and y.kind == "latn" and (y.plain == letter or len(y.plain) > 3 and y.plain[0] == letter and x.size < 3):
            return True
    if not (a.initial or b.initial):
        return False
    first = {s[:1] for s, less in a.spellings() if less > -3}
    return bool(first & {s[:1] for s, less in b.spellings() if less > -3})


class Pair(NamedTuple):
    a: tuple                    # indexes of the words
    b: tuple
    value: float
    worst: float
    known: float
    letters: int
    rarity: float
    exact: bool
    start: float = 0.0          # evidence of the first letters


def _pair(a, b, i, j, nick=True):
    """Evidence that two words (or joined words) are the same, or None."""
    x, y = a[i[0]], b[j[0]]
    for k in i[1:]:
        x = x + a[k]
    for k in j[1:]:
        y = y + b[k]
    if _initial(x, y):
        return Pair(i, j, 1.0, 0.0, 0.0, 1, 1.0, False)
    if x.initial or y.initial:
        return None
    value, worst, known, start = compare(x, y)
    if nick and x.kind == y.kind == "latn" and y.plain in nicknames().get(x.plain, ()):
        value, worst, known, start = max(value, 0.6 * max(surprise(x.plain), surprise(y.plain))), 0.0, 1.0, 0.0
    if value < -40:
        return None
    side = y if y.kind == "latn" else x
    text = side.plain if side.kind == "latn" else (side.spellings() or (("", 0),))[0][0]
    return Pair(i, j, value - 0.7 * (len(i) + len(j) - 2), worst, known, max(len(text), 1), surprise(text),
                bool(x.kind == y.kind and (x.plain or x.native) == (y.plain or y.native)), start)


def pair_words(a, b, nick=True):
    """The best one-to-one pairing of the words of two names, neighbours may be joined: [Pair, ...]."""
    n, m = len(a), len(b)
    options = [[] for _ in range(n)]
    loose = n != m or any(p.kind in _ABJAD for p in a + b)
    for i in range(n):
        for j in range(m):
            p = _pair(a, b, (i,), (j,), nick)
            if p and p.value > -6:
                options[i].append(p)
            if loose or min(a[i].size, b[j].size) <= 3:
                if j + 1 < m:
                    q = _pair(a, b, (i,), (j, j + 1), nick)
                    if q and q.value > 2:
                        options[i].append(q)
                if i + 1 < n:
                    q = _pair(a, b, (i, i + 1), (j,), nick)
                    if q and q.value > 2:
                        options[i].append(q)
    best = {0: {0: (0.0, ())}}                  # words of a used -> {mask of b: (value, pairs)}
    for i in range(n):
        for mask, (value, path) in list(best.get(i, {}).items()):
            steps = [(i + 1, mask, value - SKIP * 0.5, path)]
            for p in options[i]:
                bits = sum(1 << j for j in p.b)
                if not mask & bits:
                    ordered = not path or p.b[0] > path[-1].b[-1]
                    steps.append((i + len(p.a), mask | bits, value + p.value + SKIP - (0 if ordered else 0.4), path + (p,)))
            for k, mk, v, pt in steps:
                row = best.setdefault(k, {})
                if mk not in row or v > row[mk][0]:
                    row[mk] = v, pt
    return max(best[n].values(), key=lambda s: s[0])[1] if best.get(n) else ()


def _whole(pieces_):
    out = pieces_[0]
    for p in pieces_[1:]:
        out = out + p
    return [out]


class Evidence(NamedTuple):
    a: list
    b: list
    pairs: tuple
    reduced: int
    joined: bool
    flipped: bool = False       # side a of the evidence is the second name


def _norms(parsed):
    """[(normalised name, reduced)]: the name and the name without its title or epithet."""
    out = {tuple(parsed.norm.tokens): (parsed.norm, False)}
    for v in parsed.variants:
        if v.reduced and v.norm.tokens:
            out.setdefault(tuple(v.norm.tokens), (v.norm, True))
    return list(out.values())[:2]


_VIETNAMESE = frozenset("ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ")


@lru_cache(maxsize=50_000)
def _pinyin_parts(word):
    """The fewest Pinyin syllables of a word: jianfeng -> jian, feng."""
    best = [()] + [None] * len(word)
    for i in range(1, len(best)):
        for j in range(max(0, i - 6), i):
            if best[j] is not None and word[j:i] in pinyin_syllables() and (best[i] is None or len(best[j]) + 1 < len(best[i])):
                best[i] = best[j] + (word[j:i],)
    return best[-1] or (word,)


def other_root(e, best):
    """A Cyrillic name of which some letters do not fit at all, although the endings do, and which the rules doubt as well."""
    kinds = {p.kind for p in e.a + e.b}
    return "cyrl" in kinds and kinds <= {"cyrl", "latn"} and best.score < 0.85 and any(p.letters > 1 and p.worst < -5 for p in e.pairs)


def different_syllables(pa, pb):
    """Both names are written in Pinyin, with other syllables: Ma and Mao are two surnames, not two spellings."""
    sides = []
    for parsed in (pa, pb):
        words = _readings(parsed)[0][0]
        if len(words) < 2 or any(p.kind != "latn" for p in words):
            return False
        sides.append(sorted(s for p in words for s in _pinyin_parts(p.plain)))
        if not pinyin_syllables().issuperset(sides[-1]):
            return False
    return sides[0] != sides[1]


def _by_syllable(a, b):
    """A Chinese name next to its Vietnamese reading is compared syllable by syllable: Liu Jianfeng = Lưu Kiếm Phong."""
    if len(a) < len(b) <= 4 and any(_VIETNAMESE & set(p.native) for p in b) and all(p.kind == "latn" for p in a + b):
        parts = [Piece("latn", s, s) for p in a for s in _pinyin_parts(p.plain)]
        if len(parts) == len(b):
            return parts
    return a


def _readings(parsed):
    return [(pieces(norm), reduced) for norm, reduced in _norms(parsed)]


def evidence(pa, pb):
    """The best-explained reading of two parsed names, or None when a side has no words for the models."""
    if pa.norm.raw <= pb.norm.raw:              # one fixed order, so that a swap of the names changes nothing
        return _evidence(pa, pb)
    e = _evidence(pb, pa)
    return e and e._replace(flipped=True)


def _evidence(pa, pb):
    if pa.norm.primary == pb.norm.primary == "Han":
        return None
    if "Han" in (pa.norm.primary, pb.norm.primary):
        han, other = (pa, pb) if pa.norm.primary == "Han" else (pb, pa)
        found = [_han_evidence(x, rx, y, ry) for x, rx in _norms(han) for y, ry in _readings(other) if y]
        return max(filter(None, found), key=lambda f: f[0], default=(0, None))[1]
    best, top = None, -1e9
    for a, reduced_a in _readings(pa):
        for b, reduced_b in _readings(pb):
            if not a or not b:
                continue
            a, b = _by_syllable(a, b), _by_syllable(b, a)
            kinds = {p.kind for p in a + b}
            trials = [(a, b, False)]
            if kinds & JOINED and len(a) + len(b) > 2:
                trials.append((_whole(a), _whole(b), True))
            for x, y, joined in trials:
                pairs = pair_words(x, y, pa.config.use_nicknames)
                left = len(x) + len(y) - sum(len(p.a) + len(p.b) for p in pairs)
                value = sum(p.value for p in pairs) - SKIP * left - 1.0 * (reduced_a + reduced_b)
                if value > top:
                    best, top = Evidence(x, y, pairs, reduced_a + reduced_b, joined), value
    return best


def hopeless(pa, pb):
    """Whether the words of two names fit so badly that a full comparison is not worth its time (for searches only)."""
    if pa.is_organisation or pb.is_organisation:
        return False
    e = evidence(pa, pb)
    if e is None or min(len(e.a), len(e.b)) < 2:
        return False
    left = len(e.a) + len(e.b) - sum(len(p.a) + len(p.b) for p in e.pairs)
    return sum(p.value for p in e.pairs if p.letters > 1) < 2.0 * left


# ------------------------------------------------------------------ Han characters against any other script

def _latin_forms(words, count=5):
    """[(Latin words, log-probability)] of a name: the most probable spelling, then those with one other choice."""
    options = [w.spellings()[:3] or (("", 0.0),) for w in words]
    base = [o[0] for o in options]
    forms = [(base, sum(v for _, v in base))]
    for i, o in enumerate(options):
        for alt in o[1:]:
            words_ = base[:i] + [alt] + base[i + 1:]
            forms.append((words_, sum(v for _, v in words_)))
    forms.sort(key=lambda f: -f[1])
    return [([t for t, _ in ws if t], v - forms[0][1]) for ws, v in forms[:count]]


def _han_evidence(norm, reduced, others, reduced_b):
    """(value, Evidence) of a Han name against the words of a name in another script, or None."""
    words = chinese.native_words(norm.tokens)
    chars = "".join(words)
    if not 1 < len(chars) <= 24:
        return None
    east, best = chinese.models()[0], None
    plain = len(chars) <= 6 and len(words) == 1 and not any(c.isascii() for c in chars)
    for toks, less in _latin_forms(others):
        found = []
        r = chinese.align(east, chars, toks) if plain and toks else None
        if r:
            value, gains, parts, skipped, moved = r
            found.append((value, [(ch, part, (g,), part) for ch, part, g in zip(chars, parts, gains)], skipped, 0, moved))
        r = chinese.align_words(words, toks) if toks else None
        if r:
            value, path, left, dropped, moved = r
            found.append((value, [(w.native, w.latin, w.gains, w.latin if w.known else None) for w in path], left, dropped, moved))
        for value, items, left_b, left_a, moved in found:
            value += less - reduced - reduced_b
            if best and value <= best[0]:
                continue
            a = [Piece("han", x[0]) for x in items] + [Piece("han", "\u3007" * 3)] * left_a
            b = [Piece("latn", x[1], x[1]) for x in items] + [Piece("latn", "xxxx", "xxxx")] * left_b
            pairs = tuple(Pair((i,), (i,), sum(g), min(0.0, min(g)), 1.0 if known == text else 0.0, max(len(text), 2),
                               surprise(text) if len(text) > 1 else 3.0, False, g[0]) for i, (_, text, g, known) in enumerate(items))
            best = value, Evidence(a, b, pairs, reduced + reduced_b + moved * 0.5, False)
    return best


def _left(words, used):
    rest = [p for i, p in enumerate(words) if i not in used and p.plain not in SMALL]
    return len(rest), sum(p.size for p in rest), rest


def _rest(a, b):
    """(value per letter, similarity) of the words without a partner that come closest to each other."""
    value, alike = -4.0, 0.0
    for x in a[:3]:
        for y in b[:3]:
            if x.kind == "han" or y.kind == "han" or x.initial or y.initial:
                continue
            s, t = (x.spellings() or (("", 0),))[0][0], (y.spellings() or (("", 0),))[0][0]
            if s and t:
                value = max(value, compare(x, y)[0] / max(len(s), len(t)))
                alike = max(alike, jaro_winkler(s, t))
    return value, alike


@lru_cache(maxsize=50_000)
def _korean_readings(ch):
    readings = cjk_pack().char_readings(ch, "ko")
    return frozenset(readings) | {initial_sound_law(r) for r in readings}


def _hanja(pa, pb):
    """Share of the characters read as the Hangul of the other name, -1 when the scripts do not apply."""
    x, y = "".join(pa.norm.tokens), "".join(pb.norm.tokens)
    if pa.norm.primary == "Hangul":
        x, y = y, x
    if {pa.norm.primary, pb.norm.primary} != {"Han", "Hangul"}:
        return -1.0
    if len(x) != len(y):
        return -0.5
    forms = chinese.forms_of
    return sum(any(h in _korean_readings(f) for f in forms(c)) for c, h in zip(x, y)) / len(x)


def features(e, best, pa, pb, calibrated):
    """Feature vector (see FEATURES) of a pair; *best* is the alignment found by the rules."""
    fam, giv, pairs = best.family, best.given, e.pairs
    out = [best.score, calibrated, fam.score if fam else -0.2, giv.score if giv else -0.2, float(best.swapped)]
    full = [p for p in pairs if p.letters > 1]
    per = sorted(p.value / p.letters for p in full) or [-3.0]
    used_a, used_b = {i for p in pairs for i in p.a}, {j for p in pairs for j in p.b}
    (la, ca, rest_a), (lb, cb, rest_b) = _left(e.a, used_a), _left(e.b, used_b)
    total, letters = sum(p.value for p in full), sum(p.letters for p in full)
    moved = sum(x.b[0] > y.b[0] for k, x in enumerate(pairs) for y in pairs[k + 1:])

    def of_a(i):
        return next((p.value / p.letters for p in pairs if i in p.a), -4.0)

    def of_b(j):
        return next((p.value / p.letters for p in pairs if j in p.b), -4.0)

    n, m = len(e.a), len(e.b)
    ends = [of_a(0), of_a(n - 1), of_b(0), of_b(m - 1)]
    x, y = pa.norm.number, pb.norm.number
    kind_a, kind_b = e.a[0].kind, e.b[0].kind
    sides = (kind_a == "latn") + (kind_b == "latn")
    out += [total, total / max(letters, 1), per[0], per[min(1, len(per) - 1)], per[-1], min((p.worst for p in full), default=-9.0),
            len(full), min(la, lb), max(la, lb), min(ca, cb), max(ca, cb), moved,
            min(ends[0], ends[2]), min(ends[1], ends[3]), min(ends[0], ends[1]), max(ends[0], ends[1]),
            min(ends[2], ends[3]), max(ends[2], ends[3]),
            sum(p.rarity for p in full if p.value > 0), max((p.rarity for p in full if p.value > 0), default=0.0),
            sum(p.known > 0 for p in full), sum(p.known < 0 for p in full), len(pairs) - len(full),
            0.0 if not x and not y else 1.0 if x == y else -1.0 if x and y else 0.5,
            e.reduced, float(e.joined), min(n, m), max(n, m), letters, float(kind_a in _ABJAD) + (kind_b in _ABJAD),
            sides + (0.5 if kind_a == kind_b and not sides else 0.0), float(pa.norm.nfkc.isascii() and pb.norm.nfkc.isascii()),
            float(bool({kind_a, kind_b} & JOINED)), sum(p.exact for p in full),
            0.0 if kind_a != "han" else 1.0 + ("·" in (pa if pa.norm.primary == "Han" else pb).norm.tokens),
            *_rest(rest_a, rest_b), _hanja(pa, pb), min((p.start for p in full), default=0.0)]
    return out


# ------------------------------------------------------------------ weighing

@lru_cache(maxsize=None)
def _trees():
    data = json.loads(read_data("evidence_trees.json"))
    return data["start"], data["trees"]


def log_odds(values):
    """Log-odds that the pair is the same name (sum of small decision trees)."""
    return run_trees(_trees(), values)


#: added to the log-odds of names in two scripts: chance makes them alike less often than two names in Latin letters
TWO_SCRIPTS = 0.6


def two_scripts(e):
    """Whether the names are in two scripts, no initial takes the place of a word, and neither is a Korean name in Hangul.

    Korean names have few syllables and are often alike.
    """
    korean = any(side[0].kind == "hang" and sum(len(p.native) for p in side) <= 4 for side in (e.a, e.b))
    return e.a[0].kind != e.b[0].kind and not korean and all(p.letters > 1 for p in e.pairs)


def describe(e, odds):
    """Readable notes on the evidence behind the score."""
    def text(words, used):
        return "".join(words[i].plain if words[i].kind == "latn" else words[i].native for i in used)

    paired = ", ".join("{}={} {:+.1f}".format(*(text(e.a, p.a), text(e.b, p.b))[::-1 if e.flipped else 1], p.value) for p in e.pairs)
    return [f"learned spellings: {paired or 'no word fits another'}", f"evidence model: log-odds {odds:+.1f}"]
