"""Antigravity subscription tests using isolated settings and synthetic CLI subprocesses."""
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import llm
import server
import subscription


MESSAGE = [{"role": "user", "content": "Reply with pong"}]


class AntigravitySubscriptionTests(unittest.TestCase):
    def test_settings_roundtrip_and_image_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(llm, "_SETTINGS", {}), \
                patch.object(llm, "SETTINGS_PATH", str(Path(tmp) / "settings.json")):
            llm.save_settings({"provider": "agy", "vision_provider": "inherit",
                               "text_codex_model": "gemini-test", "text_reasoning_effort": "max"})
            self.assertEqual(llm.config(), {"provider": "agy", "base": "agy://local", "model": "gemini-test",
                                            "codex_model": "gemini-test", "effort": "max", "key": ""})
            self.assertEqual(llm.vision_config()["provider"], "agy")
            self.assertTrue(llm.settings_info()["effective_vision"]["supports_vision"])
            with patch("subscription.run", return_value="B") as transport:
                self.assertTrue(llm.test_connection("vision")["ok"])
                self.assertEqual(transport.call_args.args[0], "agy")
            llm.save_settings({"vision_provider": "agy", "vision_codex_model": "other"})
            self.assertEqual(llm.vision_config()["codex_model"], "other")
            self.assertEqual(json.loads(Path(llm.SETTINGS_PATH).read_text(encoding="utf-8"))["provider"], "agy")

    def test_json_is_strict_and_subscription_never_falls_back(self):
        with patch.object(llm, "_SETTINGS", {"provider": "agy"}), patch.object(llm, "_open") as api, \
                patch("subscription.run") as transport:
            transport.return_value = '{"answer":"pong"}'
            answer, usage = llm.chat(MESSAGE)
            self.assertEqual(json.loads(answer), {"answer": "pong"})
            self.assertEqual((usage["provider"], usage["billing"]), ("agy", "subscription"))
            for invalid in ("[]", '{"value":NaN}', '{"value":Infinity}', '{"value":1e400}', "{}{}"):
                with self.subTest(invalid=invalid), self.assertRaisesRegex(RuntimeError, "有效 JSON 对象"):
                    transport.return_value = invalid
                    llm.chat(MESSAGE)
            transport.side_effect = RuntimeError("quota")
            with self.assertRaisesRegex(RuntimeError, "quota"):
                llm.chat(MESSAGE)
            api.assert_not_called()

    def test_headless_long_stdin_schema_and_policy(self):
        observed = {}
        process = subscription.process

        @contextmanager
        def synthetic(argv, cwd, **pipes):
            schema_file = Path(argv[argv.index("--json-schema") + 1])
            observed.update(argv=argv, cwd=Path(cwd), schema=json.loads(schema_file.read_text()))
            program = (
                "import json, sys; prompt = sys.stdin.buffer.read().decode('utf-8'); "
                "print(json.dumps(dict(status='SUCCESS', response='raw preview', "
                "structured_output={'length': len(prompt)})))"
            )
            with process([sys.executable, "-c", program], cwd, **pipes) as proc:
                yield proc

        text = [{"role": "user", "content": "长文" * 25000}]
        schema = {"type": "object"}
        with patch.object(subscription, "process", synthetic), patch.object(subscription, "agy_executable", return_value="agy"):
            answer = subscription.run("agy", text, model="gemini-test", effort="max", output_schema=schema)
        self.assertGreater(json.loads(answer)["length"], 50000)
        argv = observed["argv"]
        self.assertNotIn("长文", " ".join(argv))
        self.assertIn("--sandbox", argv)
        self.assertIn("--no-server", argv)
        self.assertIn("--disable-slash-commands", argv)
        self.assertIn("--model=gemini-test", argv)
        self.assertIn("--effort=max", argv)
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertEqual(settings["modelProvider"], "")
        self.assertTrue({"command(*)", "read_file(*)", "write_file(*)", "mcp(*)"} <= set(settings["permissions"]["deny"]))
        self.assertEqual(observed["schema"], schema)
        self.assertFalse(observed["cwd"].exists())

    def test_stream_delivers_response_only(self):
        process = subscription.process
        events = [
            {"event": "step_update", "step_update": {"step_type": "thinking", "text_delta": "internal"}},
            {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "po"}},
            {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "ng"}},
            {"event": "result", "result": {"status": "SUCCESS", "response": "pong"}},
        ]

        def synthetic(argv, cwd, **pipes):
            self.assertIn("stream-json", argv)
            program = "print(" + repr("\n".join(map(json.dumps, events))) + ")"
            return process([sys.executable, "-c", program], cwd, **pipes)

        chunks = []
        with patch.object(subscription, "process", synthetic), patch.object(subscription, "agy_executable", return_value="agy"):
            self.assertEqual(subscription.run("agy", MESSAGE, delta=chunks.append), "pong")
        self.assertEqual(chunks, ["po", "ng"])

    def test_timeout_and_cancellation_terminate_process(self):
        process = subscription.process
        for cancel in (None, threading.Event()):
            with self.subTest(cancel=cancel is not None):
                children = []

                @contextmanager
                def sleeping(argv, cwd, **pipes):
                    with process([sys.executable, "-c", "import time; time.sleep(20)"], cwd, **pipes) as proc:
                        children.append(proc)
                        if cancel:
                            cancel.set()
                        yield proc

                with patch.object(subscription, "process", sleeping), \
                        patch.object(subscription, "agy_executable", return_value="agy"), \
                        self.assertRaisesRegex(RuntimeError, "取消|超时"):
                    subscription.run("agy", MESSAGE, timeout=.6 if cancel is None else 10, cancel=cancel)
                self.assertEqual(len(children), 1)
                self.assertIsNotNone(children[0].poll())

    def test_models_and_image_refusal(self):
        with patch.object(subscription, "agy_executable", return_value="agy"), \
                patch.object(subscription, "command", side_effect=[
                    (0, "1.6.3\n", ""), (0, "model-a\tAlpha\nmodel-b  Beta\nnoise\n", ""),
                ]) as command:
            result = subscription.agy_status(True)
        self.assertEqual((result["version"], result["supports_vision"]), ("1.6.3", True))
        self.assertEqual([(row["id"], row["displayName"]) for row in result["models"]],
                         [("model-a", "Alpha"), ("model-b", "Beta")])
        self.assertEqual(command.call_args.args[0], ["agy", "models"])
        with patch.object(subscription, "process") as launch, self.assertRaises((ValueError, KeyError)):
            subscription.run("agy", [{"role": "user", "content": [{"type": "image_url"}]}])
        launch.assert_not_called()

    def test_vision_native_media_and_no_tool_agent(self):
        observed = {}

        class Client:
            sequence = 0

            def __init__(self, *args, **kwargs):
                self.sequence = 0

            def call(self, method, **params):
                if method == "initialize":
                    self_test.assertFalse(params["clientCapabilities"]["terminal"])
                    return {"agentCapabilities": {"promptCapabilities": {"image": True}}}
                if method == "session/new":
                    self_test.assertEqual(params["mcpServers"], [])
                    agent = Path(params["cwd"]) / ".agents/agents/studyone-vision.md"
                    observed["cwd"] = agent.parents[2]
                    self_test.assertIn("tools: []", agent.read_text())
                    self_test.assertIn("excludeDefaultComponents: true", agent.read_text())
                    return {"sessionId": "test"}
                raise AssertionError(method)

            def send(self, **event):
                if event.get("method") == "session/prompt":
                    observed["prompt"] = event["params"]["prompt"]
                    self.events = iter([
                        {"params": {"update": {"sessionUpdate": "agent_message_chunk",
                                              "content": {"type": "text", "text": "B"}}}},
                        {"id": event["id"], "result": {"stopReason": "end_turn"}},
                    ])

            def receive(self):
                return next(self.events)

        self_test = self
        with patch.object(subscription, "process") as process, patch.object(subscription, "RPC", Client), \
                patch.object(subscription, "agy_executable", return_value="agy"):
            self.assertEqual(subscription.run("agy", subscription.vision_probe()), "B")
        media, = [block for block in observed["prompt"] if block["type"] == "image"]
        self.assertEqual(media["mimeType"], "image/png")
        self.assertNotIn("path", media)
        self.assertIn("--include-default-customizations=false", process.call_args.args[0])
        self.assertFalse(observed["cwd"].exists())

    def test_vision_timeout_cleanup_and_no_fallback(self):
        process = subscription.process
        directories = []
        cancellation = threading.Event()

        @contextmanager
        def sleeping(argv, cwd, **pipes):
            directories.append(Path(cwd))
            with process([sys.executable, "-c", "import time; time.sleep(20)"], cwd, **pipes) as proc:
                if len(directories) == 2:
                    cancellation.set()
                yield proc

        with patch.object(subscription, "process", sleeping), \
                patch.object(subscription, "agy_executable", return_value="agy"), patch.object(llm, "_open") as api:
            with self.assertRaisesRegex(RuntimeError, "超时"):
                subscription.run("agy", subscription.vision_probe(), timeout=.6)
            with self.assertRaisesRegex(RuntimeError, "取消"):
                subscription.run("agy", subscription.vision_probe(), timeout=10, cancel=cancellation)
            api.assert_not_called()
        self.assertTrue(directories)
        self.assertTrue(all(not directory.exists() for directory in directories))

    def test_vision_rejects_tool_requests_without_executing_them(self):
        process = subscription.process
        request = json.dumps({"id": 10, "method": "session/request_permission", "params": {}})

        def permission_attempt(argv, cwd, **pipes):
            return process([sys.executable, "-c", f"print({request!r}, flush=True); import time; time.sleep(20)"],
                           cwd, **pipes)

        with patch.object(subscription, "process", permission_attempt), \
                patch.object(subscription, "agy_executable", return_value="agy"), \
                patch.object(llm, "_open") as api, self.assertRaisesRegex(RuntimeError, "已阻止"):
            subscription.run("agy", subscription.vision_probe(), timeout=5)
        api.assert_not_called()

    def test_status_route_selects_provider_and_requires_local_origin(self):
        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as httpd, \
                patch.object(server, "HOST", "127.0.0.1"), patch.object(server, "DEMO", False), \
                patch.object(subscription, "agy_status", return_value={"provider": "agy"}) as agy, \
                patch.object(subscription, "status", return_value={"chatgpt": True}) as codex:
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
            path = "/api/settings/subscription/status"
            try:
                conn.request("GET", path + "?provider=agy&refresh_models=1", headers={"Origin": "https://example.com"})
                blocked = conn.getresponse()
                self.assertEqual(blocked.status, 403)
                blocked.read()
                agy.assert_not_called()
                conn.request("GET", path + "?provider=agy&refresh_models=1")
                self.assertEqual(json.load(conn.getresponse()), {"provider": "agy"})
                agy.assert_called_once_with(True)
                conn.request("GET", path)
                self.assertEqual(json.load(conn.getresponse()), {"chatgpt": True})
                codex.assert_called_once_with(False)
            finally:
                conn.close()
                httpd.shutdown()
                thread.join()
