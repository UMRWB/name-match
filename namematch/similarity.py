"""Stage 3: similarity of two tokens and of two token lists."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

from . import eastasian, foreign, indic, tables
from .metrics import dialect_fold, jaro_winkler, metaphone_match, rules, skeleton
from .normalize import fold_marks
from .resources import core, name_pack
from .scripts import MAJOR, SCRIPT, strip_marks
from .tokens import Token, join_tokens
from .transliterate import latin_slavic_fold, pinyin_syllables, segment, slavic_fold, translit_word


class Sim(NamedTuple):
    """Similarity of two tokens and the rule that explains it."""
    score: float
    rule: str
    via: str = ""


class Pair(NamedTuple):
    """Two aligned tokens."""
    a: str
    b: str
    score: float
    rule: str
    via: str


_ZERO = Sim(0.0, "none")
_EXACT = Sim(1.0, "exact")


# ------------------------------------------------------------------ knowledge lookups

@lru_cache(maxsize=None)
def nicknames():
    links = {}
    for name, others in core()["nicknames"].items():
        for other in others.split(" "):
            links.setdefault(name, set()).add(other)
            links.setdefault(other, set()).add(name)
    return links


@lru_cache(maxsize=None)
def _slavic_groups():
    groups = {}
    for i, line in enumerate(tables.SLAVIC_NAMES):
        for word in line.split():
            groups.setdefault(word, set()).add(i)
    return groups


def slavic_equivalent(x, y):
    groups = _slavic_groups()
    a, b = groups.get(x), groups.get(y)
    return bool(a and b and not a.isdisjoint(b))


_indonesian = rules((r"oe", "u"), (r"dj", "j"), (r"tj", "c"), (r"sj", "sy"), (r"nj", "ny"), (r"ch", "kh"), (r"(.)\1+", r"\1"))
_JAVANESE_O = re.compile(r"(dr|tr|r|m|n|w|s|t|y)o$")
_FINAL_A = re.compile(r"[^aeiou]a$")
_ONSET = re.compile(r"(kh|sh|ch)(.{4,})")
_MUHAMMAD = re.compile(r"(md|mhd|mhmd|mohd|muhd|moh|mohamm?[ae]da?|muhamm?[ae]da?|mohmm?[ae]da?|muhmm?[ae]da?|mohamm?[ae]d|"
                       r"mahamm?[ae]da?|mohamed|muhamed|mohmad|mehmet|muhammed)")


def _javanese_shift(o, a):
    """Hendro / Hendra, Purnomo / Purnama: every o of one spelling is an a in the other."""
    return (len(o) == len(a) and bool(_JAVANESE_O.search(o)) and bool(_FINAL_A.search(a))
            and _indonesian(o.replace("o", "a")) == _indonesian(a))


def _onset_confusion(x, y):
    """kh / sh / ch swapped on an otherwise identical stem (Shaled / Khaled)."""
    a, b = _ONSET.fullmatch(x), _ONSET.fullmatch(y)
    return bool(a and b and a[1] != b[1] and (a[2] == b[2] or dialect_fold(a[2]) == dialect_fold(b[2])))


def _elided(x, y):
    """The shorter word drops 1-4 inner letters of the longer one (Yuliastanti / Yulianti)."""
    s, longer = (x, y) if len(x) <= len(y) else (y, x)
    if not 1 <= len(longer) - len(s) <= 4 or len(s) < 6 or s[:3] != longer[:3] or s[-3:] != longer[-3:]:
        return False
    rest = iter(longer)
    return all(ch in rest for ch in s)


@lru_cache(maxsize=100_000)
def _muhammad_spelling(text):
    return bool(_MUHAMMAD.fullmatch(text))


def is_muhammad(t):
    return not t.initial and (_muhammad_spelling(t.text) or (t.text == "mo" and t.src == "indic"))


# ------------------------------------------------------------------ name reference pack

@lru_cache(maxsize=100_000)
def pack_key(text):
    """Spelling as it is stored in the name reference pack."""
    s = text.lower()
    if s.isascii():
        return translit_word(s)
    found = {SCRIPT[c] for c in s if MAJOR[c] == "L"}
    if not found:
        return ""
    script = found.pop() if len(found) == 1 else None
    if script == "Latin":
        return translit_word(s)
    if script in ("Cyrillic", "Greek", "Armenian", "Georgian", "Hebrew"):
        return "".join(c for c in strip_marks(s) if MAJOR[c] in "LN")
    if script == "Arabic":
        return "".join(c for c in "".join(fold_marks(c, SCRIPT[c]) for c in s) if MAJOR[c] == "L" and c != "\u0640")
    return "".join(c for c in s if MAJOR[c] in "LM")


def _pack_keys(t):
    if t._pack_keys is None:
        keys = {}
        # Chinese and Korean syllables are too short and ambiguous for the pack; their own channels handle them.
        if t.src not in ("han", "hangul"):
            texts = [t.native] if t.native and not t.native.isascii() else []
            texts += [r.text for r in t.readings if r.channel not in ("yue", "ko")]
            for x in texts:
                k = pack_key(x)
                if len(k) >= (4 if k.isascii() else 3):
                    keys[k] = None
        t._pack_keys = tuple(keys)
    return t._pack_keys


def pack_equivalent(a, b):
    """'x≈y' when some spellings of the two tokens belong to the same name class, else None."""
    keys_b = _pack_keys(b)
    if not keys_b:
        return None
    pack = name_pack()
    for x in _pack_keys(a):
        cx = pack.lookup(x)
        if cx:
            for y in keys_b:
                if x != y and not cx.isdisjoint(pack.lookup(y)):
                    return f"{x}≈{y}"
    return None


# ------------------------------------------------------------------ token similarity

_CHANNELS = {"indic": indic.similarity, "japanese": eastasian.japanese_similarity, "korean": eastasian.korean_similarity,
             "loan": eastasian.loan_similarity, "foreign": foreign.similarity}


class TokenScorer:
    """Scores token pairs under one configuration, with a cache."""

    def __init__(self, cfg, cache_size=500_000):
        self.cfg = cfg
        self._cache = {}
        self._cache_size = cache_size
        self._strings = lru_cache(maxsize=cache_size)(self._string_similarity)

    def _string_similarity(self, x, y, surname):
        """(score, rule) of two Latin strings."""
        c = self.cfg
        if x == y:
            return 1.0, "exact"
        pinyins = pinyin_syllables()
        distinct = x in pinyins and y in pinyins     # two different valid Pinyin syllables = two different morphemes
        jw = jaro_winkler(x, y)
        best = jw ** c.sharpness
        rule = "jaro-winkler"
        if distinct:
            best, rule = min(best, c.syllable_cap), "jaro-winkler (distinct syllables)"
        if best <= 0:
            rule = "none"

        def offer(score, name):
            nonlocal best, rule
            if score > best:
                best, rule = score, name

        if len(x) == 1 or len(y) == 1:
            if len(x) != len(y) and x[:1] == y[:1]:
                offer(c.surname_initial_score if surname else c.initial_score, "initial")
        if c.use_slavic and not surname and slavic_equivalent(x, y):
            offer(c.slavic_name_score, "slavic-name-variant")
        if c.use_nicknames and y in nicknames().get(x, ()):
            offer(c.nickname_score, "nickname")
        if not distinct and c.use_phonetic and len(x) >= 4 and len(y) >= 4 and jw >= 0.8 and metaphone_match(x, y):
            offer(c.phonetic_score, "phonetic (Double Metaphone)")
        if c.use_dialect_fold and len(x) >= 2 and len(y) >= 2:
            fx, fy = dialect_fold(x), dialect_fold(y)
            if fx == fy:
                offer(c.fold_score, "dialect-fold")
            elif not distinct and len(fx) >= 3 and len(fy) >= 3:
                offer(jaro_winkler(fx, fy) ** c.sharpness * 0.95, "dialect-fold~")
        if len(x) >= 5 and len(y) >= 5:
            if c.use_indonesian and best < c.indonesian_score:
                if _indonesian(x) == _indonesian(y):
                    offer(c.indonesian_score, "indonesian-javanese fold")
                elif _javanese_shift(x, y) or _javanese_shift(y, x):
                    offer(c.indonesian_score, "indonesian-javanese fold (-o/-a)")
            if c.use_onset_confusion and best < c.onset_score and _onset_confusion(x, y):
                offer(c.onset_score, "onset confusion (kh/sh/ch)")
            if c.use_elision and best < c.elision_score and _elided(x, y):
                offer(c.elision_score, "syllable elision")
        return best, rule

    def __call__(self, a, b, surname=False):
        """Similarity of two tokens over all their readings."""
        key = (a.key, b.key, surname)
        hit = self._cache.get(key)
        if hit is None:
            hit = self._token_similarity(a, b, surname)
            if len(self._cache) >= self._cache_size:
                self._cache.clear()
            self._cache[key] = hit
        return hit

    def _token_similarity(self, a, b, surname):
        c = self.cfg
        if c.use_muhammad and is_muhammad(a) and is_muhammad(b):
            return Sim(0.96, "Muhammad abbreviation / spelling variants", f"{a.text}~{b.text}")
        if a.native and a.native == b.native:
            return Sim(1.0, "exact", "same native spelling")
        best, pair, rule = 0.0, None, "none"
        for x in a.readings:
            for y in b.readings:
                if x.channel == "cyr" and y.channel == "cyr" and x.text != y.text:
                    continue
                weight = min(x.weight, y.weight)
                if weight <= best:
                    continue
                score, name = self._strings(x.text, y.text, surname)
                if score * weight > best + 1e-9:
                    best, rule, pair = score * weight, name, (x, y)
        via = ""
        if pair and (pair[0].channel or pair[1].channel):
            x, y = pair
            via = "alt:" + "/".join(filter(None, (x.channel, y.channel))) + f" {x.text}~{y.text}"
        long3 = len(a.text) >= 3 and len(b.text) >= 3
        if (a.abjad or b.abjad) and long3 and c.skeleton_score > best:
            sk = skeleton(a.text)
            if len(sk) >= 2 and sk == skeleton(b.text):
                best, rule, via = c.skeleton_score, "consonant-skeleton", sk
        cyrillic = a.cyrillic or b.cyrillic
        if c.use_slavic and cyrillic and best < c.slavic_fold_score and len(a.text) >= 4 and len(b.text) >= 4:
            hit = next(((x.text, y.text) for x in a.readings for y in b.readings
                        if slavic_fold(x.text) == slavic_fold(y.text)), None)
            if hit:
                best, rule, via = c.slavic_fold_score, "slavic-fold", "~".join(hit)
        if (c.use_latin_slavic and not cyrillic and best < c.latin_slavic_score and len(a.text) >= 5 and len(b.text) >= 5
                and a.src != "han" and b.src != "han"):
            fold = next((x for x in dict.fromkeys(latin_slavic_fold(r.text) for r in a.readings)
                         for r in b.readings if x == latin_slavic_fold(r.text)), None)
            if fold and a.text != b.text:
                best, rule, via = c.latin_slavic_score, "slavic-fold (Latin↔Latin)", fold
        for channel in {a.fold: 0, b.fold: 0}:
            if channel:
                r = _CHANNELS[channel](a, b, c)
                if r and r[0] > best:
                    best, rule, via = r
        if c.use_name_pack and best < c.pack_score:
            pinyins = pinyin_syllables()
            if not (a.text in pinyins and b.text in pinyins):
                hit = pack_equivalent(a, b)
                if hit:
                    best, rule, via = c.pack_score, "name-pack", hit
        return Sim(best, rule, via)


# ------------------------------------------------------------------ list similarity

class TokenList:
    """The surname or given-name tokens of one role hypothesis, with their written variants."""
    __slots__ = ("tokens", "variants")

    def __init__(self, tokens, given, cfg):
        self.tokens = list(tokens)
        self.variants = []
        if self.tokens:
            self.variants.append((self.tokens, "as written"))
            if len(self.tokens) >= 2:
                self.variants.append(([join_tokens(self.tokens, cfg.alt_weight)], "joined"))
            elif given and self.tokens[0].src != "han":
                parts = segment(self.tokens[0].text)
                if parts:
                    self.variants.append(([Token(p, src="latin") for p in parts], f"syllable-split ({' '.join(parts)})"))

    def __len__(self):
        return len(self.tokens)


class Component:
    """Score of one name component (surname or given name) with its token alignment."""
    __slots__ = ("score", "variant", "note", "_rows", "_unmatched", "extra", "_flip")

    def __init__(self, score, variant="", rows=(), unmatched=(), extra=0, flip=False, note=""):
        self.score, self.variant, self.note = score, variant, note
        self._rows, self._unmatched, self.extra, self._flip = rows, unmatched, extra, flip

    @property
    def pairs(self):
        return [Pair(y.text, x.text, *r) if self._flip else Pair(x.text, y.text, *r) for x, y, r in self._rows]

    @property
    def unmatched(self):
        return [t.text for t in self._unmatched]

    def similarities(self):
        """(token, token, Sim) triples, without building the readable pairs."""
        return self._rows

    def to_dict(self):
        return {"score": self.score, "variant": self.variant, "pairs": [p._asdict() for p in self.pairs],
                "unmatched": self.unmatched, **({"note": self.note} if self.note else {})}


def _align(la, lb, surname, sim, cfg):
    """Monge-Elkan over two token lists: (score, rows, unmatched, extra, flipped)."""
    flip = len(la) > len(lb)
    short, longer = (lb, la) if flip else (la, lb)
    matrix = [[sim(y, x, surname) if flip else sim(x, y, surname) for y in longer] for x in short]
    chosen = []
    if len(longer) == 1:
        chosen.append((0, 0))
    elif cfg.assignment == "classic":
        for i, row in enumerate(matrix):
            chosen.append((i, max(range(len(row)), key=lambda j: row[j].score)))
    else:
        cells = [(i, j) for i in range(len(short)) for j in range(len(longer))]
        cells.sort(key=lambda c: -matrix[c[0]][c[1]].score)
        ui, uj = set(), set()
        for i, j in cells:
            if i not in ui and j not in uj:
                ui.add(i)
                uj.add(j)
                chosen.append((i, j))
    total = 0.0
    for i, j in chosen:
        total += matrix[i][j].score
    score = total / len(short)
    extra = len(longer) - len(short)
    if extra:
        score *= max(0.0, 1 - cfg.missing_token_penalty * extra)
    return score, short, longer, matrix, chosen, flip


def compare_lists(la, lb, surname, sim, cfg):
    """Best score over the written variants of two token lists; None when both are empty."""
    if not la.tokens and not lb.tokens:
        return None
    if not la.tokens or not lb.tokens:
        return Component(cfg.missing_credit, "—", note=f"component missing on one side → credit {cfg.missing_credit:g}")
    best, label = None, ""
    for ta, na in la.variants:
        for tb, nb in lb.variants:
            r = _align(ta, tb, surname, sim, cfg)
            if best is None or r[0] > best[0]:
                best, label = r, na if na == nb else f"{na} × {nb}"
    score, short, longer, matrix, chosen, flip = best
    used = {j for _, j in chosen}
    return Component(score, label, [(short[i], longer[j], matrix[i][j]) for i, j in chosen],
                     [t for j, t in enumerate(longer) if j not in used], len(longer) - len(short), flip)
