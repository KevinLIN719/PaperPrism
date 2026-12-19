import unittest

import m1_parse
from table_dense_settings import grid, grouped, line_text, wrap_labels
from table_direction_panels import headings, scores
from table_feature_grid import checks, expand
from table_measurement_panels import panel


def word(x, y, value, line=0):
    return (x, y, x + 8, y + 6, value, int(y), line, 0)


class DirectionPanels(unittest.TestCase):
    def setUp(self):
        self.rules = [m1_parse.pymupdf.Rect(x, 10, x + 40, 10) for x in (30, 80)]
        self.head = [
            word(0, 6, "Name"),
            word(46, 0, "A"),
            word(96, 0, "B"),
            (36, 12, 90, 18, "a↑b↓c↑", 1, 0, 0),
            word(106, 12, "d↓"),
        ]
        self.xs = [40, 60, 90, 110]

    def test_joined_across_group_boundary(self):
        self.assertEqual(
            headings(self.head, self.rules, self.xs),
            ["Name", "A / a↑", "A / b↓", "B / c↑", "B / d↓"],
        )
        self.assertIsNone(headings(self.head, self.rules, [40, 60, 95, 110]))
        self.assertIsNone(headings(self.head[:-1], self.rules, self.xs))
        self.assertIsNone(
            headings(self.head + [word(150, 10, "X")], self.rules, self.xs)
        )

    def test_no_partial_result_for_shifted_or_reordered_rows(self):
        words = self.head.copy()
        for y in [24, 34, 44]:
            words.append(word(0, y, str(y)))
            words.extend(
                word(x - 4, y, "1.23/4.56", i + 1) for i, x in enumerate(self.xs)
            )
        bands = [(0, 20, self.rules)]
        self.assertEqual(len(scores(words, bands, 55)), 3)
        self.assertIsNone(scores(words[:-1], bands, 55))
        self.assertIsNone(scores(words[:-1] + [word(110, 44, "1", 4)], bands, 55))
        self.assertIsNone(scores(words[:-1] + [word(106, 44, "1/", 4)], bands, 55))
        self.assertIsNone(
            scores(words[:-5] + [word(0, 44, "24")] + words[-4:], bands, 55)
        )


class DenseSettings(unittest.TestCase):
    def test_group_label_is_shared_only_within_rules(self):
        head = [
            word(i * 30, 0, label)
            for i, label in enumerate(["Name", "Size", "X↑", "Y↓"])
        ]
        body = [word(0, 21, "A"), word(0, 45, "B")]
        body.extend(
            word(i * 30, y, str(i)) for y in (15, 27, 39, 51) for i in range(1, 4)
        )
        rules = [0, 12, 36, 60]
        header, rows = grouped(head, body, rules)
        self.assertEqual(header, ["Name", "Size", "X↑", "Y↓"])
        self.assertEqual([row[0][4] for row in rows], ["A", "A", "B", "B"])
        self.assertEqual(grouped(head[2:], body, rules)[0], ["", "", "X↑", "Y↓"])
        self.assertIsNone(grouped(head[1:], body, rules))
        self.assertIsNone(grouped(head, body[:-1], rules))
        self.assertIsNone(grouped(head, [word(0, 15, "A"), *body[1:]], rules))
        self.assertIsNone(grouped(head, body, [0, 12, 60]))

    def test_parallel_percentages_keep_their_original_coordinates(self):
        head = [word(i * 30, 0, v) for i, v in enumerate(["Name", "Pct"] * 2)]
        body = [
            word(i * 30, y * 12, value)
            for y in range(1, 5)
            for i, value in enumerate([str(y), "2%", str(y + 4), "3%"])
        ]
        names, rows = grid(head, body, allow_narrow=True)
        self.assertEqual(names, ["Name", "Pct"])
        self.assertEqual([r[0][4] for r in rows], list("12345678"))
        self.assertLess(rows[0][-1][2], rows[4][0][0])
        self.assertIsNone(
            grid(head, body[:-1] + [word(90, 48, "invalid")], allow_narrow=True)
        )
        self.assertIsNone(grid(head, body))

    def test_wrapped_names_need_an_aligned_suffix(self):
        def sample(tail, x=10, y=18):
            return wrap_labels(
                [[word(10, 10, "Exam"), word(40, 10, "10")], [word(x, y, tail)]]
            )

        self.assertEqual(sample("(GRE) Writing")[0][0][4], "Exam\n(GRE) Writing")
        self.assertEqual(sample("2020")[0][0][3], 24)
        self.assertIsNone(sample("2020", x=16))
        self.assertIsNone(sample("2020", y=25))
        self.assertIsNone(sample("10.4"))

    def test_scripts_require_baseline_evidence(self):
        def span(text, y, flags=0, size=10):
            return dict(text=text, origin=(0, y), flags=flags, size=size)

        base = span("10", 10)
        self.assertEqual(
            line_text([base, span("−", 7, 1, 7), span("5", 7, 1, 7)]), "10⁻⁵"
        )
        self.assertEqual(line_text([base, span("−5", 10)]), "10−5")
        self.assertEqual(line_text([span("d", 10), span("model", 12, 0, 7)]), "d_model")
        self.assertIsNone(line_text([base, span("x", 7, 1, 7)]))
        self.assertIsNone(line_text([span("0", 10, size=0)]))

    def test_reject_incomplete_and_shifted_columns(self):
        head = [word(30 * i, 0, v) for i, v in enumerate("ABCDE")] + [
            word(30, 8, "unit")
        ]
        body = [word(i * 30, j * 12, str(i)) for j in range(2, 6) for i in range(5)]
        self.assertEqual(grid(head, body)[0][1], "B unit")
        self.assertIsNone(grid(head, body[:-1]))
        self.assertIsNone(grid(head, body[:-1] + [word(126, 60, "4")]))
        self.assertIsNone(grid(head + [word(30, 0, "dup")], body))


