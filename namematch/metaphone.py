"""Double Metaphone (Lawrence Philips' algorithm).

Port of the ``double-metaphone`` package 2.0.1, (c) 2014 Titus Wormer, MIT licence.
"""
from __future__ import annotations

import re
from functools import lru_cache

_VOWELS = frozenset("AEIOUY")
_SLAVO_GERMANIC = re.compile(r"W|K|CZ|WITZ")
_GERMANIC = re.compile(r"^(VAN |VON |SCH)")
_SILENT_START = re.compile(r"^(GN|KN|PN|WR|PS)")
_GREEK_CH_START = re.compile(r"^CH(IA|EM|OR([^E])|YM|ARAC|ARIS)")
_GREEK_CH = re.compile(r"ORCHES|ARCHIT|ORCHID")
_G_KJ_START = re.compile(r"Y[\s\S]|E[BILPRSY]|I[BELN]")
_ANGER = re.compile(r"^[DMR]ANGER")
_GERMAN_SH = re.compile(r"EIM|OEK|OLM|OLZ")
_DUTCH_SCH = re.compile(r"E[DMNR]|UY|OO")
_AS_OS = re.compile(r"AS|OS")


@lru_cache(maxsize=200_000)
def double_metaphone(value):
    """Return the ``(primary, secondary)`` codes of *value*."""
    length = len(value)
    last = length - 1
    w = value.upper() + "     "       # negative look-behind lands on these spaces, like "no character"
    slavo_germanic = bool(_SLAVO_GERMANIC.search(w))
    germanic = bool(_GERMANIC.search(w))
    first, second = [], []
    i = 0

    def add(a, b=None):
        first.append(a)
        second.append(a if b is None else b)

    if _SILENT_START.search(w):
        i = 1
    if w[0] == "X":
        add("S")
        i = 1

    while i < length:
        ch, prev, nxt, nxt2 = w[i], w[i - 1], w[i + 1], w[i + 2]

        if ch in "AEIOUYÀÊÉ":
            if i == 0:
                add("A")
            i += 1
        elif ch == "B":
            add("P")
            i += 2 if nxt == "B" else 1
        elif ch == "Ç":
            add("S")
            i += 1
        elif ch == "C":
            i += _letter_c(w, i, prev, nxt, nxt2, germanic, add)
        elif ch == "D":
            if nxt == "G":
                if nxt2 in "EIY":
                    add("J")
                    i += 3
                else:
                    add("TK")
                    i += 2
            else:
                add("T")
                i += 2 if nxt in "TD" else 1
        elif ch == "F":
            add("F")
            i += 2 if nxt == "F" else 1
        elif ch == "G":
            i += _letter_g(w, i, prev, nxt, nxt2, germanic, slavo_germanic, add)
        elif ch == "H":
            # Only kept at the start before a vowel, or between two vowels.
            if nxt in _VOWELS and (i == 0 or prev in _VOWELS):
                add("H")
                i += 1
            i += 1
        elif ch == "J":
            i += _letter_j(w, i, last, prev, nxt, slavo_germanic, add)
        elif ch == "K":
            add("K")
            i += 2 if nxt == "K" else 1
        elif ch == "L":
            if nxt == "L":
                # Spanish: cabrillo, gallegos.
                if ((i == length - 3 and ((prev == "A" and nxt2 == "E") or (prev == "I" and nxt2 in "OA")))
                        or (prev == "A" and nxt2 == "E" and (w[last] in "AO" or _AS_OS.search(w[last - 1:length])))):
                    add("L", "")
                    i += 2
                    continue
                i += 1
            add("L")
            i += 1
        elif ch == "M":
            # dumb, thumb
            silent_b = prev == "U" and nxt == "B" and (i + 1 == last or w[i + 2:i + 4] == "ER")
            add("M")
            i += 2 if nxt == "M" or silent_b else 1
        elif ch == "N":
            add("N")
            i += 2 if nxt == "N" else 1
        elif ch == "Ñ":
            add("N")
            i += 1
        elif ch == "P":
            if nxt == "H":
                add("F")
                i += 2
            else:
                add("P")
                i += 2 if nxt in "PB" else 1
        elif ch == "Q":
            add("K")
            i += 2 if nxt == "Q" else 1
        elif ch == "R":
            # French Rogier, but not Hochmeier.
            if (i == last and not slavo_germanic and prev == "E" and w[i - 2] == "I" and w[i - 4] != "M"
                    and w[i - 3] not in "EA"):
                add("", "R")
            else:
                add("R")
            i += 2 if nxt == "R" else 1
        elif ch == "S":
            i += _letter_s(w, i, last, prev, nxt, nxt2, slavo_germanic, add)
        elif ch == "T":
            if (nxt == "I" and nxt2 == "O" and w[i + 3] == "N") or (nxt == "I" and nxt2 == "A") or (nxt == "C" and nxt2 == "H"):
                add("X")
                i += 3
            elif nxt == "H" or (nxt == "T" and nxt2 == "H"):
                # Thomas, Thames, or Germanic.
                if germanic or (nxt2 in "OA" and w[i + 3] == "M"):
                    add("T")
                else:
                    add("0", "T")
                i += 2
            else:
                add("T")
                i += 2 if nxt in "TD" else 1
        elif ch == "V":
            add("F")
            i += 2 if nxt == "V" else 1
        elif ch == "W":
            if nxt == "R":
                add("R")
                i += 2
                continue
            if i == 0:
                if nxt in _VOWELS:
                    add("A", "F")           # Wasserman ~ Vasserman
                elif nxt == "H":
                    add("A")
            if ((prev in "EO" and nxt == "S" and nxt2 == "K" and w[i + 3] in "IY") or w[:3] == "SCH"
                    or (i == last and prev in _VOWELS)):
                add("", "F")                # Arnow ~ Arnoff
                i += 1
            elif nxt == "I" and nxt2 in "CT" and w[i + 3] == "Z":
                add("TS", "FX")             # Filipowicz
                i += 4
            else:
                i += 1
        elif ch == "X":
            if not (i == last and prev == "U" and w[i - 2] in "AO"):   # breaux
                add("KS")
            i += 2 if nxt in "CX" else 1
        elif ch == "Z":
            if nxt == "H":
                add("J")
                i += 2
                continue
            if (nxt == "Z" and nxt2 in "AIO") or (slavo_germanic and i > 0 and prev != "T"):
                add("S", "TS")
            else:
                add("S")
            i += 2 if nxt == "Z" else 1
        else:
            i += 1

    return "".join(first), "".join(second)


