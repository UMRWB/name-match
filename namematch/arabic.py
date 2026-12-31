"""Arabic names, in Arabic letters or in any Latin spelling.

Hussein, Husayn, Hossain and Hüseyin are one Arabic word, Hassan is another one.  Latin letters alone hardly show that, so every
Latin word is traced back to the Arabic words it may stand for: from a learned dictionary (``tools/train_arabic.py``), or, for an
unknown spelling, from the letter model of :mod:`namematch.spelling`.  Two words agree when they stand for the same Arabic word.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from typing import NamedTuple

from . import spelling
from .resources import read_data, run_trees
from .spelling import fit, latin, surprise

# ------------------------------------------------------------------ units: the parts of a name that have a meaning

_ARTICLE = frozenset("al el ul il ell all l".split())
_SUN = re.compile(r"[aeiu](?:sh|th|dh|ch|[tdrszn])")                     # ash-Sharif, an-Nasser
_SON = frozenset("bin ibn ben bint binti binte bent bte ould wuld uld ibni ibnu bn oglu ogly qizi kizi".split())
_ABD = re.compile(r"[ae]bd(?:[aeiou]{0,2}(?:sh|th|dh|[lrsnzdt])|u|e)?")                    # but Abdou and Abdi are names
_ABD_JOINED = re.compile(r"[ae]bd([aeiou]{0,2})(?:l|(sh|th|dh|[rsnzdt])(?=\2))?(?=(.{2,}))")
_ABU = frozenset("abu abou abo abi aba ebu ebi abul abul abil aboul ebul bu bou".split())
_ABU_JOINED = re.compile(r"(?:ab|eb)(?:ou|u|o)l?(?=[^aeiouyl].{2})")
_DIN = re.compile(r"(?:[aeu]d-?)?d(?:in|een|ine|ein|eine|yn|ien|iin)")
_DIN_JOINED = re.compile(r"(.{2,}?)(?:[aeiou]{1,2}(?:dd|ld)|[aeou]d)(?:in|een|ine|ein|eine|yn|ien|iin)")
_ALLAH = re.compile(r"[aeu]?ll?ah?")
_ALLAH_JOINED = re.compile(r"(.{3,}?)[aeiou]ll?ah?")

#: letters of scientific transcriptions and of other alphabets that keep the sound of an Arabic letter
_SOUNDS = str.maketrans({"ə": "a", "ı": "i", "ş": "sh", "š": "sh", "ś": "sh", "ġ": "gh", "ğ": "gh", "ḫ": "kh", "ẖ": "kh", "ḏ": "dh", "ḍ": "d", "ṯ": "th",
                         "ǧ": "j", "ĝ": "j", "č": "ch", "ž": "j", "đ": "dj"})
_GROUPS = {"dsch": "j", "dzs": "j", "dž": "j", "xh": "j", "tsch": "ch", "sch": "sh"}      # German, Hungarian, Albanian …
_GROUP = re.compile("|".join(sorted(_GROUPS, key=len, reverse=True)))
_ROMAN = re.compile("i{1,3}|iv|vi{0,3}")


def words_of(name):
    """Latin words of a raw name in plain letters."""
    words = (_GROUP.sub(lambda m: _GROUPS[m[0]], unicodedata.normalize("NFC", w)).translate(_SOUNDS) for w in spelling.split(name))
    return [w for w in map(latin, words) if w]


def latin_units(words):
    """Folded Latin words -> units: abd al rahman -> abdrahman, nour el din -> nourdin, bin and al are left out."""
    return [u for u, _ in _latin_units(words)]


def _latin_units(words):
    """[(unit, 1 if an article stood before it)]"""
    out, i, n = [], 0, len(words)

    def add(unit, article=False):
        out.append([unit, int(article)])

    def skip_article(k):
        while k + 1 < n and (words[k] in _ARTICLE or _SUN.fullmatch(words[k]) and words[k + 1].startswith(words[k][1:])):
            k += 1
        return k

    while i < n:
        start, i = i, skip_article(i)
        w, k = words[i], skip_article(i + 1) if i + 1 < n else n
        if w in _SON and n > 1 or out and _ROMAN.fullmatch(w):
            i += 1
        elif _ABD.fullmatch(w) and k < n and words[k] not in _SON:
            add("abd" + ("allah" if _ALLAH.fullmatch(words[k]) or words[k] == "allah" else words[k]))
            i = k + 1
        elif w in _ABU and k < n and words[k] not in _SON:
            add("abu" + words[k])
            i = k + 1
        elif out and _DIN.fullmatch(w):
            out[-1][0] += "din"
            i += 1
        elif out and w != "ala" and len(w) > 3 and _ALLAH.fullmatch(w):
            out[-1][0] += "allah"
            i += 1
        else:
            add(_joined(w), i > start)
            i += 1
    return out


def _joined(w):
    """The same for compounds written as one word: abdurrahman -> abdrahman, noureddine -> nourdin."""
    m = _ABD_JOINED.match(w)
    if m and (len(m[3]) > 3 or m[3] in ("lah", "la", "ah")):
        return "abd" + ("allah" if m[3] in ("lah", "la", "ah", "allah") else m[3])
    m = _ABU_JOINED.match(w)
    if m and len(w) > 6:
        return "abu" + w[m.end():]
    m = _DIN_JOINED.fullmatch(w)
    if m and len(w) > 6:
        return m[1] + "din"
    m = _ALLAH_JOINED.fullmatch(w)
    return m[1] + "allah" if m and len(w) > 6 and w.endswith(("ah", "lla")) else w


_NATIVE = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ة": "ه", "ک": "ك", "ھ": "ه", "ہ": "ه", "ۀ": "ه", "ۃ": "ه",
                         "ے": "ي", "ێ": "ي", "ۆ": "و", "ؤ": "و", "ئ": "ي", "ں": "ن", "ء": None})
_NATIVE_SON = frozenset(("بن", "ابن", "بنت", "ولد", "بين"))
_NATIVE_ABU = frozenset(("ابو", "ابي", "ابا"))


def native_units(words):
    """The same for words in Arabic letters: عبد الرحمن -> عبدرحمن."""
    return [u for u, _ in _native_units(words)]


def _native_units(words):
    words = [w for w in ("".join(c for c in w.translate(_NATIVE) if "ء" <= c <= "ي" or "ٮ" <= c <= "ە") for w in words) if w]
    out, i, n = [], 0, len(words)
    while i < n:
        w = words[i]
        if w in _NATIVE_SON and n > 1 or w == "ال":
            i += 1
        elif w == "عبد" and i + 1 < n:
            out.append(["عبد" + _bare(words[i + 1]), 0])
            i += 2
        elif w in _NATIVE_ABU and i + 1 < n:
            out.append(["ابو" + _bare(words[i + 1]), 0])
            i += 2
        elif out and w in ("الدين", "دين", "الله"):
            out[-1][0] += "دين" if w != "الله" else w
            i += 1
        else:
            if w.startswith("عبدال") and len(w) > 6 and w != "عبدالله":
                w = "عبد" + w[5:]
            elif w.endswith("الدين") and len(w) > 6:
                w = w[:-5] + "دين"
            out.append([_bare(w), int(_bare(w) != w)])
            i += 1
    return out


#: words that begin like the article: Allah, Ilyas, Ilham, Altaf, Almas, Ulfat …
_NO_ARTICLE = frozenset("الله الياس الهام الطاف الماس الفت الفا البير الينا اليف اليكس الان التان التين الب البا".split())


def _bare(w):
    return w[2:] if w.startswith("ال") and len(w) > 3 and w not in _NO_ARTICLE else w


# ------------------------------------------------------------------ which Arabic word a spelling stands for

_CLASS = {**dict.fromkeys("bp", "b"), **dict.fromkeys("fv", "f"), **dict.fromkeys("dtszc", "t"), **dict.fromkeys("kqgjx", "k"), "m": "m", "n": "n",
          "l": "l", "r": "r"}
_NATIVE_CLASS = {**dict.fromkeys("بپ", "b"), **dict.fromkeys("فڤ", "f"), **dict.fromkeys("تثدذزسشصضطظچژ", "t"), **dict.fromkeys("جخغقكگ", "k"),
                 "م": "m", "ن": "n", "ل": "l", "ر": "r"}
_DIGRAPH = re.compile("(?:kh|gh|ch|zh)(?=.)|dj")
UNKNOWN = 0.05                  # share of a spelling that stands for a word outside the dictionary


def _key(word, classes):
    """Consonants in coarse classes, without h, w, y and doubled ones."""
    out = ""
    for c in word:
        k = classes.get(c, "")
        if k and out[-1:] != k:
            out += k
    return out


_DOUBLE = re.compile(r"(.)\1")
_LOOSE = (("ou", "u"), ("oo", "u"), ("ee", "i"), ("ie", "i"), ("ei", "ai"), ("ey", "ai"), ("y", "i"), ("dh", "d"), ("q", "k"), ("w", "u"))


@lru_cache(maxsize=100_000)
def _loose(word):
    """Spellings that differ in habits only share this form: ruqayyah, ruqaya; rafique, rafiq; faycal is another one."""
    for old, new in _LOOSE:
        word = word.replace(old, new)
    word = _DOUBLE.sub(r"\1", word)
    return word[:-1] if len(word) > 4 and (word.endswith("ah") or word[-1] == "e" and word[-2] not in "aiou") else word


#: letters that write one Arabic sound in different countries: Dhawahiri, Zawahiri; Cherif, Sherif; Djamal, Jamal, Gamal
_SWAPS = (("dh", "z"), ("dh", "d"), ("z", "dh"), ("ch", "sh"), ("dj", "j"), ("th", "t"), ("kh", "h"), ("ch", "kh"), ("gh", "g"), ("g", "gh"), ("g", "j"),
          ("j", "g"), ("q", "g"), ("g", "q"), ("k", "q"), ("c", "k"), ("c", "j"), ("zh", "j"), ("e", "i"), ("o", "u"), ("e", "a"))


class _Lexicon:
    def __init__(self):
        self.loose = defaultdict(lambda: defaultdict(float))
        self.spellings, self.readings, self.size, self.keys = {}, defaultdict(dict), {}, defaultdict(list)
        for line in read_data("arabic.txt").split("\n"):
            native, _, items = line.partition(" ")
            found = {w: int(n) for w, _, n in (x.partition(":") for x in items.split(","))}
            self.spellings[native], self.size[native] = found, sum(found.values())
            self.keys[_key(native, _NATIVE_CLASS)].append(native)
        for native, found in self.spellings.items():
            a = self.root(native)
            for w, n in found.items():
                self.readings[w][a] = self.readings[w].get(a, 0) + n
                self.loose[_loose(w)][a] += n
        self.total = sum(self.size.values())

    def root(self, native):
        """Benali is Ben Ali: a word that begins with "son of" stands for the name after it."""
        rest = native[2:]
        return rest if native.startswith("بن") and len(rest) > 2 and self.size.get(rest, 0) > max(200, self.size.get(native, 0)) else native

    def share(self, native):
        return (self.size.get(native, 0) + 2) / self.total


@lru_cache(maxsize=None)
def lexicon():
    return _Lexicon()


@lru_cache(maxsize=50_000)
def readings(word):
    """({Arabic word: probability}, evidence that the spelling is known: 0 to 1) of a Latin unit."""
    lex = lexicon()
    known = lex.readings.get(word, {})
    akin = lex.loose.get(_loose(word), {})
    if sum(known.values()) < 200 and akin:                      # a rare spelling: what its closest variants stand for
        known = {a: known.get(a, 0) + 0.15 * min(n, 400) for a, n in akin.items()}
    seen = sum(known.values())
    if seen < 5:
        known = dict(known)
        for old, new in _SWAPS:
            if old in word:
                for a, n in lex.loose.get(_loose(word.replace(old, new)), {}).items():
                    known[a] = known.get(a, 0) + 0.05 * min(n, 400)
        seen = sum(known.values())
    trust = seen / (seen + 15)
    if trust < 0.5 and word[:2] in ("al", "el") and len(word) > 5 and readings(word[2:])[1] > trust:           # Elmasri
        return readings(word[2:])
    out = {a: n / seen * trust for a, n in known.items()}
    if trust < 0.95:
        near = {}
        for key in {_key(_DIGRAPH.sub("k", word), _CLASS), _key(word, _CLASS)}:
            for a in lex.keys.get(key, ()):
                value = fit("arab", spelling.clean("arab", a), word)[0]
                if value > 0.3 * len(word):
                    near[lex.root(a)] = lex.share(a) * math.exp(min(value, 30))
        rest = sum(near.values())
        if rest:
            other = 3e-4 * math.exp(min(0.9 * len(word), 30))           # a word that the dictionary lacks would fit about this well
            for a, v in near.items():
                out[a] = out.get(a, 0.0) + (1 - trust) * v / (rest + other)
    return {a: p * (1 - UNKNOWN) for a, p in out.items() if p > 0.002}, trust


@lru_cache(maxsize=50_000)
def arabness(word):
    """0 to 1: how much more frequent a Latin word is in Arabic names than in all names."""
    general = spelling.pack().common.get(word, 0.0)
    if general:
        lex = lexicon()
        return min(1.0, _ARABIC_NAMES * sum(lex.readings.get(word, {}).values()) / lex.total / general)
    found, trust = readings(word)
    return max(trust, 0.4 * sum(found.values()))


_ARABIC_NAMES = 0.08            # share of Arabic names among all names
SURE = 0.4                      # least certainty that both names are Arabic (or Persian, Turkish, Urdu … of Arabic origin)


class Link(NamedTuple):
    a: int
    b: int
    value: float                # log-likelihood ratio: the same Arabic word, or two unrelated ones
    overlap: float              # share of the readings that both spellings have in common
    letters: float              # the same from the letters alone, per letter
    same: bool


@lru_cache(maxsize=100_000)
def link(x, y, native_x, native_y):
    """(value, overlap, letters, same) of two units; either may be in Arabic letters."""
    lex = lexicon()
    if native_x and native_y:
        if x == y:
            return -math.log(lex.share(x)), 1.0, 2.0, True
        return -6.0, 0.0, -1.0, False
    if native_x or native_y:
        a, w = (x, y) if native_x else (y, x)
        letters = fit("arab", spelling.clean("arab", a), w)[0]
        found, trust = readings(w)
        p = found.get(a, 0.0)
        value = math.log(p / lex.share(a)) if p else max(letters - 6 * trust, -8.0) if a not in lex.size else max(min(letters, 2.0) - 6 * trust, -8.0)
        return value, p, letters / max(len(w), 3), False
    letters = spelling.compare(spelling.Piece("latn", x, x), spelling.Piece("latn", y, y))[0] / max(len(x), len(y), 3)
    if x == y:
        return max(surprise(x), 1.0), 1.0, max(letters, 1.0), True
    (p, sure_p), (q, sure_q) = readings(x), readings(y)
    ratio = sum(v * q[a] / lex.share(a) for a, v in p.items() if a in q)
    value = math.log(ratio + (1 - sure_p * sure_q) * math.exp(max(min(letters * 4, 6.0), -8.0)) + 3e-4)      # new words: the letters decide
    return value, sum(min(v, q[a]) for a, v in p.items() if a in q), letters, False


# ------------------------------------------------------------------ whole names

FEATURES = (
    "rules", "rules calibrated", "evidence", "total", "links", "worst", "second worst", "best", "worst overlap", "mean overlap", "worst letters",
    "left short", "left long", "left short own", "left long own", "clash", "clash letters", "moved", "first", "last", "units short", "units long",
    "same", "muhammad", "titles", "number", "known", "native", "exact letters", "rarest", "worst rarity", "sons", "initials", "articles")
_ODDS, _KNOWN = FEATURES.index("evidence"), FEATURES.index("known")
_TITLE = frozenset("""sheikh shaykh shaikh sheik cheikh scheich sayyid sayed syed seyed seyyed sayid said haj hajj hajji haji hadj khan pasha bey beg shah sultan
imam emir amir ayatollah mullah maulana mawlana moulana mirza mir prince king caliph sharif sherif shah of the hazrat qari hafiz agha aga effendi efendi
ustad dr sir von van de ii iii iv i v al el""".split())
MAX_UNITS = 8
_FOREIGN = re.compile("[Α-ϡЀ-ҁҊ-ԯԱ-Ֆա-և\u05d0-\u05eaअ-ह\u0e01-\u0e2e\u3041-\u3096\u30a1-\u30fa\u4e00-\u9fff\uac00-\ud7a3]")
_OTHER_LETTERS = re.compile("[ەێۆڕڵېۍټډړښځڅ]")           # Kurdish writes vowels, Pashto has sounds of its own


class Reading(NamedTuple):
    units: tuple
    native: bool
    sons: int                   # bin, ibn, ould …
    articles: tuple             # 1 for a word with an article
    arabic: float               # how sure it is that the name is Arabic


@lru_cache(maxsize=50_000)
def read(raw):
    """The units of a raw name, or None when it is written in other letters or is not an Arabic name."""
    raw = re.sub("[ʻʼʾʿˈ’‘`´']", "", re.sub(r"\([^)]*\)", " ", raw))
    if _OTHER_LETTERS.search(raw):
        return None
    if any("\u0600" <= c <= "\u06ff" for c in raw):
        if any(c.isalpha() and not "\u0600" <= c <= "\u06ff" for c in raw):
            return None
        words = [spelling.clean("arab", w) for w in spelling.split(raw)]
        units = _native_units(words)[:MAX_UNITS]
        lex = lexicon()
        units, articles = tuple(lex.root(u) for u, _ in units), tuple(a for _, a in units)
        sons = sum(w.translate(_NATIVE) in _NATIVE_SON for w in words)
        sure = sum(1.0 if a in lex.size else 0.3 for a in units) / max(len(units), 1)
        return Reading(units, True, sons, articles, sure) if units else None
    if any(c.isalpha() and spelling.kind_of(c) != "latn" for c in raw):
        return None
    words = words_of(raw)
    if not words:
        return None
    units = _latin_units(words)[:MAX_UNITS]
    units, articles = tuple(u for u, _ in units), tuple(a for _, a in units)
    names = [u for u in units if u not in _TITLE and len(u) > 1]
    sure, left = 0.0, len(names)
    for u in sorted(names, key=lambda u: u not in spelling.pack().common):      # the quick ones first
        sure, left = sure + arabness(u), left - 1
        if sure + left < SURE * len(names):
            break                               # not Arabic, whatever the other words are
    sure = sure / len(names) if names else 0.0
    return Reading(units, False, sum(w in _SON for w in words), articles, sure) if units else None


def link_words(a, b):
    """The best one-to-one pairing of two readings: [Link, ...]."""
    x, y = a.units, b.units
    table = [[link(u, v, a.native, b.native) for v in y] for u in x]
    best = {0: (0.0, ())}
    for i in range(len(x)):
        new = {}
        for mask, (value, path) in best.items():
            if mask not in new or value > new[mask][0]:
                new[mask] = value, path
            for j in range(len(y)):
                v = table[i][j][0]
                if mask >> j & 1 or v < 0.5:
                    continue
                total = value + v - (0.5 if path and j < path[-1].b else 0.0)
                if mask | 1 << j not in new or total > new[mask | 1 << j][0]:
                    new[mask | 1 << j] = total, path + (Link(i, j, *table[i][j]),)
        best = new
    return max(best.values(), key=lambda s: s[0])[1], table


def features(a, b, score, calibrated, odds, numbers):
    """Feature vector (see FEATURES); *score* and *odds* are what the rules and the general model say."""
    links, table = link_words(a, b)
    n, m = len(a.units), len(b.units)
    if n > m:
        a, b, n, m = b, a, m, n
        links = sorted((k._replace(a=k.b, b=k.a) for k in links), key=lambda k: k.a)
        table = [list(r) for r in zip(*table)]
    used_a, used_b = {k.a for k in links}, {k.b for k in links}

    def rest(reading, used):
        left = [u for i, u in enumerate(reading.units) if i not in used]
        plain = [u for u in left if len(u) > 1 and (reading.native or u not in _TITLE)]
        return left, plain

    (left_a, own_a), (left_b, own_b) = rest(a, used_a), rest(b, used_b)
    clash = [table[i][j] for i in range(n) if i not in used_a for j in range(m) if j not in used_b]
    values = sorted(k.value for k in links) or [-5.0]
    ends = {k.a: k.value for k in links}, {k.b: k.value for k in links}

    def is_muhammad(u, native):
        return u == "محمد" if native else readings(u)[0].get("محمد", 0) > 0.4

    rare = [min(-math.log(lexicon().share(a.units[i])) if a.native else surprise(a.units[i]), 14.0) for i in sorted(used_a)]
    known = [1.0 if r.native and u in lexicon().size else 0.0 if r.native else readings(u)[1] for r in (a, b) for u in r.units]
    initials = sum(len(u) == 1 for u in a.units) + sum(len(u) == 1 for u in b.units)
    return [score, calibrated, odds, sum(values) if links else -5.0, len(links), values[0], values[min(1, len(values) - 1)], values[-1],
            min((k.overlap for k in links), default=-1.0), sum(k.overlap for k in links) / max(len(links), 1), min((k.letters for k in links), default=-3.0),
            len(left_a), len(left_b), len(own_a), len(own_b), max((c[0] for c in clash), default=-9.0), max((c[2] for c in clash), default=-4.0),
            sum(p.b > q.b for i, p in enumerate(links) for q in links[i + 1:]),
            min(ends[0].get(0, -5.0), ends[1].get(0, -5.0)), min(ends[0].get(n - 1, -5.0), ends[1].get(m - 1, -5.0)), n, m,
            sum(k.same for k in links),
            sum(is_muhammad(u, a.native) for i, u in enumerate(a.units) if i not in used_a)
            + sum(is_muhammad(u, b.native) for i, u in enumerate(b.units) if i not in used_b),
            len(left_a) + len(left_b) - len(own_a) - len(own_b), numbers, min(known), a.native + b.native,
            sum(k.same for k in links) / max(len(links), 1), max(rare, default=0.0), min(rare, default=0.0), abs(a.sons - b.sons), initials,
            sum(a.articles[k.a] != b.articles[k.b] for k in links)]


def pair(raw_a, raw_b):
    """The readings of two Arabic names that this module can judge, or None."""
    if any(not r.isascii() and "(" not in r and _FOREIGN.search(r) for r in (raw_a, raw_b)):
        return None                             # neither Latin nor Arabic letters: no need to read the other name
    if raw_a > raw_b:                           # one fixed order, so that a swap of the names changes nothing
        raw_a, raw_b = raw_b, raw_a
    a = read(raw_a)
    b = read(raw_b) if a and a.arabic >= SURE else None
    if not b or b.arabic < SURE or a.native and b.native:
        return None
    if any(len(u) == 1 and not r.native for r in (a, b) for u in r.units):
        return None                             # initials
    if min(len(a.units), len(b.units)) == 1 and (max(len(a.units), len(b.units)) > 1 or min(a.arabic, b.arabic) < 0.6):
        return None                             # part of a name
    return a, b


@lru_cache(maxsize=None)
def _trees():
    data = json.loads(read_data("arabic_trees.json"))
    return data["start"], data["trees"]


def log_odds(values):
    """Log-odds that the pair is the same name; for spellings that the dictionary lacks, the general model has a say."""
    odds = run_trees(_trees(), values)
    return 0.8 * odds + 0.2 * values[_ODDS] if values[_KNOWN] < 0.3 else odds


def describe(a, b, odds):
    """Readable notes on the evidence behind the score."""
    def text(x, y, k):
        if x == y:
            return x
        p, q = ({u: 1.0} if native else readings(u)[0] for u, native in ((x, a.native), (y, b.native)))
        common = max((n for n in p if n in q), key=lambda n: p[n] * q[n], default="")
        return f"{x}={y}" + (f" ({common})" if common and k.overlap > 0.1 and not a.native and not b.native else "")

    links = ", ".join(text(a.units[k.a], b.units[k.b], k) for k in link_words(a, b)[0])
    return [f"Arabic words: {links or 'none in common'}", f"Arabic evidence model: log-odds {odds:+.1f}"]
