from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

import llm
import server
import store
import study
import subscription
import workspace_store as ws
from workspace_tasks import QueueFull, TaskPool
from tools.tutor_test_support import tutor_fixture


class StudyOneTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve()
        fixture = tutor_fixture(self.root / "tutor-fixture")
        tutor_patch = patch.object(study, "ROOT", fixture)
        tutor_patch.start()
        self.addCleanup(tutor_patch.stop)
        (self.root / "papers").mkdir()
        (self.root / "store").mkdir()
        self.original = self.root / "papers" / "old.pdf"
        with server.m1_parse.pymupdf.open() as document:
            document.new_page().insert_text((50, 50), "StudyOne Test")
            document.save(self.original)
        self.sha = store.sha_of(self.original)
        self.old_record = self.root / "store" / (self.sha[:12] + ".json")
        ws.atomic_json(self.old_record, {"sha": self.sha, "notes": [{"id": "legacy", "text": "old"}]})
        self.legacy_bytes = self.old_record.read_bytes()
        self.literature = ws.WorkspaceContext("literature", self.root)
        self.books = ws.WorkspaceContext("books", self.root)

    def copy(self, context):
        item, full, record = ws.legacy_item(self.root, "papers/old.pdf")
        with full.open("rb") as source:
            return context.publish(item["name"], source, record, item["sha"])

    def test_concurrent_copy_retry_generation_and_read_only(self):
        from concurrent.futures import ThreadPoolExecutor
        with patch.object(ws, "atomic_json", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.copy(self.literature)
        self.assertEqual(self.literature.documents(), [])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.copy, [self.literature, self.literature]))
        self.assertEqual(sum(not result["already_exists"] for result in results), 1)
        self.copy(self.books)
        token = ws.ACTIVE.set(self.literature)
        generations = ws.DOCUMENTS.set({self.sha: 1})
        try:
            rec = store.load(self.sha)
            rec["notes"].append({"id": "new", "text": "new"})
            store.save(self.sha, rec)
            self.assertTrue(self.copy(self.literature)["already_exists"])
            self.assertEqual(len(store.load(self.sha)["notes"]), 2)
            item, full = self.literature.resolve(self.sha)
            self.literature.delete(item, full, False)
            self.assertEqual(self.copy(self.literature)["generation"], 2)
            with self.assertRaisesRegex(ValueError, "代次"):
                store.save(self.sha, rec)
        finally:
            ws.DOCUMENTS.reset(generations)
            ws.ACTIVE.reset(token)
        self.assertEqual(json.loads(self.books.record(self.sha).read_text(encoding="utf-8"))["notes"],
                         [{"id": "legacy", "text": "old"}])
        self.assertEqual(self.old_record.read_bytes(), self.legacy_bytes)
        self.assertEqual(store.sha_of(self.original), self.sha)

    def test_routes_only_serve_owned_documents(self):
        self.copy(self.literature)
        with self.http() as (client, url):
            rows = self.get(client, url + "/api/papers")["papers"]
            self.assertEqual(rows[0]["doc_id"], self.sha)
            self.assertEqual(self.get(client, url + "/api/workspaces/books/documents")["documents"], [])
            self.assertEqual(self.post(client, url + "/api/open", {"path": rows[0]["path"]})["sha"], self.sha)
            with self.assertRaises(HTTPError) as error:
                self.post(client, url + "/api/workspaces/books/open", {"path": rows[0]["path"]})
            self.assertEqual(error.exception.code, 400)
            with self.assertRaises(HTTPError):
                self.post(client, url + "/api/open", {"path": "papers/old.pdf"})
            with self.assertRaises(HTTPError):
                self.post(client, url + "/api/workspaces/books/open", {"workspace": "literature"})
            self.assertEqual(self.get(client, url + "/api/legacy/library")["items"][0]["sha"], self.sha)
            self.post(client, url + "/api/workspaces/books/import-legacy", {"legacy_path": "papers/old.pdf"})
            self.post(client, url + "/api/workspaces/books/store",
                      {"doc_id": self.sha, "book_progress": {"completed": ["chapter-one"]}})
            books = self.get(client, url + "/api/workspaces/books/documents")["documents"]
            self.assertEqual(books[0]["book_progress"], {"completed": ["chapter-one"]})
            self.assertIsNone(self.get(client, url + "/api/papers")["papers"][0]["book_progress"])
            with client.open(url + "/api/workspaces/literature/pdf/" + self.sha) as response:
                self.assertEqual(response.read(), self.original.read_bytes())

    def test_http_tutor_and_background_document(self):
        self.copy(self.literature)
        with self.http() as (client, url):
            catalog = self.get(client, url + "/api/workspaces/code/courses")
            self.assertIn("D1/main", catalog["courses"])
            row = self.post(client, url + "/api/workspaces/code/sessions",
                            {"course_id": "D1/main", "topic_id": "http"})
            base = url + "/api/workspaces/code/sessions/" + row["session_id"]
            response = '{"answer":"反馈","next_question":"下一问","help_menu":["看源码"]}'
            with patch.object(llm, "chat", return_value=(response, {})):
                task = self.post(client, base + "/chat",
                                 {"message": "我的练习", "config_revision": catalog["config_revision"]})
                detail = self.finish_task(client, url, task)
            self.assertEqual(detail["result"]["session"]["next_question"], "下一问")
            self.assertEqual(detail["deltas"], ["反馈"])
            job = self.post(client, url + "/api/workspaces/literature/parse",
                            {"doc_id": self.sha, "async": True})
            detail = self.finish_task(client, url, job)
            self.assertEqual(detail["result"]["pages"], 1)
            with client.open(base + "/export-markdown") as exported:
                self.assertIn("下一问", exported.read().decode("utf-8"))

    def finish_task(self, client, url, job):
        path = url + "/api/tasks/" + job["task_id"]
        for _ in range(200):
            detail = self.get(client, path)
            if detail["status"] not in ("queued", "running"):
                self.assertEqual(detail["status"], "completed", detail)
                return detail
            time.sleep(.01)
        self.fail("background task did not terminate")

    def test_settings_guard_and_no_fallback(self):
        with self.http(settings={"vision_provider": "app"}) as (client, url):
            with self.assertRaises(HTTPError) as error:
                self.post(client, url + "/api/settings", {"provider": "api"}, {"Origin": "http://other"})
            self.assertEqual(error.exception.code, 403)
            with patch("subscription.run") as transport:
                with self.assertRaises(HTTPError) as error:
                    self.post(client, url + "/api/settings/test", {"channel": "vision"},
                              {"Origin": "http://other"})
                self.assertEqual(error.exception.code, 403)
                with patch.object(server, "HOST", "0.0.0.0"):
                    with self.assertRaises(HTTPError) as remote:
                        self.post(client, url + "/api/settings/test", {"channel": "vision"})
                    self.assertEqual(remote.exception.code, 403)
                with patch.object(server, "DEMO", True):
                    with self.assertRaises(HTTPError) as demo:
                        self.post(client, url + "/api/settings/test", {"channel": "vision"})
                    self.assertEqual(demo.exception.code, 403)
                transport.assert_not_called()
            with patch("subscription.run", return_value="invalid"), patch.object(llm, "_open") as api:
                with self.assertRaisesRegex(RuntimeError, "JSON"):
                    llm.chat([], cfg=llm.vision_config())
                api.assert_not_called()
            self.post(client, url + "/api/settings", {"zhihu_access_secret": "fixture-secret"})
            response = self.post(client, url + "/api/settings", {"zhihu_access_secret": ""})
            self.assertNotEqual(response["zhihu_secret_source"], "settings")
            self.assertNotIn("zhihu_access_secret", json.loads(
                (self.root / "settings.json").read_text(encoding="utf-8")))
            # Clearing vision_key falls back to main text key on the same base URL.
            self.post(client, url + "/api/settings", {
                "provider": "api", "vision_provider": "api",
                "base": "https://api.deepseek.com/v1", "key": "sk-main-test-1234",
                "vision_base": "https://api.deepseek.com/v1", "vision_key": "sk-vis-test-5678",
                "vision_model": "deepseek-flash",
            })
            after_clear = self.post(client, url + "/api/settings", {"vision_key": ""})
            self.assertTrue(after_clear["vision_key_set"])
            self.assertTrue(after_clear["effective_vision"]["ready"])
            # Corrupt manifest does not crash documents() listing.
            bad_doc = self.root / "store" / "workspaces" / "literature" / "documents" / ("f" * 64 + ".json")
            bad_doc.parent.mkdir(parents=True, exist_ok=True)
            bad_doc.write_text("{corrupt", encoding="utf-8")
            self.assertIsInstance(self.literature.documents(), list)

    def test_task_capacity_cancellation_and_restart(self):
        root = self.root / "store" / "workspaces"
        pool = TaskPool(root, queued=1, capacity=1)
        began, release = threading.Event(), threading.Event()
        def hold(task):
            began.set()
            release.wait(5)
            task.check()
            return "first"
        first = pool.submit("literature", "hold", hold)
        self.assertTrue(began.wait(3))
        waiting = pool.submit("literature", "waiting", lambda task: "not called")
        other = pool.submit("books", "other", lambda task: "second")
        with self.assertRaises(QueueFull):
            pool.submit("literature", "full", lambda task: None)
        self.assertEqual(pool.cancel(waiting.task_id)["status"], "cancelled")
        self.assertEqual(pool.detail(first.task_id, 0)["status"], "running")
        pool.cancel(first.task_id)
        release.set()
        for _ in range(200):
            if pool.detail(other.task_id, 0)["status"] == "completed":
                break
            time.sleep(.01)
        self.assertEqual(pool.detail(first.task_id, 0)["status"], "cancelled")
        self.assertEqual(pool.detail(other.task_id, 0)["result"], "second")
        path = root / "books" / "tasks" / (other.task_id + ".json")
        with pool.lock:
            row = json.loads(path.read_text(encoding="utf-8"))
            ws.atomic_json(path, {**row, "status": "running"})
        self.assertEqual(TaskPool(root).detail(other.task_id, 0)["status"], "interrupted")

    def test_tutor_sessions_and_originals(self):
        from hashlib import sha256
        context = ws.WorkspaceContext("code", self.root)
        course = study._course_path("D1/main")
        before = sha256(course.read_bytes()).digest()
        first = study.save_session(context, {"course_id": "D1/main", "topic_id": "one"})
        second = study.save_session(context, {"course_id": "D1/main", "topic_id": "two"})
        row = study.import_browser(context, first["session_id"], {"history": ["answer", "reply"]})
        self.assertEqual(len(row["turns"]), 2)
        self.assertEqual(study.session(context, second["session_id"])["turns"], [])
        with self.assertRaises(study.SessionConflict):
            study.save_session(context, {"session_id": first["session_id"], "revision": 1})
        with self.assertRaises(ValueError):
            study.source_excerpt("D1/main", "../.env:1")
        self.assertIn("复测与历史", study.export_markdown(row))
        self.assertEqual(sha256(course.read_bytes()).digest(), before)

    def test_multimodal_attachment_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            inputs, prompt, images = subscription.prepare(subscription.vision_probe(), tmp, True)
            self.assertEqual(inputs[-1]["type"], "localImage")
            self.assertEqual(inputs[-1]["path"], str(images[0]))
            self.assertIn("[图片 1]", prompt)
            self.assertTrue(images[0].exists())
        with self.assertRaisesRegex(RuntimeError, "超时"):
            subscription.run("app", [], timeout=0)
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaisesRegex(RuntimeError, "取消"):
            subscription.run("app", [], cancel=cancelled)

    def test_supported_image_formats_and_pixel_budget(self):
        import base64
        from io import BytesIO
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            for fmt in ("PNG", "JPEG", "WEBP"):
                buf = BytesIO()
                Image.new("RGB", (4, 4), "blue").save(buf, format=fmt)
                url = "data:image/" + fmt.lower() + ";base64," + base64.b64encode(buf.getvalue()).decode()
                _, _, images = subscription.prepare([{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": url}}]}], tmp, False)
                self.assertTrue(images[0].is_file())
            buf = BytesIO()
            Image.new("1", (8193, 4)).save(buf, format="PNG")
            url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
            with self.assertRaisesRegex(ValueError, "像素"):
                subscription.prepare([{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": url}}]}], tmp, False)

    def test_app_server_interrupt_matches_turn(self):
        from collections import deque
        cancel = threading.Event()

        class Stub:
            deadline = time.monotonic() + 10
            sequence = 4
            cancelled = cancel
            pending = deque()
            sent = []
            def initialize(self):
                return None
            def call(self, method, **params):
                if method == "account/read":
                    return {"account": {"type": "chatgpt"}}
                if method == "thread/start":
                    return {"thread": {"id": "current-thread"}}
                return {"turn": {"id": "current-turn"}}
            def receive(self, *, cancellation=True):
                if cancellation:
                    self.cancelled.set()
                    raise RuntimeError("任务已取消")
                return {"method": "turn/completed", "params": {
                    "threadId": "current-thread", "turn": {"id": "current-turn", "status": "interrupted"}}}
            def send(self, **data):
                self.sent.append(data)

        client = Stub()
        client.cancel = cancel
        with self.assertRaisesRegex(RuntimeError, "取消"):
            subscription.rpc(client, str(self.root), [], None, "", "", None)
        self.assertEqual(client.sent[0]["method"], "turn/interrupt")
        self.assertEqual(client.sent[0]["params"],
                         {"threadId": "current-thread", "turnId": "current-turn"})

    @staticmethod
    def get(client, url):
        with client.open(url, timeout=5) as response:
            return json.load(response)

    @staticmethod
    def post(client, url, data, headers=None):
        req = Request(url, json.dumps(data).encode(), {"Content-Type": "application/json", **(headers or {})})
        with client.open(req, timeout=5) as response:
            return json.load(response)

    @contextmanager
    def http(self, settings=None):
        with (patch.object(server, "ROOT", str(self.root)), patch.object(server, "HOST", "127.0.0.1"),
              patch.object(server, "DEMO", False), patch.object(llm, "_SETTINGS", settings or {}),
              patch.object(llm, "SETTINGS_PATH", str(self.root / "settings.json")),
              server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http):
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                yield build_opener(ProxyHandler({})), f"http://127.0.0.1:{http.server_port}"
            finally:
                http.shutdown()

