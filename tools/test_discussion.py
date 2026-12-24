"""Discussion history, generation and cancellation without live user data."""
import io
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

import discussion
import server
import store


class Handler:
    def __init__(self):
        self.wfile = io.BytesIO()
        self.connection = type('Connection', (), {'settimeout': lambda *a: None})()

    def local_study(self):
        return True

    def send_json(self, data, status=200):
        assert not discussion.workspaces.LOCK._is_owned(), 'Network I/O must not hold the document lock'
        return data, status

    def send_response(self, *args):
        pass

    def send_header(self, *args):
        pass

    def end_headers(self):
        pass


class DiscussionTest(unittest.TestCase):
    def test_single_generation_history_and_current_sources(self):
        parsed = {'paras': [{'text': 'current evidence', 'page': 1, 'kind': 'body'}]}
        prior = [{'q': 'earlier', 'a': 'previous answer', 'used': [0, 999]}]
        emitted = []
        def generate(mode, messages, *args, **kwargs):
            self.assertEqual(messages[1]['content'], 'earlier')
            self.assertIn('current evidence', messages[-1]['content'])
            kwargs['delta']('answer [#0]')
            return 'answer [#0] [#99]'
        with patch.object(discussion.llm, 'config', return_value={'provider': 'agy'}), patch('subscription.run', side_effect=generate) as run:
            record = discussion.answer(parsed, 'why', 0, prior, lambda **e: emitted.append(e), threading.Event())
        self.assertEqual(run.call_count, 1)
        self.assertEqual(record['cited'], [0])
        self.assertEqual(record['unverified_citations'], [99])
        self.assertEqual(record['auto_review'], 'manual')

    def test_legacy_history_does_not_duplicate(self):
        record = {'id': 'q1', 'q': 'old', 'a': 'answer'}
        book = {'asks': [record], 'discussion_sessions': {'s': {'id': 's', 'messages': [record]}}}
        self.assertEqual(list(discussion.sessions(book)), ['s'])

    def test_persistence_stop_and_document_isolation(self):
        with tempfile.TemporaryDirectory() as root, patch.object(store, 'STORE_DIR', root), patch.object(server, 'paper_sha', return_value=('testsha', 'unused', 'test.pdf')), patch.object(server, 'reader_parse', return_value={'paras': []}):
            def answer(parsed, question, idx, prior, emit, cancel, **kwargs):
                emit(delta='reply')
                return {'id': 'q1', 'q': question, 'a': 'reply', 'used': [], 'sources': []}
            handler = Handler()
            with patch.object(discussion, 'answer', side_effect=answer):
                discussion.handle(handler, {'action': 'send', 'question': 'hello'})
            events = [json.loads(line) for line in handler.wfile.getvalue().splitlines()]
            sid = events[0]['session_id']
            data, code = discussion.handle(Handler(), {'action': 'list'})
            self.assertEqual(code, 200)
            self.assertEqual(len(data['sessions']), 1)
            self.assertEqual(data['sessions'][0]['messages'][0]['a'], 'reply')
            event = threading.Event()
            key = (store.store_path('testsha'), sid)
            discussion.ACTIVE[key] = event
            discussion.handle(Handler(), {'action': 'stop', 'session_id': sid})
            self.assertTrue(event.is_set())
            discussion.ACTIVE.pop(key)
            with patch.object(server, 'paper_sha', return_value=('other', 'unused', 'other.pdf')):
                self.assertEqual(discussion.handle(Handler(), {'action': 'list'})[0]['sessions'], [])

    def test_cancelled_generation_not_saved(self):
        parsed = {'paras': [{'text': 'text', 'page': 1}]}
        cancel = threading.Event()
        def run(*args, **kwargs):
            cancel.set()
            return 'partial'
        with patch.object(discussion.llm, 'config', return_value={'provider': 'agy'}), patch('subscription.run', side_effect=run):
            with self.assertRaises(RuntimeError):
                discussion.answer(parsed, 'q', 0, [], lambda **e: None, cancel)

    def test_image_validation_and_vision_followup(self):
        import base64
        from PIL import Image
        output = io.BytesIO()
        Image.new('RGB', (8, 8), 'blue').save(output, format='PNG')
        url = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode()
        images = discussion.validate_images([{'url': url, 'label': 'Page 2'}])
        with self.assertRaises(ValueError):
            discussion.validate_images([{'url': 'https://example.com/private.png'}])
        with self.assertRaises(ValueError):
            discussion.validate_images([{'url': 'data:image/png;base64,YWJj'}])
        with self.assertRaises(ValueError):
            discussion.validate_images([{'url':url}] * 3)
        parsed = {'paras': [{'text':'source', 'page':1}]}
        prior = [{'q':'describe', 'a':'blue', 'images':images, 'used':[0]}]
        with patch.object(discussion.llm, 'vision_config', return_value={'provider':'agy'}) as vision, patch.object(discussion.llm, 'config') as text, patch('subscription.run', return_value='blue') as run:
            record = discussion.answer(parsed, 'why blue', None, prior, lambda **e:None, threading.Event())
            self.assertEqual(vision.call_count, 1)
            text.assert_not_called()
            self.assertEqual(run.call_args.args[1][-1]['content'][1]['image_url']['url'], url)
            self.assertEqual(record['images'], [])


if __name__ == '__main__':
    unittest.main()
