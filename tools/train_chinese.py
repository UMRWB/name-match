"""Learns how Chinese characters are spelt in names (see tools/README.md).

    python tools/train_chinese.py pairs.tsv out.txt [--exclude names.txt] [--jobs 4]

Input: "Latin name <TAB> native name" lines; only names of 2 to 4 Han characters are used.  Viterbi training: every name is
split so that each character gets a run of letters, the runs are counted, and the counts give the next split.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from namematch.chinese import SpellingModel, align, canonical, pooled, readings_of           # noqa: E402
from namematch.scripts import SCRIPT                                       # noqa: E402
from namematch.transliterate import NON_LATIN, pinyin, translit_word   # noqa: E402

#: per round: probability of an unseen spelling, evidence per character and worst character a training name must have
SCHEDULE = [(0.2, -9, -9), (0.05, -2, -9), (0.02, 0, -9), (0.005, 1, -4), (0.001, 2, -3), (3e-4, 2.5, -2), (3e-4, 2.5, -2)]
FOREIGN_SCHEDULE = [(0.2, -9, -9), (0.05, -1.2, -9), (0.02, -0.5, -9), (0.005, 0, -9), (0.002, 0.3, -9), (0.001, 0.5, -9), (0.001, 0.5, -9)]


def rows(lines):
    for latin, native in lines:
        native = canonical(re.sub(r"\s", "", native))
        if 2 <= len(native) <= 5 and all(SCRIPT[c] == "Han" for c in native):
            tokens = [NON_LATIN.sub("", translit_word(w)) for w in re.split(r"[\s\-,.]+", latin.lower())]
            tokens = tuple(t for t in tokens if t)
            if 1 <= len(tokens) <= 5:
                yield native, tokens


def split(job):
    chunk, model, keep, worst = job
    model = SpellingModel(*model, tolerant=False)
    counts, used = defaultdict(Counter), 0
    for native, tokens in chunk:
        best = align(model, native, tokens)
        if best is None:
            continue
        value, gains, parts, skipped, _ = best
        if sum(gains) < keep * len(native) or min(gains) < worst or skipped and keep < 1:
            if keep >= 1 and gains[0] > 3 and (len(tokens) == 2 or skipped):      # Sandy Lam = 林憶蓮: only the surname can be learnt
                counts[native[0]][parts[0]] += 1
            continue
        used += 1
        for c, part in zip(native, parts):
            if len(part) > 1 or part in "aeiou":
                counts[c][part] += 1
    return dict(counts), used


def foreign_pairs(lines):
    """Counter of (native word, Latin word) of Western names, paired by position."""
    out = Counter()
    for latin, native in lines:
        b = [w for w in re.split(r"[·‧・•．∙.\s]+", canonical(native)) if w]
        if not all(SCRIPT[c] == "Han" for w in b for c in w) or len(b) == 1 and len(b[0]) < 3:
            continue
        head, comma, tail = latin.lower().partition(",")
        a = [NON_LATIN.sub("", translit_word(w)) for w in (tail + " " + head if comma else head).split()]
        a = [w for w in a if w]
        if len(a) == len(b):
            out.update((y, x) for x, y in zip(a, b) if len(x) > 1 and len(y) > 1)
    return out


def split_words(job):
    chunk, model, keep, worst = job
    model, counts, used = SpellingModel(*model, tolerant=False), defaultdict(Counter), 0
    for (native, latin), n in chunk:
        best = model.word(native, latin)
        if best is None or sum(best[0]) < keep * len(native) or min(best[0]) < worst:
            continue
        used += 1
        for c, part in zip(native, best[1]):
            counts[c][part] += min(n, 5)
    return dict(counts), used


def learn(items, function, schedule, start, letters, jobs):
    """Rounds of splitting and counting; returns {character: Counter of spellings}."""
    counts, chunks = pooled(start), Counter()
    for v in start.values():
        chunks.update(v)
    with ProcessPoolExecutor(jobs) as pool:
        for r, (floor, keep, worst) in enumerate(schedule):
            new, used = defaultdict(Counter), 0
            for c, u in pool.map(function, [(items[i::jobs * 4], (counts, letters, chunks, floor), keep, worst)
                                            for i in range(jobs * 4)]):
                used += u
                for k, v in c.items():
                    new[k].update(v)
            new = prune(new) if r >= 3 else new
            counts, chunks = pooled(new), Counter()
            for v in new.values():
                chunks.update(v)
            print(f"round {r + 1}: {used} of {len(items)} names used, {len(new)} characters", file=sys.stderr)
    return new


def frequencies(texts):
    letters = Counter("".join(texts))
    return {c: n / sum(letters.values()) for c, n in letters.items()}


def prune(counts):
    """Drop spellings seen once for a character unless a character with the same reading is spelt that way, too."""
    support = defaultdict(Counter)
    for c, v in counts.items():
        for k in readings_of(c):
            support[k].update(dict.fromkeys(v, 1))
    out = {}
    for c, v in counts.items():
        total = sum(v.values())
        keep = {t: n for t, n in v.items() if n >= max(2, 0.004 * total) or any(support[k][t] > 1 for k in readings_of(c))}
        if keep:
            out[c] = Counter(keep)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pairs")
    p.add_argument("output")
    p.add_argument("--exclude", help="file with Latin names that must not be used (evaluation data)")
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    skip = {line.strip().lower() for line in open(args.exclude, encoding="utf-8")} if args.exclude else set()
    lines = [line.rstrip("\n").split("\t")[:2] for line in open(args.pairs, encoding="utf-8")]
    lines = [x for x in lines if len(x) == 2 and x[0].strip().lower() not in skip]
    # First guess: every character is spelt in Pinyin.
    data = sorted(set(rows(lines)))
    letters = frequencies([x for _, t in data for x in t])
    start = {c: Counter({pinyin(c): 1}) for native, _ in data for c in native if pinyin(c)}
    native = learn(data, split, SCHEDULE, start, letters, args.jobs)
    words = sorted(foreign_pairs(lines).items())
    foreign_letters = frequencies([x for (_, x), _ in words])
    start = {c: Counter({pinyin(c): 1}) for (w, _), _ in words for c in w if pinyin(c)}
    foreign = learn(words, split_words, FOREIGN_SCHEDULE, start, foreign_letters, args.jobs)
    with open(args.output, "w", encoding="utf-8") as fh:
        for name, table, freq in (("zh", native, letters), ("western", foreign, foreign_letters)):
            fh.write(f"@{name} characters\n")
            for c, v in sorted(table.items()):
                fh.write(f"{c} " + ",".join(t or "_" if n == 1 else f"{t or '_'}:{n}" for t, n in v.most_common(40)) + "\n")
            fh.write(f"@{name} letters\n")
            for c, x in sorted(freq.items()):
                fh.write(f"{c} {x:.5f}\n")


if __name__ == "__main__":
    main()
