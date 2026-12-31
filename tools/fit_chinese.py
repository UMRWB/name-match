"""Fits the weighing of the evidence for Chinese names (see tools/README.md).

    python tools/fit_chinese.py pairs.json out.json.gz [--random 150000] [--jobs 4]

Input: a JSON list of [Latin name, Chinese name, 1 or 0].  These names must not have been used by train_chinese.py, or the
dictionary evidence looks better than it is.  Random pairs of different people are added, because a search compares a name
with thousands of unrelated ones; those linked by the surname alone are left out, since the matcher caps them anyway.
"""
import argparse
import gzip
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from boosting import fit                                                   # noqa: E402
from namematch import NameMatcher, chinese                                 # noqa: E402


def unrelated(pairs, count):
    """Random pairs of different people, two thirds of them with a Chinese name of the short kind."""
    rng, same, out = random.Random(0), [p for p in pairs if p[2]], []
    words = {p[0]: set(p[0].lower().replace("-", " ").replace(",", " ").split()) for p in same}
    short = [p for p in same if "·" not in p[1] and len(p[1]) <= 4]
    dotted = [p for p in same if "·" in p[1]]
    while len(out) < count and short and dotted:
        native, other = rng.choice(short if rng.random() < 2 / 3 else dotted), rng.choice(same)
        a, b = words[native[0]], words[other[0]]
        if not a <= b and not b <= a:
            out.append((other[0], native[1], None))
    return out


def vectors(pairs):
    m, out = NameMatcher(use_chinese_model=False), []
    for latin, native, label, *_ in pairs:
        r = m.match(latin, native)
        if chinese.is_chinese(r.b.norm) and r.a.norm.primary == "Latin" and r.best.variant_a and not r.best.exact:
            e = chinese.evidence(r.b, r.a)
            if e and not (label is None and chinese.surname_only(e, r.best)):
                out.append((chinese.features(e, r.best), int(label or 0)))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pairs")
    p.add_argument("output")
    p.add_argument("--random", type=int, default=150_000, help="number of random unrelated pairs to add")
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    pairs = json.load(open(args.pairs, encoding="utf-8"))
    pairs += unrelated(pairs, args.random)
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = [r for part in pool.map(vectors, [pairs[i:i + 250] for i in range(0, len(pairs), 250)]) for r in part]
    start, trees = fit([r[0] for r in rows], [r[1] for r in rows], progress=print)
    data = json.dumps({"features": chinese.FEATURES, "start": start, "trees": trees}, separators=(",", ":"))
    Path(args.output).write_bytes(gzip.compress(data.encode(), 9, mtime=0))
    print(f"{len(rows)} pairs, {len(data)} bytes")


if __name__ == "__main__":
    main()
