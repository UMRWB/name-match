"""Indic scripts: rule-based Brahmic transliteration and the Indian-name fold.

Covers Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada and Malayalam: schwa deletion for the
northern scripts, homorganic nasals, initials written as letter names (ए. के. = A. K.) and a fold key that ignores
romanisation noise (aa/a, ee/i, bh/b, v/w, sh/s ...).
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from . import tables
from .metrics import jaro, rules
from .scripts import INDIC_SCRIPTS, RAW_SCRIPT
from .tokens import Alt, Token

_BLOCK = {"Devanagari": 0x900, "Bengali": 0x980, "Gurmukhi": 0xA00, "Gujarati": 0xA80, "Oriya": 0xB00, "Tamil": 0xB00,
          "Telugu": 0xC00, "Kannada": 0xC80, "Malayalam": 0xD00}
_SOUTH = ("Tamil", "Telugu", "Kannada", "Malayalam")
_LABIAL = re.compile(r"[pbm]")
_NUKTA_FINAL = re.compile(r"(kh|gh|dh|ph|jh|th|k|g|j|d|p|y|r|b)$")
_CONFUSABLE_INITIAL = {"p": "b", "b": "p", "k": "g", "g": "k", "t": "d", "d": "t", "e": "a", "c": "s", "s": "c"}
_CONFUSABLE_AKSHARA = {"p": "b", "b": "p", "k": "g", "g": "k", "t": "d", "d": "t", "e": "a", "a": "e", "o": "a", "c": "sj",
                       "s": "cj", "j": "cs", "v": "w", "w": "v"}


def single_script(tokens):
    """The Indic script shared by all characters of *tokens*, or None."""
    found = {RAW_SCRIPT[c] for t in tokens for c in t}
    script = next(iter(found)) if len(found) == 1 else None
    return script if script in INDIC_SCRIPTS else None


class _Akshara:
    """One orthographic syllable: consonant cluster + vowel + optional nasal / visarga."""
    __slots__ = ("cons", "vowel", "inherent", "virama", "base", "size", "nasal", "coda")

    def __init__(self, cons, vowel, inherent=False, base=None):
        self.cons, self.vowel, self.inherent, self.base = cons, vowel, inherent, base
        self.virama = self.nasal = False
        self.size = 1
        self.coda = ""


def _aksharas(word, script):
    tamil, bengali = script == "Tamil", script == "Bengali"
    start = _BLOCK[script]
    vowels = tables.TAMIL_VOWELS if tamil else tables.INDIC_VOWELS
    consonants = tables.TAMIL_CONSONANTS if tamil else tables.INDIC_CONSONANTS
    signs = tables.TAMIL_VOWEL_SIGNS if tamil else tables.INDIC_VOWEL_SIGNS
    virama, nasals, visarga = (0xCD, (0x82,), 0x83) if tamil else (0x4D, (0x01, 0x02), 0x03)
    units, geminate, cluster = [], False, False
    word = unicodedata.normalize("NFC", word)
    if bengali:
        # ওয় (o + ya with nukta) is the glide w: ওয়াদুদ = Wadud
        word = word.replace("\u0993\u09af\u09bc", "\ue000").replace("\u0993\u09df", "\ue000")
    for ch in word:
        cp = ord(ch)
        if ch == "\ue000":
            units.append(_Akshara("w", "a", True, 0x2F))
            cluster = False
            continue
        if script == "Malayalam" and cp in tables.MALAYALAM_CHILLU:
            units.append(_Akshara(tables.MALAYALAM_CHILLU[cp], ""))
            continue
        off = cp - start
        cur = units[-1] if units else None
        if not 0 <= off <= (0xFF if tamil else 0x7F):
            continue
        if off in vowels:
            units.append(_Akshara("", vowels[off]))
            cluster = False
        elif off in consonants:
            c = consonants[off]
            if off == 0x2F and script in ("Bengali", "Oriya"):
                c = "j"
            if geminate:
                c, geminate = c + c, False
            if cluster and cur and cur.virama:
                cur.cons += "y" if bengali and off == 0x2F else c
                cur.size += 1
                cur.vowel, cur.inherent, cur.virama = "a", True, False
                cluster = False
            else:
                units.append(_Akshara(c, "a", True, off))
        elif off == 0x3C and cur and cur.cons:                      # nukta
            if bengali and cur.base == 0x2F:
                cur.cons = re.sub("j$", "y", cur.cons)
            else:
                m = _NUKTA_FINAL.search(cur.cons)
                if m and m.group() in tables.NUKTA:
                    cur.cons = cur.cons[:m.start()] + tables.NUKTA[m.group()]
        elif off in signs and cur:
            cur.vowel, cur.inherent, cur.virama = signs[off], False, False
        elif off == virama and cur:
            cur.vowel, cur.inherent, cur.virama = "", False, True
            cluster = True
        elif bengali and off == 0x4E:                               # khanda ta
            units.append(_Akshara("t", ""))
        elif off in nasals or cp == 0xA70:                          # anusvara, candrabindu, tippi
            if cur:
                cur.nasal = True
        elif cp == 0xA71:                                           # addak doubles the next consonant
            geminate = True
        elif off == visarga and cur:
            cur.coda += "h"
    return units


def _render(units, delete_schwa):
    vowels = [u.vowel for u in units]
    if delete_schwa:
        last = len(units) - 1
        for i in range(last, 0, -1):
            u = units[i]
            if not (u.inherent and u.cons) or u.nasal or u.coda:
                continue
            if i == last:
                vowels[i] = ""
            elif u.size < 2 and units[i + 1].size < 2 and vowels[i - 1] and vowels[i + 1]:
                vowels[i] = ""
    out = []
    for i, u in enumerate(units):
        out += [u.cons, vowels[i]]
        if u.nasal:
            out.append("m" if i + 1 == len(units) or _LABIAL.match(units[i + 1].cons) else "n")
        out.append(u.coda)
    return "".join(out)


@lru_cache(maxsize=10_000)
def romanize(word, script):
    """(base, full, flap): schwa-deleted reading, reading with every inherent vowel, reading with d for ड़."""
    units = _aksharas(word, script)
    if not units:
        return None
    full = _render(units, False)
    base = full if script in _SOUTH else _render(units, True)

    def letters(s, flap, aspirated_flap):
        return re.sub(r"[^a-z]", "", s.replace("§", flap).replace("¶", aspirated_flap))
    main, flap = letters(base, "r", "rh"), letters(base, "d", "dh")
    return main, letters(full, "r", "rh"), flap if flap != main else ""


def transliterate(tokens, script, cfg):
    from .transliterate import LogEntry, Transliteration
    toks, log = [], []
    south = script in _SOUTH
    words = [w for w in tokens if w not in tables.INDIC_HONORIFICS]
    for w in words:
        letter = tables.INDIC_LETTER_NAMES.get(w)
        if letter and len(words) >= 2:
            alts = [Alt("initial", _CONFUSABLE_INITIAL[letter], 0.86)] if south and letter in _CONFUSABLE_INITIAL else []
            toks.append(Token(letter, alts, src="indic", native=w, initial=True))
            log.append(LogEntry(w, letter, "letter name → initial"))
            continue
        reading = romanize(w, script)
        if not reading or not reading[0]:
            continue
        base, full, flap = reading
        alts = []
        if full != base:
            alts.append(Alt("full", full, 0.97))
        if flap:
            alts.append(Alt("d-flap", flap, 0.97))
        if south and len(words) >= 2 and len(_aksharas(w, script)) == 1:
            # A single akshara in a multi-word name is an initial (பா. = B. or P.): offer the confusable letters.
            letters = dict.fromkeys(full[0] + ("cs" if full.startswith("ch") else "") + _CONFUSABLE_AKSHARA.get(full[0], ""))
            alts += [Alt("initial", x, 0.86) for x in letters if x != base]
        toks.append(Token(base, alts, src="indic", native=w, fold="indic", indic=script))
        log.append(LogEntry(w, base + (f" (+{full})" if full != base else ""),
                            f"Brahmic transliteration ({script}) · schwa deletion{' off' if south else ''} · fold-key channel"))
    return Transliteration(toks, log=log)


# ------------------------------------------------------------------ fold keys

_HEAD = (
    (r"[^a-z]", ""), (r"aque$", "ak"), (r"que$", "k"), (r"f", "p"), (r"x", "ks"), (r"q", "k"), (r"z", "j"), (r"w", "v"),
    (r"zh", "l"), (r"(dny|gny|jny|jn|gn)(?=[aeiouy])", "gy"), (r"n[gk]h", "nh"), (r"ngh?$", "n"), (r"ksh", "ks"),
    (r"chh", "c"), (r"ch", "c"), (r"sh", "s"), (r"([bdgjkpt])h", r"\1"), (r"c", "k"), (r"aa+", "a"), (r"ee+", "i"), (r"ii+", "i"),
    (r"oo+", "u"), (r"uu+", "u"), (r"ou", "u"), (r"ai", "ay"), (r"au", "ow"), (r"ow$", "o"), (r"(ayya|aiah|aiya|ayyah)$", "aya"),
    (r"([^aeiou])\1+", r"\1"), (r"([aeiou])\1+", r"\1"), (r"(y|ie)$", "i"), (r"(?<=.)h$", ""), (r"^(.{2,})a$", r"\1"))
_FOLDS = {}


def fold_key(s, south=False, bengali=False, tamil=False):
    """Key that is equal for the usual romanisation variants of an Indian name."""
    fold = _FOLDS.get((south, bengali, tamil))
    if fold is None:
        steps = list(_HEAD)
        if south:
            steps.append((r"^(.{2,})u$", r"\1"))
        if bengali:
            steps += [(r"o", "a"), (r"chh?", "s"), (r"sh", "s"), (r"ss+", "s")]
        if tamil:
            steps += [(r"g", "k"), (r"d", "t"), (r"b", "p"), (r"j", "s")]
        steps.append((r"ao$", "av"))
        fold = _FOLDS[south, bengali, tamil] = rules(*steps)
    return fold(s.lower())


_loose = rules((r"b", "v"), (r"[ae]", "a"), (r"[ou]", "u"), (r"y", "i"), (r"(.)\1+", r"\1"))
_tamil_skeleton = rules(
    (r"[^a-z]", ""), (r"zh", "l"), (r"ksh|x", "kS"), (r"ch|sh|j|z|s|c(?=[ei])", "S"), (r"ph|f|bh|b|v|w|p", "p"),
    (r"th|dh|d|t", "t"), (r"kh|gh|g|k|c|q", "k"), (r"l", "r"), (r"[aeiouyh]", ""), (r"(.)\1+", r"\1"))
_tamil_ending = rules((r"(an|ar|ai|u|n|r|m)$", ""))
_vowel_sequence = rules((r"[^aeiou]", ""), (r"(.)\1+", r"\1"))
_nuclei = re.compile(r"ai|au|ay|aa|ee|oo|[aeiou]")


def _skeletons(readings):
    out = {}
    for r in readings:
        out[_tamil_skeleton(r.text)] = None
        stem = _tamil_ending(r.text)
        if len(stem) >= 3:
            out[_tamil_skeleton(stem)] = None
    return out


def similarity(a, b, cfg):
    """(score, rule, detail) from the Indic fold channel, or None."""
    if not cfg.use_indic:
        return None
    scripts = {a.indic, b.indic}
    tamil = "Tamil" in scripts
    flags = (not scripts.isdisjoint(_SOUTH), not scripts.isdisjoint(("Bengali", "Oriya")), tamil)
    top = cfg.indic_fold_score
    ka = dict.fromkeys(fold_key(r.text, *flags) for r in a.readings)
    kb = dict.fromkeys(fold_key(r.text, *flags) for r in b.readings)
    for x in ka:
        if len(x) >= 2 and x in kb:
            return top, "indic-fold", x
    loose = {_loose(x) for x in ka}
    for y in kb:
        if len(y) >= 3 and _loose(y) in loose:
            return top - 0.05, "indic-fold (loose vowels)", _loose(y)
    if tamil:
        # Tamil writes one letter for k/g, t/d, p/b and ch/s/j, so compare consonant skeletons.
        for x in a.readings:
            for y in b.readings:
                if len(x.text) >= 3 and len(y.text) >= 3:
                    k = _tamil_skeleton(x.text)
                    if len(k) >= 2 and k == _tamil_skeleton(y.text) and _vowel_sequence(x.text) == _vowel_sequence(y.text):
                        return top - 0.03, "tamil-skeleton + vowels", f"{k}/{_vowel_sequence(x.text)}"
        sb = _skeletons(b.readings)
        for x in _skeletons(a.readings):
            if len(x) >= 3 and x in sb:
                return top - 0.07, "tamil-skeleton", x
        for x in a.readings:                    # two-consonant skeletons need the same number of syllables
            for y in b.readings:
                if len(x.text) >= 4 and len(y.text) >= 4:
                    k = _tamil_skeleton(x.text)
                    if (len(k) == 2 and k == _tamil_skeleton(y.text)
                            and len(_nuclei.findall(x.text)) == len(_nuclei.findall(y.text))):
                        return top - 0.13, "tamil-skeleton (short)", k
    best, detail = 0.0, ""
    for x in ka:
        for y in kb:
            if len(x) >= 3 and len(y) >= 3:
                score = jaro(x, y)
                if score > best:
                    best, detail = score, f"{x}~{y}"
    if best >= 0.9:
        return best ** 3 * top * 0.97, "indic-fold~", detail
    return None
