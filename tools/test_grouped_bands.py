"""Small geometry fixtures for grouped table extraction."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from table_grouped_bands import circled, numbered_band, repeated_metrics
from table_nested_bands import centered_pairs, scored_task


def word(x, y, value, width=8):
    return (x, y - 4, x + width, y + 4, value, x, y)


def mark(x, y, digit):
    return [word(x, y, digit, 4), word(x - 2, y, "\u20dd")]


class NumberedTests(unittest.TestCase):
    def setUp(self):
        self.head = [word(0, 0, "Group"), word(30, 0, "Text"), word(120, 0, "Code")]
        self.words = [
            word(0, 20, "A"),
            word(30, 10, "A 1. First"),
            word(30, 20, "more"),
            word(30, 30, "A2. Second"),
        ]
        self.marks = mark(121, 10, "1") + mark(132, 10, "3") + mark(121, 30, "2")

    def test_independent_codes_and_continuation(self):
        result = numbered_band(self.words, self.marks[::-1], self.head)
        self.assertEqual(
            [r[0] for r in result],
            [["A", "A 1. First\nmore", "①③"], ["A", "A2. Second", "②"]],
        )

    def test_digit_requires_unique_centered_circle(self):
        pair = mark(100, 10, "1")
        for broken in (
            pair[:1],
            pair[1:],
            pair * 2,
            [pair[0], word(100, 10, "\u20dd")],
            pair + [word(120, 10, "?")],
        ):
            self.assertIsNone(circled(broken))

    def test_skip_duplicate_or_mixed_prefix(self):
        for value in ("A3. Invalid", "A1. Duplicate", "B2. Mixed", "A2."):
            self.assertIsNone(
                numbered_band(
                    self.words[:-1] + [word(30, 30, value)], self.marks, self.head
                )
            )

    def test_unused_code_invalidates_band(self):
        self.assertIsNone(
            numbered_band(self.words, self.marks + mark(120, 20, "4"), self.head)
        )


class GroupTests(unittest.TestCase):
    def test_repeated_groups_match_order(self):
        rules = [
            SimpleNamespace(x0=58, x1=70, y0=14),
            SimpleNamespace(x0=80, x1=116, y0=14),
        ]
        words = [
            word(0, 5, "Group"),
            word(30, 5, "Item"),
            word(60, 5, "Size"),
            word(94, 5, "Scores"),
        ]
        words.extend(word(x, 20, v) for x, v in zip((60, 83, 106), "XYZ"))
        for y, label in [(30, "A"), (70, "B")]:
            words.append(word(0, y, label))
            for i, key in enumerate("abc"):
                words.extend(
                    word(x, y + 10 * i, v)
                    for x, v in zip((30, 60, 83, 106), (key, "12", "—", "3.4"))
                )

        def read(data):
            return repeated_metrics(rules, [0, 25, 65, 105], data)

        head, records, _ = read(words)
        self.assertEqual(head[-1], "Scores / Z")
        self.assertEqual(records[-1][0], ["B", "c", "12", "—", "3.4"])
        self.assertIsNone(read(words[:-1]))
        self.assertIsNone(read(words[:-4] + [word(30, 90, "a")] + words[-3:]))
        self.assertIsNone(read(words[:-1] + [word(106, 90, "?")]))

    def test_centers_and_line_gaps_both_required(self):
        tasks = [word(10, 15, "X"), word(10, 34, "Y")]
        lines = [word(30, y, "value") for y in (10, 20, 34)]
        self.assertEqual(
            [len(cell) for _, cell in centered_pairs(tasks, lines)], [2, 1]
        )
        self.assertIsNone(centered_pairs(tasks, lines[:-1]))
        self.assertIsNone(centered_pairs(tasks, lines + [lines[-1]]))
        self.assertIsNone(centered_pairs(tasks, lines[:-1] + [word(30, 42, "late")]))

    def test_shared_score_and_multiple_prompts(self):
        head = [word(x, 0, "header") for x in (0, 30, 60, 90, 120)]
        words = [
            word(0, 20, "Task"),
            word(30, 20, "Data"),
            word(120, 20, "—"),
            word(60, 10, "One"),
            word(90, 10, "2"),
            word(60, 30, "Two"),
            word(90, 30, "3"),
        ]

        def read(data):
            return scored_task(data, head, 0, 40, [20], 50, 110)

        self.assertEqual(read(words)[1][0], ["Task", "Data", "Two", "3", "—"])
        self.assertIsNone(read(words[:-1]))
        self.assertIsNone(read(words + [word(90, 30, "4")]))
        self.assertIsNone(read(words + [word(60, 20, "stray")]))
