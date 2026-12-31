import hashlib
import io
import json
import os
import tempfile
import unittest

from namematch import Evaluation, LabelledPair, MetaClassifier, NameMatcher, load_pairs
from namematch import evaluation as ev
from namematch.golden import generate_golden, generate_names
from namematch.index import benchmark


def digest(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False).encode()).hexdigest()


class Generators(unittest.TestCase):
    """The generators reproduce the output of the original app."""

    def test_golden(self):
        self.assertEqual(digest([[p.a, p.b, p.label, p.category] for p in generate_golden(42)]),
                         "50394fdb36815a34146ccc3a709461c256ffe61c82b0d483655a6e34fb79f3cd")

    def test_names(self):
        self.assertEqual(digest(generate_names(3000, 99)),
                         "f7b1f063b56787dc1f85f272a86477d318fcde6981d42a43cec86eb2e7935370")


class Measures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ev = Evaluation(NameMatcher(), ev.tamga_sample())

    def test_accuracy_does_not_regress(self):
        self.assertGreaterEqual(self.ev.at().f1, 0.979)
        # four pairs are labelled as one person although a surname or first name is another one (Ivan Osipov, Ivan Spiridonov);
        # they rank among the strangers since version 1.3, and lower since 1.6, which scores names in two scripts higher
        other_names = {"Erkin Mademilova", "Anna Vladimirovna Kulashova", "Ivan Spiridonov", "Vladimir Alexeyev"}
        rows = [(r.score, r.pair.label) for r in self.ev.rows]
        named = [(r.score, r.pair.label) for r in self.ev.rows if not (r.pair.label and r.pair.b in other_names)]
        self.assertEqual(len(rows) - len(named), 4)
        self.assertGreaterEqual(ev.ranking(rows)["auc"], 0.990)
        self.assertGreaterEqual(ev.ranking(named)["auc"], 0.9985)
        golden = Evaluation(NameMatcher(), generate_golden(42))
        self.assertGreaterEqual(golden.at().f1, 0.978)
        wikidata = Evaluation(NameMatcher(), ev.wikidata_sample())
        self.assertGreaterEqual(wikidata.at().f1, 0.965)

    def test_parallel_scoring_is_identical(self):
        parallel = Evaluation(self.ev.matcher, ev.tamga_sample(), jobs=2)
        self.assertEqual([r.score for r in parallel.rows], [r.score for r in self.ev.rows])

    def test_ranking(self):
        r = ev.ranking([(0.9, 1), (0.8, 0), (0.7, 1), (0.1, 0)])
        self.assertAlmostEqual(r["auc"], 0.75)
        self.assertIsNone(ev.ranking([(0.9, 1)]))

    def test_wilson(self):
        low, high = ev.wilson(8, 10)
        self.assertAlmostEqual(low, 0.4902, places=3)
        self.assertAlmostEqual(high, 0.9433, places=3)

    def test_intervals_contain_the_estimate(self):
        m = self.ev.at()
        for name, (low, high) in {**self.ev.bootstrap(resamples=100), **self.ev.intervals()}.items():
            if hasattr(m, name):
                self.assertTrue(low <= getattr(m, name) <= high)

    def test_errors_and_categories(self):
        m = self.ev.at()
        self.assertEqual((len(self.ev.errors("fn")), len(self.ev.errors("fp"))), (m.fn, m.fp))
        self.assertEqual(sum(c["n"] for c in self.ev.by_category()), 600)

    def test_calibration(self):
        c = self.ev.calibrate(powers=(4, 6))
        self.assertIn(c["sharpness"], (4, 6))
        self.assertGreater(c["held_out"].f1, 0.95)

    def test_classifier(self):
        model, report = self.ev.train_classifier()
        self.assertGreater(report["meta_classifier"].f1, 0.93)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "model.json")
            model.save(path)
            again = MetaClassifier.load(path)
        r = self.ev.matcher.match("Li Wei", "Wei Li")
        self.assertEqual(again.predict_result(r), model.predict_result(r))
        with self.assertRaises(ValueError):
            MetaClassifier.train([[1.0]], [1])

    def test_rule_adjudication(self):
        r = self.ev.adjudicate()
        self.assertEqual(r["judged"], r["grey_zone"])
        self.assertLessEqual(r["overrides_correct"], r["overrides"])


class Files(unittest.TestCase):
    def test_csv_round_trip(self):
        pairs = [LabelledPair('Smith, "Bob"', "王伟", 1, "x", "a\nb"), LabelledPair("A", "B", 0, "y", "")]
        out = io.StringIO()
        ev.write_pairs(pairs, out)
        self.assertEqual([(p.a, p.b, p.label, p.category, p.note) for p in ev.parse_csv("\ufeff" + out.getvalue())],
                         [(p.a, p.b, p.label, p.category, p.note) for p in pairs])

    def test_variants(self):
        self.assertEqual(ev.parse_csv("Li Wei,Wei Li,1\n")[0].label, 1)
        self.assertEqual(ev.parse_csv("label\tb\ta\nno\tX\tY\n")[0], LabelledPair("Y", "X", 0, id=0))
        with self.assertRaises(ValueError):
            ev.parse_csv("a,b,label\nx,y,maybe\n")

    def test_jsonl(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{"name_a":"A","name_b":"B","same_entity":true,"phenomena":["script:x","typo"]}\nbroken\n'
                         '{"a":"C","b":"D","label":0}\n')
            self.assertEqual([(p.a, p.label, p.category) for p in load_pairs(path)], [("A", 1, "typo"), ("C", 0, "negative")])


class Index(unittest.TestCase):
    def test_search(self):
        index = NameMatcher().index(["Muhammad Al-Khatib", "王伟明", "Jane Roe"])
        index.add("William Gates", {"id": 7})
        self.assertEqual(index.search("Wang Weiming").hits[0].name, "王伟明")
        hit = index.search("Bill Gates", min_score=0.85).hits[0]
        self.assertEqual((hit.id, hit.meta, hit.decision), (3, {"id": 7}, "match"))
        self.assertEqual(index.search("zzzz").hits, [])
        self.assertEqual(len(index.brute_force("zzzz").hits), 4)

    def test_blocking_finds_what_brute_force_finds(self):
        result = benchmark(NameMatcher().index(generate_names(400)), 6)
        self.assertEqual(result["top1_agreement"], 1)
        self.assertGreaterEqual(result["recall_top10"], 0.75)      # the rest are weak hits through a shared initial


if __name__ == "__main__":
    unittest.main()
