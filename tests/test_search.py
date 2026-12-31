import random
import unittest

from namematch import NameMatcher
from namematch.resources import Table, cjk_pack, foreign_pack, info, name_pack, sections


class Tables(unittest.TestCase):
    def test_every_entry_is_found(self):
        rng = random.Random(1)
        words = {"".join(rng.choice("abcdé王伟ก") for _ in range(rng.randint(1, 6))): str(i) for i in range(5000)}
        table = Table("\n".join(f"{k} {words[k]} x" for k in sorted(words, key=str.encode)).encode())
        self.assertEqual(len(table), len(words))
        self.assertEqual(dict(table.items()), {k: v + " x" for k, v in words.items()})
        for k, v in words.items():
            self.assertEqual(table.get(k), v + " x")
            self.assertIsNone(table.get(k + "z"))
            self.assertIsNone(table.get(f"{k} {v}"))
        for k in ("", " ", "\n", "zzz", "\U0010ffff"):
            self.assertNotIn(k, table)
        with self.assertRaises(KeyError):
            table["zzz"]

    def test_empty(self):
        self.assertEqual((len(Table(b"")), Table(b"").get("a"), list(Table(b""))), (0, None, []))

    def test_sections(self):
        self.assertEqual(sections(b"@a b\nx 1\ny 2\n@c\n"), {"a b": b"x 1\ny 2", "c": b""})

    def test_bundled_tables_are_sorted(self):
        for table in (name_pack()._ids, cjk_pack().given, cjk_pack().surnames, *foreign_pack()._sections.values()):
            keys = [k.encode() for k in table]
            self.assertEqual(keys, sorted(set(keys)))

    def test_info(self):
        sizes = info()
        self.assertTrue(all(n > 0 for n in sizes.values()), sizes)


class Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = NameMatcher()
        first = "Anja Karla Carla Karol Karel Charles Carlo Anna Boris Carl Dora Erik Fanny Georg Hanna Igor Julia Karl Laura Martin Nora Oscar Paula".split()
        last = "Abel Bauer Costa Dahl Evans Fischer Garcia Hansen Ivanov Jansen Kovacs Lopez Meyer Novak Olsen Petrov".split()
        names = [f"{a} {b}" for a in first for b in last]
        cls.wanted = {"Владимир Путин": "Vladimir Putin", "王伟明": "Wang Weiming", "محمد الخطيب": "Mohamed Khatib", "John Snyder": "John Schneider",
                      "Τζορτζ Κλούνεϊ": "George Clooney", "Chan Tai Man": "陈大文"}
        cls.index = cls.matcher.index(names + list(cls.wanted.values()))

    def test_partner_is_first(self):
        for query, name in self.wanted.items():
            with self.subTest(query=query):
                self.assertEqual(self.index.search(query, top=3).hits[0].name, name)

    def test_few_names_are_compared(self):
        self.assertLessEqual(self.index.search("Karl Meyer").candidates, 100)
        self.assertEqual(self.index.search("Karl Meyer", max_candidates=40).candidates, 40)

    def test_agrees_with_brute_force(self):
        for query in ("Karl Meyer", "Hana Hanssen", "Юлия Иванова"):
            fast, full = self.index.search(query, top=1).hits, self.index.brute_force(query, top=1).hits
            self.assertEqual([(h.name, h.score) for h in fast], [(h.name, h.score) for h in full])

    def test_empty_queries(self):
        for query in ("", "...", "·"):
            self.index.search(query)


class TwoScripts(unittest.TestCase):
    def test_initial_and_similar_surname_is_no_match(self):
        self.assertNotEqual(NameMatcher().match("S. Janaki", "Σίνια Γιαμανάκα").decision, "match")

    def test_short_names(self):
        for a, b in (("Anne Frank", "አና ፍራንክ"), ("James Faulkner", "ਜੇਮਸ ਫ਼ੌਕਨਰ"), ("Pyrrhus", "Пирр"), ("Jae Lee", "ג'יי לי")):
            with self.subTest(a=a):
                self.assertNotEqual(NameMatcher().match(a, b).decision, "no_match")


if __name__ == "__main__":
    unittest.main()
