"""Caption-last geometry and cell integrity. Optional local PDFs stay offline."""

import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import figure_catalogue as catalogue
import table_reader
from table_above_caption import Rect, locate
from table_caption_rows import labeled_text, numeric


def line(x, y, value):
    return (x, y, x + 20, y + 7, value)


class AboveCaption(unittest.TestCase):
    def test_rules_need_text_and_clear_caption_gap(self):
        page = Mock(rect=Rect(0, 0, 600, 800))
        page.get_drawings.return_value = [
            dict(rect=Rect(40, y, 300, y)) for y in (40, 60, 120)
        ]
        cap = [50, 129, 290, 143]
        words = [line(x, y, "one") for x in (50, 100, 150, 200) for y in (45, 65, 75)]
        page.get_text.return_value = words
        self.assertEqual(locate(page, cap, []), [40, 39, 300, 121])
        self.assertIsNone(locate(page, cap, [[50, 80, 220, 90]]))
        page.get_text.return_value = words[1::3]
        self.assertIsNone(locate(page, cap, []))

    def test_repeated_text_needs_aligned_keys(self):
        lines = []
        for i in range(4):
            lines.extend(
                [
                    line(10, i * 20 + 2, ["Key:", "Value:"][i % 2]),
                    line(60, i * 20 + 2, "content"),
                ]
            )
        edges = [0, 20, 40, 60, 80]
        self.assertEqual(len(labeled_text(lines, edges)[1]), 4)
        self.assertIsNone(labeled_text(lines[:-1], edges))
        self.assertIsNone(labeled_text(lines[:-1] + [line(40, 62, "offset")], edges))
        self.assertIsNone(labeled_text(lines + [line(100, 62, "extra")], edges))

    def test_numeric_keeps_citations_and_rejects_incomplete_data(self):
        rows = [line(i * 50, 0, h) for i, h in enumerate(["Model", "A", "B"])]
        for y in [12, 24, 36]:
            rows.extend([line(0, y, "M"), line(50, y, "3.2"), line(100, y, "4.1 [5]†")])
        self.assertEqual(numeric(rows, [])[1][-1][0][-1], "4.1 [5]†")
        self.assertIsNone(numeric(rows[:-1], []))
        self.assertIsNone(numeric(rows[:-1] + [line(100, 36, "?")], []))

    def test_optional_real_pages(self):
        checks = [
            ("c1_cvpr_mae", 5, "1", 0, None),
            ("c1_cvpr_mae", 8, "6", 5, "58.0 [40]‡"),
            ("c1_iccv_maskrcnn", 6, "2", 0, None),
            ("c2_natsr", 5, "2", 4, None),
            ("c2_natsr", 7, "6", 1, "344,073 ± 684\n% RSD = 0.2"),
            ("c5_llama2", 9, "5", 4, None),
            ("c5_llama2", 47, "17", 2, "7.3"),
            ("c5_llama2", 54, "30", 4, "100%"),
            ("c5_llama2", 60, "35", 6, None),
            ("c5_llama2", 66, "41", 6, None),
            ("c5_gpt4", 9, "3", 0, None),
            ("c5_palm", 72, "27", 0, None),
        ]
        for name, page, num, count, last in checks:
            with self.subTest(name=name, page=page):
                path = (
                    Path(__file__).resolve().parents[1]
                    / "papers_audit"
                    / (name + ".pdf")
                )
                if not path.exists():
                    self.skipTest("optional local PDFs unavailable")
                items = catalogue.catalogue(path, {}, page_no=page)
                (item,) = [
                    it for it in items if it["kind"] == "table" and it["number"] == num
                ]
                self.assertTrue(item["above_caption"])
                self.assertLess(
                    item["regions"][0]["bounds"][3], item["caption_bounds"][1]
                )
                # Only evaluate the specified physical page.
                item["continuation_ids"] = []
                with patch.object(catalogue, "catalogue", return_value=[item]):
                    seg = table_reader.read_table(path, {}, item_id=item["id"])[
                        "segments"
                    ][0]
                self.assertEqual(len(seg["rows"]), count)
                if last:
                    self.assertEqual(seg["rows"][-1]["cells"][-1], last)
                if num == "27":
                    self.assertIn("末段", seg["warning"])
