"""Isolated acceptance tests for the M1a course backend."""
import http.client
import io
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import server
import pymupdf
import course_ingest as ingest
import course_tracks as media
import llm
import study
from workspace_store import WorkspaceContext, atomic_json


def atom(kind, content):
    return struct.pack(">I4s", 8 + len(content), kind) + content


def mp4(duration=30):
    header = atom(b"mvhd", bytes(12) + struct.pack(">II", 1000, 1000 * duration))
    description = atom(b"stsd", bytes(4) + struct.pack(">I", 1) + atom(b"avc1", bytes(8)))
    track = atom(b"trak", atom(b"mdia", atom(b"minf", atom(b"stbl", description))))
    return atom(b"ftyp", b"isom") + atom(b"moov", header + track) + atom(b"mdat", bytes(100))


def generate(messages, **kwargs):
    data = json.loads(messages[-1]["content"])
    if isinstance(data, dict):
        return json.dumps({"steps": [{
            "step_id": step["id"],
            "exercises": [{"exercise_id": f"q{step['id']}", "kind": "trace",
                           "prompt": "Which value is removed?", "options": [], "hints": ["Look at the top"],
                           "reference_answer": "LAST_IN", "explanation": "The top element is removed."}],
        } for step in data["node"]["steps"]]}), {}
    refs = [row["evidence_id"] for row in data if "evidence_id" in row]
    if refs:
        return json.dumps({"knowledge_units": [{"title": "Stack", "text": "Push then pop",
                                                "source": "slide_text", "evidence_ids": refs}],
                           "verify_points": [{"text": "Check the board", "evidence_ids": refs}]}), {}
    steps = [{
        "id": str(i), "title": f"Stack step {i}", "goal": "Explain the stack", "unit_ids": [0],
    } for i in range(3)]
    return json.dumps({"nodes": [{"node_id": "N1", "title": "Stack", "summary": "Stack behavior",
                                  "unit_ids": [0], "steps": steps}], "edges": []}), {}


