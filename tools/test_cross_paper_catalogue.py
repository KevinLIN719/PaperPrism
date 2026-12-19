"""Caption references, panel prose and caption-only legacy geometry."""
import copy
import json
import re
import sys
import tempfile
import unittest
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import figure_catalogue
import m1_parse
import table_reader


class CrossPaperCatalogueTests(unittest.TestCase):
    def test_wrapped_reference_inside_caption_is_not_another_table(self):
        with m1_parse.pymupdf.open() as doc:
            page=doc.new_page()
            page.insert_textbox((50,60,450,125),'Figure 9. Partial fine-tuning results\nunder the default settings from\nTable 1. Tuning is described here.',fontsize=10)
            page.insert_text((50,160),'Table 2: Standalone measurements',fontsize=10)
            captions=figure_catalogue.native_captions(page)
            self.assertEqual([figure_catalogue.caption_key(c['text']) for c in captions],[('figure','9'),('table','2')])
            self.assertIn('Table 1.',captions[0]['text'])
    def test_same_size_unpunctuated_sideways_table_has_geometric_evidence(self):
        with tempfile.TemporaryDirectory() as tmp,m1_parse.pymupdf.open() as doc:
            page=doc.new_page(width=600,height=400)
            page.insert_text((50,60),'Table 1 Measurements from the same-size caption text',fontsize=10)
            for y in (80,105,185):page.draw_line((50,y),(500,y))
            for x,name in ((50,'Model'),(250,'Value'),(400,'Score')):page.insert_text((x,100),name,fontsize=10)
            for n in range(3):
                for x,value in ((50,'Sample'),(250,str(n+1)),(400,str(n+5))):page.insert_text((x,125+n*20),value,fontsize=10)
            original=Path(tmp)/'normal.pdf';doc.save(original)
            sideways=Path(tmp)/'sideways.pdf'
            with m1_parse.pymupdf.open(original) as source,m1_parse.pymupdf.open() as target:
                p=target.new_page(width=400,height=600);p.show_pdf_page(p.rect,source,0,rotate=90);target.save(sideways)
            items=figure_catalogue.catalogue(sideways,{'paras':[]})
            self.assertEqual(len(items),1);self.assertEqual(items[0]['rotation'],270)
            self.assertTrue(items[0]['regions'])

    def test_table_body_is_not_borrowed_from_a_nearer_caption(self):
        with m1_parse.pymupdf.open() as doc:
            p=doc.new_page()
            for top,bottom,columns in ((80,140,1),(210,270,2)):
                for y in (top,top+20,bottom):p.draw_line((50,y),(400,y))
                for row in range(2):
                    p.insert_text((60,top+36+row*15),'Model',fontsize=9)
                    for col in range(columns):p.insert_text((210+col*90,top+36+row*15),str(10+row+col),fontsize=9)
            p.insert_text((50,165),'Table 1: Primary',fontsize=10)
            p.insert_text((50,295),'Table 2: Neighbour',fontsize=10)
            self.assertIsNotNone(m1_parse.table_caption_rects(p,'Table 1: Primary',min_numbers=3))
            result=m1_parse.table_caption_rects(p,'Table 1: Primary',min_numbers=3,
                        other_captions=[m1_parse.pymupdf.Rect(50,284,200,298)])
            self.assertIsNone(result)

    def test_parenthetical_cross_reference_is_not_a_caption(self):
        with m1_parse.pymupdf.open() as doc:
            page=doc.new_page()
            for y,text in [(60,'Table 1(d) shows the ablation results.'),(100,'Table 2(c) and (d) show the comparison.'),
                           (160,'Table 1. Real caption.'),(240,'Table 1 (continued)')]:
                page.insert_text((50,y),text)
            captions=figure_catalogue.native_captions(page)
            self.assertEqual([c['text'] for c in captions],['Table 1. Real caption.','Table 1 (continued)'])

    def test_panel_descriptions_do_not_hide_connected_graphics(self):
        with tempfile.TemporaryDirectory() as tmp,m1_parse.pymupdf.open() as doc:
            page=doc.new_page(width=600,height=800)
            page.draw_rect((80,80,220,140))
            page.draw_rect((320,80,460,140))
            text='Panels describe the encoded inputs and predicted outputs under the stated conditions. '*3
            for x,label in [(70,'a'),(310,'b')]:
                page.insert_textbox((x,145,x+180,220),'('+label+') '+text,fontsize=8)
            page.insert_text((60,225),'Figure 1: Paired diagrams',fontsize=11)
            path=Path(tmp)/'panels.pdf';doc.save(path)
            parsed={'paras':[{'page':1,'kind':'caption','text':'Figure 1: Paired diagrams',
                              'rects':[{'page':1,'bbox':[60,213,300,228]}]}]}
            before=copy.deepcopy(parsed)
            item=figure_catalogue.catalogue(path,parsed)[0]
            self.assertEqual(item['idx'],0)
            self.assertLess(item['regions'][0]['bounds'][1],.11)
            self.assertEqual(parsed,before)

    def test_ordinary_intervening_prose_remains_a_barrier(self):
        with m1_parse.pymupdf.open() as doc:
            page=doc.new_page(width=600,height=800)
            page.draw_rect((80,80,460,140))
            page.insert_textbox((80,145,460,205),'An unrelated paragraph explains experimental limitations and contextual assumptions. '*4,fontsize=9)
            page.insert_text((60,215),'Figure 1: Separate caption',fontsize=11)
            cap=figure_catalogue.native_captions(page)[0]
            self.assertEqual(figure_catalogue.native_regions(page,cap,[cap],[[80,80,460,140]]),[])


