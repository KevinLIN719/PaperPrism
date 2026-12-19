import json
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import m1_parse
import figure_catalogue
import table_reader
import code_figure_geometry


class LayoutRepairs(unittest.TestCase):
    def test_bilingual_caption_recovers_wrapped_title_without_crossing_body(self):
        for size,expected in ((10,1),(12,2)):
            with m1_parse.pymupdf.open() as doc:
                p=doc.new_page(width=600,height=800)
                p.insert_text((50,80),'Table 1: Entity modeling in Frame',fontname='tibo',fontsize=10)
                p.insert_text((85,98),'Method',fontname='tibo',fontsize=size)
                p.insert_text((70,116),'表 1：需求模型元素',fontname='china-s',fontsize=10)
                captions=figure_catalogue.native_captions(p)
                self.assertEqual(len(captions),expected)
                if expected==1:self.assertIn('Method',captions[0]['text'])
    def test_native_pseudocode_figure_and_mixed_font_rejection(self):
        with m1_parse.pymupdf.open() as doc:
            p=doc.new_page(width=600,height=800)
            p.insert_textbox((60,60,480,220),'\n'.join('result_'+str(n)+' = encode(input_data) # explicit computation' for n in range(8)),fontname='cour',fontsize=9)
            cap={'bbox':[60,160,480,175],'text':'Figure 1. Pseudocode for training'}
            self.assertIsNotNone(code_figure_geometry.locate(p,cap))
            self.assertIsNone(code_figure_geometry.locate(p,{**cap,'text':'Figure 1. Training results'}))
            original=p.get_text
            def mixed(kind,**kw):
                data=original(kind,**kw)
                data['blocks'][0]['lines'][-1]['spans'][0]['font']='BodyFont'
                data['blocks'][0]['lines'][-1]['spans'][0]['text']='Method'
                return data
            with patch.object(p,'get_text',side_effect=mixed):self.assertIsNone(code_figure_geometry.locate(p,cap))

    @unittest.skipUnless(all((ROOT/'papers_audit'/n).exists() for n in ['c1_pmlr_clip.pdf','c5_opt.pdf','c9_arxiv_gan.pdf','c8_crad_202330746.pdf']), 'optional layout cases unavailable')
    def test_real_code_bounds_and_numeric_cells(self):
        gold=json.loads((ROOT/'tools/fixtures/layout_repairs.json').read_text(encoding='utf-8'))
        for expected in gold:
            path=ROOT/expected['path'];parsed={'paras':m1_parse.parse_pdf(str(path))}
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),expected['sha256'])
            before=json.dumps(parsed,sort_keys=True);items=figure_catalogue.catalogue(path,parsed)
            item=next(i for i in items if i['kind']==expected['kind'] and i['number']==expected['number'] and i['page']==expected['page'])
            if expected.get('caption_only_check'):
                self.assertEqual(len([i for i in items if i['kind']=='table' and i['number']=='1' and i['page']==4]),1)
                self.assertIn('Method',item['caption']);continue
            self.assertTrue(item['regions'])
            if expected['kind']=='table':
                segment=table_reader.read_table(path,parsed,item_id=item['id'])['segments'][0]
                self.assertEqual(segment['header'],expected['header'])
                self.assertEqual([r['cells'] for r in segment['rows']],expected['rows'])
            else:
                with m1_parse.pymupdf.open(path) as doc:
                    bounds=[v*(doc[2].rect.width if n%2==0 else doc[2].rect.height) for n,v in enumerate(item['regions'][0]['bounds'])]
                    self.assertGreater(bounds[0],300);self.assertLess(bounds[1],68);self.assertTrue(282<bounds[3]<290)
            if path.name=='c5_opt.pdf':self.assertFalse(any(i['kind']=='table' and i['number']=='1' and i['page']!=2 for i in items))
            self.assertEqual(json.dumps(parsed,sort_keys=True),before)


if __name__=='__main__':unittest.main()
