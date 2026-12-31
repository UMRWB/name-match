"""Stress test: disguised names, false alarms in long lists, size, broken input and load.  The README quotes its results.

    python tools/stress.py PART names.txt [people.json] [--sample N] [--size N]

PART          what it does
disguise      changes real names in 30 ways (typos, initials, look-alike letters ...) and counts how many are still found
alarms        looks up people who are not in the list and counts those that raise an alarm; needs people.json
scale         builds lists of growing size: time, memory, time per search
broken        random and hostile text: errors, scores outside 0 to 1, a score that depends on the order, slow pairs
load          many comparisons in one process: speed, memory growth, threads

names.txt has one name per line; people.json is a list of [name to look up, its other spelling or null] of people that are not in names.txt.
"""
import argparse
import json
import random
import sys
import threading
import time
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from namematch import NameMatcher                                          # noqa: E402

LOOKALIKE = str.maketrans("aceopxyiABCEHKMOPTX", "асеорхуіАВСЕНКМОРТХ")      # Cyrillic
KEYS = {a: b for row in ("qwertyuiop", "asdfghjkl", "zxcvbnm") for a, b in zip(row, row[1:] + row[-2])}
VOWELS = "aeiou"


# ------------------------------------------------------------------ disguises

def _letter(name, rng):
    """Position of a letter inside a word: neither its first nor a sign."""
    spots = [i for i in range(1, len(name)) if name[i].isalpha() and name[i - 1].isalpha()]
    return rng.choice(spots)


def _typo(name, rng, kind=None):
    i, kind = _letter(name, rng), kind or rng.choice(("swap", "drop", "double", "key"))
    c = name[i]
    if kind == "swap" and i + 1 < len(name) and name[i + 1].isalpha():
        return name[:i] + name[i + 1] + c + name[i + 2:]
    if kind == "drop":
        return name[:i] + name[i + 1:]
    if kind == "key":
        return name[:i] + KEYS.get(c.lower(), "e") + name[i + 1:]
    return name[:i] + c + name[i:]


def _words(change):
    return lambda name, rng: change(name.split(), rng)


def _replace(name, pairs):
    for a, b in pairs:
        name = name.replace(a, b)
    return name


