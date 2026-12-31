"""Western personal names written in Han, katakana or Hangul (乔治·布什, ジョージ・ブッシュ, 조지 부시 = George Bush).

Two channels, both learned from aligned Wikidata labels (CC0):

1. a dictionary of native word -> English spelling(s);
2. for words that are not in the dictionary, a unit -> letters model (EM, monotone alignment).  Units are Pinyin
   syllables for Han, morae for katakana and syllable blocks for Hangul.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

from .eastasian import kana_to_romaji, korean_fold
from .resources import core, foreign_pack
from .scripts import all_script
from .tokens import Alt, Token
from .transliterate import NON_LATIN, LogEntry, Transliteration, pinyin, simplify

_KATAKANA_WORD = re.compile("[\u30a1-\u30fa\u30fc]+")
_HANGUL_WORD = re.compile("[\uac00-\ud7a3]+")
_LATIN_INITIAL = re.compile(r"[a-z]")
_SMALL_KANA = "ァィゥェォャュョヮ"
_KATAKANA_UNIT = re.compile(f"[ッーン]|.[{_SMALL_KANA}]*")
MAX_LETTERS = 4            # longest letter chunk one unit can produce
DEAD = -99.0
_MAX_READINGS = 6
_LABEL = {"han": "han", "kata": "katakana", "hang": "hangul", "arab": "arabic", "hebr": "hebrew", "cyrl": "cyrillic"}


# ------------------------------------------------------------------ learned model

@lru_cache(maxsize=50_000)
def units_of(kind, native):
    if kind == "han":
        return tuple(p for p in map(pinyin, native) if p)
    if kind == "kata":
        return tuple(_KATAKANA_UNIT.findall(native))
    return tuple(native)


#: script kind -> weights of (mean evidence, strongest evidence against, constant).  Logistic regressions of true against
#: random and look-alike word pairs, so 0 means "as likely the same name as not".
_EVIDENCE = {
    "arab": (0.46, 0.48, 1.74), "hebr": (0.89, 0.21, 0.77), "cyrl": (0.69, 0.38, 0.0),
    "kata": (1.26, 0.19, 0.49), "hang": (1.00, 0.10, 0.10), "han": (1.00, 0.07, 0.80),
}


@lru_cache(maxsize=200_000)
def model_score(kind, native, latin):
    """Log-odds that *latin* is a spelling of the *native* word.

    Finds the best monotone alignment by log-likelihood ratio (letters explained by the native unit against letters by
    chance), then combines the mean per unit or letter with the worst contiguous stretch: one clearly wrong syllable in
    a long word must not be averaged away.
    """
    units = units_of(kind, native)
    n, size = len(units), len(latin)
    if not n or not size or size > MAX_LETTERS * n:
        return DEAD
    pack = foreign_pack()
    unseen = pack.unseen
    rows = [[DEAD] * (size + 1) for _ in range(n + 1)]
    back = [[None] * (size + 1) for _ in range(n + 1)]
    rows[0][0] = 0.0
    for i, unit in enumerate(units):
        single = pack.unit_model(kind, unit) or {}
        double = pack.unit_model(kind, unit + "+" + units[i + 1]) if i + 1 < n else None
        after, back_after = rows[i + 1], back[i + 1]
        rest = MAX_LETTERS * (n - i - 1)
        for j, value in enumerate(rows[i]):
            if value <= DEAD:
                continue
            for end in range(max(j, size - rest), min(j + MAX_LETTERS, size) + 1):
                chunk = latin[j:end]
                gain = single.get(chunk)
                if gain is None:
                    gain = unseen(chunk)
                if value + gain > after[end]:
                    after[end] = value + gain
                    back_after[end] = i, j, gain
            if double:
                for chunk, gain in double.items():
                    end = j + len(chunk)
                    if latin.startswith(chunk, j) and value + 2 * gain > rows[i + 2][end]:
                        rows[i + 2][end] = value + 2 * gain
                        back[i + 2][end] = i, j, 2 * gain
    if rows[n][size] <= DEAD:
        return DEAD
    run = worst = 0.0
    i, j = n, size
    while i:
        i, j, gain = back[i][j]
        run = min(0.0, run) + gain
        worst = min(worst, run)
    mean, against, constant = _EVIDENCE[kind]
    return mean * rows[n][size] / max(n, size) + against * worst + constant


@lru_cache(maxsize=50_000)
def likely_spellings(kind, native, count=4):
    """The most probable Latin spellings of a native word under the learned model."""
    pack, units = foreign_pack(), units_of(kind, native)
    beams = [{} for _ in range(len(units) + 1)]
    beams[0][""] = 0.0
    for i, unit in enumerate(units):
        best = sorted(beams[i].items(), key=lambda x: -x[1])[:count * 2]
        for width, key in ((1, unit), (2, unit + "+" + units[i + 1] if i + 1 < len(units) else "")):
            options = pack.unit_model(kind, key) if key else None
            if not options:
                continue
            top = sorted(((gain - pack.surprise(t), t) for t, gain in options.items()), reverse=True)[:4]
            for text, value in best:
                for p, letters in top:
                    new = beams[i + width].get(text + letters)
                    if new is None or value + width * p > new:
                        beams[i + width][text + letters] = value + width * p
    return tuple(t for t, _ in sorted(beams[-1].items(), key=lambda x: -x[1])[:count])


def similarity(a, b, cfg):
    """(score, rule, detail) of the transliteration model for a pair with at least one native-script token, or None."""
    results = [_one_way(x, y, cfg) for x, y in ((a, b), (b, a)) if x.fold == "foreign"]
    return max(filter(None, results), key=lambda r: r[0], default=None)


def _one_way(native, other, cfg):
    if not (cfg.use_han_model if native.kind == "han" else cfg.use_loan_model if native.kind in ("kata", "hang")
            else cfg.use_letter_model):
        return None
    best, spelling = DEAD, ""
    for r in other.readings[:_MAX_READINGS]:
        if len(r.text) > 1 and r.text.isascii() and r.text.isalpha():
            score = model_score(native.kind, native.native, r.text)
            if score > best:
                best, spelling = score, r.text
    if best < cfg.model_lo:
        return None
    x = min(1.0, (best - cfg.model_lo) / (cfg.model_hi - cfg.model_lo))
    return (cfg.model_min + (cfg.model_max - cfg.model_min) * x, f"{_LABEL[native.kind]}-transliteration-model (learned)",
            f"{native.native}~{spelling} {best:.2f}")


# ------------------------------------------------------------------ variants

def _word_token(kind, native, cfg):
    """Token for one native word: its dictionary spellings, or a romanisation marked for the learned model."""
    hit = foreign_pack().word(kind, native)
    if hit:
        return Token(hit[0][0], [Alt("dict", s, cfg.dictionary_weight) for s, _ in hit[1:]], src="foreign", native=native,
                     fold="foreign", kind=kind)
    if kind == "han":
        roman = "".join(pinyin(c) or "" for c in native)
    else:
        roman = NON_LATIN.sub("", kana_to_romaji(native) if kind == "kata" else korean_fold(native)) or "x"
    return Token(roman, src="foreign", native=native, fold="foreign", kind=kind)


def _initial_token(letter):
    return Token(letter, src="latin", initial=True)


def _variant(kind, words, source, method, cfg):
    """Build a given-first reading. *words* are native words, or single Latin letters for initials."""
    is_initial = [bool(_LATIN_INITIAL.fullmatch(w)) for w in words]
    toks = [_initial_token(w) if ini else _word_token(kind, w, cfg) for w, ini in zip(words, is_initial)]
    real = [i for i, ini in enumerate(is_initial) if not ini]
    pack, trace, known = foreign_pack(), [], 0
    for w, ini in zip(words, is_initial):
        hit = None if ini else pack.word(kind, w)
        known += bool(hit)
        trace.append(w if ini else f"{w}→" + ("/".join(s for s, _ in hit) if hit else "(unseen: phonetic model)"))
    log = [LogEntry(source, " ".join(trace), f"{method} · {known}/{len(real)} words in dictionary")]
    if len(real) >= 2:
        last = real[-1]
        return Transliteration.with_roles([toks[last]], toks[:last] + toks[last + 1:], given_first=True, log=log)
    return Transliteration(toks, log=log)


@lru_cache(maxsize=20_000)
def _segment_han(text):
    """Minimum-cost cover of an undotted Han string by dictionary words and unseen runs: ((word, known), ...)."""
    pack, n, inf = foreign_pack(), len(text), float("inf")
    # state 0: position i ends a dictionary word; state 1: it ends an unseen run
    cost = [[inf] * (n + 1), [inf] * (n + 1)]
    back = [[None] * (n + 1), [None] * (n + 1)]
    cost[0][0] = 0.0
    for i in range(n):
        for state in (0, 1):
            base = cost[state][i]
            if base == inf:
                continue
            unseen = base + (0.35 if state else 2.35)
            if unseen < cost[1][i + 1]:
                cost[1][i + 1], back[1][i + 1] = unseen, (i, state)
            for size in range(1, min(pack.max_han, n - i) + 1):
                hit = pack.word("han", text[i:i + size])
                if not hit or (size == 1 and n > 1) or (size == 2 and hit[0][1] < 2 and n > 2):
                    continue
                c = base + 1 - min(0.4, math.log(1 + hit[0][1]) * 0.1)
                if c < cost[0][i + size]:
                    cost[0][i + size], back[0][i + size] = c, (i, state)
    state, p, parts = (0 if cost[0][n] <= cost[1][n] else 1), n, []
    while p > 0:
        i, before = back[state][p]
        if state == 1 and parts and not parts[-1][1]:
            parts[-1] = (text[i:p] + parts[-1][0], False)
        else:
            parts.append((text[i:p], state == 0))
        p, state = i, before
    return tuple(reversed(parts))


def _han_variants(tokens, cfg):
    words, dotted = [], False
    for t in tokens:
        if t == "·":
            dotted = True
        elif _LATIN_INITIAL.fullmatch(t):
            words.append(t)
        elif all_script(t, ("Han",)):
            words.append(simplify(t))
        else:
            return
    han_words = [w for w in words if not _LATIN_INITIAL.fullmatch(w)]
    if not han_words:
        return
    pack, method = foreign_pack(), "Western-name transliteration dictionary (Wikidata zh↔en)"
    source = " ".join(t for t in tokens if t != "·")
    if dotted:                                      # every chunk between dots is one name word
        if cfg.use_han_model or any(pack.word("han", w) for w in han_words):
            yield "Han → Western name", _variant("han", words, source, method, cfg)
        return
    flat = []                                       # (word, known); initials have known = None
    for w in words:
        flat += [(w, None)] if _LATIN_INITIAL.fullmatch(w) else _segment_han(w)
    pieces = [x for x in flat if x[1] is not None]
    size, known = sum(len(w) for w, _ in pieces), sum(len(w) for w, k in pieces if k)
    # Without a dot there must be dictionary evidence, or a plausible length for a phonetic-only guess.
    if (not known or known < size * 0.6) and not (cfg.use_han_model and 4 <= size <= 10 and len(pieces) <= 2):
        return
    yield "Han → Western name", _variant("han", [w for w, _ in flat], source, method, cfg)
    if not cfg.use_han_model:
        return
    for i, (w, k) in enumerate(flat):               # a long unseen run may be given name + surname
        if k is False and len(w) >= 4:
            before, after = [x for x, _ in flat[:i]], [x for x, _ in flat[i + 1:]]
            for cut in range(2, len(w) - 1):
                yield (f"Han → Western name (split {w[:cut]}|{w[cut:]})",
                       _variant("han", before + [w[:cut], w[cut:]] + after, source, method, cfg))
            break


def _unspaced_hangul(text, cfg):
    """Modern Chinese names are written by sound and without a space: 저우리치 = Chow | Richie, 루쉰 = Lu | Xun."""
    for cut in range(1, min(3, len(text))):
        toks = [_word_token("hang", text[:cut], cfg), _word_token("hang", text[cut:], cfg)]
        if any(len(t.text) < 2 for t in toks):          # a letter left over by the model is not an initial
            continue
        label = "Hangul by sound" if text[0] in core()["koSurnames"] else "Hangul by sound (not a Korean surname)"
        yield f"{label} {text[:cut]}|{text[cut:]}", Transliteration.with_roles(toks[:1], toks[1:], log=[LogEntry(
            text, " | ".join(t.text for t in toks), "foreign name written by sound, family-first")])


def _loan_variants(tokens, cfg):
    kinds = set()
    for t in tokens:
        if not _LATIN_INITIAL.fullmatch(t):
            kinds.add("kata" if _KATAKANA_WORD.fullmatch(t) else "hang" if _HANGUL_WORD.fullmatch(t) else None)
    if len(kinds) != 1 or None in kinds:
        return
    kind = kinds.pop()
    pack = foreign_pack()
    real = [t for t in tokens if not _LATIN_INITIAL.fullmatch(t)]
    if kind == "hang" and len(real) == 1 and len(real[0]) <= 3 and not pack.word(kind, real[0]):
        if cfg.use_sino_korean and cfg.use_loan_model and len(real) == len(tokens) and len(real[0]) >= 2:
            yield from _unspaced_hangul(real[0], cfg)
            yield "Hangul → single foreign name", _variant(kind, tokens, real[0], "written by sound", cfg)
        return                                      # a short single Hangul token is a Korean name
    script, lang = ("katakana", "ja") if kind == "kata" else ("Hangul", "ko")
    if kind == "hang" and len(tokens) == 1 and len(real[0]) <= 5 and cfg.use_sino_korean and cfg.use_loan_model:
        yield from _unspaced_hangul(real[0], cfg)
    yield (f"{script.capitalize()} → foreign name",
           _variant(kind, tokens, " ".join(tokens), f"{script} foreign-name dictionary (Wikidata {lang}↔en)", cfg))


def extra_variants(norm, cfg):
    """Foreign-name readings of a normalised name, as (label, Transliteration) pairs."""
    tokens = norm.tokens
    if not tokens or norm.primary == "Latin":
        return
    if cfg.use_han_foreign and len(tokens) <= 9:
        yield from _han_variants(tokens, cfg)
    if cfg.use_loan_foreign and len(tokens) <= 8:
        yield from _loan_variants(tokens, cfg)
