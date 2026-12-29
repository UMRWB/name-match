"""Seeded generators: the synthetic golden evaluation set and synthetic screening lists.

The random number generator and the order of its calls follow the original app, so a given seed produces the same
pairs and the same name lists.
"""
from __future__ import annotations

import math
import re

from .evaluation import LabelledPair
from .resources import core, samples
from .transliterate import pinyin, syllables

POSITIVE_CATEGORIES = ("exact", "pinyin_variant", "swapped_order", "initials", "nickname", "cross_script", "typo_phonetic",
                       "missing_middle")
NEGATIVE_CATEGORIES = ("hard_negative", "homophone_han", "initial_conflict", "random_negative", "cross_script_negative")

_EXACT = [("José García", "Jose Garcia"), ("Zoë Müller", "Zoe Muller"), ("François Lefèvre", "Francois Lefevre"),
          ("Søren Ångström", "Soren Angstrom"), ("Łukasz Nowak", "Lukasz Nowak"), ("Renée O'Brien", "Renee OBrien"),
          ("Ａｌｉｃｅ Ｗｏｏｄ", "Alice Wood"), ("Mr. John A. Smith Jr.", "John A. Smith"),
          ("Dato' Ahmad bin Abdullah", "Ahmad Abdullah"), ("Tan Sri Lim Kok Thay", "Lim Kok Thay"),
          ("Dr. Sarah O’Neil", "Sarah ONeil"), ("Björk Guðmundsdóttir", "Bjork Gudmundsdottir"),
          ("Çağla Şahin", "Cagla Sahin"), ("Nguyễn Văn An", "Nguyen Van An"), ("Wáng Wěi", "Wang Wei"),
          ("Zhāng Mǐn", "Zhang Min"), ("Mr Wang Wei", "Wang Wei"), ("Ms. Li Na", "Li Na")]


