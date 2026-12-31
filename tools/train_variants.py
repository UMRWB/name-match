"""Learns which spellings of Latin names are variants of one name (see tools/README.md).

    python tools/train_variants.py words pairs.tsv surnames.txt given_names.txt namematch/data/variants.json.gz
    python tools/train_variants.py names labelled_pairs.json namematch/data/variants.json.gz

words: lines of `surname or given <TAB> name <TAB> name <TAB> 1 or 0 <TAB> weight <TAB> 1 for a known variant`, and frequent names, the most
frequent first.  names: a JSON list of [name, name, 1 or 0, weight], with names that were not in the first list.
"""
import argparse
import gzip
import json
import math
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from boosting import fit                                                   # noqa: E402
from namematch import NameMatcher, variants                               # noqa: E402

FOLDS = 4


def write(path, data):
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    Path(path).write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    print(f"{path}: {Path(path).stat().st_size} bytes")


def weigh_changes(rows, rounds=4, rate=0.15, seed=1):
    """Logistic regression on the changes: ({change: weight}, bias). rows: [(changes, label, weight)]"""
    weights, seen, bias, rng, order = defaultdict(float), defaultdict(lambda: 0.01), 0.0, random.Random(seed), list(range(len(rows)))
    for _ in range(rounds):
        rng.shuffle(order)
        for k in order:
            found, label, weight = rows[k]
            z = bias + sum(weights[c] for c in found)
            g = (1 / (1 + math.exp(-max(min(z, 30), -30))) - label) * weight
            bias -= 0.02 * g
            for c in found:
                seen[c] += g * g
                weights[c] -= rate * g / math.sqrt(seen[c])
    return dict(weights), bias


def _fold(args):
    return weigh_changes(*args)


def train_words(args):
    data = [line.rstrip("\n").split("\t") for line in open(args.pairs, encoding="utf-8")]
    data = [(kind == "given", *sorted((a, b)), int(y), float(w), int(k)) for kind, a, b, y, w, k in data]
    lists = [" ".join(open(f, encoding="utf-8").read().split()[:n]) for f, n in ((args.surnames, 40000), (args.given, 12000))]
    found = [variants.changes(a, b, given) for given, a, b, *_ in data]
    count = Counter(c for f in found for c in f)
    rows = [([c for c in f if count[c] >= 4], d[3], d[4]) for f, d in zip(found, data)]
    fold = [sum(map(ord, d[1])) % FOLDS for d in data]
    with ProcessPoolExecutor(FOLDS) as pool:                     # the trees must see weights that were learned without the pair
        parts = list(pool.map(_fold, [([r for r, f in zip(rows, fold) if f != k],) for k in range(FOLDS)]))
    weights, bias = weigh_changes(rows)
    out = {"weights": {c: round(w, 3) for c, w in weights.items() if abs(w) > 0.02}, "bias": round(bias, 3), "surnames": lists[0], "given": lists[1],
           "known": " ".join(sorted({f"{d[1]}={d[2]}" for d in data if d[5] and d[3] and len(d[1]) > 2 < len(d[2])})), "words": [0.0, []]}
    if Path(args.output).exists():
        out["names"] = json.loads(gzip.decompress(Path(args.output).read_bytes())).get("names")
    write(args.output, out)
    x = [variants.word_features(d[1], d[2], d[0], parts[f][1] + sum(parts[f][0].get(c, 0.0) for c in r[0])) for d, r, f in zip(data, rows, fold)]
    out["words"] = fit(x, [r[1] for r in rows], rounds=250, weights=[r[2] for r in rows], leaves=12, feature_share=0.5, progress=print)
    write(args.output, out)


def vectors(pairs):
    m, out = NameMatcher(use_variant_model=False), []
    for a, b, label, *weight in pairs:
        r = m.match(a, b)
        values = None if r.organisation or r.best.exact else m.variant_features(r)
        if values and not (label and values[variants.WORST] < variants.UNRELATED and r.score < 0.85):      # not a maiden or stage name
            out.append((values, int(label), weight[0] if weight else 1))
    return out


def train_names(args):
    pairs = json.load(open(args.pairs, encoding="utf-8"))
    with ProcessPoolExecutor(4) as pool:
        rows = [r for part in pool.map(vectors, [pairs[i:i + 250] for i in range(0, len(pairs), 250)]) for r in part]
    print(len(rows), "of", len(pairs), "pairs have words that differ")
    data = json.loads(gzip.decompress(Path(args.output).read_bytes()))
    data["names"] = fit([r[0] for r in rows], [r[1] for r in rows], rounds=250, weights=[r[2] for r in rows], progress=print)
    write(args.output, data)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(required=True)
    q = sub.add_parser("words")
    for name in ("pairs", "surnames", "given", "output"):
        q.add_argument(name)
    q.set_defaults(run=train_words)
    q = sub.add_parser("names")
    for name in ("pairs", "output"):
        q.add_argument(name)
    q.set_defaults(run=train_names)
    args = p.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
