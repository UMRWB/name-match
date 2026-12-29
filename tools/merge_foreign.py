"""Combines the outputs of train_transliteration.py with the existing dictionary into namematch/data/foreign.txt.gz.

    python tools/merge_foreign.py out1.txt out2.txt ...

Dictionary entries of the existing file are kept; models are replaced.
"""
import gzip
import math
import sys
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "namematch" / "data" / "foreign.txt.gz"
OLD = {"T": "han words", "M": "han model", "K": "kata words", "k": "kata model", "H": "hang words", "h": "hang model"}


def read(lines):
    sections, current = {}, None
    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("@"):
            name = line[1:]
            current = sections.setdefault(OLD.get(name, name), {})
        elif line:
            key, _, value = line.partition(" ")
            current[key] = value
    return sections


def spellings(value):
    out = Counter()
    for item in value.split(","):
        word, _, n = item.partition(":")
        out[word] += int(n or 1)
    return out


def main(paths):
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        merged = read(fh)
    letters = Counter()
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            for name, entries in read(fh).items():
                if name.endswith("model"):
                    merged[name] = entries
                    continue
                target = merged.setdefault(name, {})
                for key, value in entries.items():
                    new = spellings(value)
                    letters.update("".join(new))
                    old = spellings(target[key]) if key in target else Counter()
                    both = Counter({w: max(new[w], old[w]) for w in new | old}).most_common(5)
                    target[key] = ",".join(w if n == 1 else f"{w}:{n}" for w, n in both)
    total = sum(letters.values())
    merged["letters"] = {c: str(round(-1000 * math.log(n / total))) for c, n in sorted(letters.items())}
    text = "\n".join(f"@{name}\n" + "\n".join(f"{k} {v}" for k, v in sorted(entries.items()))
                     for name, entries in sorted(merged.items()))
    DATA.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    print({k: len(v) for k, v in merged.items()}, DATA.stat().st_size)


if __name__ == "__main__":
    main(sys.argv[1:])
