import json
import unittest
from pathlib import Path

import namematch
from namematch import Config, NameMatcher
from namematch.foreign import likely_spellings, model_score
from namematch.metrics import double_metaphone, jaro_winkler
from namematch.resources import samples

DATA = Path(__file__).parent / "data"


class OriginalDecisions(unittest.TestCase):
    """800 pairs scored by the original JavaScript app: decisions only change where that is intended."""

    CHANGED = {
        ("एस.सी. मारक", "S.C. Marak"): "match",                              # initials were taken for a company form
        ("ਕੈਖੁਸਰੋ ਦਾਦਾਭਾਈ ਸੇਠਨਾ", "K. D. Sethna"): "match",
        ("ஏ. இலட்சுமணசுவாமி முதலியார்", "A. G. Mohan"): "review",
        ("歐陽志明", "Wang Weiming"): "review",
        ("オスカー・フェルツマン", "Vladimir Feltsman"): "review",              # the learned models are a little more lenient
        ("金·比兹利", "Kim Wilde"): "no_match",                                # other people: every character is weighed now
    }

    def test_same_decisions(self):
        matcher = NameMatcher()
        for a, b, _, decision in json.loads((DATA / "original_scores.json").read_text(encoding="utf-8")):
            with self.subTest(a=a, b=b):
                self.assertEqual(matcher.match(a, b).decision, self.CHANGED.get((a, b), decision))


class LearnedTransliteration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def check(self, expected, pairs):
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision == "match", expected)
                self.assertAlmostEqual(self.m.score(a, b), self.m.score(b, a))

    def test_foreign_names(self):
        self.check(True, [
            ("Simon Callow", "سايمون كالو"), ("Petey Greene", "بيتي جرين"), ("Winston Churchill", "וינסטון צ'רצ'יל"),
            ("Shinichi Nakajima", "Синъити Накадзима"), ("Robert Plant", "로버트 플랜트"), ("Lu Xun", "루쉰"),
            ("Sima Xiangru", "사마상여"), ("Mitsuo Setoyama", "瀨戶山三男"), ("Katsumi Matsumura", "松村胜美"),
            ("Kim Ok-gyun", "金玉均"), ("Zaur Jafarov", "Zaur Cəfərov"), ("Otabek Kholmatov", "Otabek Xolmatov")])

    def test_other_people(self):
        self.check(False, [
            ("Simon Callow", "بيتي جرين"), ("Winston Churchill", "סיימון קאלו"), ("Aliaksandr Martynovich", "Аляксандр Гурыновіч"),
            ("Kim Kyung-jin", "강금실"), ("George Bush", "마이클 잭슨")])

    def test_one_wrong_syllable_is_not_averaged_away(self):
        right = model_score("cyrl", "гурыновіч", "hurynovich")
        self.assertGreater(right, model_score("cyrl", "гурыновіч", "martynovich") + 1)

    def test_likely_spellings(self):
        self.assertIn("simon", likely_spellings("arab", "سيمون"))

    def test_search_finds_unseen_native_spellings(self):
        index = self.m.index(["Simon Callow", "Petey Greene", "Winston Churchill", "Minsk Wheel Tractor Plant JSC"])
        for query, name in (("وينستون تشرشل", "Winston Churchill"), ("Минский завод колесных тягачей", "Minsk Wheel Tractor Plant JSC")):
            self.assertEqual(index.search(query, top=1).hits[0].name, name)


class ChineseNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def test_dialects(self):
        for a, b in [("Quah Kim Song", "柯金松"), ("Tay Eng Soon", "郑永顺"), ("Ong Teng Cheong", "王鼎昌"),
                     ("Goh Chok Tong", "吴作栋"), ("Lee Hsien Loong", "李顯龍"), ("Chan Kong Sang", "陳港生"),
                     ("Patrick Wong Chun Sing", "黃俊升")]:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, "match")
                self.assertEqual(self.m.score(a, b), self.m.score(b, a))

    def test_unseen_dialect_spelling_is_left_to_a_person(self):
        self.assertEqual(self.m.match("Khaw Boon Wan", "许文远").decision, "review")       # Khaw = 许 is not in the training names

    def test_western_names(self):
        for a, b in [("William Gladstone", "威廉·格萊斯頓"), ("Emmanuel Macron", "馬克龍"), ("Donald Trump", "唐納德·川普"),
                     ("Angela Merkel", "安格拉·默克爾")]:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, "match")

    def test_other_people(self):
        for a, b in [("Lee Kuan Yew", "李顯龍"), ("Tan Ah Kow", "陈嘉庚"), ("Li Wei", "王伟"),
                     ("Kim Wilde", "金·比兹利")]:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, "no_match")

    def test_a_shared_surname_is_not_enough(self):
        # Sandy Lam is 林憶蓮, but nothing in the names says so: Peter Lam would score the same
        r = self.m.match("Sandy Lam", "林憶蓮")
        self.assertLessEqual(r.score, 0.6)
        self.assertTrue(any("nothing links the given names" in n for n in r.best.notes))

    def test_surnames_that_are_also_legal_forms(self):
        for name in ("Ong Teng Cheong", "Ngo Dinh Diem", "Chan Chun-pao", "ONG TENG CHEONG"):
            self.assertFalse(self.m.parse(name).is_organisation, name)
        self.assertTrue(self.m.parse("PAO Rosneft").is_organisation)

    def test_switch(self):
        self.assertLess(NameMatcher(use_chinese_model=False).score("Quah Kim Song", "柯金松"), 0.65)

    def test_search_knows_dialect_and_western_spellings(self):
        index = self.m.index(["Nguyễn Thị Duệ", "Quah Kim Song", "Paweł Pawlikowski", "Pierre Valentin", "Wang Wei"])
        for query, name in (("柯金松", "Quah Kim Song"), ("阮氏睿", "Nguyễn Thị Duệ"), ("华朗廷", "Pierre Valentin")):
            self.assertEqual(index.search(query, top=1).hits[0].name, name)

    def test_odd_input(self):
        for text in ("·", "王", "王·", "·王·", "李" * 500, "王 A.", "陛下", "王伟·"):
            for other in ("W", "Wang", "-", "a-b " * 200):
                self.assertTrue(0 <= self.m.score(text, other) <= 1)


