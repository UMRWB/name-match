import json
import time
import unittest
from pathlib import Path

import namematch
from namematch import Config, NameMatcher, arabic, variants
from namematch.cleanup import join_apart
from namematch.foreign import likely_spellings, model_score
from namematch.metrics import double_metaphone, jaro_winkler
from namematch.resources import samples

DATA = Path(__file__).parent / "data"


class OriginalDecisions(unittest.TestCase):
    """800 pairs scored by the original JavaScript app: decisions only change where that is intended.

    A shared surname or first name used to be enough for a review; now the other word has to fit, too.
    """

    CHANGED = {
        ("歐陽志明", "Wang Weiming"): "no_match",      # Ouyang Zhiming
        ("மீனாகுமாரி", "Selja Kumari"): "no_match",      # Meena Kumari
        ("एस.सी. मारक", "S.C. Marak"): "match",      # initials of an Indian name
        ("ਕੈਖੁਸਰੋ ਦਾਦਾਭਾਈ ਸੇਠਨਾ", "K. D. Sethna"): "match",
        ("ಮುಕೇಶ್ - ಹಿಂದೀ ಚಿತ್ರರಂಗದ ಹಿನ್ನೆಲೆ ಗಾಯಕ", "Mukesh"): "match",      # the same singer
        ("ఎం. ఎస్. గోపాలకృష్ణన్", "M. Night Shyamalan"): "no_match",      # was a false match
        ("Ivan Osipov", "Ivan Spiridonov"): "no_match",      # labelled as one person, but nothing in the names says so
        ("김원일", "Kim Hong-il"): "review",      # other people whose names sound alike: Kim Won-il
        # different people who share one word are no longer in review
        ("అమిత మాలిక్", "Amita Kanekar"): "no_match",
        ("ముకేష్ అంబానీ", "Anil Ambani"): "no_match",
        ("Аляксандр Арэшнікаў", "Alyaksandr Arkhipau"): "no_match",
        ("அனந்து பை", "M. Govinda Pai"): "no_match",
        ("ਗੋਵਿੰਦ ਵੱਲਭ ਪੰਤ", "Sumitranandan Pant"): "no_match",
        ("அனில் கபூர்", "Anil Kumar"): "no_match",
        ("நயந்தரா சாகல்", "Lakshmi Sahgal"): "no_match",
        ("अजित पै", "Anant Pai"): "no_match",
        ("આનંદ કૃષ્ણ", "Anand Bhate"): "no_match",
        ("金·比兹利", "Kim Wilde"): "no_match",
        ("Rémi Amieux", "A. R. Menon"): "no_match",
        ("अनिता सोरफ", "Anaita Shroff Adajania"): "review",      # one person, was missed
        ("పూజా చోప్రా", "Deepak Chopra"): "no_match",
        ("రాజ్ కన్వర్", "Raj Thackeray"): "no_match",
        ("ਅਭਿਮਨਿਊ ਸਿੰਧੂ", "Pusarla Venkata Sindhu"): "no_match",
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


class EveryScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def check(self, decision, pairs):
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision == "match", decision)
                self.assertAlmostEqual(self.m.score(a, b), self.m.score(b, a))

    def test_scripts_against_latin(self):
        self.check(True, [
            ("George Bush", "Τζορτζ Μπους"), ("Barack Obama", "บารัก โอบามา"), ("Barack Obama", "បារ៉ាក់ អូបាម៉ា"),
            ("Barack Obama", "ባራክ ኦባማ"), ("Barack Obama", "ბარაკ ობამა"), ("Barack Obama", "Բարաք Օբամա"),
            ("Tsering Dorje", "ཚེ་རིང་རྡོ་རྗེ།"), ("Mahatma Gandhi", "মহাত্মা গান্ধী"), ("Frank Hughes", "ফ্রাঙ্ক হিউজ"),
            ("M. L. Vasanthakumari", "எம். எல். வசந்தகுமாரி"), ("Jeong Su-bin", "정수빈"), ("Angela Merkel", "انگیلا میرکل")])

    def test_two_scripts_without_latin(self):
        self.check(True, [
            ("Τζορτζ Μπους", "জর্জ বুশ"), ("Барак Обама", "باراك أوباما"), ("ジョージ・ブッシュ", "乔治·布什"), ("바락 오바마", "Барак Обама"),
            ("บารัก โอบามา", "巴拉克·奧巴馬"), ("Ангела Меркель", "אנגלה מרקל"), ("ಬರಾಕ್ ಒಬಾಮ", "బరాక్ ఒబామా")])

    def test_latin_alphabets_of_other_languages(self):
        self.check(True, [
            ("James Dean", "Džeimss Dīns"), ("Liu Jianfeng", "Lưu Kiếm Phong"), ("Xiong Tingbi", "Hùng Đình Bật"),
            ("John Glenn", "Con Qlenn"), ("George Clooney", "Džordžs Klūnijs")])

    def test_endings_are_not_enough(self):
        self.check(False, [("Павел Карасевіч", "Pavel Kutsevich"), ("Павел Карасевіч", "Pavel Gabrusevich"),
                           ("Аляксандр Вяжэвіч", "Aliaksandr Vashkevich"), ("Уладзімір Танкевіч", "Uladzimir Tarasevich")])

    def test_pinyin_syllables_are_not_variants(self):
        self.check(False, [("Ma Huifeng", "Mao Huifeng"), ("Deng Huiming", "Ding Huiming")])
        self.assertEqual(self.m.match("Zhang Weiming", "Zhang Wei Ming").decision, "match")

    def test_unrelated_strangers(self):
        self.check(False, [("Matthew W D Perry", "Джеро Вачик"), ("H. Ikeuchi", "Хорава, Акакий Алексеевич"), ("S. Janaki", "Σίνια Γιαμανάκα"),
                           ("Dezhao", "มาเรีย เทเรซา เด อัลเมดา กอร์เรยา เด ซา"), ("Dezhao", "Vi Đông Dịch")])

    def test_other_people(self):
        self.check(False, [
            ("George Clooney", "Τζορτζ Μπους"), ("Michelle Obama", "บารัก โอบามา"), ("Татьяна Сахарова", "Tatyana Petrova"),
            ("Kamoliddin Rabbimov", "Kamoliddin Oʻrinboyev"), ("Χάινριχ Ρούμπενς", "ফ্রাঙ্ক হিউজ"), ("김연철", "金智妍"),
            ("John Glenn", "Džordžs Klūnijs"), ("S. A. Rajendran", "ایس اے چندرشیکھر"), ('John "Jack" Smith', "Jack Jones")])

    def test_characters_in_japanese_and_chinese_forms(self):
        for a, b in [("廣岡瞬", "広岡瞬"), ("濱田健一郎", "浜田健一郎"), ("佐佐千春", "佐々千春"), ("山口 勝", "山口勝")]:
            self.assertGreaterEqual(self.m.score(a, b), 0.95, a)
        self.assertLessEqual(self.m.score("福澤博文", "滝波宏文"), 0.5)
        self.assertEqual(self.m.match("王伟", "王薇").decision, "review")

    def test_titles_numbers_and_quotes(self):
        for name, tokens, number in [("สมเด็จพระเจ้าจอร์จที่ 6", ["จอร์จ"], 6), ("Αλέξανδρος Β΄", ["αλεξανδρος"], 2),
                                     ('"David ""Jelly"" James"', ["david", "james"], 0)]:
            norm = self.m.parse(name).norm
            self.assertEqual((norm.tokens, norm.number), (tokens, number))
        self.assertEqual(self.m.parse('"David ""Jelly"" James"').norm.aliases, ["Jelly"])

    def test_names_that_exclude_each_other(self):
        self.assertLessEqual(self.m.score("Ahmad bin Hasan al-Ubaidi", "Hasan bin Ahmad al-Ubaidi"), 0.7)
        self.assertLessEqual(self.m.score("Kaiyo Maru No. 8", "Kaiyo Maru No. 9"), 0.6)

    def test_a_higher_threshold_is_stricter(self):
        pair = "Li Wei", "Wei Li"
        self.assertEqual(NameMatcher(threshold=0.99).score(*pair), self.m.score(*pair))
        self.assertEqual(NameMatcher(threshold=0.999).match(*pair).decision, "review")

    def test_explanation_and_switch(self):
        r = self.m.match("George Bush", "Τζορτζ Μπους")
        self.assertTrue(any("bush=μπους" in n for n in r.best.notes), r.best.notes)
        self.assertTrue(any("evidence model" in n for n in r.best.notes))
        self.assertFalse(any("evidence model" in n for n in
                             NameMatcher(use_evidence_model=False).match("George Bush", "Τζορτζ Μπους").best.notes))

    def test_search(self):
        index = self.m.index(["George Bush", "Bill Clinton", "James Dean", "Liu Jianfeng", "Barack Obama"])
        for query, name in [("Τζορτζ Μπους", "George Bush"), ("Džeimss Dīns", "James Dean"), ("Lưu Kiếm Phong", "Liu Jianfeng"),
                            ("บารัก โอบามา", "Barack Obama")]:
            self.assertEqual(index.search(query).hits[0].name, name)


class ArabicNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def decisions(self, decision, pairs):
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                r = self.m.match(a, b)
                self.assertEqual(r.decision, decision, r.best.notes)
                self.assertEqual(r.score, self.m.score(b, a))

    def test_spellings_of_one_name(self):
        self.decisions("match", [
            ("Abdelrahman El-Sayed", "Abd al-Rahman al-Sayyid"), ("Mohammed Hussein", "Muhammad Husayn"), ("Muammar Gaddafi", "Moammar al-Qadhafi"),
            ("Zine El Abidine Ben Ali", "Zayn al-Abidin bin Ali"), ("Hassan Nasrallah", "Hasan Nasr Allah"), ("Jamal Khashoggi", "Gamal Kashoggi"),
            ("Ahmed Al-Sharif", "Ahmad Cherif"), ("Mahmoud Ahmadinejad", "Mahmood Ahmadinezhad"), ("ʻAbd al-Laṭīf ʻUthmān", "Abdellatif Othman")])

    def test_foreign_alphabets(self):
        self.decisions("match", [("Waleed Al-Husseini", "Velid el-Hüseyni"), ("Khalid bin Faisal", "Chalid ibn Faisal")])

    def test_arabic_letters(self):
        self.decisions("match", [("Yasser Arafat", "ياسر عرفات"), ("Gaafar Nimeiry", "جعفر النميري"), ("Abdelkader Ilyas", "عبد القادر إلياس")])

    def test_words_that_only_look_alike(self):
        self.decisions("no_match", [("Mohammed Hussein", "Mohammed Hassan"), ("Omar Said", "Amr Saeed"), ("Ali Khalil", "Ali Khaled"),
                                    ("Abdullah Ahmed", "Abdulrahman Ahmed"), ("Samir Nasri", "Samira Nasri")])

    def test_an_ambiguous_spelling_is_left_to_a_person(self):
        self.decisions("review", [("Hamid Karimi", "Hamed Karami")])       # Hamid is حميد or حامد

    def test_units(self):
        for name, units in [("Abd al-Rahman ibn Khalid", ("abdrahman", "khalid")), ("Abdurrahman Khalid", ("abdrahman", "khalid")),
                            ("Nour el-Din Abu Bakr", ("nourdin", "abubakr")), ("Noureddine Aboubakr", ("nourdin", "abubakr")),
                            ("Abdullah II", ("abdallah",))]:
            with self.subTest(name=name):
                self.assertEqual(arabic.read(name).units, units)

    def test_other_names_are_left_alone(self):
        for a, b in [("Ma Yan", "Ma Yin"), ("Maria Silva", "Mario Silva"), ("Ali Hassan", "Ali"), ("A. Hassan", "Ali Hassan"), ("علي حسن", "علي حسين")]:
            with self.subTest(a=a, b=b):
                self.assertIsNone(arabic.pair(a, b))
        # Halla is an Arabic word, too, so this pair is judged here; the other word must still count
        self.assertLess(self.m.score("Halla Jónsdóttir", "Halla Tómasdóttir"), 0.85)

    def test_regnal_numbers_still_count(self):
        self.assertLess(self.m.score("Abdullah Hassan I", "Abdallah Hasan II"), 0.85)

    def test_explanation_and_switch(self):
        notes = " ".join(self.m.match("Mohammed Hussein", "Muhammad Husayn").best.notes)
        self.assertIn("hussein=husayn (حسين)", notes)
        self.assertNotIn("Arabic evidence", " ".join(NameMatcher(use_arabic_model=False).match("Mohammed Hussein", "Muhammad Husayn").best.notes))


class SpellingVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def surnames(self, pairs):
        for pair in pairs.split(", "):
            x, y = pair.split("/")
            with self.subTest(pair=pair):
                r = self.m.match("John " + x, "John " + y)
                self.assertEqual(r.score, self.m.score("John " + y, "John " + x))
                yield r

    def test_variants_match(self):
        for r in self.surnames("Schneider/Snyder, Schneider/Snider, Stewart/Stuart, Reid/Reed, Clark/Clarke, Thompson/Thomson, Klein/Kline, "
                               "Braun/Brown, Gray/Grey, Kaufman/Coffman, Fischer/Fisher, Schwartz/Swartz, Hansen/Hanson, Wright/Right"):
            self.assertEqual(r.decision, "match", r.best.notes)

    def test_common_names_that_may_be_variants_go_to_review(self):
        for r in self.surnames("Koch/Cook, Lee/Leigh"):
            self.assertEqual(r.decision, "review", r.best.notes)

    def test_common_names_that_look_alike_do_not_match(self):
        for r in self.surnames("Parker/Barker, Hill/Hall, Harris/Harrison, Miller/Milner, Carter/Carver, Dixon/Nixon, Hudson/Hutton, Walker/Walter, "
                               "Schneider/Schroeder, Schmidt/Smith, Collins/Rollins, Martin/Marvin"):
            self.assertNotEqual(r.decision, "match", r.best.notes)

    def test_given_names(self):
        for a, b in [("Catherine Walker", "Kathryn Walker"), ("Stephen Walker", "Steven Walker"), ("Geoffrey Reid", "Jeffrey Reed")]:
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, "match")
        self.assertNotEqual(self.m.match("Sean Walker", "Shawn Walker").decision, "no match")        # the letters say little, so it goes to review

    def test_spelling_of_another_language_is_left_alone(self):
        off = NameMatcher(use_variant_model=False)
        self.assertGreaterEqual(self.m.score("John Glenn", "Con Qlenn"), off.score("John Glenn", "Con Qlenn"))

    def test_a_shared_first_name_is_not_enough(self):
        for a, b in [("Laura Kenny", "Laura Trott"), ("Sandeep Pichai", "Sundar Pichai"), ("John Shaw", "John Garcia")]:
            with self.subTest(a=a, b=b):
                self.assertNotEqual(self.m.match(a, b).decision, "match")

    def test_search_looks_under_known_variants(self):
        from namematch.index import blocking_keys, variant_keys
        a, b = self.m.parse("John Schneider"), self.m.parse("John Snyder")
        self.assertTrue(set(variant_keys(a)) & set(blocking_keys(b)))
        self.assertTrue(set(variant_keys(b)) & set(blocking_keys(a)))
        self.assertEqual(self.m.index(["John Schneider", "John Hall"]).search("John Snyder").hits[0].name, "John Schneider")

    def test_segments(self):
        self.assertEqual(variants.segments("schneider", "snyder")[0], [("ch", "", "s", "n"), ("ei", "y", "n", "d")])
        self.assertEqual(variants.segments("koch", "cook")[0], [("k", "c", "^", "o"), ("ch", "ok", "o", "$")])
        self.assertEqual(variants.segments("reid", "reid"), ([], 0.0))

    def test_explanation_and_switch(self):
        self.assertIn("schneider=snyder", " ".join(self.m.match("John Schneider", "John Snyder").best.notes))
        off = NameMatcher(use_variant_model=False).match("John Schneider", "John Snyder")
        self.assertNotIn("spelling variants", " ".join(off.best.notes))
        self.assertLess(off.score, 0.65)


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

    def test_unseen_dialect_spelling(self):
        self.assertEqual(self.m.match("Koh Boon Wan", "许文远").decision, "match")
        # Khaw = 许 is not in the training names: just below a review, a known weakness
        self.assertGreater(self.m.score("Khaw Boon Wan", "许文远"), 0.6)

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

    def test_switch(self):
        self.assertLess(NameMatcher(use_chinese_model=False, use_evidence_model=False).score("Quah Kim Song", "柯金松"), 0.65)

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


