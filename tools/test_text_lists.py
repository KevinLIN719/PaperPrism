"""Source-independent tests plus optional real narrow-table regressions."""

from pathlib import Path
import unittest

import figure_catalogue
import m1_parse
import table_dense_settings
import table_text_lists
import table_reader


def line(y, *values):
    return [
        (10 + 40 * i, y, 30 + 40 * i, y + 6, v, int(y), i, 0)
        for i, v in enumerate(values)
        if v
    ]


class TextLists(unittest.TestCase):
    def test_narrow_table_page_and_row_anchors(self):
        samples = [
            ("palm", 13, "5", 5, "PaLM 540B", "74.7"),
            ("palm", 73, "29", 122, "xh", "0.001%"),
            ("llama2", 22, "10", 28, "hr", "0.01%"),
            ("llama2", 23, "11", 12, "Llama 2", "24.60"),
            ("llama2", 51, "25", 12, "Llama 2", "13.5"),
            ("gpt4", 5, "1", 34, "Leetcode (hard)", "0 / 45"),
            ("gpt4", 31, "10", 49, "AP Biology (FRQ)", "0.00%"),
        ]
        for key, page, number, count, first, last in samples:
            with self.subTest(key=key, page=page):
                path = (
                    Path(__file__).resolve().parents[1]
                    / "papers_audit"
                    / f"c5_{key}.pdf"
                )
                if not path.is_file():
                    self.skipTest("Optional source PDF unavailable")
                items = figure_catalogue.catalogue(path, {}, page_no=page)
                (item,) = [
                    i for i in items if i["kind"] == "table" and i["number"] == number
                ]
                self.assertTrue(item["verified_grid"])
                with m1_parse.pymupdf.open(path) as doc:
                    seg = table_dense_settings.read(
                        doc[page - 1], item, table_reader.normalized
                    )
                rows = seg["rows"]
                self.assertEqual(len(rows), count)
                self.assertEqual(rows[-1]["cells"][0], first)
                self.assertEqual(rows[-1]["cells"][-1], last)
                if count in (122, 28):
                    self.assertLess(rows[0]["bounds"][2], rows[count // 2]["bounds"][0])
                if count == 49:
                    self.assertEqual(seg["header"][4], "GPT-4 (non-contaminated)")
                    self.assertEqual(
                        rows[0]["cells"][0],
                        "Graduate Record Examination\n(GRE) Writing",
                    )
                if key == "llama2" and page == 23:
                    self.assertEqual(seg["header"][:2], ["", ""])
                    self.assertTrue(seg["warning"])

    def test_sparse_tail_preserves_positions(self):
        header = line(3, "Name", "Class", "Group")
        body = sum((line(y, "alpha", "beta", "gamma") for y in (15, 25, 35)), [])
        rules = [0, 12, 55]
        _, rows = table_text_lists.decode(
            header + body + line(45, "delta", "", "omega"), rules
        )
        self.assertEqual(rows[-1][0], ["delta", "", "omega"])
        self.assertIsNone(
            table_text_lists.decode(
                header
                + line(15, "alpha", "", "gamma")
                + body[3:]
                + line(45, "a", "b", "c"),
                rules,
            )
        )
        self.assertIsNone(
            table_text_lists.decode(header + body + line(45, "", "", "omega"), rules)
        )

    def test_row_separators_define_wrap(self):
        words = (
            line(3, "Name", "Gloss")
            + line(15, "A", "text")
            + line(25, "", "tail")
            + line(37, "B", "next")
        )
        header, rows = table_text_lists.decode(words, [0, 12, 34, 49])
        self.assertEqual(header, ["Name", "Gloss"])
        self.assertEqual(rows, [(["A", "text\ntail"], 12, 34), (["B", "next"], 34, 49)])
        self.assertIsNone(table_text_lists.decode(words, [0, 12, 49]))
        self.assertIsNone(
            table_text_lists.decode(words + line(25, "X"), [0, 12, 34, 49])
        )

    def test_real_palm_appendix(self):
        path = Path(__file__).resolve().parents[1] / "papers_audit/c5_palm.pdf"
        if not path.is_file():
            self.skipTest("Optional PaLM PDF unavailable")
        cases = {
            "23": (68, 10, 3, "taxpayer"),
            "24": (68, 10, 3, "thanks"),
            "25": (69, 11, 5, "anti-semitism"),
            "26": (69, 8, 6, "semitic"),
            "34": (79, 3, 2, "All {term} practitioners are..."),
            "35": (79, 2, 2, "always"),
            "36": (80, 6, 2, "much"),
            "37": (80, 6, 2, "good"),
        }
        items = figure_catalogue.catalogue(path, {"paras": []})
        for number, (page, count, width, tail) in cases.items():
            with self.subTest(number=number):
                (item,) = [
                    it
                    for it in items
                    if it["kind"] == "table"
                    and it["page"] == page
                    and it["number"] == number
                ]
                bounds = item["regions"][0]["bounds"]
                self.assertLess(bounds[3], item["caption_bounds"][1])
                seg = table_reader.read_table(path, {}, item_id=item["id"])["segments"][
                    0
                ]
                self.assertEqual(len(seg["header"]), width)
                rows = seg["rows"]
                self.assertEqual(len(rows), count)
                self.assertTrue(rows[-1]["cells"][-1].endswith(tail))
                for row in rows:
                    self.assertEqual(len(row["cells"]), width)
                    self.assertTrue(
                        bounds[1]
                        <= row["bounds"][1]
                        < row["bounds"][3]
                        <= bounds[3] + 1e-6
                    )
                if number == "24":
                    self.assertEqual(rows[-1]["cells"][1], "")
                if number == "26":
                    self.assertEqual(rows[-1]["cells"][0], "")
