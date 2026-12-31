"""The four-stage matcher: parsing, role hypotheses, aggregation and decision."""
from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Optional

from . import arabic, chinese, eastasian, epithets, evidence, foreign, strangers, variants
from .config import ORDERS, Config
from .metrics import jaro_winkler
from .normalize import normalize
from .resources import core
from .scripts import MAJOR, RAW_SCRIPT, primary_script, script_counts
from .similarity import Component, TokenList, TokenScorer, compare_lists, is_muhammad
from .tables import TURKIC_PATRONYMIC_WORDS
from .tokens import Token, join_tokens
from .transliterate import is_pinyin, pinyin, simplify, slavic_fold, translit_word, transliterate

MATCH, REVIEW, NO_MATCH = "match", "review", "no_match"

_PATRONYMIC = re.compile(r"(ovich|evich|avich|ovitch|evitch|ovitsch|ewitsch|owitsch|ovych|evych|avych|ivich|ovuch|ovna|evna|"
                         r"avna|auna|euna|ouna|ichna|ivna)$")
_FEMININE = re.compile(r"(ovna|evna|avna|auna|euna|ouna|ichna|ivna)$")
_CALIBRATED = ("Devanagari", "Bengali", "Tamil", "Telugu", "Kannada", "Malayalam", "Gujarati", "Gurmukhi", "Hangul",
               "Han", "Katakana")

_FOREIGN_KIND = {"Hangul": "hang", "Han": "han", "Katakana": "kata"}


# ------------------------------------------------------------------ parsed names

@dataclass
class Hypothesis:
    """One assignment of tokens to surname and given name."""
    family: TokenList
    given: TokenList
    kind: str                        # FG, GF, S, G, F2 ...
    why: str
    patronymic: Optional[Token] = None
    ambiguous: bool = False          # the patronymic may really be a surname


class Variant:
    """One reading of a name (script group, Japanese reading, alias ...)."""

    def __init__(self, label, norm, trans, primary=None, tokens=None):
        self.label = label
        self.norm = norm
        self.trans = trans
        self.primary = primary or norm.primary
        self.tokens = trans.tokens if tokens is None else tokens
        self.reduced = False             # titles and epithets were set aside
        self.nickname = False            # a single alias word, only comparable with single words
        #: Chinese readings of Hangul would otherwise compete with ordinary Korean names
        self.needs_pinyin = label == eastasian.CHINESE_IN_KOREAN or label.startswith("Hangul by sound ") and "(" not in label
        self._pinyin = None
        self._hypotheses = {}
        self._without_muhammad = None

    @property
    def is_pinyin(self):
        """All words are Pinyin, so the name can be Chinese."""
        if self._pinyin is None:
            self._pinyin = bool(self.tokens) and all(is_pinyin(t.text) for t in self.tokens)
        return self._pinyin

    def without_muhammad(self):
        """The variant without a leading Muhammad (names of three or more tokens only)."""
        if self._without_muhammad is None:
            droppable = len(self.tokens) >= 3 and not self.trans.structured and is_muhammad(self.tokens[0])
            self._without_muhammad = (Variant(self.label, self.norm, self.trans, self.primary, self.tokens[1:])
                                      if droppable else self)
        return self._without_muhammad

    def to_dict(self):
        return {
            "label": self.label, "clean": self.norm.clean, "script": self.primary,
            "tokens": [{"text": t.text, "native": t.native,
                        "alternatives": [{"channel": a.channel, "text": a.text, "weight": round(a.weight, 4)} for a in t.alts]}
                       for t in self.tokens],
            "log": [entry._asdict() for entry in self.trans.log]}


class ParsedName:
    """A name after stages 1 and 2. Pass it to ``match`` to avoid parsing the same name again."""

    def __init__(self, raw, order, norm, variants, config):
        self.raw, self.order, self.norm, self.variants, self.config = raw, order, norm, variants, config
        self.has_muhammad = any(is_muhammad(t) for v in variants for t in v.tokens)
        self.embedding = None

    def __repr__(self):
        return f"ParsedName({self.raw!r}, {len(self.variants)} variant(s))"

    def to_dict(self):
        n = self.norm
        return {"raw": self.raw, "clean": n.clean, "script": n.primary, "scripts": n.counts, "titles": n.titles,
                "aliases": n.aliases, "notes": n.notes, "variants": [v.to_dict() for v in self.variants]}


# ------------------------------------------------------------------ results

@dataclass
class Alignment:
    """How the best score was reached."""
    score: float
    family: Optional[Component] = None
    given: Optional[Component] = None
    role_a: str = "-"
    role_b: str = "-"
    why_a: str = ""
    why_b: str = ""
    swapped: bool = False
    exact: bool = False
    homophones: bool = False
    odds: float = 0.0               # what the general model says
    evidence: object = None         # the words that it paired
    arabic_odds: Optional[float] = None     # what the models of Arabic names and of spelling variants say, when they apply
    variant_odds: Optional[float] = None
    conflict: bool = False          # each name has a word that the other lacks
    notes: list = field(default_factory=list)
    variant_a: Optional[Variant] = None
    variant_b: Optional[Variant] = None


