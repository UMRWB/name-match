"""Learns the spelling models of namematch/spelling.py (see tools/README.md).

    python tools/train_spelling.py kind names.tsv out.txt [--pairs 20000] [--per-language 60000]

Input: lines of "language <TAB> Latin name <TAB> native name"; names used in an evaluation must be left out.

1. Words are paired by position and an expectation-maximisation loop learns P(letters | native unit).
2. With that model words are paired again in any order, also where one name has more words, and the model is trained again.
3. Word pairs that occur often enough become a dictionary, unless the letter model finds the same spelling by itself.
"""
import argparse
import random
import re
import sys
import zlib
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from namematch import spelling                                              # noqa: E402
from namematch.transliterate import pinyin_syllables                         # noqa: E402
from train_transliteration import best_fit, expectation, prune               # noqa: E402

_NUMBER = re.compile(r"\d+|[ivx]{2,}|x|v")


def word_lists(kind, latin, native):
    a = [w for w in map(spelling.latin, spelling.split(latin)) if w and not _NUMBER.fullmatch(w)]
    b = [spelling.clean(kind, w) for w in spelling.split(native) if spelling.kind_of(w) == kind and not _NUMBER.search(w[:1])
         and not (kind == "latn" and _NUMBER.fullmatch(w))]
    if kind == "hang" and len(b) == 1 and len(a) > 1 and len(spelling.korean_parts(b[0])) == 2:
        b = [spelling.clean(kind, w) for w in spelling.korean_parts(b[0])]        # 김연철 = Kim Yeon-cheol = Yeon-cheol Kim
        whole = [w for w in map(spelling.latin, latin.replace("-", "").split()) if w]
        a = whole if len(whole) == 2 else [a[0], "".join(a[1:])]
    if kind in spelling.JOINED:
        a, b = ["".join(a)], ["".join(b)]
    return a, b


def pinyin_parts(word, count):
    """Ways to cut a word into *count* Pinyin syllables."""
    if count == 1:
        return [(word,)] if word in pinyin_syllables() else []
    return [(word[:i],) + rest for i in range(1, min(6, len(word) - 1) + 1) if word[:i] in pinyin_syllables()
            for rest in pinyin_parts(word[i:], count - 1)]


def sino_vietnamese(names):
    """Chinese names in Vietnamese are read syllable by syllable (Lưu Kiếm Phong = Liu Jianfeng), not spelled by sound."""
    out = Counter()
    for a, b in names:
        if len(a) == 2 <= len(b) <= 4:
            for i in range(1, len(b)):
                parts = [x + y for x in pinyin_parts(a[0], i) for y in pinyin_parts(a[1], len(b) - i)]
                if len(parts) == 1:
                    out.update(zip(b, parts[0]))
    return out


def usable(kind, x, y):
    return 1 < len(x) <= 30 and 1 <= len(spelling.units(kind, y)) <= 34 and len(x) <= 4 * len(spelling.units(kind, y))


def paired(kind, names, table=None):
    """Counter of (native word, Latin word); by position without a table, else each word with its best partner."""
    out = Counter()
    for a, b in names:
        if table is None:
            if len(a) == len(b):
                out.update((y, x) for x, y in zip(a, b) if usable(kind, x, y))
            continue
        fits = []
        for i, x in enumerate(a[:6]):
            for j, y in enumerate(b[:6]):
                if usable(kind, x, y):
                    fits.append((best_fit(table, spelling.units(kind, y), x) + (0.3 if len(a) == len(b) and i == j else 0), i, j))
        used_a, used_b = set(), set()
        for fit, i, j in sorted(fits, reverse=True):
            if fit > -2.5 and i not in used_a and j not in used_b:
                used_a.add(i)
                used_b.add(j)
                out[b[j], a[i]] += 1
        rest_a, rest_b = [i for i in range(len(a)) if i not in used_a], [j for j in range(len(b)) if j not in used_b]
        if len(a) == len(b) and len(rest_a) == len(rest_b) == 1 and len(a) > 1 and len(a[rest_a[0]]) > 1:
            out[b[rest_b[0]], a[rest_a[0]]] += 1            # an exonym: Jan = John next to a fitting surname
    return out


def train(kind, pairs, limit, rounds, seed):
    keys = [p for p in pairs if usable(kind, p[1], p[0])]
    random.Random(seed).shuffle(keys)
    keys.sort(key=lambda p: -min(pairs[p], 3))
    items = [((spelling.units(kind, y), x), min(pairs[y, x], 5)) for y, x in keys[:limit]]
    table = None
    for r in range(rounds):
        counts, dropped = expectation((items, table, 0.02 if r >= 2 else 0))
        table = {}
        for unit, v in counts.items():
            total = sum(v.values())
            if "+" in unit and total < 15:
                continue
            table[unit] = {t: c / total for t, c in v.items() if c / total > 1e-4 and c > 0.3}
    print(f"{kind}: {len(table)} units, {dropped} of {len(items)} word pairs dropped", file=sys.stderr)
    return table


def dictionary(kind, pairs, table, minimum):
    """{native word: [(Latin spelling, count)]} where it says more than the letter model."""
    spellings = defaultdict(Counter)
    for (y, x), c in pairs.items():
        spellings[y][x] += c
    out = {}
    for y, c in spellings.items():
        total = sum(c.values())
        keep = [(x, n) for x, n in c.most_common(6) if n >= minimum and n >= 0.03 * total]
        if keep and (len(keep) > 1 or best_fit(table, spelling.units(kind, y), keep[0][0]) < -0.6 or keep[0][1] >= 25):
            out[y] = keep
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", help=", ".join(sorted(set(spelling.KINDS.values()))))
    p.add_argument("names")
    p.add_argument("output")
    p.add_argument("--pairs", type=int, default=20_000, help="word pairs used by the letter model")
    p.add_argument("--per-language", type=int, default=60_000, help="names of one language used at most")
    p.add_argument("--minimum", type=int, default=3, help="occurrences needed for the dictionary")
    args = p.parse_args()
    kind, names, seen, vietnamese = args.kind, [], Counter(), []
    lines = [line.rstrip("\n").split("\t") for line in open(args.names, encoding="utf-8")]
    lines.sort(key=lambda x: zlib.crc32("\t".join(x).encode()))
    for language, latin, native in lines:
        seen[language] += 1
        if seen[language] <= args.per_language:
            names.append(word_lists(kind, latin, native))
            if language == "vi" and kind == "latn":
                vietnamese.append(names[-1])
    table = train(kind, paired(kind, names[:60_000]), args.pairs // 2, 4, 1)
    pairs = paired(kind, names, table)
    table = prune(train(kind, pairs, args.pairs, 6, 2))
    if kind == "latn":
        pairs.update({p: 2 * n for p, n in sino_vietnamese(vietnamese).items() if p[0] != p[1]})
    words = {} if kind in spelling.JOINED else dictionary(kind, pairs, table, args.minimum)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(f"@{kind} words\n")
        for y, c in sorted(words.items()):
            fh.write(f"{y} " + ",".join(f"{x}:{n}" for x, n in c) + "\n")
        fh.write(f"@{kind} model\n")
        for u, probs in sorted(table.items()):
            fh.write(f"{u} " + ",".join(f"{t or '_'}:{max(1, round(1000 * q))}" for t, q in probs.items()) + "\n")
    print(f"{kind}: {len(names)} names, {len(pairs)} word pairs, {len(words)} dictionary words", file=sys.stderr)


if __name__ == "__main__":
    main()
