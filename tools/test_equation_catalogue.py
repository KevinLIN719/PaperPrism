import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import equation_catalogue
import figure_catalogue


class EquationTests(unittest.TestCase):
    def test_neighboring_seeds_and_math_heavy_prose_are_not_merged(self):
        def block(box,text):return {'bbox':box,'lines':[{'spans':[{'text':text,'font':'CMMI10'}]}]}
        blocks=[block((200,100,380,112),'alpha = beta'),block((200,126,380,138),'gamma = delta'),
                block((250,115,350,123),'x'),
                block((200,142,400,154),'These explanatory words must remain separate from every detected equation')]
        page=SimpleNamespace(number=0,rect=equation_catalogue.m1_parse.pymupdf.Rect(0,0,600,800),get_text=lambda kind:{'blocks':blocks})
        class Doc:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def __iter__(self):return iter([page])
        with patch.object(equation_catalogue.m1_parse.pymupdf,'open',return_value=Doc()):
            result=equation_catalogue.catalogue('unused.pdf')
        self.assertEqual([r['text'] for r in result],['alpha = beta','gamma = delta'])
    def test_attention_known_display_regions_and_fraction(self):
        path=ROOT/'demo_papers/attention_1706.03762.pdf'
        items=figure_catalogue.catalogue(path,{'paras':[]})
        result=equation_catalogue.catalogue(path,items)
        self.assertEqual([x['page'] for x in result],[4,5,5,5,6,6,7])
        for needle in ['Attention(','MultiHead(','FFN(','sin','cos','lrate']:
            self.assertTrue(any(needle in r['text'].replace(' ','') for r in result),needle)
        fraction=result[0]
        self.assertIn('√',fraction['text']);self.assertIn('(1)',fraction['text'])
        self.assertGreater(fraction['bounds'][3]*792,490)
        self.assertLess(fraction['bounds'][3]*792,499)
        self.assertEqual(result,equation_catalogue.catalogue(path,items))
        self.assertEqual(len({r['id'] for r in result}),len(result))

    def test_excluded_page_body_does_not_become_equation(self):
        path=ROOT/'demo_papers/attention_1706.03762.pdf'
        excluded=[{'regions':[{'page':n,'bounds':[0,0,1,1]}]} for n in range(1,16)]
        self.assertEqual(equation_catalogue.catalogue(path,excluded),[])


if __name__=='__main__':unittest.main()
