"""Gradient-boosted decision trees for yes/no questions, in plain Python.

Every round draws a part of the rows and of the features, and grows one small tree leaf by leaf on histograms.
"""
import math
import random
from bisect import bisect_left

BINS = 48


def _edges(values):
    """Thresholds that split *values* into at most BINS groups of similar size."""
    ordered = sorted(values)
    distinct = sorted(set(ordered))
    if len(distinct) <= BINS:
        return [(a + b) / 2 for a, b in zip(distinct, distinct[1:])]
    return sorted({ordered[len(ordered) * k // BINS] for k in range(1, BINS)})


def _best_split(columns, rows, features, g, h, ridge, smallest):
    """(gain, feature, bin) of the best split of *rows*, or None."""
    total_g, total_h = sum(g[i] for i in rows), sum(h[i] for i in rows)
    parent, best = total_g ** 2 / (total_h + ridge), None
    for f in features:
        column, sg, sh, sn = columns[f], [0.0] * BINS, [0.0] * BINS, [0] * BINS
        for i in rows:
            b = column[i]
            sg[b] += g[i]
            sh[b] += h[i]
            sn[b] += 1
        left_g = left_h = left_n = 0
        for b in range(BINS - 1):
            left_g += sg[b]
            left_h += sh[b]
            left_n += sn[b]
            if left_n < smallest or not sn[b]:
                continue
            if len(rows) - left_n < smallest:
                break
            gain = left_g ** 2 / (left_h + ridge) + (total_g - left_g) ** 2 / (total_h - left_h + ridge) - parent
            if gain > 1e-6 and (best is None or gain > best[0]):
                best = gain, f, b
    return best


def fit(x, y, rounds=400, rate=0.06, leaves=8, smallest=20, ridge=5.0, row_share=0.5, feature_share=0.3, seed=0, progress=None,
        weights=None):
    """(start, trees): the log-odds are *start* plus the sum of all trees; a node is [feature, threshold, left, right]."""
    rng, n, width = random.Random(seed), len(x), len(x[0])
    edges = [_edges([row[f] for row in x]) for f in range(width)]
    columns = [bytes(bisect_left(edges[f], row[f]) for row in x) for f in range(width)]
    weights = weights or [1] * n
    total = sum(weights)
    mean = sum(w * t for w, t in zip(weights, y)) / total
    start = math.log(mean / (1 - mean))
    odds, trees, exp = [start] * n, [], math.exp
    for r in range(rounds):
        p = [1 / (1 + exp(-o)) for o in odds]
        g = [w * (t - q) for w, t, q in zip(weights, y, p)]
        h = [w * q * (1 - q) for w, q in zip(weights, p)]
        features = rng.sample(range(width), max(1, round(width * feature_share)))
        root = [None, rng.sample(range(n), max(1, round(n * row_share)))]              # [split, rows] while growing
        open_leaves = [(root, _best_split(columns, root[1], features, g, h, ridge, smallest))]
        for _ in range(leaves - 1):
            k = max(range(len(open_leaves)), key=lambda j: open_leaves[j][1][0] if open_leaves[j][1] else 0)
            node, split = open_leaves[k]
            if not split:
                break
            _, f, b = split
            column = columns[f]
            sides = [None, [i for i in node[1] if column[i] <= b]], [None, [i for i in node[1] if column[i] > b]]
            node[0] = (f, b, *sides)
            open_leaves[k:k + 1] = [(s, _best_split(columns, s[1], features, g, h, ridge, smallest)) for s in sides]

        def finish(node, rows):
            """The finished node; adds its values to the odds of all rows, drawn or not."""
            if node[0] is None:
                value = round(rate * sum(g[i] for i in node[1]) / (sum(h[i] for i in node[1]) + ridge), 4)
                for i in rows:
                    odds[i] += value
                return value
            f, b, left, right = node[0]
            column = columns[f]
            return [f, round(edges[f][b], 4), finish(left, [i for i in rows if column[i] <= b]),
                    finish(right, [i for i in rows if column[i] > b])]

        trees.append(finish(root, range(n)))
        if progress and (r + 1) % 50 == 0:
            progress(f"round {r + 1}: mean loss {-sum(w * math.log(q if t else 1 - q) for w, t, q in zip(weights, y, p)) / total:.4f}")
    return round(start, 4), trees
