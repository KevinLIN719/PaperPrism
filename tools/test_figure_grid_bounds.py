"""Grid dilation may connect primitives, but must not enlarge the output bounds."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m1_parse as parser


class FigureGridBoundsTests(unittest.TestCase):
    def test_connected_panels_keep_native_outer_edges(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            page.draw_rect([100, 100, 200, 200])
            page.draw_rect([210, 100, 250, 200])
            self.assertEqual(parser._figure_regions_grid(page), [(100, 100, 250, 200)])

    def test_scatter_marks_still_form_one_region(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            for row in range(7):
                for column in range(7):
                    page.draw_rect([100+column*8, 100+row*8, 102+column*8, 102+row*8])
            self.assertEqual(parser._figure_regions_grid(page), [(100, 100, 150, 150)])

    def test_unrelated_panels_remain_separate(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            page.draw_rect([100, 100, 200, 200])
            page.draw_rect([400, 400, 500, 500])
            self.assertEqual(parser._figure_regions_grid(page),
                             [(100, 100, 200, 200), (400, 400, 500, 500)])

    def test_axis_label_outside_graph_is_still_included(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            page.draw_rect([100, 100, 240, 200])
            page.insert_text((86, 145), 'Y', fontsize=10)
            regions = parser._absorb_labels(page, parser._figure_regions_grid(page))
            self.assertLessEqual(regions[0][0], 86)
            self.assertEqual(regions[0][2], 240)


PAPER = Path(__file__).resolve().parents[1] / 'papers' / 'ScalingOnlineExploration_2610.22496.pdf'


@unittest.skipUnless(PAPER.exists(), 'Local ScalingOnlineExploration sample is required')
class ScalingFigureBoundsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paras = parser.parse_pdf(str(PAPER))
        cls.caption = next(p for p in cls.paras if p['page'] == 27 and p['text'].startswith('Figure 9'))

    def test_figure_nine_has_no_dilated_left_strip(self):
        rects = self.caption['rects']
        self.assertEqual(len(rects), 2)
        self.assertTrue(all(r['bbox'][0] >= 70 for r in rects))
        graphic = min(rects, key=lambda r: r['bbox'][1])['bbox']
        self.assertLessEqual(graphic[0], 70.9)
        self.assertGreaterEqual(graphic[2], 524.4)
        self.assertGreaterEqual(graphic[3], 360.4)

    def test_geometry_upgrade_keeps_paragraph_identity(self):
        old = copy.deepcopy(self.caption)
        old['rects'].append({'page': 27, 'bbox': [60, 78, 70.9, 372]})
        parsed = {'geometry_version': 2, 'paras': [old]}
        text = old['text']
        with patch.object(parser, 'parse_pdf', return_value=self.paras):
            self.assertTrue(parser.refresh_caption_geometry(str(PAPER), parsed))
        self.assertEqual(old['text'], text)
        self.assertEqual(old['rects'], self.caption['rects'])
        self.assertEqual(parsed['geometry_version'], parser.GEOMETRY_VERSION)

    def test_figure_twelve_has_no_same_kind_of_left_strip(self):
        caption = next(p for p in self.paras if p['page'] == 29 and p['text'].startswith('Figure 12'))
        self.assertEqual(len(caption['rects']), 2)
        self.assertTrue(all(r['bbox'][0] >= 70 for r in caption['rects']))


if __name__ == '__main__':
    unittest.main()
