"""Bounded figure separation, including regression samples and malformed pages."""

from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

import figure_catalogue as catalogue
from figure_conflicts import Rect, conflict, correct, ink_box, isolate


def image(*regions):
    width, height = 400, 500
    data = bytearray([255]) * (width * height)
    for left, top, right, bottom in regions:
        for y in range(top, bottom):
            data[width * y + left : width * y + right] = bytes(right - left)
    return SimpleNamespace(
        width=width, height=height, stride=width, samples_mv=memoryview(data)
    )


class Conflicts(TestCase):
    def test_side_by_side(self):
        pix = image((15, 30, 180, 175), (215, 40, 385, 185))
        caps = [Rect(15, 200, 180, 225), Rect(215, 200, 385, 225)]
        shared = [Rect(10, 30, 390, 185)]
        for index, expected in enumerate(((15, 30, 180, 175), (215, 40, 385, 185))):
            actual = isolate(pix, caps[index], shared, [caps[1 - index]], [], [])
            self.assertEqual(tuple(actual), expected)

    def test_stacked_and_page_number(self):
        pix = image((350, 31, 358, 37), (32, 53, 368, 162), (30, 210, 370, 348))
        self.assertEqual(ink_box(pix, Rect(0, 30, 400, 176)), Rect(32, 53, 368, 162))
        self.assertEqual(
            isolate(
                pix,
                Rect(30, 359, 370, 378),
                [Rect(20, 30, 375, 378)],
                [Rect(30, 178, 370, 206)],
                [],
                [],
            ),
            Rect(30, 210, 370, 348),
        )
        self.assertIsNone(ink_box(pix, Rect(0, 400, 400, 480)))
        self.assertIsNone(ink_box(pix, Rect(0, 10, 400, 50)))

    def test_failed_render_preserves_candidates(self):
        page = Mock(rotation=0, rect=Rect(0, 0, 400, 500))
        page.get_pixmap.side_effect = RuntimeError("bad page")
        entries = [
            dict(
                caption="Figure 1.",
                caption_bounds=[0, 0.7, 1, 0.8],
                rotation=0,
                text_grid_proven=False,
                native_regions=[dict(bounds=[0.1, 0.1, 0.9, 0.65])],
            )
            for _ in range(2)
        ]
        correct(page, entries, [], catalogue.caption_key, catalogue.normalized)
        page.get_pixmap.assert_called_once()
        self.assertFalse(any(i["text_grid_proven"] for i in entries))
        entries[1]["native_regions"][0]["bounds"] = [0.1, 0.8, 0.9, 1]
        correct(page, entries, [], catalogue.caption_key, catalogue.normalized)
        page.get_pixmap.assert_called_once()

    def test_optional_sources(self):
        cases = [
            ("c5_llama2", 3, {"Fig 1", "Fig 2"}),
            ("c9_arxiv_detr", 12, {"Fig 4", "Fig 5"}),
            ("c8_aas_c210555", 9, {"Fig 6", "Fig 7", "Table 2"}),
            ("c8_aas_c210555", 10, {"Fig 8", "Fig 9", "Fig 10", "Fig 11"}),
            ("c8_crad_202330746", 4, {"Fig 1", "Fig 2", "Table 1"}),
            ("c1_cvpr_mae", 7, {"Table 3", "Fig 8", "Fig 9"}),
            ("c5_llama2", 33, {"Fig 21", "Fig 22"}),
            ("c1_pmlr_clip", 3, {"Fig 2", "Fig 3"}),
            ("c9_arxiv_vit", 7, {"Fig 3", "Fig 4", "Fig 5"}),
        ]
        for name, n, expected in cases:
            with self.subTest(name=name, page=n):
                path = (
                    Path(__file__).resolve().parents[1]
                    / "papers_audit"
                    / (name + ".pdf")
                )
                if not path.exists():
                    self.skipTest("optional local samples unavailable")
                items = catalogue.catalogue(path, {}, page_no=n)
                self.assertCountEqual([i["label"] for i in items], expected)
                boxes = []
                for item in items:
                    self.assertEqual(len(item["regions"]), 1)
                    box = Rect(item["regions"][0]["bounds"])
                    self.assertFalse(any(conflict(box, other) for other in boxes))
                    boxes.append(box)
                    if item["verified_grid"] and item["kind"] == "figure":
                        self.assertLessEqual(box.y1, item["caption_bounds"][1])
                    if name == "c1_pmlr_clip" and item["number"] == "3":
                        self.assertLess(box.y0, 0.1)
