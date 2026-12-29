"""Evaluation on labelled pairs: metrics, threshold sweeps, calibration and confidence intervals."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import random
import re
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from typing import NamedTuple

from . import adjudication
from .classifier import MetaClassifier, features
from .endpoints import EndpointError
from .matcher import MATCH, NameMatcher
from .resources import samples


@dataclass(frozen=True)
class LabelledPair:
    """Two names and whether they belong to the same person."""
    a: str
    b: str
    label: int                  # 1 = same, 0 = different
    category: str = "imported"
    note: str = ""
    id: object = None
    entity_type: str = "person"


@dataclass
class ScoredPair:
    """A labelled pair with its score; the full match result is recomputed on demand."""
    pair: LabelledPair
    score: float
    matcher: NameMatcher = field(repr=False)

    @property
    def result(self):
        return self.matcher.match(self.pair.a, self.pair.b)


class Metrics(NamedTuple):
    """Counts and rates at one threshold."""
    threshold: float
    tp: int
    fp: float               # fractional in per-category rows, where the shared negatives are scaled
    fn: int
    tn: int
    precision: float
    recall: float
    f1: float


def _metrics(threshold, tp, fp, fn, tn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return Metrics(threshold, tp, fp, fn, tn, p, r, 2 * p * r / (p + r) if p + r else 0.0)


# ------------------------------------------------------------------ scoring

_worker = None


def _start_worker(config):
    global _worker
    _worker = NameMatcher(config)


def _work(pairs):
    return [_summary(_worker.match(a, b)) for a, b in pairs]


def _summary(r):
    return r.score, r.decision, r.surname_score, r.given_score, r.rules


def score_many(matcher, pairs, jobs=1):
    """Yield ``(score, decision, surname score, given score, rules)`` for each (a, b), using *jobs* processes."""
    pairs = list(pairs)
    jobs = jobs or os.cpu_count() or 1
    if jobs == 1 or len(pairs) < 200:
        for a, b in pairs:
            yield _summary(matcher.match(a, b))
        return
    size = max(50, min(1000, len(pairs) // (jobs * 4)))
    chunks = [pairs[i:i + size] for i in range(0, len(pairs), size)]
    with ProcessPoolExecutor(jobs, initializer=_start_worker, initargs=(matcher.config,)) as pool:
        for rows in pool.map(_work, chunks):
            yield from rows


class Evaluation:
    """Scores of a labelled set and everything that can be computed from them."""

    def __init__(self, matcher, pairs, jobs=1):
        self.matcher, self.jobs = matcher, jobs
        pairs = list(pairs)
        if not pairs:
            raise ValueError("the evaluation set is empty")
        scores = score_many(matcher, [(p.a, p.b) for p in pairs], jobs)
        self.rows = [ScoredPair(p, s[0], matcher) for p, s in zip(pairs, scores)]

    # ---- threshold metrics
    def at(self, threshold=None):
        """Metrics at a threshold (default: the configured one)."""
        t = self.matcher.config.threshold if threshold is None else threshold
        return threshold_metrics(self._scored(), t)

    def _scored(self):
        return [(r.score, r.pair.label) for r in self.rows]

    def sweep(self):
        return sweep(self._scored())

    def best_threshold(self):
        return best_threshold(self._scored())

    def ranking(self):
        return ranking(self._scored())

    def by_category(self, threshold=None):
        """Metrics per category.

        A purely positive category is scored against the shared negative pool (false positives scaled by its share of
        the positives); a purely negative one reports false positives and specificity.
        """
        t = self.matcher.config.threshold if threshold is None else threshold
        groups = {}
        for r in self.rows:
            groups.setdefault(r.pair.category, []).append((r.score, r.pair.label))
        positives = sum(r.pair.label for r in self.rows)
        false_positives = sum(r.score >= t and not r.pair.label for r in self.rows)
        out = []
        for category, rows in groups.items():
            m = threshold_metrics(rows, t)
            pos, neg = m.tp + m.fn, m.fp + m.tn
            row = {"category": category, "n": len(rows), "positives": pos, "negatives": neg,
                   "kind": "mixed" if pos and neg else "positive" if pos else "negative"}
            if pos and not neg:
                m = _metrics(t, m.tp, false_positives * len(rows) / positives, m.fn, 0)
            if pos:
                row.update(precision=m.precision, recall=m.recall, f1=m.f1)
            if neg:
                row.update(false_positives=m.fp, specificity=m.tn / neg)
            out.append(row)
        from .golden import NEGATIVE_CATEGORIES, POSITIVE_CATEGORIES
        order = {c: i for i, c in enumerate(POSITIVE_CATEGORIES + NEGATIVE_CATEGORIES)}
        out.sort(key=lambda c: (order.get(c["category"], len(order)), -c["n"]))
        return out

    def intervals(self, threshold=None):
        """Wilson 95% intervals for precision, recall and specificity."""
        m = self.at(threshold)
        return {"precision": wilson(m.tp, m.tp + m.fp), "recall": wilson(m.tp, m.tp + m.fn),
                "specificity": wilson(m.tn, m.tn + m.fp)}

    def bootstrap(self, threshold=None, resamples=300, seed=3):
        """Percentile bootstrap 95% intervals for F1, precision and recall at a fixed threshold."""
        t = self.matcher.config.threshold if threshold is None else threshold
        cells = [(r.pair.label, r.score >= t) for r in self.rows]
        rnd, stats = random.Random(seed), []
        for _ in range(resamples):
            sample = rnd.choices(cells, k=len(cells))
            stats.append(_metrics(t, sample.count((1, True)), sample.count((0, True)), sample.count((1, False)), 0))

        def interval(name):
            values = sorted(getattr(s, name) for s in stats)
            return values[int(0.025 * len(values))], values[min(len(values) - 1, int(0.975 * len(values)))]
        return {name: interval(name) for name in ("f1", "precision", "recall")}

    def errors(self, kind="fn", category=None, threshold=None):
        """Missed matches (``fn``) or false matches (``fp``), worst first."""
        t = self.matcher.config.threshold if threshold is None else threshold
        rows = [r for r in self.rows if (r.pair.label and r.score < t if kind == "fn" else not r.pair.label and r.score >= t)
                and (category is None or r.pair.category == category)]
        return sorted(rows, key=lambda r: r.score if kind == "fn" else -r.score)

    # ---- calibration
    def calibrate(self, powers=(2, 3, 4, 5, 6, 8, 10), seed=11, progress=None):
        """Grid-search the Jaro-Winkler power and the threshold on one half and report the other half."""
        fit, held = split([r.pair for r in self.rows], 0.5, seed)
        best = None
        config = self.matcher.config
        for i, power in enumerate(powers):
            if progress:
                progress(i, len(powers))
            matcher = NameMatcher(config.replace(sharpness=power))
            m = Evaluation(matcher, fit, self.jobs).best_threshold()
            if best is None or m.f1 > best[1].f1 + 1e-9:
                best = matcher, m
        matcher, m = best
        return {"sharpness": matcher.config.sharpness, "threshold": m.threshold, "calibration_f1": m.f1,
                "held_out": Evaluation(matcher, held, self.jobs).at(m.threshold),
                "held_out_current": Evaluation(self.matcher, held, self.jobs).at()}

    # ---- meta-classifier
    def train_classifier(self, embeddings=None, seed=5):
        """Train on 70% and compare with the lexical score on the other 30%.

        *embeddings* is an optional :class:`namematch.embedding.EmbeddingClient`; all names are sent to it.
        """
        if embeddings:
            embeddings.fetch([n for r in self.rows for n in (r.pair.a, r.pair.b)])
        data = [(features(r.result, embeddings and embeddings.cosine(r.pair.a, r.pair.b)), r.score, r.pair.label)
                for r in self.rows]
        fit, held = split(data, 0.7, seed)
        model = MetaClassifier.train([x for x, _, _ in fit], [y for _, _, y in fit])
        model.threshold = best_threshold([(model.predict(x), y) for x, _, y in fit]).threshold
        tuned = best_threshold([(s, y) for _, s, y in fit]).threshold
        lexical = [(s, y) for _, s, y in held]
        return model, {
            "held_out_pairs": len(held), "endpoint_embeddings": bool(embeddings),
            "lexical": threshold_metrics(lexical, self.matcher.config.threshold),
            "lexical_tuned": threshold_metrics(lexical, tuned),
            "meta_classifier": threshold_metrics([(model.predict(x), y) for x, _, y in held], model.threshold)}

    # ---- adjudication
    def adjudicate(self, adjudicator=None, min_confidence=0.6, max_calls=None, progress=None):
        """Run an adjudicator (rules by default) over the grey-zone pairs and measure the effect."""
        config = self.matcher.config
        grey = [r for r in self.rows if config.grey_low <= r.score < config.grey_high
                and adjudication.eligibility(r.result, config)[0]]
        todo = grey if max_calls is None else grey[:max_calls]
        verdicts, overrides, correct, changed, changed_right = {}, 0, 0, 0, 0
        failed, error = 0, None
        for i, r in enumerate(todo):
            if progress:
                progress(i, len(todo))
            try:
                out = adjudication.adjudicate(r.result, config, adjudicator, min_confidence)
            except EndpointError as e:
                failed, error = failed + 1, str(e)
                if failed > 2:              # the server is down or refuses: stop, but report what was judged
                    todo = todo[:i + 1]
                    break
                continue
            if not out.applied:
                continue
            verdicts[id(r)] = out
            is_match = out.decision == MATCH
            overrides += 1
            correct += is_match == bool(r.pair.label)
            if is_match != (r.score >= config.threshold):
                changed += 1
                changed_right += is_match == bool(r.pair.label)
        after = [((verdicts[id(r)].decision == MATCH if id(r) in verdicts else r.score >= config.threshold), r.pair.label)
                 for r in self.rows]
        return {"pairs": len(self.rows), "grey_zone": len(grey), "judged": len(todo) - failed, "failed": failed, "error": error, "overrides": overrides,
                "overrides_correct": correct, "changed": changed, "changed_correct": changed_right,
                "before": self.at(), "after": threshold_metrics(after, 0.5)}


# ------------------------------------------------------------------ metrics on (score, label) rows

def threshold_metrics(rows, threshold):
    tp = fp = fn = tn = 0
    for score, label in rows:
        if score >= threshold:
            if label:
                tp += 1
            else:
                fp += 1
        elif label:
            fn += 1
        else:
            tn += 1
    return _metrics(threshold, tp, fp, fn, tn)


def sweep(rows):
    """Metrics for thresholds 0.40, 0.41 ... 1.00."""
    return [threshold_metrics(rows, t / 100) for t in range(40, 101)]


def best_threshold(rows):
    """Threshold with the highest F1; the higher threshold wins a tie."""
    return max(sweep(rows), key=lambda m: (round(m.f1, 9), m.threshold))


def ranking(rows):
    """Threshold-free quality: ROC-AUC, recall at 1% and 5% false-positive rate, best F1."""
    pos = sum(1 for _, y in rows if y)
    neg = len(rows) - pos
    if not pos or not neg:
        return None
    ordered = sorted(rows, key=lambda r: -r[0])
    tp = fp = i = 0
    area = r1 = r5 = best = best_t = 0.0
    while i < len(ordered):
        score, dtp, dfp = ordered[i][0], 0, 0
        while i < len(ordered) and ordered[i][0] == score:
            if ordered[i][1]:
                dtp += 1
            else:
                dfp += 1
            i += 1
        area += dfp * (tp + dtp / 2)
        tp += dtp
        fp += dfp
        m = _metrics(score, tp, fp, pos - tp, neg - fp)
        if m.f1 > best:
            best, best_t = m.f1, score
        if fp / neg <= 0.01:
            r1 = m.recall
        if fp / neg <= 0.05:
            r5 = m.recall
    return {"auc": area / (pos * neg), "recall_at_1pct_fpr": r1, "recall_at_5pct_fpr": r5, "best_f1": best,
            "best_threshold": best_t, "positives": pos, "negatives": neg}


def wilson(k, n, z=1.96):
    """Wilson score interval for k successes in n trials."""
    if not n:
        return 0.0, 0.0
    p, d = k / n, 1 + z * z / n
    centre, margin = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / d), min(1.0, (centre + margin) / d)


def split(items, fraction, seed):
    """Deterministic random split."""
    rnd, left, right = random.Random(seed), [], []
    for x in items:
        (left if rnd.random() < fraction else right).append(x)
    return left, right


# ------------------------------------------------------------------ data sets

def tamga_sample():
    """600 real pairs from tamga-benchmark v1.0 (Cyrillic / Central-Asian names, CC BY 4.0)."""
    return [LabelledPair(a, b, y, c, "tamga-benchmark v1.0 (CC BY 4.0)", i) for i, (a, b, y, c) in enumerate(samples()["tamga"])]


def wikidata_sample():
    """Held-out native-script / English label pairs from Wikidata (CC0); the category is the language."""
    rows = [(a, b, y, lang) for lang, items in samples()["wikidata"].items() for a, b, y, _ in items]
    return [LabelledPair(a, b, y, lang, "Wikidata labels (CC0), held-out test half", i) for i, (a, b, y, lang) in enumerate(rows)]


_TRUE = ("1", "true", "yes", "y", "match", "same")
_FALSE = ("0", "false", "no", "n", "no_match", "different", "")


def _label(value):
    """1 or 0 for the usual spellings of a label, None when it is not recognised."""
    text = str(value).strip().lower()
    if text in _TRUE:
        return 1
    if text in _FALSE:
        return 0
    try:
        return int(float(text) != 0)
    except ValueError:
        return None


def parse_jsonl(text):
    """One JSON object per line: name_a, name_b and same_entity (tamga-benchmark) or label."""
    out = []
    for i, line in enumerate(text.splitlines()):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict):
            continue
        a, b = o.get("name_a") or o.get("a"), o.get("name_b") or o.get("b")
        label = _label(next((o[k] for k in ("same_entity", "label", "match") if o.get(k) is not None), ""))
        if not a or not b or label is None:
            continue
        tags = o.get("phenomena") or []
        category = next((t for t in tags if not re.match(r"script:|romanisation:unattributed", t)), None)
        category = category or (tags[0] if tags else o.get("category") or ("positive" if label else "negative"))
        out.append(LabelledPair(str(a), str(b), label, str(category), str(o.get("notes") or ""), o.get("id", i),
                                o.get("entity_type") or "person"))
    return out


def read_table(text):
    """(header or None, rows) of CSV or TSV text."""
    text = text.lstrip("\ufeff")
    delimiter = "\t" if "\t" in text.split("\n", 1)[0] else ","
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if any(c.strip() for c in r)]
    if not rows:
        return None, []
    head = [c.strip().lower() for c in rows[0]]
    if any(re.fullmatch(r"name_?a|a|name_?b|b|label", h) for h in head):
        return head, rows[1:]
    return None, rows


def _column(head, pattern, default):
    if head is None:
        return default
    return next((i for i, h in enumerate(head) if re.fullmatch(pattern, h)), None)


def parse_csv(text, need_label=True):
    """Columns name_a, name_b, label, category, note (header optional; comma or tab separated)."""
    head, rows = read_table(text)
    ia, ib = _column(head, r"name_?a|a", 0), _column(head, r"name_?b|b", 1)
    il, ic = _column(head, r"label|same_entity|match", 2), _column(head, r"category", 3)
    note = _column(head, r"notes?", 4)
    if ia is None or ib is None or (need_label and il is None):
        raise ValueError("the header must contain name_a, name_b" + (" and label" if need_label else ""))

    def cell(row, i):
        return row[i].strip() if i is not None and i < len(row) else ""
    out = []
    for i, row in enumerate(rows):
        a, b, label = cell(row, ia), cell(row, ib), _label(cell(row, il))
        if label is None and need_label:
            raise ValueError(f"row {i + 1}: label must be 1 or 0, got {cell(row, il)!r}")
        if a and b:
            out.append(LabelledPair(a, b, label or 0, cell(row, ic) or "imported", cell(row, note), i))
    return out


def load_pairs(path, need_label=True):
    """Read labelled pairs from a .csv, .tsv, .txt, .json or .jsonl file."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        text = fh.read()
    if str(path).lower().endswith((".jsonl", ".json")):
        return parse_jsonl(text)
    return parse_csv(text, need_label)


def write_pairs(pairs, stream):
    """Write labelled pairs as CSV."""
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("name_a", "name_b", "label", "category", "note"))
    writer.writerows((p.a, p.b, p.label, p.category, p.note) for p in pairs)
