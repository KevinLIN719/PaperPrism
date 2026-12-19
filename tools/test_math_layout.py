"""Geometry-only tests. No PDFs, network calls or model keys required."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from table_math_layout import complexity, extend_grid, preview_targets
from table_checklist_bands import heading, split_row


def span(text, y=40, size=8):
    return {"text": text, "size": size, "origin": (0, y)}


def word(x, y, text):
    return (x, y, x + 6, y + 6, text, x, y)


def line(x, y, r, b):
    return {"rect": SimpleNamespace(x0=x, y0=y, x1=r, y1=b, width=r - x, height=b - y)}


class MathTests(unittest.TestCase):
    def test_integer_exponents_keep_parentheses(self):
        self.assertEqual(
            complexity([span("O(H(logT+N"), span("2", 37, 5), span("))")]),
            "O(H(log T+N²))",
        )

    def test_ambiguous_math_not_transcribed(self):
        for part in (
            span("2", 43, 5),
            span("2"),
            span("i", 37, 5),
            span("�"),
            span(")"),
            span("2", 37, 8),
        ):
            self.assertIsNone(complexity([span("O(N"), part, span(")")]))
        self.assertIsNone(complexity([span("O(H(T)")]))
        self.assertIsNone(complexity([span("O(N)O(K)")]))

    def setUp(self):
        self.page = Mock()
        self.page.rect = SimpleNamespace(width=200, height=200)
        self.bounds = [0, 0, 1, 1]
        self.rules = [line(0, y, 200, y) for y in (20, 35, 65, 80, 100)]
        self.dividers = [
            line(x, a, x, b)
            for x in (55, 130)
            for a, b in [(23, 32), (38, 62), (68, 77), (83, 98)]
        ]
        self.page.get_drawings.return_value = self.rules + self.dividers

    def test_cutoff_recovered_only_with_repeated_verticals(self):
        args = (self.page, [0, 35, 200, 65], [0, 0, 200, 10])
        self.assertEqual(extend_grid(*args, []), [0, 20, 200, 100])
        self.assertIsNone(extend_grid(*args, [[0, 60, 200, 80]]))
        self.page.get_drawings.return_value.pop()
        self.assertIsNone(extend_grid(*args, []))

    def test_method_targets_require_one_label_per_row(self):
        labels = [word(80, 40, "A [1]"), word(80, 69, "B [2]"), word(80, 85, "C [3]")]
        self.page.get_text.return_value = labels
        self.assertEqual(
            [t["label"] for t in preview_targets(self.page, self.bounds)],
            ["A [1]", "B [2]", "C [3]"],
        )
        labels.pop()
        self.assertEqual(preview_targets(self.page, self.bounds), [])

    def test_markers_are_relative_to_crop(self):
        markers = [word(55, 57, "➀Q"), word(55, 77, "➁O"), word(55, 97, "➂V")]
        self.page.get_text.return_value = markers
        bounds = [0.25, 0.25, 0.75, 0.75]
        self.assertEqual(
            [t["position"] for t in preview_targets(self.page, bounds)], [0.1, 0.3, 0.5]
        )
        for broken in (word(55, 97, "➃V"), word(58, 97, "➂V"), word(55, 79, "➂V")):
            self.page.get_text.return_value = markers[:-1] + [broken]
            self.assertEqual(preview_targets(self.page, bounds), [])

    def test_stacked_header_and_incomplete_checklist_row(self):
        upper = [word(x, 10, name) for x, name in zip(range(10, 71, 10), "ABCDEFG")]
        lower = [word(x, 20, "units") for x in range(20, 71, 10)]
        head = heading(upper + lower)
        self.assertEqual(head[1][4], "B units")
        row = [word(x, 40, "✓") for x in range(10, 71, 10)]
        self.assertEqual(split_row(row, head), ["✓"] * 7)
        self.assertIsNone(split_row(row[:-1], head))
        self.assertIsNone(heading(upper + lower[:-1]))
