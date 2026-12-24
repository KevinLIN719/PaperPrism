"""Offline v2 uses the production discussion generator, never private store."""
import json
from pathlib import Path
import tempfile
import unittest
import threading
from urllib.request import urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch

import server
from tools import build_browser_demo as builder


class DemoV2Tests(unittest.TestCase):
    def test_three_turn_generation_uses_prior_and_image_and_atomic_cache(self):
        seed = {'id':'public', 'title':'Public sample', 'question':'first', 'idx':0, 'parse':{'paras':[]}}
        calls = []
        def answer(parsed, question, idx, prior, emit, cancel, images):
            calls.append((question, len(prior), images))
            return {'id':'q'+str(len(calls)), 'q':question, 'a':'generated', 'images':images}
        with tempfile.TemporaryDirectory() as directory, patch.object(builder, 'GENERATED', Path(directory)), patch.object(builder, 'image_for', return_value=[{'url':'public-image'}]), patch.object(builder.discussion, 'answer', side_effect=answer):
            builder.generate(seed)
            data = json.loads((Path(directory)/'public.json').read_text(encoding='utf-8'))
            self.assertEqual(data['version'], 2)
            self.assertEqual([row[1] for row in calls], [0,1,2])
            self.assertEqual(calls[2][2], [{'url':'public-image'}])
            self.assertEqual(len(data['session']['messages']),3)
            original = (Path(directory)/'public.json').read_bytes()
            with patch.object(builder.discussion, 'answer', side_effect=RuntimeError('failed')):
                with self.assertRaises(RuntimeError):
                    builder.generate(seed)
            self.assertEqual((Path(directory)/'public.json').read_bytes(), original)

    def test_old_generation_routes_are_gone_before_parsing(self):
        handler = Mock()
        handler.send_json.side_effect=lambda body,status=200:(body,status)
        with patch.object(server,'paper_sha') as parse:
            for route in ('/api/ask','/api/figure'):
                self.assertEqual(server.Handler.dispatch_post(handler,route,{'question':'old'})[1],404)
            parse.assert_not_called()

    def test_old_library_http_is_gone_but_library_function_remains(self):
        http = ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        worker = threading.Thread(target=http.serve_forever,daemon=True)
        worker.start()
        try:
            with patch.object(server.store,'library') as library:
                with self.assertRaises(HTTPError) as error:
                    urlopen(f'http://127.0.0.1:{http.server_port}/api/library')
                self.assertEqual(error.exception.code,404)
                library.assert_not_called()
        finally:
            http.shutdown(); http.server_close(); worker.join(timeout=2)

    def test_public_image_region_rejects_invalid_pages_and_bounds(self):
        with patch.object(builder.m1_parse.pymupdf,'open') as opened:
            doc=opened.return_value.__enter__.return_value
            doc.__len__.return_value=1
            for region in ({'page':2,'bounds':[0,0,1,1]}, {'page':1,'bounds':[.8,0,.2,1]}):
                with self.assertRaises(ValueError):
                    builder.image_for({'file':'public.pdf','image_region':region})


if __name__ == '__main__':
    unittest.main()
