"""Portable negative cases and optional rendered-paper spot checks."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_catalogue as fc
import m1_parse
import server
import store
import table_matrix
import table_prose
import table_reader
import table_segmented_rules as segmented

fitz = m1_parse.pymupdf


class NativeMatrices(unittest.TestCase):
    def test_strict_value_alignment(self):
        for variant in ("valid", "missing", "shifted", "far", "ambiguous", "empty"):
            with self.subTest(variant=variant), fitz.open() as doc:
                page = doc.new_page()
                for y in (40, 60, 110):
                    page.draw_line((30, y), (320, y), width=0.6)
                for j, row in enumerate(
                    [
                        ["Name", "Accuracy", "F1"],
                        ["First", "80.3", "74.3"],
                        ["Second", "0", "-"],
                    ]
                ):
                    for k, value in enumerate(row):
                        if j == 1 and k == 1 and variant == "missing":
                            continue
                        if j and variant == "empty":
                            continue
                        x = (
                            36
                            + 90 * k
                            + (14 if k == 1 and j == 2 and variant == "shifted" else 0)
                        )
                        page.insert_text((x, 54 + 20 * j), value, fontsize=9)
                if variant == "ambiguous":
                    page.draw_line((30, 103), (320, 103))
                result = table_matrix.detect(
                    page,
                    [30, 40, 320, 110],
                    [30, 118 if variant != "far" else 148, 320, 165],
                )
                if variant == "valid":
                    self.assertEqual(result[2][1][0], ["Second", "0", "-"])
                else:
                    self.assertIsNone(result)

    def test_single_column_requires_unambiguous_rules(self):
        for case in ("ok", "next", "column", "caption", "bars", "missing"):
            with self.subTest(case=case), fitz.open() as doc:
                p = doc.new_page()
                for y in [50, 110]:
                    if case != "missing" or y == 50:
                        p.draw_line((40, y), (220, y))
                for y in (65, 80, 95):
                    p.insert_text(
                        (42, y), "The same long line of original text", fontsize=8
                    )
                p.draw_line((219.6, 74), (290, 74))
                if case == "next":
                    p.draw_line((40, 135), (220, 135))
                if case == "column":
                    p.insert_text((190, 65), "45", fontsize=8)
                if case == "bars":
                    p.draw_line((70, 50), (70, 110))
                data = table_prose.detect(
                    p,
                    [78, 31, 182, 45],
                    [[40, 64, 211, 90]] if case == "caption" else [],
                )
                if case == "ok":
                    self.assertEqual(data[1][0][0].count("\n"), 2)
                else:
                    self.assertIsNone(data)

    def test_short_connector_needs_real_ink(self):
        with fitz.open() as doc:
            p = doc.new_page()
            for y in [40, 60]:
                p.draw_line((20, y), (100, y))
                p.draw_line((103, y), (160, y))
            p.draw_line((100, 60), (103, 60))
            self.assertEqual(
                [r.edges for r in segmented.rules(p)],
                [[20, 100], [103, 160], [20, 100, 160]],
            )

    def test_old_record_page_lookup_read_only(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(server, "ROOT", folder),
            patch.object(server, "PAPERS_DIR", str(Path(folder, "papers"))),
            patch.object(store, "STORE_DIR", str(Path(folder, "store"))),
        ):
            path = Path(folder, "papers", "demo.pdf")
            path.parent.mkdir()
            with fitz.open() as doc:
                doc.new_page()
                p = doc.new_page()
                for y in [40, 60, 110]:
                    p.draw_line((30, y), (320, y))
                for x, label in [(38, "Name"), (130, "Score"), (230, "Rank")]:
                    for y, s in [(54, label), (74, "1"), (94, "2")]:
                        p.insert_text((x, y), s, fontsize=9)
                p.insert_text((36, 130), "Table 1: Results", fontsize=10)
                doc.save(path)
            sha = store.sha_of(path)
            para = {
                "page": 2,
                "kind": "caption",
                "text": "Table 1: Results",
                "rects": [{"page": 2, "bbox": [36, 119, 110, 133]}],
            }
            store.save(
                sha,
                {
                    "sha": sha,
                    "parse": {
                        "parse_version": m1_parse.PARSE_VERSION,
                        "paras": [{"page": 1, "kind": "body", "text": "intro"}, para],
                    },
                    "notes": [{"text": "keep"}],
                },
            )
            before = Path(store.store_path(sha)).read_bytes()
            payload = {"path": "papers/demo.pdf", "sha": sha, "page": 2}
            with patch.object(
                m1_parse, "parse_pdf", side_effect=AssertionError("unexpected reparse")
            ):
                (item,) = server.page_targets(payload)["items"]
                self.assertEqual(item["idx"], 1)
                self.assertLess(
                    item["regions"][0]["bounds"][1], item["caption_bounds"][1]
                )
                self.assertFalse(server.page_targets(dict(payload, page=1))["items"])
                for override in (
                    {"page": 0},
                    {"page": True},
                    {"page": 3},
                    {"sha": "wrong"},
                    {"path": "papers/../other.pdf"},
                ):
                    with self.assertRaises(ValueError):
                        server.page_targets(dict(payload, **override))
            self.assertEqual(Path(store.store_path(sha)).read_bytes(), before)

    def test_local_samples(self):
        examples = json.loads(
            (ROOT / "tools/fixtures/matrix_spots.json").read_text(encoding="utf8")
        )
        for sample in examples:
            path = ROOT / "papers_audit" / sample["file"]
            with self.subTest(paper=sample["file"]):
                if not path.is_file():
                    self.skipTest("optional local paper")
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(), sample["sha256"]
                )
                catalogue = fc.catalogue(path, {})
                for number, expected in sample["tables"].items():
                    with self.subTest(number=number):
                        (item,) = [
                            t
                            for t in catalogue
                            if t["kind"] == "table" and t["number"] == number
                        ]
                        self.assertEqual(item["page"], expected[0])
                        seg = table_reader.read_table(path, {}, item_id=item["id"])[
                            "segments"
                        ][0]
                        rows = seg["rows"]
                        self.assertEqual(len(rows), expected[1])
                        self.assertEqual(len(seg["header"]), expected[2])
                        for idx, col, value in expected[3:]:
                            self.assertIn(value, rows[idx]["cells"][col])
                        for row in rows:
                            self.assertEqual(
                                len(row.get("header", seg["header"])), len(row["cells"])
                            )
                            x, y, r, b = row["bounds"]
                            left, top, right, bottom = seg["bounds"]
                            self.assertTrue(
                                left <= x < r <= right and top <= y < b <= bottom
                            )
                        if item.get("parallel_lists"):
                            self.assertEqual(
                                len({r["cells"][1] for r in rows}), len(rows)
                            )
                            self.assertEqual(sum(r["cells"][0] == "-" for r in rows), 6)
                            self.assertLess(rows[0]["bounds"][2], rows[-1]["bounds"][0])
                        if any("header" in r for r in rows):
                            self.assertEqual(rows[6]["header"][1], "ka")
                            self.assertEqual(rows[-1]["header"][-1], "avg")
                            self.assertNotEqual(rows[0]["section"], rows[-1]["section"])


if __name__ == "__main__":
    unittest.main()
