import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import figure_catalogue
import table_reader
from tools.test_table_reader import fixture


class ContinuationMarkersTests(unittest.TestCase):
    def test_negations_and_incidental_mentions_do_not_link(self):
        captions = ['Table 1. This is not continued from the previous page.',
                    'Table 1. Results (not continued).', 'Table 1. Not a continuation.',
                    'Table 1. Cannot be continued.', 'Table 1. This is never continued.',
                    'Table 1. Discontinued treatment results.',
                    'Table 1. We continued collecting data.',
                    '表 1. 非续表', '表 1. 不是续表']
        for caption in captions:
            with self.subTest(caption=caption):
                self.assertNotEqual(figure_catalogue.continuation_status(caption),'continued')

    def test_explicit_positive_markers(self):
        for caption in ['Table 1. Continued measurements.', 'Table 1 (continued)',
                        'Table 1. Results (Continued)', 'Table S2: Continuation',
                        '表 1：续表', '表 1（接上页）']:
            with self.subTest(caption=caption):
                self.assertEqual(figure_catalogue.continuation_status(caption),'continued')

    def test_negative_later_page_is_never_linked_even_if_first_is_continued(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'tables.pdf';parsed=fixture(path)
            parsed['paras'][0]['text']='Table 1. Continued measurements.'
            parsed['paras'][1]['text']='Table 1. This is not continued from the previous page.'
            for idx in (0,1):
                result=table_reader.read_table(str(path),parsed,idx)
                self.assertEqual(len(result['segments']),1)
                self.assertEqual(len(result['rows']),2)

    def test_marker_on_earlier_page_does_not_pull_in_unmarked_later_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'tables.pdf';parsed=fixture(path)
            parsed['paras'][0]['text']='Table 1. Continued measurements.'
            parsed['paras'][1]['text']='Table 1. Independent measurements.'
            items=figure_catalogue.catalogue(str(path),parsed)
            self.assertTrue(all(not item['continuations'] for item in items))


if __name__=='__main__':unittest.main()
