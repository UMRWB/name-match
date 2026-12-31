"""Evidence that a name in Chinese characters and a name in Latin letters are the same name.

Each character has a learned distribution over the ways it is spelt in names: 陳 is Chen, Chan, Tan, Chin, Trần, Jin ...
The distributions come from aligned Wikidata names, smoothed with those of its Mandarin and Cantonese syllables, so that
rare characters inherit the spellings of their readings.  A spelling counts as a log-likelihood ratio against names in
general: a match on a rare surname is stronger evidence than one on Chan.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from typing import NamedTuple

from .resources import cjk_pack, core, foreign_pack, read_data
from .scripts import all_script
from .transliterate import jyutping, pinyin, simplify

MAX_CHUNK = 7               # letters of one character (Japanese readings can be long)
SMOOTH = 4.0                # weight of the readings against the counts of the character itself
FLOOR = 3e-4                # share of spellings that are never seen


@lru_cache(maxsize=1)
def _canonical_table():
    """Traditional and old or new Japanese forms -> simplified, except where the form is another word (芸, 台)."""
    pairs = core()["shinjitai"]
    out = {}
    for a, b in zip(pairs[::2], pairs[1::2]):
        x, y = simplify(a), simplify(b)
        if x != y and pinyin(a) == pinyin(b):
            keep, other = (y, x) if a in _traditional_set() or simplify(b) != b else (x, y)
            out[ord(other)] = keep
    for key in out:                                 # 擧 -> 挙 -> 举
        seen = {key}
        while ord(out[key]) in out and out[key] not in seen:
            seen.add(out[key])
            out[key] = out[ord(out[key])]
    return out


@lru_cache(maxsize=1)
def _traditional_set():
    return frozenset(core()["t2s"][::2])


@lru_cache(maxsize=100_000)
def canonical(text):
    """One form for every way of writing the same characters: 澤 = 泽 = 沢."""
    return simplify(text).translate(_canonical_table())


#: forms that name lists of both countries use for one person although they are, strictly, other characters or readings
_JAPANESE_FORMS = ("丰豊藏蔵滨浜铁鉄高髙崎﨑富冨传伝边邉俞兪淸清熙煕渊渕筱筿胁脇艺芸岛嶋佛仏轻軽锺钟喻喩斋齐齐斋渉涩蕂藤崎嵜赞讃靑青逹达滨濵勖勗尙尚馀余沉沈麋糜浜滨纲网皙晳熏薫穣让强彊内內坂阪児儿仮假弁辨"
                   "予豫缶罐欠缺糸丝虫蟲沢泽")


@lru_cache(maxsize=1)
def _loose_table():
    out = {}
    for x, y in zip(_JAPANESE_FORMS[::2], _JAPANESE_FORMS[1::2]):
        x, y = canonical(x), canonical(y)
        if x != y:
            out[ord(y)] = out.get(ord(x), x)
    return out


@lru_cache(maxsize=100_000)
def loose(text):
    """canonical() that also unites the forms of Japanese lists (豊 = 丰, 斎 = 斉) and writes 佐々木 as 佐佐木."""
    text = re.sub("(.)々", r"\1\1", canonical(text))
    return text.translate(_loose_table()).translate(_loose_table())


def forms_of(ch):
    """The character and its traditional forms."""
    return (ch,) + tuple(_traditional().get(simplify(ch), ()))


def other_surname(a, b):
    """True when two names in characters start with unrelated surnames (not used for transliterated foreign names)."""
    if "·" in a or "·" in b or min(len(a), len(b)) < 2:
        return False
    a, b = canonical(a), canonical(b)
    return not set(a[:2]) & set(b[:2]) and not set(readings_of(a[0])) & set(readings_of(b[0]))


def readings_of(ch):
    """Keys of the pooled distributions a character belongs to."""
    out = []
    for prefix, reading in (("p:", pinyin(ch)), ("j:", jyutping(ch))):
        if reading:
            out.append(prefix + reading)
    pack = cjk_pack()
    for form in dict.fromkeys((ch,) + _traditional().get(ch, ())):
        out += ["k:" + r for r in pack.char_readings(form, "ko")[:1]] + ["v:" + r for r in pack.char_readings(form, "vi")[:1]]
    return list(dict.fromkeys(out))


@lru_cache(maxsize=1)
def _traditional():
    """Simplified character -> its traditional forms."""
    pairs, out = core()["t2s"], {}
    for old, new in zip(pairs[::2], pairs[1::2]):
        out[new] = out.get(new, ()) + (old,)
    return out


NEAR = 4.5                  # cost of one different letter


def one_letter_apart(x, y):
    if len(x) == len(y):
        return sum(a != b for a, b in zip(x, y)) <= 1
    s, t = (x, y) if len(x) < len(y) else (y, x)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


class SpellingModel:
    """P(letters | character). *counts* maps characters and reading keys to {letters: count}."""

    def __init__(self, counts, letters, chunks, floor=FLOOR, tolerant=True):
        self.floor, self.unseen = floor, math.log(floor)
        self.counts, self.letters, self.chunks = counts, letters, chunks
        self.totals = {k: sum(v.values()) for k, v in counts.items()}
        self.chunk_total = sum(chunks.values()) or 1.0
        self.background = lru_cache(maxsize=200_000)(self._background)
        self.gains = lru_cache(maxsize=20_000)(self._gains)
        self.near = lru_cache(maxsize=200_000)(self._near) if tolerant else lambda ch, chunk: self.unseen
        self.initials = lru_cache(maxsize=20_000)(self._initials)

    def word(self, chars, latin, longest=5):
        """(evidence per character, letters per character) of a transliterated word: 特 may stand for t, te, th or nothing."""
        size, n = len(latin), len(chars)
        if not n or size > longest * n:
            return None
        rows, back = [{0: 0.0}], []
        for i, ch in enumerate(chars):
            known, new, origin = self.gains(ch), {}, {}
            rest = longest * (n - i - 1)
            for j, value in rows[-1].items():
                for end in range(max(j, size - rest), min(size, j + longest) + 1):
                    g = known.get(latin[j:end])
                    if g is None:
                        g = self.near(ch, latin[j:end]) if end - j > 2 else self.unseen
                    v = value + g
                    if end not in new or v > new[end]:
                        new[end], origin[end] = v, j
            rows.append(new)
            back.append(origin)
        if size not in rows[-1]:
            return None
        gains, parts, j = [], [], size
        for i in range(n - 1, -1, -1):
            k = back[i][j]
            gains.append(rows[i + 1][j] - rows[i][k])
            parts.append(latin[k:j])
            j = k
        return tuple(reversed(gains)), tuple(reversed(parts))

    def random(self, chunk):
        """Probability of the letters in names in general (a letter model with a length term)."""
        p = 0.2
        for c in chunk:
            p *= self.letters.get(c, 1e-4)
        return p

    def _background(self, chunk):
        return 0.5 * self.chunks.get(chunk, 0) / self.chunk_total + 0.5 * self.random(chunk)

    def distribution(self, ch):
        own, total = self.counts.get(ch, {}), self.totals.get(ch, 0)
        pools = [k for k in readings_of(ch) if self.totals.get(k)]
        out = {t: n / (total + SMOOTH) for t, n in own.items()} if total else {}
        share = (SMOOTH / (total + SMOOTH) if total else 1.0) / max(1, len(pools))
        for k in pools:
            n = self.totals[k]
            for t, c in self.counts[k].items():
                out[t] = out.get(t, 0) + share * c / n
        return out

    def _gains(self, ch):
        """{letters: log-likelihood ratio} of every known spelling."""
        return {t: math.log(p / self.background(t) + self.floor) for t, p in self.distribution(ch).items()}

    def _initials(self, ch):
        out = {}
        for t, p in self.distribution(ch).items():
            out[t[:1]] = out.get(t[:1], 0) + p
        return {c: math.log(p / self.letters.get(c, 1e-4) + self.floor) for c, p in out.items()}

    def gain(self, ch, chunk):
        g = self.gains(ch).get(chunk)
        return self.near(ch, chunk) if g is None else g

    def _near(self, ch, chunk):
        """An unseen spelling that is one letter away from a known one: Kwon for 權 Kwan."""
        best = self.unseen
        if len(chunk) >= 3:
            for t, g in self.gains(ch).items():
                if g - NEAR > best and abs(len(t) - len(chunk)) <= 1 and len(t) >= 2 and one_letter_apart(t, chunk):
                    best = g - NEAR
        return best


def fit_token(model, chars, start, token):
    """[(characters used, evidence per character, letters per character)] for one Latin word from chars[start:]."""
    size, limit = len(token), len(chars) - start
    if size == 1:
        g = model.initials(chars[start]).get(token, model.unseen)
        return [(1, (g,), (token,))]
    row, out = {0: (0.0, (), ())}, []
    for k in range(1, min(limit, size, 5) + 1):
        new = {}
        ch = chars[start + k - 1]
        for j, (value, gains, parts) in row.items():
            for end in range(j + 1, min(size, j + MAX_CHUNK) + 1):
                g = model.gain(ch, token[j:end])
                if end not in new or value + g > new[end][0]:
                    new[end] = value + g, gains + (g,), parts + (token[j:end],)
        row = new
        if size in row:
            out.append((k, row[size][1], row[size][2]))
    return out


SKIP, ROTATED = 2.5, 0.7


def orders(tokens):
    """(tokens, moved): surname last is moved to the front, with one or two words."""
    yield tokens, 0
    if len(tokens) > 1:
        yield tokens[-1:] + tokens[:-1], 1
    if len(tokens) > 2:
        yield tokens[-2:] + tokens[:-2], 1


def align(model, chars, tokens):
    """Best reading of the characters as the Latin words: (value, gains, letters, skipped words, moved) or None.

    Latin words may be left over (an English given name), characters may not.
    """
    best = None
    for toks, moved in orders(tokens):
        states = {(0, 0): (-ROTATED * moved, (), ())}
        for t in toks:
            new = {}
            for (i, skipped), (value, gains, parts) in states.items():
                options = [((i, skipped + 1), value - SKIP, gains, parts)]
                if i < len(chars):
                    options += [((i + k, skipped), value + sum(g), gains + g, parts + p)
                                for k, g, p in fit_token(model, chars, i, t)]
                for state, v, g, p in options:
                    if state not in new or v > new[state][0]:
                        new[state] = v, g, p
            states = new
        for (i, skipped), (value, gains, parts) in states.items():
            if i == len(chars) and (best is None or value > best[0]):
                best = value, gains, parts, skipped, moved
    return best


# ------------------------------------------------------------------ bundled models

def pooled(counts):
    """Add the pooled distributions of the readings; one frequent surname must not dominate its syllable."""
    out = {c: dict(v) for c, v in counts.items()}
    for c, v in counts.items():
        for k in readings_of(c):
            pool = out.setdefault(k, {})
            for t, n in v.items():
                pool[t] = pool.get(t, 0) + min(n, 20)
    return out


def read_model(sections, name, floor):
    counts, chunks = {}, {}
    for line in sections[name + " characters"]:
        ch, _, value = line.partition(" ")
        counts[ch] = own = {}
        for item in value.split(","):
            text, _, n = item.partition(":")
            text, n = text.replace("_", ""), int(n or 1)
            own[text] = n
            chunks[text] = chunks.get(text, 0) + n
    letters = {line[0]: float(line[2:]) for line in sections[name + " letters"]}
    return SpellingModel(pooled(counts), letters, chunks, floor)


@lru_cache(maxsize=None)
def models():
    """(spelling of East Asian names, spelling of Western names)."""
    sections, current = {}, None
    for line in read_data("chinese.txt").split("\n"):
        if line[:1] == "@":
            current = sections[line[1:]] = []
        elif line:
            current.append(line)
    return read_model(sections, "zh", FLOOR), read_model(sections, "western", 1e-3)


# ------------------------------------------------------------------ Western names

class Word(NamedTuple):
    """A Latin word explained by a run of characters."""
    native: str
    latin: str
    gains: tuple
    parts: tuple
    known: int          # times this spelling is in the dictionary
    others: int         # times the characters are in the dictionary with other spellings

    @property
    def value(self):
        return sum(self.gains) + (2.0 if self.known else 0.0)


@lru_cache(maxsize=100_000)
def fit_word(native, latin):
    found = models()[1].word(native, latin)
    if not found:
        return None
    hits = dict(foreign_pack().word("han", native) or ())
    return Word(native, latin, *found, hits.get(latin, 0), sum(hits.values()) - hits.get(latin, 0))


SKIP_LATIN, SKIP_NATIVE = 2.0, 2.0


def align_words(words, tokens):
    """Best alignment of transliterated words with Latin words: (value, [Word], Latin words left, native words left, moved)."""
    best = None
    dotted = len(words) > 1
    units = words if dotted else list(words[0])
    for toks, moved in list(orders(tokens))[:2]:
        # state: (native units used, Latin words left, native words left)
        states = {(0, 0, 0): (-ROTATED * moved, ())}
        for t in range(len(toks) + 1):
            if dotted:
                for (i, a, b), (value, path) in sorted(states.items()):          # leave out native words
                    for k in range(1, len(units) - i + 1):
                        key, v = (i + k, a, b + k), value - SKIP_NATIVE * k
                        if key not in states or v > states[key][0]:
                            states[key] = v, path
            if t == len(toks):
                break
            new = {}
            for (i, a, b), (value, path) in states.items():
                options = [((i, a + 1, b), value - SKIP_LATIN, path)]
                for k in range(1, (2 if dotted else 7) + 1):
                    if i + k <= len(units):
                        native = "".join(units[i:i + k])
                        if len(toks[t]) == 1:
                            hit = k == 1 and dotted and native[:1] == toks[t]
                            w = Word(native, toks[t], (1.0,), (toks[t],), 0, 0) if hit else None
                        else:
                            w = fit_word(native, toks[t]) if len(native) > 1 or dotted else None
                        if w:
                            options.append(((i + k, a, b), value + w.value, path + (w,)))
                for key, v, p in options:
                    if key not in new or v > new[key][0]:
                        new[key] = v, p
            states = new
        for (i, a, b), (value, path) in states.items():
            if i == len(units) and path and (best is None or value > best[0]):
                best = value, path, a, b, moved
    return best


# ------------------------------------------------------------------ evidence of a pair

FEATURES = ("rules", "rules surname", "rules given", "rules swapped",
            "east", "east total", "east mean", "east worst", "east second", "east surname", "east left", "east moved", "east length",
            "west", "west total", "west mean", "west worst word", "west worst", "west words", "west latin left", "west native left",
            "west moved", "west known", "west other", "west last", "first", "first worst", "first other", "last", "last worst", "last other", "names left",
            "dotted", "length", "latin words", "initials", "reduced")


def native_words(tokens):
    """[transliterated words] of normalised tokens: 乔治 · 布什 -> [乔治, 布什]."""
    out, word = [], ""
    for t in tokens + ["·"]:
        if t == "·" or t.isascii():
            if word:
                out.append(word)
            word = ""
            if t != "·":
                out.append(t)
        elif "·" in tokens:
            word += canonical(t)
        else:
            out.append(canonical(t))
    return out


class Evidence(NamedTuple):
    native: list            # normalised tokens of the Chinese name
    latin: list
    east: tuple             # alignment as an East Asian name, or None
    west: tuple             # alignment as a Western name, or None
    reduced: int            # sides without their title or epithet


def _candidates(parsed):
    """[(tokens, reduced)]: the name itself and the name without titles."""
    out = {tuple(parsed.norm.tokens): False}
    for v in parsed.variants:
        if v.reduced and v.norm.tokens:
            out.setdefault(tuple(v.norm.tokens), True)
    return [(list(t), r) for t, r in out.items()][:2]


def evidence(native, latin):
    """The best-explained reading of a parsed Chinese name against a parsed Latin name."""
    east, west = models()
    best, top = None, -1e9
    for a, reduced_a in _candidates(native):
        words = native_words(a)
        chars = "".join(words)
        plain = len(chars) <= 6 and "·" not in a and not any(c.isascii() for c in chars)
        if not chars or len(chars) > 24:
            continue
        for b, reduced_b in _candidates(latin):
            toks = [t for t in b if t.isalpha() and t.isascii()][:7]
            if not toks:
                continue
            first = align(east, chars, toks) if plain else None
            second = align_words(words, toks) if len(chars) >= 2 else None
            value = max(first[0] if first else -99, second[0] if second else -99) - reduced_a - reduced_b
            if value > top:
                best, top = Evidence(a, toks, first, second, reduced_a + reduced_b), value
    return best


def surname_only(e, best):
    """Sandy Lam / 林憶蓮: the surname fits, and nothing links the given names."""
    if not e.east or not 2 <= len(e.east[1]) <= 4 or len(e.latin) < 2:
        return False
    if best.exact or best.score >= 0.85 or best.score >= 0.7 and (not best.given or best.given.score >= 0.8):
        return False
    gains = e.east[1]
    rest = gains[2 if len(gains) == 4 else 1:]
    west = e.west and e.west[4 - 1] == 0 and sum(sum(w.gains) for w in e.west[1]) > 2.5 * len(gains)
    return sum(rest) / len(rest) < 0.5 and max(rest) < 3 and not west


def _ends(e):
    """How well the first and the last words fit each other, aligned or not: 简·莫兰 against Mike Moran."""
    words = native_words(e.native)
    if len(words) < 2 or len(e.latin) < 2:
        return [0.0] * 7
    pairs = max(([fit_word(words[0], a), fit_word(words[-1], b)] for a, b in
                 ((e.latin[0], e.latin[-1]), (e.latin[-1], e.latin[0]), (e.latin[1], e.latin[0]))),
                key=lambda p: sum(max(-60.0, w.value) if w else -60.0 for w in p))
    out = []
    for w in pairs:
        if w is None:
            out += [-9.0, -9.0, 0.0]
        else:
            out += [w.value / max(len(w.gains), len(w.latin) / 2), min(w.gains), 0.0 if w.known else math.log1p(w.others)]
    return out + [abs(len(words) - len(e.latin))]


def features(e, best):
    """Feature vector (see FEATURES) of a pair; *best* is the alignment found by the rules."""
    fam, giv = best.family, best.given
    out = [best.score, fam.score if fam else -0.2, giv.score if giv else -0.2, float(best.swapped)]
    if e.east:
        _, gains, _, skipped, moved = e.east
        ordered = sorted(gains)
        out += [1.0, sum(gains), sum(gains) / len(gains), ordered[0], ordered[min(1, len(gains) - 1)], gains[0], skipped, moved, len(gains)]
    else:
        out += [0.0, -20.0, -8.0, -8.0, -8.0, -8.0, 0, 0, 0]
    if e.west:
        _, path, left, dropped, moved = e.west
        means = [sum(w.gains) / max(len(w.gains), len(w.latin) / 2) for w in path]
        unknown = [math.log1p(w.others) for w in path if not w.known]
        out += [1.0, sum(sum(w.gains) for w in path), sum(means) / len(means), min(means), min(min(w.gains) for w in path), len(path),
                left, dropped, moved, len(path) - len(unknown), max(unknown, default=0.0), float(path[-1].latin == e.latin[-1])]
    else:
        out += [0.0, -20.0, -8.0, -8.0, -8.0, 0, 0, 0, 0, 0, 0, 0]
    out += _ends(e)
    return out + [float("·" in e.native), sum(len(w) for w in e.native if w != "·"), len(e.latin),
                  sum(len(t) == 1 for t in e.latin), e.reduced]


# ------------------------------------------------------------------ weighing the evidence

@lru_cache(maxsize=None)
def _trees():
    data = json.loads(read_data("chinese_trees.json"))
    return data["start"], data["trees"]


def log_odds(values):
    """Log-odds that the pair is the same name: a sum of small decision trees, fitted by gradient boosting."""
    total, trees = _trees()
    for tree in trees:                          # node: [feature, threshold, left, right], leaf: number
        node = tree
        while type(node) is list:
            node = node[2] if values[node[0]] <= node[1] else node[3]
        total += node
    return total


EVEN = 0.85                  # score of even odds: the usual match threshold


def to_score(odds, slope=1.0):
    """Even odds are the usual match threshold, whatever threshold is set, so that a higher one is stricter.

    The slope below it leaves room for a review zone (about 1 in 6).
    """
    if odds >= 0:
        return EVEN + (1 - EVEN) * (2 / (1 + math.exp(-odds * slope)) - 1)
    return EVEN * 2 / (1 + math.exp(-odds / 3.5))


def is_chinese(norm):
    """A name in Han characters only, apart from separators and initials."""
    return norm.primary == "Han" and all(t == "·" or len(t) == 1 and t.isascii() or all_script(t, ("Han",)) for t in norm.tokens)


def describe(e, odds):
    """Readable notes on the alignment behind the score."""
    notes = []
    east = e.east and sum(e.east[1]) / len(e.east[1]) or -99
    west = e.west and sum(sum(w.gains) for w in e.west[1]) / sum(len(w.gains) for w in e.west[1]) or -99
    if e.east and east >= west:
        chars = "".join(native_words(e.native))
        notes.append("learned spellings: " + ", ".join(f"{ch}={part} {g:+.1f}" for ch, part, g in zip(chars, e.east[2], e.east[1])))
    elif e.west:
        notes.append("learned spellings: " + ", ".join(f"{w.native}={w.latin} {sum(w.gains):+.1f}" for w in e.west[1]))
    return notes + [f"Chinese evidence model: log-odds {odds:+.1f}"]


def likely_starts(tokens, count=4, share=0.015):
    """Learned Latin spellings a search should look for: of the surname, and of the beginning of every transliterated word."""
    east, west = models()

    def top(model, ch):
        ranked = sorted(model.distribution(ch).items(), key=lambda kv: (-kv[1], kv[0]))[:count]
        return [s for s, p in ranked if p >= share]

    words = [canonical(t) for t in tokens if t != "·" and not t.isascii()]
    out = {}
    if words and len(tokens) == 1:
        out.update(dict.fromkeys(top(east, words[0][0])))
    for w in words:
        if len(w) > 1:
            out.update(dict.fromkeys(a + b for a in top(west, w[0]) for b in top(west, w[1])))
    return [s for s in out if len(s) > 1]
