import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from namematch.cli import main


def run(*args, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch("sys.stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


class Cli(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name

    def path(self, name, text=None):
        path = os.path.join(self.dir, name)
        if text is not None:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        return path

    def test_match(self):
        code, out, _ = run("match", "陈大文", "Chan Tai Man")
        self.assertEqual(code, 0)
        self.assertIn("0.970  MATCH", out)
        self.assertIn("Stage 4", run("match", "-e", "王伟", "Wang Wei")[1])
        data = json.loads(run("match", "--json", "--adjudicate", "rules", "Smith, Catherine", "Katherine Smyth")[1])
        self.assertEqual(data["adjudication"]["verdict"]["source"], "rule-based adjudicator")

    def test_interactive_match(self):
        _, out, _ = run("match", stdin="Bill Gates | William Gates\nLi Wei\nWei Li\n\n")
        self.assertEqual(out.count("MATCH"), 2)

    def test_settings(self):
        self.assertIn("REVIEW", run("match", "--threshold", "0.99", "Li Wei", "Wei Li")[1])
        path = self.path("c.json")
        run("config", "--set", "threshold=0.99", "--set", "use_elision=off", "--save", path)
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"threshold": 0.99, "use_elision": False})
        self.assertIn("REVIEW", run("match", "--config", path, "Li Wei", "Wei Li")[1])

    def test_errors(self):
        for args in (["match", "one"], ["match", "a", "b", "--set", "x=1"], ["match", "a", "b", "--set", "threshold=hi"],
                     ["evaluate", self.path("missing.csv")], ["endpoint", "llm", "--llm-url", "ftp://x"]):
            with self.subTest(args):
                code, _, err = run(*args)
                self.assertEqual(code, 2)
                self.assertIn("error:", err)

    def test_batch(self):
        text = 'id,name_a,name_b\n1,Li Wei,李伟\n2,"Smith, J",Mary Jones\n'
        rows = list(csv.DictReader(io.StringIO(run("batch", "-", stdin=text)[1])))
        self.assertEqual([(r["id"], r["decision"]) for r in rows], [("1", "match"), ("2", "no_match")])
        lines = run("batch", self.path("p.csv", text), "--json")[1].splitlines()
        self.assertEqual(json.loads(lines[0])["score"], 1)
        out = self.path("out.csv")
        run("batch", self.path("q.csv", "Li Wei,Wei Li\n"), "-o", out)
        with open(out, encoding="utf-8") as fh:
            self.assertTrue(fh.readline().startswith("name_a,name_b,score"))

    def test_screen(self):
        self.assertIn("Muhammad Al-Khatib", run("screen", "Mohamed Khatib")[1])
        path = self.path("l.csv", 'uid,name\n7,"Gates, William"\n8,Jane Roe\n')
        hit = json.loads(run("screen", "Bill Gates", "--list", path, "--json", "--top", "1")[1])["hits"][0]
        self.assertEqual(hit["record"]["uid"], "7")
        self.assertIn("Jane Roe", run("screen", "--list", self.path("l.txt", "Jane Roe\n"), stdin="Jane Row\n")[1])

    def test_other_commands(self):
        for args in (["examples"], ["parse", "王伟 (Wang Wei)"], ["config"], ["notes"], ["benchmark", "--generate", "200"],
                     ["evaluate", "--scale", "0.2", "--bootstrap", "--errors", "both", "--train-meta", "--adjudicate", "rules"],
                     ["evaluate", "tamga", "--json"]):
            with self.subTest(args):
                code, out, err = run(*args)
                self.assertEqual(code, 0, err)
                self.assertTrue(out)

    def test_export_and_reimport(self):
        path = self.path("g.csv")
        run("evaluate", "--scale", "0.2", "--no-chart", "--export", path)
        code, out, _ = run("evaluate", path, "--calibrate", "--save-config", self.path("c.json"))
        self.assertEqual(code, 0)
        self.assertIn("other half", out)
        self.assertEqual(run("match", "a", "b", "--config", self.path("c.json"))[0], 0)


if __name__ == "__main__":
    unittest.main()
