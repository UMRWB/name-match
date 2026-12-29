"""Plain-text rendering for the terminal."""
from __future__ import annotations

import unicodedata

from .matcher import MATCH, REVIEW

VERDICTS = {MATCH: "MATCH", REVIEW: "REVIEW (grey zone)"}


def verdict(decision):
    return VERDICTS.get(decision, "NO MATCH")


def num(x, digits=3):
    return "-" if x is None else f"{x:.{digits}f}"


def pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def width(text):
    """Number of terminal columns: East Asian wide characters take two, combining marks none."""
    return sum(0 if unicodedata.category(c) in ("Mn", "Me", "Cf") else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in text)


def table(rows, header=None, right=(), indent=""):
    """Aligned columns; *right* lists the right-aligned column numbers."""
    rows = [[str(c) for c in r] for r in rows]
    everything = ([list(header)] if header else []) + rows
    if not everything:
        return ""
    widths = [max(width(r[i]) for r in everything) for i in range(len(everything[0]))]

    def line(row):
        cells = [" " * (w - width(c)) + c if i in right else c + " " * (w - width(c))
                 for i, (c, w) in enumerate(zip(row, widths))]
        return (indent + "  ".join(cells)).rstrip()
    out = [line(r) for r in everything]
    if header:
        out.insert(1, indent + "  ".join("-" * w for w in widths))
    return "\n".join(out)


# ------------------------------------------------------------------ one pair

def render_summary(result, cosine=None, meta=None):
    """Score, decision, component scores, rules and notes."""
    b = result.best
    lines = [f"{result.score:.3f}  {verdict(result.decision)}",
             f"  surname {num(result.surname_score)}   given name {num(result.given_score)}"
             + (f"   embedding cosine {num(cosine)}" if cosine is not None else "")
             + (f"   meta-classifier P(match) {num(meta)}" if meta is not None else ""),
             f"  roles: {b.role_a} x {b.role_b}   rules: {', '.join(result.rules) or 'none'}"]
    lines += [f"  note: {n}" for n in b.notes]
    if result.calibration:
        lines.append(_calibration(result))
    return "\n".join(lines)


def _calibration(result):
    script, point = result.calibration
    return f"  note: calibrated for {script} (operating point {point:g}); raw score {result.raw_score:.3f}"


def render_parsed(parsed):
    """Stages 1 and 2 of one name."""
    out = []
    for v in parsed.variants:
        n = v.norm
        out.append(f"  [{v.label}]")
        rows = [("input", n.raw), ("NFKC", n.nfkc), ("cleaned", n.clean), ("tokens", " | ".join(n.tokens) or "-"),
                ("scripts", (", ".join(f"{k} {c}" for k, c in n.counts.items()) or "-") + f" -> {v.primary}"
                 + (" (mixed)" if n.mixed else ""))]
        if n.titles:
            rows.append(("removed", ", ".join(n.titles)))
        if n.order != "auto":
            rows.append(("order cue", "comma: family name first" if n.order == "comma" else n.order))
        rows += [("note", x) for x in n.notes]
        out.append(table(rows, indent="    "))
        for entry in v.trans.log:
            out.append(f"    {entry[0]} -> {entry[1]}   ({entry[2]})")
        out.append("    readings:")
        for t in v.tokens:
            alts = ", ".join(f"{a.channel}: {a.text}" for a in t.alts[:12])
            more = f", +{len(t.alts) - 12} more" if len(t.alts) > 12 else ""
            out.append(f"      {t.text}" + (f"   [{alts}{more}]" if alts else ""))
    return "\n".join(out)


def _component(title, part, penalty):
    if part is None:
        return f"  {title}: not present in either name"
    out = [f"  {title}: {part.score:.3f}" + (f"  (variant: {part.variant})" if part.variant else "")]
    if part.pairs:
        out.append(table([(p.a, p.b, f"{p.score:.3f}", p.rule + (f"  via {p.via}" if p.via else "")) for p in part.pairs],
                         ("A", "B", "sim", "rule"), right=(2,), indent="    "))
    if part.unmatched:
        out.append(f"    unmatched: {', '.join(part.unmatched)} (penalty {penalty:g} each)")
    if part.note:
        out.append(f"    {part.note}")
    return "\n".join(out)


