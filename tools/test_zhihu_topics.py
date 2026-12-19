import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import zhihu
import llm


class ZhihuSettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / 'settings.json')
        for context in (patch.object(llm, 'SETTINGS_PATH', self.path),
                        patch.object(llm, '_SETTINGS', None),
                        patch.object(llm, '_load_dotenv'),
                        patch.dict(os.environ, {}, clear=True)):
            context.start()
            self.addCleanup(context.stop)

    def test_secret_precedence_and_search(self):
        self.assertEqual(llm.settings_info()['zhihu_secret_source'], 'none')
        os.environ['ZHIHU_ACCESS_SECRET'] = 'env-example'
        self.assertEqual(llm.settings_info()['zhihu_secret_source'], 'env')
        llm.save_settings({'zhihu_access_secret': ' local-example '})
        llm._SETTINGS = None
        llm.save_settings({'model': 'test-model'})
        info = llm.settings_info()
        self.assertEqual(info['zhihu_secret_source'], 'settings')
        self.assertNotIn('local-example', json.dumps(info))
        self.assertNotIn('local-example', json.dumps(zhihu.quota_hint()))
        with patch.object(zhihu.urllib.request, 'urlopen') as send:
            send.return_value.__enter__.return_value.read.return_value = b'{"Code":0}'
            self.assertEqual(zhihu.search('example'), ([], None))
            self.assertEqual(send.call_args.args[0].get_header('Authorization'), 'Bearer local-example')
        llm.save_settings({'zhihu_access_secret': ''})
        self.assertEqual(llm.zhihu_access_secret(), 'env-example')
        self.assertEqual(llm.config()['model'], 'test-model')
        del os.environ['ZHIHU_ACCESS_SECRET']
        with patch.object(zhihu.urllib.request, 'urlopen') as send:
            self.assertEqual(zhihu.search('example')[1][0], 'nokey')
            send.assert_not_called()

    def test_invalid_secret_or_failed_write_keeps_previous_setting(self):
        llm.save_settings({'zhihu_access_secret': 'previous'})
        with self.assertRaises(ValueError):
            llm.save_settings({'zhihu_access_secret': 'Bearer invalid'})
        with patch.object(llm.os, 'replace', side_effect=OSError('write failed')), self.assertRaises(OSError):
            llm.save_settings({'zhihu_access_secret': 'replacement'})
        self.assertEqual(llm.zhihu_access_secret(), 'previous')


class DiscussionTests(unittest.TestCase):
    bundle = {'summary':{'glossary':[{'term':'residual learning','zh':'残差学习'}]}}

    def test_topics_and_manual_fallback(self):
        queries=zhihu.pick_topic_queries(self.bundle)
        self.assertEqual([q['topic'] for q in queries],['concept','experiment','reproduce'])
        self.assertEqual(len(set(q['q'] for q in queries)),3)
        self.assertTrue(all('残差学习' in q['q'] for q in queries))
        with patch.object(zhihu,'has_secret',return_value=False),patch.object(zhihu,'search') as search:
            card,cached=zhihu.build_card(self.bundle)
        self.assertFalse(cached)
        self.assertEqual(card['asked'],0)
        self.assertEqual(len(card['queries']),3)
        self.assertTrue(all(q['url'].startswith('https://') for q in card['queries']))
        search.assert_not_called()

    def test_old_cache_requires_explicit_refresh(self):
        previous={'status':'ok','queries':[{'q':'old','items':[]}],'total':1}
        with patch.object(zhihu,'search') as search:
            card,cached=zhihu.build_card({**self.bundle,'zhihu':previous})
        self.assertTrue(cached)
        self.assertEqual(card['queries'],previous['queries'])
        search.assert_not_called()

    def test_refresh_preserves_topics_and_deduplicates(self):
        item={'title':'残差学习实验','url':'https://www.zhihu.com/question/1','snippet':'training setup','vote':1}
        with patch.object(zhihu,'has_secret',return_value=True),patch.object(zhihu,'search',return_value=([item],None)) as search,patch.object(zhihu,'_score',return_value=2):
            card,cached=zhihu.build_card(self.bundle,refresh=True)
        self.assertFalse(cached)
        self.assertEqual(search.call_count,3)
        self.assertEqual(card['total'],1)
        self.assertEqual([q['topic'] for q in card['queries']],['concept','experiment','reproduce'])

    def test_votes_do_not_change_relevance(self):
        item={'title':'residual training','snippet':'optimization'}
        self.assertEqual(zhihu._score({**item,'vote':0},['optimization'],'residual'),zhihu._score({**item,'vote':100000},['optimization'],'residual'))
        self.assertEqual(zhihu.pick_topic_queries({}),[])

    def test_topic_filter_rejects_generic_explanations(self):
        self.assertFalse(zhihu.topic_matches({'title':'形状记忆聚合物基本概念'},'reproduce'))
        self.assertTrue(zhihu.topic_matches({'title':'ResNet训练参数与代码实现'},'reproduce'))
        self.assertTrue(zhihu.topic_matches({'title':'SMP温度与测量实验'},'experiment'))
        self.assertFalse(zhihu.topic_matches({'title':'新材料实现形状记忆'},'reproduce'))

    def test_existing_topic_cache_is_filtered_without_network(self):
        previous={'status':'ok','total':1,'queries':[{'topic':'reproduce','items':[{'title':'形状记忆基本原理'}]}]}
        with patch.object(zhihu,'search') as search:
            card,cached=zhihu.build_card({'zhihu':previous})
        self.assertTrue(cached);self.assertEqual(card['total'],0);self.assertEqual(card['status'],'empty')
        self.assertEqual(len(previous['queries'][0]['items']),1)
        search.assert_not_called()


if __name__=='__main__':unittest.main()