class Disguises(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = NameMatcher()

    def test_letters_written_apart(self):
        for a in ("J o h n S m i t h", "J o h n  S m i t h", "J.o.h.n.S.m.i.t.h", "J.o.h.n. S.m.i.t.h.", "J O H N S M I T H", "S m i t h, J o h n",
                  "J-o-h-n S-m-i-t-h", "J o h n Smith"):
            with self.subTest(a):
                self.assertEqual(self.m.match(a, "John Smith").decision, "match")
                self.assertNotEqual(self.m.match(a, "Peter Brown").decision, "match")
        self.assertEqual(self.m.match("И в а н  П е т р о в", "Ivan Petrov").decision, "match")

    def test_initials_stay_initials(self):
        for name in ("J. R. R. Tolkien", "J.R.R. Tolkien", "M S S K Prasad", "A. P. J. Abdul Kalam", "J. o. h. n."):
            self.assertEqual(join_apart(name), name)

    def test_whole_words_of_look_alike_letters(self):
        for a, b in (("Peter \u0421\u043e\u0445", "Peter Cox"), ("\u0420\u0435t\u0435r \u0421\u043e\u0445", "Peter Cox"), ("J\u0430sb\u0456r Singh", "Jasbir Singh"),
                     ("Cep\u0433e\u0439 \u0418\u0432\u0430\u043d\u043e\u0432", "Sergei Ivanov"), ("\u0418\u0432\u0430\u043d\u043e\u0432 Cop", "\u0418\u0432\u0430\u043d\u043e\u0432 \u0421\u043e\u0440")):
            with self.subTest(a):
                self.assertEqual(self.m.match(a, b).decision, "match")

    def test_length_is_limited(self):
        self.m.score("Иван", "Ivan")
        for a, b in (("a" * 10**6, "b" * 10**6), ("щ" * 10**6, "q" * 10**6), ("ab " * 10**5, "cd"), (" " * 10**6, "x"), ("王" * 10**5, "wang")):
            start = time.perf_counter()
            self.assertLess(self.m.score(a, b), 0.85)
            self.assertLess(time.perf_counter() - start, 3)
        self.assertEqual(self.m.score(" " * 10**5 + "John Smith", "John Smith"), 1)
        longest = "Hubert Blaine Wolfeschlegelsteinhausenbergerdorff"
        self.assertEqual(self.m.match(longest, longest.upper()).score, 1)
        self.assertEqual(self.m.match("a" * 1000, "b").to_dict()["name_a"], "a" * 1000)

    def test_words_that_stand_for_no_name(self):
        for a in ("Unknown", "N/A", "n.a.", "none", "(unknown)", "不详", "неизвестно", "غير معروف"):
            with self.subTest(a):
                self.assertEqual(self.m.score(a, a), 0)
        for name in ("Christopher Null", "Na", "Nan", "Blank"):
            self.assertEqual(self.m.score(name, name), 1)

    def test_titles_with_places(self):
        self.assertLess(self.m.score("Frederick I, Duke of Austria", "Frederick I, Duke of Württemberg"), 0.65)
        for a, b in (("José María Vall", "Maria, Queen of Sicily"), ("Otto, Count of Lippe-Brake", "Otto Gsell-Dietschi"),
                     ("Mary Herbert, Countess of Pembroke", "Mary Herbert, Countess of Worcester")):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(self.m.match(a, b).decision, "match")
                self.assertEqual(self.m.score(a, b), self.m.score(b, a))
        for a, b in (("Frederick I, Duke of Austria", "Friedrich I, Duke of Austrya"), ("Mary Herbert, Countess of Pembroke", "Mary Herbert"),
                     ("Margaret of Valois", "Marguerite de Valois"),
                     ("Prince Andrew of Greece and Denmark", "Andrew of Denmark"), ("Louis XV of France", "Людовик XV")):
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, "match")


