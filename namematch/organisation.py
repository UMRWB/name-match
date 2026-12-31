"""Organisation names: legal forms, words with the same meaning in other languages, numbers, acronyms and spacing.

Data: legal forms and organisation vocabulary of rigour (MIT, OpenSanctions).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import NamedTuple

from .normalize import Normalized, fold_text, mend_homoglyphs
from .resources import organisation_data
from .scripts import MAJOR, SCRIPT, primary_script, script_counts
from .similarity import Component, Sim
from .tables import ORGANISATION_STEMS, ORGANISATION_WORDS
from .tokens import Alt, Token, join_tokens
from .transliterate import slavic_fold, transliterate

_ZERO = Sim(0.0, "none")
_DOTTED = re.compile(r"\b(?:[^\W\d_]\.){2,}(?:[^\W\d_]\b)?")
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_ADJECTIVE = re.compile(r"([a-z]{3,})(?:sk|ck)(?:iy|ii|ij|i|y|yy|aya|aia|oye|oe|ogo|oy|oi|ikh|im|om)$")
_ROMAN = {r: str(i) for i, r in enumerate("i ii iii iv v vi vii viii ix x".split(), 1)}
_UNSPACED = ("Han", "Hiragana", "Katakana", "Hangul")

#: words that say almost nothing about which organisation it is
_GENERIC = frozenset("""the of and for in de del des du la le les et y e & und fur per a an i na po dlya imeni im
no nr number united publicbody shipper consignee beneficiary branch filial филиал co corp group grp holding intl org assoc union enterprise business trade general""".split())
_CONCEPT_WEIGHT, _GENERIC_WEIGHT, _NUMBER_WEIGHT = 0.5, 0.2, 0.6
_EVIDENCE_FLOOR = 0.7           # below this, two words are simply different


class OrgName(NamedTuple):
    words: list                 # distinctive part of the name
    forms: list                 # removed legal forms
    tokens: list                # Token per word
    concepts: list              # meaning of each word, or ''
    numbers: tuple
    classes: frozenset          # generic classes of the legal forms: LLC, JSC ...


def words_of(text):
    """Lower-case words: S.A.C. and s a c become sac, "&" becomes and."""
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    text = mend_homoglyphs(text, [])
    text = _DOTTED.sub(lambda m: m.group().replace(".", ""), text).replace("&", " and ").replace("+", " and ")
    text = re.sub("[’‘`´']", "", fold_text(text.lower()))
    words = "".join(c if MAJOR[c] in "LMN" else " " for c in text).split()
    out, run = [], []
    for w in words + [""]:
        if len(w) == 1 and not w.isdigit() and SCRIPT[w] not in _UNSPACED:
            run.append(w)
            continue
        out += ["".join(run)] if len(run) > 1 else run
        run = []
        if w:
            out.append(w)
    return out


@lru_cache(maxsize=None)
def _vocabulary():
    data = organisation_data()
    forms, names = data["forms"], _shared_names()
    concepts = {w: c for w, c in data["concepts"].items() if w.count(" ") < 2}
    for concept, words in ORGANISATION_WORDS.items():
        for w in words.split():
            concepts[w] = names.get(concept, concept)
    unspaced = {w for w in list(forms) + list(concepts) if len(w) > 1 and SCRIPT[w[0]] in _UNSPACED}
    return (forms, max(f.count(" ") + 1 for f in forms), concepts, max(f.count(" ") + 1 for f in concepts), unspaced,
            max(map(len, unspaced)))


@lru_cache(maxsize=None)
def _shared_names():
    """Name of a stem concept -> name of the rigour concept with the same English words."""
    known, out = organisation_data()["concepts"], {}
    for concept, stems in ORGANISATION_STEMS.items():
        latin = [s for s in stems.split() if s.isascii() and len(s) > 2]
        votes = Counter(name for word, name in known.items() if word.isascii() and " " not in word
                        for s in latin if word == s or (len(s) > 4 and word.startswith(s)))
        if votes:
            out[concept] = votes.most_common(1)[0][0]
    return out


@lru_cache(maxsize=None)
def _stems():
    names = _shared_names()
    return [(slavic_fold(_roman(stem)), names.get(concept, concept)) for concept, stems in ORGANISATION_STEMS.items() for stem in stems.split()]


def _cut_unspaced(words):
    """Separate known words from names without spaces: 沧澜远洋航运有限公司 -> 沧澜 远洋 航运 有限公司."""
    *_, known, longest = _vocabulary()
    out = []
    for w in words:
        if SCRIPT[w[0]] not in _UNSPACED or len(w) < 3:
            out.append(w)
            continue
        i = start = 0
        while i < len(w):
            size = next((k for k in range(min(longest, len(w) - i), 1, -1) if w[i:i + k] in known), 0)
            if size:
                if start < i:
                    out.append(w[start:i])
                out.append(w[i:i + size])
                i = start = i + size
            else:
                i += 1
        if start < len(w):
            out.append(w[start:])
    return out


#: legal forms written out in Russian, Ukrainian or Belarusian, in either alphabet and with any spelling mistake after the
#: beginning of each word -> the short form
_SLAVIC_FORMS = [(tuple(p.split()), form) for p, form in (
    ("общ с огр отв", "ооо"), ("общ с орг отв", "ооо"), ("obshch s organ otv", "ооо"), ("тов з обм від", "ооо"),
    ("тав з абм адк", "ооо"), ("публичн акц общ", "пао"), ("открыт акц общ", "оао"), ("закрыт акц общ", "зао"),
    ("адкр акц тав", "оао"), ("закр акц тав", "зао"), ("акц общ", "ао"), ("акц тов", "ао"), ("акц тав", "ао"),
)]


@lru_cache(maxsize=None)
def _slavic_forms():
    return [(tuple(slavic_fold(_roman(w)) for w in pattern), form) for pattern, form in _SLAVIC_FORMS]


def _slavic_form(words, i):
    if SCRIPT[words[i][0]] not in ("Cyrillic", "Latin") or len(words[i]) < 6:
        return 0, ""
    folded = [slavic_fold(_roman(w)) for w in words[i:i + 4]]
    for pattern, form in _slavic_forms():
        if len(folded) >= len(pattern) and all(w.startswith(p) for w, p in zip(folded, pattern)):
            return len(pattern), form
    return 0, ""


def strip_legal_forms(words):
    """(other words, removed legal forms). Nothing is removed when only legal forms would be left."""
    forms, longest, *_ = _vocabulary()
    kept, removed, i = [], [], 0
    while i < len(words):
        size, form = _slavic_form(words, i)
        if size:
            removed.append(form)
            i += size
            continue
        for k in range(min(longest, len(words) - i), 0, -1):
            candidate = " ".join(words[i:i + k])
            if candidate in forms and (k > 1 or len(candidate) > 2 or (len(candidate) == 2 and i + 1 in (1, len(words)))):
                removed.append(candidate)
                i += k
                break
        else:
            kept.append(words[i])
            i += 1
    return (kept, removed) if any(_meaning(w) not in _GENERIC and w not in _GENERIC for w in kept) else (list(words), [])


@lru_cache(maxsize=20_000)
def _meaning(word):
    concept = _vocabulary()[2].get(word)
    if concept or len(word) < 4:
        return concept or ""
    script = SCRIPT[word[0]]
    if script in ("Cyrillic", "Latin"):
        fold = slavic_fold(_roman(word))
        return next((c for stem, c in _stems() if fold.startswith(stem)), "")
    return ""


def _roman(word):
    from .transliterate import translit_word
    return translit_word(word) or word


#: legal forms that are also syllables of names (Ong Teng Cheong, Ngo Dinh Diem, Chan Chun-pao, Yoon Doo-joon)
_ALSO_NAMES = frozenset("ong ngo nao pao sha sau doo zao vos tov sas sia gug fie gag kor sad amba".split())


def _in_capitals(form, original):
    """True for PAO in "PAO Rosneft", not for "Pao" or for a text written in capitals throughout."""
    return original.upper() != original and form.upper() in re.findall(r"\w+", original)


def looks_like_organisation(original):
    """2 for a legal form, 1 for a word with an organisation meaning (which may also be a surname: Robert Plant), else 0."""
    joined = _cut_unspaced(words_of(original))
    forms = [f for f in strip_legal_forms(joined)[1] if f not in _ALSO_NAMES or _in_capitals(f, original)]
    if any(len(f) >= 3 or " " in f for f in forms):
        return 2
    return int(any(len(w) > 1 and (w not in _ALSO_NAMES or _in_capitals(w, original)) and _vocabulary()[2].get(w) in _STRONG for w in joined))


_STRONG = frozenset("""co org corp ngo business holding concern consortium agency fund institute fdn industry enterprise
committee kombinat association bureau ministry factory lab university airline shipping bank logistics shipbuilding academy""".split())


def parse(text, cfg):
    """:class:`OrgName` of a raw name."""
    words, removed = strip_legal_forms(_cut_unspaced(words_of(text)))
    forms = _vocabulary()[0]
    classes = frozenset(filter(None, (forms[f].partition("|")[2] for f in removed)))
    tokens, concepts, kept, numbers = [], [], [], []
    longest, meanings, i = _vocabulary()[3], _vocabulary()[2], 0
    while i < len(words):
        phrase = next((k for k in range(min(longest, len(words) - i), 1, -1) if " ".join(words[i:i + k]) in meanings), 0)
        if phrase:
            text = " ".join(words[i:i + phrase])
            tokens.append(Token("".join(map(_roman, words[i:i + phrase])) or text, src="latin", native=text))
            concepts.append(meanings[text])
            kept.append(text)
            i += phrase
            continue
        w = words[i]
        i += 1
        if w == "the":
            continue
        number = _ROMAN.get(w) if i > 1 else None
        if w.isdecimal() or number:
            numbers.append(str(int(number or w)))
            tokens.append(Token(numbers[-1], src="number"))
            concepts.append("#")
            kept.append(w)
            continue
        counts = script_counts(w)
        toks = transliterate(Normalized(w, w, w, [w], counts, primary_script(counts), "auto"), cfg).tokens
        if len(toks) > 1:
            toks = [join_tokens(toks, cfg.alt_weight)]
        if not toks or not toks[0].text:            # no Latin reading: compared as written
            toks = [Token(w, src="latin", native=w)]
        kept.append(w)
        place = _ADJECTIVE.match(toks[0].text)
        if place:                                   # Muromskiy = Murom, Samarskaya = Samara
            base = place.group(1)
            toks = [Token(toks[0].text, toks[0].alts + (Alt("adj", base, 0.95), Alt("adj", base + "a", 0.95)),
                          src=toks[0].src, native=toks[0].native, fold=toks[0].fold, kind=toks[0].kind)]
        tokens += toks
        concepts.append(_meaning(w))
    return OrgName(kept, removed, tokens, concepts, tuple(numbers), classes)


def _weight(token, concept):
    if concept in _GENERIC or token.text in _GENERIC:
        return _GENERIC_WEIGHT
    if concept == "#":
        return _NUMBER_WEIGHT
    return _CONCEPT_WEIGHT if concept else 1.0


def _acronym_runs(short, longer):
    """{index in short: (start, end) in longer} for words that are the initials of a run of words (VKO, NPO)."""
    out = {}
    words = [(j, t.text) for j, t in enumerate(longer.tokens)
             if t.text not in ("and", "i", "of", "the", "for") and longer.concepts[j] != "#"]
    for i, t in enumerate(short.tokens):
        if not 2 <= len(t.text) <= 8 or short.concepts[i] == "#" or len(words) < 2:
            continue
        options = [(size, at) for size in range(2, len(t.text) + 1) for at in range(len(words) - size + 1)
                   if _abbreviates(t.text, [w for _, w in words[at:at + size]])]
        if options:
            size, at = max(options)
            out[i] = words[at][0], words[at + size - 1][0] + 1
    return out


def _abbreviates(short, words):
    """Every word gives its first letter, and compounds may give one more (IEMZ = Izhevskiy Elektro-Mekhanicheskiy Zavod)."""
    if len(short) > len(words) + 2 or (len(words) == 2 and len(short) > 2):
        return False
    if short == "".join(w[0] for w in words):
        return True
    if len(short) < 4 or len(words) < 3:
        return False

    def fits(k, n):
        if n == len(words):
            return k == len(short)
        if k >= len(short) or short[k] != words[n][0]:
            return False
        return fits(k + 1, n + 1) or (k + 1 < len(short) and short[k + 1] in words[n][3:-3] and fits(k + 2, n + 1))
    return fits(0, 0)


def compare(a, b, sim, cfg):
    """(Component, notes, rules) of two parsed organisation names; the same score in both directions."""
    if a.words > b.words:
        part, notes, rules = _compare(b, a, lambda x, y: sim(y, x), cfg)
        return Component(part.score, part.variant, part.similarities(), [], part.extra, flip=True), notes, rules
    return _compare(a, b, sim, cfg)


def _compare(a, b, sim, cfg):
    if not a.tokens or not b.tokens:
        return Component(0.0, "organisation words"), [], []
    notes, rules = [], []
    wa = [_weight(t, c) for t, c in zip(a.tokens, a.concepts)]
    wb = [_weight(t, c) for t, c in zip(b.tokens, b.concepts)]
    cells = []
    for i, x in enumerate(a.tokens):
        for j, y in enumerate(b.tokens):
            ca, cb = a.concepts[i], b.concepts[j]
            if ca == "#" or cb == "#":
                r = Sim(1.0, "exact") if ca == cb and x.text == y.text else _ZERO
            else:
                r = sim(x, y)
                if ca and ca == cb and r.score < cfg.organisation_concept:
                    r = Sim(cfg.organisation_concept, "same-meaning", f"{x.text}~{y.text} ({ca})")
            if r.score >= _EVIDENCE_FLOOR:
                cells.append((r.score, -abs(i - j), i, j, r))
    cells.sort(key=lambda c: (-c[0], -c[1]))
    pair_a, pair_b, rows = {}, {}, []
    for score, _, i, j, r in cells:
        if i not in pair_a and j not in pair_b:
            pair_a[i] = pair_b[j] = score
            rows.append((a.tokens[i], b.tokens[j], r))
    for short, longer, ps, pl in ((a, b, pair_a, pair_b), (b, a, pair_b, pair_a)):
        for i, (start, end) in _acronym_runs(short, longer).items():
            if i not in ps and not any(j in pl for j in range(start, end)):
                ps[i] = cfg.organisation_acronym
                pl.update(dict.fromkeys(range(start, end), cfg.organisation_acronym))
                rules.append("acronym")
                notes.append(f"“{short.tokens[i].text}” = initials of “{' '.join(t.text for t in longer.tokens[start:end])}”")
    for short, longer, ps, pl, ws, wl in ((a, b, pair_a, pair_b, wa, wb), (b, a, pair_b, pair_a, wb, wa)):
        _join_split_words(short, longer, ps, pl, sim, rows)
    ab = sum(w * pair_a.get(i, 0) for i, w in enumerate(wa)) / sum(wa)
    ba = sum(w * pair_b.get(j, 0) for j, w in enumerate(wb)) / sum(wb)
    score = 2 * ab * ba / (ab + ba) if ab + ba else 0.0
    if min(ab, ba) < 0.9 and not any(
            w >= 1 and i in pairs for ws, pairs in ((wa, pair_a), (wb, pair_b)) for i, w in enumerate(ws)):
        score *= cfg.organisation_generic_only          # only words like "trading company" agree
        notes.append("no distinctive word in common")
    if a.numbers and b.numbers and set(a.numbers).isdisjoint(b.numbers):
        score = min(score, cfg.number_cap)
        notes.append(f"different numbers ({' '.join(a.numbers)} vs {' '.join(b.numbers)}) → capped at {cfg.number_cap:g}")
    elif a.classes and b.classes and a.classes.isdisjoint(b.classes):
        score *= cfg.organisation_form_penalty
        notes.append(f"different kinds of legal form ({'/'.join(sorted(a.classes))} vs {'/'.join(sorted(b.classes))}) "
                     f"×{cfg.organisation_form_penalty:g}")
    notes.insert(0, f"weighted share of words found in the other name: {ab:.2f} and {ba:.2f} → harmonic mean")
    if score < 0.97 and "".join(a.words) == "".join(b.words):
        score = 0.97
        notes.append("same letters, different spaces")
    missing = [t for j, t in enumerate(b.tokens) if j not in pair_b]
    return Component(score, "organisation words", rows, missing, max(0, len(b.tokens) - len(a.tokens))), notes, rules


_RUSSIAN_FORMS = frozenset("ooo oao pao ao zao ano fgup fgbu gup mup npo nko ооо оао пао ао зао ано фгуп фгбу гуп муп нпо нко одо".split())


def _writes_russian(name):
    """Russian legal form or Cyrillic letters: АО Первый Канал and AO Pervyi Kanal, but not JSC Channel One."""
    return any(f in _RUSSIAN_FORMS for f in name.forms) or any(SCRIPT[w[0]] == "Cyrillic" for w in name.words)


def is_translated(a, b, part):
    """The names are in two languages: different scripts, or words that only agree in meaning."""
    scripts = [{SCRIPT[c] for w in x.words for c in w if not c.isdigit()} for x in (a, b)]
    return scripts[0].isdisjoint(scripts[1]) or _writes_russian(a) != _writes_russian(b) or any(r.rule == "same-meaning" and p.text[:4] != q.text[:4]
                                                    for p, q, r in part.similarities())


def _join_split_words(short, longer, ps, pl, sim, rows):
    """Pricewaterhouse Coopers = PricewaterhouseCoopers."""
    for i, x in enumerate(short.tokens):
        if i in ps or len(x.text) < 5:
            continue
        for j in range(len(longer.tokens) - 1):
            for k in (2, 3):
                run = range(j, j + k)
                if j + k > len(longer.tokens) or any(n in pl for n in run):
                    continue
                joined = join_tokens(longer.tokens[j:j + k], 0.97)
                r = sim(x, joined)
                if r.score >= 0.93:
                    ps[i] = r.score
                    pl.update(dict.fromkeys(run, r.score))
                    rows.append((x, joined, r))
                    break
