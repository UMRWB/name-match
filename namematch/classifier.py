"""Meta-classifier: logistic regression over the lexical score, the embedding cosine and the rule flags."""
from __future__ import annotations

import json
import math

from .embedding import local_cosine

FEATURES = ("lexical score", "surname score", "given score", "embedding cosine (local)", "embedding cosine (endpoint)",
            "phonetic rule fired", "nickname rule fired", "initial rule fired", "dialect-fold fired", "alt reading used",
            "cross-script pair", "order swapped", "native-homophone cap", "single-token name", "min token sim")


def features(result, endpoint_cosine=None):
    """Feature vector of a match result, in the order of :data:`FEATURES`."""
    best = result.best
    cosine = local_cosine(result.a, result.b)
    va, vb = best.variant_a, best.variant_b
    parts = [p for p in (best.family, best.given) if p]

    def fired(prefix):
        return float(any(r.startswith(prefix) for r in result.rules))
    return [
        result.score, best.family.score if best.family else best.score, best.given.score if best.given else best.score,
        cosine, cosine if endpoint_cosine is None else endpoint_cosine,
        fired("phonetic"), fired("nickname"), fired("initial"), fired("dialect-fold"), fired("alt-reading"),
        float(va.primary != vb.primary), float(best.swapped), float(best.homophones),
        float(len(va.tokens) < 2 or len(vb.tokens) < 2),
        min([1.0] + [r[2].score for p in parts for r in p.similarities()])]


def _sigmoid(z):
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def _solve(matrix, vector):
    """Gaussian elimination with partial pivoting."""
    n = len(vector)
    rows = [row[:] + [v] for row, v in zip(matrix, vector)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(rows[r][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        for r in range(i + 1, n):
            factor = rows[r][i] / rows[i][i]
            if factor:
                rows[r] = [x - factor * y for x, y in zip(rows[r], rows[i])]
    out = [0.0] * n
    for i in reversed(range(n)):
        out[i] = (rows[i][n] - sum(rows[i][j] * out[j] for j in range(i + 1, n))) / rows[i][i]
    return out


class MetaClassifier:
    """L2-regularised logistic regression on standardised features."""

    def __init__(self, weights, bias, means, scales, threshold=0.5):
        self.weights, self.bias, self.means, self.scales, self.threshold = weights, bias, means, scales, threshold

    @classmethod
    def train(cls, rows, labels, l2=0.01, max_iterations=50):
        """Fit with Newton's method (exact optimum in a handful of steps)."""
        if not rows or len(set(map(bool, labels))) < 2:
            raise ValueError("training needs both matching and non-matching pairs")
        n, d = len(rows), len(rows[0])
        means = [sum(col) / n for col in zip(*rows)]
        scales = [math.sqrt(sum((v - m) ** 2 for v in col) / n) or 1.0 for col, m in zip(zip(*rows), means)]
        # The last column is the bias term, which is not regularised.
        data = [[(v - m) / s for v, m, s in zip(row, means, scales)] + [1.0] for row in rows]
        penalty = [l2] * d + [1e-9]
        beta = [0.0] * (d + 1)

        def loss(b):
            total = 0.0
            for x, y in zip(data, labels):
                z = sum(p * q for p, q in zip(b, x))
                total += max(z, 0) - z * bool(y) + math.log1p(math.exp(-abs(z)))
            return total / n + sum(p * v * v for p, v in zip(penalty, b)) / 2

        current = loss(beta)
        for _ in range(max_iterations):
            gradient = [p * v for p, v in zip(penalty, beta)]
            hessian = [[0.0] * (d + 1) for _ in range(d + 1)]
            for x, y in zip(data, labels):
                p = _sigmoid(sum(u * v for u, v in zip(beta, x)))
                error, curvature = (p - bool(y)) / n, p * (1 - p) / n
                for i, xi in enumerate(x):
                    gradient[i] += error * xi
                    if xi:
                        row, scaled = hessian[i], curvature * xi
                        for j in range(i, d + 1):
                            row[j] += scaled * x[j]
            for i in range(d + 1):
                for j in range(i):
                    hessian[i][j] = hessian[j][i]
                hessian[i][i] += penalty[i]
            step, size = _solve(hessian, gradient), 1.0
            while size > 1e-6:
                candidate = [b - size * s for b, s in zip(beta, step)]
                value = loss(candidate)
                if value <= current:
                    break
                size /= 2
            else:
                break
            improvement, beta, current = current - value, candidate, value
            if improvement < 1e-10:
                break
        return cls(beta[:-1], beta[-1], means, scales)

    def predict(self, row):
        """P(match) for one feature vector."""
        return _sigmoid(self.bias + sum(w * (v - m) / s for w, v, m, s in zip(self.weights, row, self.means, self.scales)))

    def predict_result(self, result, endpoint_cosine=None):
        return self.predict(features(result, endpoint_cosine))

    def ranked_weights(self):
        """(feature, standardised weight), most influential first."""
        return sorted(zip(FEATURES, self.weights), key=lambda x: -abs(x[1]))

    def save(self, path):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"features": FEATURES, **self.__dict__}, fh, indent=1)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if tuple(data.pop("features", ())) != FEATURES:
            raise ValueError(f"{path} was trained with a different feature set")
        return cls(**data)
