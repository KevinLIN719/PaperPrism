import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import m1_parse
import table_reader


class TextLayoutTests(unittest.TestCase):
    def read(self, variant='plain'):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'plain.pdf';doc=m1_parse.pymupdf.open();paras=[]
            for n in range(2):
                page=doc.new_page();caption='Table 1. '+('Continued.' if n else 'Measurements.')
                page.insert_text((50,70),caption)
                if variant=='multilevel':page.insert_text((50,90),'Grouped measurements')
                for x,text in zip((50,200,350),('Object','Force (N)','Mass (kg)')):
                    page.insert_text((x,110),text)
                for i,values in enumerate([('Steel','12.5','1.20'),('Glass','8.0','0.84'),('Copper','15.3','2.01')]):
                    y=130+i*(40 if variant=='gap' else 18)
                    for col,(x,text) in enumerate(zip((50,200,350),values)):
                        if variant=='missing' and i==1 and col==1:continue
                        page.insert_text((x,y),text)
                    if variant=='unlabelled':page.insert_text((20,y),'label')
                paras.append({'kind':'caption','page':n+1,'text':caption,'rects':[{'page':n+1,'bbox':[50,55,300,74]}]})
            doc.save(path);doc.close()
            return table_reader.read_table(str(path),{'paras':paras},0)

    def test_plain_columns_and_units_preserved(self):
        result=self.read()
        self.assertEqual(result['mode'],'merged')
        self.assertEqual(result['header'],['Object','Force (N)','Mass (kg)'])
        self.assertEqual(len(result['rows']),6)
        self.assertEqual(result['rows'][0]['cells'],['Steel','12.5','1.20'])

    def test_ambiguous_layouts_do_not_deliver_partial_table(self):
        for variant in ('multilevel','missing','gap','unlabelled'):
            with self.subTest(variant=variant):
                result=self.read(variant)
                self.assertEqual(result['rows'],[])
                self.assertEqual(result['mode'],'separate')


if __name__=='__main__':unittest.main()
