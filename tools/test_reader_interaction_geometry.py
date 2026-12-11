"""Regression for metadata hit areas and figure/table omissions in Scaling."""
import copy
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m1_parse as parser


class MetadataRegionsTests(unittest.TestCase):
    def test_contents_rows_and_author_roster_are_nonreading(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 80), 'Ada Lovelace1, Alan Turing2, Grace Hopper3, Edsger Dijkstra4')
            self.assertTrue(parser.nonreading_regions(page))
            page = doc.new_page()
            page.insert_text((60, 80), 'Contents\n1 Introduction ........ 5\n2 Methods ........ 8\n3 Results ........ 12')
            self.assertTrue(parser.nonreading_regions(page))

    def test_ordinary_prose_is_not_metadata(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 80), 'The robot uses two arms to move the cabinet safely.')
            self.assertEqual(parser.nonreading_regions(page), [])

    def test_ruled_text_table_is_located_without_numeric_measurements(self):
        with parser.pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            caption = 'Table 1. Platform controllers and supported actions on different robot systems'
            page.insert_text((60, 80), caption, fontsize=10)
            for y in (100, 120, 260):
                page.draw_line((60, y), (420, y))
            for x, text in ((60, 'Platform'), (180, 'Controller'), (300, 'Actions')):
                page.insert_text((x, 114), text, fontname='hebo', fontsize=10)
                page.insert_text((x, 150), 'Robot motion', fontsize=10)
            self.assertIsNotNone(parser.table_caption_rects(page, caption))


PAPER = Path(__file__).resolve().parents[1] / 'papers' / 'ScalingOnlineExploration_2610.22496.pdf'


@unittest.skipUnless(PAPER.exists(), 'Local Scaling sample is required')
class ScalingInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paras = parser.parse_pdf(str(PAPER))

    def test_author_and_contents_keep_indices_but_cannot_be_selected(self):
        self.assertFalse(self.paras[1]['selectable'])
        contents = [p for p in self.paras if p['page'] == 4]
        self.assertTrue(contents)
        self.assertTrue(all(p.get('selectable') is False for p in contents))
        self.assertNotEqual(self.paras[4].get('selectable'), False)

    def test_figure_three_covers_panels_and_legend(self):
        caption = self.paras[34]
        self.assertTrue(caption['text'].startswith('Figure 3'))
        graphic = min(caption['rects'], key=lambda r: r['bbox'][1])['bbox']
        self.assertLessEqual(graphic[0], 87.3)
        self.assertLessEqual(graphic[1], 172)
        self.assertGreaterEqual(graphic[3], 387)
        self.assertLess(graphic[3], 407)

    def test_table_one_covers_all_rows_and_excludes_following_prose(self):
        caption = self.paras[59]
        self.assertTrue(caption['text'].startswith('Table 1'))
        self.assertTrue(caption.get('figure_rects'))
        bottom = max(r['bbox'][3] for r in caption['rects'])
        self.assertGreaterEqual(bottom, 454)
        self.assertLess(bottom, 478)

    def test_cached_metadata_flags_upgrade_without_changing_text_or_order(self):
        old = copy.deepcopy(self.paras)
        for p in old:
            p.pop('selectable', None)
        parsed = {'geometry_version': 3, 'paras': old}
        text = [p['text'] for p in old]
        with patch.object(parser, 'parse_pdf', return_value=self.paras):
            parser.refresh_caption_geometry(str(PAPER), parsed)
        self.assertEqual([p['text'] for p in old], text)
        self.assertFalse(old[1]['selectable'])
        self.assertFalse(old[5]['selectable'])
        self.assertFalse(old[6]['selectable'])

    def test_all_native_captions_have_graphic_or_table_coverage(self):
        checked = 0
        norm = lambda value: re.sub(r'\s+', '', value)
        with parser.pymupdf.open(str(PAPER)) as doc:
            for p in self.paras:
                if p['kind'] != 'caption' or p.get('selectable') is False:
                    continue
                page = doc[p['page']-1]
                captions = [parser.pymupdf.Rect(b[:4]) for b in page.get_text('blocks')
                            if norm(p['text'])[:45] in norm(b[4])]
                if len(captions) != 1:
                    continue
                extra = sum(max(0, parser.pymupdf.Rect(r['bbox']).get_area()
                                - (parser.pymupdf.Rect(r['bbox']) & captions[0]).get_area())
                            for r in p['rects'] if r['page'] == p['page'])
                self.assertGreater(extra, 1000, p['text'][:80])
                checked += 1
        self.assertEqual(checked, 55)

    def test_table_geometry_does_not_cover_another_caption(self):
        with parser.pymupdf.open(str(PAPER)) as doc:
            for p in self.paras:
                if p['kind'] != 'caption' or not p['text'].startswith('Table '):
                    continue
                page = doc[p['page']-1]
                for block in page.get_text('blocks'):
                    if not re.match(r'^(?:Table|Figure)\s+\d+\b', block[4]):
                        continue
                    if re.sub(r'\s+', '', p['text'])[:45] in re.sub(r'\s+', '', block[4]):
                        continue
                    other = parser.pymupdf.Rect(block[:4])
                    for region in p['rects']:
                        self.assertLessEqual((parser.pymupdf.Rect(region['bbox']) & other).get_area(), 1)


if __name__ == '__main__':
    unittest.main()
