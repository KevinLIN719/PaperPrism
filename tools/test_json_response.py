"""A cancelled page request must not trigger a second HTTP response."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class JsonResponse(unittest.TestCase):
    def test_disconnect_during_response(self):
        for error in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            for phase in ("headers", "body"):
                with self.subTest(error=error, phase=phase):
                    handler = Mock(close_connection=False)
                    target = handler.end_headers if phase == "headers" else handler.wfile.write
                    target.side_effect = error()
                    server.Handler.send_json(handler, {"items": []})
                    self.assertTrue(handler.close_connection)
                    handler.send_response.assert_called_once_with(200)
                    self.assertEqual(handler.wfile.write.call_count, int(phase == "body"))

    def test_other_errors_propagate(self):
        handler = Mock(close_connection=False)
        with self.assertRaises(TypeError):
            server.Handler.send_json(handler, object())
        handler.send_response.assert_not_called()
        handler.wfile.write.side_effect = OSError("unexpected")
        with self.assertRaisesRegex(OSError, "unexpected"):
            server.Handler.send_json(handler, {})

    def test_utf8_response(self):
        handler = Mock(close_connection=False)
        server.Handler.send_json(handler, {"label": "表"}, 201)
        body = '{"label": "表"}'.encode()
        handler.send_response.assert_called_once_with(201)
        handler.send_header.assert_any_call("Content-Length", str(len(body)))
        handler.wfile.write.assert_called_once_with(body)
        self.assertFalse(handler.close_connection)
