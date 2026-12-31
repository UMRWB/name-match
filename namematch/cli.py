"""Command line interface: ``python -m namematch`` or ``namematch``."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from importlib.resources import files

from . import __version__, report
from .adjudication import PROMPT_VERSION, LLMAdjudicator, RuleAdjudicator, adjudicate
from .classifier import MetaClassifier
from .config import ORDERS, Config
from .embedding import EmbeddingClient, local_cosine
from .endpoints import EndpointError
from .cleanup import is_placeholder
from .evaluation import Evaluation, load_pairs, score_many, tamga_sample, wikidata_sample, write_pairs
from .files import check_names, name_columns, read_file, read_table, safe_cell, unused
from .golden import generate_golden, generate_names
from .index import NameIndex, benchmark
from .matcher import NameMatcher
from .resources import samples

_PARALLEL_FROM = 2000


class UsageError(Exception):
    """A problem with the arguments or input files."""


# ------------------------------------------------------------------ helpers

def _build_config(args):
    config = Config.load(args.config) if args.config else Config()
    changes = {}
    for item in args.set or ():
        name, sep, value = item.partition("=")
        if not sep:
            raise UsageError(f"--set expects NAME=VALUE, got {item!r}")
        changes[name.strip()] = Config.parse_value(name.strip(), value)
    if args.threshold is not None:
        changes["threshold"] = args.threshold
    return config.replace(**changes)


def _llm(args):
    return LLMAdjudicator(args.llm_url, args.llm_model, os.environ.get(args.llm_key_env, ""), args.timeout, args.llm_cache,
                          args.audit_log)


def _embedder(args):
    return EmbeddingClient(args.embed_protocol, args.embed_url, args.embed_model, os.environ.get(args.embed_key_env, ""),
                           args.timeout)


def _adjudicator(args):
    return _llm(args) if args.adjudicate == "llm" else RuleAdjudicator()


def _emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=lambda o: o.to_dict()))


def _progress(label):
    if not sys.stderr.isatty():
        return None

    def show(i, n):
        end = "\n" if i + 1 == n else ""
        print(f"\r{label} {i + 1}/{n}", end=end, file=sys.stderr, flush=True)
    return show


def _read(path, read, *args):
    """What *read* makes of a file; its complaints with the name of the file."""
    try:
        return read(*args)
    except ValueError as e:
        raise UsageError(f"{'standard input' if path == '-' else path}: {e}") from None


def _open_output(path):
    return open(path, "w", encoding="utf-8", newline="")


def _prompt(text):
    """One line from the user, or None at the end of the input."""
    try:
        return input(text if sys.stdin.isatty() else "").strip()
    except EOFError:
        return None


def _jobs(args, n):
    if args.jobs is not None:
        return args.jobs
    return (os.cpu_count() or 1) if n >= _PARALLEL_FROM else 1


def _read_names(path, column, encoding=None):
    """[(name, row number, record or None)] from a text file (one name per line) or, with a column, a CSV / TSV file."""
    text = _read(path, read_file, path, encoding)
    if column is None and not path.lower().endswith((".csv", ".tsv")):
        return [(line.strip(), i, None) for i, line in enumerate(text.splitlines(), 1) if line.strip()]
    table = _read(path, read_table, text, lambda row: True)
    header = table.header or []
    if column is None:
        column = next((h for h in header if h.lower() in ("name", "full_name", "fullname", "full name")), None)
        if column is None:
            raise UsageError(f"{path}: no 'name' column; choose one with --column ({', '.join(header)})")
    elif column not in header:
        raise UsageError(f"{path}: no column {column!r}; available: {', '.join(header)}")
    at = header.index(column)
    _read(path, check_names, table, at)
    return [(row[at].strip(), i, dict(zip(header, row))) for i, row in enumerate(table.rows, 1) if row[at].strip()]


# ------------------------------------------------------------------ commands

def _match_one(args, matcher, a, b, adjudicator, embedder, model):
    result = matcher.match(a, b, args.order_a, args.order_b)
    cosine = local_cosine(result.a, result.b)
    remote = embedder.similarity(a, b) if embedder else None
    meta = model.predict_result(result, remote) if model else None
    outcome = adjudicate(result, matcher.config, adjudicator, args.min_confidence) if adjudicator else None
    if args.json:
        data = result.to_dict(trace=args.explain)
        data["embedding_cosine"] = cosine
        if remote is not None:
            data["endpoint_cosine"] = remote
        if meta is not None:
            data["meta_classifier"] = {"probability": meta, "threshold": model.threshold, "match": meta >= model.threshold}
        if outcome:
            data["adjudication"] = {"eligible": outcome.eligible, "why": outcome.why, "applied": outcome.applied,
                                    "score": outcome.score, "decision": outcome.decision,
                                    "verdict": outcome.verdict and vars(outcome.verdict)}
        _emit(data)
        return
    print(f"{a}  |  {b}")
    print((report.render_match if args.explain else report.render_summary)(result, cosine, meta))
    if remote is not None:
        print(f"  endpoint embedding cosine {remote:.3f} ({embedder.model})")
    if outcome:
        print(report.render_adjudication(outcome, args.min_confidence))


def cmd_match(args, matcher):
    adjudicator = _adjudicator(args) if args.adjudicate else None
    embedder = _embedder(args) if args.embed else None
    model = MetaClassifier.load(args.model) if args.model else None

    def run(a, b):
        _match_one(args, matcher, a, b, adjudicator, embedder, model)
    if len(args.names) == 2:
        return run(*args.names)
    if args.names:
        raise UsageError("give two names, or none for the interactive mode")
    if sys.stdin.isatty():
        print("Two names, either one after the other or on one line separated by |. An empty line ends.")
    while True:
        a = _prompt("Name A: ")
        if not a:
            return
        if "|" in a:
            a, _, b = (x.strip() for x in a.partition("|"))
        else:
            b = _prompt("Name B: ")
        if not b:
            return
        try:
            run(a, b)
        except EndpointError as e:
            print(f"error: {e}", file=sys.stderr)
        print(flush=True)


def cmd_examples(args, matcher):
    rows = [(a, b, matcher.match(a, b), what) for a, b, what in samples()["examples"]]
    if args.json:
        return _emit([{**r.to_dict(), "example": what} for _, _, r, what in rows])
    print(report.table([(f"{r.score:.3f}", r.decision, a, b, what) for a, b, r, what in rows],
                       ("score", "decision", "A", "B", "shows")))


def cmd_parse(args, matcher):
    parsed = [matcher.parse(name, args.order) for name in args.names]
    if args.json:
        return _emit(parsed)
    for p in parsed:
        print(p.raw)
        print(report.render_parsed(p))


def cmd_batch(args, matcher):
    table = _read(args.file, read_table, _read(args.file, read_file, args.file, args.encoding))
    ia, ib, certain = _read(args.file, name_columns, table, args.column_a, args.column_b)
    _read(args.file, check_names, table, ia, ib)
    head, rows = table.header, table.rows
    if not certain and not (args.column_a and args.column_b):
        print(f"no header with name_a and name_b: columns {ia + 1} and {ib + 1} are compared, from the first line on", file=sys.stderr)
    if not head:
        head = [f"column_{i + 1}" for i in range(len(rows[0]))]
        head[ia], head[ib] = "name_a", "name_b"
    pairs = [(r[ia], r[ib]) for r in rows]
    missing = [any(is_placeholder(n) or not any(c.isalpha() for c in n) for n in p) for p in pairs]
    out = _open_output(args.output) if args.output else sys.stdout
    cell = str if args.keep_formulas else safe_cell
    try:
        writer = None if args.json else csv.writer(out, lineterminator="\n")
        extra = unused(("score", "decision", "surname_score", "given_score", "rules"), head)
        if writer:
            writer.writerow([*map(cell, head), *extra])
        for row, none, (score, decision, fam, giv, rules) in zip(rows, missing, score_many(matcher, pairs, _jobs(args, len(pairs)))):
            values = (round(score, 6), decision, fam if fam is None else round(fam, 6), giv if giv is None else round(giv, 6))
            if none:                                    # nothing was compared, which is not the same as no match
                values, rules = (None, "no_name", None, None), []
            if writer:
                writer.writerow([*map(cell, row), *("" if v is None else v for v in values), "; ".join(rules)])
            else:
                record = {**dict(zip(head, row)), **dict(zip(extra, (*values, rules)))}
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
    finally:
        if out is not sys.stdout:
            out.close()
    if any(missing):
        print(f"{sum(missing)} of {len(rows)} rows lack a name (decision no_name)", file=sys.stderr)
    if args.output:
        print(f"{len(rows)} pairs written to {args.output}", file=sys.stderr)


def _load_index(args, matcher):
    if args.list and args.generate:
        raise UsageError("use either --list or --generate")
    if args.list:
        names = _read_names(args.list, args.column, args.encoding)
    elif args.generate:
        names = [(n, i, None) for i, n in enumerate(generate_names(args.generate, args.seed), 1)]
    else:
        names = [(n, i, None) for i, n in enumerate(samples()["screening_list"], 1)]
    start = time.perf_counter()
    index = NameIndex(matcher)
    for name, row, record in names:
        index.add(name, (row, record))
    if not len(index):
        raise UsageError("the name list is empty")
    print(f"indexed {len(index)} names ({index.key_count} keys) in {time.perf_counter() - start:.1f} s", file=sys.stderr)
    return index


def cmd_screen(args, matcher):
    index = _load_index(args, matcher)

    def run(query):
        start = time.perf_counter()
        if args.brute_force:
            found = index.brute_force(query, args.top, args.min_score)
        else:
            found = index.search(query, args.top, args.max_candidates, args.min_score)
        if args.json:
            print(json.dumps({"query": query, "candidates": found.candidates, "hits": [
                {"row": h.meta[0], "name": h.name, "score": h.score, "decision": h.decision,
                 **({"record": h.meta[1]} if h.meta[1] else {})} for h in found.hits]}, ensure_ascii=False))
        else:
            print(f"{query}\n{report.render_hits(found, f' in {1000 * (time.perf_counter() - start):.0f} ms')}\n", flush=True)

    queries = list(args.queries)
    if args.queries_file:
        queries += [n for n, *_ in _read_names(args.queries_file, args.queries_column, args.encoding)]
    for q in queries:
        run(q)
    if not queries:
        while True:
            q = _prompt("Search (empty line ends): ")
            if not q:
                break
            run(q)


def cmd_benchmark(args, matcher):
    if not args.list and not args.generate:
        args.generate = 5000
    index = _load_index(args, matcher)
    result = benchmark(index, args.runs, args.max_candidates, progress=_progress("query"))
    _emit(result) if args.json else print(report.render_benchmark(result))


def _load_evaluation_set(args, matcher):
    if args.dataset == "synthetic":
        return generate_golden(args.seed, args.scale), "synthetic set, made with the matcher's own tables: expect optimistic numbers"
    if args.dataset == "tamga":
        return tamga_sample(), "tamga-benchmark v1.0 (CC BY 4.0): Cyrillic and Central-Asian names, OFAC-derived"
    if args.dataset == "wikidata":
        return wikidata_sample(), ("Wikidata labels (CC0), categories are language codes; labels are noisy, and the bundled Han, "
                                   "katakana and Hangul dictionaries contain some of these names")
    pairs = _read(args.dataset, load_pairs, args.dataset, True, args.encoding)
    if not pairs:
        raise UsageError(f"{args.dataset}: no usable pairs")
    return pairs, f"{args.dataset}: thresholds tuned on the same pairs are optimistic; --calibrate holds half of them out"


def cmd_evaluate(args, matcher):
    pairs, about = _load_evaluation_set(args, matcher)
    if args.export:
        with _open_output(args.export) as fh:
            fh.write("\ufeff")                 # lets spreadsheet programs recognise UTF-8
            write_pairs(pairs, fh)
        print(f"{len(pairs)} pairs written to {args.export}", file=sys.stderr)
    start = time.perf_counter()
    ev = Evaluation(matcher, pairs, _jobs(args, len(pairs)))
    print(f"{len(pairs)} pairs scored in {time.perf_counter() - start:.1f} s", file=sys.stderr)
    data = {"dataset": args.dataset, "about": about, "pairs": len(pairs), "metrics": ev.at()._asdict(),
            "wilson_95": ev.intervals(), "ranking": ev.ranking(), "categories": ev.by_category(),
            "sweep": [m._asdict() for m in ev.sweep()]}
    text = [about, report.render_evaluation(ev, not args.no_chart)]

    if args.bootstrap:
        b = data["bootstrap_95"] = ev.bootstrap()
        text.append("bootstrap 95% intervals: " + "   ".join(
            f"{k} {report.pct(lo)} to {report.pct(hi)}" for k, (lo, hi) in b.items()))
    if args.errors:
        kinds = ("fn", "fp") if args.errors == "both" else (args.errors,)
        data["errors"] = {}
        for kind in kinds:
            rows = ev.errors(kind, args.category)
            data["errors"][kind] = [{"name_a": r.pair.a, "name_b": r.pair.b, "category": r.pair.category, "score": r.score,
                                     "note": r.pair.note} for r in rows[:args.limit]]
            text.append(report.render_errors(rows, kind, args.limit))
    if args.calibrate:
        c = ev.calibrate(progress=_progress("sharpness"))
        data["calibration"] = {k: v._asdict() if hasattr(v, "_asdict") else v for k, v in c.items()}
        text.append(report.render_calibration(c))
        if args.save_config:
            with _open_output(args.save_config) as fh:
                json.dump(matcher.config.replace(sharpness=c["sharpness"], threshold=c["threshold"]).changed(), fh, indent=2)
            text.append(f"  settings written to {args.save_config}")
    if args.train_meta or args.save_model:
        model, r = ev.train_classifier(_embedder(args) if args.embed else None)
        data["meta_classifier"] = {**{k: v._asdict() if hasattr(v, "_asdict") else v for k, v in r.items()},
                                   "weights": dict(model.ranked_weights())}
        text.append(report.render_classifier(model, r))
        if args.save_model:
            model.save(args.save_model)
            text.append(f"model written to {args.save_model}")
    if args.adjudicate:
        judge = _adjudicator(args)
        r = ev.adjudicate(judge, args.min_confidence, args.max_calls if args.adjudicate == "llm" else None,
                          _progress("adjudicating"))
        data["adjudication"] = {k: v._asdict() if hasattr(v, "_asdict") else v for k, v in r.items()}
        text.append(report.render_adjudication_report(r, judge.source))
        if args.adjudicate == "llm":
            cached = sum(x["cached"] for x in judge.audit)
            text.append(f"{len(judge.audit)} logged LLM calls ({cached} served from the cache)")
            if args.export_audit:
                with _open_output(args.export_audit) as fh:
                    json.dump({"exported": datetime.now(timezone.utc).isoformat(), "prompt_version": PROMPT_VERSION,
                               "calls": judge.audit}, fh, ensure_ascii=False, indent=1)
                text.append(f"audit log written to {args.export_audit}")
    _emit(data) if args.json else print("\n\n".join(text))


def cmd_config(args, matcher):
    config = matcher.config
    if args.save:
        with _open_output(args.save) as fh:
            json.dump(config.changed(), fh, indent=2)
        print(f"settings that differ from the defaults written to {args.save}", file=sys.stderr)
    elif args.json:
        _emit(config.to_dict())
    else:
        print(report.render_config(config))


def cmd_endpoint(args, matcher):
    if args.kind == "embedding":
        client = _embedder(args)
        print(f"OK: {client.model} at {client.url} returns {client.test()} dimensions")
    else:
        judge = _llm(args)
        v = judge.test(matcher)
        print(f"OK: {judge.model} at {judge.base_url} answered {v.decision} ({v.confidence:.2f}): {v.reason}")


def cmd_notes(args, matcher):
    print(files("namematch.data").joinpath("NOTES.md").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ parser

def _positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


class _HelpFormatter(argparse.HelpFormatter):
    """Appends defaults, but only where there is one worth showing."""

    def _get_help_string(self, action):
        text = action.help or ""
        if action.option_strings and action.default not in (None, False, argparse.SUPPRESS) and "default" not in text:
            text += " (default: %(default)s)"
        return text


def build_parser():
    settings = argparse.ArgumentParser(add_help=False)
    g = settings.add_argument_group("settings")
    g.add_argument("--config", metavar="FILE", help="JSON file with settings (see 'namematch config')")
    g.add_argument("--set", metavar="NAME=VALUE", action="append", help="change one setting; may be repeated")
    g.add_argument("--threshold", type=float, help="shortcut for --set threshold=...")
    as_json = argparse.ArgumentParser(add_help=False)
    as_json.add_argument("--json", action="store_true", help="machine-readable output")
    jobs = argparse.ArgumentParser(add_help=False)
    jobs.add_argument("--jobs", type=_positive, help=f"worker processes (default: all cores from {_PARALLEL_FROM} pairs on)")

    network = argparse.ArgumentParser(add_help=False)
    network.add_argument("--timeout", type=float, default=60, help="seconds to wait for an endpoint")
    llm = argparse.ArgumentParser(add_help=False)
    g = llm.add_argument_group("LLM endpoint (OpenAI-compatible; receives the names)")
    g.add_argument("--llm-url", default="https://api.openai.com/v1", help="base URL")
    g.add_argument("--llm-model", default="gpt-4o-mini", help="model name")
    g.add_argument("--llm-key-env", default="NAMEMATCH_LLM_KEY", metavar="VAR", help="environment variable with the API key")
    g.add_argument("--llm-cache", metavar="FILE", help="keep verdicts in this file between runs")
    g.add_argument("--audit-log", metavar="FILE", help="append every call to this JSONL file")
    embed = argparse.ArgumentParser(add_help=False)
    g = embed.add_argument_group("embedding endpoint (receives the names)")
    g.add_argument("--embed-protocol", choices=("ollama", "openai"), default="ollama", help="API style")
    g.add_argument("--embed-url", help="base URL (default: http://localhost:11434 or http://localhost:8080/v1)")
    g.add_argument("--embed-model", default="bge-m3", help="model name")
    g.add_argument("--embed-key-env", default="NAMEMATCH_EMBED_KEY", metavar="VAR", help="environment variable with the API key")
    judge = argparse.ArgumentParser(add_help=False)
    judge.add_argument("--adjudicate", choices=("rules", "llm"), help="settle grey-zone pairs with offline rules or an LLM")
    judge.add_argument("--min-confidence", type=float, default=0.6, help="confidence an adjudicator needs to change a result")
    encoding = argparse.ArgumentParser(add_help=False)
    encoding.add_argument("--encoding", help="encoding of the input files (default: UTF-8, or UTF-16 with its mark)")
    names = argparse.ArgumentParser(add_help=False, parents=[encoding])
    g = names.add_argument_group("name list (default: a small built-in sample)")
    g.add_argument("--list", metavar="FILE", help="one name per line, or CSV / TSV with a name column; - for stdin")
    g.add_argument("--column", help="name column of a CSV / TSV list")
    g.add_argument("--generate", type=_positive, metavar="N", help="use N synthetic names")
    g.add_argument("--seed", type=int, default=99, help="seed for --generate")
    g.add_argument("--max-candidates", type=_positive, default=100, help="names scored per query")

    parser = argparse.ArgumentParser(prog="namematch", description="Match people's names across scripts.")
    parser.add_argument("--version", action="version", version=f"namematch {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    def add(name, func, text, *parents):
        p = commands.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".", parents=[settings, *parents],
                                formatter_class=_HelpFormatter)
        p.set_defaults(func=func)
        return p

    p = add("match", cmd_match, "compare two names", as_json, judge, llm, embed, network)
    p.add_argument("names", nargs="*", metavar="NAME", help="the two names; without names you are asked for them")
    p.add_argument("-e", "--explain", action="store_true", help="show all four stages")
    p.add_argument("--order-a", choices=ORDERS, default="auto", help="name order of A")
    p.add_argument("--order-b", choices=ORDERS, default="auto", help="name order of B")
    p.add_argument("--embed", action="store_true", help="also ask the embedding endpoint for a cosine")
    p.add_argument("--model", metavar="FILE", help="meta-classifier saved by 'evaluate --save-model'")

    add("examples", cmd_examples, "score the built-in example pairs", as_json)

    p = add("parse", cmd_parse, "show how names are normalised and transliterated", as_json)
    p.add_argument("names", nargs="+", metavar="NAME")
    p.add_argument("--order", choices=ORDERS, default="auto", help="name order")

    p = add("batch", cmd_batch, "score every pair of a CSV / TSV file", as_json, jobs, encoding)
    p.add_argument("file", help="file with columns name_a and name_b (without a header: the first two columns); - for stdin")
    p.add_argument("--column-a", metavar="COLUMN", help="title or number of the column with the first name")
    p.add_argument("--column-b", metavar="COLUMN", help="title or number of the column with the second name")
    p.add_argument("--keep-formulas", action="store_true", help="write cells that begin with = + - @ unchanged; without it they get an apostrophe, "
                   "because a spreadsheet program would run them")
    p.add_argument("-o", "--output", metavar="FILE", help="write here instead of to stdout")

    p = add("screen", cmd_screen, "search names in a list", as_json, names)
    p.add_argument("queries", nargs="*", metavar="NAME", help="names to look up; without any you are asked for them")
    p.add_argument("--queries-file", metavar="FILE", help="more names to look up")
    p.add_argument("--queries-column", metavar="COLUMN", help="name column of a CSV / TSV queries file")
    p.add_argument("--top", type=_positive, default=10, help="hits per query")
    p.add_argument("--min-score", type=float, default=0.0, help="hide hits below this score")
    p.add_argument("--brute-force", action="store_true", help="score every name instead of the blocked candidates")

    p = add("benchmark", cmd_benchmark, "compare indexed search with brute force", as_json, names)
    p.add_argument("--runs", type=_positive, default=8, help="number of queries")

    p = add("evaluate", cmd_evaluate, "measure accuracy on labelled pairs", as_json, jobs, encoding, judge, llm, embed, network)
    p.add_argument("dataset", nargs="?", default="synthetic",
                   help="synthetic, tamga, wikidata, or a CSV / TSV / JSONL file (name_a, name_b, label, category)")
    p.add_argument("--seed", type=int, default=42, help="seed of the synthetic set")
    p.add_argument("--scale", type=float, default=1.0, help="size of the synthetic set (1 is about 930 pairs)")
    p.add_argument("--errors", choices=("fn", "fp", "both"), help="list missed and / or false matches")
    p.add_argument("--category", help="only list errors of this category")
    p.add_argument("--limit", type=_positive, default=40, help="errors to list")
    p.add_argument("--no-chart", action="store_true", help="omit the threshold chart")
    p.add_argument("--bootstrap", action="store_true", help="add bootstrap confidence intervals")
    p.add_argument("--calibrate", action="store_true", help="search the best sharpness and threshold")
    p.add_argument("--save-config", metavar="FILE", help="with --calibrate: write the settings found")
    p.add_argument("--train-meta", action="store_true", help="train and test the meta-classifier")
    p.add_argument("--save-model", metavar="FILE", help="train the meta-classifier and save it")
    p.add_argument("--embed", action="store_true", help="give the meta-classifier the embedding endpoint's cosine")
    p.add_argument("--max-calls", type=_positive, default=40, help="most pairs sent to the LLM")
    p.add_argument("--export", metavar="FILE", help="write the pairs as CSV")
    p.add_argument("--export-audit", metavar="FILE", help="write the LLM calls of this run as JSON")

    p = add("config", cmd_config, "show or save the settings", as_json)
    p.add_argument("--save", metavar="FILE", help="write the changed settings to a file for --config")

    p = add("endpoint", cmd_endpoint, "test the LLM or embedding endpoint", llm, embed, network)
    p.add_argument("kind", choices=("llm", "embedding"))

    add("notes", cmd_notes, "print the build notes: design, data sources, measured accuracy, limits")
    return parser


def main(argv=None):
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        args.func(args, NameMatcher(_build_config(args)))
        sys.stdout.flush()
    except BrokenPipeError:                 # e.g. "| head"
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    except (UsageError, EndpointError, ValueError, OSError) as e:
        print(f"namematch: error: {e}", file=sys.stderr)
        return 2
    return 0
