"""Learns which Arabic words the Latin spellings of Arabic names stand for (see tools/README.md).

    python tools/train_arabic.py names.tsv namematch/data/arabic.txt.gz [--jobs 4]

Input: lines of `name in Arabic letters <TAB> Latin name <TAB> weight`, one line for every Latin spelling of a person.
"""
import argparse
import gzip
import math
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from namematch import arabic, spelling                                      # noqa: E402

GOOD = 0.35                     # least evidence per letter that a spelling belongs to a word


def fit(native, word):
    return spelling.fit("arab", spelling.clean("arab", native), word)[0] / max(len(word), 3)


def pairs(lines):
    """Counter of (Arabic unit, Latin unit): the words of a name are paired by how well the letters fit."""
    out = Counter()
    for line in lines:
        native, latin, weight = line.rstrip("\n").split("\t")
        a, b = arabic.native_units(native.split()), arabic.latin_units(arabic.words_of(latin))
        if not a or not b or len(a) > 8 or len(b) > 8:
            continue
        found = sorted(((fit(x, y) + (0.2 if len(a) == len(b) and i == j else 0), i, j) for i, x in enumerate(a) for j, y in enumerate(b)
                        if len(y) > 1), reverse=True)
        used_a, used_b = set(), set()
        for value, i, j in found:
            if value >= GOOD and i not in used_a and j not in used_b:
                used_a.add(i)
                used_b.add(j)
                out[a[i], b[j]] += float(weight)
        if len(a) == len(b) and len(used_a) == len(a) - 1:       # one word is left on each side: an irregular spelling
            i, j = next(i for i in range(len(a)) if i not in used_a), next(j for j in range(len(b)) if j not in used_b)
            if len(b[j]) > 1 and fit(a[i], b[j]) > -0.3:
                out[a[i], b[j]] += 0.5 * float(weight)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("names")
    p.add_argument("output")
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    lines = open(args.names, encoding="utf-8").readlines()
    total = Counter()
    with ProcessPoolExecutor(args.jobs) as pool:
        for c in pool.map(pairs, [lines[i:i + 5000] for i in range(0, len(lines), 5000)]):
            for k, n in c.items():
                total[k] += n
    words = defaultdict(Counter)
    for (a, w), n in total.items():
        words[a][w] += n
    text = []
    for a, c in sorted(words.items(), key=lambda t: (-sum(t[1].values()), t[0])):
        size = sum(c.values())
        keep = [(w, n) for w, n in c.most_common(60) if n >= 0.002 * size and n >= 0.3]
        if size >= 1 and keep:
            text.append(f"{a} " + ",".join(f"{w}:{max(1, round(10 * n))}" for w, n in keep))
    data = gzip.compress("\n".join(text).encode(), 9, mtime=0)
    Path(args.output).write_bytes(data)
    print(f"{len(text)} Arabic words, {sum(t.count(':') for t in text)} spellings, {len(data)} bytes, from {len(lines)} names")


if __name__ == "__main__":
    main()