DISGUISES = {
    "unchanged": lambda n, r: n,
    "UPPER CASE": lambda n, r: n.upper(),
    "lower case": lambda n, r: n.lower(),
    "Surname, First name": _words(lambda w, r: w[-1] + ", " + " ".join(w[:-1])),
    "surname first, no comma": _words(lambda w, r: " ".join(w[-1:] + w[:-1])),
    "accents removed": lambda n, r: "".join(c for c in unicodedata.normalize("NFD", n) if not unicodedata.combining(c)),
    "title and suffix added": lambda n, r: f"Dr. {n} Jr.",
    "extra spaces and punctuation": lambda n, r: "  " + n.replace(" ", " .  ") + " ;",
    "full-width letters": lambda n, r: "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in n),
    "invisible characters inside": lambda n, r: "\u200b".join(n),
    "one typo": _typo,
    "two typos": lambda n, r: _typo(_typo(n, r), r),
    "three typos": lambda n, r: _typo(_typo(_typo(n, r), r), r),
    "first letter of the surname wrong": _words(lambda w, r: " ".join(w[:-1] + [KEYS.get(w[-1][0].lower(), "e").upper() + w[-1][1:]])),
    "scan errors (m=rn, l=1, o=0)": lambda n, r: _replace(n, (("m", "rn"), ("l", "1"), ("o", "0"))),
    "first name as initial": _words(lambda w, r: " ".join([w[0][0] + "."] + w[1:])),
    "middle name added": _words(lambda w, r: " ".join(w[:1] + [r.choice(("James", "Maria", "Lee", "Andrei"))] + w[1:])),
    "second surname added": lambda n, r: n + "-" + r.choice(("Carter", "Lopez", "Fischer", "Novak")),
    "first name missing": _words(lambda w, r: " ".join(w[1:])),
    "surname missing": _words(lambda w, r: " ".join(w[:-1])),
    "no spaces": lambda n, r: n.replace(" ", ""),
    "space inside the surname": _words(lambda w, r: " ".join(w[:-1] + [w[-1][:len(w[-1]) // 2], w[-1][len(w[-1]) // 2:]])),
    "s p a c e d": lambda n, r: " ".join(n.replace(" ", "")),
    "d.o.t.s": lambda n, r: ".".join(n.replace(" ", "")),
    "cut off after 12 characters": lambda n, r: n[:12],
    "vowels removed": _words(lambda w, r: " ".join(x[0] + "".join(c for c in x[1:] if c.lower() not in VOWELS) for x in w)),
    "Cyrillic look-alike letters": lambda n, r: n.translate(LOOKALIKE),
    "one Cyrillic look-alike letter": lambda n, r: next((n[:i] + c.translate(LOOKALIKE) + n[i + 1:] for i, c in enumerate(n) if c != c.translate(LOOKALIKE)), n),
    "digits for letters (4, 3, 1, 0)": lambda n, r: _replace(n, (("a", "4"), ("e", "3"), ("i", "1"), ("o", "0"))),
    "wrong encoding (Ã© for é)": lambda n, r: n.encode("utf-8").decode("cp1252", "replace"),
    "words of the name backwards": _words(lambda w, r: " ".join(x[::-1] for x in w)),
}


def _scores(pairs):
    m = NameMatcher()
    return [m.score(a, b) for a, b in pairs]


def score_all(pairs, jobs=4):
    with ProcessPoolExecutor(jobs) as pool:
        return [s for part in pool.map(_scores, [pairs[i:i + 200] for i in range(0, len(pairs), 200)]) for s in part]


def disguise(names, args):
    rng = random.Random(5)
    plain = [n for n in names if n.isprintable() and 2 <= len(n.split()) <= 3 and all(len(w) > 2 for w in n.split()) and "," not in n
             and all(ord(c) < 0x250 for c in n)]
    accents = [n for n in plain if not n.isascii()]
    chosen = rng.sample(plain, args.sample)
    rows, pairs = {}, []
    for title, change in DISGUISES.items():
        base = rng.sample(accents, min(args.sample, len(accents))) if "accent" in title or "encoding" in title else chosen
        made = [(n, x) for n, x in ((n, change(n, rng)) for n in base) if x != n or title == "unchanged"]      # e.g. a name without an m
        rows[title] = (len(pairs), len(made), made[0])
        pairs += made
    scores = score_all(pairs)
    print("| Change | Example | Match | Review | Missed |\n|---|---|---|---|---|")
    for title, (start, count, example) in rows.items():
        part = scores[start:start + count]
        hit, seen = sum(s >= 0.85 for s in part), sum(s >= 0.65 for s in part)
        print(f"| {title} | {example[1]!r} | {hit / count:.1%} | {(seen - hit) / count:.1%} | {1 - seen / count:.1%} |")


# ------------------------------------------------------------------ lists

def _memory():
    """Memory of this process in MB (Linux only)."""
    try:
        return int(Path("/proc/self/statm").read_text().split()[1]) * 4096 / 1e6
    except OSError:
        return float("nan")


_index = None


def _look_up(queries):
    out = []
    for q in queries:
        start = time.perf_counter()
        hits = _index.search(q, 10).hits
        out.append((time.perf_counter() - start, [(h.name, h.score) for h in hits]))
    return out


def alarms(names, args):
    """People who are not in the list, for lists of growing size; then the same people with their other spelling put into it."""
    people = random.Random(6).sample(json.loads(Path(args.people).read_text(encoding="utf-8")), args.sample)
    base, asked = list(dict.fromkeys(names))[:args.size], [a for a, _ in people]
    single = lambda n: len(n.split()) < 2 and n.isalpha()
    print("| Names in the list | Match | Match, both names of two or more words | Score from 0.90 | from 0.95 | Match or review | Matches per search |\n|---|---|---|---|---|---|---|")
    for size in [n for n in (1000, 10_000) if n < len(base)] + [len(base)]:
        found, hits = _search_all(base[:size], asked), []
        for limit, short in ((0.85, True), (0.85, False), (0.9, True), (0.95, True), (0.65, True)):
            hits.append([[(n, s) for n, s in h if s >= limit and (short or not single(n) and not single(a))] for a, (_, h) in zip(asked, found)])
        print(f"| {size:,} | " + " | ".join(f"{sum(map(bool, h)) / len(asked):.0%}" for h in hits) + f" | {sum(map(len, hits[0])) / len(asked):.2f} |", flush=True)
    print("examples:", *[(a, h[0]) for a, h in zip(asked, hits[1]) if h][:25], sep="\n  ")
    found = _search_all(base + [b for _, b in people if b], asked)
    ranks = [next((s for n, s in h if n == b), 0.0) for (_, b), (_, h) in zip(people, found) if b]
    print(f"other spelling added to the list of {len(base):,}: match {sum(s >= 0.85 for s in ranks) / len(ranks):.1%}, review "
          f"{sum(0.65 <= s < 0.85 for s in ranks) / len(ranks):.1%}, not found {sum(s < 0.65 for s in ranks) / len(ranks):.1%}; "
          f"{1000 * sum(t for t, _ in found) / len(found):.0f} ms per search")


def _search_all(listed, asked):
    global _index
    _index = NameMatcher().index(listed)
    with ProcessPoolExecutor(4) as pool:                              # needs fork: the workers inherit the list
        return [r for part in pool.map(_look_up, [asked[i:i + 10] for i in range(0, len(asked), 10)]) for r in part]


def scale(names, args):
    names = list(dict.fromkeys(names))
    rng, m, limit = random.Random(7), NameMatcher(), min(args.size, len(set(names)))
    index, taken = m.index([]), 0
    m.score("Ivan Ivanov", "Иван Иванов")
    before = _memory()
    print("| Names | Built in | Memory | Search, median | 95% | Slowest |\n|---|---|---|---|---|---|")
    spent = 0.0
    for size in [n for n in (1000, 10_000, 100_000) if n < limit] + [limit]:
        start = time.perf_counter()
        for n in names[taken:size]:
            index.add(n)
        spent, taken = spent + time.perf_counter() - start, size
        used, times = _memory() - before, []
        for q in rng.sample(names, args.sample):
            start = time.perf_counter()
            index.search(q, 10)
            times.append(1000 * (time.perf_counter() - start))
        times.sort()
        print(f"| {size:,} | {spent:.0f} s | {used:.0f} MB | {times[len(times) // 2]:.0f} ms | {times[len(times) * 95 // 100]:.0f} ms | {times[-1]:.0f} ms |", flush=True)


# ------------------------------------------------------------------ broken input

BLOCKS = ((0x20, 0x7f), (0xa0, 0x250), (0x300, 0x370), (0x370, 0x530), (0x530, 0x700), (0x900, 0xd80), (0xd80, 0x1000), (0x1000, 0x1400), (0x1e00, 0x2070),
          (0x3000, 0x3200), (0x4e00, 0x9fff), (0xac00, 0xd7a4), (0xf900, 0xffff), (0x1f300, 0x1f600), (0x20000, 0x20100), (0, 0x20), (0xd800, 0xe000))

HOSTILE = {
    "10,000 letters": ("a" * 10_000, "b" * 10_000), "2,000 words": ("ab " * 2000, "cd " * 1999), "300 different words":
    (" ".join(f"n{i:x}abc" for i in range(300)), " ".join(f"m{i:x}abd" for i in range(300))), "1,000 Chinese characters": ("王伟明" * 333, "Wang " * 100),
    "1,000 Cyrillic letters": ("щюж" * 333, "shchyuzh" * 100), "1,000 Hangul syllables": ("김민수" * 333, "kim" * 100), "1,000 Hindi letters": ("राम" * 333, "ram " * 100),
    "1,000 Arabic letters": ("محمد" * 250, "muhammad" * 100), "1,000 Thai letters": ("สมชาย" * 200, "somchai" * 100),
    "5,000 brackets": ("(" * 5000, ")" * 5000), "5,000 titles": ("dr " * 5000, "mr " * 5000), "5,000 commas": ("a," * 5000, "b," * 5000),
    "5,000 combining marks": ("e" + "\u0301" * 5000, "e"), "100,000 spaces": (" " * 100_000 + "a", "b"), "5,000 hyphens": ("a-" * 5000, "b"),
    "5,000 initials": ("a. " * 5000, "b. " * 5000), "one million letters": ("a" * 10**6, "b" * 10**6), "one million Cyrillic letters": ("щ" * 10**6, "q" * 10**6),
}


def _broken(job):
    seed, seconds, words = job
    rng, m = random.Random(seed), NameMatcher()

    def text():
        if rng.random() < 0.5:
            block = rng.choice(BLOCKS)
            return "".join(chr(rng.randrange(*rng.choice((block, block, (0x20, 0x7f), rng.choice(BLOCKS))))) for _ in range(rng.randrange(14)))
        return rng.choice((" ", " ", "-", "·", ", ")).join(rng.choice(words) for _ in range(rng.randrange(1, 6)))

    count, errors, outside, uneven, self_low, slowest, end = 0, {}, 0, [], [], (0.0, "", ""), time.time() + seconds
    while time.time() < end:
        a, b = text(), text()
        if rng.random() < 0.3:
            b = a[:rng.randrange(len(a) + 1)] + " " + b
        count += 1
        try:
            start = time.perf_counter()
            x = m.match(a, b)
            slowest = max(slowest, (time.perf_counter() - start, a, b))
            x.explain()
            json.dumps(x.to_dict(trace=True))
            y = m.score(b, a)
            outside += not 0 <= x.score <= 1
            if abs(x.score - y) > 1e-9:
                uneven.append((a, b, x.score, y))
            if m.parse(a).norm.clean and m.score(a, a) < 1:
                self_low.append(a)
        except Exception as e:                                         # every kind of error is a finding
            errors.setdefault(f"{type(e).__name__}: {e}"[:90], (a, b))
    return count, errors, outside, uneven, self_low, slowest


def broken(names, args):
    words = [w for n in random.Random(3).sample(names, 5000) for w in n.split()]
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(_broken, [(s, 40, words) for s in range(4)]))
    print(f"{sum(p[0] for p in parts):,} random pairs: errors {[e for p in parts for e in p[1].items()]}, scores outside 0 to 1: {sum(p[2] for p in parts)}, "
          f"order matters: {sum(len(p[3]) for p in parts)}, a name does not match itself: {sum(len(p[4]) for p in parts)}, slowest {max(p[5] for p in parts)}")
    print(*[u for p in parts for u in p[3]][:8], *[u for p in parts for u in p[4]][:4], sep="\n  ")
    m = NameMatcher()
    m.score("王伟", "Wang Wei"), m.score("Иван", "محمد")
    for title, (a, b) in HOSTILE.items():
        start = time.perf_counter()
        try:
            result = f"{m.score(a, b):.2f}"
        except Exception as e:
            result = f"{type(e).__name__}: {str(e)[:80]}"
        print(f"  {title}: {time.perf_counter() - start:.2f} s, {result}", flush=True)


# ------------------------------------------------------------------ load

def load(names, args):
    rng, m = random.Random(9), NameMatcher()
    base, count = _memory(), 0
    start = time.perf_counter()
    while count < args.size:
        for _ in range(args.size // 5):
            m.score(rng.choice(names), rng.choice(names))
        count += args.size // 5
        print(f"  {count:,} different pairs: {(time.perf_counter() - start) / count * 1000:.2f} ms per pair, memory +{_memory() - base:.0f} MB", flush=True)
    pairs = [(rng.choice(names), rng.choice(names)) for _ in range(800)]
    alone = [NameMatcher().score(*p) for p in pairs]
    shared, wrong = NameMatcher(), []

    def work():
        try:
            wrong.extend(p for p, s in zip(pairs, alone) if shared.score(*p) != s)
        except Exception as e:
            wrong.append(repr(e))

    threads = [threading.Thread(target=work) for _ in range(8)]
    start = time.perf_counter()
    [t.start() for t in threads]
    [t.join() for t in threads]
    print(f"  8 threads with one matcher, 6,400 comparisons: {len(wrong)} differ from a single thread ({time.perf_counter() - start:.1f} s) {wrong[:3]}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", choices=("disguise", "alarms", "scale", "broken", "load"))
    p.add_argument("names", type=Path)
    p.add_argument("people", nargs="?")
    p.add_argument("--sample", type=int, default=300, help="names changed, or queries")
    p.add_argument("--size", type=int, default=10_000, help="longest list, or number of comparisons")
    args = p.parse_args()
    names = [n for n in args.names.read_text(encoding="utf-8").splitlines() if n.strip()]
    globals()[args.part](names, args)


if __name__ == "__main__":
    main()
