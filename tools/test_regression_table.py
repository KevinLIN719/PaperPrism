"""Numbered regression tables: coefficients, parenthetical rows and source geometry."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import m1_parse
import figure_catalogue
import table_reader
import table_regression_layout

EXPECTED = [
    ['Post AI X Ever Treated','0.177***','0.0198***'],
    ['','(0.0133)','(0.00315)'],
    ['Observations','21,218','21,218'],['R-squared','0.485','0.596'],
    ['Year Month FE','YES','YES'],['Location FE','YES','YES'],
    ['Agent FE','YES','YES'],['Agent Tenure FE','YES','YES'],['DV Mean','0.141','0.896']]


class RegressionTableTests(unittest.TestCase):
    def read(self,variant='plain'):
        with tempfile.TemporaryDirectory() as tmp,m1_parse.pymupdf.open() as doc:
            page = doc.new_page(width=612,height=792)
            page.insert_text((50,60),'Table 4: Effects')
            for y in (90,145,320):
                if variant=='internal_bottom' and y==320:
                    page.draw_line((50,y),(540,y))
                else:
                    page.draw_line((40,y),(550,y))
            if variant=='internal_bottom':
                page.draw_line((40,260),(550,260))
            def put(x,y,value):
                page.insert_text((x-m1_parse.pymupdf.get_text_length(value,fontsize=11)/2,y),value)
            page.insert_text((50,130),'VARIABLES Very' if variant=='leaked_title_prefix' else 'VARIABLES')
            for x,label,title in ((260,'(1)','Customer'),(420,'(2)','Agent')):
                put(x,110,'(1)' if variant=='duplicate_model' else label)
                put(x,130,title)
            rows = [['Treatment','0.177***','0.0198***'],['','(0.0133)','(0.00315)'],
                    ['Observations','21,218','21,218'],['Location FE','YES','YES'],['DV Mean','0.141','0.896']]
            if variant=='orphan':
                rows[0],rows[1] = rows[1],rows[0]
            if variant=='parenthesis_after_yes':
                rows[0][2] = 'YES'
            for n,row in enumerate(rows):
                y = (165,183,215,235,255)[n]
                if row[0]:
                    page.insert_text((50,y),row[0])
                for col,value in enumerate(row[1:]):
                    if (variant=='missing_parenthesis' and n==1 and col==1
                            or variant=='missing_coefficient' and n==0 and col==1
                            or variant=='missing_column' and col==1):
                        continue
                    if variant=='bad_parenthesis' and n==1 and col==1:
                        value = '(unknown)'
                    x = (260,420)[col]
                    if variant=='misaligned' and n==0 and col==0:
                        x -= 30
                    put(x,y,value)
            if variant=='note_inside':
                page.insert_text((50,285),'Unstructured note inside the table')
            if variant=='internal_bottom':
                page.insert_text((50,290),'Hidden final row')
                put(260,290,'0.2')
                put(420,290,'0.3')
            if variant=='extra_header':
                put(260,98,'Grouped outcome')
            path = Path(tmp)/'regression.pdf'
            doc.save(path)
            with m1_parse.pymupdf.open(path) as reopened:
                item = {'idx':None,'page':1,'caption':'Table 4: Effects',
                        'regions':[{'page':1,'bounds':[39/612,89/792,551/612,321/792]}]}
                return table_regression_layout.read(reopened[0],item,table_reader.normalized)

    def test_original_stars_parentheses_and_model_names_survive(self):
        result = self.read()
        self.assertEqual(result['header'],['VARIABLES','(1)\nCustomer','(2)\nAgent'])
        self.assertEqual(result['rows'][0]['cells'],['Treatment','0.177***','0.0198***'])
        self.assertEqual(result['rows'][1]['cells'],['','(0.0133)','(0.00315)'])
        self.assertEqual(result['rows'][1]['row_kind'],'parenthetical')
        self.assertEqual(len(result['rows']),5)

    def test_ambiguous_or_incomplete_tables_are_refused_whole(self):
        for variant in ('duplicate_model','orphan','missing_parenthesis','missing_coefficient',
                        'missing_column','bad_parenthesis','misaligned','note_inside','extra_header',
                        'internal_bottom','parenthesis_after_yes','leaked_title_prefix'):
            with self.subTest(variant=variant):
                self.assertIsNone(self.read(variant))

    @unittest.skipUnless((ROOT/'papers/imported/c4_nber_w31161.pdf').exists(),'local NBER fixture unavailable')
    def test_real_nber_table4_cells_and_source_rows(self):
        path = ROOT/'papers/imported/c4_nber_w31161.pdf'
        item = next(i for i in figure_catalogue.catalogue(path,{'paras':[]}) if i['label']=='Table 4')
        result = table_reader.read_table(path,{'paras':[]},item_id=item['id'])
        self.assertEqual(result['mode'],'merged')
        self.assertEqual(result['header'],['VARIABLES','(1)\nMean(Customer Sentiment)','(2)\nMean(Agent Sentiment)'])
        self.assertEqual([row['cells'] for row in result['rows']],EXPECTED)
        with m1_parse.pymupdf.open(path) as doc:
            for row in result['rows']:
                self.assertEqual(row['page'],56)
                box = m1_parse.pymupdf.Rect([v*(doc[55].rect.width if n%2==0 else doc[55].rect.height)
                                           for n,v in enumerate(row['bounds'])])
                original = doc[55].get_textbox(box)
                for value in row['cells']:
                    self.assertIn(value,original)


if __name__=='__main__':
    unittest.main()