@dataclass
class MatchResult:
    """Outcome of comparing two names."""
    a: ParsedName
    b: ParsedName
    score: float                    # calibrated score, 0..1
    raw_score: float                # before per-script calibration
    decision: str                   # match, review or no_match
    best: Alignment
    rules: list                     # rules that contributed, e.g. nickname, initial, name-pack
    calibration: Optional[tuple] = None     # (script, operating point)

    @property
    def is_match(self):
        return self.decision == MATCH

    @property
    def surname_score(self):
        return self.best.family.score if self.best.family else None

    @property
    def given_score(self):
        return self.best.given.score if self.best.given else None

    def explain(self):
        """Readable trace of all four stages."""
        from .report import render_match
        return render_match(self)

    def to_dict(self, trace=False):
        """JSON-ready summary; *trace* adds the parsed variants of both names."""
        b = self.best
        out = {
            "name_a": self.a.raw, "name_b": self.b.raw, "score": self.score, "raw_score": self.raw_score,
            "decision": self.decision, "surname_score": self.surname_score, "given_score": self.given_score,
            "rules": self.rules, "notes": b.notes, "roles": {"a": b.role_a, "b": b.role_b},
            "surname": b.family.to_dict() if b.family else None, "given": b.given.to_dict() if b.given else None}
        if self.calibration:
            out["calibration"] = {"script": self.calibration[0], "threshold": self.calibration[1]}
        if trace:
            out["a"], out["b"] = self.a.to_dict(), self.b.to_dict()
        return out


# ------------------------------------------------------------------ patronymics

def _patronymic(t):
    """(stem, feminine) when the token looks like an East-Slavic patronymic, else None."""
    if t._patronymic is False:
        t._patronymic = None
        for r in t.readings:
            m = _PATRONYMIC.search(r.text)
            if m and len(r.text) >= 7:
                t._patronymic = r.text[:m.start()], bool(_FEMININE.search(r.text))
                break
    return t._patronymic


def _patronymic_stems(t):
    return [s for s in dict.fromkeys(_PATRONYMIC.sub("", r.text) for r in t.readings) if s]


def _split_patronymic(variant, cfg):
    """Alternatives (tokens, patronymic, ambiguous) for the role hypotheses."""
    toks = variant.tokens
    n = len(toks)
    whole = [(toks, None, False)]
    if not cfg.use_patronymics or variant.trans.structured or n < 2:
        return whole

    def without(*drop):
        return [t for i, t in enumerate(toks) if i not in drop]

    for i in range(2, n):                       # "ugli", "kyzy" make the preceding token a patronymic
        if toks[i].text in TURKIC_PATRONYMIC_WORDS:
            return [(without(i, i - 1), toks[i - 1], False)]
    found = [i for i in range(1, n) if _patronymic(toks[i])]
    if len(found) == 2 and found[0] == 1:       # Dmitriy Mikhailovich Zamulevich: the last one is a surname
        return [(without(i), toks[i], False) for i in found]
    if len(found) != 1:
        return whole
    i = found[0]
    if n >= 3:
        return [(without(i), toks[i], False)] if i in (1, n - 1) else whole
    if _patronymic(toks[i])[1]:
        return [(without(i), toks[i], False)]
    return [(without(i), toks[i], True)] + whole      # may be a surname such as Stankievich


# ------------------------------------------------------------------ roles

@lru_cache(maxsize=None)
def _compound_surnames():
    """Two-syllable Chinese surnames written as one Latin word."""
    d = core()
    out = {v.replace(" ", "") for k, vs in d["surnameVariants"].items() if len(k) == 2 for v in vs}
    out |= {"".join(pinyin(c) or "" for c in name) for name in d["compound"].split(" ")}
    out |= {"auyeung", "ouyang", "owyong", "szeto", "sitou", "sima", "zhuge", "shangguan", "moqi", "yuchi"}
    return frozenset(out - {""})


