"""Bilingual split-stroke table regressions, independent of the user's library."""

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_catalogue
import m1_parse
import table_reader
import table_segmented_rules as segmented


class SegmentedRules(unittest.TestCase):
    def make_grid(self, page, offset=0, missing=False, broken=False):
        for y, weight in [(110, 1), (130, 0.4), (180, 1)]:
            page.draw_line((offset + 30, y), (offset + 90, y), width=weight)
            gap = 5 if broken and y == 130 else 0
            page.draw_line((offset + 90 + gap, y), (offset + 215, y), width=weight)
        for i, row in enumerate(
            [("Model", "Score"), ("Alpha", "13.2"), ("Beta", "2.15")]
        ):
            for j, value in enumerate(row):
                if missing and (i, j) == (2, 1):
                    continue
                page.insert_text(
                    (offset + 45 + 75 * j, 124 + i * 21), value, fontsize=9
                )

    def test_separate_columns_and_no_fabricated_missing_cells(self):
        with m1_parse.pymupdf.open() as doc:
            page = doc.new_page(width=510, height=640)
            self.make_grid(page)
            self.make_grid(page, 250, missing=True)
            caps = [
                {"text": "Table 1 表 1", "bbox": [60 + x, 88, 199 + x, 103]}
                for x in [0, 250]
            ]
            for index, cap in enumerate(caps):
                box = segmented.locate(page, cap, caps)
                self.assertEqual(box, [30 + 250 * index, 110, 215 + 250 * index, 180])
                item = {
                    "page": 1,
                    "idx": None,
                    "caption": cap["text"],
                    "segmented_rules": True,
                    "regions": [{"bounds": figure_catalogue.normalized(box, page)}],
                }
                data = segmented.read(page, item, figure_catalogue.normalized)
                if index:
                    self.assertIsNone(data)
                else:
                    self.assertEqual(data["header"], ["Model", "Score"])
                    self.assertEqual(data["rows"][1]["cells"], ["Beta", "2.15"])
            self.assertIsNone(
                segmented.locate(page, caps[0], caps + [{"bbox": [41, 123, 170, 148]}])
            )

    def test_gaps_and_wrong_caption_position_decline(self):
        with m1_parse.pymupdf.open() as doc:
            page = doc.new_page()
            self.make_grid(page, broken=True)
            self.make_grid(page, 250)
            for x, y in [(0, 103), (250, 80), (250, 121)]:
                cap = {"text": "Table 2 表 2", "bbox": [60 + x, y - 12, 195 + x, y]}
                self.assertIsNone(segmented.locate(page, cap, [cap]))

    def test_reviewed_local_papers(self):
        fixtures = json.loads(
            (ROOT / "tools/fixtures/segmented_rules.json").read_text(encoding="utf8")
        )
        for paper in fixtures:
            with self.subTest(pdf=paper["file"]):
                path = ROOT / "papers_audit" / paper["file"]
                if not path.is_file():
                    self.skipTest("optional paper unavailable")
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(), paper["sha256"]
                )
                parsed = {"paras": m1_parse.parse_pdf(str(path))}
                before = json.dumps(parsed, sort_keys=True)
                items = figure_catalogue.catalogue(path, parsed)
                with m1_parse.pymupdf.open(path) as doc:
                    for gold in paper["tables"]:
                        with self.subTest(number=gold["number"]):
                            found = [
                                it
                                for it in items
                                if it["page"] == gold["page"]
                                and it["kind"] == "table"
                                and it["number"] == gold["number"]
                            ]
                            self.assertEqual(len(found), 1)
                            item = found[0]
                            self.assertIn("表", item["caption"])
                            self.assertEqual(len(item["regions"]), 1)
                            page = doc[item["page"] - 1]
                            for k, v in enumerate(item["regions"][0]["bounds"]):
                                self.assertAlmostEqual(
                                    v
                                    * (
                                        page.rect.width
                                        if k % 2 == 0
                                        else page.rect.height
                                    ),
                                    gold["bounds"][k],
                                    delta=1,
                                )
                            segment = table_reader.read_table(
                                path, parsed, item_id=item["id"]
                            )["segments"][0]
                            self.assertEqual(segment["header"], gold["header"])
                            self.assertEqual(
                                segment["header_note"], gold.get("note", "")
                            )
                            self.assertEqual(
                                [r["cells"] for r in segment["rows"]], gold["rows"]
                            )
                            for r in segment["rows"]:
                                if not r["cells"][0]:
                                    self.assertTrue(r["group_label"])
                                    if gold["number"] in ("7", "8"):
                                        self.assertIn("IT4RE", r["group_label"])
                            for row in segment["rows"]:
                                self.assertEqual(row["page"], gold["page"])
                                x0, y0, x1, y1 = row["bounds"]
                                a, b, c, d = segment["bounds"]
                                self.assertTrue(a <= x0 < x1 <= c and b <= y0 < y1 <= d)
                self.assertEqual(json.dumps(parsed, sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()
