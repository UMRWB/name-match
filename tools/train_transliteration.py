"""Learns transliteration models and dictionaries from aligned name pairs (see tools/README.md).

    python tools/train_transliteration.py arab pairs.tsv out.txt [--exclude names.txt] [--jobs 4]

Input: "Latin name <TAB> native name" lines.  The output is the text format of namematch/data/foreign.txt.gz.

Words are paired by position.  An expectation-maximisation loop learns P(letters | native unit), where one or two native
units produce up to four letters.  Pairs that the model finds implausible (translations, wrong labels) are dropped after
the second round.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from namematch.foreign import MAX_LETTERS, units_of                       # noqa: E402
from namematch.normalize import fold_text                                  # noqa: E402
from namematch.scripts import MAJOR                                        # noqa: E402
from namematch.transliterate import NON_LATIN, translit_word               # noqa: E402

FLOOR = 1e-6


def words(name):
    name = re.sub("[’‘`´'ʿʾ]", "", fold_text(name.lower()))
    head, comma, tail = name.partition(",")
    if comma:
        name = tail + " " + head
    return "".join(c if MAJOR[c] in "LMN" else " " for c in name).split()


def token_pairs(kind, lines):
    """Counter of (native word, Latin word), paired by position."""
    pairs = Counter()
    for latin, native in lines:
        a, b = [NON_LATIN.sub("", translit_word(w)) for w in words(latin)], words(native)
        if kind == "arab":                      # "al Khatib" is one word in Arabic
            a = _join_articles(a)
        if len(a) != len(b):
            continue
        for x, y in zip(a, b):
            if len(x) > 1 and len(units_of(kind, y)) > 1:
                pairs[y, x] += 1
    return pairs


def rearranged_pairs(kind, lines, table, jobs):
    """Word pairs again, now with the best word order under a first model.

    Hungarian, Japanese, Korean and Chinese names are often surname-first in the native script only, and Hangul or Han
    names may have no space at all (저우언라이 = Zhou Enlai).
    """
    with ProcessPoolExecutor(jobs) as pool:
        parts = pool.map(_rearrange, [(kind, lines[i::jobs * 4], table) for i in range(jobs * 4)])
        return sum(parts, Counter())


def _rearrange(job):
    kind, lines, table = job
    pairs = Counter()
    for latin, native in lines:
        a, b = [NON_LATIN.sub("", translit_word(w)) for w in words(latin)], words(native)
        if kind == "arab":
            a = _join_articles(a)
        options = [(a, b)] if len(a) == len(b) else []
        if 2 <= len(a) == len(b) <= 4:
            options += [(a, b[1:] + b[:1]), (a, b[-1:] + b[:-1])]
        if kind == "hang" and len(b) == 1 and 2 <= len(a) <= 3 and 2 <= len(b[0]) <= 5:
            for cut in (1, 2):
                if cut < len(b[0]):
                    x, y = b[0][:cut], b[0][cut:]
                    options += [([a[0], "".join(a[1:])], [x, y]), ([a[-1], "".join(a[:-1])], [x, y])]
        scored = []
        for x, y in options:
            if all(len(p) > 1 and units_of(kind, q) for p, q in zip(x, y)):
                fits = [best_fit(table, units_of(kind, q), p) for p, q in zip(x, y)]
                scored.append((sum(fits) / len(fits), [(q, p) for p, q in zip(x, y)]))
        if scored:
            pairs.update(max(scored, key=lambda s: s[0])[1])
    return pairs


def best_fit(table, us, x):
    """Mean log-probability per unit of the best alignment."""
    n, m = len(us), len(x)
    row = [0.0] + [-99.0] * m
    for u in us:
        probs, new = table.get(u, {}), [-99.0] * (m + 1)
        for j, value in enumerate(row):
            if value > -99:
                for k in range(min(MAX_LETTERS, m - j) + 1):
                    v = value + math.log(probs.get(x[j:j + k], 0) + 0.004 * 0.05 ** k)
                    if v > new[j + k]:
                        new[j + k] = v
        row = new
    return row[m] / n


def _join_articles(tokens):
    out = []
    for t in tokens:
        if out and out[-1] in ("al", "el", "ash", "as", "ad", "ar", "an", "at", "az"):
            out[-1] += t
        else:
            out.append(t)
    return out


def _spans(n, i):
    return (1, 2) if i + 2 <= n else (1,)


def expectation(job):
    """Expected counts of one chunk of pairs under the current table."""
    pairs, table, minimum = job
    counts, dropped = defaultdict(lambda: defaultdict(float)), 0
    for (us, x), weight in pairs:
        n, m = len(us), len(x)
        if m > MAX_LETTERS * n:
            continue

        def p(i, s, j, k):
            t = x[j:j + k]
            key = us[i] if s == 1 else us[i] + "+" + us[i + 1]
            if table is None:
                # First round: every split is possible, but near-diagonal ones are favoured.
                v = math.exp(-abs((i + s / 2) / n - (j + k / 2) / m) * 4) * (0.3 if k == 0 else 1.0 / 8 ** (k - 1))
                return v * (0.02 if s == 2 else 1)
            v = table.get(key, {}).get(t, FLOOR if s == 1 else 0.0)
            return v if s == 1 else v * v
        fwd = [[0.0] * (m + 1) for _ in range(n + 1)]
        fwd[0][0] = 1.0
        arcs = []
        for i in range(n):
            for j in range(m + 1):
                f = fwd[i][j]
                if not f:
                    continue
                for s in _spans(n, i):
                    for k in range(s - 1, min(MAX_LETTERS, m - j) + 1):
                        v = p(i, s, j, k)
                        if v:
                            fwd[i + s][j + k] += f * v
                            arcs.append((i, s, j, k, v))
        total = fwd[n][m]
        if total <= 0 or (minimum and total ** (1 / n) < minimum):
            dropped += 1
            continue
        back = [[0.0] * (m + 1) for _ in range(n + 1)]
        back[n][m] = 1.0
        for i, s, j, k, v in reversed(arcs):
            back[i][j] += v * back[i + s][j + k]
        for i, s, j, k, v in arcs:
            post = fwd[i][j] * v * back[i + s][j + k] / total
            if post > 1e-4:
                counts[us[i] if s == 1 else us[i] + "+" + us[i + 1]][x[j:j + k]] += post * weight
    return {k: dict(v) for k, v in counts.items()}, dropped


def train(kind, pairs, jobs, rounds=6):
    items = [((units_of(kind, y), x), min(c, 5)) for (y, x), c in pairs.items()]
    chunks = [items[i::jobs * 4] for i in range(jobs * 4)]
    table = None
    with ProcessPoolExecutor(jobs) as pool:
        for r in range(rounds):
            counts, dropped = defaultdict(Counter), 0
            for c, d in pool.map(expectation, [(c, table, 0.02 if r >= 2 else 0) for c in chunks]):
                dropped += d
                for k, v in c.items():
                    counts[k].update(v)
            table = {}
            for unit, v in counts.items():
                total = sum(v.values())
                if "+" in unit and total < 15:
                    continue
                table[unit] = {t: c / total for t, c in v.items() if c / total > 1e-4 and c > 0.5}
            print(f"round {r + 1}: {len(table)} units, {dropped} of {len(items)} pairs dropped", file=sys.stderr)
    return table


def prune(table):
    """Keep two-unit entries only where they say something the single units do not."""
    out = {}
    for unit, probs in table.items():
        probs = dict(sorted(probs.items(), key=lambda x: -x[1])[:14])
        if "+" in unit:
            a, b = unit.split("+")
            best, p = max(probs.items(), key=lambda x: x[1])
            split = max((table.get(a, {}).get(best[:i], 0) * table.get(b, {}).get(best[i:], 0) for i in range(len(best) + 1)))
            if p * p < 3 * split or p < 0.25:
                continue
        out[unit] = {t: p for t, p in probs.items() if p >= 0.002}
    return {u: p for u, p in out.items() if p}


def dictionary(pairs, table, kind, minimum=2):
    """Native word -> up to four spellings that occur at least *minimum* times."""
    spellings = defaultdict(Counter)
    for (y, x), c in pairs.items():
        spellings[y][x] += c
    out = {}
    for y, c in spellings.items():
        top = c.most_common(4)
        keep = [(x, n) for x, n in top if n >= minimum and n >= 0.08 * top[0][1]]
        if keep:
            out[y] = keep
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", help="arab, hebr, cyrl, han, kata or hang")
    p.add_argument("pairs")
    p.add_argument("output")
    p.add_argument("--exclude", help="file with Latin names that must not be used (evaluation data)")
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    skip = set()
    if args.exclude:
        skip = {line.strip().lower() for line in open(args.exclude, encoding="utf-8")}
    lines = [line.rstrip("\n").split("\t")[:2] for line in open(args.pairs, encoding="utf-8")]
    lines = [x for x in lines if len(x) == 2 and x[0].strip().lower() not in skip]
    pairs = token_pairs(args.kind, lines)
    print(f"{len(lines)} names, {len(pairs)} word pairs", file=sys.stderr)
    table = train(args.kind, pairs, args.jobs, rounds=4)
    pairs = rearranged_pairs(args.kind, lines, table, args.jobs)
    print(f"{len(pairs)} word pairs after rearranging", file=sys.stderr)
    table = prune(train(args.kind, pairs, args.jobs))
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(f"@{args.kind} words\n")
        for y, c in sorted(dictionary(pairs, table, args.kind).items()):
            fh.write(f"{y} " + ",".join(x if n == 1 else f"{x}:{n}" for x, n in c) + "\n")
        fh.write(f"@{args.kind} model\n")
        for u, probs in sorted(table.items()):
            fh.write(f"{u} " + ",".join(f"{t or '_'}:{max(1, round(1000 * q))}" for t, q in probs.items()) + "\n")


if __name__ == "__main__":
    main()