class LookAlikes(unittest.TestCase):
    """The closest strangers that a search in a long list finds."""

    @classmethod
    def setUpClass(cls):
        cls.m, cls.before = NameMatcher(), NameMatcher(use_stranger_model=False)

    def test_strangers(self):
        for a, b in (("Yuko Kishida", "기시다 루리코"), ("Donald A. Prater", "ডোনাল্ড"), ("Samantha Ruth Prabhu", "பிரபு"),
                     ("John Smith", "Smith"), ("김원일", "Kim Hong-il")):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(self.m.match(a, b).decision, "match")
                self.assertEqual(self.m.score(a, b), self.m.score(b, a))
                self.assertEqual(self.before.match(a, b).decision, "match")

    def test_people_are_still_found(self):
        for a, b in (("Muammar Gaddafi", "Moamer Kadhafi"), ("Barack Obama", "بارك أوباما"), ("李伟", "Li Wei"), ("Bill Gates", "William H. Gates"),
                     ("George Clooney", "Džordžs Klūnijs"), ("Сергей Иванов", "Sergei Ivanov"), ("Mohammed Ali", "Mohammed Ali Hassan")):
            with self.subTest(a=a, b=b):
                self.assertEqual(self.m.match(a, b).decision, "match")

    def test_nothing_is_raised_that_a_rule_holds_down(self):
        for a, b in (("Chen Fangguo", "Cheng Fangguo"), ("Аляксандра Грахоўская", "Aliaksandra Ramanouskaya"), ("Samir Nasri", "Samira Nasri"),
                     ("Louis XV", "Louis XVI")):
            with self.subTest(a=a, b=b):
                self.assertLessEqual(self.m.score(a, b), self.before.score(a, b))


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
                if (a, b) == ("Li Wei", "Li Mei"):              # the counter-example: another syllable, another person
                    self.assertEqual(r.decision, "no_match")
                    continue
                self.assertGreater(r.score, 0.68)
                self.assertIn(r.best.role_a, r.explain())

    def test_match(self):
        self.decisions("match", [
            ("Mohammed Ali", "محمد علي"), ("山田太郎", "Yamada Taro"), ("राम कुमार", "Ram Kumar"), ("김민수", "Min-su Kim"),
            ("Nguyễn Văn An", "An Nguyen"), ("Bob Smith", "Robert Smith")])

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
        for a, b in [("Bill Gates", "William H. Gates"), ("", "")]:
            json.dumps(self.m.match(a, b).to_dict(trace=True))

    def test_module_level_functions(self):
        self.assertEqual(namematch.score("Wang Wei", "王伟"), namematch.match("Wang Wei", "王伟").score)


class Settings(unittest.TestCase):
    def test_validation(self):
        for bad in ({"threshold": 2}, {"assignment": "dog"}, {"use_nicknames": 1}, {"nope": 1}, {"grey_low": 0.9}):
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
