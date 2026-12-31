"""Trains the check for look-alikes in namematch/strangers.py on the closest strangers that searches find (see tools/README.md).

    python tools/fit_strangers.py find people.json names.txt hits.json              # several minutes for 2,400 people and 40,000 names
    python tools/fit_strangers.py fit pairs.json namematch/data/strangers_trees.json.gz

find    looks up people in a list of names of *other* people.  people.json: a list of [name, other spelling].  The six best hits in each of four
        parts of the list are written as [name, hit, 0, 1], and the true pairs as [name, other spelling, 1, 3].
fit     input: [name, name, 1 or 0, weight], the output of "find" together with ordinary labelled pairs, those of different people with a weight of 3.

The list must not contain anybody of people.json under any spelling: such hits are labelled wrongly, and teach that Joseph Stalin and
约瑟夫·斯大林 are strangers.
"""
import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from boosting import fit                                                   # noqa: E402
from namematch import NameMatcher, strangers                              # noqa: E402

PARTS = 4


def hits(job):
    people, names = job
    index = NameMatcher(use_stranger_model=False).index(names)
    return [(a, h.name, 0, 1) for a, _ in people for h in index.search(a, 6, min_score=0.5).hits]


def vectors(pairs):
    m, out = NameMatcher(use_stranger_model=False), []
    for a, b, label, weight in pairs:
        r = m.match(a, b)
        if r.score < strangers.GATE or r.best.exact:
            continue
        values = strangers.features(r.a, r.b, r.best, r.raw_score, r.score, r.best.arabic_odds, r.best.variant_odds)
        if values:
            out.append(([round(float(v), 4) for v in values], int(label), weight))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=("find", "fit"))
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    data = json.loads(args.files[0].read_text(encoding="utf-8"))
    with ProcessPoolExecutor(args.jobs) as pool:
        if args.step == "find":
            names = [n for n in args.files[1].read_text(encoding="utf-8").splitlines() if n.strip()]
            found = [h for part in pool.map(hits, [(data, names[k::PARTS]) for k in range(PARTS)]) for h in part]
            found += [(a, b, 1, 3) for a, b in data]
            args.files[2].write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
            print(f"{len(found)} pairs")
            return
        rows = [r for part in pool.map(vectors, [data[i:i + 250] for i in range(0, len(data), 250)]) for r in part]
    start, trees = fit([r[0] for r in rows], [r[1] for r in rows], rounds=400, rate=0.05, leaves=20, smallest=40, ridge=10.0,
                       weights=[r[2] for r in rows])
    text = json.dumps({"features": strangers.FEATURES, "start": start, "trees": trees}, separators=(",", ":"))
    args.files[1].write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    print(f"{len(rows)} pairs, {len(text)} bytes")


if __name__ == "__main__":
    main()
