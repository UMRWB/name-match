"""How names are spelled in Latin letters, for every script: learned letter models and word dictionaries.

One model per script gives P(Latin letters | native letters); the kind "latn" does the same for the Latin alphabets of other
languages (Džeimss Dīns, Con Qlenn, Ioannes = James Dean, John Glenn, John).  All are learned from aligned Wikidata names by
``tools/train_spelling.py``.  Names in two native scripts are compared through their probable Latin spellings.
"""
from __future__ import annotations

import math
import re
import unicodedata
from functools import lru_cache

from .resources import Table, read_bytes, sections
from .scripts import RAW_SCRIPT
from .transliterate import NON_LATIN, translit_word

KINDS = {"Cyrillic": "cyrl", "Arabic": "arab", "Hebrew": "hebr", "Greek": "grek", "Armenian": "armn", "Georgian": "geor",
         "Devanagari": "deva", "Bengali": "beng", "Gurmukhi": "guru", "Gujarati": "gujr", "Oriya": "orya", "Tamil": "taml",
         "Telugu": "telu", "Kannada": "knda", "Malayalam": "mlym", "Sinhala": "sinh", "Thai": "thai", "Lao": "laoo",
         "Khmer": "khmr", "Myanmar": "mymr", "Ethiopic": "ethi", "Tibetan": "tibt", "Hangul": "hang", "Katakana": "kata",
         "Hiragana": "kata", "Latin": "latn"}
#: scripts whose spaces do not separate the words of a name the way Latin spelling does
JOINED = frozenset(("tibt", "mymr", "laoo", "khmr"))
MAX_LETTERS = 4                 # longest Latin chunk of one unit

_MARKS = re.compile("[\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0640\u200b-\u200f\u2060\ufeff\u0301\u0300]")
_ARABIC = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه", "أ": "ا", "إ": "ا", "ٱ": "ا", "ھ": "ه", "ہ": "ه", "ۀ": "ه",
                         "ڕ": "ر", "ڵ": "ل", "ۃ": "ه"})
_PREPOSED = re.compile("([เแโใไ])([ก-ฮ])|([ເແໂໃໄ])([ກ-ຮໜໝ])")
_UNITS = {
    "thai": re.compile("[ก-ฮ]\u0e4c|[^\u0e48-\u0e4b]"),                        # silent consonants; no tone marks
    "laoo": re.compile("[ກ-ຮໜໝ]\u0ecc|[^\u0ec8-\u0ecb]"),
    "khmr": re.compile("\u17d2.|[ក-អ]\u17cb|[^\u17c9\u17ca]"),
    "mymr": re.compile("[က-အ]\u1039|\u1004\u103a\u1039|[က-အ]\u1037?\u103a|[^\u1037\u1038]"),
    "kata": re.compile("[ッーン]|.[ァィゥェォャュョヮ]*"),
}
_VIRAMA = "[\u094d\u09cd\u0a4d\u0acd\u0b4d\u0bcd\u0c4d\u0ccd\u0d4d\u0dca]"
_INDIC_UNIT = re.compile(f".[\u093c\u09bc\u0a3c\u0abc\u0b3c]?{_VIRAMA}?[\u200c\u200d]*")
_INDIC = frozenset("deva beng guru gujr orya taml telu knda mlym sinh".split())
INDIC_LETTERS = _INDIC | {"arab"}                   # South Asian names spell initials out, in Urdu too
_HIRAGANA = {c: c + 0x60 for c in range(0x3041, 0x3097)}


@lru_cache(maxsize=100_000)
def clean(kind, word):
    """A native word in the form the models use."""
    word = unicodedata.normalize("NFC", word.lower())
    if kind in ("arab", "hebr", "cyrl"):
        word = _MARKS.sub("", word)
        if kind == "arab":
            word = word.translate(_ARABIC)
    elif kind == "grek":
        word = unicodedata.normalize("NFC", re.sub("[\u0300-\u0307\u0309-\u036f]", "", unicodedata.normalize("NFD", word)))
    elif kind in ("thai", "laoo"):
        word = word.replace("\u0e4d\u0e32", "\u0e33").replace("\u0ecd\u0eb2", "\u0eb3")
        word = _PREPOSED.sub(lambda m: (m[2] or m[4]) + (m[1] or m[3]), word)
    elif kind == "kata":
        word = word.translate(_HIRAGANA)
    elif kind in _INDIC:
        word = unicodedata.normalize("NFC", word)
    return word


