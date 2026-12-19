"""Caption-adjacent image mask borders and optional VGG regression."""

import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_catalogue
import table_reader
import table_mask_grid


class MaskGrid(unittest.TestCase):
    def test_double_rules_and_incomplete_edges(self):
        p = Mock()
        p.get_text.return_value = ["a", "b", "c", "d"]
        cap = [40, 10, 160, 29]
        lines = [(20, y, 180, y + 0.4) for y in [30, 40, 50, 53, 63]]
        edges = [(x, y, x + 0.4, y + 10) for x in [20, 90, 179.6] for y in [30, 40, 53]]

        def detect(rectangles, kind="fill-imgmask"):
            p.get_bboxlog.return_value = [(kind, r) for r in rectangles]
            return table_mask_grid.locate(p, cap)

        self.assertEqual(detect(lines + edges), [20, 30, 180, 63])
        self.assertIsNone(detect(lines + edges[:-1]))
        self.assertIsNone(detect(lines + edges, "fill-image"))
        self.assertIsNone(detect(lines))
        p.get_text.return_value = []
        self.assertIsNone(detect(lines + edges))

    def test_vgg(self):
        path = ROOT / "papers_audit/c9_arxiv_clip_rn.pdf"
        if not path.exists():
            self.skipTest("optional local sample")
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            "83728f9efc21081792902b4c17a4657022d1e4a92ec81655c2427f4ef0755e50",
        )
        items = [
            it for it in figure_catalogue.catalogue(path, {}) if it["kind"] == "table"
        ]
        self.assertEqual([it["number"] for it in items], list(map(str, range(1, 13))))
        for item, count in zip(items, [16, 1, 12, 10, 6, 6, 15, 3, 4, 4, 2, 5]):
            with self.subTest(table=item["number"]):
                self.assertEqual(item.get("matrix_layout"), "mask")
                seg = table_reader.read_table(path, {}, item_id=item["id"])["segments"][
                    0
                ]
                rows = seg["rows"]
                self.assertEqual(len(rows), count)
                for row in rows:
                    self.assertEqual(len(row["cells"]), len(seg["header"]))
                    x, y, r, b = row["bounds"]
                    self.assertTrue(0 <= x < r <= 1 and 0 <= y < b <= 1)
                if item["number"] == "4":
                    self.assertEqual(seg["header"][2], "smallest image side / test (Q)")
                    self.assertEqual(rows[-1]["group_label"], "E")
                    self.assertEqual(rows[-1]["cells"][-2:], ["24.8", "7.5"])
                if item["number"] == "5":
                    self.assertEqual(
                        rows[-1]["cells"], ["", "multi-crop & dense", "24.4", "7.1"]
                    )


if __name__ == "__main__":
    unittest.main()
