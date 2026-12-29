"""Compiles the organisation vocabulary of rigour (MIT, OpenSanctions) into namematch/data/organisations.json.gz.

    python tools/build_organisation_data.py /path/to/rigour/resources/names
"""
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from namematch.organisation import words_of                                # noqa: E402

SKIP = {"jr", "sr", "esq", "socalled", "special", "one", "private", "public"}
#: words that are too short or too common as ordinary name words
NOT_CONCEPTS = {"ev", "dom", "hus", "casa", "rob", "ken", "eng"}


def value_of(line):
    text = line.split("- ", 1)[1]
    text = re.sub(r"\s+#.*$", "", text).strip()
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'" else text


def legal_forms(path):
    forms, display, generic, aliases = {}, "", "", []

    def flush():
        for alias in aliases + [display]:
            key = " ".join(words_of(alias))
            if key:
                forms.setdefault(key, f"{display}|{generic}")
    for line in open(path, encoding="utf-8"):
        s = line.strip()
        if s.startswith("- display:"):
            flush()
            display, generic, aliases = re.sub(r"\s+#.*$", "", s.split(":", 1)[1]).strip().strip("\"'"), "", []
        elif s.startswith("generic:"):
            generic = s.split(":", 1)[1].split("#")[0].strip().strip("\"'-")
        elif s.startswith("- ") and display:
            aliases.append(value_of(line))
    flush()
    return forms


def concepts(path):
    out, section, name = {}, "", ""
    for line in open(path, encoding="utf-8"):
        s = line.rstrip()
        if re.match(r"^\w+:", s):
            section = s.split(":")[0]
        elif section in ("org_symbols", "org_domains") and re.match(r"^  \w+:", s):
            name = s.strip().split(":")[0]
        elif section in ("org_symbols", "org_domains") and s.strip().startswith("- ") and name not in SKIP:
            words = words_of(value_of(line))
            key = " ".join(words)
            if key and key not in NOT_CONCEPTS and len(key) > (1 if not key.isascii() else 2) or key == "co":
                out.setdefault(key, name)
    return out


def main(folder):
    folder = Path(folder)
    old = json.loads(gzip.open(ROOT / "namematch/data/core.json.gz", "rt", encoding="utf-8").read())["org"]["forms"]
    forms = legal_forms(folder / "org_types.yml")
    for form in filter(None, old.split("|")):
        forms.setdefault(" ".join(words_of(form)), "|")
    symbols = concepts(folder / "symbols.yml")
    data = json.dumps({"forms": forms, "concepts": symbols}, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    target = ROOT / "namematch/data/organisations.json.gz"
    target.write_bytes(gzip.compress(data.encode("utf-8"), 9, mtime=0))
    print(len(forms), "legal forms,", len(symbols), "words,", target.stat().st_size, "bytes")


if __name__ == "__main__":
    main(sys.argv[1])