@lru_cache(maxsize=100_000)
def units(kind, word):
    """The pieces of a cleaned word that produce Latin letters."""
    if kind == "hang":
        return tuple(unicodedata.normalize("NFD", word))
    if kind in _INDIC:
        return tuple(_INDIC_UNIT.findall(word))
    pattern = _UNITS.get(kind)
    return tuple(pattern.findall(word)) if pattern else tuple(word)


@lru_cache(maxsize=100_000)
def latin(word):
    """A Latin word in plain letters: Müller -> muller."""
    return NON_LATIN.sub("", translit_word(word.lower()))


def split(name):
    """Words of a raw name, given name first when it is written with a comma; their marks are kept."""
    name = re.sub("[’‘`´'ʿʾʼ\"“”„]", "", unicodedata.normalize("NFC", name.lower()))
    head, comma, tail = name.partition(",")
    if comma and tail.strip():
        name = tail + " " + head
    return "".join(c if unicodedata.category(c)[0] in "LMN" or c in "\u200c\u200d" else " " for c in name).split()


KOREAN_SURNAMES = frozenset(
    "김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹"
    "제모탁국어은편용예경봉사부가복태목형피두감음빈동온시범좌팽승간상라리")
_KOREAN_COMPOUND = ("남궁", "황보", "제갈", "사공", "선우", "독고", "서문")


def korean_parts(word):
    """Surname and given name of a Korean name written as one word."""
    if len(word) == 4 and word.startswith(_KOREAN_COMPOUND):
        return [word[:2], word[2:]]
    return [word[0], word[1:]] if 2 <= len(word) <= 3 and word[0] in KOREAN_SURNAMES else [word]


def kind_of(word):
    """Model for a word, or None (Han characters have their own module)."""
    for c in word:
        s = RAW_SCRIPT[c]
        if s:
            return KINDS.get(s)
    return None


# ------------------------------------------------------------------ learned data

#: probability of a letter chunk that was never seen for a unit; longer chunks are less likely still
_UNSEEN = (0.004, 4e-4, 8e-6, 1.6e-7, 3.2e-9)
_DEAD = -99.0
DIFFERENT = -12.0               # two words are not worth another look when their most probable spellings fit worse than this
_HOPELESS = _DEAD, _DEAD, _DEAD
_VOWELS = "aeiouy"
_DOUBLED = re.compile(r"(.)\1")


class _Pack:
    def __init__(self):
        self.sections = {name: Table(lines) for name, lines in sections(read_bytes("spelling.txt")).items()}
        self.letters = {c: int(v) / 1000 for c, v in self.sections["letters"].items()}
        self.common = {w: int(n) / 1e6 for n, ws in self.sections["common"].items() for w in ws.split(",")}
        self._units, self._gains = {}, {}

    def near(self, kind, unit, chunk):
        """Gain of a chunk that was never seen for a unit: a related one was (goo for go, dd for d), or none at all."""
        known, letters = self.options(kind, unit), self.letter_cost(chunk)
        gain = math.log(_UNSEEN[len(chunk)]) + letters
        stem, single = chunk.rstrip(_VOWELS), _DOUBLED.sub(r"\1", chunk)
        for other, less in ((stem, 3.5), (chunk.lstrip(_VOWELS), 4.5), (single, 2.5)):
            if other and other != chunk and other in known:
                gain = max(gain, known[other] - self.letter_cost(other) + letters - less - math.log(20) * 0.5)
        if not stem and chunk:                              # another vowel
            gain = max([gain] + [known[v] - self.letter_cost(v) + letters - 3.5 for v in known if v and not v.strip(_VOWELS)])
        return gain

    def gains(self, kind, unit):
        """options() of a unit, to which the values of near() are added as they are needed."""
        out = self._gains.get((kind, unit))
        if out is None or len(out) > 20_000:                # not without limit
            out = self._gains[kind, unit] = dict(self.options(kind, unit))
        return out

    @lru_cache(maxsize=None)
    def usual(self, kind, unit):
        """The four most probable spellings of a unit: ((log-probability, letters), ...)."""
        return tuple(sorted(((gain - self.letter_cost(t), t) for t, gain in self.options(kind, unit).items()), key=lambda x: (-x[0], x[1]))[:4])

    @lru_cache(maxsize=100_000)
    def letter_cost(self, text):
        return sum(self.letters.get(c, 7.0) for c in text)

    def options(self, kind, unit):
        """{letters: log-likelihood ratio} of a native unit (or two, joined by +)."""
        key = kind, unit
        out = self._units.get(key)
        if out is None:
            out, value = {}, self.sections[kind + " model"].get(unit)
            for item in value.split(",") if value else ():
                text, _, p = item.rpartition(":")
                text = "" if text == "_" else text
                out[text] = math.log(int(p) / 1000 + _UNSEEN[len(text)]) + self.letter_cost(text)
            self._units[key] = out
        return out


