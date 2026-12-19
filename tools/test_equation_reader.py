import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import equation_reader


class EquationReaderTests(unittest.TestCase):
    def result(self):return {'latex':r'y=\frac{x^2}{d_k}','meaning':'分子平方后除以分母。',
        'symbols':[{'symbol':'d_k','meaning':'原文未说明，未知','sources':[]}],
        'assumptions':['分母非零'],'uncertainties':[],'sources':[0]}

    def run_reader(self,result=None,review=None,finish='stop',bounds=None,manual=False):
        target={'id':'eq-test','page':4,'bounds':[.35,.58,.84,.63],'text':'x = y'}
        if bounds is not None:target['bounds']=bounds
        parsed={'paras':[{'i':0,'page':4,'kind':'body','text':'The denominator is d.'}]}
        snapshot=copy.deepcopy(parsed)
        replies=[(json.dumps(self.result() if result is None else result),{'finish_reason':finish}),
                 (json.dumps({'accepted':True,'issues':[]} if review is None else review),{'finish_reason':'stop'})]
        with patch.object(equation_reader.llm,'vision_config',return_value={'key':'test','model':'stub','base':'https://api.deepseek.com'}), \
             patch.object(equation_reader.figure_catalogue,'catalogue',return_value=[]), \
             patch.object(equation_reader.equation_catalogue,'catalogue',return_value=[target]), \
             patch.object(equation_reader.llm,'chat',side_effect=replies) as chat, \
             patch.object(equation_reader.llm,'usage_info',return_value={}):
            response=equation_reader.complete(ROOT/'demo_papers/attention_1706.03762.pdf',parsed,'eq-test',
                {'page':4,'bounds':target['bounds']} if manual else None)
            self.assertEqual(parsed,snapshot);self.assertEqual(chat.call_count,2)
            self.assertIn('image_url',str(chat.call_args_list[0].args[0]))
            self.assertFalse(chat.call_args_list[0].kwargs['thinking'])
            return response

    def test_manual_region_fallback_uses_original_image(self):
        result=self.run_reader(manual=True)
        self.assertEqual(result['equation']['page'],4)
        self.assertEqual(result['status'],'model_reviewed')

    def test_image_pipeline_review_and_uncertainties(self):
        self.assertEqual(self.run_reader()['status'],'model_reviewed')
        self.assertEqual(self.run_reader(review={'accepted':False,'issues':['下标模糊']})['status'],'needs_review')
        result=self.result();result['uncertainties']=['转置待核对']
        self.assertEqual(self.run_reader(result=result)['status'],'needs_review')

    def test_separate_formula_review(self):
        review={'accepted':False,'transcription_ok':True,'interpretation_ok':False,'issues':['维度缺少依据']}
        data=self.run_reader(review=review)
        self.assertEqual(data['transcription_status'],'model_reviewed')
        self.assertEqual(data['interpretation_status'],'needs_review')
        self.assertEqual(data['status'],'needs_review')
        with self.assertRaises(ValueError):
            self.run_reader(review={**review,'transcription_ok':'false'})

    def test_truncation_and_bad_citations_are_not_accepted(self):
        for finish in ('length',None,'tool_calls'):
            with self.assertRaises(ValueError):self.run_reader(finish=finish)
        for cites in ([True],[99],['0']):
            result=self.result();result['sources']=cites
            with self.assertRaises(ValueError):equation_reader.validate(result,{0})

    def test_invalid_geometry_and_incomplete_review_are_rejected(self):
        with patch.object(equation_reader.llm,'vision_config',return_value={'key':'test','model':'stub'}):
            with self.assertRaises(ValueError):equation_reader.complete('unused.pdf',{'paras':[]},None,'invalid')
        for bounds in ([0,0,0,0],[0,0,2,1],[float('nan'),0,1,1]):
            with self.assertRaises(ValueError):self.run_reader(bounds=bounds)
        with self.assertRaises(ValueError):self.run_reader(review={'accepted':'true','issues':[]})
        result=self.result();result['latex']='';result['uncertainties']=['符号无法辨认']
        self.assertEqual(self.run_reader(result=result)['status'],'needs_review')
        result=self.result();result['symbols'][0]['symbol']=' '
        with self.assertRaises(ValueError):equation_reader.validate(result,{0})
        result=self.result();result['symbols']*=2
        with self.assertRaises(ValueError):equation_reader.validate(result,{0})

    def test_latex_shape_and_executable_commands(self):
        for latex in (r'\input{secret}',r'\write18{command}',r'\newcommand{\x}{a}',r'\frac{x}{y',r'x}','$x$'):
            result=self.result();result['latex']=latex
            with self.assertRaises(ValueError):equation_reader.validate(result,{0})
        result=self.result();result['latex']='x < y'
        self.assertEqual(equation_reader.validate(result,{0})['latex'],'x < y')


if __name__=='__main__':unittest.main()