@unittest.skipUnless(all((ROOT/'papers_audit'/n).exists() for n in
                        ('c1_acl_bart.pdf','c1_cvpr_fpn.pdf','c2_natcomm.pdf')),'optional cross-paper batch unavailable')
class RealCrossPaperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gold=json.loads((ROOT/'tools/fixtures/cross_paper_batch1.json').read_text(encoding='utf-8'))
        cls.parsed={p['file']:{'paras':m1_parse.parse_pdf(str(ROOT/'papers_audit'/p['file']))} for p in cls.gold['papers']}

    def test_real_caption_sets_and_reviewed_boundaries(self):
        for paper in self.gold['papers']:
            path=ROOT/'papers_audit'/paper['file'];parsed=self.parsed[paper['file']];before=copy.deepcopy(parsed)
            items=figure_catalogue.catalogue(path,parsed)
            self.assertEqual(sorted((i['kind'],i['number'],i['page']) for i in items),sorted(map(tuple,paper['captions'])))
            self.assertEqual(parsed,before)
            with m1_parse.pymupdf.open(path) as doc:
                if paper['file']=='c1_acl_bart.pdf':
                    item=next(i for i in items if i['kind']=='figure' and i['number']=='1');b=item['regions'][0]['bounds'];p=doc[1]
                    box=[v*(p.rect.width if n%2==0 else p.rect.height) for n,v in enumerate(b)]
                    self.assertLessEqual(box[0],73);self.assertLessEqual(box[1],63)
                    self.assertGreaterEqual(box[2],525);self.assertTrue(358<=box[3]<=360)
                    five=next(i for i in items if i['kind']=='table' and i['number']=='5')
                    six=next(i for i in items if i['kind']=='table' and i['number']=='6')
                    self.assertLess(five['regions'][0]['bounds'][3],six['regions'][0]['bounds'][1])
                elif paper['file']=='c1_cvpr_fpn.pdf':
                    two=next(i for i in items if i['kind']=='table' and i['number']=='2');b=two['regions'][0]['bounds']
                    self.assertTrue(208<=b[1]*doc[5].rect.height<=211)
                    self.assertTrue(293<=b[3]*doc[5].rect.height<=295)
                    for n in ('3','4'):
                        pending=next(i for i in items if i['kind']=='table' and i['number']==n)
                        self.assertEqual(pending['geometry_status'],'located')
                        degraded=table_reader.read_table(path,parsed,item_id=pending['id'])
                        self.assertTrue(any(s['rows'] for s in degraded['segments']))
                        self.assertTrue(degraded['segments'][0]['warning'])
                else:
                    table=next(i for i in items if i['kind']=='table')
                    self.assertEqual(table['rotation'],270);self.assertTrue(table['regions'])

    def test_bart_reviewed_cells_and_original_source_rows(self):
        paper=self.gold['papers'][0];path=ROOT/'papers_audit'/paper['file'];parsed=self.parsed[paper['file']]
        items=figure_catalogue.catalogue(path,parsed)
        with m1_parse.pymupdf.open(path) as doc:
            for expected in paper['tables']:
                item=next(i for i in items if i['kind']=='table' and i['number']==expected['number'])
                result=table_reader.read_table(path,parsed,item_id=item['id']);segment=result['segments'][0]
                self.assertEqual(segment['header'],expected['header'])
                self.assertEqual(segment.get('header_note',''),expected['header_note'])
                self.assertEqual([row['cells'] for row in segment['rows']],expected['rows'])
                for row in segment['rows']:
                    page=doc[row['page']-1];box=m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height) for n,v in enumerate(row['bounds'])])
                    source=unicodedata.normalize('NFKC',re.sub(r'\s+','',page.get_textbox(box)))
                    for value in row['cells']:self.assertIn(unicodedata.normalize('NFKC',re.sub(r'\s+','',value)),source)


if __name__=='__main__':unittest.main()
