"""Sparse model columns keep their original positions; strict extraction stays strict."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import m1_parse
import table_reader
import table_regression_layout
import figure_catalogue


class SparseRegressionTests(unittest.TestCase):
    def read(self,variant='plain',strict=False):
        with tempfile.TemporaryDirectory() as tmp,m1_parse.pymupdf.open() as doc:
            page = doc.new_page(width=700,height=792)
            page.insert_text((40,60),'Table 2: Sparse models')
            for y in (90,145,340):
                page.draw_line((40,y),(650,y))
            def put(x,y,value):
                if value:
                    page.insert_text((x-m1_parse.pymupdf.get_text_length(value,fontsize=11)/2,y),value)
            page.insert_text((50,130),'VARIABLES')
            for n,x in enumerate((280,380,480,580)):
                put(x,110,f'({n+1})')
                put(x,130,'M' if variant in ('shifted_dash','numeric_label_near_model') else
                    'Outcome' if n<2 else 'Log(Outcome)')
            rows = [
                ['Treatment','0.1***','0.2*','0.3','0.4'],['','(0.01)','(0.02)','(0.03)','(0.04)'],
                ['Ever treated','0.5','','0.6',''],['','(0.05)','','(0.06)',''],
                ['Observations','1,200','1,200','1,200','1,200'],
                ['Agent FE','-','YES','-','YES'],['DV Mean','2.1','2.2','','']]
            if variant in ('shifted_dash','numeric_label_near_model'):
                rows[0][1:] = ['1']*4
                rows[1][1:] = ['(1)']*4
            if variant=='numeric_label_near_model':
                rows[4][0] = 'Group'
                rows[4][1] = ''
            if variant=='mask_mismatch':
                rows[3][2] = '(0.07)'
            if variant=='missing_first_pair':
                rows[1][2] = ''
            if variant=='no_complete_pair':
                rows[0][2] = rows[1][2] = ''
            if variant=='all_empty_values':
                rows[4][1:] = ['']*4
            if variant=='orphan':
                rows[0],rows[1] = rows[1],rows[0]
            if variant=='unknown_token':
                rows[4][3] = 'unreadable'
            for n,row in enumerate(rows):
                y = 165+n*22
                if row[0]:
                    page.insert_text((50,y),row[0])
                if variant=='numeric_label_near_model' and n==4:
                    put(268,y,'2020')
                for col,(x,value) in enumerate(zip((280,380,480,580),row[1:])):
                    offset = 28 if variant=='misaligned' and n==2 and col==0 else 0
                    if variant=='shifted_dash' and n==5 and col==0:
                        offset = -12
                    put(x+offset,y,value)
            path = Path(tmp)/'sparse.pdf'
            doc.save(path)
            with m1_parse.pymupdf.open(path) as reopened:
                item = {'idx':None,'page':1,'caption':'Table 2: Sparse models',
                        'regions':[{'page':1,'bounds':[39/700,89/792,651/700,341/792]}]}
                method = table_regression_layout.read if strict else table_regression_layout.read_sparse
                page = reopened[0]
                if variant=='joined_header_line':
                    class AmbiguousLinePage:
                        rect = page.rect
                        def get_drawings(self):
                            return page.get_drawings()
                        def get_text(self,kind,**kwargs):
                            words = page.get_text(kind,**kwargs)
                            if kind=='words':
                                words = [list(w) for w in words]
                                for w in words:
                                    if w[4]=='VARIABLES' or w[4]=='Outcome' and abs((w[0]+w[2])/2-280)<3:
                                        w[5:7] = [999,999]
                            return words
                    page_view = AmbiguousLinePage()
                else:
                    page_view = page
                return method(page_view,item,table_reader.normalized)

    def test_sparse_cells_and_literal_dashes_are_not_shifted_or_filled(self):
        result = self.read()
        self.assertEqual(result['rows'][2]['cells'],['Ever treated','0.5','','0.6',''])
        self.assertEqual(result['rows'][3]['cells'],['','(0.05)','','(0.06)',''])
        self.assertEqual(result['rows'][2]['blank_columns'],[2,4])
        self.assertEqual(result['rows'][5]['cells'],['Agent FE','-','YES','-','YES'])
        self.assertTrue(result['warning'])
        assembled = table_reader.assemble([result])
        self.assertEqual(assembled['mode'],'separate')
        self.assertIn('空白位置保留',assembled['message'])
        self.assertEqual(assembled['rows'],[])
        self.assertEqual(len(assembled['segments'][0]['rows']),7)
        self.assertIsNone(self.read(strict=True))

    def test_unsupported_masks_and_unanchored_layouts_are_refused(self):
        for variant in ('mask_mismatch','missing_first_pair','no_complete_pair','all_empty_values',
                        'orphan','unknown_token','misaligned','shifted_dash','numeric_label_near_model',
                        'joined_header_line'):
            with self.subTest(variant=variant):
                self.assertIsNone(self.read(variant))

    @unittest.skipUnless((ROOT/'papers/imported/c4_nber_w31161.pdf').exists(),'local NBER unavailable')
    def test_nber_two_sideways_tables_match_gold_and_source_text(self):
        path = ROOT/'papers/imported/c4_nber_w31161.pdf'
        gold = json.loads((ROOT/'tools/fixtures/nber_sparse_tables.json').read_text(encoding='utf-8'))
        items = figure_catalogue.catalogue(path,{'paras':[]})
        with m1_parse.pymupdf.open(path) as doc:
            for expected in gold['tables']:
                with self.subTest(table=expected['number']):
                    item = next(i for i in items if i['kind']=='table' and i['number']==expected['number'])
                    result = table_reader.read_table(path,{'paras':[]},item_id=item['id'])
                    self.assertEqual(result['mode'],'separate')
                    segment = result['segments'][0]
                    self.assertTrue(segment['warning'])
                    self.assertEqual(segment['header'],expected['header'])
                    self.assertEqual([r['cells'] for r in segment['rows']],expected['rows'])
                    page = doc[expected['page']-1]
                    for row in segment['rows']:
                        self.assertEqual(row['page'],expected['page'])
                        self.assertEqual(row['blank_columns'],[n for n,v in enumerate(row['cells']) if n and not v])
                        box = m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height)
                                                   for n,v in enumerate(row['bounds'])])
                        source = page.get_textbox(box)
                        for value in row['cells']:
                            self.assertIn(value,source)


if __name__=='__main__':
    unittest.main()