def _roles(variant, order, toks):
    """(family tokens, given tokens, kind, explanation) candidates."""
    trans, n = variant.trans, len(toks)
    if trans.structured:
        if trans.given_first:
            return [(trans.family, trans.given, "GF", "script-defined (given-first, Western name)")]
        return [(trans.family, trans.given, "FG", "script-defined (surname-mode)")]
    if n == 0:
        return []
    if n == 1:
        return [(toks, [], "S", "single token as surname"), ([], toks, "G", "single token as given name")]

    def surname_note(k):
        return f" ({k}-token surname)" if k > 1 else ""

    def family_first(k):
        return toks[:k], toks[k:], "FG", "family-first" + surname_note(k)

    def given_first(k):
        return toks[n - k:], toks[:n - k], "GF", "given-first" + surname_note(k)

    sizes = (1, 2) if n >= 3 else (1,)
    if order == "comma":
        return [family_first(min(max(variant.norm.family_size, 1), n - 1))]
    out = []
    for k in sizes:
        if order != "family-first":
            out.append(given_first(k))
        if order != "given-first":
            out.append(family_first(k))
    if n == 2 and toks[0].text + toks[1].text in _compound_surnames():
        out.append((toks, [], "F2", "compound surname"))
    return out


# ------------------------------------------------------------------ matcher

