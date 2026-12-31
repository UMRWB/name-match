"""Repairs of the text before it is read as a name: excessive length, letters written apart, words that stand for no name."""
from __future__ import annotations

import re
import unicodedata

from .scripts import MAJOR, SCRIPT

#: No real name is longer. The limits keep the cost of any input bounded: the time grows with the square of the length.
MAX_LETTERS = 500
MAX_WORD = 80
_LONG_WORD = re.compile(r"(\S{%d})\S+" % MAX_WORD)
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")

#: scripts in which a single letter is not a word or a syllable of its own
_ALPHABETS = frozenset("Latin Cyrillic Greek Arabic Hebrew Armenian Georgian".split())
_APART = re.compile(r"(?<!\w)([^\W\d_])((?:([ ._*/|-])[^\W\d_](?:\3[^\W\d_])+)\.?)(?!\w)")
_CASE_BOUNDARY = re.compile(r"(?<=[^\W\d_])(?<![A-ZÀ-ÞА-ЯΑ-Ω])(?=[A-ZÀ-ÞА-ЯΑ-Ω])")

_NO_NAME = frozenset("""
unknown|name unknown|unknown name|not known|n/a|#n/a|n.a.|n.a|not available|not applicable|not provided|not given|not specified|none|null|no name|
nameless|unnamed|anonymous|undisclosed|tba|tbd|tbc|to be confirmed|to be announced|not stated|no data|unidentified|
неизвестно|неизвестен|неизвестный|неизвестная|нет данных|невідомо|невідомий|desconocido|desconocida|inconnu|inconnue|unbekannt|sconosciuto|
desconhecido|bilinmiyor|不详|不詳|未知|无名氏|無名氏|佚名|不明|氏名不詳|無名|미상|불명|이름없음|غير معروف|مجهول|לא ידוע|אלמוני
""".replace("\n", "").split("|"))


def shorten(text):
    """(text cut to a length that a name can have, whether something was cut)."""
    if len(text) <= MAX_WORD:
        return text, False
    text = _INVISIBLE.sub("", text)
    if len(text) > MAX_LETTERS:
        text = " ".join(text.split())
    short = _LONG_WORD.sub(r"\1", text[:MAX_LETTERS + MAX_WORD])[:MAX_LETTERS]
    return short, len(short) < len(text)


def _apart(letters):
    """Whether single letters in a row spell a word (J o h n), and are not initials (J. R. R.)."""
    if len(letters) < 4 or any(SCRIPT[c] not in _ALPHABETS for c in letters):
        return False
    return any(c.islower() or c.upper() == c.lower() for c in letters[1:])


def join_apart(text):
    """Join letters written apart: "J o h n  S m i t h" and "J.o.h.n.S.m.i.t.h" become "John Smith"."""
    if len(text) < 7 or not _APART.search(text):
        return text

    def join(m):
        letters = [c for c in m.group() if MAJOR[c] == "L"]
        # letters in capitals may be initials, unless there is nothing but them: J O H N S M I T H
        only = not any(MAJOR[c] == "L" for c in text[:m.start()] + text[m.end():])
        if not (_apart(letters) or only and len(letters) >= 5 and all(SCRIPT[c] in _ALPHABETS for c in letters)):
            return m.group()
        return _CASE_BOUNDARY.sub(" ", "".join(letters))
    parts = [p for p in re.split(r"(?:\s{2,}|\s*,\s*|\s+[._*/|-]+\s+)", text.strip()) if p]
    whole = [p for p in parts if re.fullmatch(r"[^\W\d_](?:([ ._*/|-])[^\W\d_](?:\1[^\W\d_])*)?\.?", p)]
    if len(parts) > 1 and len(whole) == len(parts):       # wider gaps between the words: every part is a word
        letters = [[c for c in p if MAJOR[c] == "L"] for p in parts]
        if sum(map(len, letters)) >= 5 and max(map(len, letters)) >= 3 and all(SCRIPT[c] in _ALPHABETS for p in letters for c in p):
            return (", " if "," in text else " ").join(map("".join, letters))
    return _APART.sub(join, text)


def is_placeholder(text):
    """Whether the text says that there is no name: unknown, N/A, 不详."""
    if len(text) > 40:
        return False
    text = " ".join(unicodedata.normalize("NFKC", text).lower().strip(" \t\r\n()[]<>\"'*-–—!?:;,").split())
    return text in _NO_NAME or text.rstrip(".") in _NO_NAME
