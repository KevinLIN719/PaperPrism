import json
import threading
import unittest
import tempfile
from unittest.mock import patch
from urllib.request import Request, build_opener, ProxyHandler

import llm
import server
import study
from tools.tutor_test_support import tutor_fixture


class StudyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        tutor_patch = patch.object(study, "ROOT", tutor_fixture(directory.name))
        tutor_patch.start()
        self.addCleanup(tutor_patch.stop)

    def test_no_api_fallback(self):
        with patch.object(llm, "_SETTINGS", {"provider":"cli","key":"unused"}), \
             patch("subscription.run", side_effect=RuntimeError("quota")), \
             patch("llm._open") as api:
            self.assertTrue(llm.has_key())
            with self.assertRaisesRegex(RuntimeError, "quota"):
                llm.chat([])
            api.assert_not_called()
            self.assertEqual(llm.settings_info()["provider"],"cli")

    def test_course_and_stream(self):
        with server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler) as srv, \
             patch.object(llm,"_SETTINGS",{"provider":"app"}), \
             patch.object(server,"HOST","127.0.0.1"),patch.object(server,"DEMO",False):
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                url=f"http://127.0.0.1:{srv.server_port}/api/study"
                http=build_opener(ProxyHandler({}))
                with http.open(url) as r:
                    info=json.load(r)
                self.assertIn("D1/main",info["courses"])
                self.assertEqual(len(info["sources"]),3)
                def reply(mode,messages,timeout,delta):
                    delta("A")
                    return "AB"
                body=json.dumps(dict(course="D1/main",provider="codex-app",history=["test"])).encode()
                with patch("subscription.run",reply),http.open(Request(url,body,{"X-Study":"1"})) as r:
                    self.assertEqual([json.loads(line) for line in r],[{"delta":"A"},{"answer":"AB"}])
            finally:
                srv.shutdown()

    def test_changed_model(self):
        with self.assertRaises(ValueError):
            study.coach(dict(course="D1/main",provider="different",history=["test"]),None)
