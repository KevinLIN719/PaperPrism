"""Phase 1.5 tests: D1-style Tutor flow, skill tree/roadmap persistence, books recap & ASR contracts."""
import base64
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import wave

import asr_service
import llm
import server
import study
import workspace_store as ws
import workspace_tasks as wt
from tools.tutor_test_support import tutor_fixture

ROOT = Path(__file__).resolve().parent.parent


def make_pcm_wav(duration_s=0.5, rate=16000, channels=1, sampwidth=2):
    buf = io.BytesIO()
    nframes = int(duration_s * rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * nframes * channels)
    return buf.getvalue()


class Phase15Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="studyone-p15-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tutor_root = tutor_fixture(self.tmp / "tutor-fixture")
        tutor_patch = patch.object(study, "ROOT", self.tutor_root)
        tutor_patch.start()
        self.addCleanup(tutor_patch.stop)
        self.root = self.tmp / "root"
        (self.root / "papers").mkdir(parents=True)
        (self.root / "store").mkdir(parents=True)
        self.pool = wt.TaskPool(self.root / "store" / "workspaces")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _start_server(self):
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd, f"http://127.0.0.1:{httpd.server_port}"

    def _req(self, url, method="GET", body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = {"Content-Type": "application/json", **(headers or {})}
        req = Request(url, data=data, headers=hdrs, method=method)
        with urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _poll(self, base_url, task_id, ws_name="code"):
        for _ in range(80):
            _, detail = self._req(f"{base_url}/api/tasks/{task_id}?workspace={ws_name}&cursor=0")
            if detail["status"] not in ("queued", "running"):
                return detail
            time.sleep(0.05)
        self.fail(f"task {task_id} timed out")

    def test_d1_checkpoint_start_dedup_progress_and_readonly_originals(self):
        d1_file = self.tutor_root / "docs/tutor/modules/D1/main.md"
        tree_file = self.tutor_root / "docs/learning/TECH_TREE.md"
        matrix_file = self.tutor_root / "docs/learning/SKILL_MATRIX.md"
        before_hashes = {
            p: sha256(p.read_bytes()).hexdigest() for p in (d1_file, tree_file, matrix_file)
        }

        with patch.object(server, "ROOT", str(self.root)), \
             patch.object(server, "task_pool", return_value=self.pool), \
             patch.object(llm, "SETTINGS_PATH", str(self.root / "store/workspaces/settings.json")):
            httpd, base = self._start_server()
            try:
                _, catalog = self._req(base + "/api/workspaces/code/courses")
                self.assertIn("D1/main", catalog["courses"])
                self.assertEqual(len(catalog["courses"]["D1/main"]["steps"]), 10)
                self.assertGreaterEqual(len(catalog["skill_graph"]["nodes"]), 23)
                self.assertEqual(catalog["skill_graph"]["roadmap"]["focus_nodes"], ["D1", "B2", "B1"])

                # Create D1 session
                _, sess = self._req(base + "/api/workspaces/code/sessions", "POST",
                                    {"course_id": "D1/main", "topic_id": "main"})
                self.assertEqual(sess["current_step_index"], 5)
                self.assertEqual(sess["outline_status"], "confirmed")
                sid = sess["session_id"]

                # Test duplicate click start-lesson deduplication (reuses active task)
                gate = threading.Event()
                started = threading.Event()
                orig_start = study.start_lesson_session

                def slow_start(ctx, prior, task, mode="checkpoint"):
                    started.set()
                    gate.wait(timeout=5)
                    return orig_start(ctx, prior, task, mode=mode)

                with patch.object(study, "start_lesson_session", side_effect=slow_start):
                    st1, r1 = self._req(f"{base}/api/workspaces/code/sessions/{sid}/start", "POST",
                                        {"mode": "checkpoint", "revision": sess["revision"]})
                    self.assertEqual(st1, 202)
                    self.assertFalse(r1["reused"])
                    self.assertTrue(started.wait(timeout=3))
                    st2, r2 = self._req(f"{base}/api/workspaces/code/sessions/{sid}/start", "POST",
                                        {"mode": "checkpoint", "revision": sess["revision"]})
                    self.assertEqual(st2, 202)
                    self.assertTrue(r2["reused"])
                    self.assertEqual(r1["task_id"], r2["task_id"])
                    gate.set()
                    detail = self._poll(base, r1["task_id"])
                    self.assertEqual(detail["status"], "completed")
                    sess = detail["result"]["session"]
                    self.assertEqual(len(sess["turns"]), 1)
                    self.assertIn("payload", sess["turns"][0]["text"])

                # Submit with help choice -> server records hinted, does not advance on hint_only
                cfg_rev = catalog["config_revision"]
                with patch.object(llm, "chat", return_value=(json.dumps({
                    "answer": "这是字典嵌套结构提示...",
                    "next_question": "写出从 payload 读取 entry.text 的表达式",
                    "help_menu": ["拆成两步", "换个例子"],
                    "verdict": "hint_only",
                    "step_advance": True,  # even if LLM says True, hint_only must NOT advance!
                    "evidence_note": "请求结构图提示",
                }, ensure_ascii=False), {})):
                    _, r_hint = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "我选择帮助 1",
                        "help_choice": 1,
                        "revision": sess["revision"],
                        "config_revision": cfg_rev,
                    })
                    d_hint = self._poll(base, r_hint["task_id"])
                    self.assertEqual(d_hint["status"], "completed")
                    sess = d_hint["result"]["session"]
                    self.assertEqual(sess["current_step_index"], 5)

                # Submit independent correct answer -> server advances step and records L1 progress
                with patch.object(llm, "chat", return_value=(json.dumps({
                    "answer": "**完全正确！** `payload[\"entry\"][\"text\"]` 成功取出 `\"Hi\"`。",
                    "next_question": "save_paper 下一步调用哪个校验函数？",
                    "help_menu": ["定位 store.py 行号", "看函数调用图"],
                    "exercise_options": ["A. notebook_records.entry", "B. store.load"],
                    "verdict": "correct",
                    "step_advance": True,
                    "evidence_note": "独立写出嵌套字典访问 payload[\"entry\"][\"text\"]",
                }, ensure_ascii=False), {})):
                    _, r_ok = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "payload['entry']['text']",
                        "help_choice": None,
                        "revision": sess["revision"],
                        "config_revision": cfg_rev,
                    })
                    d_ok = self._poll(base, r_ok["task_id"])
                    self.assertEqual(d_ok["status"], "completed")
                    sess = d_ok["result"]["session"]
                    self.assertEqual(sess["current_step_index"], 6)
                    self.assertIn("d1-s6", sess["completed_steps"])
                    self.assertEqual(d_ok["result"]["progress"]["level"], "L1")

                # Refresh (reload sessions & courses) preserves progress
                _, reloaded = self._req(f"{base}/api/workspaces/code/sessions?course=D1/main")
                self.assertEqual(reloaded["sessions"][0]["current_step_index"], 6)
                _, cat2 = self._req(base + "/api/workspaces/code/courses")
                d1_node = next(n for n in cat2["skill_graph"]["nodes"] if n["id"] == "D1")
                self.assertEqual(d1_node["level"], "L1")
            finally:
                httpd.shutdown()
                httpd.server_close()

        for p, digest in before_hashes.items():
            self.assertEqual(sha256(p.read_bytes()).hexdigest(), digest, f"Read-only file modified: {p}")

    def test_exploration_node_outline_and_custom_roadmap(self):
        with patch.object(server, "ROOT", str(self.root)), \
             patch.object(server, "task_pool", return_value=self.pool), \
             patch.object(llm, "SETTINGS_PATH", str(self.root / "store/workspaces/settings.json")):
            httpd, base = self._start_server()
            try:
                # Open non-preset node F1 -> pending outline
                _, s_f1 = self._req(base + "/api/workspaces/code/sessions", "POST",
                                    {"course_id": "node/F1", "topic_id": "main"})
                self.assertEqual(s_f1["outline_status"], "pending")
                self.assertEqual(len(s_f1["steps"]), 5)

                # Confirm outline then start lesson
                _, s_conf = self._req(
                    f"{base}/api/workspaces/code/sessions/{s_f1['session_id']}/confirm-outline",
                    "POST", {"revision": s_f1["revision"]},
                )
                self.assertEqual(s_conf["outline_status"], "confirmed")
                st, r_start = self._req(
                    f"{base}/api/workspaces/code/sessions/{s_f1['session_id']}/start",
                    "POST", {"mode": "checkpoint", "revision": s_conf["revision"]},
                )
                self.assertEqual(st, 202)
                detail = self._poll(base, r_start["task_id"])
                self.assertEqual(detail["status"], "completed")

                # Add custom stage and custom node to evolving roadmap
                _, g1 = self._req(base + "/api/workspaces/code/roadmap", "POST", {
                    "action": "add_stage",
                    "title": "阶段六 · 机器人运动学实战",
                    "goal": "用 Python 实现 Craig 坐标变换",
                })
                new_stage_id = g1["roadmap"]["stages"][-1]["id"]
                _, g2 = self._req(base + "/api/workspaces/code/roadmap", "POST", {
                    "action": "add_node",
                    "title": "DH 参数与正运动学实现",
                    "stage_id": new_stage_id,
                    "domain": "机器人学",
                    "prereq_ids": ["D1", "B1"],
                })
                custom_nodes = [n for n in g2["nodes"] if n.get("custom")]
                self.assertEqual(len(custom_nodes), 1)
                self.assertEqual(custom_nodes[0]["prereq_ids"], ["D1", "B1"])

                # Verify North Star goal + independent parallel branches + update/add_branch
                self.assertIn("具身智能", g2["roadmap"]["north_star"]["title"])
                self.assertEqual(len(g2["roadmap"]["branches"]), 2)
                _, g3 = self._req(base + "/api/workspaces/code/roadmap", "POST", {
                    "action": "update_north_star",
                    "title": "主线目标 · 具身智能与 AI 应用工程实习",
                    "note": "机器人学教材与 StudyOne 工程线平行独立推进",
                })
                self.assertEqual(g3["roadmap"]["north_star"]["title"], "主线目标 · 具身智能与 AI 应用工程实习")
                _, g4 = self._req(base + "/api/workspaces/code/roadmap", "POST", {
                    "action": "add_branch",
                    "title": "分支三 · 具身智能论文精读",
                    "target_workspace": "literature",
                    "summary": "跟进 VLA 与机器人操作前沿论文",
                })
                self.assertEqual(len(g4["roadmap"]["branches"]), 3)
                self.assertEqual(g4["roadmap"]["branches"][-1]["href"], "/literature")
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_asr_validation_guards_queue_crash_and_idle_unload(self):
        # 1. WAV validation
        good_wav = make_pcm_wav(0.5, 16000, 1, 2)
        self.assertAlmostEqual(asr_service.validate_wav(good_wav), 0.5, places=2)
        with self.assertRaises(ValueError):
            asr_service.validate_wav(make_pcm_wav(0.5, 44100, 1, 2))  # wrong rate
        with self.assertRaises(ValueError):
            asr_service.validate_wav(make_pcm_wav(0.5, 16000, 2, 2))  # stereo
        with self.assertRaises(ValueError):
            asr_service.validate_wav(make_pcm_wav(0.02, 16000, 1, 2))  # too short
        with self.assertRaises(ValueError):
            asr_service.validate_wav(b"not a wav file" * 10)

        # 2. Hotwords bounded
        hw = asr_service.sanitize_hotwords([f"Term_{i}_" + "x" * 20 for i in range(40)])
        self.assertLessEqual(len(hw), asr_service.MAX_HOTWORDS_CHARS)
        self.assertLessEqual(len(hw.split(", ")), asr_service.MAX_HOTWORDS)

        # 3. Mock worker to verify -B, PYTHONDONTWRITEBYTECODE, temp cleanup, crash rebuild & idle unload
        fake_ext = self.tmp / "fake_lp"
        (fake_ext / ".venv" / "Scripts").mkdir(parents=True)
        (fake_ext / "models" / "turbo").mkdir(parents=True)
        (fake_ext / "models" / "small").mkdir(parents=True)
        (fake_ext / "models" / "turbo" / "model.bin").write_bytes(b"fake")
        (fake_ext / "models" / "small" / "model.bin").write_bytes(b"fake")

        fake_worker = self.tmp / "mock_asr_worker.py"
        fake_worker.write_text(
            "import json, os, sys, time\n"
            "print(json.dumps({'ok': True, 'event': 'ready', 'load_ms': 12}), flush=True)\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if req.get('cmd') == 'shutdown':\n"
            "        print(json.dumps({'ok': True, 'event': 'bye'}), flush=True)\n"
            "        break\n"
            "    if req.get('hotwords') == 'CRASH_NOW':\n"
            "        sys.exit(9)\n"
            "    if req.get('hotwords') == 'SLOW_JOB':\n"
            "        time.sleep(0.35)\n"
            "    assert os.environ.get('PYTHONDONTWRITEBYTECODE') == '1'\n"
            "    assert sys.dont_write_bytecode is True\n"
            "    print(json.dumps({'ok': True, 'text': 'saveStore 校验 ok', 'language': 'zh', 'elapsed_ms': 5}), flush=True)\n",
            encoding="utf-8",
        )
        svc = asr_service.AsrService(
            external_root=fake_ext,
            temp_dir=self.tmp / "asr_tmp",
            idle_timeout_s=0.45,
            worker_script=fake_worker,
        )
        # Point _python_exe to current python for the mock worker
        with patch.object(svc, "_python_exe", return_value=Path(sys.executable)):
            b64 = base64.b64encode(good_wav).decode("ascii")
            r1 = svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu", "hotwords": ["saveStore"]})
            self.assertTrue(r1["cold_start"])
            self.assertEqual(r1["mode"], "turbo_gpu")
            self.assertEqual(r1["text"], "saveStore 校验 ok")
            self.assertEqual(list((self.tmp / "asr_tmp").glob("asr_*.wav")), [])

            # Second call is warm
            r2 = svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu"})
            self.assertFalse(r2["cold_start"])

            # Crash cleans temp wav and rebuilds on next call
            with self.assertRaises(asr_service.AsrError):
                svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu", "hotwords": ["CRASH_NOW"]})
            self.assertEqual(list((self.tmp / "asr_tmp").glob("asr_*.wav")), [])
            r3 = svc.transcribe({"wav_base64": b64, "mode": "small_cpu"})
            self.assertTrue(r3["cold_start"])
            self.assertEqual(r3["mode"], "small_cpu")
            self.assertEqual(r3["device"], "cpu")

            # Wait past idle_timeout_s -> worker auto-unloads
            time.sleep(0.75)
            self.assertFalse(svc.status()["worker_running"])

        # 4. HTTP local same-origin guard on all 3 ASR endpoints
        with patch.object(server, "ROOT", str(self.root)), \
             patch.object(server, "task_pool", return_value=self.pool), \
             patch.object(asr_service, "service", return_value=svc):
            httpd, base = self._start_server()
            try:
                for path, method in [("/api/asr/status", "GET"),
                                     ("/api/asr/transcribe", "POST"),
                                     ("/api/asr/unload", "POST")]:
                    with self.assertRaises(HTTPError) as ctx:
                        self._req(base + path, method=method, body={} if method == "POST" else None,
                                  headers={"Origin": "https://evil.example"})
                    self.assertEqual(ctx.exception.code, 403)
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_books_chapter_recap_persistence_in_books_workspace(self):
        pdf = self.root / "papers" / "craig_sample.pdf"
        import fitz
        doc = fitz.open()
        doc.new_page().insert_text((50, 50), "Chapter 1 Introduction to Robotics")
        doc.save(pdf)
        doc.close()

        with patch.object(server, "ROOT", str(self.root)), \
             patch.object(server, "task_pool", return_value=self.pool), \
             patch.object(llm, "SETTINGS_PATH", str(self.root / "store/workspaces/settings.json")):
            httpd, base = self._start_server()
            try:
                _, imp = self._req(base + "/api/workspaces/books/import-legacy", "POST",
                                   {"legacy_paths": ["papers/craig_sample.pdf"]})
                doc_id = imp["results"][0]["doc_id"]
                rel_path = imp["results"][0]["path"]
                progress = {
                    "mode": "book",
                    "completed": ['[1,"Chapter 1"]'],
                    "recaps": {
                        '[1,"Chapter 1"]': {
                            "summary": "关节、连杆与末端执行器定义",
                            "recap": "机器人运动学研究关节角到末端位姿的映射",
                            "evidence_pages": [1],
                            "updated_at": 1734700000000,
                        }
                    },
                }
                self._req(base + "/api/workspaces/books/store", "POST",
                          {"path": rel_path, "doc_id": doc_id, "book_progress": progress})
                _, opened = self._req(base + "/api/workspaces/books/open", "POST",
                                      {"path": rel_path, "doc_id": doc_id})
                self.assertEqual(opened["book_progress"]["completed"], ['[1,"Chapter 1"]'])
                self.assertIn("关节、连杆", opened["book_progress"]["recaps"]['[1,"Chapter 1"]']["summary"])
                # Literature workspace remains isolated and has 0 docs
                _, lit_docs = self._req(base + "/api/workspaces/literature/documents")
                self.assertEqual(lit_docs["documents"], [])
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_asr_timeouts_skip_expired_and_recover(self):
        fake_ext = self.tmp / "fake_lp_timeout"
        (fake_ext / ".venv" / "Scripts").mkdir(parents=True)
        (fake_ext / "models" / "turbo").mkdir(parents=True)
        (fake_ext / "models" / "small").mkdir(parents=True)
        (fake_ext / "models" / "turbo" / "model.bin").write_bytes(b"fake")
        (fake_ext / "models" / "small" / "model.bin").write_bytes(b"fake")

        good_wav = make_pcm_wav(0.3, 16000, 1, 2)
        b64 = base64.b64encode(good_wav).decode("ascii")
        asr_tmp = self.tmp / "asr_timeout_tmp"

        # 1. Handshake hang (never prints ready)
        hang_init_worker = self.tmp / "hang_init_worker.py"
        hang_init_worker.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
        svc_init = asr_service.AsrService(
            external_root=fake_ext, temp_dir=asr_tmp, idle_timeout_s=5.0,
            request_timeout_s=0.35, worker_script=hang_init_worker,
        )
        with patch.object(svc_init, "_python_exe", return_value=Path(sys.executable)):
            with self.assertRaises(asr_service.AsrError):
                svc_init.transcribe({"wav_base64": b64, "mode": "turbo_gpu"})
            st = svc_init.status()
            self.assertFalse(st["busy"])
            self.assertFalse(st["worker_running"])
            self.assertEqual(list(asr_tmp.glob("asr_*.wav")), [])
            self.assertFalse(svc_init.unload()["deferred"])

        # 2. Inference hang + queued expired job skipped + next fresh request recovers
        invocations_log = self.tmp / "asr_invocations.log"
        hang_infer_worker = self.tmp / "hang_infer_worker.py"
        hang_infer_worker.write_text(
            "import json, os, sys, time\n"
            f"LOG = {str(invocations_log)!r}\n"
            "print(json.dumps({'ok': True, 'event': 'ready', 'load_ms': 3}), flush=True)\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if req.get('cmd') == 'shutdown':\n"
            "        break\n"
            "    with open(LOG, 'a', encoding='utf-8') as f:\n"
            "        f.write(str(req.get('hotwords', '')) + '\\n')\n"
            "    if req.get('hotwords') == 'HANG_INFER':\n"
            "        time.sleep(30)\n"
            "    assert os.path.isfile(req['wav_path'])\n"
            "    print(json.dumps({'ok': True, 'text': 'recovered ok', 'language': 'en', 'elapsed_ms': 2}), flush=True)\n",
            encoding="utf-8",
        )
        svc = asr_service.AsrService(
            external_root=fake_ext, temp_dir=asr_tmp, idle_timeout_s=5.0,
            request_timeout_s=0.6, worker_script=hang_infer_worker,
        )
        with patch.object(svc, "_python_exe", return_value=Path(sys.executable)):
            # Enqueue hanging job + a second shorter-deadline job right behind it so it expires in queue
            results = {}

            def run_first():
                try:
                    svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu", "hotwords": ["HANG_INFER"]})
                except Exception as exc:
                    results["first"] = exc

            def run_second():
                time.sleep(0.08)
                try:
                    svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu", "hotwords": ["EXPIRED_Q"]}, timeout_s=0.12)
                except Exception as exc:
                    results["second"] = exc

            t1 = threading.Thread(target=run_first)
            t2 = threading.Thread(target=run_second)
            t1.start(); t2.start()
            t1.join(timeout=6); t2.join(timeout=6)

            self.assertIsInstance(results.get("first"), asr_service.AsrError)
            self.assertIsInstance(results.get("second"), asr_service.AsrError)
            # Verify the expired queued job was NEVER sent to the worker
            logged = invocations_log.read_text(encoding="utf-8") if invocations_log.is_file() else ""
            self.assertNotIn("EXPIRED_Q", logged)

            # After timeout: not busy, no hung worker, no leftover WAV, unload not deferred
            st = svc.status()
            self.assertFalse(st["busy"])
            self.assertFalse(st["worker_running"])
            self.assertEqual(list(asr_tmp.glob("asr_*.wav")), [])
            self.assertFalse(svc.unload()["deferred"])

            # Fresh subsequent request rebuilds worker cleanly and succeeds
            ok = svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu", "hotwords": ["FRESH"]})
            self.assertTrue(ok["cold_start"])
            self.assertEqual(ok["text"], "recovered ok")
            self.assertEqual(list(asr_tmp.glob("asr_*.wav")), [])
            svc.unload()

    def test_asr_active_mode_switch_preserves_new_wav(self):
        fake_ext = self.tmp / "fake_lp_switch"
        (fake_ext / ".venv" / "Scripts").mkdir(parents=True)
        (fake_ext / "models" / "turbo").mkdir(parents=True)
        (fake_ext / "models" / "small").mkdir(parents=True)
        (fake_ext / "models" / "turbo" / "model.bin").write_bytes(b"fake")
        (fake_ext / "models" / "small" / "model.bin").write_bytes(b"fake")

        check_worker = self.tmp / "check_wav_worker.py"
        check_worker.write_text(
            "import json, os, sys\n"
            "print(json.dumps({'ok': True, 'event': 'ready', 'load_ms': 4}), flush=True)\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if req.get('cmd') == 'shutdown':\n"
            "        print(json.dumps({'ok': True, 'event': 'bye'}), flush=True)\n"
            "        break\n"
            "    wav_p = req['wav_path']\n"
            "    if not os.path.isfile(wav_p) or os.path.getsize(wav_p) <= 44:\n"
            "        print(json.dumps({'ok': False, 'error': 'WAV_MISSING'}), flush=True)\n"
            "        continue\n"
            "    print(json.dumps({'ok': True, 'text': 'wav present', 'language': 'en', 'elapsed_ms': 2}), flush=True)\n",
            encoding="utf-8",
        )
        asr_tmp = self.tmp / "asr_switch_tmp"
        svc = asr_service.AsrService(
            external_root=fake_ext, temp_dir=asr_tmp, idle_timeout_s=10.0,
            request_timeout_s=5.0, worker_script=check_worker,
        )
        b64 = base64.b64encode(make_pcm_wav(0.3, 16000, 1, 2)).decode("ascii")
        with patch.object(svc, "_python_exe", return_value=Path(sys.executable)):
            r1 = svc.transcribe({"wav_base64": b64, "mode": "turbo_gpu"})
            self.assertEqual(r1["text"], "wav present")
            self.assertTrue(svc.status()["worker_running"])
            self.assertEqual(svc.status()["active_mode"], "turbo_gpu")

            # Switch directly to small_cpu while turbo_gpu worker is still alive
            r2 = svc.transcribe({"wav_base64": b64, "mode": "small_cpu"})
            self.assertTrue(r2["cold_start"])
            self.assertEqual(r2["mode"], "small_cpu")
            self.assertEqual(r2["text"], "wav present")
            self.assertEqual(list(asr_tmp.glob("asr_*.wav")), [])
            svc.unload()

    def test_tutor_help_gate_type_check_and_inheritance(self):
        with patch.object(server, "ROOT", str(self.root)), \
             patch.object(server, "task_pool", return_value=self.pool), \
             patch.object(llm, "SETTINGS_PATH", str(self.root / "store/workspaces/settings.json")):
            httpd, base = self._start_server()
            try:
                _, catalog = self._req(base + "/api/workspaces/code/courses")
                cfg_rev = catalog["config_revision"]
                _, sess = self._req(base + "/api/workspaces/code/sessions", "POST",
                                    {"course_id": "D1/main", "topic_id": "help-gate"})
                sid = sess["session_id"]

                # 1. Invalid non-bool step_advance ("false") must be rejected
                with patch.object(llm, "chat", return_value=(json.dumps({
                    "answer": "bad field type",
                    "next_question": "q",
                    "help_menu": ["h1"],
                    "verdict": "correct",
                    "step_advance": "false",
                }), {})):
                    _, r_bad = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "payload['entry']['text']",
                        "help_choice": None,
                        "revision": sess["revision"],
                        "config_revision": cfg_rev,
                    })
                    d_bad = self._poll(base, r_bad["task_id"])
                    self.assertEqual(d_bad["status"], "failed")

                # 2. Selecting help MUST NOT advance step even if LLM mistakenly says correct + step_advance=True
                with patch.object(llm, "chat", return_value=(json.dumps({
                    "answer": "这是帮助提示",
                    "next_question": "再试试写出表达式",
                    "help_menu": ["拆两步", "换个例子"],
                    "verdict": "correct",
                    "step_advance": True,
                    "evidence_note": "查看提示",
                }, ensure_ascii=False), {})):
                    _, r_help = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "我选择帮助 1",
                        "help_choice": 1,
                        "revision": sess["revision"],
                        "config_revision": cfg_rev,
                    })
                    d_help = self._poll(base, r_help["task_id"])
                    self.assertEqual(d_help["status"], "completed")
                    sess = d_help["result"]["session"]
                    self.assertEqual(sess["current_step_index"], 5)
                    self.assertNotIn("d1-s6", sess["completed_steps"])
                    self.assertIn("d1-s6", sess["step_help_used"])

                # 3. Answering step 6 correctly next turn inherits prior help usage -> marked 提示后完成
                with patch.object(llm, "chat", return_value=(json.dumps({
                    "answer": "答对了！进入下一步。",
                    "next_question": "save_paper 下一步调用什么？",
                    "help_menu": ["看 store.py"],
                    "verdict": "correct",
                    "step_advance": True,
                    "evidence_note": "写出 payload['entry']['text']",
                }, ensure_ascii=False), {})):
                    _, r_next = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "payload['entry']['text']",
                        "help_choice": None,
                        "revision": sess["revision"],
                        "config_revision": cfg_rev,
                    })
                    d_next = self._poll(base, r_next["task_id"])
                    self.assertEqual(d_next["status"], "completed")
                    sess = d_next["result"]["session"]
                    self.assertEqual(sess["current_step_index"], 6)
                    self.assertIn("d1-s6", sess["completed_steps"])
                    prog = d_next["result"]["progress"]
                    self.assertIn("d1-s6", prog["hinted_steps"])
                    self.assertNotIn("d1-s6", prog["independent_steps"])
                    self.assertEqual(prog["independence"], "提示后完成")
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_tutor_progress_write_failure_and_rebuild_consistency(self):
        with patch.object(server, "ROOT", str(self.root)), \
             patch.object(server, "task_pool", return_value=self.pool), \
             patch.object(llm, "SETTINGS_PATH", str(self.root / "store/workspaces/settings.json")):
            httpd, base = self._start_server()
            try:
                _, catalog = self._req(base + "/api/workspaces/code/courses")
                cfg_rev = catalog["config_revision"]
                _, sess = self._req(base + "/api/workspaces/code/sessions", "POST",
                                    {"course_id": "D1/main", "topic_id": "atomic-check"})
                sid = sess["session_id"]
                orig_rev = sess["revision"]

                reply = (json.dumps({
                    "answer": "正确，推进至下一步",
                    "next_question": "下一问",
                    "help_menu": ["提示1"],
                    "verdict": "correct",
                    "step_advance": True,
                    "evidence_note": "独立完成 d1-s6",
                }, ensure_ascii=False), {})

                # 1. Simulate progress.json write failure -> session MUST NOT advance and revision stays unchanged
                real_atomic = ws.atomic_json

                def fail_progress(path, data):
                    if Path(path).name == "progress.json":
                        raise OSError("simulated disk full on progress.json")
                    return real_atomic(path, data)

                with patch.object(llm, "chat", return_value=reply), \
                     patch.object(ws, "atomic_json", side_effect=fail_progress):
                    _, r_fail1 = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "payload['entry']['text']",
                        "help_choice": None,
                        "revision": orig_rev,
                        "config_revision": cfg_rev,
                    })
                    d_fail1 = self._poll(base, r_fail1["task_id"])
                    self.assertEqual(d_fail1["status"], "failed")

                _, after_fail1 = self._req(f"{base}/api/workspaces/code/sessions?course=D1/main")
                s_row = next(s for s in after_fail1["sessions"] if s["session_id"] == sid)
                self.assertEqual(s_row["revision"], orig_rev)
                self.assertEqual(s_row["current_step_index"], 5)
                self.assertEqual(s_row["turns"], [])

                # 2. Simulate second write (session.json) failure -> progress.json rolls back, both stay consistent
                def fail_session(path, data):
                    if Path(path).name == f"{sid}.json":
                        raise OSError("simulated failure on session.json")
                    return real_atomic(path, data)

                with patch.object(llm, "chat", return_value=reply), \
                     patch.object(ws, "atomic_json", side_effect=fail_session):
                    _, r_fail2 = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "payload['entry']['text']",
                        "help_choice": None,
                        "revision": orig_rev,
                        "config_revision": cfg_rev,
                    })
                    d_fail2 = self._poll(base, r_fail2["task_id"])
                    self.assertEqual(d_fail2["status"], "failed")

                _, cat_after_fail2 = self._req(base + "/api/workspaces/code/courses")
                d1_fail2 = next(n for n in cat_after_fail2["skill_graph"]["nodes"] if n["id"] == "D1")
                self.assertEqual(d1_fail2["level"], "待评估")

                # 2b. Simulate hard process crash BETWEEN progress.json write and session.json write (bypassing rollback!)
                def hard_crash_on_session(path, data):
                    if Path(path).name == f"{sid}.json":
                        raise BaseException("simulated SIGKILL before session write")
                    return real_atomic(path, data)

                ctx_code = ws.WorkspaceContext("code", self.root)
                snap = study.session(ctx_code, sid)
                with patch.object(ws, "atomic_json", side_effect=hard_crash_on_session):
                    with self.assertRaises(BaseException):
                        study._commit_session_and_progress(
                            ctx_code,
                            snap,
                            {"current_step_index": 6, "completed_steps": [*snap["completed_steps"], "d1-s6"]},
                            [
                                {"role": "user", "text": "ans", "help_choice": None, "step_index": 5, "step_id": "d1-s6"},
                                {"role": "assistant", "text": "ok", "verdict": "correct", "step_index": 6,
                                 "step_id": "d1-s6", "step_advanced": True, "step_used_help": False,
                                 "evidence_note": "uncommitted ghost", "date": "2026-12-20"},
                            ],
                        )
                # progress.json IS on disk with the uncommitted ahead state, while session.json is still at orig_rev
                prog_file = study._progress_path(ctx_code)
                self.assertTrue(prog_file.is_file())
                raw_ghost = json.loads(prog_file.read_text(encoding="utf-8"))
                self.assertIn("d1-s6", raw_ghost["nodes"]["D1"]["completed_steps"])
                # Re-reading through API/load_progress MUST reject mismatched fingerprint and NOT show d1-s6
                _, cat_after_crash = self._req(base + "/api/workspaces/code/courses")
                d1_crash = next(n for n in cat_after_crash["skill_graph"]["nodes"] if n["id"] == "D1")
                self.assertEqual(d1_crash["level"], "待评估")
                self.assertNotIn("d1-s6", d1_crash["completed_steps"])
                _, s_after_crash = self._req(f"{base}/api/workspaces/code/sessions?course=D1/main")
                s_crash_row = next(s for s in s_after_crash["sessions"] if s["session_id"] == sid)
                self.assertEqual(s_crash_row["revision"], orig_rev)

                # 3. Retry with original revision succeeds cleanly, single revision increment
                with patch.object(llm, "chat", return_value=reply):
                    _, r_retry = self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "payload['entry']['text']",
                        "help_choice": None,
                        "revision": orig_rev,
                        "config_revision": cfg_rev,
                    })
                    d_retry = self._poll(base, r_retry["task_id"])
                    self.assertEqual(d_retry["status"], "completed")
                    sess = d_retry["result"]["session"]
                    self.assertEqual(sess["revision"], orig_rev + 1)
                    self.assertEqual(sess["current_step_index"], 6)

                # 4. Delete progress.json (simulating restart/loss) -> rebuilt identically from sessions SoT
                prog_file = study._progress_path(ctx_code)
                self.assertTrue(prog_file.is_file())
                prog_file.unlink()
                _, cat_rebuilt = self._req(base + "/api/workspaces/code/courses")
                d1_rebuilt = next(n for n in cat_rebuilt["skill_graph"]["nodes"] if n["id"] == "D1")
                self.assertEqual(d1_rebuilt["level"], "L1")
                self.assertEqual(d1_rebuilt["independence"], "独立完成")
                self.assertIn("d1-s6", d1_rebuilt["completed_steps"])

                # 5. Stale revision chat rejected with 409 without mutating progress
                with self.assertRaises(HTTPError) as conflict_err:
                    self._req(f"{base}/api/workspaces/code/sessions/{sid}/chat", "POST", {
                        "message": "stale submit",
                        "help_choice": None,
                        "revision": orig_rev,
                        "config_revision": cfg_rev,
                    })
                self.assertEqual(conflict_err.exception.code, 409)
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
