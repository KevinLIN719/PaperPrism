import copy
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import m1_parse
import table_below_caption
import table_reader


class CaptionBelowTableTests(unittest.TestCase):
    def read(self,variant='plain'):
        with tempfile.TemporaryDirectory() as tmp,m1_parse.pymupdf.open() as doc:
            page=doc.new_page(width=600,height=800)
            for y in (80,120,200):
                page.draw_line((60 if variant=='internal_bottom' and y==200 else 50,y),
                               (490 if variant=='internal_bottom' and y==200 else 500,y))
            if variant=='internal_bottom':page.draw_line((50,170),(500,170))
            def put(x,y,text):
                page.insert_text((x-m1_parse.pymupdf.get_text_length(text,fontsize=10)/2,y),text,fontsize=10)
            if variant!='extra_column':
                if variant=='same_line_groups':page.insert_text((290,94),'GroupA           GroupB',fontsize=10)
                elif variant in ('two_level','bad_slash','upper_stub_section'):
                    put(300,94,'GroupA');put(420,94,'GroupB')
                else:put(360,94,'Dataset A')
            if variant=='grouped':put(360,104,'Additional group')
            for x,text in ((300,'Force (N)'),(420,'Force (N)' if variant=='duplicate_metrics' else 'Mass (kg)')):put(x,114,text)
            if variant=='labelled_stub':page.insert_text((55,114),'Model',fontsize=10)
            if variant=='upper_stub_section':
                page.insert_text((55,94),'Model',fontsize=10)
                page.draw_line((50,154),(500,154))
                page.insert_text((55,166),'Group label',fontsize=8)
            if variant=='extra_column':put(180,114,'Extra score')
            for n,label in enumerate(('Steel','Glass','Copper')):
                y=140+n*20
                if variant=='upper_stub_section':y=(140,180,195)[n]
                page.insert_text((55,y),label+(' 3' if variant=='numeric_label' and n==1 else ''),fontsize=10)
                if variant=='extra_column' and n>0:put(180,y,'9.9')
                for col,(x,value) in enumerate(((300,'12.5'),(420,'1.20'))):
                    if variant=='right_units':
                        value=(('100000.5','2.4','3M') if col==0 else ('0.5M','2M','4M'))[n]
                        heading='Force (N)' if col==0 else 'Mass (kg)'
                        right=x+m1_parse.pymupdf.get_text_length(heading,fontsize=10)/2
                        page.insert_text((right-m1_parse.pymupdf.get_text_length(value,fontsize=10),y),value,fontsize=10)
                        continue
                    if variant=='two_level':value='12.5/-' if col==0 else '1.20/2.40'
                    if variant=='bad_slash':value='1/2/3'
                    if variant=='missing' and n==1 and col==0:continue
                    put(x,y,value)
            if variant=='note':page.insert_text((55,193),'Additional unstructured text',fontsize=8)
            if variant=='underline':page.draw_line((295,199),(305,199))
            if variant=='other_caption':page.insert_text((50,218),'Table 9: Closer caption',fontsize=10)
            page.insert_text((50,245 if variant=='other_caption' else 230),'Table 1: Measurements',fontsize=10)
            path=Path(tmp)/'below.pdf';doc.save(path)
            with m1_parse.pymupdf.open(path) as reopened:
                item={'idx':0,'page':1,'caption':'Table 1: Measurements',
                      'regions':[{'page':1,'bounds':[49/600,79/800,501/600,201/800]}]}
                source=reopened[0]
                if variant=='boundary_mark':
                    native_get=source.get_text
                    def boundary_text(kind,**kwargs):
                        result=native_get(kind,**kwargs)
                        if kind=='words':result.append((80,199,84,202,'*',999,0,0))
                        return result
                    with patch.object(source,'get_text',side_effect=boundary_text):
                        return table_below_caption.read(source,item,table_reader.normalized)
                return table_below_caption.read(source,item,table_reader.normalized)

    def test_title_units_and_blank_stub_are_preserved(self):
        result=self.read()
        self.assertEqual(result['header'],['','Force (N)','Mass (kg)'])
        self.assertEqual(result['header_note'],'Dataset A')
        self.assertEqual(result['rows'][0]['cells'],['Steel','12.5','1.20'])
        self.assertEqual(len(result['rows']),3)
        self.assertEqual(self.read('labelled_stub')['header'][0],'Model')

    def test_ambiguous_or_incomplete_ranges_are_not_delivered(self):
        for variant in ('internal_bottom','missing','note','grouped','other_caption','same_line_groups','extra_column','boundary_mark','duplicate_metrics'):
            with self.subTest(variant=variant):self.assertIsNone(self.read(variant))

    def test_numeric_label_suffix_and_short_underline_are_preserved(self):
        self.assertEqual(self.read('numeric_label')['rows'][1]['cells'][0],'Glass 3')
        self.assertEqual(len(self.read('underline')['rows']),3)

    def test_different_source_header_titles_prevent_continuation_merge(self):
        a=self.read();b=copy.deepcopy(a);b['header_note']='Dataset B'
        result=table_reader.assemble([a,b])
        self.assertEqual(result['mode'],'separate')
        self.assertEqual(result['rows'],[])

    def test_per_column_header_levels_and_slash_values(self):
        result=self.read('two_level')
        self.assertEqual(result['header'],['','GroupA\nForce (N)','GroupB\nMass (kg)'])
        self.assertEqual(result['rows'][0]['cells'],['Steel','12.5/-','1.20/2.40'])
        self.assertIsNone(self.read('bad_slash'))

    def test_repeated_metric_groups_need_titles_and_alignment(self):
        for variant in ('valid','shifted','nonrepeated','crossing_rule'):
            with m1_parse.pymupdf.open() as doc:
                page=doc.new_page(width=650,height=800)
                for y in (80,120,170 if variant!='crossing_rule' else 142,220):page.draw_line((50,y),(560,y))
                def put(x,y,t):page.insert_text((x-m1_parse.pymupdf.get_text_length(t,fontsize=10)/2,y),t,fontsize=10)
                put(310 if variant=='shifted' else 300,96,'DatasetA');put(480,96,'DatasetB')
                for x,t in zip((270,330,450,510),('ScoreA','ScoreB','ScoreA','ScoreC' if variant=='nonrepeated' else 'ScoreB')):put(x,114,t)
                for n,y in enumerate((145,190,210)):
                    page.insert_text((55,y),'Method'+str(n),fontsize=10)
                    for x in (270,330,450,510):put(x,y,'12.3')
                page.insert_text((50,245),'Table 1: Comparison',fontsize=10)
                item={'idx':0,'page':1,'caption':'Table 1: Comparison','regions':[{'page':1,'bounds':[50/650,80/800,560/650,220/800]}]}
                result=table_below_caption.read(page,item,table_reader.normalized)
                if variant=='valid':
                    self.assertEqual(result['header'],['','DatasetA\nScoreA','DatasetA\nScoreB','DatasetB\nScoreA','DatasetB\nScoreB'])
                    self.assertEqual(len(result['rows']),3)
                else:self.assertIsNone(result,variant)

    def test_upper_stub_and_source_section_row(self):
        result=self.read('upper_stub_section')
        self.assertEqual(result['header'],['Model','GroupA\nForce (N)','GroupB\nMass (kg)'])
        self.assertEqual(result['rows'][1]['cells'],['Group label','',''])
        self.assertTrue(result['warning'])

    def test_right_alignment_and_scaled_number_suffixes(self):
        result=self.read('right_units')
        self.assertEqual(result['rows'][0]['cells'],['Steel','100000.5','0.5M'])
        self.assertEqual(result['rows'][2]['cells'],['Copper','3M','4M'])

    def test_open_edges_and_two_text_columns_keep_original_blanks(self):
        with m1_parse.pymupdf.open() as doc:
            page=doc.new_page(width=600,height=800)
            for y in (100,140):page.draw_line((50,y),(500,y))
            for x,t in ((55,'method'),(180,'data'),(300,'ScoreA'),(420,'ScoreB')):
                if x>=300:x-=m1_parse.pymupdf.get_text_length(t,fontsize=10)/2
                page.insert_text((x,95),t,fontsize=10)
            for n,y in enumerate((114,134,154)):
                page.insert_text((55,y),'Long model configuration' if n==0 else 'Method'+str(n),fontsize=10)
                if n!=1:page.insert_text((180,y),'Dataset',fontsize=10)
                for x in (300,420):page.insert_text((x-m1_parse.pymupdf.get_text_length('12.5',fontsize=10)/2,y),'12.5',fontsize=10)
            page.insert_text((50,183),'Table 1: Results',fontsize=10)
            original=page.get_text
            def combined(kind,**kw):
                if kind=='blocks':return [(55,84,444,157,'native combined grid',0,0),(50,172,150,186,'Table 1: Results',1,0)]
                return original(kind,**kw)
            item={'idx':0,'page':1,'caption':'Table 1: Results','regions':[{'page':1,'bounds':[50/600,81/800,500/600,159/800]}]}
            with patch.object(page,'get_text',side_effect=combined):result=table_below_caption.read(page,item,table_reader.normalized)
            self.assertEqual(result['header'],['method','data','ScoreA','ScoreB'])
            self.assertEqual(result['rows'][0]['cells'][0],'Long model configuration')
            self.assertEqual(result['rows'][1]['cells'],['Method1','','12.5','12.5'])
            self.assertTrue(result['warning'])


if __name__=='__main__':unittest.main()