@lru_cache(maxsize=None)
def pack():
    return _Pack()


@lru_cache(maxsize=100_000)
def surprise(word):
    """-log probability of a Latin word among all names: small for John, large for a rare word."""
    p = pack()
    return -math.log(0.5 * p.common.get(word, 0.0) + 0.5 * math.exp(-p.letter_cost(word)) + 1e-30)


@lru_cache(maxsize=100_000)
def dictionary(kind, word):
    """{Latin spelling: probability} of a frequent native word."""
    value = pack().sections[kind + " words"].get(word)
    if not value:
        return {}
    items = [(s, int(n)) for s, _, n in (x.partition(":") for x in value.split(","))]
    total = sum(n for _, n in items) + 1
    return {s: n / total for s, n in items}


@lru_cache(maxsize=300_000)
def _letters_fit(kind, word, text):
    """(log-likelihood ratio, worst stretch, start) of the best alignment of a cleaned native word with Latin letters."""
    us, size, p = units(kind, word), len(text), pack()
    n = len(us)
    if not n or not size or size > MAX_LETTERS * n or n > 40:
        return _HOPELESS
    rows = [[_DEAD] * (size + 1) for _ in range(n + 1)]
    back = [[None] * (size + 1) for _ in range(n + 1)]
    rows[0][0] = 0.0
    cuts = [[text[j:j + k] for k in range(MAX_LETTERS + 1)] for j in range(size + 1)]
    for i, unit in enumerate(us):
        gains = p.gains(kind, unit)
        double = p.options(kind, unit + "+" + us[i + 1]) if i + 1 < n else None
        after, back_after, need = rows[i + 1], back[i + 1], size - MAX_LETTERS * (n - i - 1)
        floor = max(max(rows[i]) - 14.0, _DEAD)
        if floor < -36.0 and i > 2 and max(rows[i + 1]) < -22.0:
            return _HOPELESS
        for j, value in enumerate(rows[i]):
            if value <= floor:
                continue
            chunks = cuts[j]
            for end in range(j if j > need else need, (j + MAX_LETTERS if j + MAX_LETTERS < size else size) + 1):
                chunk = chunks[end - j]
                gain = gains.get(chunk)
                if gain is None:
                    gain = gains[chunk] = p.near(kind, unit, chunk)
                if value + gain > after[end]:
                    after[end], back_after[end] = value + gain, (i, j, gain)
            if double:
                for chunk, gain in double.items():
                    end = j + len(chunk)
                    if text.startswith(chunk, j) and value + 2 * gain > rows[i + 2][end]:
                        rows[i + 2][end], back[i + 2][end] = value + 2 * gain, (i, j, 2 * gain)
    if rows[n][size] <= _DEAD:
        return _HOPELESS
    run = worst = gain = 0.0
    i, j = n, size
    while i:
        i, j, gain = back[i][j]
        run = min(0.0, run) + gain
        worst = min(worst, run)
    return rows[n][size], worst, gain


