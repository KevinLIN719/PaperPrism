"""Regression for the Transformer demo crop overlapping the following paragraph."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_browser_demo import caption_bounds, update_demo_figure_location
import figure
import server
import store


class DemoFigureBoundsTests(unittest.TestCase):
    def setUp(self):
        self.parsed = {'page_sizes': {'3': [612, 792]}, 'paras': [{
            'page': 3, 'kind': 'caption', 'text': 'Figure 1: The Transformer - model architecture.',
            'rects': [{'page': 3, 'bbox': [210, 404.7, 402, 414.7]},
                      {'page': 3, 'bbox': [186, 66, 426, 402]}],
        }]}

    def test_figure_and_caption_covered_without_following_body(self):
        bounds = caption_bounds(self.parsed, 3)
        self.assertLess(bounds[3] * 792, 436.8)
        for region in self.parsed['paras'][0]['rects']:
            box = region['bbox']
            self.assertLessEqual(bounds[0]*612, box[0])
            self.assertLessEqual(bounds[1]*792, box[1])
            self.assertGreaterEqual(bounds[2]*612, box[2])
            self.assertGreaterEqual(bounds[3]*792, box[3])

    def test_legacy_record_keeps_original_image_evidence(self):
        record = {'page': 3, 'bounds': [.1, .08, .9, .58], 'result': {'reading': 'cached'}}
        original = copy.deepcopy(record)
        data = {'id': 'bdfaa68d8984', 'parse': self.parsed, 'figure': record}
        update_demo_figure_location(data)
        self.assertEqual(record['bounds'], original['bounds'])
        self.assertEqual(record['result'], original['result'])
        self.assertEqual(record['location_bounds'], caption_bounds(self.parsed, 3))

    def test_custom_selection_is_preserved(self):
        record = {'page': 3, 'bounds': [.2, .1, .8, .5]}
        update_demo_figure_location({'id': 'bdfaa68d8984', 'parse': self.parsed, 'figure': record})
        self.assertNotIn('location_bounds', record)

    def test_caption_without_graphical_region_requires_verification(self):
        self.parsed['paras'][0]['rects'].pop()
        with self.assertRaises(ValueError):
            caption_bounds(self.parsed, 3)

    def test_formal_open_refines_existing_record_and_keeps_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'papers').mkdir()
            pdf = root / 'papers' / 'figure.pdf'
            with figure.m1_parse.pymupdf.open() as doc:
                for _ in range(3):
                    doc.new_page(width=612, height=792)
                doc[2].draw_rect([186, 66, 426, 402])
                doc[2].insert_text((210, 414), 'Figure 1: Architecture')
                doc.save(pdf)
            record = {'id': 'saved', 'page': 3, 'bounds': [.1, .08, .9, .58],
                      'title': 'Figure 1', 'sources': [], 'result': {'reading': 'Keep the analysis'}}
            parsed = copy.deepcopy(self.parsed)
            parsed.update(parse_version=server.m1_parse.PARSE_VERSION,
                          geometry_version=server.m1_parse.GEOMETRY_VERSION)
            with patch.object(server, 'ROOT', str(root)), patch.object(server, 'PAPERS_DIR', str(root / 'papers')), patch.object(store, 'STORE_DIR', str(root / 'store')):
                sha = store.sha_of(pdf)
                store.save(sha, {'sha': sha, 'path': 'papers/figure.pdf', 'parse': parsed, 'figures': [record]})
                opened = server.open_paper({'path': 'papers/figure.pdf'})
                refreshed = opened['bundle']['figures'][0]
                self.assertLess(refreshed['location_bounds'][3]*792, 436.8)
                self.assertEqual(refreshed['bounds'], record['bounds'])
                self.assertEqual(refreshed['result'], record['result'])
                again = server.open_paper({'path': 'papers/figure.pdf'})
                self.assertEqual(again['bundle']['figures'][0], refreshed)

    def test_formal_refinement_preserves_partial_crop(self):
        with figure.m1_parse.pymupdf.open() as doc:
            for _ in range(3):
                doc.new_page(width=612, height=792)
            caption = self.parsed['paras'][0]
            self.assertIsNone(figure.refined_location_bounds(doc[2], [.3, .1, .7, .3], caption))


if __name__ == '__main__':
    unittest.main()
