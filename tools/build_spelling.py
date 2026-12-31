"""Puts the models of train_spelling.py and the frequencies of Latin words together (see tools/README.md).

    python tools/build_spelling.py latin_names.txt namematch/data/spelling.txt.gz model.txt [model.txt ...]
"""
import gzip
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from namematch import spelling                                              # noqa: E402


def main():
    names, output, *models = sys.argv[1:]
    words = Counter(w for line in open(names, encoding="utf-8") for w in map(spelling.latin, spelling.split(line)) if len(w) > 1)
    total, letters = sum(words.values()), Counter()
    for w, n in words.items():
        for c in w:
            letters[c] += min(n, 20)
    size = sum(letters.values())
    groups = defaultdict(list)
    for w, n in words.items():
        n = n * 1e6 / total
        if n >= 5:
            n = round(n) if n < 10 else round(n, -1) if n < 100 else round(n, -2) if n < 1000 else round(n, -3)
            groups[int(n)].append(w)
    text = ["@letters"] + [f"{c} {round(-1000 * math.log(n / size))}" for c, n in sorted(letters.items()) if c.isascii()]
    text += ["@common"] + [f"{n} " + ",".join(sorted(ws)) for n, ws in sorted(groups.items())]
    text += [Path(m).read_text(encoding="utf-8").rstrip("\n") for m in models]
    data = gzip.compress("\n".join(text).encode(), 9, mtime=0)
    Path(output).write_bytes(data)
    print(f"{sum(map(len, groups.values()))} frequent words, {len(models)} models, {len(data)} bytes")


if __name__ == "__main__":
    main()
