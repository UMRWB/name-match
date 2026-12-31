"""Reading and writing lists of names: text encodings, CSV and TSV files with their usual faults.

A file that cannot be read with certainty is refused with the number of the line, because a name that was read wrongly looks like a name
without a match.
"""
from __future__ import annotations

import csv
import io
import re
import sys
from typing import NamedTuple, Optional

_BOMS = ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16"))
_NAME_A = re.compile(r"name[ _-]?(?:a|1)|a")
_NAME_B = re.compile(r"name[ _-]?(?:b|2)|b")
_HEADER_WORD = re.compile(r"(?:.*[ _-])?(?:id|uid|uuid|no|nr|name|names|label|score|date|dob|category|note|notes|country|customer|first|last|"
                          r"surname|given|family|query|source|target|type|column)(?:[ _-]?\w{1,2})?|full_?name|first_?name|last_?name")
_FORMULA = re.compile(r"[=@\t\r]|[+-](?![\d.,() -]*$)")


class Table(NamedTuple):
    """Rows of a CSV or TSV file."""
    header: Optional[list]          # as written, None without one
    rows: list                      # lists of cells, all of the same length; empty rows are kept
    lines: list                     # number of the line on which each row ends


def decode(data, encoding=None):
    """Text of a file: UTF-8, UTF-16 with its mark, or the encoding given."""
    if not encoding:
        encoding = next((name for mark, name in _BOMS if data.startswith(mark)), "utf-8")
    try:
        return data.decode(encoding).lstrip("\ufeff")
    except LookupError:
        raise ValueError(f"unknown encoding {encoding!r}") from None
    except UnicodeDecodeError as e:
        line = data.count(b"\n", 0, e.start) + 1
        raise ValueError(f"line {line} is not {encoding} text; save the file as UTF-8, or name its encoding, such as "
                         f"--encoding cp1252 (Western European Windows) or cp1251 (Cyrillic Windows)") from None


def _delimiter(text):
    """The one of tab, comma and semicolon that the first line has most of, outside quotation marks."""
    first = re.sub(r'"[^"]*"', "", next((line for line in text.splitlines() if line.strip()), ""))
    return max("\t,;", key=first.count) if any(d in first for d in "\t,;") else ","


def read_rows(text, delimiter=None):
    """(rows, line numbers) of CSV or TSV text; ValueError with the line when quotation marks are not closed."""
    text = text.lstrip("\ufeff").replace("\0", "")
    limit = csv.field_size_limit(max(csv.field_size_limit(), len(text) + 1))
    rows, lines = [], []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter or _delimiter(text), strict=True)
        while True:
            start = reader.line_num + 1
            try:
                row = next(reader)
            except StopIteration:
                return rows, lines
            except csv.Error as e:
                raise ValueError(f"line {start}: a quotation mark is missing or stands inside a cell ({e})") from None
            rows.append(row)
            lines.append(start)
    finally:
        csv.field_size_limit(limit)


def read_table(text, is_header=None):
    """:class:`Table` of CSV or TSV text (comma, semicolon or tab).  *is_header* decides from the first row whether it is a header."""
    rows, lines = read_rows(text)
    while rows and not any(c.strip() for c in rows[0]):
        rows, lines = rows[1:], lines[1:]
    while rows and not any(c.strip() for c in rows[-1]):
        rows, lines = rows[:-1], lines[:-1]
    if not rows:
        return Table(None, [], [])
    header = None
    if (is_header or looks_like_header)(rows[0]):
        header, rows, lines = [c.strip() for c in rows[0]], rows[1:], lines[1:]
    width = len(header) if header else len(rows[0])
    for i, row in enumerate(rows):
        while len(row) > width and not row[-1].strip():
            row.pop()
        if len(row) > width:
            raise ValueError(f"line {lines[i]} has {len(row)} cells and the first line {width}; a name with a comma needs quotation marks: "
                             f"\"Smith, John\"")
        row += [""] * (width - len(row))
    return Table(header, rows, lines)


def looks_like_header(row):
    """Whether a first row names its columns: it has name_a, name_b, or only words such as id, first name, country."""
    cells = [c.strip().lower() for c in row]
    return (any(_NAME_A.fullmatch(c) for c in cells) and any(_NAME_B.fullmatch(c) for c in cells)
            or sum(bool(_HEADER_WORD.fullmatch(c)) for c in cells) * 2 >= max(2, len(cells)))


def _find(header, wanted, option):
    """Index of a column given by its name or its number from 1 on."""
    if header and wanted in header:
        return header.index(wanted)
    if wanted.isdecimal() and int(wanted) >= 1:
        return int(wanted) - 1
    raise ValueError(f"no column {wanted!r} for {option}; available: {', '.join(header or ['1, 2, 3 ... (the file has no header)'])}")


def name_columns(table, column_a=None, column_b=None):
    """(first, second, certain): the indexes of the two columns with names, by their titles or as chosen."""
    header, width = table.header, len(table.header or (table.rows or [[]])[0])
    low = [h.lower() for h in header or ()]
    a = _find(header, column_a, "--column-a") if column_a else next((i for i, h in enumerate(low) if _NAME_A.fullmatch(h)), None)
    b = _find(header, column_b, "--column-b") if column_b else next((i for i, h in enumerate(low) if _NAME_B.fullmatch(h)), None)
    if a is None and b is None and not header:
        a, b = 0, 1
    if a is None or b is None:
        raise ValueError(f"no columns name_a and name_b; choose them with --column-a and --column-b ({', '.join(header or ['1', '2'])})")
    if max(a, b) >= width:
        raise ValueError("two columns with names are needed")
    return a, b, bool(header)


def check_names(table, *columns):
    """ValueError when a name runs on into the next rows, because the quotation mark at its end is missing."""
    for row, line in zip(table.rows, table.lines):
        for i in columns:
            if "\n" in row[i] and re.search("[,;\t]", row[i]):
                raise ValueError(f"line {line}: a name runs over several lines and cells; is a quotation mark missing?")


def safe_cell(value):
    """A cell that no spreadsheet program takes for a formula."""
    return "'" + value if isinstance(value, str) and _FORMULA.match(value) else value


def unused(titles, taken):
    """*titles* with a number where the file already has a column of that title: score_2."""
    out, taken = [], {t.lower() for t in taken}
    for title in titles:
        new, i = title, 2
        while new.lower() in taken:
            new, i = f"{title}_{i}", i + 1
        out.append(new)
    return out


def read_file(path, encoding=None):
    """Text of a file, or of standard input for "-"."""
    if path == "-":
        data = getattr(sys.stdin, "buffer", None)
        return decode(data.read(), encoding) if data else sys.stdin.read().lstrip("\ufeff")
    with open(path, "rb") as fh:
        return decode(fh.read(), encoding)