class Phase2A(unittest.TestCase):
    def wait_for_ingest(self, manager):
        with manager.changed:
            self.assertTrue(manager.changed.wait_for(lambda: not manager.jobs, timeout=15),
                            "Course ingest did not finish")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.source = self.base / "class"
        self.source.mkdir()
        self.context = WorkspaceContext("code", self.base / "studyone")
        self.settings = patch.object(llm, "_SETTINGS", {"authorized_course_roots": [str(self.source)]})
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.create("track-a")
        self.track = media.CourseTrack(self.context, "track-a")
        self.config = {"revision": "test", "text": {"provider": "cli"}}

    def create(self, tid):
        return media.CourseTrack.create(self.context, {"track_id": tid, "title": tid})

    def video(self):
        path = self.source / "lecture.mp4"
        path.write_bytes(mp4())
        return path

    def pdf(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 100), "Stack behavior and the last in first out rule.")
            content = doc.tobytes()
        return self.track.upload("pdf", "Topic01.pdf", io.BytesIO(content), len(content))

    def doc(self, name, text):
        content = text.encode()
        return self.track.upload("transcript", name, io.BytesIO(content), len(content))

    def import_course(self, manager, *, mode="slides_only", extra=None, side_effect=generate):
        pdf = self.pdf()
        data = {"lec_id": "lecture-a", "title": "Stack", "mode": mode, "pdf_asset_id": pdf["asset_id"]}
        with patch.object(llm, "chat", side_effect=side_effect):
            manager.submit(self.track, {**data, **(extra or {})}, self.config)
            self.wait_for_ingest(manager)
        return manager.status(self.track, "lecture-a")

    def test_roots_and_asset_identity(self):
        for bad in ("\\\\server\\share", "\\\\?\\D:\\temp", str(self.source) + ":stream",
                    str(self.context.state), str(self.base)):
            with self.subTest(bad=bad), self.assertRaises(media.CourseError):
                media.validate_roots([bad], self.context.root)
        self.assertEqual(media.validate_roots([str(self.source)], self.context.root), [str(self.source)])
        video = self.video()
        link = self.track.link({"kind": "video", "path": str(video)})
        self.assertNotIn("source_path", link)
        self.assertEqual(link["duration_s"], 30)
        self.assertEqual(link["video_codec"], "avc1")
        self.assertEqual(link, self.track.link({"kind": "video", "path": str(video)}))
        aid = link["asset_id"]
        self.create("track-b")
        with self.assertRaises(media.CourseError) as raised:
            media.CourseTrack(self.context, "track-b").asset(aid)
        self.assertEqual(raised.exception.status, 404)
        hard = video.with_name("hard.mp4")
        os.link(video, hard)
        with self.assertRaises(media.CourseError) as raised:
            self.track.link({"kind": "video", "path": str(hard)})
        self.assertEqual(raised.exception.code, "hardlink_rejected")
        with self.assertRaises(media.CourseError) as raised:
            with self.track.resolve_track_asset(aid):
                self.fail("Hard-linked video resolved")
        self.assertEqual(raised.exception.code, "asset_identity_changed")
        hard.unlink()
        with self.track.resolve_track_asset(aid) as (_, file):
            self.assertEqual(file.read(), mp4())
        video.write_bytes(mp4(60))
        with self.assertRaises(media.CourseError) as raised:
            with self.track.resolve_track_asset(aid):
                self.fail("Changed video resolved")
        self.assertEqual(raised.exception.code, "asset_changed")
        with patch.object(llm, "_SETTINGS", {"authorized_course_roots": []}):
            with self.assertRaises(media.CourseError) as raised:
                with self.track.resolve_track_asset(aid):
                    self.fail("Revoked video resolved")
        self.assertEqual(raised.exception.code, "asset_root_revoked")
        self.assertTrue(self.track.delete_asset(aid)["deleted"])
        self.assertEqual(video.read_bytes(), mp4(60))

    def test_link_snapshot_survives_revocation_and_missing_video(self):
        txt = self.source / "text.md"
        txt.write_text("snapshot", encoding="utf-8")
        asset = self.track.link({"kind": "transcript", "path": str(txt)})
        video = self.video()
        link = self.track.link({"kind": "video", "path": str(video)})
        video.unlink()
        with self.assertRaises(media.CourseError) as raised:
            with self.track.resolve_track_asset(link["asset_id"]):
                self.fail("Missing video resolved")
        self.assertEqual(raised.exception.code, "asset_missing")
        with patch.object(llm, "_SETTINGS", {}):
            with self.track.resolve_track_asset(asset["asset_id"]) as (_, file):
                self.assertEqual(file.read(), b"snapshot")

    def test_upload_cleanup_quota_and_concurrent_publication(self):
        with self.assertRaises(media.CourseError):
            self.track.upload("transcript", "short.md", io.BytesIO(b"short"), 100)
        self.assertEqual(list(self.track.uploads.iterdir()), [])
        with patch.object(media, "QUOTA", 5):
            with self.assertRaises(media.CourseError) as raised:
                self.doc("too-long.md", "too long")
            self.assertEqual(raised.exception.code, "track_quota")
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(lambda i: self.doc(f"{i}.md", f"text {i}"), range(8)))
        self.assertEqual(set(self.track.assets()), {row["asset_id"] for row in rows})
        with self.assertRaises(UnicodeError):
            self.track.upload("transcript", "bad.md", io.BytesIO(b"\xff"), 1)

    def test_http_range_head_guards_and_raw_upload(self):
        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as srv, \
                patch.object(server, "ROOT", str(self.context.root)), \
                patch.object(server, "HOST", "127.0.0.1"), patch.object(server, "DEMO", False):
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                prefix = "/api/workspaces/code/tracks/track-a/assets"

                def request(path, method="GET", headers=None, body=None):
                    conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
                    try:
                        conn.request(method, path, body, headers or {})
                        response = conn.getresponse()
                        return response.status, dict(response.getheaders()), response.read()
                    finally:
                        conn.close()

                raw = mp4()
                headers = {"X-Asset-Kind": "video", "X-Filename": "lesson.mp4"}
                code, _, body = request(prefix + "/upload", "POST", headers, raw)
                self.assertEqual(code, 201, body)
                path = prefix + "/" + json.loads(body)["asset_id"] + "/stream"
                self.assertEqual(request(path)[2], raw)
                for spec, expected in (("bytes=1-4", raw[1:5]), ("bytes=9-", raw[9:]), ("bytes=-6", raw[-6:])):
                    status, response_headers, body = request(path, headers={"Range": spec})
                    self.assertEqual((status, body), (206, expected))
                    head = request(path, "HEAD", {"Range": spec})
                    self.assertEqual((head[0], head[1]["Content-Range"], head[2]),
                                     (status, response_headers["Content-Range"], b""))
                self.assertEqual(request(path, headers={"Range": "bytes=9000-"})[1]["Content-Range"],
                                 f"bytes */{len(raw)}")
                for invalid in ("bytes=0-1,3-4", "bytes=lol"):
                    self.assertEqual(request(path, headers={"Range": invalid})[0], 200)
                for bad in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                            {"Host": "example.com"}, {"Origin": "https://example.com"}):
                    self.assertEqual(request(path, headers=bad)[0], 403)
                with patch.object(server, "HOST", "0.0.0.0"):
                    self.assertEqual(request(path)[0], 403)
                code, _, _ = request(prefix + "/upload", "POST", {**headers, "Transfer-Encoding": "chunked"}, raw)
                self.assertEqual(code, 400)
                with patch.object(server, "_COURSE_UPLOAD_SLOTS", threading.BoundedSemaphore(1)) as limiter:
                    limiter.acquire()
                    self.assertEqual(request(prefix + "/upload", "POST", headers, raw)[0], 429)
                with patch.object(server, "_COURSE_STREAM_SLOTS", threading.BoundedSemaphore(1)) as limiter:
                    limiter.acquire()
                    self.assertEqual(request(path)[0], 429)
                pdf = self.pdf()
                page = prefix + "/" + pdf["asset_id"] + "/page/1"
                self.assertTrue(request(page)[2].startswith(b"\x89PNG"))
                self.assertEqual(request(page, "HEAD")[2], b"")
                self.assertIn(b"Stack", request(page + "?format=text")[2])
                lecture_root = "/api/workspaces/code/tracks/track-a/lectures"
                tutor_root = "/api/workspaces/code"

                def post(path, payload):
                    code, _, body = request(path, "POST", {"Content-Type": "application/json"},
                                            json.dumps(payload).encode())
                    return code, json.loads(body)

                with patch.object(llm, "chat", side_effect=generate):
                    code, job = post(lecture_root + "/ingest", {
                        "title": "Stack", "mode": "slides_only", "pdf_asset_id": pdf["asset_id"],
                    })
                    self.assertEqual(code, 202, job)
                    self.wait_for_ingest(server.course_ingest_manager(self.context))
                lecture = lecture_root + "/" + job["lec_id"]
                draft = json.loads(request(lecture + "/framework?draft")[2])
                code, published = post(lecture + "/confirm-framework", {
                    "expected_draft_version": draft["draft_version"],
                })
                self.assertEqual(code, 200, published)
                catalog = json.loads(request(tutor_root + "/courses?track=track-a")[2])
                code, session = post(tutor_root + "/sessions", {"course_id": next(iter(catalog["courses"]))})
                self.assertEqual(code, 200, session)
                self.assertFalse(session["exercises"][0]["answer_revealed"])
                sid = session["session_id"]
                code, task = post(tutor_root + f"/sessions/{sid}/start?track=track-a", {})
                self.assertEqual(code, 202, task)
                path = f"/api/tasks/{task['task_id']}?workspace=code"
                self.assertEqual(request(path)[0], 404)
                self.assertEqual(request(path + "&track=track-b")[0], 404)
                for _ in range(50):
                    detail = json.loads(request(path + "&track=track-a")[2])
                    if detail["status"] not in ("queued", "running"):
                        break
                    time.sleep(.02)
                self.assertEqual(detail["status"], "completed", detail)
                self.assertTrue(detail["result"]["cited_evidence"])
            finally:
                srv.shutdown()
                thread.join()

    def test_pairing_and_provenance(self):
        transcript = self.doc("lecture.md", """# 课堂逐字稿

原始 PDF 文件名：Topic01.pdf
材料时间范围：00:00:00–00:01:00
## 00:00:00–00:00:15 · 推测对应 PDF 第 1 页
[00:00:03] first point <!-- segment_id=000:001 -->
## 00:00:16–00:01:00 · 人工指定 PDF 第 1 页
[00:00:21] second point <!-- segment_id=000:002 -->
""")
        video = self.track.link({"kind": "video", "path": str(self.video())})
        manager = ingest.CourseIngestManager(self.context)
        status = self.import_course(manager, mode="transcript_slides", extra={
            "transcript_asset_id": transcript["asset_id"], "video_asset_id": video["asset_id"]})
        self.assertEqual(status["status"], "draft_ready", status)
        self.assertEqual(status["pairing_status"], "duration_mismatch")
        draft = ingest.framework(self.track, "lecture-a", draft=True)
        self.assertEqual(draft["pass_b_status"], "deferred_to_m1b")
        self.assertEqual({item["confidence"] for item in draft["evidence"].values()}, {"inferred", "manual", "verified"})
        self.assertIsNone(draft["nodes"][0]["video_span"])

    def test_release_interruption_session_evidence_and_disclosure(self):
        manager = ingest.CourseIngestManager(self.context)
        status = self.import_course(manager)
        self.assertEqual(status["status"], "draft_ready", status)
        draft = ingest.framework(self.track, "lecture-a", draft=True)
        version = {"expected_draft_version": draft["draft_version"]}
        node = draft["nodes"][0]["node_id"]
        with self.assertRaises(media.CourseError):
            ingest.confirm_framework(self.track, "lecture-a", {**version, "edges": [[node, node]]})
        real_write = atomic_json

        def crash_before(path, value):
            if path.name == "release.json":
                raise OSError("Injected publication interruption")
            real_write(path, value)

        with patch.object(ingest, "atomic_json", side_effect=crash_before), self.assertRaises(OSError):
            ingest.confirm_framework(self.track, "lecture-a", version)
        self.assertFalse((self.track.state / "release.json").exists())
        published = ingest.confirm_framework(self.track, "lecture-a", version)
        self.assertTrue(ingest.confirm_framework(self.track, "lecture-a", version)["already_published"])
        course_id = f"track/track-a/{node}"
        prior = study.save_session(self.track, {"course_id": course_id})
        self.assertEqual(prior["release_id"], published["release_id"])
        self.assertNotIn("reference_answer", study.public_session(prior)["exercises"][0])
        opened = study.start_lesson_session(self.track, prior, server.workspace_tasks.Task("code", "test"))
        self.assertTrue(opened["cited_evidence"])
        live = study.session(self.track, prior["session_id"])
        with patch.object(llm, "chat", return_value=(json.dumps({
            "answer": "Feedback", "next_question": "Next", "help_menu": [], "verdict": "correct",
            "step_advance": True, "cited_evidence_ids": ["fake", *live["allowed_evidence_ids"]],
        }), {})) as model:
            response = study.coach_session(self.track, live, "The last item", None,
                                            server.workspace_tasks.Task("code", "test"), exercise_id="q0")
        self.assertEqual(response["session"]["current_step_index"], 1)
        self.assertEqual(response["session"]["exercises"][0]["reference_answer"], "LAST_IN")
        self.assertNotIn("reference_answer", response["session"]["exercises"][1])
        self.assertTrue(all(row["evidence_id"] != "fake" for row in response["cited_evidence"]))
        self.assertIn("不可信", model.call_args.args[0][0]["content"])
        seen = study.reveal_course_answer(self.track, prior["session_id"], {"exercise_id": "q1"})
        self.assertIn("1", seen["session"]["step_help_used"])
        self.assertEqual(study.load_progress(self.track)["nodes"][node]["independent_correct"], 1)
        self.create("track-b")
        other = media.CourseTrack(self.context, "track-b")
        self.assertEqual(study.sessions(other), [])
        self.assertEqual(study.load_progress(other)["nodes"], {})
        new_draft = {**draft, "draft_version": uuid4().hex}
        base = self.track.lecture("lecture-a")
        atomic_json(base / "drafts" / new_draft["draft_version"] / "framework.json", new_draft)
        manifest_path = base / "manifest.json"
        atomic_json(manifest_path, {**media.read_json(manifest_path), "draft_version": new_draft["draft_version"]})
        with self.track.release() as (pinned, _, _):
            new = ingest.confirm_framework(self.track, "lecture-a", {
                "expected_draft_version": new_draft["draft_version"]})
            self.assertNotEqual(pinned["release_id"], new["release_id"])
            self.assertTrue((self.track.state / "releases" / pinned["release_id"] / "graph.json").is_file())
        self.assertEqual(study.session(self.track, prior["session_id"])["release_id"], published["release_id"])
        self.assertEqual(study.course_index(self.track)["release_id"], new["release_id"])

    def test_course_index_nests_stages_under_current_course_branch(self):
        meta = self.track.state / "track.json"
        atomic_json(meta, {**media.read_json(meta), "title": "CS2312"})
        media.CourseTrack.create(self.context, {"track_id": "track-b", "title": "CS3402"})
        manager = ingest.CourseIngestManager(self.context)
        status = self.import_course(manager)
        ingest.confirm_framework(self.track, "lecture-a", {
            "expected_draft_version": status["draft_version"], "stage_id": "stage-1",
        })

        index = study.course_index(self.track)
        roadmap = index["roadmap"]
        graph = index["skill_graph"]
        self.assertEqual(graph["roadmap"], roadmap)
        self.assertEqual(roadmap["north_star"], {"title": "课内知识点学习", "note": ""})
        self.assertEqual([branch["title"] for branch in roadmap["branches"]], ["CS2312", "CS3402"])
        current, other = roadmap["branches"]
        self.assertEqual(current["tag"], "分支一")
        self.assertTrue(current["uses_stages"])
        self.assertFalse(other["uses_stages"])
        self.assertEqual(other["href"], "/learn?track=track-b")
        node, = graph["nodes"]
        self.assertEqual(len(roadmap["stages"]), 1)
        self.assertEqual(roadmap["stages"][0]["id"], "stage-1")
        self.assertEqual(roadmap["stages"][0]["title"], "阶段 1 · Stack")
        self.assertEqual(roadmap["stages"][0]["node_ids"], [node["id"]])
        self.assertTrue(roadmap["stages"][0]["goal"])
        self.assertEqual((node["stage_title"], node["domain"], node["domain_id"]),
                         ("阶段 1 · Stack", "CS2312", "course"))
        self.assertEqual(graph["domains"], [{"id": "course", "name": "CS2312"}])

    def test_isolated_queue_and_restart(self):
        manager = ingest.CourseIngestManager(self.context)
        pdf = self.pdf()["asset_id"]
        with self.assertRaises(media.CourseError) as raised:
            manager.submit(self.track, {"mode": "video_slides"}, self.config)
        self.assertEqual(raised.exception.status, 501)
        entered, release = threading.Event(), threading.Event()
        queue_input = {"title": "Stack", "mode": "slides_only", "pdf_asset_id": pdf}

        def wait_model(messages, **kwargs):
            entered.set()
            if not release.wait(8):
                raise RuntimeError("Test did not release the backend worker")
            return generate(messages, **kwargs)

        with patch.object(llm, "chat", side_effect=wait_model):
            try:
                manager.submit(self.track, {**queue_input, "lec_id": "active"}, self.config)
                self.assertTrue(entered.wait(5))
                for i in range(4):
                    manager.submit(self.track, {**queue_input, "lec_id": f"lecture-{i}"}, self.config)
                with self.assertRaises(media.CourseError) as raised:
                    manager.submit(self.track, {**queue_input, "lec_id": "overflow"}, self.config)
                self.assertEqual(raised.exception.status, 429)
                with self.assertRaises(media.CourseError) as raised:
                    manager.submit(self.track, {**queue_input, "lec_id": "active"}, self.config)
                self.assertEqual(raised.exception.status, 409)
                interaction = threading.Event()
                pool = server.workspace_tasks.TaskPool(self.context.state.parent)
                pool.submit("code", "interactive", lambda _: interaction.set() or {})
                self.assertTrue(interaction.wait(3))
                self.assertEqual(manager.cancel(self.track, "active")["status"], "cancelling")
            finally:
                release.set()
                self.wait_for_ingest(manager)
        self.assertEqual(manager.status(self.track, "active")["status"], "cancelled")
        where = self.track.lecture("interrupted") / "manifest.json"
        atomic_json(where, {"status": "running"})
        ingest.CourseIngestManager(self.context)
        self.assertEqual(media.read_json(where)["status"], "interrupted")
        temporary = self.track.uploads / ".m1a-upload-test"
        temporary.write_bytes(b"interrupted upload")
        media.recover_staged_uploads(self.context)
        self.assertFalse(temporary.exists())
        self.assertIn(pdf, self.track.assets())

    def test_cancel_queued_lecture_releases_slot_immediately(self):
        manager = ingest.CourseIngestManager(self.context)
        payload = {"title": "Stack", "mode": "slides_only", "pdf_asset_id": self.pdf()["asset_id"]}
        entered, proceed = threading.Event(), threading.Event()
        builds = []
        original_build = ingest._build

        def build(run, row):
            builds.append((run.lecture, row["run_generation"]))
            if run.lecture == "lecture-a":
                entered.set()
                if not proceed.wait(10):
                    raise RuntimeError("test did not release running lecture")
            original_build(run, row)

        with patch.object(ingest, "_build", side_effect=build), patch.object(llm, "chat", side_effect=generate):
            manager.submit(self.track, {**payload, "lec_id": "lecture-a"}, self.config)
            try:
                self.assertTrue(entered.wait(5))
                for lid in ("lecture-b", "extra-1", "extra-2", "extra-3"):
                    manager.submit(self.track, {**payload, "lec_id": lid}, self.config)
                with self.assertRaises(media.CourseError) as raised:
                    manager.submit(self.track, {**payload, "lec_id": "extra-4"}, self.config)
                self.assertEqual(raised.exception.code, "ingest_queue_full")

                cancelled = manager.cancel(self.track, "lecture-b")
                self.assertEqual(cancelled["status"], "cancelled")
                self.assertTrue(cancelled["can_retry"])
                self.assertEqual(manager.cancel(self.track, "lecture-b")["status"], "cancelled")
                self.assertEqual(manager.status(self.track, "lecture-a")["status"], "running")
                self.assertEqual(builds, [("lecture-a", 1)])

                retried = manager.submit(self.track, {"lec_id": "lecture-b", "retry_token": "retry-b"},
                                         self.config, retry=True)
                self.assertEqual((retried["status"], retried["run_generation"]), ("queued", 2))
                for lid in ("extra-1", "extra-2", "extra-3"):
                    self.assertEqual(manager.cancel(self.track, lid)["status"], "cancelled")
            finally:
                proceed.set()
                self.wait_for_ingest(manager)
        self.assertEqual(builds, [("lecture-a", 1), ("lecture-b", 2)])
        self.assertEqual(manager.status(self.track, "lecture-a")["status"], "draft_ready")
        self.assertEqual(manager.status(self.track, "lecture-b")["status"], "draft_ready")

    def test_pass_c_retry_reuses_window_and_transport_is_frozen(self):
        manager = ingest.CourseIngestManager(self.context)
        calls = []

        def fail_pass_c(messages, **kwargs):
            calls.append(kwargs["cfg"]["provider"])
            if len(calls) == 2:
                raise RuntimeError("subscription disconnected")
            return generate(messages, **kwargs)

        failed = self.import_course(manager, side_effect=fail_pass_c)
        self.assertEqual(failed["status"], "failed", failed)
        self.assertEqual(list(failed["pipeline"]["windows"].values()), ["complete"])
        self.assertEqual(failed["pipeline"]["stage"], "pass_c_outline")
        config = {**self.config, "revision": "new-process", "text": {**self.config["text"], "key": "rotated"}}
        manager = ingest.CourseIngestManager(self.context)
        with patch.object(llm, "chat", side_effect=fail_pass_c):
            manager.submit(self.track, {"lec_id": "lecture-a", "retry_token": "retry-1"},
                           config, retry=True)
            self.wait_for_ingest(manager)
        retried = manager.submit(self.track, {"lec_id": "lecture-a", "retry_token": "retry-1"},
                                 config, retry=True)
        self.assertEqual((retried["status"], retried["run_generation"]), ("draft_ready", 2))
        self.assertEqual(retried["checkpoint_key"], failed["checkpoint_key"])
        self.assertEqual(calls, ["cli", "cli", "cli", "cli"])

    def test_same_material_auto_resumes_failed_and_cancelled_lecture_after_rename(self):
        for interrupted in ("failed", "cancelled"):
            with self.subTest(status=interrupted):
                manager = ingest.CourseIngestManager(self.context)
                payload = {"title": "Lec01", "mode": "slides_only", "pdf_asset_id": self.pdf()["asset_id"],
                           "page_range": None if interrupted == "failed" else [1, 1]}
                lid = None

                def stop_after_windows(messages, **kwargs):
                    data = json.loads(messages[-1]["content"])
                    if isinstance(data, list) and data and "uid" in data[0]:
                        if interrupted == "cancelled":
                            active = next(row for row in self.track.lectures()
                                          if row["status"] == "running")
                            manager.cancel(self.track, active["lec_id"])
                        raise TimeoutError("timed out")
                    return generate(messages, **kwargs)

                with patch.object(llm, "chat", side_effect=stop_after_windows):
                    lid = manager.submit(self.track, payload, self.config)["lec_id"]
                    self.wait_for_ingest(manager)
                old = manager.status(self.track, lid)
                self.assertEqual(old["status"], interrupted, old)
                self.assertEqual(old["pipeline"]["windows"], {"p0": "complete"})

                with patch.object(llm, "chat", side_effect=generate) as model:
                    joined = manager.submit(self.track, {**payload, "title": "CS2312_Lecture01",
                                                          "enable_pass_b": False}, self.config)
                    self.wait_for_ingest(manager)
                self.assertEqual(joined["lec_id"], lid)
                self.assertEqual(joined["checkpoint_key"], old["checkpoint_key"])
                finished = manager.status(self.track, lid)
                self.assertEqual(finished["status"], "draft_ready", finished)
                self.assertEqual(finished["run_generation"], 2)
                draft = ingest.framework(self.track, lid, draft=True)
                self.assertEqual(draft["title"], "CS2312_Lecture01")
                self.assertEqual(draft["pass_b_status"], "disabled")
                self.assertEqual(model.call_count, 2)
                for call in model.call_args_list:
                    model_input = json.loads(call.args[0][-1]["content"])
                    self.assertTrue(isinstance(model_input, dict) or "uid" in model_input[0])

    def test_material_index_rejects_active_and_reuses_ready_draft(self):
        manager = ingest.CourseIngestManager(self.context)
        payload = {"title": "Lec01", "mode": "slides_only", "pdf_asset_id": self.pdf()["asset_id"]}
        entered, proceed = threading.Event(), threading.Event()

        def wait_for_duplicate(messages, **kwargs):
            entered.set()
            if not proceed.wait(5):
                raise RuntimeError("test did not release worker")
            return generate(messages, **kwargs)

        with patch.object(llm, "chat", side_effect=wait_for_duplicate) as model:
            first = manager.submit(self.track, payload, self.config)
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaises(media.CourseError) as raised:
                    manager.submit(self.track, {**payload, "title": "Duplicate"}, self.config)
                self.assertEqual((raised.exception.status, raised.exception.code), (409, "ingest_active"))
            finally:
                proceed.set()
                self.wait_for_ingest(manager)
            calls = model.call_count
            reused = manager.submit(self.track, {**payload, "title": "Duplicate"}, self.config)
            self.assertEqual(reused["status"], "draft_ready", reused)
            self.assertEqual(reused["lec_id"], first["lec_id"])
            self.assertEqual(reused["run_generation"], first["run_generation"])
            self.assertEqual(model.call_count, calls)
        self.assertEqual(len(self.track.lectures()), 1)

    def test_legacy_retry_bridges_fourteen_windows_and_checks_asset_versions(self):
        base = self.track.lecture("lecture-a")
        pdf = self.pdf()
        doc = self.doc("lecture.md", "temporary fixture")
        versions = [(asset["asset_id"], asset["asset_version"]) for asset in (pdf, doc)]
        inputs = dict(lec_id="lecture-a", mode="transcript_slides", title="Stack", page_range=None,
                      enable_pass_b=True, pdf_asset_id=pdf["asset_id"], transcript_asset_id=doc["asset_id"],
                      video_asset_id=None)
        old_key = ingest._fingerprint([versions, inputs, "legacy-revision", 1])
        legacy = base / "checkpoints" / old_key
        evidence = ingest._evidence("lecture-a", pdf, "slide", "Stack", page=1, confidence="verified")
        keys = [f"t{i}" for i in range(13)] + ["p0"]
        prepared = [{}, [evidence], [], [[key, [evidence]] for key in keys], "unverified", []]
        atomic_json(legacy / "prepared.json", prepared)
        window = {"knowledge_units": [{"title": "Stack", "text": "Push then pop", "source": "slide_text",
                                       "evidence_ids": [evidence["evidence_id"]]}], "verify_points": []}
        for key in keys:
            atomic_json(legacy / f"{key}.json", window)
        original = {path.name: path.read_bytes() for path in legacy.iterdir()}
        old = dict(lec_id="lecture-a", status="failed", config_revision="legacy-revision", inputs=inputs,
                   checkpoint_key=old_key, run_generation=1)
        atomic_json(base / "manifest.json", old)
        mismatch = [versions[0], (doc["asset_id"], "different-version")]
        ingest._bridge_legacy_checkpoints(self.track, base, old, inputs, mismatch, "0" * 64)
        self.assertFalse((base / "checkpoints" / ("0" * 64)).exists())
        with patch.object(ingest, "atomic_json", side_effect=OSError("cannot copy")), \
                self.assertLogs(ingest.__name__, level="WARNING"):
            ingest._bridge_legacy_checkpoints(self.track, base, old, inputs, versions, "0" * 64)
        self.assertEqual({path.name: path.read_bytes() for path in legacy.iterdir()}, original)

        manager = ingest.CourseIngestManager(self.context)
        observed = []

        def model(messages, **kwargs):
            observed.append(manager.status(self.track, "lecture-a")["pipeline"])
            return generate(messages, **kwargs)

        with patch.object(ingest, "_prepare", side_effect=AssertionError("legacy prepare must be reused")), \
                patch.object(llm, "chat", side_effect=model):
            manager.submit(self.track, {"lec_id": "lecture-a", "retry_token": "legacy"}, self.config, retry=True)
            self.wait_for_ingest(manager)
        done = manager.status(self.track, "lecture-a")
        self.assertEqual(done["status"], "draft_ready", done)
        self.assertEqual([state["stage"] for state in observed], ["pass_c_outline", "pass_c_exercises"])
        self.assertEqual(observed[0]["windows"], dict.fromkeys(keys, "complete"))
        self.assertTrue(done["checkpoint_model_sig"])
        self.assertNotEqual(done["checkpoint_key"], old_key)
        stable = base / "checkpoints" / done["checkpoint_key"]
        self.assertEqual({name: (stable / name).read_bytes() for name in original}, original)
        self.assertEqual({path.name: path.read_bytes() for path in legacy.iterdir()}, original)

    def test_exercise_node_retry_keeps_outline_and_completed_node(self):
        manager = ingest.CourseIngestManager(self.context)
        calls = []

        def model(messages, **kwargs):
            data = json.loads(messages[-1]["content"])
            state = manager.status(self.track, "lecture-a")["pipeline"]
            calls.append((state["stage"], state["stage_progress"]["done"]))
            result, usage = generate(messages, **kwargs)
            if state["stage"] == "pass_c_outline":
                outline = json.loads(result)
                outline["nodes"].append({**outline["nodes"][0], "node_id": "N2", "title": "Second node"})
                result = json.dumps(outline)
            if isinstance(data, dict) and data["node"]["node_id"] == "N2" and len(calls) == 4:
                raise TimeoutError("timed out")
            return result, usage

        failed = self.import_course(manager, side_effect=model)
        self.assertEqual(failed["status"], "failed", failed)
        self.assertIn("节点练习题生成模型响应超时", failed["error"])
        self.assertEqual(failed["pipeline"]["stage_progress"], {"done": 1, "total": 2})
        self.assertGreater(failed["pipeline"]["stage_started_at"], 0)
        base = self.track.lecture("lecture-a") / "checkpoints" / failed["checkpoint_key"]
        saved = {name: (base / name).read_bytes() for name in ("outline.json", "ex_0.json")}
        with patch.object(llm, "chat", side_effect=model):
            manager.submit(self.track, {"lec_id": "lecture-a", "retry_token": "ex"}, self.config, retry=True)
            self.wait_for_ingest(manager)
        self.assertEqual(calls, [("pass_a", 0), ("pass_c_outline", 0), ("pass_c_exercises", 0),
                                 ("pass_c_exercises", 1), ("pass_c_exercises", 1)])
        self.assertTrue((base / "ex_1.json").is_file())
        self.assertEqual({name: (base / name).read_bytes() for name in saved}, saved)
        done = manager.status(self.track, "lecture-a")
        self.assertEqual(done["status"], "draft_ready", done)
        self.assertEqual(done["pipeline"]["stage"], "complete")

    def test_regenerate_exercises_reuses_pass_a_and_outline_without_touching_release(self):
        manager = ingest.CourseIngestManager(self.context)
        first = self.import_course(manager)
        published = ingest.confirm_framework(self.track, "lecture-a", {
            "expected_draft_version": first["draft_version"],
        })
        old_release_id = published["release_id"]
        regen_stages = []

        def model(messages, **kwargs):
            regen_stages.append(manager.status(self.track, "lecture-a")["pipeline"]["stage"])
            return generate(messages, **kwargs)

        with patch.object(ingest, "_prepare", side_effect=AssertionError("prepare must be reused")), \
                patch.object(llm, "chat", side_effect=model):
            manager.submit(self.track, {"lec_id": "lecture-a", "retry_token": "regen-ex", "scope": "exercises"},
                           self.config, retry=True)
            self.wait_for_ingest(manager)
        after = manager.status(self.track, "lecture-a")
        self.assertEqual(after["status"], "draft_ready", after)
        self.assertEqual(regen_stages, ["pass_c_exercises"])
        self.assertNotEqual(after["draft_version"], first["draft_version"])
        with self.track.release() as (pointer, _, _):
            self.assertEqual(pointer["release_id"], old_release_id)

    def test_pass_c_compact_payload_restores_evidence_ids(self):
        unit_count = 102
        evidence = {f"{index + 1:064x}": {"kind": "slide"} for index in range(unit_count)}
        units = [dict(title=f"Concept {index}", source="slide_text", text='例子与引号"\\\n' * 200,
                      evidence_ids=[ref]) for index, ref in enumerate(evidence)]
        units[100]["evidence_ids"] = units[0]["evidence_ids"]
        base = self.track.lecture("lecture-a")
        run = ingest.Run(self.track, "lecture-a", self.config["text"], threading.Event())
        calls = []

        def model(messages, **kwargs):
            serialized = messages[-1]["content"]
            self.assertNotIn("evidence_ids", serialized)
            self.assertIsNone(re.search(r"[a-f0-9]{64}", serialized))
            data = json.loads(serialized)
            if isinstance(data, list):
                instruction = messages[0]["content"]
                for guidance in ("具体技术知识点", "行政通知", "可并行", "分支汇聚", "无环"):
                    self.assertIn(guidance, instruction)
                self.assertLessEqual(len(serialized), 16000)
                self.assertEqual(kwargs["timeout"], 300)
                self.assertEqual([row["uid"] for row in data], list(range(unit_count)))
                self.assertEqual(set(data[0]), {"uid", "title", "source", "text"})
                raw, usage = generate(messages, **kwargs)
                outline = json.loads(raw)
                outline["nodes"][0]["unit_ids"] = [101]
                outline["nodes"][0]["steps"][1]["unit_ids"] = [2]
                calls.append("outline")
                return json.dumps(outline), usage
            self.assertLessEqual(len(serialized), 10000)
            self.assertEqual(kwargs["timeout"], 240)
            self.assertEqual(set(data["node"]), {"node_id", "title", "summary", "steps"})
            self.assertEqual(set(data["node"]["steps"][0]), {"id", "title", "goal"})
            self.assertEqual({item["title"] for item in data["knowledge_units"]},
                             {"Concept 0", "Concept 2", "Concept 101"})
            calls.append("exercises")
            return generate(messages, **kwargs)

        with patch.object(llm, "chat", side_effect=model):
            nodes, _ = ingest._compile_framework(
                run, units, evidence, False, base / "checkpoints", base / "pipeline.json", {})
        self.assertEqual(calls, ["outline", "exercises"])
        self.assertEqual(nodes[0]["steps"][1]["evidence_ids"], [list(evidence)[2]])
        self.assertEqual(set(nodes[0]["evidence_ids"]), {list(evidence)[i] for i in (0, 2, 101)})
        for invalid in ([], [True], [-1], [102], ["2"], [1.0]):
            with self.subTest(invalid=invalid), self.assertRaises(media.CourseError):
                ingest._outline_evidence([{"unit_ids": [0], "steps": [{"unit_ids": invalid}]}], units)

    def test_authorized_browse_quick_lectures_and_error_sanitization(self):
        course_dir = self.source / "CS2312"
        pdf_dir = course_dir / "Lectures" / "pdf"
        ai_dir = course_dir / "AI_Ready"
        pdf_dir.mkdir(parents=True)
        ai_dir.mkdir(parents=True)
        (pdf_dir / "Topic01.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (pdf_dir / "Topic03.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (pdf_dir / "Topics01to09_2021Feb_(100_pages).pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (course_dir / "Lecture01.mp4").write_bytes(mp4())
        (ai_dir / "CS2312_Lecture01.md").write_text("# Lecture 01\n", encoding="utf-8")
        (ai_dir / "CS2312_Lecture03.md").write_text("# Lecture 03\n", encoding="utf-8")
        (ai_dir / "CS2312_Lecture10.md").write_text("# Lecture 10\n", encoding="utf-8")
        (ai_dir / "课件配对说明.md").write_text(
            "| 逐字稿 | 录像 | 课件 |\n"
            "| --- | --- | --- |\n"
            "| [CS2312_Lecture01.md](CS2312_Lecture01.md) | Lecture01.mp4 | Lectures/pdf/Topic01.pdf |\n"
            "| [CS2312_Lecture03.md](CS2312_Lecture03.md) | Lecture01.mp4 | Lectures/pdf/Topics01to09_2021Feb_(100_pages).pdf |\n"
            "| [CS2312_Lecture10.md](CS2312_Lecture10.md) | Lecture01.mp4 | Lectures/pdf/Topics01to09_2021Feb_(100_pages).pdf |\n",
            encoding="utf-8",
        )
        outside = self.base / "outside"
        outside.mkdir()

        root_res = media.browse_authorized(self.context.root)
        self.assertIsNone(root_res["current"])
        self.assertEqual([r["path"] for r in root_res["roots"]], [str(self.source)])
        self.assertEqual([(row["course"], row["title"]) for row in root_res["quick_lectures"]],
                         [("CS2312", "CS2312_Lecture01"), ("CS2312", "CS2312_Lecture03"), ("CS2312", "CS2312_Lecture10")])

        dir_res = media.browse_authorized(self.context.root, str(course_dir), "all")
        self.assertEqual(dir_res["parent"], str(self.source))
        self.assertEqual(len(dir_res["breadcrumbs"]), 2)
        self.assertEqual([d["name"] for d in dir_res["dirs"]], ["AI_Ready", "Lectures"])
        self.assertEqual([f["name"] for f in dir_res["files"]], ["Lecture01.mp4"])
        self.assertEqual(len(dir_res["quick_lectures"]), 3)
        by_title = {row["title"]: row["pdf_path"] for row in dir_res["quick_lectures"]}
        self.assertTrue(by_title["CS2312_Lecture01"].endswith("Topic01.pdf"))
        self.assertTrue(by_title["CS2312_Lecture03"].endswith("Topic03.pdf"))
        self.assertTrue(by_title["CS2312_Lecture10"].endswith("Topics01to09_2021Feb_(100_pages).pdf"))

        pdf_res = media.browse_authorized(self.context.root, str(pdf_dir), "pdf")
        self.assertEqual([(f["name"], f["kind"]) for f in pdf_res["files"]],
                         [("Topic01.pdf", "pdf"), ("Topic03.pdf", "pdf"), ("Topics01to09_2021Feb_(100_pages).pdf", "pdf")])

        with self.assertRaises(media.CourseError) as raised:
            media.browse_authorized(self.context.root, str(outside), "all")
        self.assertEqual(raised.exception.status, 403)
        with self.assertRaises(media.CourseError) as raised:
            media.browse_authorized(self.context.root, str(self.source / ".." / "outside"), "all")
        self.assertEqual(raised.exception.status, 400)

        with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as srv, \
                patch.object(server, "ROOT", str(self.context.root)), \
                patch.object(server, "HOST", "127.0.0.1"), patch.object(server, "DEMO", False):
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
                try:
                    conn.request("GET", "/api/workspaces/code/authorized-browse")
                    res = conn.getresponse()
                    self.assertEqual(res.status, 200)
                    data = json.loads(res.read())
                    self.assertEqual(len(data["roots"]), 1)
                    conn.request("GET", "/api/workspaces/code/authorized-browse?path=" + quote(str(outside)))
                    res2 = conn.getresponse()
                    self.assertEqual(res2.status, 403)
                    res2.read()
                finally:
                    conn.close()
            finally:
                srv.shutdown()
                thread.join()

        self.assertEqual(ingest._safe_error_message(media.CourseError("原始业务提示")), "原始业务提示")
        timeout_msg = ingest._safe_error_message(RuntimeError("Request timed out at C:\\secret\\x"))
        self.assertIn("超时", timeout_msg)
        self.assertNotIn("secret", timeout_msg)
        quota_msg = ingest._safe_error_message(RuntimeError("429 usage limit reached sk-secret"))
        self.assertIn("额度", quota_msg)
        self.assertNotIn("sk-secret", quota_msg)
        auth_msg = ingest._safe_error_message(RuntimeError("401 unauthorized token=xyz"))
        self.assertIn("认证", auth_msg)
        self.assertNotIn("xyz", auth_msg)
        net_msg = ingest._safe_error_message(RuntimeError("Connection reset by peer 10.0.0.1"))
        self.assertIn("网络", net_msg)
        self.assertNotIn("10.0.0.1", net_msg)
        gen_msg = ingest._safe_error_message(RuntimeError("unexpected crash /private/path"))
        self.assertNotIn("/private/path", gen_msg)


if __name__ == "__main__":
    unittest.main()

