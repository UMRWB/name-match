"""Fits the weighing of the evidence for Arabic names (see tools/README.md).

    python tools/fit_arabic.py pairs.json namematch/data/arabic_trees.json.gz [--jobs 4]

Input: a JSON list of [name, name, 1 or 0] or [name, name, 1 or 0, weight], names of other people than train_arabic.py learned from.
"""
import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from boosting import fit                                                   # noqa: E402
from namematch import NameMatcher, arabic                                 # noqa: E402
from namematch.matcher import _numbers                                    # noqa: E402

LEFT, CLASH = arabic.FEATURES.index("left short own"), arabic.FEATURES.index("clash letters")


def vectors(pairs):
    m, out = NameMatcher(use_arabic_model=False), []
    for a, b, label, *weight in pairs:
        r, found = m.match(a, b), arabic.pair(a, b)
        if not found or r.organisation or r.best.exact:
            continue
        values = arabic.features(*found, r.best.score, r.score, r.best.odds, _numbers(r.a, r.b))
        if label and values[LEFT] >= 1 and values[CLASH] < 0 and r.score < 0.85:
            continue                            # other words on both sides: a stage name or a wrong label, not a spelling
        out.append((values, int(label), weight[0] if weight else 1))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pairs")
    p.add_argument("output")
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    pairs = json.load(open(args.pairs, encoding="utf-8"))
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = [r for part in pool.map(vectors, [pairs[i:i + 250] for i in range(0, len(pairs), 250)]) for r in part]
    start, trees = fit([r[0] for r in rows], [r[1] for r in rows], rounds=300, weights=[r[2] for r in rows], progress=print)
    data = json.dumps({"features": arabic.FEATURES, "start": start, "trees": trees}, separators=(",", ":"))
    Path(args.output).write_bytes(gzip.compress(data.encode(), 9, mtime=0))
    print(f"{len(rows)} pairs, {len(data)} bytes")


if __name__ == "__main__":
    main()