@lru_cache(maxsize=300_000)
def fit(kind, word, text):
    """(value, worst stretch, known, start) of a native word against a Latin word; value is a log-likelihood ratio.

    *start* is the part of the first letters: different names often share an ending (Sakharova, Bocharova).
    """
    value, worst, start = _letters_fit(kind, word, text)
    known = dictionary(kind, word)
    excess = surprise(text) - pack().letter_cost(text)              # negative for frequent words: little evidence
    share = known.get(text)
    if share:
        return max(value + excess, math.log(share) + surprise(text)), max(worst, min(0.0, math.log(share) + 2)), 1.0, max(start, 0.0)
    return value + excess, worst, -1.0 if known else 0.0, start


@lru_cache(maxsize=100_000)
def likely(kind, word, count=6):
    """[(Latin spelling, log-probability relative to the best one)] of a cleaned native word."""
    p, us = pack(), units(kind, word)[:40]
    beams = [{} for _ in range(len(us) + 1)]
    beams[0][""] = 0.0
    for i, unit in enumerate(us):
        best = sorted(beams[i].items(), key=lambda x: (-x[1], x[0]))[:12]
        for width, key in ((1, unit), (2, unit + "+" + us[i + 1] if i + 1 < len(us) else "")):
            top = p.usual(kind, key) if key else ()
            if not top:
                if width == 1:
                    top = ((-4.0, ""),)
                else:
                    continue
            for text, value in best:
                for q, letters in top:
                    new = value + width * q
                    if new > beams[i + width].get(text + letters, -1e9):
                        beams[i + width][text + letters] = new
    found = dict(sorted(((t, v) for t, v in beams[-1].items() if t), key=lambda x: (-x[1], x[0]))[:count])
    if found:
        best = max(found.values())
        found = {t: v - best - 0.5 for t, v in found.items()}
    for t, share in dictionary(kind, word).items():
        found[t] = max(found.get(t, -99.0), math.log(share))
    return tuple(sorted(found.items(), key=lambda x: (-x[1], x[0]))[:count])


@lru_cache(maxsize=50_000)
def guess(kind, native):
    """The most probable Latin spelling, as a tuple, of a word that the dictionaries lack: often because its letters tell it."""
    return tuple(s for s, _ in likely(kind, clean(kind, native), 1))


# ------------------------------------------------------------------ words of two names

class Piece:
    """One word of a name: its script, its native form and its plain Latin form (Latin words only)."""

    __slots__ = ("kind", "native", "plain")

    def __init__(self, kind, native, plain=""):
        self.kind, self.native, self.plain = kind, native, plain

    def __add__(self, other):
        return Piece(self.kind, self.native + other.native, self.plain + other.plain)

    @property
    def size(self):
        return len(self.plain) if self.kind == "latn" else len(units(self.kind, self.native))

    @property
    def initial(self):
        return self.size == 1

    def spellings(self):
        return ((self.plain, 0.0),) if self.kind == "latn" else likely(self.kind, self.native)


def compare(a, b):
    """(value, worst stretch, known, start) of two words in any two scripts."""
    if a.kind != b.kind and "latn" in (a.kind, b.kind):
        if b.kind != "latn":
            a, b = b, a
        return fit(a.kind, a.native, b.plain)
    return _compare_same(a.kind, a.native, a.plain, b.kind, b.native, b.plain)


@lru_cache(maxsize=300_000)
def _compare_same(kind_a, native_a, plain_a, kind_b, native_b, plain_b):
    a, b = Piece(kind_a, native_a, plain_a), Piece(kind_b, native_b, plain_b)
    if kind_a == kind_b == "latn":
        if plain_a == plain_b:
            return surprise(plain_a), 0.0, 1.0, 2.0
        return max(fit("latn", native_a, plain_b), fit("latn", native_b, plain_a))
    if kind_a == kind_b and native_a == native_b:
        return min(surprise(s) for s, _ in a.spellings()[:1]) if a.spellings() else 5.0, 0.0, 1.0, 2.0
    best = _DEAD, _DEAD, 0.0, _DEAD
    trials = [(y, x.spellings()) for x, y in ((a, b), (b, a))]
    for k in range(max(len(s) for _, s in trials)):
        for y, spelled in trials:
            if k < len(spelled):
                text, less = spelled[k]
                value, *rest = fit(y.kind, y.native, text)
                if value + less > best[0]:
                    best = (value + less, *rest)
        if best[0] < DIFFERENT:                 # the other spellings differ by a letter or two and change nothing
            break
    return best