class Mulberry32:
    """Small 32-bit generator used by the original app."""

    def __init__(self, seed):
        self._state = seed & 0xFFFFFFFF

    def random(self):
        a = self._state = (self._state + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((a ^ a >> 15) * (1 | a)) & 0xFFFFFFFF
        t = ((t + ((t ^ t >> 7) * (61 | t))) & 0xFFFFFFFF) ^ t
        return (t ^ t >> 14) / 4294967296

    def pick(self, items):
        return items[int(self.random() * len(items))]


def _cap(s):
    return s[:1].upper() + s[1:]


def _caps(parts, sep=" "):
    return sep.join(map(_cap, parts))


def _wade_giles(s):
    for pattern, repl in ((r"^zh", "ch"), (r"^x", "hs"), (r"^q", "ch"), (r"^j", "ch"), (r"^c(?!h)", "ts"), (r"^z(?!h)", "ts"),
                          (r"^r", "j")):
        s = re.sub(pattern, repl, s)
    return s


class _Generator:
    def __init__(self, seed):
        self.rng = Mulberry32(seed)
        self.pools = samples()["pools"]
        self.pick = self.rng.pick
        self.rand = self.rng.random

    def chinese(self):
        """(surname, given name) in simplified characters."""
        surname = self.pick(self.pools["HAN_SUR"])
        n = 2 if self.rand() < 0.75 else 1
        return surname, "".join(self.pick(self.pools["HAN_GIV"]) for _ in range(n))

    def given(self):
        return self.pick(self.pools["W_GIV"])

    def surname(self):
        return self.pick(self.pools["W_SUR"])

    def surname_with_variants(self, minimum):
        variants = core()["surnameVariants"]
        while True:
            s = self.pick(self.pools["HAN_SUR"])
            if len(variants.get(s, ())) >= minimum:
                return s, variants[s]

    def typo(self, word):
        i = 1 + int(self.rand() * (len(word) - 2))
        mode = self.rand()
        if mode < 0.34:
            return word[:i] + word[i + 1:]
        if mode < 0.67:
            return word[:i] + word[i + 1] + word[i] + word[i + 2:]
        return word[:i] + word[i] + word[i:]


def generate_golden(seed=42, scale=1.0):
    """About ``930 * scale`` labelled pairs in 8 positive and 5 negative categories."""
    g = _Generator(seed)
    pools, pick, rand = g.pools, g.pick, g.rand
    trad = pools["TRAD"]
    pairs = []

    def times(n):
        return range(math.floor(n * scale + 0.5))

    def add(a, b, label, category, note):
        if (a and b and a != b) or category == "exact":
            pairs.append(LabelledPair(a, b, label, category, note, len(pairs)))

    def py(chars):
        return [pinyin(c) for c in chars]

    def traditional(chars):
        return "".join(trad.get(c, c) for c in chars)

    def retry(n, build):
        """Call *build* until it has succeeded for each of the scaled *n* rounds."""
        for _ in times(n):
            while not build():
                pass

    # ---- exact
    for _ in times(20):
        first, last = g.given(), g.surname()
        a, v = f"{first} {last}", rand()
        add(a, a if v < 0.25 else a.upper() if v < 0.5 else f"  {first}   {last} " if v < 0.75 else f"Dr. {a}", 1,
            "exact", "case/space/title")
    for a, b in _EXACT:
        add(a, b, 1, "exact", "diacritics/titles/fullwidth")
    for _ in times(14):
        name = "".join(g.chinese())
        add(name, name, 1, "exact", "identical Han")
    for _ in times(8):
        sur, giv = g.chinese()
        if sur in trad:
            add(trad[sur] + traditional(giv), sur + giv, 1, "exact", "traditional vs simplified")

    # ---- Pinyin and dialect variants
    for _ in times(28):
        sur, giv = g.chinese()
        s, parts, v = _cap(pinyin(sur)), py(giv), rand()
        latin = (f"{s} {_caps(parts, '')}" if v < 0.3 else f"{s} {_caps(parts)}" if v < 0.55
                 else f"{_caps(parts, '')} {s}" if v < 0.7 else f"{s} {_caps(parts, '-')}" if v < 0.85
                 else f"{s.upper()}, {_caps(parts, '')}")
        add(sur + giv, latin, 1, "pinyin_variant", "Han ↔ Pinyin")
    hk = pools["HK_GIV"]
    hk_chars = list(hk)
    for _ in times(22):
        s, variants = g.surname_with_variants(2)
        chars = [pick(hk_chars) for _ in range(2 if rand() < 0.8 else 1)]
        han = trad[s] + traditional(chars) if rand() < 0.2 and s in trad else s + "".join(chars)
        spelled = [hk[c] for c in chars]
        latin = _cap(variants[1]) + " " + (_caps(spelled) if rand() < 0.5 else _cap("".join(spelled)))
        add(han, latin, 1, "pinyin_variant", "Han ↔ Cantonese/HK spelling")
    for _ in times(14):
        s, variants = g.surname_with_variants(3)
        giv = "".join(pick(pools["HAN_GIV"]) for _ in range(2 if rand() < 0.75 else 1))
        add(s + giv, f"{_cap(variants[2])} {_caps(py(giv))}", 1, "pinyin_variant", "Han ↔ Hokkien/SEA surname + Pinyin given")

    def wade_giles_pair():
        sur, giv = g.chinese()
        parts, s = py(giv), pinyin(sur)
        if not any(p[0] in "xqzjcr" for p in parts) and s not in pools["WG_SUR"]:
            return False
        add(f"{_cap(s)} {_caps(parts)}", f"{_cap(pools['WG_SUR'].get(s, s))} {_caps(map(_wade_giles, parts))}", 1,
            "pinyin_variant", "Pinyin ↔ Wade-Giles-style spelling")
        return True
    retry(22, wade_giles_pair)

    def split_pair():
        sur, giv = g.chinese()
        if len(giv) < 2:
            return False
        s, parts = _cap(pinyin(sur)), py(giv)
        add(f"{s} {_caps(parts)}", f"{s} {_caps(parts, '' if rand() < 0.5 else '-')}", 1, "pinyin_variant",
            "split vs concatenated syllables")
        return True
    retry(22, split_pair)

    # ---- swapped order
    for _ in times(30):
        first, last = g.given(), g.surname()
        add(f"{first} {last}", f"{last} {first}" if rand() < 0.5 else f"{last}, {first}", 1, "swapped_order",
            "Western order swap")
    for _ in times(28):
        sur, giv = g.chinese()
        given, s = _cap("".join(py(giv))), _cap(pinyin(sur))
        add(f"{s} {given}", f"{given} {s}", 1, "swapped_order", "Chinese order swap (Latin)")
    for _ in times(22):
        sur, giv = g.chinese()
        add(sur + giv, f"{_cap(''.join(py(giv)))} {_cap(pinyin(sur))}", 1, "swapped_order", "Han ↔ Western-order pinyin")

    # ---- initials
    for _ in times(26):
        first, last = g.given(), g.surname()
        v = rand()
        add(f"{first} {last}", f"{first[0]}. {last}" if v < 0.5 else f"{first[0]} {last}" if v < 0.8 else f"{last}, {first[0]}.",
            1, "initials", "given-name initial")
    for _ in times(24):
        first, mid, last = g.given(), g.given(), g.surname()
        v = rand()
        add(f"{first} {mid} {last}", f"{first} {mid[0]}. {last}" if v < 0.4 else f"{first[0]}. {mid[0]}. {last}" if v < 0.7
            else f"{first} {mid[0]} {last}", 1, "initials", "middle initial")

    def chinese_initials():
        sur, giv = g.chinese()
        if len(giv) < 2:
            return False
        s, parts = _cap(pinyin(sur)), py(giv)
        add(f"{s} {_caps(parts)}", f"{s} " + " ".join(p[0].upper() + "." for p in parts), 1, "initials",
            "Chinese given-name initials")
        return True
    retry(12, chinese_initials)
    for _ in times(8):
        first, last = g.given(), g.surname()
        add(f"{first} {last}", f"{first} {last[0]}.", 1, "initials", "surname initial (weak evidence)")

    # ---- nicknames, cross-script, typos, missing middle names
    for _ in times(70):
        formal, nick = pick(pools["NICKPAIRS"])
        last = g.surname()
        add(f"{_cap(formal)} {last}", f"{_cap(nick)} {last}" if rand() < 0.7 else f"{last}, {_cap(nick)}", 1, "nickname",
            f"{formal} ↔ {nick}")
    for pool, n, note in (("CYR", 30, "Cyrillic ↔ Latin"), ("ARB", 26, "Arabic ↔ Latin"), ("KOR", 20, "Hangul ↔ Latin"),
                          ("GRK", 8, "Greek ↔ Latin"), ("KANA", 10, "Kana ↔ Latin")):
        for _ in times(n):
            native, latin = pick(pools[pool])
            add(native, pick(latin), 1, "cross_script", note)
    for _ in times(34):
        a, b = map(_cap, pick(pools["TYPO"]))
        if rand() < 0.5:
            other = g.surname()
            add(f"{a} {other}", f"{b} {other}", 1, "typo_phonetic", f"{a.lower()} ~ {b.lower()}")
        else:
            other = g.given()
            add(f"{other} {a}", f"{other} {b}", 1, "typo_phonetic", f"{a.lower()} ~ {b.lower()}")

    def surname_typo():
        last = g.surname()
        if len(last) < 6:
            return False
        first = g.given()
        add(f"{first} {last}", f"{first} {_cap(g.typo(last.lower()))}", 1, "typo_phonetic", "random edit in surname")
        return True
    retry(26, surname_typo)
    for _ in times(40):
        first, mid, last = g.given(), g.given(), g.surname()
        add(f"{first} {mid} {last}", f"{first} {last}", 1, "missing_middle", "middle name omitted")

    # ---- negatives
    surname_pinyin = list(dict.fromkeys(map(pinyin, pools["HAN_SUR"])))
    for _ in times(40):
        a, b = pick(pools["GIV_CONF"])
        s = _cap(pick(surname_pinyin))
        add(f"{s} {_cap(a)}", f"{s} {_cap(b)}", 0, "hard_negative", f"Chinese given-name confusable {a}/{b}")
    for _ in times(30):
        a, b = pick(pools["SUR_CONF"])
        given = _cap("".join(py(g.chinese()[1])))
        add(f"{_cap(a)} {given}", f"{_cap(b)} {given}", 0, "hard_negative", f"Chinese surname confusable {a}/{b}")
    for _ in times(34):
        a, b = pick(pools["W_GIV_CONF"])
        last = g.surname()
        add(f"{a} {last}", f"{b} {last}", 0, "hard_negative", f"Western given confusable {a}/{b}")
    for _ in times(28):
        a, b = pick(pools["W_SUR_CONF"])
        first = g.given()
        add(f"{first} {a}", f"{first} {b}", 0, "hard_negative", f"Western surname confusable {a}/{b}")

    def near_miss():
        sur, giv = g.chinese()
        parts = py(giv)
        a, b = pick(pools["GIV_CONF"])
        other = b if parts[0] == a else a if parts[0] == b else None
        note = "Han vs near-miss pinyin"
        if not other:
            if rand() >= 0.5:
                return False
            sur, giv = g.chinese()
            giv = next((c for c in pools["HAN_GIV"] if pinyin(c) == a), giv)
            parts, other, note = py(giv), b, f"{note} {a}/{b}"
            if parts[0] != a:
                return True
        add(sur + giv, f"{_cap(pinyin(sur))} {_cap(other)}{_caps(parts[1:], '')}", 0, "hard_negative", note)
        return True
    retry(20, near_miss)
    for _ in times(26):
        sur, giv = g.chinese()
        x, y = pick(pools["HOMO"])
        if x not in giv:
            giv = x + giv[1:]
        add(sur + giv, sur + giv.replace(x, y), 0, "homophone_han", f"same Pinyin, different characters {x}/{y}")
    for _ in times(30):
        first, last = g.given(), g.surname()
        while True:
            other = g.given()
            if other[0] != first[0]:
                break
        add(f"{first[0]}. {last}", f"{other[0]}. {last}", 0, "initial_conflict", "conflicting initials")

    def chinese_initial_conflict():
        sur, giv = g.chinese()
        x, y = pinyin(giv[0]), pinyin(g.chinese()[1][0])
        if x[0] == y[0]:
            return False
        s = _cap(pinyin(sur))
        add(f"{s} {x[0].upper()}.", f"{s} {_cap(y)}", 0, "initial_conflict", "Chinese initial conflict")
        return True
    retry(14, chinese_initial_conflict)
    for _ in times(70):
        v = rand()
        if v < 0.5:
            a, b = f"{g.given()} {g.surname()}", f"{g.given()} {g.surname()}"
            add(a, b, 0, "random_negative", "unrelated Western")
        else:
            (s1, g1), (s2, g2) = g.chinese(), g.chinese()
            if v < 0.8:
                add(f"{_cap(pinyin(s1))} {_caps(py(g1), '')}", f"{_cap(pinyin(s2))} {_caps(py(g2), '')}", 0,
                    "random_negative", "unrelated Pinyin")
            else:
                add(s1 + g1, f"{_cap(pinyin(s2))} {_caps(py(g2))}", 0, "random_negative", "unrelated Han ↔ Pinyin")
    for pool, n, note in (("CYR", 18, "Cyrillic vs other Latin"), ("ARB", 16, "Arabic vs other Latin"),
                          ("KOR", 12, "Hangul vs other Latin"), ("KANA", 6, "Kana vs other Latin")):
        for _ in times(n):
            a, b = pick(pools[pool]), pick(pools[pool])
            if a is not b:
                add(a[0], pick(b[1]), 0, "cross_script_negative", note)
    for _ in times(12):
        a, b = pick(pools["CYR"]), pick(pools["CYR"])
        if a is not b:
            add(a[0], f"{a[1][0].split(' ')[0]} {b[1][0].split(' ')[1]}", 0, "cross_script_negative",
                "right given, wrong surname")
    return pairs


def generate_names(n, seed=99):
    """Synthetic screening list with Chinese, Western, invented, Han and Arabic-origin names."""
    g = _Generator(seed)
    pools, pick, rand = g.pools, g.pick, g.rand
    surnames = list(dict.fromkeys(map(pinyin, pools["HAN_SUR"])))
    given = list(dict.fromkeys(map(pinyin, pools["HAN_GIV"])))
    pieces = [s for s in syllables() if 3 <= len(s) <= 6]
    western = pools["W_GIV"] + [_cap(p[0]) for p in pools["NICKPAIRS"]]
    family = pools["W_SUR"] + ["Nguyen", "Kowalski", "Novak", "Rossi", "Ivanov", "Petrov", "Khan", "Singh", "Ali", "Ahmed"]

    def invented():
        return _cap(pick(pieces)) + (pick(pieces) if rand() < 0.6 else "")

    names = []
    for i in range(n):
        v = rand()
        if v < 0.35:
            names.append(f"{_cap(pick(surnames))} {_cap(pick(given))}{_cap(pick(given)) if rand() < 0.7 else ''}")
        elif v < 0.75:
            names.append(f"{pick(western)} {pick(western)[0] + '. ' if rand() < 0.3 else ''}{pick(family)}")
        elif v < 0.88:
            names.append(f"{invented()} {invented()}")
        elif v < 0.95:
            names.append("".join(g.chinese()))
        else:
            name = (pick(["Mohammed", "Ahmed", "Omar", "Ali", "Hassan", "Yusuf"]) + " "
                    + pick(["Al-Khatib", "Hussein", "Rahman", "Khalid", "Saleh", "Mahmoud"]))
            names.append(name + (f" {i}" if rand() < 0.3 else ""))
    return names