class NativePanels(unittest.TestCase):
    def setUp(self):
        self.rules = [m1_parse.pymupdf.Rect(x, 10, x + 20, 10) for x in (40, 80)]
        self.words = [
            word(46, 0, "A"),
            word(86, 0, "B", 1),
            word(0, 14, "Model"),
            word(46, 14, "Score", 1),
            word(86, 14, "Score", 2),
        ]
        for y in (26, 38, 50):
            self.words.extend(
                [word(0, y, "X"), word(46, y, "1±0", 1), word(86, y, "2±1", 2)]
            )

    def test_original_pair_and_offset(self):
        self.words[-1] = word(86, 50, "2 1", 2)
        records, warnings = panel(self.words, self.rules, 3)
        self.assertEqual(records[-1][0][-1], "2 1")
        self.assertIn("第6行 B / Score", warnings[0])

    def test_displaced_column_or_missing_field(self):
        self.assertIsNone(panel(self.words[:-1], self.rules, 0))
        self.words[-1] = word(92, 50, "2±1", 2)
        self.assertIsNone(panel(self.words, self.rules, 0))

    def test_underlines_must_separate_parent_and_leaf(self):
        self.assertIsNotNone(panel(self.words, self.rules, 0))
        self.rules[0].y0 = 1
        self.assertIsNone(panel(self.words, self.rules, 0))

    def test_centered_spans(self):
        self.assertEqual(
            expand([word(11, 0, "A"), word(41, 0, "B")], [5, 25, 45]), ["A", "A", "B"]
        )
        self.assertIsNone(expand([word(11, 0, "A")], [5, 25, 45]))
        self.assertIsNone(expand([word(11, 0, "A")], [10, 20]))

    def test_sparse_ticks(self):
        words = []
        for y, values in enumerate(
            [
                ["Label", "A", "B", "C"],
                ["", "I", "II", "III"],
                ["Model", "M", "M", "M"],
                ["Score", ".2", ".3", ".1"],
                ["one", "✓", "", "✓"],
                ["two", "", "✓", ""],
                ["three", "", "", "✓"],
            ]
        ):
            words.extend(word(i * 30, y * 12, v, i) for i, v in enumerate(values) if v)
        header, rows, _ = checks(words)
        self.assertEqual(header[2], "B / II")
        self.assertEqual(rows[2][0], ["one", "✓", "", "✓"])
        self.assertIsNone(checks(words + [word(41, 60, "✓", 3)]))
        self.assertIsNone(checks(words + [word(60, 60, "✓", 3)]))
