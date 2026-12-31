"""Parts of a name that are not surname or given name: regnal numbers, noble titles, epithets (Henry IV, Duke of Bavaria).

Numbers are compared as numbers across scripts (IV = 4世 = 四世 = 4세 = الرابع).  Titles and epithets are often translated
or left out in another language, so they give an additional reading without them.
"""
from __future__ import annotations

import re

_ROMAN = {"I": 1, "V": 5, "X": 10}
_HAN_DIGITS = {c: i for i, c in enumerate("一二三四五六七八九", 1)}
_ORDINALS = {w: i for words in (
    "الاول الثاني الثالث الرابع الخامس السادس السابع الثامن التاسع العاشر",
    "הראשון השני השלישי הרביעי החמישי השישי השביעי השמיני התשיעי העשירי",
    "первый второй третий четвертый пятый шестой седьмой восьмой девятый десятый",
) for i, w in enumerate(words.split(), 1)}
_ORDINALS.update({"הראשונה": 1, "השנייה": 2, "השניה": 2, "الاولى": 1, "الثانية": 2, "الثالثة": 3, "первая": 1, "вторая": 2})
_ORDINAL = re.compile(r"(?<=\s)(" + "|".join(sorted(_ORDINALS, key=len, reverse=True)) + r")(?=[\s,]|$)")
_NATIVE_NUMBER = re.compile("(?<=[^\\W\\d_])[ ·]*(?:(\\d{1,2})|([一二三四五六七八九十]{1,3}))(?:世|세)(?=$|[^\\w]|の|의)")
#: clear Roman numerals, and I or V, which may also be an initial
_ROMAN_NUMBER = re.compile(r"(?<=[^\W\d_]\s)(X{0,2}(?:IX|IV|V?I{2,3}|VI|XI|XV|XX)|XX?|[IV])(?=\s|[,(]|$)")
_CYRILLIC_ROMAN = str.maketrans("ІХ", "IX")
_JUNIOR = re.compile(r"[\s,]+(jr|junior|sr|senior)\.?$", re.I)

_TITLE_WORDS = ("king|queen|prince|princess|emperor|empress|duke|duchess|archduke|archduchess|grand duke|grand duchess|earl|"
                "count|countess|baron|baroness|viscount|viscountess|marquess|marquis|marchioness|margrave|landgrave|elector|"
                "palatine|lord|lady|infante|infanta|pope|saint|st|sultan|tsar|tsarina|khan|dowager|consort|regent|"
                "baronet|bt|knight|sir|dame|bishop|archbishop|cardinal")
_NOBLE_TAIL = re.compile(rf",\s*(?:[^,\s]+\s+){{0,3}}?(?:{_TITLE_WORDS})\b.*$", re.I)
_LEADING = re.compile(
    rf"^(?:(?:{_TITLE_WORDS})\.?|성녀|성|ال[اأ]مير|ال[اأ]مير[هة]|الملك|الملك[هة]|القديس|القديس[هة]|السلطان|הנסיך|הנסיכה|המלך|המלכה|הקדוש|"
    r"князь|княгиня|княжна|граф|графиня|барон|баронесса|принц|принцесса|король|королева|император|императрица|святой|святая)\s+",
    re.I)
_LATIN_EPITHET = re.compile(r"(?<=[^\W\d_])\s+(?:of|the)\s+\S.*$", re.I)
_PLACES = re.compile(r"(?<=[^\W\d_,.] )of\s+((?:the\s+)?[^\W\d_][\w'’-]*(?:(?:\s+and\s+|\s+)(?!of\b)[^\W\d_a-z][\w'’-]*){0,3})")
_PLACE_WORD = re.compile(r"[^\W\d_][\w'’]*")
_NOT_PLACES = frozenset("""the and of great saint st new old lower upper north south east west northern southern eastern western county house holy
cross two kingdom isle lord king queen""".split())
#: words that link a name with a place in other languages, and Roman numbers
_LINKS = re.compile(r"(?:de|di|da|do|del|della|of|von|van|zu|zur|zum|af|av|al|d|dari|ii|iii|iv|v|vi|vii|viii|ix|x|i)\b", re.I)
_BEFORE_TITLE = re.compile(r",|\bof\b")
_ROMAN_WORD = re.compile(r"[IVX]+\.?|\d+(?:st|nd|rd|th)?")
_KOREAN_POSSESSIVE = re.compile("^[가-힣]{2,}의\\s+(?=[가-힣])")
_JAPANESE_POSSESSIVE = re.compile("^[ァ-ヺー・]{2,}の(?=[ァ-ヺ])")


