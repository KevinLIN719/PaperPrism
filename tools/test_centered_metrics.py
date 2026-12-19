"""Do not borrow a ruled table from a neighboring caption."""

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_catalogue
import m1_parse
import table_centered_metrics
import table_reader


class CenteredMetrics(unittest.TestCase):
    def test_strict_alignment_and_caption_ownership(self):
        for variant in ("valid", "foreign", "shifted", "missing", "partial", "far"):
            with self.subTest(variant=variant), m1_parse.pymupdf.open() as doc:
                page = doc.new_page(width=380, height=640)
                for y, weight in [(80, 1), (98, 0.5), (155, 1)]:
                    if variant == "partial" and y == 155:
                        continue
                    page.draw_line((40, y), (340, y), width=weight)
                for row in range(4):
                    for col in range(5):
                        value = "ABCDE"[col] if not row else str(row + col)
                        if variant == "missing" and row == 1 and col == 2:
                            continue
                        shift = (
                            9 if variant == "shifted" and row == 2 and col == 4 else 0
                        )
                        page.insert_text(
                            (50 + col * 63 + shift, 92 + row * 18), value, fontsize=8
                        )
                box = [40, 50, 340, 67 if variant == "far" else 78]
                others = [[40, 112, 332, 124]] if variant == "foreign" else []
                layout = table_centered_metrics.detect(page, box, others)
                if variant == "valid":
                    self.assertEqual(layout[1], list("ABCDE"))
                    self.assertEqual(layout[2][0][0], list("12345"))
                else:
                    self.assertIsNone(layout)

    def test_real_tables_with_shared_page_and_sparse_symbols(self):
        sample = json.loads(
            (ROOT / "tools/fixtures/centered_metrics.json").read_text(encoding="utf8")
        )
        path = ROOT / "papers_audit" / sample["file"]
        if not path.exists():
            self.skipTest("optional source unavailable")
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(), sample["sha256"]
        )
        parsed = {"paras": m1_parse.parse_pdf(str(path))}
        before = json.dumps(parsed, sort_keys=True)
        catalogue = figure_catalogue.catalogue(path, parsed)
        tables = [item for item in catalogue if item["kind"] == "table"]
        self.assertEqual(len(tables), len(sample["tables"]))
        with m1_parse.pymupdf.open(path) as doc:
            for expected in sample["tables"]:
                with self.subTest(number=expected["number"]):
                    item = next(
                        it for it in tables if it["number"] == expected["number"]
                    )
                    self.assertEqual(item["page"], expected["page"])
                    self.assertEqual(len(item["regions"]), 1)
                    box = item["regions"][0]["bounds"]
                    page = doc[item["page"] - 1]
                    for i, x in enumerate(box):
                        self.assertAlmostEqual(
                            x * (page.rect.height if i % 2 else page.rect.width),
                            expected["bounds"][i],
                            delta=1,
                        )
                    segments = table_reader.read_table(
                        path, parsed, item_id=item["id"]
                    )["segments"]
                    self.assertEqual(len(segments), 1)
                    result = segments[0]
                    self.assertEqual(result["header"], expected["header"].split("|"))
                    self.assertEqual(
                        [r["cells"] for r in result["rows"]],
                        [s.split("|") for s in expected["rows"]],
                    )
                    self.assertEqual(result["bounds"], box)
                    for row in result["rows"]:
                        self.assertTrue(
                            box[1] <= row["bounds"][1] < row["bounds"][3] <= box[3]
                        )
        self.assertEqual(json.dumps(parsed, sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()
