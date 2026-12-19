import json
import sys
import unittest
import unicodedata
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import m1_parse
import table_ruled_text
import table_reader


class RuledTextTests(unittest.TestCase):
    def sample(self,missing=False):
        doc=m1_parse.pymupdf.open();p=doc.new_page(width=600,height=800)
        for y in (80,100,180,260,340):p.draw_line((50,y),(550,y))
        p.insert_text((60,95),'Source Document',fontsize=10);p.insert_text((330,95),'Summary',fontsize=10)
        for n,y in enumerate((110,190,270)):
            p.insert_textbox((60,y,310,y+65),'A hyphen-\nated paragraph retains every original word and punctuation. Native text includes several wrapped lines for exact source verification.',fontsize=9)
            if not (missing and n==1):p.insert_textbox((330,y,540,y+65),'This summary is shorter but still contains enough text to wrap over several native lines without changing the words.',fontsize=9)
        p.insert_text((50,365),'Table 1: Example pairs',fontsize=10)
        item={'idx':0,'page':1,'caption':'Table 1: Example pairs','regions':[{'page':1,'bounds':[50/600,80/800,550/600,340/800]}]}
        return doc,p,item

    def test_prose_cells_gutters_and_hyphens(self):
        doc,p,item=self.sample()
        with doc:
            r=table_ruled_text.read(p,item,table_reader.normalized)
            self.assertEqual(r['header'],['Source Document','Summary']);self.assertEqual(len(r['rows']),3)
            self.assertIn('hyphen-\nated',r['rows'][0]['cells'][0])
            self.assertTrue(r['warning'])
            cap=next(b for b in p.get_text('blocks') if b[4].startswith('Table'))
            self.assertEqual(table_ruled_text.locate(p,cap[:4]),[50,80,550,340])
            self.assertIsNone(table_ruled_text.locate(p,cap[:4],[(60,200,200,210)]))

    def test_missing_cell_and_near_rule_glyph_refused(self):
        doc,p,item=self.sample(missing=True)
        with doc:self.assertIsNone(table_ruled_text.read(p,item,table_reader.normalized))
        doc,p,item=self.sample()
        with doc:
            original=p.get_text
            def words(kind,**kwargs):
                value=original(kind,**kwargs)
                if kind=='words':value.append((70,179.8,74,180.2,'x',999,0,0))
                return value
            with patch.object(p,'get_text',side_effect=words):
                self.assertIsNone(table_ruled_text.read(p,item,table_reader.normalized))

    def test_cross_gutter_text_refused(self):
        doc,p,item=self.sample()
        with doc:
            p.insert_text((305,175),'crossing',fontsize=10)
            self.assertIsNone(table_ruled_text.read(p,item,table_reader.normalized))

    @unittest.skipUnless((ROOT/'papers_audit/c1_acl_bart.pdf').exists(),'optional BART PDF unavailable')
    def test_bart_remaining_gold_bounds_and_parse_unchanged(self):
        import figure_catalogue
        path=ROOT/'papers_audit/c1_acl_bart.pdf';parsed={'paras':m1_parse.parse_pdf(str(path))}
        before=json.dumps(parsed,sort_keys=True)
        gold=json.loads((ROOT/'tools/fixtures/bart_remaining.json').read_text(encoding='utf-8'))
        items=figure_catalogue.catalogue(path,parsed)
        with m1_parse.pymupdf.open(path) as doc:
            for expected in gold:
                item=next(i for i in items if i['kind']=='table' and i['number']==expected['number'])
                segment=table_reader.read_table(path,parsed,item_id=item['id'])['segments'][0]
                self.assertEqual(segment['header'],expected['header'])
                self.assertEqual([r['cells'] for r in segment['rows']],expected['rows'])
                for row in segment['rows']:
                    page=doc[row['page']-1]
                    box=m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height) for n,v in enumerate(row['bounds'])])
                    compact=lambda s:unicodedata.normalize('NFKC',''.join(s.split()))
                    text=compact(page.get_textbox(box))
                    for cell in row['cells']:self.assertIn(compact(cell),text)
                if expected['number']=='9':self.assertLess(item['regions'][0]['bounds'][1],.08)
        self.assertEqual(json.dumps(parsed,sort_keys=True),before)


if __name__=='__main__':unittest.main()
