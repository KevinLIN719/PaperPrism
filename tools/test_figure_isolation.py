from pathlib import Path
import unittest

import figure_catalogue
from figure_isolation import Rect, tiles


class SeparateFigures(unittest.TestCase):
    def test_only_complete_aligned_tiles(self):
        cap = Rect(20, 120, 220, 140)
        left = Rect(20, 80, 119, 110)
        right = Rect(121, 80, 220, 110)
        self.assertEqual(tiles([right, left], cap), Rect(20, 80, 220, 110))
        self.assertIsNone(tiles([left], cap))
        self.assertIsNone(tiles([left, Rect(150, 80, 220, 110)], cap))
        self.assertIsNone(tiles([left, Rect(121, 65, 220, 110)], cap))

    def test_adjacent_figure_extents(self):
        cases = [
            ("c1_emnlp22", 2, "2", [307, 69, 518, 159]),
            ("c1_emnlp22", 4, "4", [74, 71, 524, 144]),
            ("c1_emnlp22", 4, "5", [308, 197, 522, 291]),
            ("c1_emnlp22", 5, "6", [74, 57, 524, 144]),
            ("c1_emnlp22", 5, "7", [306, 201, 524, 277]),
            ("c2_natcomm", 4, "1", [49, 51, 286, 284]),
            ("c6_two_in_one_repl4nlp", 11, "1", [72, 224, 290, 394]),
            ("c6_two_in_one_repl4nlp", 11, "2", [307, 266, 526, 322]),
            ("c9_arxiv_detr", 15, "8", [31, 30, 379, 140]),
            ("c9_arxiv_detr", 15, "9", [36, 193, 378, 286]),
            ("c9_arxiv_gan", 7, "3", [135, 82, 477, 101]),
            ("c5_llm_survey", 26, "10", [329, 45, 547, 118]),
            ("c8_aas_c210555", 4, "3", [315, 479, 539, 594]),
            ("c8_aas_c210555", 10, "11", [317, 316, 538, 521]),
            ("c8_crad_202330746", 4, "2", [128, 414, 468, 555]),
        ]
        for name, page, number, expected in cases:
            with self.subTest(name=name, page=page, number=number):
                path = (
                    Path(__file__).resolve().parents[1]
                    / "papers_audit"
                    / (name + ".pdf")
                )
                if not path.is_file():
                    self.skipTest("Optional source PDF unavailable")
                items = figure_catalogue.catalogue(path, {}, page_no=page)
                (item,) = [
                    i for i in items if i["kind"] == "figure" and i["number"] == number
                ]
                self.assertTrue(item["verified_grid"])
                box = item["regions"][0]["bounds"]
                self.assertLessEqual(box[3], item["caption_bounds"][1])
                with figure_catalogue.m1_parse.pymupdf.open(path) as doc:
                    size = doc[page - 1].rect
                for i, v in enumerate(box):
                    self.assertAlmostEqual(
                        v * (size.width if i % 2 == 0 else size.height),
                        expected[i],
                        delta=2,
                    )
