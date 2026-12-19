"""Independent caption indexing and source-coordinate regression; no external calls."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import figure
import figure_catalogue as catalogue
import m1_parse
import table_reader
from test_table_reader import fixture


class IndependentCatalogueTests(unittest.TestCase):
    def test_table_reference_labels_do_not_hide_nearby_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'references.pdf'
            with m1_parse.pymupdf.open() as doc:
                page = doc.new_page()
                page.insert_text((50, 70), 'TABLE II. Configurations.', fontsize=9)
                for y in (75, 77, 154, 156):
                    page.draw_line((50, y), (300, y))
                page.insert_text((200, 91), 'Sizes', fontsize=9)
                for n in range(3):
                    page.insert_text((50, 108+15*n), f'Figure {n+1}', fontsize=9)
                    page.insert_text((200, 108+15*n), '(1, 2)', fontsize=9)
                page.insert_text((50, 225), 'Figure 4. Independent caption.', fontsize=9)
                doc.save(path)
            parsed = {'paras': []}
            items = catalogue.catalogue(path, parsed)
            self.assertEqual([item['label'] for item in items], ['Table II', 'Fig 4'])
            data = table_reader.read_table(path, parsed, item_id=items[0]['id'])
            self.assertEqual(data['segments'][0]['rows'][-1]['cells'], ['Figure 3', '(1, 2)'])

    def test_reference_table_rejects_unpaired_or_non_numeric_rows(self):
        from table_reference_rows import parse_lines
        lines = [(151, 5, 189, 12, 'Header')]
        for n in range(3):
            y = 20+n*10
            lines.extend([(0, y, 70, y+8, f'Figure {n+1}'), (150, y, 190, y+8, '(10, 20)')])
        box = [0, 0, 200, 60]
        self.assertIsNotNone(parse_lines(lines, box))
        self.assertIsNone(parse_lines(lines[:-1], box))
        self.assertIsNone(parse_lines(lines[:-1]+[(150, 40, 190, 48, '(see text)')], box))
        self.assertIsNone(parse_lines(lines+[(0, 50, 70, 58, 'Figure 8')], box))

    def test_page_geometry_is_local_and_respects_options(self):
        from unittest.mock import Mock
        page = Mock()
        page.get_drawings.side_effect = [[], ["extended"], ["next"]]
        first = m1_parse.PageGeometry(page)
        self.assertEqual(first.get_drawings(), [])
        self.assertEqual(first.get_drawings(extended=True), ["extended"])
        page.get_drawings.assert_called_with(extended=True)
        self.assertEqual(first.get_drawings(), [])
        self.assertEqual(m1_parse.PageGeometry(page).get_drawings(), ["next"])
        self.assertEqual(page.get_drawings.call_count, 3)

    def test_page_geometry_does_not_cache_failed_read(self):
        from unittest.mock import Mock
        page = Mock()
        page.get_drawings.side_effect = [RuntimeError("unavailable"), ["recovered"]]
        geometry = m1_parse.PageGeometry(page)
        with self.assertRaises(RuntimeError):
            geometry.get_drawings()
        self.assertEqual(geometry.get_drawings(), ["recovered"])

    def test_unpunctuated_journal_style_requires_caption_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'journal.pdf'
            with m1_parse.pymupdf.open() as doc:
                page = doc.new_page()
                page.insert_text((50, 70), 'Body text with enough characters to establish the normal type size.', fontsize=11)
                page.insert_text((50, 120), 'Fig. 1 Distribution of the measured observations', fontsize=8)
                page.insert_text((50, 150), 'Figure 2 shows another finding in the body text.', fontsize=8)
                doc.save(path)
            items = catalogue.catalogue(path, {'paras':[]})
            self.assertEqual([item['label'] for item in items], ['Fig 1'])

    def test_post_reference_and_appendix_do_not_require_paragraphs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'post.pdf'
            with m1_parse.pymupdf.open() as doc:
                doc.new_page().insert_text((50, 70), 'References')
                page = doc.new_page()
                page.insert_text((50, 70), 'Figure A.1: Appendix chart')
                page.draw_rect((50, 100, 400, 300))
                page.insert_text((35, 95), 'A. Same-size panel heading')
                page.insert_text((50, 400), 'Figure 2 shows an example in body prose.')
                doc.save(path)
            parsed = {'paras': [{'kind': 'body', 'page': 1, 'text': 'Original record'}]}
            before = copy.deepcopy(parsed)
            first = catalogue.catalogue(path, parsed)
            self.assertEqual([(i['label'], i['page'], i['idx']) for i in first], [('Fig A.1', 2, None)])
            self.assertTrue(first[0]['regions'])
            self.assertLessEqual(first[0]['regions'][0]['bounds'][0], 35/595)
            second = catalogue.catalogue(path, {'paras': []})
            self.assertEqual(first[0]['id'], second[0]['id'])
            self.assertEqual(parsed, before)
            first[0]['regions'].clear()
            self.assertTrue(catalogue.catalogue(path, parsed)[0]['regions'])

    def test_native_continuations_and_legacy_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'tables.pdf'
            parsed = fixture(path)
            native = catalogue.catalogue(path, {'paras': []})
            self.assertEqual(native[0]['continuation_ids'], [native[1]['id']])
            result = table_reader.read_table(path, {'paras': []}, item_id=native[1]['id'])
            self.assertEqual(len(result['rows']), 4)
            self.assertEqual(result['rows'][0]['cells'], ['Steel', '12.5'])
            self.assertEqual(table_reader.read_table(path, parsed, 0)['rows'], result['rows'])
            with self.assertRaises(ValueError):
                table_reader.read_table(path, {'paras': []}, None)

    def test_sideways_cells_and_source_bounds_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, rotated = Path(tmp)/'source.pdf', Path(tmp)/'sideways.pdf'
            fixture(source)
            for rotation in (90,180,270):
                with self.subTest(rotation=rotation):
                    rotated = Path(tmp)/f'sideways-{rotation}.pdf'
                    with m1_parse.pymupdf.open(source) as doc, m1_parse.pymupdf.open() as dest:
                        width,height = (792,612) if rotation != 180 else (612,792)
                        page = dest.new_page(width=width, height=height)
                        page.show_pdf_page(page.rect, doc, 0, rotate=rotation)
                        dest.save(rotated)
                    items = catalogue.catalogue(rotated, {'paras': []})
                    self.assertEqual(items[0]['rotation'], (360-rotation)%360)
                    result = table_reader.read_table(rotated, {'paras': []}, item_id=items[0]['id'])
                    self.assertEqual(result['header'], ['Object', 'Force (N)'])
                    self.assertEqual(result['rows'][0]['cells'], ['Steel', '12.5'])
                    with m1_parse.pymupdf.open(rotated) as doc:
                        for row in result['rows']:
                            bounds = row['bounds']
                            box = m1_parse.pymupdf.Rect([v*(doc[0].rect.width if n % 2 == 0 else doc[0].rect.height)
                                                       for n, v in enumerate(bounds)])
                            self.assertIn(row['cells'][0], doc[0].get_textbox(box))

    def test_native_caption_is_verified_server_side_without_fake_citation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'tables.pdf'
            fixture(path)
            item = catalogue.catalogue(path, {'paras': []})[0]
            response = dict(reading='Read', observations='Observed', claim='Claim', limits='Unknown', sources=[999])
            with patch.object(figure.llm, 'vision_config', return_value={'key':'fake','model':'fake'}), \
                 patch.object(figure, 'request_explanation', return_value=(response, {}, 1)) as request, \
                 patch.object(figure.figure_check, 'complete', return_value=(response, {'kept':True}, {})):
                result = figure.explain(path, {'paras': []}, {**item['regions'][0], 'context':{'item_id':item['id']}})
            text = json.dumps(request.call_args.args[0], ensure_ascii=False)
            self.assertIn(item['caption'], text)
            self.assertEqual(result['sources'], [])
            self.assertIn('Table 1', result['record']['title'])

    def test_indexed_caption_overrides_neighbour_in_legacy_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'tables.pdf'
            parsed = fixture(path)
            item = catalogue.catalogue(path, parsed)[0]
            self.assertEqual(item['idx'], 0)
            response = dict(reading='Read', observations='Observed', claim='Claim', limits='Unknown', sources=[0,1])
            with patch.object(figure.llm, 'vision_config', return_value={'key':'fake','model':'fake'}), \
                 patch.object(figure, 'request_explanation', return_value=(response, {}, 1)), \
                 patch.object(figure.figure_check, 'complete', return_value=(response, {'kept':True}, {})) as check:
                result = figure.explain(path, parsed, {**item['regions'][0],
                    'context':{'item_id':item['id'],'caption':{'idx':1}}})
            self.assertEqual([s['idx'] for s in check.call_args.args[1]], [0])
            self.assertEqual([s['idx'] for s in result['sources']], [0])

    def test_malformed_legacy_rectangles_are_skipped(self):
        with m1_parse.pymupdf.open() as doc:
            doc.new_page()
            self.assertEqual(catalogue.parsed_regions([
                {'page':1,'bbox':[1,2]}, {'page':1,'bbox':[2,2,1,4]},
                {'page':1,'bbox':[0,0,float('nan'),4]}, {'page':9,'bbox':[0,0,4,4]}], doc), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'bad-cache.pdf'
            with m1_parse.pymupdf.open() as doc:
                doc.new_page().insert_text((50,70), 'Table 1: A real caption')
                doc.save(path)
            for text in ('Table 1: A real caption', 'Table 9: Legacy-only caption'):
                items = catalogue.catalogue(path, {'paras':[{'kind':'caption','page':1,'text':text,
                                                           'rects':[{'page':1,'bbox':[1,2]}]}]})
                self.assertTrue(items)
                self.assertTrue(all(len(item['caption_bounds']) == 4 for item in items))


if __name__ == '__main__':
    unittest.main()
