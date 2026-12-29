"""Name tokens with their alternative readings."""
from __future__ import annotations

from typing import NamedTuple


class Alt(NamedTuple):
    """An alternative reading of a token."""
    channel: str      # where it comes from: yue (Cantonese), var (surname variant), cyr, ja, ko, ...
    text: str
    weight: float


class Token:
    """One name word in Latin letters plus weighted alternative readings."""

    __slots__ = ("text", "alts", "readings", "src", "native", "fold", "indic", "initial", "abjad", "kind", "key",
                 "cyrillic", "_pack_keys", "_patronymic")

    def __init__(self, text, alts=(), src="", native="", fold="", indic="", initial=False, abjad=False, kind=""):
        self.text = text
        self.alts = tuple(a for a in alts if a.text and a.text != text)
        self.readings = (Alt("", text, 1.0),) + self.alts
        self.src = src
        self.native = native
        self.fold = fold
        self.indic = indic
        self.initial = initial
        self.abjad = abjad
        self.kind = kind
        # Everything the similarity of two tokens can depend on.
        self.key = "|".join((text, ",".join([f"{c}:{t}:{w:g}" for c, t, w in self.alts]), native, fold, indic, src,
                             "i" if initial else "", "a" if abjad else ""))
        self.cyrillic = any("\u0400" <= c <= "\u04ff" for c in native)
        self._pack_keys = None
        self._patronymic = False      # False = not computed yet

    def __repr__(self):
        return f"Token({self.text!r}, alts={[a.text for a in self.alts]})"


def join_tokens(tokens, alt_weight):
    """Concatenate tokens, reading by reading."""
    if len(tokens) == 1:
        return tokens[0]
    alts = []
    for channel in dict.fromkeys(a.channel for t in tokens for a in t.alts):
        text = "".join(next((a.text for a in t.alts if a.channel == channel), t.text) for t in tokens)
        alts.append(Alt(channel, text, alt_weight))
    return Token("".join(t.text for t in tokens), alts, src=tokens[0].src)
