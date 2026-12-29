import json
import unittest
from pathlib import Path

import namematch
from namematch import Config, NameMatcher
from namematch.metrics import double_metaphone, jaro_winkler
from namematch.resources import samples

DATA = Path(__file__).parent / "data"


class OriginalScores(unittest.TestCase):
    """800 pairs scored by the original JavaScript app."""

    def test_same_scores(self):
        matcher = NameMatcher()
        for a, b, score, decision in json.loads((DATA / "original_scores.json").read_text(encoding="utf-8")):
            with self.subTest(a=a, b=b):
                r = matcher.match(a, b)
                self.assertAlmostEqual(r.score, score, places=7)
                self.assertEqual(r.decision, decision)


class Matching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def decisions(self, expected, pairs):
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, expected)
                self.assertAlmostEqual(self.m.score(a, b), self.m.score(b, a))

    def test_examples(self):
        for a, b, _ in samples()["examples"]:
            with self.subTest(a=a, b=b):
                r = self.m.match(a, b)
                self.assertGreater(r.score, 0.68)
                self.assertIn(r.best.role_a, r.explain())

    def test_match(self):
        self.decisions("match", [
            ("Mohammed Ali", "محمد علي"), ("山田太郎", "Yamada Taro"), ("राम कुमार", "Ram Kumar"), ("김민수", "Min-su Kim"),
            ("Nguyễn Văn An", "An Nguyen"), ("Acme Holdings Ltd", "ACME Holdings Limited"), ("Bob Smith", "Robert Smith")])

    def test_no_match(self):
        self.decisions("no_match", [("John Smith", "Mary Jones"), ("王伟", "Li Na"), ("", "Li Na"), ("!!!", "???"),
            ("罗伯特·勃朗宁", "法布里斯·桑托罗"), ("·", "·")])

    def test_different_characters_are_capped(self):
        r = self.m.match("王伟", "王玮")
        self.assertTrue(r.best.homophones)
        self.assertEqual(r.decision, "review")

    def test_improvements_over_the_original(self):
        self.decisions("match", [
            ("مُحَمَّد عَلِيّ", "محمد علي"),                       # Arabic vowel signs
            ("Ива\u0301нов Пётр", "Иванов Петр"),             # stress mark
            ("García Lopez, Maria", "Maria García Lopez"),    # two-word surname before the comma
            ("John Smith, MBA, PhD", "John Smith"),           # several suffixes
            ("데니스 락티오노프", "데니스 락티오노프")])
        self.assertEqual(self.m.parse("John Smith, Jr.").norm.order, "auto")
        self.assertEqual(self.m.parse("Tun Tun").norm.tokens, ["tun", "tun"])
        self.assertEqual(self.m.parse("데니스 락티오노프").variants[0].tokens[0].text, "deniseu")

    def test_order_hint(self):
        free, forced = self.m.match("Wei Li", "Li Wei"), self.m.match("Wei Li", "Li Wei", "family-first", "family-first")
        self.assertGreater(free.score, forced.score)
        with self.assertRaises(ValueError):
            self.m.match("a", "b", order_a="sideways")

    def test_scoring_does_not_depend_on_earlier_calls(self):
        pairs = [("Trần Văn Thọ", "Ngo Phuong Lan"), ("Ngo Phuong Lan", "Lan Ngo"), ("Bill Gates", "William Gates")]
        warm = [self.m.score(*p) for p in pairs + pairs[::-1]][:3]
        self.assertEqual(warm, [NameMatcher().score(*p) for p in pairs])

    def test_garbage_is_bounded(self):
        self.assertLessEqual(self.m.score("dr " * 3000, "mr " * 3000), 1)
        self.assertEqual(self.m.score("𠂄៖1𠀑𠁗", "𠂄៖1𠀑𠁗"), 1)

    def test_results_are_json_ready(self):
        for a, b in [("Bill Gates", "William H. Gates"), ("Acme Ltd", "Acme GmbH"), ("", "")]:
            json.dumps(self.m.match(a, b).to_dict(trace=True))

    def test_module_level_functions(self):
        self.assertEqual(namematch.score("Wang Wei", "王伟"), namematch.match("Wang Wei", "王伟").score)


class Settings(unittest.TestCase):
    def test_validation(self):
        for bad in ({"threshold": 2}, {"entity_type": "dog"}, {"use_nicknames": 1}, {"nope": 1}, {"grey_low": 0.9}):
            with self.subTest(bad), self.assertRaises(ValueError):
                Config().replace(**bad)

    def test_switches_take_effect(self):
        m = NameMatcher()
        before = m.score("Bill Gates", "William Gates")
        self.assertLess(m.configure(use_nicknames=False).score("Bill Gates", "William Gates"), before)
        self.assertEqual(m.configure(use_nicknames=True).score("Bill Gates", "William Gates"), before)

    def test_parsed_names_are_tied_to_their_settings(self):
        m = NameMatcher()
        p = m.parse("Li Wei")
        self.assertEqual(m.score(p, "Li Wei"), 1)
        with self.assertRaises(ValueError):
            m.configure(use_cantonese=False).match(p, "Li Wei")

    def test_round_trip(self):
        c = Config(threshold=0.8, use_elision=False)
        self.assertEqual(c.changed(), {"threshold": 0.8, "use_elision": False})
        self.assertEqual(Config.from_dict(json.loads(json.dumps(c.to_dict()))), c)


class Metrics(unittest.TestCase):
    def test_jaro_winkler(self):
        self.assertAlmostEqual(jaro_winkler("martha", "marhta"), 0.961111, places=5)
        self.assertEqual(jaro_winkler("", ""), jaro_winkler("abc", "abc"))

    def test_double_metaphone(self):
        self.assertEqual(tuple(double_metaphone("smith")), ("SM0", "XMT"))


if __name__ == "__main__":
    unittest.main()
