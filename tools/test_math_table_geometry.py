import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import m1_parse
import figure_catalogue
import table_math_geometry


class MathTableTests(unittest.TestCase):
    def test_geometry_requires_math_fonts_and_complete_rules(self):
        with m1_parse.pymupdf.open() as doc:
            p=doc.new_page(width=600,height=800)
            title='Table 1: Costs of different layer types'
            p.insert_text((280-m1_parse.pymupdf.get_text_length(title,fontsize=10)/2,70),title,fontsize=10)
            for y in (100,125,200):p.draw_line((60,y),(500,y))
            for x,s in ((65,'Layer Type'),(230,'Complexity'),(400,'Path')):p.insert_text((x,117),s,fontsize=10)
            for n,y in enumerate((145,165,185)):
                for x,s in ((65,'Layer'),(230,'O(n)'),(400,'O(n)')):p.insert_text((x,y),s,fontsize=10)
            cap=next(b for b in p.get_text('blocks') if b[4].startswith('Table'))
            self.assertIsNone(table_math_geometry.locate(p,cap[:4]))
            original=p.get_text
            def math_dict(kind,**kw):
                value=original(kind,**kw)
                if kind=='dict':
                    for b in value['blocks']:
                        for line in b.get('lines',[]):
                            for s in line['spans']:s['font']='CMMI10'
                return value
            with patch.object(p,'get_text',side_effect=math_dict):
                self.assertEqual(table_math_geometry.locate(p,cap[:4]),[60,100,500,200])
                self.assertIsNone(table_math_geometry.locate(p,cap[:4],[(65,145,200,155)]))

    def test_public_attention_table1_body_is_selectable(self):
        path=ROOT/'demo_papers/attention_1706.03762.pdf'
        parsed={'paras':m1_parse.parse_pdf(str(path))}
        item=next(i for i in figure_catalogue.catalogue(path,parsed) if i['kind']=='table' and i['number']=='1')
        self.assertEqual(item['page'],6);self.assertEqual(len(item['regions']),1)
        with m1_parse.pymupdf.open(path) as doc:
            b=[v*(doc[5].rect.width if n%2==0 else doc[5].rect.height) for n,v in enumerate(item['regions'][0]['bounds'])]
            self.assertTrue(112<=b[1]<=115);self.assertTrue(185<=b[3]<=189)


if __name__=='__main__':unittest.main()
