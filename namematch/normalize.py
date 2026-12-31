"""Stage 1: Unicode normalisation, title removal, script detection and tokenisation."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from . import cleanup, epithets, tables
from .scripts import MAJOR, SCRIPT, primary_script, script_counts, strip_marks

#: No real name is longer; the limit keeps the cost of garbage input bounded.
MAX_TOKENS = 64
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_BRACKETS = re.compile("[(\\[{（【「『\"“«][^)\\]}）】」』\"”»]*[)\\]}）】」』\"”»]")
_CSV_QUOTES = re.compile(r'^\s*"((?:[^"]|"")*)"\s*$')
_COMMAS = str.maketrans({"၊": ",", "،": ",", "、": ",", "།": " ", "။": " "})
#: Thai writes royal and noble titles together with the name, and "of" (แห่ง) together with the place
_THAI_TITLE = re.compile(
    "^(?:สมเด็จพระสันตะปาปา|สมเด็จพระจักรพรรดินี|สมเด็จพระจักรพรรดิ|สมเด็จพระราชินีนาถ|สมเด็จพระราชินี|สมเด็จพระเจ้า|สมเด็จเจ้าฟ้าชาย|"
    "สมเด็จเจ้าฟ้าหญิง|สมเด็จเจ้าฟ้า|สมเด็จพระ|สมเด็จ|พระเจ้า|พระราชินีนาถ|พระราชินี|พระนาง|จักรพรรดินี|จักรพรรดิ|อาร์ชดัชเชส|อาร์ชดยุก|"
    "แกรนด์ดัชเชส|แกรนด์ดยุก|ดัชเชส|เจ้าหญิง|เจ้าชาย|ฟาโรห์|สุลต่าน|นักบุญ)(?=[\u0e00-\u0e7f]{3})")
_GREEK_NUMERALS = dict(zip("Α Β Γ Δ Ε ΣΤ Ζ Η Θ Ι ΙΑ ΙΒ ΙΓ ΙΔ ΙΕ ΙΣΤ".split(),
                           "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI".split()))
_GREEK_NUMBER = re.compile("(?<=[α-ωά-ώς])\\s+(" + "|".join(sorted(_GREEK_NUMERALS, key=len, reverse=True)) + ")(?:[΄'’´ʹ\u0384]| ?\u0301)")
_THAI = re.compile("[\u0e00-\u0e7f]")
_THAI_NUMBER = re.compile("ที่\\s*([0-9๐-๙]{1,2})")
_TIBETAN_LINEAGE = re.compile("^.*[༠-༩]+\u0f0b?(?=[\u0f40-\u0fbc])")            # "Kagyu lama 07 Karma Jigme"
_PARTICLES = re.compile(r"(?<![-‐‑])\b(?:a/l|a/p|s/o|d/o|bin|binti|bte|bt)\b(?=\s+[^\W\d_])", re.I)      # not the Bin of Jeong Su-bin
_FILIATION = re.compile(r"([^\W\d_]{3,})\s+(?:bin|ibn|ben|bint|binti|بن|ابن|بنت)\s+([^\W\d_]{3,})", re.I)
_TITLE = re.compile(
    r"^(?:(?:mr|mrs|ms|miss|mx|dr|prof|professor|sir|dame|madam|mdm|madame|mme|mlle|monsieur|herr|frau|senor|se[nñ]ora|"
    r"datuk|dato|datin|tan sri|puan sri|toh puan|tun|tengku|tunku|encik|cik|puan|haji|hajjah|hajah|hj|hjh|ustaz|ustazah|"
    r"rev|reverend|sheikh|shaikh|sheik|sayyid|the hon|hon|judge|capt|captain|col|gen|lt|sgt|rt|emperor|empress|tenn[oō])"
    r"\b\.?\s*)+", re.I)
_SHEIKH = re.compile(r"^(sheikh|shaikh|sheik)\.?$", re.I)
_SUFFIX = re.compile(r"(?:\s+|,\s*)(?:jr|sr|ii|iii|iv|phd|md|esq|dds|mba|cpa)\.?$", re.I)
_HAN_TITLE = re.compile("(先生|女士|小姐|博士|教授|老师|老師|医生|醫生|经理|經理|太太|同志|天皇|内親王|親王|皇女|上皇|法皇)$")
_ARABIC_TITLE = re.compile(r"^(السيد|السيدة|الدكتور|الدكتورة|الشيخ|الأستاذ|الاستاذ)\s+")
_APOSTROPHES = re.compile("[’‘`´']")
_HAN_DOT = re.compile("(?<=[\u3400-\u9fff])\\s*[.∙•・]\\s*(?=[\u3400-\u9fff])")
_DOTS = re.compile("[·・•‧]")
_DIGIT_IN_WORD = re.compile(r"(?<=[A-Za-z])[013459](?=[A-Za-z])")           # Sech1n; not "wei2" or "3rd"
_DIGIT_LETTERS = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "9": "g"}
_TONE_DIGIT = re.compile(r"^[a-z]+[1-5]$")

_ARABIC_MARKS = re.compile("[\u064b-\u065f\u0670\u0640\u06d6-\u06ed]")
_ARABIC_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ة": "ه", "ک": "ك", "ڤ": "ف",
                              "پ": "ب", "چ": "ج", "گ": "ك"})

_CYRILLIC_TO_LATIN = {}
for _latin, _cyr in tables.LATIN_TO_CYRILLIC.items():
    _CYRILLIC_TO_LATIN.setdefault(_cyr, _latin)
_LATIN_LETTER = re.compile("[A-Za-z]")
_WORD = re.compile(r"[^\W\d_]+")
_CYRILLIC_LETTER = re.compile("[\u0400-\u04ff]")
_GREEK_LETTER = re.compile("[\u0370-\u03ff]")
_LATIN_EDGE = re.compile("[a-zA-Z\u0100-\u017f]")


@dataclass
class Normalized:
    """Result of stage 1."""
    raw: str
    nfkc: str
    clean: str
    tokens: list
    counts: dict                    # script -> number of letters
    primary: str                    # dominant script
    order: str                      # family-first, given-first, comma or auto
    family_size: int = 0            # number of tokens before the comma in "Family, Given"
    titles: list = field(default_factory=list)
    aliases: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    filiation: tuple = ()           # ("ahmad", "hasan") for Ahmad bin Hasan
    number: int = 0                 # regnal or generational number: Henry IV, 4세, Junior
    number_certain: bool = False    # False: "I" or "V" that may be an initial
    places: tuple = (0, (), False)  # words before "Duke of ...", the places in it, after a comma
    reduced: str = ""               # the name without titles and epithets, when it has any

    @property
    def mixed(self):
        return len(self.counts) > 1


def fold_marks(ch, script):
    """Script-aware removal of diacritics from one character."""
    if "\u0300" <= ch <= "\u036f":             # stress marks that have no composed form: Ива́нов
        return ""
    if _ARABIC_MARKS.match(ch):                # vowel signs and tatweel
        return ""
    if script in ("Latin", "Greek"):
        return strip_marks(ch)
    if script == "Arabic":
        return ch.translate(_ARABIC_FOLD)
    if script == "Hebrew":
        return "" if "\u0591" <= ch <= "\u05c7" else ch
    return ch


def fold_text(text):
    return unicodedata.normalize("NFC", "".join(fold_marks(ch, SCRIPT[ch]) for ch in text))


def mend_homoglyphs(s, notes):
    """Rewrite tokens that mix look-alike letters of two scripts in their dominant script."""
    if not _LATIN_LETTER.search(s) or not (_CYRILLIC_LETTER.search(s) or _GREEK_LETTER.search(s)):
        return s
    changed = []
    l2c, c2l, g2l = tables.LATIN_TO_CYRILLIC, _CYRILLIC_TO_LATIN, tables.GREEK_TO_LATIN

    def repair(m):
        token = m.group()
        counts = {"Cyrillic": len(_CYRILLIC_LETTER.findall(token)), "Latin": len(_LATIN_LETTER.findall(token)),
                  "Greek": len(_GREEK_LETTER.findall(token))}
        if sum(n > 0 for n in counts.values()) < 2:
            return token
        dominant = max(counts, key=counts.get)      # a tie goes to Cyrillic, then Latin
        forms = {"Cyrillic": "".join(l2c.get(ch) or l2c.get(g2l.get(ch, ""), ch) for ch in token),
                 "Latin": "".join(c2l.get(ch) or g2l.get(ch, ch) for ch in token)}
        clean = [k for k, w in forms.items() if sum(map(bool, (_LATIN_LETTER.search(w), _CYRILLIC_LETTER.search(w), _GREEK_LETTER.search(w)))) == 1]
        if len(clean) == 1:                         # Реtеr: t and r have no Cyrillic twin
            dominant = clean[0]
        out = forms.get(dominant, token)
        if out != token:
            changed.append(f"{token} → {out}")
        return out

    s = re.sub(r"\S+", repair, s)
    # a whole word of look-alikes among words of the other script: Peter Сох, with a Cyrillic Сох
    kinds = [(w, bool(_LATIN_LETTER.search(w)), bool(_CYRILLIC_LETTER.search(w))) for w in _WORD.findall(s)]
    for source, table in ((1, l2c), (2, c2l)):
        foreign = {k[0] for k in kinds if k[source] and not k[3 - source]}
        home = [k[0] for k in kinds if k[3 - source] and not all(ch in (c2l if source == 1 else l2c) for ch in k[0])]
        if home and foreign and all(ch in table for w in foreign for ch in w):
            s = _WORD.sub(lambda m: "".join(map(table.get, m.group())) if m.group() in foreign else m.group(), s)
            changed.append(f"{', '.join(sorted(foreign))} → {'Cyrillic' if source == 1 else 'Latin'} letters")
            break
    if changed:
        notes.append("homoglyph repair (mixed-script look-alikes): " + ", ".join(changed))
    return s


def _drop_genitive_no(s):
    """Japanese genitive particle between Latin words: Taira no Kiyomori = 平清盛."""
    words = re.split(r"(\s+)", s)
    for i in range(2, len(words) - 2, 2):
        if words[i].lower() == "no" and _LATIN_EDGE.match(words[i - 2][-1:]) and _LATIN_EDGE.match(words[i + 2][:1]):
            words[i] = " "
    return "".join(words)


def normalize(raw, order="auto", drop_particles=True, repair_homoglyphs=True, use_epithets=True):
    """Clean a raw name and split it into lower-case tokens."""
    raw, notes, aliases, titles = "" if raw is None else str(raw), [], [], []
    raw, cut = cleanup.shorten(raw)
    if cut:
        notes.append(f"too long for a name: only the first {cleanup.MAX_LETTERS} characters, and {cleanup.MAX_WORD} of each word, are used")
    if cleanup.is_placeholder(raw):
        notes.append("stands for a missing name")
        raw = ""
    joined = cleanup.join_apart(raw)
    if joined != raw:
        notes.append(f"letters written apart: read as {joined}")
        raw = joined
    nfkc = unicodedata.normalize("NFKC", raw).translate(_COMMAS)
    quoted = _CSV_QUOTES.match(nfkc)
    if quoted:                                  # a field of a CSV file: "Eddie ""Piolín"" Sotelo"
        nfkc = quoted.group(1).replace('""', '"')
    s = _INVISIBLE.sub("", nfkc)

    def take_alias(m):
        alias = m.group()[1:-1].strip()
        if alias:
            aliases.append(alias)
        return " "
    def take_thai_title(m):
        titles.append(m.group())
        return ""
    s = _BRACKETS.sub(take_alias, s)
    filiation = _FILIATION.search(s)
    if drop_particles:
        s = _drop_genitive_no(_PARTICLES.sub(" ", s))
    if repair_homoglyphs:
        s = mend_homoglyphs(s, notes)

    places = epithets.places(s) if use_epithets else (0, (), False)
    if use_epithets:                            # Αλέξανδρος Β΄ = Alexander II
        s = _GREEK_NUMBER.sub(lambda m: " " + _GREEK_NUMERALS[m.group(1)] + " ", s)
    number, certain, reduced, thai_name, thai_number = None, False, "", "", 0
    if use_epithets:
        if _THAI.search(s):
            s = _THAI_TITLE.sub(take_thai_title, s.strip())
            thai_name = s.partition("แห่ง")[0]
            s = s.replace("แห่ง", " ")
            m = _THAI_NUMBER.search(s)
            if m:
                s, thai_number = s[:m.start()] + " " + s[m.end():], int(m.group(1))
        s = _TIBETAN_LINEAGE.sub("", s)
        s, tail = epithets.take_noble_tail(s)
        if tail:
            titles.append(tail)
        rest, number, certain = (s, thai_number, True) if thai_number else epithets.take_number(s.strip())
        if number:
            notes.append(f"regnal or generational number {number}" + ("" if certain else " (or an initial)"))
        reduced = _THAI_NUMBER.sub("", thai_name) if thai_name else epithets.without_epithets(rest) or (rest if number and not certain else "")
        if certain:
            s = rest

    if repair_homoglyphs and _DIGIT_IN_WORD.search(s):
        fixed = _DIGIT_IN_WORD.sub(lambda m: _DIGIT_LETTERS[m.group()], s)
        notes.append(f"digits used as letters: {s.strip()} → {fixed.strip()}")
        s = fixed

    if re.search("[İıŞşĞğ]", s):
        s = s.replace("İ", "i").replace("I", "ı")
        notes.append("locale-aware lowercase (tr)")
    s = s.lower().strip()

    def take_title(m):
        titles.append(m.group().strip())
        return ""
    stripped = _TITLE.sub(take_title, s)
    # "Sheikh Hasina": when Sheikh is the only honorific and one token would be left, it is part of the name.
    if len(titles) == 1 and _SHEIKH.match(titles[0]) and len(stripped.split()) == 1:
        titles.clear()
        stripped = s
    if not stripped:                            # "Tun Tun": the whole name looks like honorifics
        titles.clear()
        stripped = s
    s = _ARABIC_TITLE.sub(take_title, stripped)
    while _SUFFIX.search(s):                    # "John Smith, MBA, PhD"
        s = _SUFFIX.sub(take_title, s)
    if _HAN_TITLE.sub("", s):
        s = _HAN_TITLE.sub(take_title, s)

    s = _APOSTROPHES.sub("", fold_text(s))              # o'brien -> obrien, ch'en -> chen
    s = _HAN_DOT.sub(" · ", s)
    s = _DOTS.sub(" · ", s)                             # separator of foreign names written in Han / kana
    s = "".join(ch if MAJOR[ch] in "LMN" or ch == "·" else " , " if ch == "," else " " for ch in s)
    words = s.split()
    family_size = words.index(",") if "," in words else 0
    tokens = [t[:-1] if _TONE_DIGIT.match(t) else t for t in words if t != ","]
    if family_size >= len(tokens):              # nothing after the comma
        family_size = 0
    if len(tokens) > MAX_TOKENS:
        notes.append(f"only the first {MAX_TOKENS} of {len(tokens)} words are used")
        tokens = tokens[:MAX_TOKENS]
        family_size = min(family_size, MAX_TOKENS - 1)
    counts = script_counts("".join(tokens))
    primary = primary_script(counts)
    if primary != "Han":
        tokens = [t for t in tokens if t != "·"]
    if order not in ("family-first", "given-first"):
        order = "comma" if family_size else "auto"
    return Normalized(raw, nfkc, " ".join(tokens), tokens, counts, primary, order, family_size, titles, aliases, notes,
                      number=number or 0, number_certain=certain, reduced=reduced, places=places,
                      filiation=tuple(fold_text(w.lower()) for w in filiation.groups()) if filiation else ())
