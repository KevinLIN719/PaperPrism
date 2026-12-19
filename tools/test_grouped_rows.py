"""Exercise shared labels, partial table crops and ambiguous data rows."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import figure_catalogue
import table_reader
import table_glyphs
import table_uncertainty
from table_cells import Cell, Rect
from table_partial_grid import paired_counts
from table_word_columns import metrics
from table_ruled_text import cited_entries


class GroupedRows(unittest.TestCase):
    def test_word_metrics_require_matching_cell_positions(self):
        def word(x, y, value):
            return (x - 4, y, x + 4, y + 6, value)

        headers = [
            [word(10, 2, "Key"), word(50, 0, "A"), word(90, 0, "B")],
            [word(x, 10, v) for x, v in zip([40, 60, 80, 100], ["I", "II"] * 2)],
        ]
        rows = [
            [word(10, y, "Label")] + [word(x, y, "1") for x in (40, 60, 80, 100)]
            for y in (20, 30, 40)
        ]

        def read():
            return metrics(
                [headers, rows],
                [(30, 70), (70, 110)],
                {"page": 1},
                lambda b, p: list(b),
                None,
            )

        self.assertEqual(len(read()), 3)
        rows[1][2] = word(67, 30, "1")
        self.assertIsNone(read())
        rows[1].pop(2)
        self.assertIsNone(read())

    def test_survey_word_tables(self):
        path = ROOT / "papers_audit/c5_llm_survey.pdf"
        if not path.exists():
            self.skipTest("Optional survey PDF unavailable")
        parsed = {"paras": []}
        items = {
            t["number"]: t
            for t in figure_catalogue.catalogue(path, parsed)
            if t["kind"] == "table"
        }
        expected = {"2": 12, "3": 17, "4": 8, "9": 4, "21": 6}
        results = {}
        for key, count in expected.items():
            seg = table_reader.read_table(path, parsed, item_id=items[key]["id"])[
                "segments"
            ][0]
            self.assertEqual(seg["extraction"], "native_word_columns")
            self.assertEqual(len(seg["rows"]), count)
            results[key] = [r["cells"] for r in seg["rows"]]
        self.assertEqual(
            results["2"][2], ["C4 [82]", "800GB", "CommonCrawl", "Apr-2019"]
        )
        self.assertEqual(results["3"][7], ["Chat", "HH-RLHF [183]", "Apr-2022", "160K"])
        self.assertEqual(results["4"][-1], ["PKU-SafeRLHF [195]", "Oct-2023", "330K"])
        self.assertEqual(results["9"][0][-4:], ["1", "24.3", "1", "7.5"])
        self.assertEqual(results["21"][-1][:3], ["LLaMA (13B)", "ShareGPT", "75.59"])

    def test_rotated_sections(self):
        path = ROOT / "papers_audit/c8_arxiv_cjk.pdf"
        if not path.exists():
            self.skipTest("Optional matrix PDF unavailable")
        parsed = {"paras": []}
        items = {
            t["number"]: t
            for t in figure_catalogue.catalogue(path, parsed)
            if t["kind"] == "table"
        }

        def segment(number):
            return table_reader.read_table(path, parsed, item_id=items[number]["id"])[
                "segments"
            ][0]

        framed = segment("1")
        self.assertLess(framed["original_bounds"][3], framed["caption_bounds"][1])
        self.assertEqual(len(framed["rows"]), 1)
        self.assertNotIn("Table 1:", framed["rows"][0]["cells"][0])
        rotated = segment("2")
        self.assertEqual(rotated["rotation"], 90)
        self.assertGreater(rotated["original_bounds"][2], 0.85)
        self.assertIn("页码", rotated["warning"])
        rows = rotated["rows"]
        self.assertEqual([len(r["cells"]) for r in rows], [22] * 20 + [8] * 5)
        self.assertEqual(rows[0]["header"][1], "Gemini1.5-Pro / MME↑ ∑ACC")
        self.assertEqual(rows[13]["cells"][-3:], ["50.0", "0.155", "366.0"])
        self.assertEqual(rows[-1]["cells"][3], "66.3 (rank=1)")
        self.assertEqual(rows[-1]["header"][3], "GPT-4o")
        self.assertGreater(rows[0]["bounds"][0], rows[-1]["bounds"][2])
        grouped = segment("4")
        self.assertEqual(len(grouped["rows"]), 20)
        self.assertEqual(grouped["header"][2], "Gemini1.5-Pro / Imgn2")
        self.assertEqual(grouped["rows"][0]["section"], "visual-intensive samples")
        self.assertNotIn("section", grouped["rows"][-1])
        simple = segment("5")
        self.assertEqual(len(simple["rows"]), 17)
        self.assertEqual(simple["rows"][-1]["cells"][-2:], ["0.5882", "+ 13.5327%"])

    def test_asymmetric_signs_and_offsets(self):
        def span(text, x, y, size):
            return {"text": text, "origin": (x, y), "size": size}

        upper = {"spans": [span("36", 0, 10, 10), span("þ5", 10, 6, 7)]}
        lower = {"spans": [span("−4", 10, 13, 7), span("M", 20, 10, 10)]}
        read = table_uncertainty.measurement
        for signs in ([], [(10, 6, "−")], [(11, 6, "+")], [(10, 6, "+")] * 2):
            self.assertIsNone(read(upper, lower, signs))
        self.assertEqual(read(upper, lower, [(10, 6, "+")])[0], ["36", "+5", "−4", "M"])
        upper["spans"][1]["text"] = "+5"
        for bad in (span("+4", 10, 13, 7), span("−4", 14, 13, 7), span("−4", 10, 9, 7)):
            self.assertIsNone(read(upper, {"spans": [bad]}, []))

    def test_ligo_table(self):
        seg = self.segment("c2_aps_ligo.pdf", 7)
        self.assertEqual(seg["extraction"], "native_asymmetric_errors")
        self.assertEqual(
            [r["cells"][1:] for r in seg["rows"]],
            [
                ["36", "+5", "−4", "M⊙"],
                ["29", "+4", "−4", "M⊙"],
                ["62", "+4", "−4", "M⊙"],
                ["0.67", "+0.05", "−0.07", ""],
                ["410", "+160", "−180", "Mpc"],
                ["0.09", "+0.03", "−0.04", ""],
            ],
        )
        with patch.dict(table_glyphs.OUTLINES, clear=True):
            self.assertFalse(self.segment("c2_aps_ligo.pdf", 7)["rows"])

    def test_qualified_metrics(self):
        seg = self.segment("c1_jmlr.pdf", 7)
        self.assertEqual(len(seg["rows"]), 9)
        self.assertEqual(seg["header"][3], "Time to Quality Threshold (↓) (hours)")
        self.assertEqual(
            seg["rows"][0]["cells"], ["T5-Base", "—", "-1.731", "Not achieved†", "1600"]
        )
        seg = self.segment("c1_jmlr.pdf", 8)
        self.assertEqual(len(seg["rows"]), 3)
        self.assertEqual(seg["rows"][1]["cells"][1], "-3.780 [diverged]")
        seg = self.segment("c1_jmlr.pdf", 16)
        self.assertEqual(len(seg["rows"]), 6)
        self.assertEqual(seg["rows"][3]["section"], "Distillation")
        self.assertEqual(seg["rows"][3]["cells"][-1], "(20%) -1.598")
        self.assertEqual(
            seg["rows"][-1]["section"], "Initialization Baseline (no distillation)"
        )

    def test_count_pair_requires_aligned_labels_and_complete_numbers(self):
        def cell(x, y, value):
            return Cell(Rect(x, y, x + 10, y + 6), value)

        for variant in ("ok", "off_center", "empty", "missing", "different"):
            with self.subTest(variant=variant):
                top = [
                    cell(x, 0, v)
                    for x, v in zip((0, 20, 50, 90), ("x", "y", "train", "test"))
                ]
                heads = [
                    cell(x, 10, v)
                    for x, v in zip((40, 60, 80, 100), ("A", "B", "A", "B"))
                ]
                if variant == "different":
                    heads[-1].value = "C"

                def line(y, label):
                    return [cell(0, y, label)] + [
                        cell(x, y, str(x)) for x in (40, 60, 80, 100)
                    ]

                first = line(20, "a")
                first.insert(1, cell(20, 20, "category"))
                pair = [line(30, "b"), line(40, "c")]
                if variant != "empty":
                    pair.insert(
                        1, [cell(20, 32 if variant == "off_center" else 35, "shared")]
                    )
                if variant == "missing":
                    pair[-1].pop()
                rows = paired_counts(
                    [[top], [heads], [first], pair],
                    75,
                    {"page": 1},
                    lambda b, p: list(b),
                    None,
                )
                if variant == "ok":
                    self.assertEqual(
                        [r["cells"][:2] for r in rows],
                        [["a", "category"], ["b", "shared"], ["c", "shared"]],
                    )
                else:
                    self.assertIsNone(rows)

    def test_citations_do_not_split_wrapped_descriptions(self):
        def word(x, y, value):
            return (x, y, x + 15, y + 6, value, 0, y)

        def text(words):
            return " ".join(w[4] for w in words)

        def split(cells):
            return cited_entries(cells, text, None, {"page": 1}, lambda b, p: b)

        cells = [
            [word(0, 10, "group")],
            [word(20, y, f"method [{y}]") for y in (0, 10, 20)],
            [word(50, y, "description") for y in (0, 10, 20)],
        ]
        self.assertEqual(len(split(cells)), 3)
        cells[2][1] = word(50, 14, "shifted")
        self.assertIsNone(split(cells))
        cells[2].pop()
        self.assertIsNone(split(cells))

    def segment(self, name, page):
        path = ROOT / "papers_audit" / name
        if not path.exists():
            self.skipTest("Optional PDF unavailable")
        parsed = {"paras": []}
        item = next(
            t
            for t in figure_catalogue.catalogue(path, parsed)
            if t["kind"] == "table" and t["page"] == page
        )
        return table_reader.read_table(path, parsed, item_id=item["id"])["segments"][0]

    def test_local_counts(self):
        seg = self.segment("c6_two_in_one_acl.pdf", 11)
        self.assertEqual(seg["header"][5::4], ["train / TOTAL", "test / TOTAL"])
        rows = [r["cells"] for r in seg["rows"]]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[1][1], rows[2][1])
        self.assertEqual(rows[2][0], "Catalan")
        self.assertEqual([rows[4][0], rows[5][0]], ["Italian", "Italian"])
        self.assertEqual(
            rows[-1][2:], ["1,028", "589", "515", "2,132", "742", "196", "172", "1,110"]
        )

    def test_local_methods(self):
        rows = self.segment("c5_llm_survey.pdf", 45)["rows"]
        self.assertEqual(len(rows), 25)
        for i, r in enumerate(rows, 420):
            self.assertTrue(r["cells"][1].endswith(f"[{i}]"))
        self.assertEqual(rows[-1]["cells"][:2], ["Planning", "Tree of Thoughts [444]"])

    def test_local_panels(self):
        seg = self.segment("c5_llm_survey.pdf", 48)
        self.assertEqual(seg["extraction"], "native_single_column")
        rows = seg["rows"]
        self.assertEqual(len(rows), 3)
        self.assertIn("meta-review", rows[1]["cells"][0])
        self.assertIn("CREATE TABLE", rows[2]["cells"][0])
        self.assertTrue(rows[-1]["cells"][0].endswith("SQL:"))
        self.assertGreater(rows[-1]["bounds"][3], 0.71)
