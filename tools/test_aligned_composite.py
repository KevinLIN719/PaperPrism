import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import m1_parse
import table_aligned_composite
import table_reader


class CompositeTests(unittest.TestCase):
    def sample(self,shift=0,missing=False,prose=False):
        doc=m1_parse.pymupdf.open();page=doc.new_page(width=600,height=800)
        page.insert_text((50,50),'Table 1: Counts',fontsize=10)
        for y in (65,95,165):page.draw_line((50,y),(550,y))
        for n in range(8):page.insert_text((60+n*60,82),'Head'+str(n),fontsize=7)
        for row,y in enumerate((110,130,150)):
            for n in range(8):
                if missing and n>4:continue
                value=['Label','Clone','30 (2; 0)','-', '4b','0','5','6'][n]
                if prose and n==3:value='unrelated'
                page.insert_text((60+n*60+(shift if n==2 else 0),y),value,fontsize=7)
        page.insert_text((50,180),'Unrelated footer 999',fontsize=7)
        return doc,page,{'idx':0,'page':1,'caption':'Table 1: Counts','regions':[]}

    def test_composite_values_and_footnotes(self):
        doc,page,item=self.sample()
        with doc:
            result=table_aligned_composite.read(page,item,table_reader.normalized)
            self.assertIsNotNone(result)
            self.assertEqual(len(result['rows']),3)
            self.assertEqual(result['rows'][0]['cells'],['Label','Clone','30 (2; 0)','-','4b','0','5','6'])
            self.assertNotIn('999',str(result))

    def test_reject_ambiguous_alignment_missing_columns_or_prose(self):
        for kwargs in ({'shift':10},{'missing':True},{'prose':True}):
            doc,page,item=self.sample(**kwargs)
            with doc:self.assertIsNone(table_aligned_composite.read(page,item,table_reader.normalized))

    @unittest.skipUnless((ROOT/'papers_audit/c2_natcomm.pdf').exists(),'optional journal PDF unavailable')
    def test_rotated_journal_gold_and_source_bounds(self):
        import figure_catalogue
        path=ROOT/'papers_audit/c2_natcomm.pdf';parsed={'paras':m1_parse.parse_pdf(str(path))}
        item=next(i for i in figure_catalogue.catalogue(path,parsed) if i['kind']=='table')
        segment=table_reader.read_table(path,parsed,item_id=item['id'])['segments'][0]
        gold=json.loads((ROOT/'tools/fixtures/natcomm_composite.json').read_text(encoding='utf-8'))
        self.assertEqual(segment['header'],gold['header'])
        self.assertEqual([r['cells'] for r in segment['rows']],gold['rows'])
        self.assertEqual(segment['extraction'],'native_aligned_composite')
        with m1_parse.pymupdf.open(path) as doc:
            for row in segment['rows']:
                box=m1_parse.pymupdf.Rect([v*(doc[2].rect.width if n%2==0 else doc[2].rect.height) for n,v in enumerate(row['bounds'])])
                text=''.join(doc[2].get_textbox(box).split())
                for value in row['cells']:self.assertIn(''.join(value.split()),text)


if __name__=='__main__':unittest.main()