def _letter_c(w, i, prev, nxt, nxt2, germanic, add):
    """Encode a C and return how many characters were consumed."""
    if (prev == "A" and nxt == "H" and nxt2 != "I" and w[i - 2] not in _VOWELS
            and (nxt2 != "E" or w[max(i - 2, 0):i + 4] in ("BACHER", "MACHER"))):
        add("K")
        return 2
    if i == 0 and w[1:6] == "AESAR":
        add("S")
        return 2
    if w[i + 1:i + 4] == "HIA":
        add("K")
        return 2
    if nxt == "H":
        if i > 0 and nxt2 == "A" and w[i + 3] == "E":     # Michael
            add("K", "X")
        elif i == 0 and _GREEK_CH_START.search(w):
            add("K")
        elif (germanic or _GREEK_CH.search(w[max(i - 2, 0):i + 4]) or nxt2 in "TS"
              or ((i == 0 or prev in "AEOU") and nxt2 in " BFHLMNRVW")):
            add("K")
        elif i == 0:
            add("X")
        elif w[:2] == "MC":
            add("K")
        else:
            add("X", "K")
        return 2
    if nxt == "Z" and w[max(i - 2, 0):i] != "WI":         # Czerny
        add("S", "X")
        return 2
    if w[i + 1:i + 4] == "CIA":                           # Focaccia
        add("X")
        return 3
    if nxt == "C" and not (i == 1 and w[0] == "M"):       # double C, but not McClellan
        if nxt2 in "IEH" and w[i + 2:i + 4] != "HU":
            if (i == 1 and prev == "A") or w[i - 1:i + 4] in ("UCCEE", "UCCES"):
                add("KS")
            else:
                add("X")
            return 3
        add("K")
        return 2
    if nxt in "GKQ":
        add("K")
        return 2
    if nxt == "I" and nxt2 in "EO":
        add("S", "X")
        return 2
    if nxt in "IEY":
        add("S")
        return 2
    add("K")
    return 3 if nxt == " " and nxt2 in "CGQ" else 1       # Mac Caffrey, Mac Gregor


