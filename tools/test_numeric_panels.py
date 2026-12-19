"""Reject uncertain numbers and preserve multi-level headings and period labels."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import figure_catalogue as catalogue
import m1_parse
import table_numeric_panels
import table_reader
import table_glyphs


class NumericPanels(unittest.TestCase):
    def test_untrusted_glyphs(self):
        class Page:
            rotation = 0

            def get_image_info(self):
                return []

            def get_svg_image(self, **kwargs):
                return ""

        word = (10, 10, 30, 20, "�7")
        for hits in ([], [(10, 18, None)], [(11, 18, "−")], [(10, 18, "−")] * 2):
            with patch.object(table_glyphs, "symbols", return_value=hits):
                self.assertIsNone(table_glyphs.restore(Page(), [word]))
        with patch.object(table_glyphs, "symbols", return_value=[(10, 18, "−")]):
            self.assertIsNone(table_glyphs.restore(Page(), [word, word]))

    def test_parentheses_require_consistent_decimal_positions(self):
        records = [([], [(0, 0, 10, 8, "1.50"), (20, 0, 30, 8, "2.40")], "")] * 2
        left = (0, 10, 10, 18, "(1.3)")
        right = (20, 10, 30, 18, "(2.3)")
        points = [(4, 4), (24, 4), (4, 14), (24, 14)]
        pair = table_numeric_panels.pair_statistics
        self.assertTrue(pair(records, [[left], [left]], points))
        for stats in ([[left], [right]], [[left], []], [[left, left], [left]]):
            self.assertIsNone(pair(records, stats, points))
        self.assertIsNone(pair(records, [[left], [left]], [(4, 4), (8, 14)]))

    def test_structural_requirements(self):
        for variant in (
            "ok",
            "missing",
            "shifted",
            "extra",
            "section",
            "duplicate",
            "mixed",
        ):
            with self.subTest(variant=variant), m1_parse.pymupdf.open() as doc:
                page = doc.new_page(width=300, height=360)
                for y in (40, 80, 190):
                    page.draw_line((30, y), (270, y))
                page.draw_line((120, 60), (267, 60))
                page.insert_text((158, 54), "Percentiles", fontsize=9)
                page.insert_text((36, 74), "Group", fontsize=9)
                page.insert_text((130, 74), "Low", fontsize=9)
                page.insert_text(
                    (230, 74), "Low" if variant == "duplicate" else "High", fontsize=9
                )
                page.insert_text((30, 96), "2021-2022", fontsize=9)
                for i in range(3):
                    if variant == "mixed":
                        page.insert_text((95, 114 + 18 * i), "Text", fontsize=9)
                    y = 114 + 18 * i
                    page.insert_text((35, y), "Sample " + chr(65 + i), fontsize=9)
                    page.insert_text((130, y), "1.2%", fontsize=9)
                    if not (i == 1 and variant == "missing"):
                        page.insert_text(
                            (240 if i == 1 and variant == "shifted" else 230, y),
                            "3.4%",
                            fontsize=9,
                        )
                if variant == "extra":
                    page.insert_text((30, 172), "Source: report", fontsize=9)
                if variant == "section":
                    page.insert_text((30, 172), "2023", fontsize=9)
                item = {
                    "idx": 0,
                    "page": 1,
                    "caption": "Table 1",
                    "regions": [
                        {
                            "page": 1,
                            "bounds": catalogue.normalized([30, 39, 270, 191], page),
                        }
                    ],
                }
                segment = table_numeric_panels.read(page, item, catalogue.normalized)
                if variant != "ok":
                    self.assertIsNone(segment)
                    continue
                self.assertEqual(
                    segment["header"],
                    ["Group", "Percentiles / Low", "Percentiles / High"],
                )
                self.assertEqual(
                    segment["rows"][0]["cells"], ["Sample A", "1.2%", "3.4%"]
                )
                self.assertEqual(segment["rows"][-1]["section"], "2021-2022")
                self.assertEqual(table_reader.assemble([segment])["mode"], "separate")

    def test_wrapped_reference(self):
        with m1_parse.pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text(
                (80, 125),
                "As documented in\nTable 3. Additional information follows.",
                fontsize=10,
                lineheight=1.4,
            )
            page.insert_text((80, 260), "Table 4. New estimates", fontsize=10)
            self.assertEqual(
                [c["text"] for c in catalogue.native_captions(page)],
                ["Table 4. New estimates"],
            )

    def test_local_panels(self):
        path = ROOT / "papers_audit/c4_nber_w29649.pdf"
        if not path.exists():
            self.skipTest("Optional NBER sample unavailable")
        items = [
            i for i in catalogue.catalogue(path, {"paras": []}) if i["kind"] == "table"
        ]
        self.assertNotIn(("3", 26), [(i["number"], i["page"]) for i in items])
        with m1_parse.pymupdf.open(path) as doc:
            result = {}
            for item in items:
                segment = table_numeric_panels.read(
                    doc[item["page"] - 1], item, catalogue.normalized
                )
                if segment:
                    result[item["page"]] = segment
            self.assertEqual(
                {p: len(s["rows"]) for p, s in result.items()},
                {
                    13: 4,
                    16: 9,
                    17: 19,
                    18: 26,
                    22: 15,
                    23: 15,
                    24: 15,
                    25: 15,
                    26: 9,
                    27: 6,
                    29: 9,
                    30: 9,
                    31: 12,
                    36: 11,
                    37: 11,
                    38: 11,
                    41: 3,
                },
            )
            self.assertEqual(
                result[13]["rows"][0]["cells"], ["Japan", "65", "45.9", "36.8", "33.3"]
            )
            self.assertEqual(
                result[16]["rows"][2]["cells"][-3:], ["12,086", "3,521", "6,763"]
            )
            self.assertEqual(result[26]["rows"][0]["section"], "2006–2007")
            self.assertEqual(result[26]["header"][8], "Retired / Median")
            self.assertEqual(result[26]["rows"][0]["cells"][8], "30.9")
            self.assertEqual(result[31]["header"][1], "HRS / Whole Sample")
            self.assertEqual(result[31]["rows"][0]["cells"][2], "32.6%")
            for p in range(22, 26):
                self.assertEqual(
                    [(r["section"], r["cells"][0]) for r in result[p]["rows"]],
                    [
                        (section, label)
                        for section in ("2006–2007", "2008–2009", "2010–2011")
                        for label in (
                            "All ages",
                            "Age < 60",
                            "60 ≤ Age < 65",
                            "65 ≤ Age < 70",
                            "Age ≥ 70",
                        )
                    ],
                )
            for p, values in [
                (22, ["70.4%", "25.4%", "35.8%"]),
                (23, ["13.7%", "29.1%", "16.8%"]),
                (24, ["97.9%", "96.0%", "27.0%"]),
                (25, ["42.5%", "12.6%", "5.5%"]),
            ]:
                self.assertEqual(result[p]["rows"][-1]["cells"][1:], values)
            # Negative columns per row, independently checked against rendered pages.
            for p, expected in {
                30: ["1", "", "16", "1", "", "1", "16", "", ""],
                36: ["12", "13", "2", "", "3", "", "", "123", "123", "", "3"],
                37: ["12", "13", "2", "", "", "", "", "13", "13", "2", ""],
                38: ["123", "123", "", "", "", "", "", "23", "13", "3", ""],
                41: ["", "", "3"],
            }.items():
                for row, columns in zip(result[p]["rows"], expected, strict=True):
                    for i, value in enumerate(row["cells"][1:], 1):
                        negative = str(i) in columns
                        self.assertEqual(value.startswith("−"), negative, (p, row, i))
                        if p != 30:
                            self.assertEqual("(−" in value, negative, (p, row, i))
            self.assertEqual(result[30]["rows"][2]["cells"][1], "−25.2")
            self.assertEqual(result[41]["rows"][2]["cells"][3], "−4.65% (−8.0)")
            self.assertEqual(
                result[41]["header"][3], "Japan / Difference Due to Coefficients"
            )
            table = next(i for i in items if i["page"] == 36)
            data = table_reader.read_table(path, {"paras": []}, item_id=table["id"])
            rows = data["segments"][0]["rows"]
            self.assertEqual(rows[0]["cells"][1], "−6.438 (−9.42)")
            self.assertEqual(
                rows[2]["cells"][:3], ["Age²", "0.00032 (2.40)", "−0.00045 (−2.17)"]
            )
            with patch.dict(table_glyphs.OUTLINES, clear=True):
                data = table_reader.read_table(path, {"paras": []}, item_id=table["id"])
            self.assertFalse(data["segments"][0]["rows"])
            self.assertEqual(data["segments"][0]["issue"], "unmapped_numeric_symbol")
            self.assertEqual(
                data["segments"][0]["original_bounds"], table["regions"][0]["bounds"]
            )


if __name__ == "__main__":
    unittest.main()
