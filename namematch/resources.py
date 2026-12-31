"""Lazy access to the bundled reference data.

Every table is loaded at most once per process, on first use, and never modified afterwards, so all matcher
instances share it.  A comparison of two Latin names never touches the Japanese dictionary, for example.
"""
from __future__ import annotations

import gzip
import json
import math
from bisect import bisect_right
from functools import lru_cache
from importlib import resources as _res


def run_trees(model, values):
    """Sum of small decision trees; model: (start, trees), node: [feature, threshold, left, right], leaf: number."""
    total, trees = model
    for node in trees:
        while type(node) is list:
            node = node[2] if values[node[0]] <= node[1] else node[3]
        total += node
    return total


def read_bytes(name):
    return gzip.decompress((_res.files("namematch") / "data" / (name + ".gz")).read_bytes())


def read_data(name):
    return read_bytes(name).decode("utf-8")


class Table:
    """Read-only text table of sorted ``key value`` lines that is searched in place.

    A dictionary with the same entries takes several times the memory and has to be built first.  The first key of every
    block of about 4 KB is known; a look-up finds the block by bisection and the line by a search for bytes.
    """

    BLOCK = 4096

    def __init__(self, data):
        self._data = data = b"\n" + data.strip(b"\n") + b"\n"
        self._starts, self._keys, at = [], [], 0 if len(data) > 2 else -1
        while 0 <= at < len(data) - 1:
            self._starts.append(at)
            self._keys.append(data[at + 1:data.index(b" ", at)])
            at = data.find(b"\n", at + self.BLOCK)
        self._starts.append(len(data))

    def get(self, key, default=None):
        key = key.encode("utf-8")
        block = bisect_right(self._keys, key) - 1
        if block < 0 or b" " in key or b"\n" in key:
            return default
        at = self._data.find(b"\n" + key + b" ", self._starts[block], self._starts[block + 1] + len(key) + 2)
        if at < 0:
            return default
        at += len(key) + 2
        return self._data[at:self._data.index(b"\n", at)].decode("utf-8")

    def __getitem__(self, key):
        value = self.get(key)
        if value is None:
            raise KeyError(key)
        return value

    def __contains__(self, key):
        return self.get(key) is not None

    def __len__(self):
        return self._data.count(b"\n") - 1 if self._keys else 0

    def items(self):
        for line in self._data.decode("utf-8").split("\n"):
            if line:
                key, _, value = line.partition(" ")
                yield key, value

    def __iter__(self):
        return (key for key, _ in self.items())

    def values(self):
        return (value for _, value in self.items())


def sections(data):
    """{name: bytes} of a file whose parts begin with a line ``@name``."""
    out = {}
    for part in (b"\n" + data).split(b"\n@")[1:]:
        name, _, lines = part.partition(b"\n")
        out[name.decode("utf-8")] = lines
    return out


@lru_cache(maxsize=None)
def core():
    """Pinyin / Jyutping tables, surnames, nicknames, lexicon, legal forms ..."""
    return json.loads(read_data("core.json"))


@lru_cache(maxsize=None)
def organisation_data():
    """Legal forms with their class, and organisation words with their meaning (rigour, MIT)."""
    return json.loads(read_data("organisations.json"))


@lru_cache(maxsize=None)
def samples():
    """Evaluation samples, generator pools and examples."""
    return json.loads(read_data("samples.json"))


class NamePack:
    """Classes of spellings that no model explains: two spellings are equivalent when they share a class."""

    def __init__(self):
        self._ids = Table(read_bytes("names.txt"))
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
        parts = {name: Table(lines) for name, lines in sections(read_bytes("cjk.txt")).items()}
        self.surnames, self.given, self._chars = parts["S"], parts["G"], parts["C"]
        self._nanori = {"S": parts["R"], "G": parts["N"]}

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

    def characters(self, language):
        """All characters with a reading in *language*."""
        return [c for c in self._chars if self.char_readings(c, language)]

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
        return len(self._nanori["G"]) > 0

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
    """Dictionaries and letter models learned from names written in two scripts.

    Script kinds: han, kata, hang (Western names only), arab, hebr, cyrl.
    """

    #: probability of a letter chunk that was never seen for a unit; longer chunks are less likely still
    _UNSEEN = (0.004, 4e-4, 8e-6, 1.6e-7, 3.2e-9)

    def __init__(self):
        self._sections = {name: Table(lines) for name, lines in sections(read_bytes("foreign.txt")).items()}
        self._letters = {c: int(v) / 1000 for c, v in self._sections["letters"].items()}
        self.max_han = max(map(len, self._sections["han words"]))

    @lru_cache(maxsize=65536)
    def word(self, kind, native):
        """[(english spelling, count)] or None."""
        value = self._sections[kind + " words"].get(native)
        if not value:
            return None
        return [(s, int(n) if n else 1) for s, _, n in (x.partition(":") for x in value.split(","))]

    @lru_cache(maxsize=None)
    def surprise(self, letters):
        """-log probability of a letter chunk in names in general."""
        return sum(self._letters.get(c, 7.0) for c in letters)

    @lru_cache(maxsize=None)
    def unseen(self, letters):
        """Log-likelihood ratio of a chunk that was never seen for a unit."""
        return math.log(self._UNSEEN[len(letters)]) + self.surprise(letters)

    @lru_cache(maxsize=None)
    def usual(self, kind, unit):
        """The four most probable spellings of a unit: ((log-probability, letters), ...)."""
        model = self.unit_model(kind, unit) or {}
        return tuple(sorted(((gain - self.surprise(t), t) for t, gain in model.items()), reverse=True)[:4])

    @lru_cache(maxsize=None)
    def unit_model(self, kind, unit):
        """{letters: log-likelihood ratio} for one native unit (or two, joined by +), or None."""
        value = self._sections[kind + " model"].get(unit)
        if not value:
            return None
        out = {}
        for item in value.split(","):
            letters, _, p = item.rpartition(":")
            letters = "" if letters == "_" else letters
            out[letters] = math.log(int(p) / 1000 + self._UNSEEN[len(letters)]) + self.surprise(letters)
        return out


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
        **{kind.replace(" ", "_"): len(entries) for kind, entries in sorted(foreign._sections.items()) if kind != "letters"},
        "organisation_legal_forms": len(organisation_data()["forms"]),
        "organisation_words": len(organisation_data()["concepts"]),
    }