def render_match(result, cosine=None, meta=None):
    """Full trace of the four stages."""
    c, b = result.a.config, result.best
    out = [render_summary(result, cosine, meta), "", "Stages 1-2: normalisation and transliteration", f" A: {result.a.raw}",
           render_parsed(result.a), f" B: {result.b.raw}", render_parsed(result.b), "", "Stage 3: token alignment",
           f"  A = {b.role_a}: {b.why_a or '-'}", f"  B = {b.role_b}: {b.why_b or '-'}"]
    if b.variant_a:
        out.append(f"  compared readings: {b.variant_a.label} x {b.variant_b.label}")
    if result.organisation:
        out.append(_component("organisation words", b.given, c.missing_token_penalty))
    else:
        out += [_component("surname", b.family, c.missing_token_penalty), _component("given name", b.given, c.missing_token_penalty)]
    out += ["", "Stage 4: aggregation"]
    f, g = result.surname_score, result.given_score
    if f is not None and g is not None:
        total = c.surname_weight * f + c.given_weight * g
        out.append(f"  {c.surname_weight:g} x {f:.3f} + {c.given_weight:g} x {g:.3f} = {total:.3f}")
    elif result.organisation:
        out.append(f"  harmonic mean of the weighted token recall A->B and B->A = {num(g)}")
    else:
        out.append(f"  only one component present: {num(f if f is not None else g)}")
    out += [f"  - {n}" for n in b.notes]
    if result.calibration:
        out.append("  - " + _calibration(result).split("note: ", 1)[1])
    out.append(f"  - from {c.threshold:g}: match; from {c.grey_low:g}: review; below: no match")
    out.append(f"  final {result.score:.3f}: {verdict(result.decision)}")
    return "\n".join(out)


def render_adjudication(out, min_confidence):
    if not out.eligible:
        return f"adjudication: not eligible ({out.why})"
    v = out.verdict
    text = f"adjudication ({v.source}): {v.decision}, confidence {v.confidence:.2f}\n  {v.reason}"
    if not out.applied:
        why = "uncertain" if v.decision == "uncertain" else f"confidence below {min_confidence:g}"
        return f"{text}\n  not applied ({why}); the score stays {out.score:.3f}, {verdict(out.decision)}"
    return f"{text}\n  final {out.score:.3f}: {verdict(out.decision)}"


# ------------------------------------------------------------------ evaluation

def _prf(m):
    return pct(m.precision), pct(m.recall), pct(m.f1)


def render_evaluation(ev, chart=True):
    t, m = ev.matcher.config.threshold, ev.at()
    out = [f"{len(ev.rows)} pairs ({m.tp + m.fn} positive, {m.fp + m.tn} negative), threshold {t:g}",
           f"precision {pct(m.precision)}   recall {pct(m.recall)}   F1 {pct(m.f1)}   "
           f"false positives {m.fp}   false negatives {m.fn}"]
    ci = ev.intervals()
    out.append("Wilson 95% intervals: " + "   ".join(f"{k} {pct(lo)} to {pct(hi)}" for k, (lo, hi) in ci.items()))
    r = ev.ranking()
    if r:
        out.append(f"ROC-AUC {r['auc']:.4f}   recall at 1% FPR {pct(r['recall_at_1pct_fpr'])}   at 5% FPR "
                   f"{pct(r['recall_at_5pct_fpr'])}   best F1 {pct(r['best_f1'])} at {r['best_threshold']:.2f}")
    rows = []
    for c in ev.by_category():
        n = f"{c['positives']}/{c['negatives']}"
        rows.append((c["category"], n, pct(c.get("precision")), pct(c.get("recall")), pct(c.get("f1")),
                     pct(c.get("specificity")), c.get("false_positives", "-")))
    out += ["", table(rows, ("category", "+/-", "precision", "recall", "F1", "specificity", "FP"), right=range(1, 7))]
    if chart:
        out += ["", render_sweep(ev.sweep(), t)]
    return "\n".join(out)


def render_sweep(points, current, height=12):
    """Text chart of precision, recall and F1 against the threshold."""
    low = min(min(p.precision, p.recall, p.f1) for p in points if p.tp or p.fp)
    base = int(low * 10) / 10 if low < 1 else 0.9
    grid = [[" "] * len(points) for _ in range(height + 1)]
    for x, p in enumerate(points):
        for value, mark in ((p.precision, "p"), (p.recall, "r"), (p.f1, "F")):
            if value >= base:
                grid[round((value - base) / (1 - base) * height)][x] = mark
    out = ["precision (p), recall (r) and F1 (F) by threshold; F covers p and r where they overlap"]
    for y in range(height, -1, -1):
        out.append(f"{base + (1 - base) * y / height:5.2f} |" + "".join(grid[y]).rstrip())
    out.append("      +" + "-" * len(points))
    axis = "".join(f"{p.threshold:.1f}".ljust(10) for p in points[::10])
    out.append("       " + axis.rstrip())
    out.append("       " + " " * max(0, min(len(points) - 1, round((current - 0.4) * 100))) + f"^ current {current:g}")
    best = max(points, key=lambda p: (round(p.f1, 9), p.threshold))
    out.append(f"best F1 {pct(best.f1)} at threshold {best.threshold:g}")
    return "\n".join(out)


