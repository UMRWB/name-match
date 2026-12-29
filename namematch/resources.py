"""Lazy access to the bundled reference data.

Every table is loaded at most once per process, on first use, and never modified afterwards, so all matcher
instances share it.  A comparison of two Latin names never touches the Japanese dictionary, for example.
"""
from __future__ import annotations

import gzip
import json
from functools import lru_cache
from importlib import resources as _res


def _read(name):
    return gzip.decompress((_res.files("namematch") / "data" / (name + ".gz")).read_bytes()).decode("utf-8")


@lru_cache(maxsize=None)
def core():
    """Pinyin / Jyutping tables, surnames, nicknames, lexicon, legal forms ..."""
    return json.loads(_read("core.json"))


@lru_cache(maxsize=None)
def samples():
    """Evaluation samples, generator pools and examples."""
    return json.loads(_read("samples.json"))


class NamePack:
    """157k name classes (560k spellings): two spellings are equivalent when they share a class."""

    def __init__(self):
        keys, _, ids = _read("names.txt").partition("\n\n")
        self._ids = dict(zip(keys.split("\n"), ids.split("\n")))
        self.spellings = len(self._ids)

    def lookup(self, key):
        """Set of class ids (as strings) for a folded spelling."""
        ids = self._ids.get(key)
        return frozenset(ids.split(" ")) if ids else frozenset()


@lru_cache(maxsize=None)
def name_pack():
    return NamePack()


class CjkPack:
    """Japanese surname / given-name dictionary, per-kanji name readings, and Unihan readings."""

    def __init__(self):
        self.surnames, self.given, self._chars, self._nanori = {}, {}, {}, {"S": {}, "G": {}}
        target = None
        for line in _read("cjk.txt").split("\n"):
            if len(line) == 2 and line[0] == "@":
                target = {"S": self.surnames, "G": self.given, "C": self._chars,
                          "N": self._nanori["G"], "R": self._nanori["S"]}.get(line[1])
            elif line and target is not None:
                key, _, value = line.partition(" ")
                target[key] = value

    def surname_readings(self, kanji):
        value = self.surnames.get(kanji)
        return value.split(",") if value else []

    def given_readings(self, kanji):
        value = self.given.get(kanji)
        return value.split(",") if value else []

    def char_readings(self, ch, language):
        """Unihan readings of one character; *language* is ja, ko or vi."""
        value = self._chars.get(ch)
        if not value:
            return []
        parts = value.split("\t")
        i = ("ja", "ko", "vi").index(language)
        return parts[i].split(",") if i < len(parts) and parts[i] else []

    @lru_cache(maxsize=4096)
    def nanori(self, ch, kind):
        """{role: [(reading, probability)]}; role F = first/middle, L = last, O = only kanji of the name."""
        value = self._nanori[kind].get(ch)
        if not value:
            return None
        out = {}
        for segment in value.split(";"):
            out[segment[0]] = [(r, int(p) / 1000) for r, _, p in (x.partition("=") for x in segment[2:].split(","))]
        return out

    @property
    def has_nanori(self):
        return bool(self._nanori["G"])

    @property
    def all_surname_readings(self):
        return self._reading_sets()[0]

    @property
    def all_given_readings(self):
        return self._reading_sets()[1]

    @lru_cache(maxsize=1)
    def _reading_sets(self):
        return tuple({r for v in table.values() for r in v.split(",")} for table in (self.surnames, self.given))


@lru_cache(maxsize=None)
def cjk_pack():
    return CjkPack()


class ForeignPack:
    """Dictionaries and letter models for Western names written in Han, katakana or Hangul."""

    #: section marker in the data file -> (is_model, script kind)
    _SECTIONS = {"T": (False, "han"), "M": (True, "han"), "K": (False, "kata"), "k": (True, "kata"),
                 "H": (False, "hang"), "h": (True, "hang")}

    def __init__(self):
        self._words = {"han": {}, "kata": {}, "hang": {}}
        self._models = {"han": {}, "kata": {}, "hang": {}}
        is_model, kind = False, "han"
        for line in _read("foreign.txt").split("\n"):
            if not line:
                continue
            if line[0] == "@":
                is_model, kind = self._SECTIONS[line[1]]
                continue
            key, _, value = line.partition(" ")
            (self._models if is_model else self._words)[kind][key] = value
        self.max_han = max(map(len, self._words["han"]))

    @lru_cache(maxsize=65536)
    def word(self, kind, native):
        """[(english spelling, count)] or None."""
        value = self._words[kind].get(native)
        if not value:
            return None
        return [(s, int(n) if n else 1) for s, _, n in (x.partition(":") for x in value.split(","))]

    @lru_cache(maxsize=None)
    def unit_model(self, kind, unit):
        """({letters: probability}, highest probability) for one syllable or mora, or None."""
        value = self._models[kind].get(unit)
        if not value:
            return None
        probs = {}
        for item in value.split(","):
            letters, _, p = item.rpartition(":")
            probs["" if letters == "_" else letters] = int(p) / 1000
        return probs, max(probs.values())


@lru_cache(maxsize=None)
def foreign_pack():
    return ForeignPack()


def info():
    """Sizes of the bundled data (loads everything)."""
    pack, cjk, foreign = name_pack(), cjk_pack(), foreign_pack()
    return {
        "name_pack_spellings": pack.spellings,
        "name_pack_classes": 1 + max(int(i) for v in pack._ids.values() for i in v.split(" ")),
        "japanese_surnames": len(cjk.surnames), "japanese_given_names": len(cjk.given), "cjk_characters": len(cjk._chars),
        "han_foreign_words": len(foreign._words["han"]), "han_model_syllables": len(foreign._models["han"]),
        "katakana_foreign_words": len(foreign._words["kata"]), "katakana_model_units": len(foreign._models["kata"]),
        "hangul_foreign_words": len(foreign._words["hang"]), "hangul_model_units": len(foreign._models["hang"]),
    }