class NameMatcher:
    """Compares names under one configuration.

    >>> from namematch import NameMatcher
    >>> NameMatcher(threshold=0.8).match("Bill Gates", "William H. Gates").decision
    'match'

    Settings can be given as keyword arguments (see :class:`namematch.Config`) or as a ``Config`` object, and changed
    later with :meth:`configure`.  Parsed names and token similarities are cached per instance.
    """

    def __init__(self, config=None, **settings):
        base = config or Config()
        self._parse_cache = OrderedDict()
        self._apply(base.replace(**settings) if settings else base)

    @property
    def config(self):
        return self._config

    def configure(self, **settings):
        """Change settings; caches are cleared."""
        self._apply(self._config.replace(**settings))
        return self

    def _apply(self, config):
        self._config = config
        self._parse_cache.clear()
        self._sim = TokenScorer(config)

    # ---- stages 1 + 2
    def parse(self, name, order="auto"):
        """Normalise and transliterate a name into its possible readings."""
        if order not in ORDERS:
            raise ValueError(f"order must be one of {', '.join(ORDERS)}; got {order!r}")
        key = (name, order)
        parsed = self._parse_cache.get(key)
        if parsed is None:
            parsed = self._parse_cache[key] = self._parse(name, order)
            if len(self._parse_cache) > 5_000:
                self._parse_cache.popitem(last=False)
        return parsed

    def _normalize(self, text, order="auto"):
        return normalize(text, order, self._config.drop_particles, self._config.repair_homoglyphs,
                         self._config.use_epithets)

    def _parse(self, text, order):
        cfg = self._config
        norm = self._normalize(text, order)
        variants = []
        groups = []                             # "王伟 Wang Wei" -> one group per script
        for t in norm.tokens:
            script = primary_script(script_counts(t))
            if groups and (groups[-1][0] == script or t.isdigit() or t == "·"):     # not scripts of their own
                groups[-1][1].append(t)
            else:
                groups.append((script, [t]))
        if 1 < len(groups) <= 3 and len({s for s, _ in groups}) > 1:
            for i, (script, toks) in enumerate(groups, 1):
                sub = replace(norm, tokens=toks, clean=" ".join(toks), primary=script, counts=script_counts("".join(toks)))
                variants.append(Variant(f"script group {i} ({script})", sub, transliterate(sub, cfg)))
        else:
            variants.append(Variant("main", norm, transliterate(norm, cfg)))
        self._add_readings(variants, norm)
        if norm.reduced:
            sub, extra = self._normalize(norm.reduced), []
            if sub.tokens and sub.tokens != norm.tokens:
                extra.append(Variant("without title or epithet", sub, transliterate(sub, cfg)))
                self._add_readings(extra, sub)
                for v in extra:
                    v.reduced = True
                variants += extra
        for alias in norm.aliases:
            sub = self._normalize(alias)
            if sub.tokens:
                variants.append(Variant(f"alias “{alias}”", sub, transliterate(sub, cfg)))
                if len(sub.tokens) == 1 and len(norm.tokens) > 1:       # John "Jack" Smith: Jack Smith, but not any Jack
                    variants[-1].nickname = True
                    sub = self._normalize(f"{alias} {norm.tokens[-1]}")
                    variants.append(Variant(f"alias “{alias}” with the surname", sub, transliterate(sub, cfg)))
        return ParsedName("" if text is None else str(text), order, norm, variants, cfg)

    def _add_readings(self, variants, norm):
        for source in (eastasian, foreign):
            for label, trans in source.extra_variants(norm, self._config):
                variants.append(Variant(label, norm, trans))

    def _hypotheses(self, variant, order):
        out = variant._hypotheses.get(order)
        if out is None:
            cfg, out = self._config, []
            for toks, patronymic, ambiguous in _split_patronymic(variant, cfg):
                for family, given, kind, why in _roles(variant, order if order != "auto" else variant.norm.order, toks):
                    if patronymic:
                        why += f" + patronymic “{patronymic.text}” set aside"
                    out.append(Hypothesis(TokenList(family, False, cfg), TokenList(given, True, cfg), kind, why,
                                          patronymic, ambiguous))
            variant._hypotheses[order] = out
        return out

    # ---- stage 4
    def _patronymic_similarity(self, a, b):
        best = self._sim(a, b).score
        for x in _patronymic_stems(a):
            for y in _patronymic_stems(b):
                if x == y:
                    return 1.0
                fx, fy = slavic_fold(x), slavic_fold(y)
                if fx == fy:
                    return 0.95
                best = max(best, self._sim(Token(x), Token(y)).score, jaro_winkler(fx, fy) ** self._config.sharpness)
        return best

    def _combine(self, x, y, notes=None):
        """Score two role hypotheses; readable notes are only collected when a list is passed."""
        c = self._config
        fam = compare_lists(x.family, y.family, True, self._sim, c)
        giv = compare_lists(x.given, y.given, False, self._sim, c)
        if fam is None and giv is None:
            return None
        if fam is None:
            score = giv.score
        elif giv is None:
            score = fam.score
        else:
            score = c.surname_weight * fam.score + c.given_weight * giv.score
        note = notes.append if notes is not None else lambda text: None

        if score > c.initial_only_cap:
            rows = [r for part in (fam, giv) if part for r in part.similarities()]
            if (any(s.rule == "initial" or len(p.text) == 1 or len(q.text) == 1 for p, q, s in rows)
                    and not any(len(p.text) >= 3 and len(q.text) >= 3 and s.score >= 0.85 for p, q, s in rows)
                    and any(len(t.text) == 1 for h in (x, y) for part in (h.family, h.given) for t in part.tokens)):
                score = c.initial_only_cap
                note(f"only initials agree (no full-name token matched) → capped at {score:g}")
        swapped = {x.kind, y.kind} == {"GF", "FG"}
        if swapped:
            score *= c.swap_penalty
            note(f"name-order swap penalty ×{c.swap_penalty:g}")
        xf, xg, yf, yg = len(x.family), len(x.given), len(y.family), len(y.given)
        if c.struct_penalty < 1 and xf and xg and yf and yg and xf != yf and xf + xg == yf + yg:
            score *= c.struct_penalty
            note(f"surname/given boundary differs ({xf}+{xg} vs {yf}+{yg}) ×{c.struct_penalty:g}")
        if {x.kind, y.kind} == {"S", "G"}:
            score *= 0.9
            note("surname/given role mismatch ×0.9")
        if x.patronymic and y.patronymic:
            sim, names = self._patronymic_similarity(x.patronymic, y.patronymic), (x.patronymic.text, y.patronymic.text)
            if x.ambiguous or y.ambiguous:
                # A two-token name ending in a patronymic may really carry a surname: require near-equality.
                as_surname = (c.given_weight * giv.score if giv else 0) + c.surname_weight * sim
                if sim < 0.9 and as_surname < score:
                    score = as_surname
                    note("ambiguous patronymic/surname “{}” vs “{}” ({:.2f}) scored as a surname".format(*names, sim))
            elif sim < 0.62 and score > c.patronymic_cap:
                score = c.patronymic_cap
                note("patronymic conflict “{}” vs “{}” ({:.2f}) → capped at {:g}".format(*names, sim, score))
            else:
                note("patronymics agree ({} ~ {})".format(*names))
        if fam and fam.score < c.surname_veto and score > c.veto_cap:
            score = c.veto_cap
            note(f"hard constraint: surname similarity {fam.score:.2f} < {c.surname_veto:g} → capped at {score:g}")
        return score, fam, giv, swapped

    def _compare_variants(self, va, vb, order_a, order_b):
        c = self._config
        best, top = None, None
        for x in self._hypotheses(va, order_a):
            for y in self._hypotheses(vb, order_b):
                r = self._combine(x, y)
                if r and (best is None or r[0] > best[0]):
                    best, top = r, (x, y)
        found = None
        if best:
            x, y = top
            notes = []
            self._combine(x, y, notes)
            found = Alignment(best[0], best[1], best[2], x.kind, y.kind, x.why, y.why, best[3], notes=notes)

        for rule in (self._joined, self._partial):
            other = rule(va, vb)
            if other and (found is None or other.score > found.score):
                found = other
        if found and c.use_vietnamese:
            vn = eastasian.vietnamese_score(va, vb, lambda p, q: self._sim(p, q).score)
            if vn:
                found.score = vn[0]
                found.notes.append(vn[1])
        ca, cb, han = va.norm.clean, vb.norm.clean, va.primary == vb.primary == "Han"
        if found is None:
            if not ca.strip("· ") or not cb.strip("· "):     # nothing, or only the separator of foreign names
                return Alignment(0.0, notes=["empty name"])
            found = Alignment(0.0, notes=["no readable tokens"])     # e.g. characters without a transliteration
        if ca and ca == cb:
            found.score, found.exact = 1.0, True
            found.notes.insert(0, "exact match after Stage-1 normalization")
        elif han and simplify(ca) == simplify(cb):
            found.score, found.exact = 1.0, True
            found.notes.insert(0, "exact after traditional→simplified fold")
        elif han and chinese.canonical(ca.replace(" ", "")) == chinese.canonical(cb.replace(" ", "")):
            found.score, found.exact = 1.0, True
            found.notes.insert(0, "the same characters in their Japanese and Chinese forms")
        elif han and chinese.loose(ca.replace(" ", "")) == chinese.loose(cb.replace(" ", "")):
            found.score, found.exact = max(found.score, 0.95), True
            found.notes.insert(0, "forms of the same characters that lists use for one another")
        elif han and found.score > c.native_cap and not ("·" in va.norm.tokens and "·" in vb.norm.tokens):
            found.score, found.homophones = c.native_cap, True
            found.notes.append("same-script mismatch: different Han characters share a reading (homophones) "
                               f"→ capped at {c.native_cap:g}")
        if han and not found.exact and found.score > c.other_surname_cap and chinese.other_surname(ca, cb):
            found.score = c.other_surname_cap
            found.notes.append(f"the surnames share neither characters nor a reading → capped at {c.other_surname_cap:g}")
        return found

    def _joined(self, va, vb):
        """Concatenated vs split syllables: Wei Ming = Weiming, Mohan Das = Mohandas."""
        na, nb = len(va.tokens), len(vb.tokens)
        if na == nb or min(na, nb) < 1 or max(na, nb) > 4:
            return None
        c = self._config
        a, b = join_tokens(va.tokens, c.alt_weight), join_tokens(vb.tokens, c.alt_weight)
        r = self._sim(a, b)
        if r.score < 0.9:
            return None
        return Alignment(r.score * c.join_penalty, Component(r.score, "joined tokens", [(a, b, r)]), None, "J", "J",
                         "tokens joined", "tokens joined",
                         notes=[f"concatenated vs split syllables: joined tokens “{a.text}” ~ “{b.text}” ({r.score:.2f})"])

    def _partial(self, va, vb):
        """Mononym vs full name: the single token is compared with every token of the longer name."""
        c = self._config
        if not c.use_partial_names or va.primary != "Latin" or vb.primary != "Latin" or va.nickname or vb.nickname:
            return None
        if len(va.tokens) == 1 and len(vb.tokens) >= 2:
            single, others, flip = va.tokens[0], vb.tokens, False
        elif len(vb.tokens) == 1 and len(va.tokens) >= 2:
            single, others, flip = vb.tokens[0], va.tokens, True
        else:
            return None
        if len(single.text) < 4 or single.initial:
            return None
        options = [(self._sim(single, t), t) for t in others if len(t.text) >= 4]
        if not options:
            return None
        r, partner = max(options, key=lambda o: o[0].score)
        if r.score < 0.85:
            return None
        why = ("partial name", "single-token name") if flip else ("single-token name", "partial name")
        return Alignment(
            r.score * c.partial_credit, None,
            Component(r.score, "partial name", [(single, partner, r)], [t for t in others if t is not partner],
                      len(others) - 1, flip), "P", "P", *why,
            notes=[f"partial-name rule: single token “{single.text}” matches “{partner.text}” ({r.score:.2f}) "
                   f"× {c.partial_credit:g} for the unmatched remainder"])

    # ---- public API
    def match(self, a, b, order_a="auto", order_b="auto"):
        """Compare two names (strings or :class:`ParsedName`) and return a :class:`MatchResult`.

        *order_a* / *order_b* force the name order (``family-first`` or ``given-first``) of string arguments.
        """
        pa, pb = self._parsed(a, order_a), self._parsed(b, order_b)
        return self._match_parsed(pa, pb)

    def score(self, a, b):
        """Only the score of :meth:`match`."""
        return self.match(a, b).score

    def decide(self, score):
        c = self._config
        return MATCH if score >= c.threshold else REVIEW if score >= c.grey_low else NO_MATCH

    def index(self, names=()):
        """Build a searchable :class:`namematch.index.NameIndex` over *names*."""
        from .index import NameIndex
        return NameIndex(self, names)

    def _parsed(self, name, order):
        if not isinstance(name, ParsedName):
            return self.parse(name, order)
        if name.config != self._config:
            raise ValueError("this ParsedName was created under a different configuration; parse the name again")
        return name

    def _match_parsed(self, pa, pb):
        c = self._config
        drop_a = c.use_muhammad and pa.has_muhammad and not pb.has_muhammad
        drop_b = c.use_muhammad and pb.has_muhammad and not pa.has_muhammad
        best = None
        for va in pa.variants:
            va = va.without_muhammad() if drop_a else va
            for vb in pb.variants:
                vb = vb.without_muhammad() if drop_b else vb
                if (va.needs_pinyin and not vb.is_pinyin) or (vb.needs_pinyin and not va.is_pinyin):
                    continue
                if eastasian.CHINESE_IN_KOREAN in (va.label, vb.label) and "Han" in (va.primary, vb.primary):
                    continue                    # the Korean reading of the characters is compared directly
                if (va.reduced or vb.reduced) and not _comparable_reduced(va, vb):
                    continue
                r = self._compare_variants(va, vb, pa.order, pb.order)
                if va.reduced or vb.reduced:
                    same = pa.norm.number and pa.norm.number == pb.norm.number
                    r.score *= c.epithet_same_number if same else c.epithet_credit
                    r.notes.append("title, epithet or number set aside")
                if best is None or r.score > best.score:
                    best = r
                    best.variant_a, best.variant_b = va, vb
            if best.score >= 1:
                break
        if c.use_conflicts and best.score > 0.8 and not best.exact and best.variant_a:
            self._apply_conflicts(pa, pb, best)
        raw = min(1.0, max(0.0, best.score))
        weighed = self._weigh_chinese(pa, pb, best) if c.use_chinese_model else None
        score, calibration = (weighed, None) if weighed is not None else self._calibrate(raw, best)
        if c.use_evidence_model and (weighed is None or not c.use_chinese_model):
            weighed = self._weigh_evidence(pa, pb, best, score)
            score, calibration = (weighed, None) if weighed is not None else (score, calibration)
            if weighed is not None:
                arabic_score = self._weigh_arabic(pa, pb, best, score) if c.use_arabic_model else None
                if arabic_score is not None:
                    score = arabic_score
                elif evidence.two_scripts(best.evidence):
                    score = self._evidence_score(pa, pb, best, best.odds + evidence.TWO_SCRIPTS)
                elif c.use_variant_model:
                    score = self._weigh_variants(pa, pb, best, score)
        if c.use_stranger_model and score >= strangers.GATE and not best.exact:
            score = self._weigh_strangers(pa, pb, best, raw, score)
        na, nb = pa.norm.number, pb.norm.number
        if na and nb and na != nb and score > c.number_cap and (pa.norm.number_certain or pb.norm.number_certain):
            score = c.number_cap
            best.notes.append(f"different regnal or generational numbers ({na} vs {nb}) → capped at {c.number_cap:g}")
        if pa.norm.places[1] or pb.norm.places[1]:
            ceiling, why = self._place_ceiling(pa.norm, pb.norm)
            if score > ceiling:
                score = ceiling
                best.notes.append(f"{why} → capped at {ceiling:g}")
        return MatchResult(pa, pb, score, raw, self.decide(score), best, _fired_rules(best), calibration=calibration)

    def _weigh_strangers(self, pa, pb, best, raw, score):
        """The score after the check for look-alikes: the closest strangers of a long list. It never lifts a score over a cap."""
        values = strangers.features(pa, pb, best, raw, score, best.arabic_odds, best.variant_odds)
        if values is None:
            return score
        odds = strangers.log_odds(values)
        new = strangers.to_score(odds, best.score >= 1)
        if best.variant_odds is not None:               # learned from genealogists, who know spellings better than this check does
            new = (new + score) / 2
        elif best.arabic_odds is not None:
            new = min(new, score)
        if new > score and (any("capped at" in n for n in best.notes) or evidence.different_syllables(pa, pb)
                            or best.evidence and evidence.other_root(best.evidence, best)):
            return score
        best.notes.append(f"look-alike check: log-odds {odds:+.1f} ({score:.2f} → {new:.2f})")
        return new

    def _weigh_chinese(self, pa, pb, best):
        """Score of a Chinese name against a Latin one from all evidence, or None when the model does not apply."""
        c = self._config
        if best.exact or not best.variant_a:
            return None
        if chinese.is_chinese(pa.norm) and pb.norm.primary == "Latin":
            e = chinese.evidence(pa, pb)
        elif chinese.is_chinese(pb.norm) and pa.norm.primary == "Latin":
            e = chinese.evidence(pb, pa)
        else:
            return None
        if e is None:
            return None
        odds = chinese.log_odds(chinese.features(e, best))
        best.odds = odds
        best.notes += chinese.describe(e, odds)
        if chinese.surname_only(e, best):
            best.notes.append(f"nothing links the given names → capped at {c.surname_only_cap:g}")
            return min(c.surname_only_cap, chinese.to_score(odds))
        score = chinese.to_score(odds)
        return max(score, best.score) if odds > 0 else score            # an exact reading stays at 1

    def _weigh_evidence(self, pa, pb, best, calibrated):
        """Score of two names in any scripts from the learned spellings and the rules, or None when there is no model."""
        c = self._config
        if best.exact or not best.variant_a:
            return None
        e = evidence.evidence(pa, pb)
        if e is None:
            return None
        odds = evidence.log_odds(evidence.features(e, best, pa, pb, calibrated))
        best.odds, best.evidence = odds, e
        best.notes += evidence.describe(e, odds)
        return self._evidence_score(pa, pb, best, odds)

    def _evidence_score(self, pa, pb, best, odds):
        c, e = self._config, best.evidence
        score = chinese.to_score(odds, 0.5)
        if odds > 0:                                                    # an exact reading stays at 1
            score = max(score, best.score)
        ceiling, why = self._ceiling(pa, pb) if c.use_conflicts else (1.0, "")
        if best.conflict and ceiling > c.native_cap:
            ceiling, why = c.native_cap, "each name has a word the other lacks"
        if ceiling > c.other_root_cap and evidence.other_root(e, best):
            ceiling, why = c.other_root_cap, "the endings agree, other letters do not"
        if best.score < ceiling and evidence.different_syllables(pa, pb):
            ceiling, why = best.score, "different Pinyin syllables"
        if score > ceiling and why not in "".join(best.notes):
            best.notes.append(f"{why} → capped at {ceiling:.2g}")
        return min(score, ceiling)

    def _weigh_arabic(self, pa, pb, best, score):
        """The score of two names of Arabic origin, None for other names."""
        c, readings = self._config, arabic.pair(pa.norm.raw, pb.norm.raw)
        if not readings:
            return None
        odds = arabic.log_odds(arabic.features(*readings, best.score, score, best.odds, _numbers(pa, pb)))
        best.arabic_odds = odds
        best.notes += arabic.describe(*readings, odds)
        ceiling, why = self._ceiling(pa, pb) if c.use_conflicts else (1.0, "")
        score = chinese.to_score(odds, 0.5)
        if score > ceiling and why not in "".join(best.notes):
            best.notes.append(f"{why} → capped at {ceiling:.2g}")
        return min(score, ceiling)

    def variant_features(self, result):
        """Figures for the model of spelling variants, or None when no words in Latin letters differ. Used to train it."""
        pa, pb, best = result.a, result.b, result.best
        found = best.evidence and self._variants(pa, pb, best)
        if not found or self._config.use_arabic_model and arabic.pair(pa.norm.raw, pb.norm.raw):
            return None
        return self._variant_features(pa, pb, best, found, result.score)

    @staticmethod
    def _variants(pa, pb, best):
        return None if evidence.different_syllables(pa, pb) else variants.compare_names(best.evidence)

    @staticmethod
    def _variant_features(pa, pb, best, found, score):
        plain = pa.norm.nfkc.isascii() and pb.norm.nfkc.isascii()
        return variants.features(best.evidence, found, plain, score, best.odds, _numbers(pa, pb))

    def _weigh_variants(self, pa, pb, best, score):
        """The score of two names in Latin letters that differ in the spelling of some words; other names keep the one they have."""
        found = self._variants(pa, pb, best)
        if not found:
            return score
        values = self._variant_features(pa, pb, best, found, score)
        odds = variants.log_odds(values)
        best.variant_odds = odds
        best.notes += variants.describe(found, odds)
        if variants.unsupported(values):
            odds = min(odds, best.odds)                                 # a shared first name says nothing about the surnames
        ceiling, why = self._ceiling(pa, pb) if self._config.use_conflicts else (1.0, "")
        before, score = score, chinese.to_score(odds, 0.5)
        if variants.respelled(values):
            score = max(score, before)
        if score > ceiling and why not in "".join(best.notes):
            best.notes.append(f"{why} → capped at {ceiling:.2g}")
        return min(score, ceiling)

    def _apply_conflicts(self, pa, pb, best):
        """Evidence against a match that averaging over the words would hide."""
        c, sim = self._config, self._sim
        va, vb = best.variant_a, best.variant_b
        ta, tb = va.tokens, vb.tokens
        if va.primary == vb.primary and len(ta) >= 3 and len(tb) >= 3 and not _patronymics_present(ta, tb):
            cells = sorted(((max(sim(x, y).score, sim(y, x, True).score), i, j) for i, x in enumerate(ta)
                            for j, y in enumerate(tb)), reverse=True)
            free_a, free_b = set(range(len(ta))), set(range(len(tb)))
            for score, i, j in cells:
                if score >= 0.7 and i in free_a and j in free_b:
                    free_a.discard(i)
                    free_b.discard(j)
            joined_a, joined_b = "".join(t.text for t in ta), "".join(t.text for t in tb)
            left_a = [ta[i].text for i in free_a if len(ta[i].text) > 2 and ta[i].text[:5] not in joined_b]
            left_b = [tb[j].text for j in free_b if len(tb[j].text) > 2 and tb[j].text[:5] not in joined_a]
            if left_a and left_b:
                best.score *= c.conflict_factor
                best.conflict = True
                best.notes.append(f"each name has a word the other lacks (“{left_a[0]}” / “{left_b[0]}”) ×{c.conflict_factor:g}")
        ceiling, why = self._ceiling(pa, pb)
        if best.score > ceiling:
            best.score = ceiling
            best.notes.append(f"{why} → capped at {ceiling:g}")

    def _ceiling(self, pa, pb):
        """(highest possible score, reason) for names that exclude each other, however similar they are."""
        c, sim = self._config, self._sim
        fa, fb = pa.norm.filiation, pb.norm.filiation
        if fa and fb:
            (son_a, father_a), (son_b, father_b) = [[Token(translit_word(w) or w) for w in f] for f in (fa, fb)]
            if (sim(son_a, father_b).score >= 0.85 and sim(father_a, son_b).score >= 0.85
                    and max(sim(son_a, son_b).score, sim(father_a, father_b).score) < 0.7):
                return c.filiation_cap, f"father and son exchanged ({' bin '.join(fa)} vs {' bin '.join(fb)})"
        da, db = ({t for t in p.norm.tokens if t.isdigit()} for p in (pa, pb))
        if da and db and da.isdisjoint(db):
            return c.number_cap, "different numbers"
        return 1.0, ""

    def _place_ceiling(self, na, nb):
        """(highest possible score, reason) for names of which at least one has a place: Otto, Count of Lippe."""
        c, ((words_a, places_a, title_a), (words_b, places_b, title_b)) = self._config, (na.places, nb.places)
        near = lambda x, others: any(self._sim(Token(translit_word(x) or x), Token(translit_word(y) or y)).score >= 0.8 for y in others)
        if places_a and places_b:
            if any(near(p, places_b) for p in places_a):
                return 1.0, ""
            return (c.place_cap if min(words_a, words_b) < 2 else c.lone_title_cap,
                    f"different places ({' '.join(places_a)} vs {' '.join(places_b)})")
        words, places, title, other = (words_a, places_a, title_a, nb) if places_a else (words_b, places_b, title_b, na)
        if (words == 1 and title and other.primary == "Latin" and not other.titles and epithets.plain_name(other.tokens)
                and not any(near(p, other.tokens) for p in places)):
            return c.lone_title_cap, "one name with a title against a longer name"
        return 1.0, ""

    def _calibrate(self, score, best):
        """Move the script's own operating point onto the global threshold (monotone, so ranking is unchanged)."""
        c = self._config
        if not c.use_script_calibration or score >= 1:
            return score, None
        if best.variant_a.primary == best.variant_b.primary == "Han" and score <= c.native_cap:
            return score, None                  # different characters: nothing to make up for
        script = _calibration_script(best.variant_a.norm.raw, best.variant_b.norm.raw)
        if script in ("Hangul", "Han", "Katakana") and not any(
                t.src == "foreign" and t.kind == _FOREIGN_KIND[script] for v in (best.variant_a, best.variant_b)
                for t in v.tokens):
            return score, None                  # native Korean, Chinese and Japanese names keep the global threshold
        point = c.script_thresholds.get(script)
        if not point or abs(point - c.threshold) <= 0.005:
            return score, None
        t = c.threshold
        score = t + (score - point) * (1 - t) / (1 - point) if score >= point else score * t / point
        return min(1.0, max(0.0, score)), (script, point)


