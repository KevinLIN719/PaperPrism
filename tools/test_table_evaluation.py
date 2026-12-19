import unittest

from tools.evaluate_table_holdout import shape_changes, validate_cases, cell_changes
from tools.compare_pdf_catalogues import compare


class Evaluation(unittest.TestCase):
    def test_same_shape_with_wrong_value_or_panel(self):
        segment = {
            "header": ["A"],
            "rows": [{"cells": [""]}, {"header": ["B"], "cells": ["✓"]}],
        }
        anchors = [[1, 1, "A", ""], [2, 1, "B", "✓"]]
        self.assertEqual(cell_changes(segment, anchors), [])
        segment["rows"][0]["cells"] = ["✓"]
        segment["rows"][1]["header"] = ["A"]
        self.assertEqual(len(cell_changes(segment, anchors)), 2)
        self.assertIsNone(cell_changes(segment, [[3, 1, "A", ""]])[0]["actual"])
        with self.assertRaises(ValueError):
            cell_changes(segment, [[0, 1, "A", ""]])

    def test_strict_shape_regression(self):
        expected = [["3", 17, 19, 76], ["3", 18, 26, 104]]
        before = [
            {"number": "3", "page": p, "rows": r, "cells": c} for _, p, r, c in expected
        ]
        self.assertEqual(shape_changes(before, expected), [])
        self.assertEqual(shape_changes(before[:1], expected)[0]["page"], 18)
        self.assertEqual(
            shape_changes([before[0], dict(before[1], rows=0, cells=0)], expected)[0][
                "actual"
            ],
            [0, 0],
        )
        self.assertEqual(
            shape_changes([dict(before[0], cells=75), before[1]], expected)[0][
                "actual"
            ],
            [19, 75],
        )

    def test_geometry_and_corpus_drift_are_distinct(self):
        def sample(digest, bounds):
            item = {
                "id": "stable",
                "label": "Table 1",
                "page": 2,
                "regions": [{"page": 2, "bounds": b} for b in bounds],
            }
            return {
                "papers": [{"sha256": digest, "path": "sample.pdf", "items": [item]}]
            }

        original = sample("a", [[0, 0, 0.5, 0.5]])
        self.assertEqual(compare(original, original)["unchanged_items"], 1)
        self.assertEqual(
            compare(original, sample("a", []))["changes"][0]["fields"], ["lost_region"]
        )
        self.assertEqual(
            compare(original, sample("a", [[0, 0, 0.6, 0.5]]))["changes"][0]["fields"],
            ["bounds"],
        )
        changed = compare(original, sample("b", []))
        self.assertEqual(changed["compared_papers"], 0)
        self.assertEqual(changed["removed_papers"], ["sample.pdf"])

    def test_rejects_overlap_and_duplicates_by_content(self):
        sample = {"path": "one.pdf", "sha256": "a" * 64}
        renamed = {**sample, "path": "two.pdf"}
        with self.assertRaisesRegex(ValueError, "development"):
            validate_cases([renamed], [sample])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_cases([sample, renamed])
        with self.assertRaisesRegex(ValueError, "Empty"):
            validate_cases([])
        validate_cases([{"path": "three.pdf", "sha256": "b" * 64}], [sample])