class NumbersAndEpithets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def test_numbers(self):
        for text, expected in [
                ("Louis XVI", (16, True)), ("Henry III, Margrave of Meissen", (3, True)), ("하랄 3세", (3, True)),
                ("约翰四世·拉斯卡里斯", (4, True)), ("ハインリヒ3世", (3, True)), ("ولدمر الثاني", (2, True)),
                ("ולדמר השני, מלך דנמרק", (2, True)), ("John Smith Jr.", (2, True)), ("Kumar V", (5, False)),
                ("Malcolm X", (0, False)), ("Xi Jinping", (0, False)), ("JINPING XI", (0, False)), ("Vi Nguyen", (0, False))]:
            with self.subTest(text):
                n = self.m.parse(text).norm
                self.assertEqual((n.number, n.number_certain), expected)

    def test_scores(self):
        for a, b, expected in [
                ("Charles VIII of France", "샤를 8세", "match"), ("Charles VIII of France", "샤를 7세", "no_match"),
                ("Louis XV", "Louis XVI", "no_match"), ("John Smith Jr.", "John Smith Sr.", "no_match"),
                ("Mary Herbert, Countess of Pembroke", "メアリー・ハーバート", "match"), ("Hooker, Earl", "Earl Hooker", "match"),
                ("Maria of Antioch", "Maria Lopez", "no_match")]:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, expected)

    def test_switch(self):
        self.assertGreater(NameMatcher(use_epithets=False).score("Louis XV", "Louis XVI"), 0.6)


class Conflicts(unittest.TestCase):
    def test_conflicts(self):
        m = NameMatcher()
        for a, b in [("Ahmad bin Hasan al-Ubaidi", "Hasan bin Ahmad al-Ubaidi"), ("Aaron A. Wendt", "Josh A. Wendt"),
                     ("Saif-al-Din Fulayyih Hassan Taha al-Mosuli", "Saif-al-Din Fulayyih Hassan Taha al-Rawi"),
                     ("Kaiyo Maru No. 8", "Kaiyo Maru No. 9")]:
            with self.subTest(a=a, b=b):
                self.assertNotEqual(m.match(a, b).decision, "match")
                self.assertGreater(m.configure(use_conflicts=False).score(a, b), m.configure(use_conflicts=True).score(a, b))
        self.assertEqual(m.match("Ahmad bin Hasan al-Ubaidi", "Ahmed ibn Hassan al-Ubaidi").decision, "match")
        self.assertNotEqual(m.match("Yard No. 9918779 Zvezda", "YARD NO. 455 IRAN MARINE").decision, "match")
        self.assertEqual(m.match("I9or Sech1n", "Igor Sechin").decision, "match")


class Organisations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def test_match(self):
        for a, b in [("Минский Завод Колесных Тягачей", "Minsk Wheel Tractor Plant"), ("АО Московский машиностроительный завод Авангард", "JSC Moscow Machine-Building Plant Avangard"),
                     ("PricewaterhouseCoopers LLP", "Pricewaterhouse Coopers LLP"), ("G.I.E. Femmes de Korhogo", "GIE Femmes de Korhogo"),
                     ("Obshchestvo S Organichennoi Otvetstvennostyu Ryabinovaya", "ООО Рябиновая"),
                     ("Акционерное общество концерн воздушно-космической обороны Алмаз-Антей", "АО Концерн ВКО Алмаз-Антей")]:
            with self.subTest(a=a, b=b):
                r = self.m.match(a, b)
                self.assertTrue(r.organisation)
                self.assertEqual(r.decision, "match")
                self.assertAlmostEqual(r.score, self.m.score(b, a))

    def test_words_without_a_latin_reading(self):
        for name in ("瀸愅狄缕疟5腀旀塉梗 Limited", "ТОВ \u0317\u1088|", "Bank ፰", "AAT 𠃝𠀯𠀽"):
            with self.subTest(name):
                self.assertEqual(self.m.score(name, name), 1)
        self.assertEqual(self.m.match("AB LLC", "Alpha \u0e4e Beta LLC").decision, "no_match")

    def test_no_match(self):
        for a, b in [("Bank of China (Hong Kong) Limited", "Bank of China (Singapore) Limited"), ("Global Trading Company LLC", "Baltic Trading Company LLC"),
                     ("Golden Lotus Investment No. 3 Ltd", "Golden Lotus Investment No. 8 Ltd")]:
            with self.subTest(a=a, b=b):
                self.assertNotEqual(self.m.match(a, b).decision, "match")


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