def render_errors(rows, kind, limit):
    title = "missed matches (false negatives)" if kind == "fn" else "false matches (false positives)"
    shown = rows[:limit]
    head = f"{len(rows)} {title}" + (f", first {limit}" if len(rows) > limit else "")
    if not rows:
        return head
    return head + "\n" + table([(f"{r.score:.3f}", r.pair.a, r.pair.b, r.pair.category, r.pair.note) for r in shown],
                               ("score", "A", "B", "category", "note"))


def render_classifier(model, report):
    rows = [(name, f"{m.threshold:g}", *_prf(m)) for name, m in (
        ("lexical score, current threshold", report["lexical"]), ("lexical score, tuned threshold", report["lexical_tuned"]),
        ("lexical + embedding meta-classifier", report["meta_classifier"]))]
    source = "endpoint cosine included" if report["endpoint_embeddings"] else "local phonetic embedding only"
    return "\n".join((
        f"meta-classifier, held-out 30% ({report['held_out_pairs']} pairs, {source})",
        table(rows, ("", "threshold", "precision", "recall", "F1"), right=(1, 2, 3, 4)), "", "standardised feature weights",
        table([(n, f"{w:+.2f}") for n, w in model.ranked_weights()], right=(1,), indent="  ")))


def render_calibration(c):
    m, now = c["held_out"], c["held_out_current"]
    return (f"calibration: best on one half is sharpness {c['sharpness']:g}, threshold {c['threshold']:g} "
            f"(F1 {pct(c['calibration_f1'])})\n  other half: F1 {pct(m.f1)} (precision {pct(m.precision)}, recall "
            f"{pct(m.recall)}), against {pct(now.f1)} with the current settings")


def render_adjudication_report(r, source):
    out = [f"{r['grey_zone']} of {r['pairs']} pairs are in the grey zone; {source} judged {r['judged']}, "
           f"overrode {r['overrides']} ({r['overrides_correct']} correctly) and changed {r['changed']} decisions "
           f"({r['changed_correct']} for the better)"]
    if r["failed"]:
        out.append(f"{r['failed']} calls failed; last error: {r['error']}")
    out.append(table([("score only", *_prf(r["before"])), ("with adjudication", *_prf(r["after"]))],
                     ("", "precision", "recall", "F1"), right=(1, 2, 3)))
    return "\n".join(out)


# ------------------------------------------------------------------ screening and settings

def render_hits(result, extra=""):
    if not result.hits:
        return f"no hits ({result.candidates} candidates scored{extra})"
    return table([(f"{h.score:.3f}", h.decision, h.id + 1, h.name) for h in result.hits],
                 ("score", "decision", "row", "name"), right=(0, 2)) + f"\n{result.candidates} candidates scored{extra}"


def render_benchmark(b):
    return "\n".join((
        f"{b['names']} names, {b['queries']} queries, at most {b['max_candidates']} candidates",
        f"blocked search {b['blocked_ms']:.1f} ms per query, brute force {b['brute_force_ms']:.1f} ms "
        f"({num(b['speedup'], 1)}x faster)",
        f"candidates scored per query: {b['average_candidates']:.0f}",
        f"brute-force top-10 hits scoring {b['relevant_from_score']:g} or more that blocking also found: {pct(b['recall_top10'])}",
        f"same best hit: {pct(b['top1_agreement'])}"))


def render_config(config):
    from dataclasses import fields
    groups, changed = {}, config.changed()
    for f in fields(config):
        value, meta = getattr(config, f.name), f.metadata
        if isinstance(value, dict):
            value = " ".join(f"{k}={v:g}" for k, v in value.items())
        elif isinstance(value, bool):
            value = "on" if value else "off"
        elif isinstance(value, (int, float)):
            value = f"{value:g}"
        groups.setdefault(meta["group"], []).append((("* " if f.name in changed else "  ") + f.name, value, meta["doc"]))
    return "\n\n".join(f"{g}\n{table(rows)}" for g, rows in groups.items()) + "\n\n* differs from the default"