def _letter_g(w, i, prev, nxt, nxt2, germanic, slavo_germanic, add):
    if nxt == "H":
        if i > 0 and prev not in _VOWELS:
            add("K")
        elif i == 0:
            add("J" if nxt2 == "I" else "K")
        elif w[i - 2] in "BHD" or w[i - 3] in "BHD" or w[i - 4] in "BH":
            pass                                          # Hugh, bough, Broughton
        elif i > 2 and prev == "U" and w[i - 3] in "CGLRT":
            add("F")                                      # laugh, cough, tough
        elif prev != "I":
            add("K")
        return 2
    if nxt == "N":
        if i == 1 and w[0] in _VOWELS and not slavo_germanic:
            add("KN", "N")
        elif w[i + 2:i + 4] != "EY" and not slavo_germanic:
            add("N", "KN")
        else:
            add("KN")
        return 2
    if w[i + 1:i + 3] == "LI" and not slavo_germanic:     # Tagliaro
        add("KL", "L")
        return 2
    if i == 0 and _G_KJ_START.search(w[1:3]):
        add("K", "J")
        return 2
    if ((w[i + 1:i + 3] == "ER" and prev not in "IE" and not _ANGER.search(w[:6]))
            or (nxt == "Y" and prev not in "EGIR")):
        add("K", "J")
        return 2
    if nxt in "EIY" or (prev in "AO" and nxt == "G" and nxt2 == "I"):   # biaggi
        if w[i + 1:i + 3] == "ET" or germanic:
            add("K")
        else:
            add("J", "J" if w[i + 1:i + 5] == "IER " else "K")
        return 2
    add("K")
    return 2 if nxt == "G" else 1


def _letter_j(w, i, last, prev, nxt, slavo_germanic, add):
    san = w[:4] == "SAN "
    if w[i:i + 4] == "JOSE" or san:
        if san or (i == 0 and w[4] == " "):
            add("H")
        else:
            add("J", "H")
        return 1
    if i == 0:
        add("J", "A")                                     # Yankelovich ~ Jankelowicz
    elif not slavo_germanic and nxt in "AO" and prev in _VOWELS:
        add("J", "H")                                     # bajador
    elif i == last:
        add("J", "")
    elif prev not in "SKL" and nxt not in "LTKSNMBZ":
        add("J")
    elif nxt == "J":
        return 2
    return 1


def _letter_s(w, i, last, prev, nxt, nxt2, slavo_germanic, add):
    if nxt == "L" and prev in "IY":                       # isle, carlisle
        return 1
    if i == 0 and w[1:5] == "UGAR":
        add("X", "S")
        return 1
    if nxt == "H":
        add("S" if _GERMAN_SH.search(w[i + 1:i + 5]) else "X")
        return 2
    if nxt == "I" and nxt2 in "OA":
        add("S", "S" if slavo_germanic else "X")
        return 3
    if nxt == "Z" or (i == 0 and nxt in "LMNW"):          # Smith ~ Schmidt, Snider ~ Schneider
        add("S", "X")
        return 2 if nxt == "Z" else 1
    if nxt == "C":
        if nxt2 == "H":
            sub = w[i + 3:i + 5]
            if _DUTCH_SCH.search(sub):                    # school, schooner; schermerhorn, schenker
                add(*(("X", "SK") if sub in ("ER", "EN") else ("SK", "SK")))
            elif i == 0 and w[3] not in _VOWELS and w[3] != "W":
                add("X", "S")
            else:
                add("X")
        elif nxt2 in "IEY":
            add("S")
        else:
            add("SK")
        return 3
    if i == last and w[max(i - 2, 0):i] in ("AI", "OI"):  # resnais, artois
        add("", "S")
    else:
        add("S")
    return 2 if nxt == "S" else 1
