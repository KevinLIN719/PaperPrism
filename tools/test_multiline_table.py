"""Wrapped-header native tables: preserve columns, reject partial/ambiguous tables."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import m1_parse
import figure_catalogue
import table_reader
import table_text_layout


class MultilineTableTests(unittest.TestCase):
    def read(self, variant='plain'):
        with tempfile.TemporaryDirectory() as tmp, m1_parse.pymupdf.open() as doc:
            page = doc.new_page(width=612,height=792)
            page.insert_text((50,70),'Table A.1: Estimates')
            for y in (100,150,260):
                page.draw_line((50,y),(550,y))
            headings = [('Point','Estimate'),('Standard','Error'),('95% Confidence','Interval')]
            if variant == 'duplicate':
                headings[2] = headings[1]
            for x,heading in zip((260,360,470),headings):
                for y,value in zip((120,138),heading):
                    page.insert_text((x-m1_parse.pymupdf.get_text_length(value,fontsize=11)/2,y),value)
            if variant == 'spanning':
                page.insert_text((290,112),'Shared group across columns')
            for n,label in enumerate(('Estimator Alpha','Estimator Beta','Estimator Gamma')):
                y = (170,220,240)[n] if variant == 'partial' else 170+n*25
                page.insert_text((55,y),label)
                for col,(x,value) in enumerate(zip((260,360,470),('0.137','0.014','0.108'))):
                    if (variant == 'missing' and n == 1 and col == 1
                            or variant == 'missing_column' and col == 0):
                        continue
                    page.insert_text((x-m1_parse.pymupdf.get_text_length(value,fontsize=11)/2,y),value)
            if variant == 'partial':
                page.draw_line((50,190),(550,190))
            if variant == 'notes':
                page.insert_text((55,246),'Unstructured note in the table body')
            path = Path(tmp)/'wrapped.pdf'
            doc.save(path)
            with m1_parse.pymupdf.open(path) as reopened:
                item = {'idx':None,'page':1,'caption':'Table A.1: Estimates',
                        'regions':[{'page':1,'bounds':[49/612,99/792,551/612,261/792]}]}
                return table_text_layout.read_multiline_numeric(reopened[0],item,table_reader.normalized)

    def test_blank_stub_and_wrapped_headers_are_preserved(self):
        result = self.read()
        self.assertEqual(result['header'],['','Point\nEstimate','Standard\nError','95% Confidence\nInterval'])
        self.assertEqual(len(result['rows']),3)
        self.assertEqual(result['rows'][0]['cells'],['Estimator Alpha','0.137','0.014','0.108'])

    def test_ambiguous_tables_do_not_deliver_readable_prefix_or_suffix(self):
        for variant in ('missing','missing_column','spanning','duplicate','partial','notes'):
            with self.subTest(variant=variant):
                self.assertIsNone(self.read(variant))

    @unittest.skipUnless((ROOT/'papers/imported/c4_nber_w31161.pdf').exists(),'local NBER fixture unavailable')
    def test_nber_appendix_header_cells_and_source_rows(self):
        path = ROOT/'papers/imported/c4_nber_w31161.pdf'
        parsed = {'paras':[]}
        item = next(i for i in figure_catalogue.catalogue(path,parsed) if i['label']=='Table A.1')
        result = table_reader.read_table(path,parsed,item_id=item['id'])
        self.assertEqual(result['mode'],'merged')
        self.assertEqual(result['header'],['','Point\nEstimate','Standard\nError',
                                         'Lower Bound\n95% Confidence\nInterval',
                                         'Upper Bound\n95% Confidence\nInterval'])
        self.assertEqual([r['cells'][1:] for r in result['rows']], [
            ['0.137','0.014','0.108','0.165'],['0.257','0.028','0.203','0.311'],
            ['0.239','0.025','0.189','0.289'],['0.116','0.021','0.075','0.156'],
            ['0.237','0.037','0.165','0.308']])
        self.assertEqual([r['cells'][0] for r in result['rows']],[
            'TWFE-OLS','Borusyak-Jaravel-Spiess','Callaway-Sant\u2019Anna',
            'DeChaisemartin-D\u2019Haultfoeuille','Sun-Abraham'])
        with m1_parse.pymupdf.open(path) as doc:
            for row in result['rows']:
                self.assertEqual(row['page'],67)
                box = m1_parse.pymupdf.Rect([v*(doc[66].rect.width if n%2==0 else doc[66].rect.height)
                                           for n,v in enumerate(row['bounds'])])
                source = doc[66].get_textbox(box)
                for value in row['cells']:
                    self.assertIn(value,source)


if __name__ == '__main__':
    unittest.main()
