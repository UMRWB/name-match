"""Fits the weighing of the evidence for names in any pair of scripts (see tools/README.md).

    python tools/fit_evidence.py pairs.json out.json.gz [--jobs 4]

Input: a JSON list of [name, name, 1 or 0] or [name, name, 1 or 0, weight].  These names must not have been used by train_spelling.py, or the dictionary
evidence looks better than it is.  Hard negatives (same surname, same given name, one word exchanged for that of someone
else) and unrelated strangers are both needed.  Among the strangers, those that an earlier version found alike teach most:
compare some hundred thousand random pairs, keep the ones above 0.5 and give them a weight of 5.
"""
import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from boosting import fit                                                   # noqa: E402
from namematch import NameMatcher, evidence                               # noqa: E402


LEFT, REST, ALIKE, RULES = (evidence.FEATURES.index(f) for f in ("left a", "rest value", "rest alike", "rules"))


#: added to the log-odds: the pairs hold more different people than a comparison meets after a search
SHIFT = 0.3


def unrelated_words(values):
    """Both names have a word that nothing in the other explains.

    Knowledge bases call Anna Frolina and Anna Bulygina one person after a marriage.  Such pairs would teach that a shared
    first name is enough, so they are left out when they are labelled the same.
    """
    return values[LEFT] >= 1 and values[REST] < 0 and values[ALIKE] < 0.75 and values[RULES] < 0.85


def vectors(pairs):
    m, out = NameMatcher(use_evidence_model=False), []
    for a, b, label, *weight in pairs:
        r = m.match(a, b)
        if r.organisation or r.best.exact or not r.best.variant_a:
            continue
        e = evidence.evidence(r.a, r.b)
        if e:
            values = evidence.features(e, r.best, r.a, r.b, r.score)
            if not (label and unrelated_words(values)):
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
    start, trees = fit([r[0] for r in rows], [r[1] for r in rows], weights=[r[2] for r in rows], progress=print)
    data = json.dumps({"features": evidence.FEATURES, "start": start + SHIFT, "trees": trees}, separators=(",", ":"))
    Path(args.output).write_bytes(gzip.compress(data.encode(), 9, mtime=0))
    print(f"{len(rows)} pairs, {len(data)} bytes")


if __name__ == "__main__":
    main()