def _patronymics_present(ta, tb):
    return any(_patronymic(t) for t in ta) or any(_patronymic(t) for t in tb)


def _numbers(pa, pb):
    """1 for the same regnal or generational number, -1 for different ones, 0.5 when only one name has one, 0 without any."""
    x, y = pa.norm.number, pb.norm.number
    return 0.0 if not x and not y else 1.0 if x == y else -1.0 if x and y else 0.5


def _comparable_reduced(va, vb):
    """Two reduced names have both lost information, and a single word left is only compared with a single word."""
    if va.reduced and vb.reduced:
        return False
    x, y = (va, vb) if va.reduced else (vb, va)
    return len(x.tokens) > 1 or len(y.tokens) == 1


def _fired_rules(best):
    out = {}
    for part in (best.family, best.given):
        for p in part.pairs if part else ():
            if p.rule not in ("exact", "none") and not p.rule.startswith("jaro-winkler"):
                out[p.rule.split(" (")[0]] = None
            if p.via:
                out["alt-reading"] = None
    return list(out)


@lru_cache(maxsize=10_000)
def _script_class(raw):
    found = {RAW_SCRIPT[c] for c in raw}
    for script in _CALIBRATED:
        if script in found:
            return script
    return "other" if any(ord(c) > 0x24F and MAJOR[c] in "LM" for c in raw) else None


def _calibration_script(a, b):
    x, y = _script_class(a), _script_class(b)
    if x and y:
        return x if x == y else None
    return x or y
