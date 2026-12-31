"""Leaves out of the bundled tables what the learned models know without them, and sorts what is left (see tools/README.md).

    python tools/compact_data.py FULL_DATA_DIRECTORY namematch/data [--jobs 4]

FULL_DATA_DIRECTORY holds names.txt.gz, cjk.txt.gz, foreign.txt.gz, spelling.txt.gz and variants.json.gz as the other tools write them.
"""
import argparse
import gzip
import itertools
import json
import sys
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from namematch import resources, spelling                                    # noqa: E402
from namematch.config import Config                                        # noqa: E402
from namematch.similarity import TokenScorer                               # noqa: E402

PER_LETTER = 1.0            # evidence per letter from which the letters alone show that two words are one name
_similar = TokenScorer(Config())._string_similarity


def parts(text):
    """{section: lines}"""
    out = {}
    for line in text.split("\n"):
        if line[:1] == "@":
            current = out.setdefault(line[1:], [])
        elif line:
            current.append(line)
    return out


def join(sections):
    return "\n".join("\n".join(["@" + name, *sorted(lines, key=lambda x: x.split(" ")[0].encode())]) for name, lines in sections.items())


# ------------------------------------------------------------------ classes of spellings

def read_names(text):
    """{spelling: classes}, from the first layout (all spellings, an empty line, all classes) or the present one."""
    keys, empty, ids = text.partition("\n\n")
    rows = zip(keys.split("\n"), ids.split("\n")) if empty else (line.split(" ", 1) for line in text.split("\n") if line)
    return {k: v.split(" ") for k, v in rows}


def far(x, y):
    """Whether neither the letters nor the learned models show that two spellings are one name."""
    if x.isascii() and y.isascii():
        return _similar(x, y, False)[0] < 0.9
    if x.isascii():
        x, y = y, x
    kinds = [spelling.kind_of(w) for w in (x, y)]
    if not kinds[0] or not y.isascii() and (not kinds[1] or kinds[0] == kinds[1]):
        return True
    a = spelling.Piece(kinds[0], spelling.clean(kinds[0], x))
    if y.isascii():
        return spelling.fit(a.kind, a.native, y)[0] < PER_LETTER * len(y)
    b = spelling.Piece(kinds[1], spelling.clean(kinds[1], y))
    return spelling.compare(a, b)[0] < PER_LETTER * max(1, len((a.spellings() or (("xxxx", 0),))[0][0]))


def needed(classes):
    """[(class, its spellings that are far from another one)]"""
    out = []
    for i, names in classes:
        found = set(names) if len(names) > 60 else set()
        for x, y in itertools.combinations(names, 2):
            if not (x in found and y in found) and far(x, y):
                found |= {x, y}
        out.append((i, found))
    return out


def shared(names):
    """Without the classes that have one spelling left."""
    count = Counter(i for v in names.values() for i in v)
    names = {k: [i for i in v if count[i] > 1] for k, v in names.items()}
    return {k: v for k, v in names.items() if v}


def compact_names(text, pool, jobs):
    # words in Han characters and Hangul are never looked up, nor are very short ones (see similarity._pack_keys)
    names = shared({k: v for k, v in read_names(text).items() if len(k) >= (4 if k.isascii() else 3)
                    and unicodedata.name(k[0], "").split(" ")[0] not in ("CJK", "HANGUL")})
    classes = defaultdict(list)
    for k, v in names.items():
        for i in v:
            classes[i].append(k)
    classes = list(classes.items())
    kept = defaultdict(list)
    for part in pool.map(needed, [classes[i:i + 800] for i in range(0, len(classes), 800)]):
        for i, found in part:
            for k in found:
                kept[k].append(i)
    kept, number = shared(kept), {}
    return "\n".join(k + " " + " ".join(sorted((str(number.setdefault(i, len(number))) for i in kept[k]), key=int))
                     for k in sorted(kept, key=str.encode))


# ------------------------------------------------------------------ dictionaries

def compact_japanese(text):
    """Without the names whose readings are among the most probable ones of their characters."""
    data = parts(text)
    characters = {}
    for section in "NR":
        for line in data[section]:
            key, _, value = line.partition(" ")
            characters[section, key] = {s[0]: [(r, int(p)) for r, _, p in (x.partition("=") for x in s[2:].split(","))] for s in value.split(";")}

    def told(line, section, count):
        name, _, readings = line.partition(" ")
        if len(name) > 3:
            return False
        found = {""}
        for i, c in enumerate(name):
            role = "O" if len(name) == 1 else "L" if i == len(name) - 1 else "F"
            options = characters.get((section, c), {}).get(role, ())[:count]
            found = {a + r for a in found for r, _ in options}
        return all(r in found for r in readings.split(","))

    data["G"] = [x for x in data["G"] if not told(x, "N", 4)]
    data["S"] = [x for x in data["S"] if not told(x, "R", 3)]
    return join(data)


def compact_foreign(text):
    """Without the words whose usual spelling the letter models find likely; the Chinese model needs its dictionary whole."""
    data = parts(text)

    def told(kind, line):
        native, _, spellings = line.partition(" ")
        usual = spellings.split(",")[0].partition(":")[0]
        return spelling._letters_fit(kind, spelling.clean(kind, native), usual)[0] > PER_LETTER * len(usual)

    return join({name: [x for x in lines if not told(name.split(" ")[0], x)] if name.endswith(" words") and name != "han words" else lines for name, lines in data.items()})


# ------------------------------------------------------------------ frequent names

def by_rank(text, growth=1.08):
    """Names of about the same rank on one line, in alphabetical order: the exact order says nothing and takes much space."""
    if "\n" in text:
        return text
    names, lines, start = text.split(), [], 0
    while start < len(names):
        end = max(start + 1, int((start + 1) * growth))
        lines.append(" ".join(sorted(names[start:end])))
        start = end
    return "\n".join(lines)


def compact_variants(text):
    data = json.loads(text)
    data.update(surnames=by_rank(data["surnames"]), given=by_rank(data["given"]), known=" ".join(sorted(data["known"].split())),
                weights={k: v for k, v in sorted(data["weights"].items()) if abs(v) >= 0.05})
    return json.dumps(data, separators=(",", ":"))


def use(source):
    """Reads the models from the full tables; they need sorted lines."""
    def read(name):
        text = gzip.decompress((source / (name + ".gz")).read_bytes()).decode("utf-8")
        if name == "names.txt":
            text = "\n".join(k + " " + " ".join(v) for k, v in sorted(read_names(text).items(), key=lambda x: x[0].encode()))
        return (join(parts(text)) if text[:1] == "@" else text).encode("utf-8")

    for module in (resources, spelling):
        module.read_bytes = read


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    out = {}
    use(args.source)
    with ProcessPoolExecutor(args.jobs, initializer=use, initargs=(args.source,)) as pool:
        for name, change in (("names.txt", lambda t: compact_names(t, pool, args.jobs)), ("cjk.txt", compact_japanese), ("foreign.txt", compact_foreign),
                             ("spelling.txt", lambda t: join(parts(t))), ("variants.json", compact_variants)):
            old = (args.source / (name + ".gz")).read_bytes()
            out[name] = gzip.compress(change(gzip.decompress(old).decode("utf-8")).encode("utf-8"), 9, mtime=0)
            print(f"{name}: {len(old)} -> {len(out[name])} bytes", flush=True)
    for name, data in out.items():                      # at the end: the models are needed whole until then
        (args.target / (name + ".gz")).write_bytes(data)


if __name__ == "__main__":
    main()
