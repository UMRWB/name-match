"""Japanese, Korean and Vietnamese readings and scoring rules.

Data: JMnedict (EDRDG, CC BY-SA) surname / given-name kanji readings with a per-kanji nanori model, and the Unihan
readings kJapaneseOn/Kun, kHangul and kVietnamese.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from . import tables
from .metrics import rules
from .resources import cjk_pack, core
from .scripts import is_han
from .tokens import Alt, Token
from .transliterate import (LogEntry, Transliteration, korean_alts, korean_surname_token, pinyin, romanize_hangul,
                            simplify, translit_word)

_KANA = "\u3041-\u3096\u30a1-\u30fa\u30fc"
_KANA_WORD = re.compile(f"[{_KANA}]+")
_KATAKANA_WORD = re.compile("[\u30a1-\u30fa\u30fc]+")


# ------------------------------------------------------------------ Japanese

@lru_cache(maxsize=50_000)
def kana_to_romaji(kana):
    """Hepburn romanisation of hiragana or katakana."""
    k = "".join(chr(ord(c) - 0x60) if "\u30a1" <= c <= "\u30f6" else c for c in kana)
    out, i, geminate = [], 0, False
    while i < len(k):
        c, pair = k[i], k[i:i + 2]
        if c == "っ":
            geminate = True
            i += 1
            continue
        if c == "ー":
            if out:
                out.append(out[-1][-1])
            i += 1
            continue
        if pair in tables.KANA_FOREIGN:
            r = tables.KANA_FOREIGN[pair]
            i += 2
        else:
            r = tables.KANA.get(c)
            i += 1
            if r is None:
                continue
            yoon = tables.KANA_YOON.get(pair[1:])
            if yoon and c in "きしちにひみりぎじぢびぴ":
                r = r[:-1] + (yoon[1:] if r in ("shi", "chi", "ji") else yoon)
                i += 1
        if geminate:
            r = ("t" if r.startswith("ch") else r[0]) + r
            geminate = False
        out.append(r)
    return "".join(out)


_japanese = rules(
    (r"[^a-z]", ""), (r"mb", "nb"), (r"mp", "np"), (r"mm", "nm"), (r"tch", "ch"), (r"cch", "ch"), (r"sy([auo])", r"sh\1"),
    (r"ty([auo])", r"ch\1"), (r"cy([auo])", r"ch\1"), (r"zy([auo])", r"j\1"), (r"jy([auo])", r"j\1"), (r"dy([auo])", r"j\1"),
    (r"(?<!s)si", "shi"), (r"ssi", "sshi"), (r"(?<![tsc])ti", "chi"), (r"tti", "tchi"), (r"tchi", "chi"), (r"tu", "tsu"),
    (r"(?<![sd])hu", "fu"), (r"(?<![sc])zi", "ji"), (r"di", "ji"), (r"du", "zu"), (r"dzu", "zu"),
    (r"oh(?=[^aeiouy]|$)", "o"), (r"uh(?=[^aeiouy]|$)", "u"), (r"ou", "o"), (r"oo", "o"), (r"uu", "u"), (r"aa", "a"),
    (r"ii", "i"), (r"ee", "e"), (r"([^aeioun])\1", r"\1"))


@lru_cache(maxsize=200_000)
def japanese_fold(s):
    """Merge Hepburn, Kunrei and long-vowel spellings (Satoh = Satou = Sato, Tarō = Taro)."""
    s = s.lower()
    return _japanese(s if s.isascii() else unicodedata.normalize("NFKD", s))


_loan_key = rules(
    (r"[^a-z]", ""), (r"th", "s"), (r"ph", "f"), (r"ck", "k"), (r"x", "ks"), (r"q", "k"), (r"c(?!h)", "k"), (r"ch", "c"),
    (r"sh", "s"), (r"l", "r"), (r"v", "b"), (r"f", "h"), (r"z", "s"), (r"d(?=[^aeiou]|$)", "t"), (r"g(?=[^aeiou]|$)", "k"),
    (r"(?<=[aeiou])r(?![aeiou])", ""), (r"h", ""), (r"[aeiouy]", ""), (r"(.)\1+", r"\1"))


def loan_key(s):
    """Consonant skeleton of a Western name as heard through katakana (l = r, v = b, th = s, no vowels)."""
    return _loan_key(s.lower())


def _within_one_edit(a, b):
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] if len(a) == len(b) else a[i:] == b[i + 1:]


def _shared(a, b, key):
    """First key of length >= 2 that both tokens have in common, plus both key sets."""
    ka = dict.fromkeys(key(r.text) for r in a.readings)
    kb = dict.fromkeys(key(r.text) for r in b.readings)
    return next((x for x in ka if len(x) >= 2 and x in kb), None), ka, kb


def japanese_similarity(a, b, cfg):
    if not cfg.use_japanese:
        return None
    hit, _, _ = _shared(a, b, japanese_fold)
    return (cfg.japanese_fold_score, "japanese-fold", hit) if hit else None


def loan_similarity(a, b, cfg):
    if not cfg.use_loan_fold:
        return None
    hit, ka, kb = _shared(a, b, loan_key)
    if hit:
        return cfg.loan_fold_score - (0 if len(hit) >= 3 else 0.05), "loanword-skeleton", hit
    for x in ka:
        for y in kb:
            if len(x) >= 4 and len(y) >= 4 and _within_one_edit(x, y):
                return cfg.loan_fold_score - 0.06, "loanword-skeleton (±1)", f"{x}~{y}"
    return None


def _kanji_readings(text, limit):
    """Combine Unihan on/kun readings character by character."""
    pack = cjk_pack()
    combos = [""]
    for ch in text:
        readings = sorted(pack.char_readings(ch, "ja"), key=lambda r: (len(r), r))[:5]
        if not readings:
            return []
        combos = [c + r for c in combos for r in readings][:limit * 4]
    return list(dict.fromkeys(map(japanese_fold, combos)))[:limit]


def _nanori_readings(text, kind, trailing=False):
    """Position-aware per-kanji name readings, best first (beam search). *trailing*: kana follow or precede."""
    pack = cjk_pack()
    if not pack.has_nanori:
        return []
    beam, last = [("", 1.0)], len(text) - 1
    for i, ch in enumerate(text):
        roles = pack.nanori(ch, kind)
        if not roles:
            return []
        role = "O" if last == 0 and not trailing else "L" if i == last else "F"
        options = roles.get(role) or roles.get("L") or roles.get("F") or roles.get("O")
        beam = sorted(((a + r, p * q) for a, p in beam for r, q in options), key=lambda x: -x[1])[:24]
    return list(dict.fromkeys(a for a, _ in beam))[:12]


@lru_cache(maxsize=1)
def _character_forms():
    """Character -> all forms used in Japanese names: 樱 and 櫻 -> 桜 ...; the keys are simplified new forms."""
    pack, table = cjk_pack(), core()["shinjitai"]
    new_form = str.maketrans({old: new for new, old in zip(table[::2], table[1::2])})
    used = {c for names in (pack.surnames, pack.given) for name in names for c in name if is_han(c)}
    forms = {}
    for c in sorted(used | set(table)):
        for key in {simplify(c), simplify(c.translate(new_form)), c.translate(new_form)}:
            forms.setdefault(key, []).append(c)
    return forms, new_form


@lru_cache(maxsize=20_000)
def _japanese_form(text, kind):
    """*text* with the character forms that the name dictionary uses (瀨戶山 or 濑户山 -> 瀬戸山)."""
    pack = cjk_pack()
    known = pack.surnames if kind == "S" else pack.given
    if text in known:
        return text
    forms, new_form = _character_forms()
    options = [""]
    for c in text:
        same = list(dict.fromkeys([c] + forms.get(c, []) + forms.get(simplify(c), []) + forms.get(simplify(c.translate(new_form)), [])))
        options = [o + f for o in options for f in same[:6]][:256]
    hits = [o for o in options if o in known]
    if hits:
        return max(hits, key=lambda o: len(known[o]))
    return "".join(c if pack.nanori(c, kind) else next((f for f in forms.get(simplify(c), ()) if pack.nanori(f, kind)), c)
                   for c in text)


@lru_cache(maxsize=20_000)
def _kanji_token(text, kind, trailing=False):
    """(token, how) for a kanji surname (kind S) or given name (kind G), or None."""
    pack = cjk_pack()
    readings = pack.surname_readings(text) if kind == "S" else pack.given_readings(text)
    weight, how = 0.98, "JMnedict"
    if not readings:
        nanori, unihan = _nanori_readings(text, kind, trailing), _kanji_readings(text, 18)
        if nanori:
            readings = list(dict.fromkeys(nanori + unihan))[:18]
            weight, how = 0.93, "per-kanji nanori model (JMnedict-aligned)"
        else:
            readings, weight, how = unihan, 0.90, "per-kanji"
    if not readings:
        return None
    alts = [Alt("ja", x, weight) for x in readings[1:14]]
    return Token(readings[0], alts, src="ja-kanji", native=text, fold="japanese"), how


def _kanji_splits(text, forms=False):
    """Most plausible surname | given-name splits of an undivided kanji name."""
    pack, n, out = cjk_pack(), len(text), []
    for k in range(1, n):
        left, right = text[:k], text[k:]
        if forms:
            left, right = _japanese_form(left, "S"), _japanese_form(right, "G")
        score = ({2: 1, 1: 0.7, 3: 0.6}.get(k, 0.3) + 0.6 * (left in pack.surnames) + 0.6 * (right in pack.given)
                 + 0.2 * (n - k == 2))
        out.append((score, left, right))
    out.sort(key=lambda x: -x[0])
    return [(left, right) for _, left, right in out[:3 if n > 4 else 2]]


def _kana_splits(romaji):
    pack, out = cjk_pack(), []
    for k in range(2, len(romaji) - 1):
        left, right = romaji[:k], romaji[k:]
        if left in pack.all_surname_readings and right in pack.all_given_readings:
            out.append((-abs(k - 5) - 0.5 * abs(len(right) - 5), left, right))
    out.sort(key=lambda x: -x[0])
    return [(left, right) for _, left, right in out[:3]]


def _kana_token(text, native, fold="japanese"):
    return Token(text, src="kana", native=native, fold=fold)


def _kana_variants(tokens, cfg):
    """A name written entirely in kana."""
    source = " ".join(tokens)
    romaji = [japanese_fold(kana_to_romaji(t)) for t in tokens]

    def entry(res, label):
        res.log.append(LogEntry(source, " ".join(t.text for t in res.tokens), "kana → Hepburn · " + label))
        return "Japanese " + label, res

    plain = Transliteration([_kana_token(r, t) for r, t in zip(romaji, tokens)])
    if len(tokens) == 1:
        yield entry(plain, "kana (single token)")
        for left, right in _kana_splits(romaji[0]):
            res = Transliteration.with_roles([_kana_token(left, tokens[0])], [_kana_token(right, tokens[0])])
            yield entry(res, f"kana split {left} | {right}")
    else:
        yield entry(plain, "kana (Hepburn)")
    if cfg.use_loan_fold and all(_KATAKANA_WORD.fullmatch(t) for t in tokens):
        yield "katakana loan-name", Transliteration(
            [_kana_token(r, t, "loan") for r, t in zip(romaji, tokens)],
            log=[LogEntry(source, " ".join(romaji), "katakana loan-name skeleton (l=r, v=b, th=s, vowels dropped)")])


def _mixed_variants(tokens, cfg):
    """Kanji surname with a given name written partly or fully in kana (日髙のり子, 佐久間レイ).

    Returns None when the name does not have that shape.
    """
    joined = "".join(tokens)
    runs = re.findall(f"[{_KANA}]+|[^{_KANA}]+", joined)
    if len(tokens) > 2 or len(runs) < 2 or not all(_KANA_WORD.fullmatch(r) or all(map(is_han, r)) for r in runs):
        return None
    if len(runs) == 2:
        kanji, kana = runs if is_han(runs[0][0]) else runs[::-1]
        found, romaji = _kanji_token(kanji, "S"), japanese_fold(kana_to_romaji(kana))
        if not found or not romaji:
            return []
        family = found[0]
        log = [LogEntry(" ".join(tokens), f"{family.text} | {romaji}",
                        "mixed kanji+kana: kanji run → surname reading (JMnedict), kana run → Hepburn")]
        out = [("Japanese mixed kanji/kana", Transliteration.with_roles([family], [_kana_token(romaji, kana)], log=log))]
        if cfg.use_loan_fold and _KATAKANA_WORD.fullmatch(kana):
            out.append(("Japanese mixed (katakana as loan name)",
                        Transliteration.with_roles([family], [_kana_token(romaji, kana, "loan")], log=list(log))))
        return out
    if not is_han(runs[0][0]):
        return None
    found = _kanji_token(runs[0], "S")
    if not found:
        return None
    combos = [""]
    for run in runs[1:]:
        if is_han(run[0]):
            options = _nanori_readings(run, "G", trailing=True)[:3]
            if not options:
                given = _kanji_token(run, "G", True)
                options = [r.text for r in given[0].readings[:4]] if given else []
        else:
            options = [japanese_fold(kana_to_romaji(run))]
        combos = [c + o for c in combos for o in options][:12]
    if not combos:
        return None
    combos = list(dict.fromkeys(combos))
    given = Token(combos[0], [Alt("ja", x, 0.97) for x in combos[1:]], src="kana", native="".join(runs[1:]), fold="japanese")
    return [("Japanese kanji surname + kana/kanji given name", Transliteration.with_roles([found[0]], [given], log=[LogEntry(
        joined, f"{found[0].text} | {given.text}",
        "surname kanji (JMnedict) + given name kana/kanji mix (kana → Hepburn, kanji → given-name readings)")]))]


def _kanji_variants(tokens, forms=False):
    if len(tokens) == 2:
        splits = [(_japanese_form(tokens[0], "S"), _japanese_form(tokens[1], "G")) if forms else tuple(tokens)]
    elif len(tokens) == 1:
        splits = _kanji_splits(tokens[0], forms)
    else:
        splits = []
    for left, right in splits:
        fam, giv = _kanji_token(left, "S"), _kanji_token(right, "G")
        if fam and giv:
            yield f"Japanese reading {left}|{right}", Transliteration.with_roles([fam[0]], [giv[0]], log=[LogEntry(
                f"{left} | {right}", f"{fam[0].text} | {giv[0].text}",
                f"Japanese name readings (JMnedict surname/given + Unihan on/kun fallback) · {fam[1]}/{giv[1]}")])
    if len(tokens) == 1 and len(tokens[0]) <= 3:
        name, pack = tokens[0], cjk_pack()
        if name in pack.surnames:
            yield "Japanese surname only", Transliteration.with_roles([_kanji_token(name, "S")[0]], [])
        if name in pack.given:
            yield "Japanese given name only", Transliteration.with_roles([], [_kanji_token(name, "G")[0]])


# ------------------------------------------------------------------ Korean

_I_VOWELS = frozenset((20, 2, 6, 12, 17, 7, 3))


def initial_sound_law(syllable):
    """리 -> 이, 노 -> 노, 녀 -> 여: South Korean spelling of word-initial r / n."""
    c = ord(syllable) - 0xAC00
    if not 0 <= c <= 11171:
        return syllable
    lead, vowel, tail = c // 588, c % 588 // 28, c % 28
    if lead == 5:
        lead = 11 if vowel in _I_VOWELS else 2
    elif lead == 2 and vowel in _I_VOWELS:
        lead = 11
    return chr(0xAC00 + (lead * 21 + vowel) * 28 + tail)


_korean = rules(
    (r"[^a-z]", ""), (r"sh", "s"), (r"ch", "j"), (r"ts", "j"), (r"ph", "p"), (r"kh", "k"), (r"th", "t"), (r"eo", "o"),
    (r"eu", "u"), (r"oo", "u"), (r"ou", "u"), (r"ae", "e"), (r"oe", "e"), (r"ee", "i"), (r"ui", "i"), (r"yeo", "yo"), (r"oh$", "o"),
    (r"ah$", "a"), (r"uh$", "o"), (r"wi", "i"), (r"wo", "o"), (r"l", "r"), (r"k", "g"), (r"t", "d"), (r"p", "b"),
    (r"([^aeiou])\1+", r"\1"), (r"([aeiou])\1+", r"\1"), (r"(?<=[aeiou])h(?=[aeiou]|$)", ""))


def korean_fold(s):
    """Merge Revised Romanization, McCune-Reischauer and ad-hoc spellings (Jeong = Jung, Park = Bak)."""
    return _korean(s.lower())


def korean_similarity(a, b, cfg):
    if not cfg.use_han_readings:
        return None
    hit, _, _ = _shared(a, b, korean_fold)
    return (cfg.korean_fold_score, "korean-fold", hit) if hit else None


def _korean_token(syllable, cfg):
    r = romanize_hangul(syllable)
    alts = korean_alts(r, cfg)
    law = initial_sound_law(syllable)
    if law != syllable:
        r2 = romanize_hangul(law)
        alts += [Alt("law", r2, cfg.alt_weight)] + korean_alts(r2, cfg)
    return Token(r, alts, src="hangul", native=syllable, fold="korean")


def hangul(tokens, cfg):
    """Hangul names with the extended surname table and the Korean fold channel."""
    if len(tokens) == 1:
        name = tokens[0]
        cut = 2 if len(name) >= 4 and name[:2] in core()["koSurnames"] else 1
        family, given = name[:cut], name[cut:]
    else:
        family, given = tokens[0], "".join(tokens[1:])
    fam = [korean_surname_token(family, cfg, "korean")]
    giv = [_korean_token(c, cfg) for c in given]
    return Transliteration.with_roles(fam, giv, log=[LogEntry(
        f"{family} | {given}", fam[0].text + " | " + " ".join(t.text for t in giv),
        "Hangul → Revised Romanization + extended surname table (Yi/Lee/Rhee…) + Korean fold channel")])


@lru_cache(maxsize=1)
def _sino_korean():
    """(surname readings, character readings): Hangul syllable(s) -> Pinyin of the Hanja read that way."""
    pack, surnames, chars = cjk_pack(), {}, {}
    family = core()["surnames"] + "".join(core()["compound"].split(" "))
    for c in pack.characters("ko"):
        roman = pinyin(c)
        for reading in pack.char_readings(c, "ko") if roman else ():
            for form in {reading, initial_sound_law(reading)}:
                chars.setdefault(form, {})[roman] = None
                if simplify(c) in family:
                    surnames.setdefault(form, {})[roman] = None
    return surnames, chars


CHINESE_IN_KOREAN = "Chinese name in Korean reading"


def _chinese_in_korean(tokens, cfg):
    """Older Chinese names are written with the Korean reading of their characters: 사마상여 = Sima Xiangru."""
    text = "".join(tokens)
    if not 2 <= len(text) <= 4 or len(tokens) > 2 or not all("\uac00" <= c <= "\ud7a3" for c in text):
        return
    surnames, chars = _sino_korean()
    compounds = [2] if len(text) > 2 and pinyin_compound(text[:2]) else []
    for cut in [len(tokens[0])] if len(tokens) == 2 else [1] + compounds:
        family = [surnames.get(c) for c in text[:cut]]
        given = [chars.get(c) for c in text[cut:]]
        if all(family) and all(given):
            def token(options, native, weight):
                first, *rest = options
                return Token(first, [Alt("sino", x, weight) for x in rest], src="han", native=native)
            if cut == 1:
                fam = [token(family[0], text[0], cfg.sino_korean_weight)]
            else:
                fam = [Token(pinyin_compound(text[:2]), src="han", native=text[:2])]
            giv = [token(g, c, cfg.sino_korean_weight) for g, c in zip(given, text[cut:])]
            yield CHINESE_IN_KOREAN, Transliteration.with_roles(fam, giv, log=[LogEntry(
                " ".join(tokens), f"{'/'.join(family[0])} | " + " ".join("/".join(list(g)[:4]) + ("…" if len(g) > 4 else "") for g in given),
                "Hangul → Hanja with that reading (Unihan kHangul) → Pinyin")])


@lru_cache(maxsize=None)
def pinyin_compound(syllables):
    """Pinyin of a two-character Chinese surname given in Korean reading (사마 -> sima), or ''."""
    pack = cjk_pack()
    for name in core()["compound"].split(" "):
        readings = [{form for r in pack.char_readings(c, "ko") for form in (r, initial_sound_law(r))} for c in name]
        if len(name) == 2 and all(s in r for s, r in zip(syllables, readings)):
            return "".join(pinyin(c) or "" for c in name)
    return ""


def _hanja_variant(tokens, cfg):
    pack, chars = cjk_pack(), "".join(tokens)
    readings = [pack.char_readings(c, "ko") for c in chars]
    if not all(readings):
        return
    hangul_text = [r[0] for r in readings]
    if chars[0] == "金":                          # read Geum elsewhere, but always Kim as a surname
        hangul_text[0] = "김"
    cut = 1
    if len(tokens) >= 2:
        cut = len(tokens[0])
    elif len(chars) >= 4 and initial_sound_law(hangul_text[0]) + hangul_text[1] in core()["koSurnames"]:
        cut = 2
    family = initial_sound_law(hangul_text[0]) + "".join(hangul_text[1:cut])
    given = hangul_text[cut:]
    if given:
        yield f"Korean reading {family}{''.join(given)}", Transliteration.with_roles(
            [korean_surname_token(family, cfg, "korean")], [_korean_token(h, cfg) for h in given], log=[LogEntry(
                " ".join(tokens), f"{family} | {''.join(given)}",
                "Hanja → Hangul (Unihan kHangul) + initial-sound law → RR")])


# ------------------------------------------------------------------ Vietnamese

def _han_viet_variant(tokens, cfg):
    pack, chars = cjk_pack(), "".join(tokens)
    if len(chars) > 5:
        return
    readings = [list(dict.fromkeys(filter(None, map(translit_word, pack.char_readings(c, "vi"))))) for c in chars]
    if not all(readings):
        return
    toks = [Token(r[0], [Alt("vi", x, cfg.alt_weight) for x in r[1:]], src="han-viet") for r in readings]
    yield "Vietnamese Hán-Việt reading", Transliteration.with_roles(toks[:1], toks[1:], vietnamese=True, log=[LogEntry(
        " ".join(tokens), " ".join(t.text for t in toks), "Hán-Việt reading (Unihan kVietnamese), family-first")])


_VIETNAMESE_MARKS = re.compile("[ăâêôơưđ\u031b\u0323\u0309]", re.I)


def vietnamese_order(variant):
    """Tokens in Vietnamese order (surname first) when the name looks Vietnamese, else None."""
    toks = variant.tokens
    if not 2 <= len(toks) <= 5:
        return None
    if variant.trans.vietnamese:
        return toks
    if toks[0].text not in tables.VIETNAMESE_COMMON_SURNAMES and toks[-1].text in tables.VIETNAMESE_COMMON_SURNAMES:
        toks = toks[-1:] + toks[:-1]                                    # Western order: Hoang Son Nguyen
    middle = toks[1:-1] if len(toks) > 2 else toks[1:]
    evidence = (any(t.text in tables.VIETNAMESE_MIDDLE_NAMES for t in middle)
                or bool(_VIETNAMESE_MARKS.search(unicodedata.normalize("NFD", variant.norm.raw))))
    if toks[0].text in tables.VIETNAMESE_STRICT_SURNAMES:
        return toks if len(toks) >= 3 or evidence else None
    return toks if evidence and toks[0].text in tables.VIETNAMESE_SURNAMES else None


def _rotate(toks):
    last, first = toks[-1].text, toks[0].text
    if ((last in tables.VIETNAMESE_SURNAMES and first not in tables.VIETNAMESE_SURNAMES)
            or last in tables.VIETNAMESE_STRICT_SURNAMES):
        return toks[-1:] + toks[:-1]
    return None


def vietnamese_score(a, b, sim):
    """(score, note) under the Vietnamese structure rule, or None. *sim* compares two tokens."""
    la, lb = vietnamese_order(a), vietnamese_order(b)
    if not la or not lb:
        return None
    candidates = [(la, lb, 1.0)]
    if _rotate(lb):
        candidates.append((la, _rotate(lb), 0.96))
    if _rotate(la):
        candidates.append((_rotate(la), lb, 0.96))
    best = None
    for x, y, penalty in candidates:
        score, note = _vietnamese_pair(x, y, sim)
        score *= penalty
        if penalty < 1:
            note += f" · re-ordered (surname moved to front) ×{penalty}"
        if best is None or score > best[0]:
            best = score, note
    return best


def _vietnamese_pair(a, b, sim):
    surname, given = sim(a[0], b[0]), sim(a[-1], b[-1])
    ma, mb = a[1:-1], b[1:-1]
    middle = None
    if ma and mb:
        used, total = set(), 0.0
        for x in ma:
            options = [(sim(x, y), -j) for j, y in enumerate(mb) if j not in used]
            score, j = max(options, default=(0.0, 0))
            if score > 0:
                used.add(-j)
                total += score
        middle = total / max(len(ma), len(mb))
    # The given name (last syllable) carries the identity; a dozen surnames cover most people; middle names are optional.
    common = a[0].text in tables.VIETNAMESE_COMMON_SURNAMES and b[0].text in tables.VIETNAMESE_COMMON_SURNAMES
    wf = 0.18 if common and surname > 0.99 else 0.28
    wm = 0.0 if middle is None else 0.17
    wg = 1 - wf - wm
    score = wf * surname + wm * (middle or 0.0) + wg * given ** 3
    if given < 0.75:
        score = min(score, 0.6)
    mid = " · middle optional" if middle is None else f" · middle {middle:.2f} ×{wm:.2f}"
    return score, (f"Vietnamese structure rule: surname {surname:.2f} ×{wf:.2f}{mid}"
                   f" · given (last syllable) {given:.2f}³ ×{wg:.2f}")


# ------------------------------------------------------------------ entry point

def extra_variants(norm, cfg):
    """Additional readings of a normalised name, as (label, Transliteration) pairs."""
    tokens = norm.tokens
    if not tokens:
        return
    if cfg.use_japanese:
        if norm.primary in ("Hiragana", "Katakana") and all(_KANA_WORD.fullmatch(t) for t in tokens):
            yield from _kana_variants(tokens, cfg)
            return
        mixed = _mixed_variants(tokens, cfg)
        if mixed is not None:
            yield from mixed
            return
    if cfg.use_sino_korean and norm.primary == "Hangul":
        yield from _chinese_in_korean(tokens, cfg)
        return
    if not cfg.use_han_readings or norm.primary != "Han" or not all(is_han(c) for t in tokens for c in t):
        return
    if not 2 <= sum(map(len, tokens)) <= 8:
        return
    if cfg.use_japanese:
        yield from _kanji_variants(tokens, cfg.use_kanji_variants)
    yield from _hanja_variant(tokens, cfg)
    yield from _han_viet_variant(tokens, cfg)
