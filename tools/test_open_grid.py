import json
import sys
import unittest
import unicodedata
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import m1_parse
import table_open_grid
import table_reader


class OpenGridTests(unittest.TestCase):
    def sample(self, ticks=False, boundary=False):
        doc=m1_parse.pymupdf.open();page=doc.new_page(width=600,height=800)
        for x in (160,260,360):
            page.draw_line((x,85 if ticks else 70),(x,95 if ticks else 150))
        page.draw_line((60,90),(450,90))
        for x,text in zip((65,180,280,380),('method','feature','AP','AR')):
            page.insert_text((x,82),text,fontsize=9)
        for n,y in enumerate((105,125,145)):
            for x,text in zip((65,180,280,380),('model '+str(n),'C4',str(30+n),str(40+n))):
                page.insert_text((x,y),text,fontsize=9)
        if boundary:
            page.insert_text((352,125),'crossing',fontsize=9)
        page.insert_text((60,172),'Table 1: Detection results',fontsize=10)
        cap=next(b for b in page.get_text('blocks') if b[4].startswith('Table'))
        return doc,page,cap

    def test_complete_open_rows_and_empty_columns(self):
        doc,page,cap=self.sample()
        with doc:
            box=table_open_grid.locate(page,cap[:4]);self.assertIsNotNone(box)
            item={'idx':0,'page':1,'caption':cap[4].strip(), 'regions':[{'page':1,'bounds':table_reader.normalized(box,page)}]}
            result=table_open_grid.read(page,item,table_reader.normalized)
            self.assertEqual(result['header'],['method','feature','AP','AR'])
            self.assertEqual([r['cells'] for r in result['rows']],
                             [['model '+str(n),'C4',str(30+n),str(40+n)] for n in range(3)])
            self.assertTrue(result['warning'])

    def test_axis_ticks_are_not_persistent_grid(self):
        doc,page,cap=self.sample(ticks=True)
        with doc:self.assertIsNone(table_open_grid.locate(page,cap[:4]))

    def test_other_caption_inside_body_rejects(self):
        doc,page,cap=self.sample()
        with doc:self.assertIsNone(table_open_grid.locate(page,cap[:4],[(80,110,200,120)]))

    def test_uncertainty_cells_and_extended_rules(self):
        for variant in ('valid','missing_operator','extended'):
            with m1_parse.pymupdf.open() as doc:
                page=doc.new_page(width=600,height=800)
                end=230 if variant=='extended' else 150
                for x in (160,300):page.draw_line((x,70),(x,end))
                page.draw_line((60,90),(450,90))
                for x,t in ((65,'Model'),(190,'Mean'),(350,'Other')):page.insert_text((x,82),t,fontsize=8)
                for y in (104,118,132,146):
                    for x,t in ((65,'Sample'),(180,'138 2' if variant=='missing_operator' else '138 ± 2'),(320,'1909 ± 66')):page.insert_text((x,y),t,fontsize=8)
                page.insert_text((60,end+22),'Table 1: Estimates',fontsize=9)
                cap=next(b for b in page.get_text('blocks') if b[4].startswith('Table'))
                box=table_open_grid.locate(page,cap[:4])
                if variant=='extended':self.assertIsNone(box);continue
                self.assertIsNotNone(box)
                item={'idx':0,'page':1,'caption':cap[4].strip(),'regions':[{'page':1,'bounds':table_reader.normalized(box,page)}]}
                result=table_open_grid.read(page,item,table_reader.normalized)
                if variant=='valid':self.assertEqual(result['rows'][0]['cells'],['Sample','138 ± 2','1909 ± 66'])
                else:self.assertIsNone(result)

    def test_compact_single_native_header_line_and_blank_stub(self):
        with m1_parse.pymupdf.open() as doc:
            page=doc.new_page(width=600,height=800)
            for x in (200,300,400):page.draw_line((x,70),(x,150))
            page.draw_line((50,90),(500,90))
            page.insert_text((210,82),'Alpha          Beta          Gamma          Delta',fontsize=8)
            # Use the actual compact header's column positions for the data.
            heads=page.get_text('words');centers=[(w[0]+w[2])/2 for w in heads]
            for y in (105,125,145):
                page.insert_text((55,y),'Model',fontsize=8)
                for x in centers:page.insert_text((x-4,y),'12',fontsize=8)
            page.insert_text((50,175),'Table 1: Scores',fontsize=10)
            cap=next(b for b in page.get_text('blocks') if b[4].startswith('Table'))
            box=table_open_grid.locate(page,cap[:4])
            item={'idx':0,'page':1,'caption':cap[4].strip(),'regions':[{'page':1,'bounds':table_reader.normalized(box,page)}]}
            result=table_open_grid.read(page,item,table_reader.normalized)
            self.assertEqual(result['header'],['','Alpha','Beta','Gamma','Delta'])
            self.assertEqual(result['rows'][0]['cells'],['Model','12','12','12','12'])

    def test_crossing_cell_boundary_rejects(self):
        doc,page,cap=self.sample(boundary=True)
        with doc:
            box=table_open_grid.locate(page,cap[:4]);self.assertIsNotNone(box)
            item={'idx':0,'page':1,'caption':cap[4].strip(),'regions':[{'page':1,'bounds':table_reader.normalized(box,page)}]}
            self.assertIsNone(table_open_grid.read(page,item,table_reader.normalized))

    def test_group_headers_require_physical_partition(self):
        for divided in (True,False):
            doc,page,cap=self.sample()
            with doc:
                page.draw_line((60,68),(450,68))
                if divided:page.draw_line((260,50),(260,70))
                page.insert_text((100,62),'GroupA',fontsize=8)
                page.insert_text((300,62),'GroupB',fontsize=8)
                # Extend the top boundary at the other two persistent dividers.
                for x in (160,360):page.draw_line((x,68),(x,70))
                box=table_open_grid.locate(page,cap[:4])
                item={'idx':0,'page':1,'caption':cap[4].strip(),'regions':[{'page':1,'bounds':table_reader.normalized(box,page)}]}
                result=table_open_grid.read(page,item,table_reader.normalized)
                self.assertIsNotNone(result)
                if divided:self.assertEqual(result['header'],['GroupA\nmethod','GroupA\nfeature','GroupB\nAP','GroupB\nAR'])
                else:self.assertFalse(any('\n' in h for h in result['header']))

    def test_parent_title_centered_on_middle_child_is_not_duplicated(self):
        doc,page,cap=self.sample()
        with doc:
            page.draw_line((60,68),(450,68));page.draw_line((160,50),(160,70))
            for x in (260,360):page.draw_line((x,68),(x,70))
            title='GroupA';x=285-m1_parse.pymupdf.get_text_length(title,fontsize=8)/2
            page.insert_text((x,62),title,fontsize=8)
            box=table_open_grid.locate(page,cap[:4])
            item={'idx':0,'page':1,'caption':cap[4].strip(),'regions':[{'page':1,'bounds':table_reader.normalized(box,page)}]}
            result=table_open_grid.read(page,item,table_reader.normalized)
            self.assertEqual(result['header'],['method','GroupA\nfeature','GroupA\nAP','GroupA\nAR'])

    @unittest.skipUnless((ROOT/'papers_audit/c1_cvpr_fpn.pdf').exists(),'optional FPN PDF unavailable')
    def test_fpn_gold(self):
        import figure_catalogue
        path=ROOT/'papers_audit/c1_cvpr_fpn.pdf';parsed={'paras':m1_parse.parse_pdf(str(path))}
        items=figure_catalogue.catalogue(path,parsed)
        gold=json.loads((ROOT/'tools/fixtures/fpn_open_grid.json').read_text(encoding='utf-8'))
        for expected in gold:
            item=next(i for i in items if i['kind']=='table' and i['number']==expected['number'])
            segment=table_reader.read_table(path,parsed,item_id=item['id'])['segments'][0]
            self.assertEqual(segment['extraction'],'native_open_grid')
            self.assertEqual(segment['header'],expected['header'])
            self.assertEqual([r['cells'] for r in segment['rows']],expected['rows'])
            with m1_parse.pymupdf.open(path) as doc:
                for row in segment['rows']:
                    page=doc[row['page']-1]
                    box=m1_parse.pymupdf.Rect([v*(page.rect.width if n%2==0 else page.rect.height) for n,v in enumerate(row['bounds'])])
                    source=unicodedata.normalize('NFKC',''.join(page.get_textbox(box).split()))
                    for value in row['cells']:self.assertIn(unicodedata.normalize('NFKC',''.join(value.split())),source)


if __name__=='__main__':unittest.main()