_HAN = "\u3400-\u9fff"
_HAN_NOBLE = "公爵|侯爵|伯爵|子爵|男爵|大公|親王|亲王|王子|公主|國王|国王|女王|皇后|王后|王儲|王储|夫人|皇帝|蘇丹|苏丹"
_HAN_ORDINAL_TITLE = re.compile(f"第[一二三四五六七八九十\\d]+[代任][^·,\\s]{{1,12}}?(?:{_HAN_NOBLE})")
_HAN_TAIL = re.compile(f"(?<=[{_HAN}]{{2}}),.*$")
_HAN_LEADING = re.compile(f"^(?:[^·,\\s]{{2,9}}?(?:{_HAN_NOBLE})(?=[{_HAN}]{{2,}})|[^·,\\s]{{2,8}}的(?=[{_HAN}]{{2,}})|教宗|教皇|聖(?=[{_HAN}]{{3,}}|[{_HAN}]{{2,}}·)|"
                          f"圣(?=[{_HAN}]{{3,}}|[{_HAN}]{{2,}}·)|(?:唐|小|大|老)·|小(?=[{_HAN}]{{2,}}·))")
_HAN_TRAILING = re.compile(f"(?<=[{_HAN}]{{2}})(?:{_HAN_NOBLE}|伯爵夫人|公爵夫人|博士|爵士|主教|總主教|总主教|神父|太后|太子)$")


def _without_han_titles(text):
    """第一代格蘭維爾伯爵約翰·加特利 -> 約翰·加特利, 剑桥公爵威廉王子 -> 威廉, 薩伏依的瑪格麗塔 -> 瑪格麗塔."""
    if not re.search(f"[{_HAN}]{{3}}", text):
        return text
    out = _HAN_ORDINAL_TITLE.sub("", text).strip(" ,")
    out = _HAN_TAIL.sub("", out)
    for _ in range(2):
        out = _HAN_LEADING.sub("", out)
    return _HAN_TRAILING.sub("", out)


def _roman(text):
    total = 0
    for c, following in zip(text, text[1:] + " "):
        value = _ROMAN[c]
        total += -value if _ROMAN.get(following, 0) > value else value
    return total


def _han_number(text):
    tens, ten, ones = text.partition("十")
    return (_HAN_DIGITS.get(tens, 1) * 10 + _HAN_DIGITS.get(ones, 0)) if ten else _HAN_DIGITS.get(text, 0)


def take_number(text):
    """(text without the number, number or None, certain) for a name in its original case."""
    m = _JUNIOR.search(text)
    if m:                                               # Junior is the second, Senior the first of the name
        return text[:m.start()], 2 if m.group(1)[0] in "jJ" else 1, True
    m = _NATIVE_NUMBER.search(text)
    if m:
        number = int(m.group(1)) if m.group(1) else _han_number(m.group(2))
        return text[:m.start()] + text[m.end():], number or None, True
    m = _ORDINAL.search(text.translate({0x623: "ا", 0x649: "ي"}).lower())
    if m:
        return text[:m.start()] + text[m.end():], _ORDINALS[m.group(1)], True
    fixed = text.translate(_CYRILLIC_ROMAN)
    m = _ROMAN_NUMBER.search(fixed)
    if m:
        numeral = m.group(1)
        shouting = text.upper() == text
        if len(numeral) == 1:                           # "Kumar V." may be an initial, "Malcolm X" is a name
            if re.match(r"\s+[^\W\d_a-zа-яё]", text[m.end():]):      # "Mary I Smith"
                return text, None, False
            if numeral == "X" and not re.match(r"\s*,|\s+of\b", text[m.end():]):
                return text, None, False
            return text[:m.start()] + text[m.end():], _roman(numeral), bool(re.match(r"\s*,|\s+of\b", text[m.end():]))
        if not (shouting and numeral in ("VI", "XI")):  # NGUYEN VI, JINPING XI
            return text[:m.start()] + text[m.end():], _roman(numeral), True
    return text, None, False


def take_noble_tail(text):
    """("Mary Herbert", "Countess of Pembroke") for "Mary Herbert, Countess of Pembroke"."""
    m = _NOBLE_TAIL.search(text)
    if not m or (len(text[:m.start()].split()) < 2 and " of " not in m.group().lower()):     # "Hooker, Earl"
        return text, ""
    return text[:m.start()], text[m.start():].strip(" ,")


def places(text):
    """(words of the name before its title, places in it) of "Otto, Count of Lippe": (1, ("lippe",), True).

    The last value tells whether a comma stands before the title; without a place the result is (0, (), False)."""
    found = [w.lower() for part in _PLACES.findall(text) for w in _PLACE_WORD.findall(part) if w.lower() not in _NOT_PLACES]
    if not found:
        return 0, (), False
    core = _LEADING.sub("", _BEFORE_TITLE.split(text, maxsplit=1)[0].strip())
    return sum(not _ROMAN_WORD.fullmatch(w) for w in core.split()), tuple(found), bool(_NOBLE_TAIL.search(text))


def plain_name(tokens):
    """Whether words are first names and surnames only: Otto Schmidt, but not Otto von Lippe or Otto IV."""
    return len(tokens) > 1 and not any(_LINKS.fullmatch(t) or t.isdigit() for t in tokens)


def without_epithets(text):
    """The name without leading titles, "of ...", "the ..." and possessive epithets; '' when there are none."""
    out = _JAPANESE_POSSESSIVE.sub("", _KOREAN_POSSESSIVE.sub("", _without_han_titles(text)))
    out = _LEADING.sub("", _LATIN_EPITHET.sub("", out)).strip()
    return out if out and out != text else ""
