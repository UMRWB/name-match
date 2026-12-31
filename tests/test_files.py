import csv
import io
import json
import os
import tempfile
import unittest

from namematch import files
from tests.test_cli import run


class Files(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name

    def path(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def batch(self, data, *args):
        """(exit code, rows as dictionaries, messages) of the batch command."""
        code, out, err = run("batch", self.path("p.csv", data), *args)
        return code, list(csv.DictReader(io.StringIO(out))), err

    def refused(self, data, message, *args):
        code, rows, err = self.batch(data, *args)
        self.assertEqual((code, rows), (2, []))
        self.assertIn(message, err)

    def test_missing_quotation_mark(self):
        self.refused('name_a,name_b\n"John Smith,Jon Smith\nMary Jones,Mary Jones\n', "line 2")
        self.refused('name_a,name_b\nAnn,Ann\n"John Smith,Jon Smith\nMary Jones,"Mary Jones"\n', "line 3")
        self.refused('name_a,name_b\n"John Smith,Jon Smith\nMary Jones,Mary Jones\nAnn,"\n', "line 2")

    def test_too_many_cells(self):
        self.refused("name_a,name_b,note\nAnn,Ann,\nSmith, John,John Smith,x\n", "line 3 has 4 cells")
        self.assertEqual(self.batch("name_a,name_b\nAnn Lee,Ann Lee,,\n")[1][0]["decision"], "match")

    def test_columns(self):
        data = "id,first,second\n1,John Smith,Jon Smith\n"
        self.refused(data, "choose them with --column-a")
        self.refused(data, "no column 'third'", "--column-a", "first", "--column-b", "third")
        for a, b in (("first", "second"), ("2", "3")):
            self.assertEqual(self.batch(data, "--column-a", a, "--column-b", b)[1][0]["decision"], "match")
        code, rows, err = self.batch("John Smith,Jon Smith\n")
        self.assertEqual((code, len(rows)), (0, 1))
        self.assertIn("no header", err)

    def test_every_row_is_kept_in_its_place(self):
        code, rows, err = self.batch("id,name_a,name_b\n1,Li Wei,Li Wei\n,,\n3,Unknown,N/A\n4,,Li Wei\n5,Li Wei,Li Wei\n")
        self.assertEqual([(r["id"], r["decision"], r["score"]) for r in rows],
                         [("1", "match", "1.0"), ("", "no_name", ""), ("3", "no_name", ""), ("4", "no_name", ""), ("5", "match", "1.0")])
        self.assertIn("3 of 5 rows lack a name", err)

    def test_formulas(self):
        data = "name_a,name_b,phone,balance\n=1+1 Bob,@Bob,+44 20 7946,-5.20\n"
        row = self.batch(data)[1][0]
        self.assertEqual((row["name_a"], row["name_b"], row["phone"], row["balance"]), ("'=1+1 Bob", "'@Bob", "+44 20 7946", "-5.20"))
        self.assertEqual(self.batch(data, "--keep-formulas")[1][0]["name_a"], "=1+1 Bob")

    def test_a_column_of_the_same_title(self):
        row = self.batch("name_a,name_b,score\nLi Wei,Li Wei,7\n")[1][0]
        self.assertEqual((row["score"], row["score_2"]), ("7", "1.0"))
        out = run("batch", self.path("p.csv", "name_a,name_b,score\nLi Wei,Li Wei,7\n"), "--json")[1]
        self.assertEqual((json.loads(out)["score"], json.loads(out)["score_2"]), ("7", 1))

    def test_encodings_and_separators(self):
        text = "name_a{0}name_b\nJosé{0}Jose\n"
        for data in (text.format(";"), text.format("\t"), text.format(",").encode("utf-16"), b"\xef\xbb\xbf" + text.format(",").encode()):
            self.assertEqual(self.batch(data)[1][0]["name_a"], "José")
        self.refused(text.format(",").encode("cp1252"), "line 2 is not utf-8 text")
        self.refused(text, "unknown encoding", "--encoding", "nonsense")
        self.assertEqual(self.batch(text.format(",").encode("cp1252"), "--encoding", "cp1252")[1][0]["name_a"], "José")

    def test_a_very_long_cell(self):
        before = csv.field_size_limit()
        code, out, err = run("batch", self.path("p.csv", "name_a,name_b\n" + "a" * 200_000 + ",John\n"), "--json")
        self.assertEqual(json.loads(out)["decision"], "no_match")
        self.assertEqual(csv.field_size_limit(), before)

    def test_row_numbers_of_a_list(self):
        path = self.path("l.csv", "id,name\n1,John Smith\n2,\n\n4,Mary Jones\n")
        hit = json.loads(run("screen", "Mary Jones", "--list", path, "--json", "--top", "1")[1])["hits"][0]
        self.assertEqual((hit["row"], hit["record"]["id"]), (4, "4"))

    def test_empty(self):
        self.assertEqual(files.read_table(""), files.Table(None, [], []))
        self.assertEqual(self.batch("")[0], 2)


if __name__ == "__main__":
    unittest.main()
