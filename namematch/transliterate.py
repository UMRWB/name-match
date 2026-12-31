"""Stage 2: script-aware transliteration into Latin tokens with alternative readings.

This module covers Han (Pinyin + Cantonese), Hangul, Cyrillic and every script handled by the generic table.
Indic scripts, Japanese / Korean / Vietnamese readings and foreign names written in Han / kana / Hangul live in
:mod:`namematch.indic`, :mod:`namematch.eastasian` and :mod:`namematch.foreign`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import NamedTuple, Optional

from . import tables
from .metrics import rules
from .normalize import fold_text
from .resources import core, foreign_pack
from .scripts import RAW_SCRIPT, all_script
from .tokens import Alt, Token

_B62 = {c: i for i, c in enumerate("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")}
NON_LATIN = re.compile(r"[^a-z]")


class LogEntry(NamedTuple):
    """One line of the transliteration trace."""
    source: str
    target: str
    method: str


@dataclass
class Transliteration:
    """Result of stage 2.

    ``family`` / ``given`` are set when the script itself defines the roles (Han, Hangul ...); otherwise both are
    ``None`` and stage 4 tries the possible role assignments.
    """
    tokens: list
    family: Optional[list] = None
    given: Optional[list] = None
    given_first: bool = False
    vietnamese: bool = False
    log: list = field(default_factory=list)

    @property
    def structured(self):
        return self.family is not None

    @classmethod
    def with_roles(cls, family, given, **kw):
        tokens = given + family if kw.get("given_first") else family + given
        return cls(tokens, family, given, **kw)


# ------------------------------------------------------------------ character tables

def _table_lookup(codes, table, ch):
    cp = ord(ch)
    if not 0x4E00 <= cp <= 0x9FFF:
        return None
    i = (cp - 0x4E00) * 2
    if codes[i] == "-":
        return None
    return table[_B62[codes[i]] * 62 + _B62[codes[i + 1]]]


@lru_cache(maxsize=None)
def pinyin(ch):
    """Toneless Hanyu Pinyin of one character, or None."""
    d = core()
    return _table_lookup(d["pyCodes"], d["pyTable"], ch)


@lru_cache(maxsize=None)
def jyutping(ch):
    """Toneless Jyutping (Cantonese) of one character, or None."""
    d = core()
    return _table_lookup(d["jpCodes"], d["jpTable"], ch)


@lru_cache(maxsize=None)
def _t2s():
    s = core()["t2s"]
    return str.maketrans(dict(zip(s[::2], s[1::2])))


def simplify(text):
    """Traditional -> simplified Chinese."""
    return text.translate(_t2s())


@lru_cache(maxsize=None)
def _translit_table():
    return {int(k, 16): v for k, _, v in (e.partition("=") for e in core()["translit"].split("|") if e)}


def translit_char(ch):
    return ch if ord(ch) < 128 else _translit_table().get(ord(ch), "")


@lru_cache(maxsize=100_000)
def translit_word(word):
    """ICU-style table transliteration, letters a-z only."""
    return NON_LATIN.sub("", "".join(map(translit_char, word)).lower())


@lru_cache(maxsize=None)
def surnames():
    d = core()
    return frozenset(d["surnames"]), frozenset(d["compound"].split(" "))


@lru_cache(maxsize=None)
def lexicon():
    return {fold_text(k.lower()): v.split(" ") for k, v in core()["lexicon"].items()}


@lru_cache(maxsize=None)
def pinyin_syllables():
    return frozenset(core()["pyTable"])


_HK_INITIAL = re.compile(r"^(gw|kw|ng|b|p|m|f|d|t|n|l|g|k|h|w|z|c|s|j)")
_HK_INITIALS = {"z": "ch", "c": "ch", "j": "y", "gw": "kw", "d": "t", "b": "p", "g": "k"}
_hk_final = rules(
    (r"^oeng$", "eung"), (r"^oek$", "euk"), (r"^eoi$", "ui"), (r"^eon$", "un"), (r"^eot$", "ut"), (r"^oe$", "eu"),
    (r"^aa", "a"), (r"^ou$", "o"))


@lru_cache(maxsize=None)
def hong_kong(jp):
    """Jyutping -> Hong Kong style romanisation (zoeng -> cheung, daai -> tai)."""
    m = _HK_INITIAL.match(jp)
    initial = m.group() if m else ""
    final = _hk_final(jp[len(initial):])
    initial = _HK_INITIALS.get(initial, initial)
    if initial == "y" and final.startswith("y"):
        initial = ""
    if not initial and final[:1] in ("i", "u") and jp[0] == "j":
        initial = "y"
    return initial + final


@lru_cache(maxsize=None)
def syllables():
    """Pinyin, Jyutping and Hong Kong syllables, in a stable order (dict used as an ordered set)."""
    d = core()
    out = dict.fromkeys(s for s in d["pyTable"] if len(s) > 1)
    for s in d["jpTable"]:
        for x in (hong_kong(s), s):
            if len(x) > 1:
                out[x] = None
    return out


@lru_cache(maxsize=100_000)
def segment(s):
    """Split concatenated syllables (weiming -> wei, ming) into the fewest pieces; None if impossible."""
    n = len(s)
    if not 4 <= n <= 24:
        return None
    inventory = syllables()
    best = [()] + [None] * n
    for i in range(1, n + 1):
        for j in range(max(0, i - 7), i):
            if best[j] is not None and s[j:i] in inventory and (best[i] is None or len(best[j]) + 1 < len(best[i])):
                best[i] = best[j] + (s[j:i],)
    return best[n] if best[n] and len(best[n]) >= 2 else None


@lru_cache(maxsize=50_000)
def is_pinyin(word):
    """The word consists of one or more Pinyin syllables."""
    inventory = pinyin_syllables()
    reachable = [True] + [False] * len(word)
    for i in range(1, len(word) + 1):
        reachable[i] = any(reachable[j] and word[j:i] in inventory for j in range(max(0, i - 6), i))
    return reachable[-1] and bool(word)


# ------------------------------------------------------------------ Han

def _han_token(chars, family, cfg):
    d = core()
    simple = simplify(chars)
    reading = d["surnameReading"]
    if family and (chars in reading or simple in reading):
        py = reading.get(chars) or reading[simple]
    else:
        py = "".join((family and reading.get(c)) or pinyin(c) or translit_char(c).lower() for c in chars)
    alts = []
    if cfg.use_cantonese:
        jp = [jyutping(c) for c in chars]
        if all(jp):
            alts.append(Alt("yue", "".join(map(hong_kong, jp)), cfg.alt_weight - 0.01))
    if family and cfg.use_surname_variants:
        variants = d["surnameVariants"]
        alts += [Alt("var", v, cfg.alt_weight) for v in variants.get(chars) or variants.get(simple) or ()]
    return Token(NON_LATIN.sub("", py), alts, src="han", native=chars)


def han(tokens, cfg):
    if "·" in tokens:
        parts = [p.replace(" ", "") for p in re.split(r"\s*·\s*", " ".join(tokens)) if p]
        toks = [_han_token(p, False, cfg) for p in parts]
        return Transliteration(toks, log=[LogEntry(
            "·".join(parts), " ".join(t.text for t in toks),
            "Han transliterated foreign name (given-first, no surname mode)")])
    single, compound = surnames()

    def known(chars):
        return chars in single or chars in compound or simplify(chars) in single or simplify(chars) in compound

    family, given = "", "".join(tokens)
    if len(tokens) > 1:
        if known(tokens[0]):
            family, given = tokens[0], "".join(tokens[1:])
    elif len(given) >= 3 and known(given[:2]):
        family, given = given[:2], given[2:]
    elif known(given[0]):
        family, given = given[0], given[1:]
    fam = [_han_token(family, True, cfg)] if family else []
    giv = [_han_token(c, False, cfg) for c in given]
    how = f'surname "{family}" via surname-mode reading' if family else "no surname detected"
    return Transliteration.with_roles(fam, giv, log=[LogEntry(
        f"{family} | {given}", "".join(t.text for t in fam) + " | " + " ".join(t.text for t in giv),
        f"surname-aware Pinyin ({how})" + (" + Jyutping/HK candidate" if cfg.use_cantonese else ""))])


# ------------------------------------------------------------------ Hangul (Revised Romanization)

def romanize_hangul(syllable):
    c = ord(syllable) - 0xAC00
    if not 0 <= c <= 11171:
        return translit_char(syllable).lower()
    return tables.HANGUL_INITIALS[c // 588] + tables.HANGUL_VOWELS[c % 588 // 28] + tables.HANGUL_FINALS[c % 28]


def korean_alts(s, cfg):
    """Common non-standard spellings of a romanised Korean syllable."""
    initial = re.sub("^j", "ch", re.sub("^b", "p", re.sub("^d", "t", re.sub("^g", "k", s))))
    options = (s.replace("eo", "u"), s.replace("eo", "o"), s.replace("eu", "u"), initial,
               re.sub("i$", "ee", re.sub("u$", "oo", s)))
    return [Alt("ko", x, cfg.alt_weight - 0.02) for x in dict.fromkeys(options) if x != s]


def korean_surname_token(family, cfg, fold=""):
    spellings = core()["koSurnames"].get(family, "").split() or ["".join(map(romanize_hangul, family))]
    alts = [Alt("var", x, cfg.alt_weight) for x in spellings[1:]] + korean_alts(spellings[0], cfg)
    return Token(spellings[0], alts, src="hangul", native=family, fold=fold)


def hangul(tokens, cfg):
    """Plain Hangul route, used when the Korean fold channel is switched off."""
    if len(tokens) == 1:
        family, given = tokens[0][0], tokens[0][1:]
    else:
        family, given = tokens[0], "".join(tokens[1:])
    fam = [korean_surname_token(family, cfg)]
    giv = []
    for c in given:
        r = romanize_hangul(c)
        giv.append(Token(r, korean_alts(r, cfg), src="hangul", native=c))
    return Transliteration.with_roles(fam, giv, log=[LogEntry(
        f"{family} | {given}", fam[0].text + " | " + " ".join(t.text for t in giv),
        "Hangul → Revised Romanization (algorithmic) + surname table")])


# ------------------------------------------------------------------ Cyrillic

_CYRILLIC_VOWELS = frozenset("аеёєиіїоуўыэюяәөүұӣӯъь")
_CYRILLIC_WORD = re.compile("[\u0400-\u04ff]+")
_CYRILLIC_ENDINGS = {
    "ий": ["y", "iy", "ii", "ij", "i", "yi"], "ый": ["y", "yi", "iy", "yj", "ij"], "ій": ["iy", "ii", "ij", "i", "y"]}
_MAX_READINGS = 48


@lru_cache(maxsize=50_000)
def cyrillic_readings(word):
    """Romanisations of a Cyrillic word under several systems (BGN, ISO 9, GOST, national standards)."""
    if not _CYRILLIC_WORD.fullmatch(word):
        return ()
    ch = word.lower()
    n = len(ch)

    def initial_e(i):
        return i == 0 or ch[i - 1] in _CYRILLIC_VOWELS

    options = []
    for i, c in enumerate(ch):
        if c == "е":
            options.append(["ye", "e", "ie", "je"] if initial_e(i) else ["e"])
        else:
            options.append(list(tables.CYRILLIC_READINGS.get(c) or [translit_char(c).lower()]))
    if n >= 3:
        ending = ch[-2:]
        if ending in _CYRILLIC_ENDINGS:
            options[-2:] = [list(_CYRILLIC_ENDINGS[ending])]
        elif ending in ("ов", "ев", "ёв"):
            options[-1] = ["v", "w", "ff", "f"]
    size = 1
    for o in options:
        size *= len(o)
    while size > _MAX_READINGS:       # drop the least common reading of the most ambiguous (right-most) letter
        longest = max(range(len(options)), key=lambda i: (len(options[i]), i))
        size = size // len(options[longest]) * (len(options[longest]) - 1)
        options[longest].pop()
    results = [""]
    for o in options:
        results = [r + x for r in results for x in o]
    if re.search("[ўғҳқ]", ch):       # Uzbek: one deterministic reading that the cap above cannot trim away
        uz = "".join(("ye" if initial_e(i) else "e") if c == "е"
                     else tables.UZBEK_LATIN[c] if c in tables.UZBEK_LATIN
                     else (tables.CYRILLIC_READINGS.get(c) or [translit_char(c).lower()])[0] for i, c in enumerate(ch))
        results += [uz, re.sub("(?<=[aeiou])ye", "e", re.sub("^ye", "e", uz))]
    return tuple(x for x in dict.fromkeys(results) if x)


def _cyrillic_alts(word, main):
    return [Alt("cyr", x, 0.99) for x in cyrillic_readings(word) if x != main]


#: cross-system Slavic fold
slavic_fold = rules(
    (r"x", "ks"), (r"shch|schch|sch|shh", "W"), (r"zh|dzh", "Z"), (r"(^|[^a-z])j", r"\1Z"), (r"(y|i|j)a", "a"),
    (r"(y|i|j)u", "u"), (r"(y|i|j)e", "e"), (r"(y|j)o", "o"), (r"kh|ch|h", "H"), (r"ts|tz|tc|c", "C"), (r"w", "v"),
    (r"(iy|ij|ii|yi|yj|y|i|j)$", "I"), (r"(ov|off|of)$", "OV"), (r"(ev|eff|ef)$", "EV"), (r"y", "i"), (r"(.)\1+", r"\1"))

_polish = rules(
    (r"szcz", "shch"), (r"cz", "ch"), (r"sz", "sh"), (r"rz", "zh"), (r"^j(?=[aeo])", "y"), (r"(c|ch|h)[uyi]k$", r"\1k"),
    (r"ck$", "k"), (r"(sk|ck|zk)([iy]|ij|iy|yi)$", r"\1y"))


@lru_cache(maxsize=200_000)
def latin_slavic_fold(s):
    """Slavic fold for spellings that are already Latin (Polish, Czech, German conventions)."""
    return slavic_fold(_polish(s))


# ------------------------------------------------------------------ generic scripts

_LEARNED = {"Arabic": "arab", "Hebrew": "hebr", "Cyrillic": "cyrl"}


def _learned(token, script, cfg):
    """Add the learned dictionary spellings and mark the token for the learned letter model."""
    kind = _LEARNED.get(script)
    if not kind or " " in token.native or not (cfg.use_letter_dictionary or cfg.use_letter_model):
        return token
    from .spelling import guess             # that module needs this one
    known = {r.text for r in token.readings}
    hit = (foreign_pack().word(kind, token.native) or [(s, 1) for s in guess(kind, token.native)]) if cfg.use_letter_dictionary else None
    extra = [Alt("dict", s, cfg.dictionary_weight) for s, _ in hit or () if s not in known]
    return Token(token.text, extra + list(token.alts), src=token.src, native=token.native, abjad=token.abjad, fold="foreign",
                 kind=kind)


def generic(tokens, primary, cfg):
    """Cyrillic, Arabic, Greek, Hebrew, Thai, kana ...: name lexicon first, then the ICU-style table."""
    out, log = [], []
    abjad = primary in ("Arabic", "Hebrew")
    words = lexicon() if cfg.use_lexicon else {}
    i = 0
    while i < len(tokens):
        native = tokens[i]
        pair = " ".join(tokens[i:i + 2])
        i += 1
        if i < len(tokens) and pair in words:
            hit, native = words[pair], pair
            i += 1
        elif native in words:
            hit = words[native]
        elif primary == "Arabic" and native.startswith("ال") and native[2:] in words:
            hit = words[native[2:]] + ["al" + words[native[2:]][0]]
        else:
            hit = None
        plain = translit_word(native)
        if not plain and not hit:
            continue
        if hit:
            alts = [Alt("lex", x, cfg.alt_weight) for x in hit[1:]]
            if cfg.use_slavic:
                alts += _cyrillic_alts(native, hit[0])
            if plain and plain != hit[0]:
                alts.append(Alt("icu", plain, cfg.alt_weight - 0.03))
            out.append(_learned(Token(hit[0], alts, src="lexicon", native=native, abjad=abjad), primary, cfg))
            log.append(LogEntry(native, hit[0] + (f" (+{', '.join(a.text for a in alts)})" if alts else ""),
                                "name lexicon (curated) + ICU-style table"))
        else:
            out.append(_learned(Token(plain, _cyrillic_alts(native, plain) if cfg.use_slavic else (), src="icu",
                                      native=native, abjad=abjad), primary, cfg))
            log.append(LogEntry(native, plain, "kana → Hepburn-style (ICU-style table)" if primary in ("Hiragana", "Katakana")
                                else f"ICU-style transliteration table ({primary})"))
    return Transliteration(out, log=log)


_TURKIC_ENDING = re.compile(r"(?:[oe]v|[oe]va|yev|yeva|zade|zoda|zada|oglu|ogli|qizi|l[iı]|[oe]vich|[oe]vna)$")
_AZERBAIJANI = str.maketrans({"ə": "a", "c": "j", "ç": "ch", "ş": "sh", "x": "kh", "q": "g", "ğ": "gh", "ı": "i"})


def _turkic_latin(words):
    """Azerbaijani and Uzbek Latin spellings with their English equivalents: Cəfərov -> Jafarov, Xolmatov -> Kholmatov."""
    azerbaijani = any("ə" in w for w in words)
    if not azerbaijani and not any(_TURKIC_ENDING.search(w) and re.search("[xq]|^j|^c[aeiou]", w) for w in words):
        return {}
    out = {}
    for w in words:
        if azerbaijani:
            forms = {w.translate(_AZERBAIJANI), w.translate(_AZERBAIJANI).replace("gh", "g").replace("j", "dzh")}
        else:
            uzbek = w.replace("x", "kh").replace("q", "k")
            forms = {uzbek, re.sub(r"(?<!z)h", "kh", uzbek.replace("kh", "h")), uzbek.replace("j", "zh")}
            forms |= {f.replace("o", "a", f.count("o") - bool(re.search("ova?$", f))) for f in tuple(forms)}
        out[w] = sorted(NON_LATIN.sub("", translit_word(f) or f) for f in forms)
    return out


def latin(tokens, clean, cfg):
    turkic = _turkic_latin(tokens) if cfg.use_latin_slavic else {}
    if turkic:
        toks = []
        for w in tokens:
            text = NON_LATIN.sub("", translit_word(w) or w) or w
            if not text.isdigit():
                toks.append(Token(text, [Alt("turkic", f, cfg.alt_weight) for f in turkic[w]], src="latin"))
        return Transliteration(toks, log=[LogEntry(clean, " ".join("/".join(r.text for r in t.readings) for t in toks),
                                                   "Azerbaijani / Uzbek Latin spelling (ə→a, c→j, x→kh, q→g/k …)")])
    if clean.isascii():
        toks = [Token(NON_LATIN.sub("", w) or w, src="latin") for w in tokens]
        toks = [t for t in toks if not t.text.isdigit()]
        return Transliteration(toks, log=[LogEntry(clean, clean, "Latin — no transliteration needed")])
    toks = [Token(translit_word(w) or w, src="latin") for w in tokens]
    return Transliteration(toks, log=[LogEntry(clean, " ".join(t.text for t in toks),
                                               "ICU-style diacritic/ligature fold (ß→ss, ø→o …)")])


def merge_prefixes(tokens, cfg):
    """Attach surname prefixes (al-, van, von ...) to the next token, keeping the bare form as an alternative."""
    out, i = [], 0
    while i < len(tokens):
        t = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        vietnamese_van = t.text == "van" and i > 0 and tokens[0].text in tables.VIETNAMESE_SURNAMES
        if nxt and t.text in tables.PREFIXES and not t.alts and t.src != "han" and not vietnamese_van:
            alts = [Alt("prefix", nxt.text, cfg.alt_weight)] + [Alt(a.channel, t.text + a.text, a.weight) for a in nxt.alts]
            out.append(Token(t.text + nxt.text, alts, src=nxt.src, abjad=nxt.abjad))
            i += 2
        else:
            out.append(t)
            i += 1
    return out


def transliterate(norm, cfg):
    """Route a normalised name to the transliterator of its script."""
    from . import eastasian, indic
    tokens, primary = norm.tokens, norm.primary
    if not tokens:
        return Transliteration([])
    if primary == "Han" and all(all_script(t, ("Han",), "·") for t in tokens):
        res = han(tokens, cfg)
    elif cfg.use_indic and indic.single_script(tokens):
        res = indic.transliterate(tokens, indic.single_script(tokens), cfg)
    elif primary == "Hangul":
        res = (eastasian.hangul if cfg.use_han_readings else hangul)(tokens, cfg)
    elif primary == "Latin":
        res = latin(tokens, norm.clean, cfg)
    else:
        res = generic(tokens, primary, cfg)
        if any(RAW_SCRIPT[c] == "Han" for t in tokens for c in t):
            res.log.append(LogEntry("", "", "mixed script content present"))
    if cfg.drop_particles:
        res.tokens = [t for t in res.tokens if t.text not in tables.PARTICLES]
    if not res.structured:
        res.tokens = merge_prefixes(res.tokens, cfg)
    return res
