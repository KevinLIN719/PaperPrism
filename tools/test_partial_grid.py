"""Regression tests for a native grid that joins several metrics into one cell."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_catalogue as catalogue
import m1_parse
import table_partial_grid
import table_reader


class PartialGrid(unittest.TestCase):
    def test_alignment_and_empty_columns(self):
        for variant in ("regular", "moved", "blank", "no_rule", "duplicate", "overlap"):
            with self.subTest(variant=variant), m1_parse.pymupdf.open() as doc:
                page = doc.new_page(width=400, height=300)
                for y in (40, 60, 116):
                    page.draw_line((40, y), (360, y))
                if variant != "no_rule":
                    page.draw_line((165, 40), (165, 116))
                headers = [
                    "Model",
                    "Accuracy",
                    "Time" if variant != "duplicate" else "Accuracy",
                ]
                for i, line in enumerate(
                    [
                        headers,
                        ["Large", "1.0", "45"],
                        ["Medium", "2.0", "42"],
                        ["Small", "3.0", "33"],
                    ]
                ):
                    for j, value in enumerate(line):
                        if variant == "blank" and (i, j) == (2, 2):
                            continue
                        x = [50, 200, 290][j]
                        if variant == "moved" and (i, j) == (2, 2):
                            x += 20
                        if variant == "overlap" and (i, j) == (1, 1):
                            value = "1234567890123456789012345"
                        page.insert_text((x, 54 + i * 17), value, fontsize=8)
                item = {
                    "page": 1,
                    "idx": 1,
                    "caption": "Table 1",
                    "regions": [
                        {
                            "page": 1,
                            "bounds": catalogue.normalized([40, 40, 360, 116], page),
                        }
                    ],
                }
                segment = table_partial_grid.read(page, item, catalogue.normalized)
                if variant == "regular":
                    self.assertEqual(segment["header"], headers)
                    self.assertEqual(
                        segment["rows"][2]["cells"], ["Small", "3.0", "33"]
                    )
                else:
                    self.assertIsNone(segment)

    def test_printed_group_boundaries(self):
        for variant in (
            "ok",
            "wrong_label",
            "no_sign",
            "overlap",
            "extra",
            "cross_group",
            "missing",
        ):
            with self.subTest(variant=variant), m1_parse.pymupdf.open() as doc:
                page = doc.new_page(width=400, height=300)
                for y in (40, 80, 130):
                    page.draw_line((40, y), (360, y))
                for x in (110, 240):
                    page.draw_line((x, 60), (x + 110, 60))
                    title = "Group A" if x == 110 else "Group B"
                    page.insert_text(
                        (x + (14 if variant == "wrong_label" else 40), 54),
                        title,
                        fontsize=8,
                    )
                page.insert_text((42, 74), "Model", fontsize=8)
                for j, x in enumerate([120, 180, 250, 310]):
                    page.insert_text((x, 74), ["Speed", "Time"][j % 2], fontsize=8)
                for i, label in enumerate(["Baseline", "+Change"]):
                    y = 96 + i * 20
                    page.insert_text((42, y), label, fontsize=8)
                    for j, x in enumerate([120, 180, 250, 310]):
                        text = "32 ±0.3"
                        if i == 1 and j == 2:
                            if variant == "no_sign":
                                text = "32 0.3"
                            if variant == "overlap":
                                x = 274
                            if variant == "cross_group":
                                x = 222
                            if variant == "missing":
                                continue
                        page.insert_text((x, y), text, fontsize=8)
                    if variant == "extra":
                        page.insert_text((88, y), "0", fontsize=8)
                item = {
                    "idx": None,
                    "page": 1,
                    "caption": "Table 2",
                    "regions": [
                        {
                            "page": 1,
                            "bounds": catalogue.normalized([40, 40, 360, 130], page),
                        }
                    ],
                }
                s = table_partial_grid.read(
                    page, item, catalogue.normalized, horizontal=True
                )
                if variant == "ok":
                    self.assertEqual(
                        s["header"],
                        [
                            "Model",
                            "Group A / Speed",
                            "Group A / Time",
                            "Group B / Speed",
                            "Group B / Time",
                        ],
                    )
                    self.assertEqual(s["rows"][1]["section"], "Baseline")
                else:
                    self.assertIsNone(s)

    def test_stub_matrix_needs_alignment(self):
        def cell(x, y, label):
            return table_partial_grid.Cell(
                table_partial_grid.Rect(x, y, x + 15, y + 7), label
            )

        for variant in ("ok", "shift", "unknown", "blank", "wrong_rule"):
            header = [cell(x, 10, t) for x, t in zip([60, 100, 140], "ABC")]
            rows = [
                [
                    cell(5, y, name),
                    cell(60, y, "-"),
                    cell(100, y, "0.55"),
                    cell(140, y, "0.74"),
                ]
                for y, name in zip([30, 50, 70], ["Alpha", "Beta", "Gamma"])
            ]
            if variant == "shift":
                rows[1][2].box.x0 += 9
            if variant == "unknown":
                rows[1][2].value = "�0.55"
            if variant == "blank":
                rows[1].pop()
            result = table_partial_grid.stub_matrix(
                [[header], rows],
                75 if variant == "wrong_rule" else 40,
                {"page": 1},
                lambda b, p: list(b),
                None,
            )
            if variant == "ok":
                self.assertEqual(result[0]["header"], ["", "A", "B", "C"])
                self.assertEqual(result[0]["cells"], ["Alpha", "-", "0.55", "0.74"])
            else:
                self.assertIsNone(result)

    def test_local_grouped_samples(self):
        cases = {
            "c6_two_in_one_acl.pdf": [
                ("1", 3, 13),
                ("2", 4, 6),
                ("3", 4, 4),
                ("5", 9, 6),
            ],
            "c1_jmlr.pdf": [("5", 14, 12)],
            "c8_arxiv_cjk.pdf": [("3", 7, 4)],
        }
        for filename, checks in cases.items():
            path = ROOT / "papers_audit" / filename
            with self.subTest(paper=filename):
                if not path.exists():
                    self.skipTest("Optional source PDF unavailable")
                items = {
                    (t["number"], t["page"]): t
                    for t in catalogue.catalogue(path, {"paras": []})
                    if t["kind"] == "table"
                }
                for key, page, n in checks:
                    item = items[key, page]
                    seg = table_reader.read_table(path, {}, item_id=item["id"])[
                        "segments"
                    ][0]
                    rows = seg["rows"]
                    self.assertEqual(len(rows), n)
                    if page == 3:
                        # One of the uncertainty cells contains two plain numbers.
                        self.assertIn("84.77 0.41", seg["warning"])
                        self.assertEqual(rows[8]["cells"][9], "84.77 0.41")
                        self.assertEqual(rows[8]["section"], "RoBERTa")
                    elif page == 14:
                        self.assertEqual(
                            [len(row["cells"]) for row in rows], [5] * 8 + [4] * 4
                        )
                        self.assertEqual(rows[4]["header"][1], "XSum")
                        self.assertEqual(rows[8]["header"][1], "CB Web QA")
                        self.assertEqual(
                            rows[-1]["cells"][1:], ["31.3", "29.5", "36.9"]
                        )
                    elif page == 7:
                        self.assertEqual(
                            rows[0]["cells"][1:], ["-", "0.99", "0.46", "0.92"]
                        )
                        self.assertEqual(rows[1]["cells"][2], "-")
                    elif key == "2":
                        self.assertEqual(rows[0]["header"][5], "DE-EN / BLEU (↑)")
                        self.assertEqual(rows[0]["cells"][5], "22.81 ±0.35")
                        self.assertEqual(rows[-1]["section"], "M-BART (small dataset)")
                        self.assertEqual(rows[-1]["cells"][-1], "96 ±1")
                    elif key == "3":
                        self.assertEqual(rows[0]["cells"][1], "38.21 ±0.05")
                    else:
                        self.assertEqual(rows[-1]["section"], "BART (small dataset)")
                        self.assertEqual(rows[-1]["cells"][-1], "95 ±2")

    def test_local_grid(self):
        path = ROOT / "papers_audit/c1_jmlr.pdf"
        if not path.exists():
            self.skipTest("Optional multi-panel PDF unavailable")
        items = {
            t["number"]: t
            for t in catalogue.catalogue(path, {"paras": []})
            if t["kind"] == "table"
        }
        results = {}
        for key, count in [("7", 4), ("8", 3), ("9", 14), ("10", 5)]:
            data = table_reader.read_table(
                path, {"paras": []}, item_id=items[key]["id"]
            )
            segment = data["segments"][0]
            self.assertEqual(data["mode"], "separate")
            self.assertEqual(segment["extraction"], "native_partial_grid")
            self.assertEqual(len(segment["rows"]), count)
            for row in segment["rows"]:
                self.assertEqual(len(row["header"]), len(row["cells"]))
                self.assertTrue(row["bounds"][1] < row["bounds"][3])
            results[key] = segment["rows"]
        self.assertEqual(results["7"][0]["header"][2], "Sparse / 1.1B")
        self.assertEqual(
            results["7"][0]["cells"][1:],
            ["-1.636", "-1.505", "-1.474", "-1.444", "-1.432", "-1.427"],
        )
        self.assertEqual(results["8"][-1]["cells"][-1], "(30%) 76.6")
        rows = results["9"]
        self.assertEqual(rows[0]["cells"][4], "✓")
        self.assertEqual(rows[6]["cells"][4], "")
        self.assertEqual(len(rows[6]["header"]), 8)
        self.assertEqual(len(rows[7]["header"]), 6)
        self.assertEqual(
            rows[-1]["cells"], ["Switch-C", "1", "15", "2048", "-1.096", "-1.043"]
        )
        self.assertEqual(results["10"][0]["header"][2], "Quality @100k Steps (↑)")
        self.assertEqual(
            results["10"][-1]["cells"][-3:], ["[diverges]", "[diverges]", "–"]
        )


if __name__ == "__main__":
    unittest.main()
