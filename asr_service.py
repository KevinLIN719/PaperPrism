"""StudyOne local ASR manager: read-only reuse of LecturePipeline venv & Whisper models.

Hard guarantees:
- Strict 16kHz mono 16-bit PCM WAV validation with byte & duration caps.
- Bounded hotwords (count & total length).
- Single persistent worker process per active mode, bounded queue (429 on overflow).
- Runs worker with `-B` and `PYTHONDONTWRITEBYTECODE=1` in StudyOne's own temp dir.
- Single deadline propagated across queue, worker handshake, and inference; expired jobs skipped,
  hung workers killed & cleaned up immediately so busy/unload never wedge.
- Mode switch happens BEFORE writing the new job's temp WAV; each job owns & cleans its own WAV.
- Explicit mode selection (`turbo_gpu` vs `small_cpu`) without silent unexpected fallback.
"""
import base64
from dataclasses import dataclass, field
import io
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import uuid
import wave

ROOT = Path(__file__).resolve().parent
DEFAULT_EXTERNAL_ROOT = Path(os.environ.get("STUDYONE_ASR_ROOT") or r"D:\Projects\LecturePipeline")
TEMP_DIR = ROOT / "tmp" / "asr"

MAX_WAV_BYTES = 6 * 1024 * 1024
MIN_DURATION_S = 0.1
MAX_DURATION_S = 90.0
EXPECTED_RATE = 16000
EXPECTED_CHANNELS = 1
EXPECTED_SAMPWIDTH = 2

MAX_HOTWORDS = 24
MAX_HOTWORDS_CHARS = 400
MAX_QUEUE_DEPTH = 4
DEFAULT_IDLE_TIMEOUT_S = 600.0
REQUEST_TIMEOUT_S = 90.0

MODES = {
    "turbo_gpu": {"model": "turbo", "device": "cuda", "compute": "int8_float16", "label": "Large-v3-Turbo (RTX GPU)"},
    "small_cpu": {"model": "small", "device": "cpu", "compute": "int8", "label": "Small (CPU INT8)"},
}


class AsrError(RuntimeError):
    pass


class AsrBusy(AsrError):
    pass


class AsrUnavailable(AsrError):
    pass


@dataclass
class _WorkerHandle:
    proc: subprocess.Popen
    mode: str
    lines: queue.Queue = field(default_factory=queue.Queue)
    stderr_buf: list = field(default_factory=list)
    reader_out: threading.Thread | None = None
    reader_err: threading.Thread | None = None

    def alive(self) -> bool:
        return self.proc.poll() is None

    def read_line(self, deadline: float) -> str | None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("语音引擎响应超时")
        try:
            item = self.lines.get(timeout=remaining)
        except queue.Empty as exc:
            raise TimeoutError("语音引擎响应超时") from exc
        return item

    def stderr_text(self) -> str:
        return "".join(self.stderr_buf).strip()


@dataclass
class _AsrJob:
    wav_bytes: bytes
    duration_s: float
    mode: str
    language: str
    hotwords: str
    deadline: float
    done: threading.Event = field(default_factory=threading.Event)
    cancelled: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None
    error: Exception | None = None


def validate_wav(data: bytes) -> float:
    """Strictly validate 16kHz mono 16-bit PCM WAV bytes; return duration in seconds."""
    if not isinstance(data, (bytes, bytearray)) or len(data) <= 44:
        raise ValueError("音频数据为空或过短")
    if len(data) > MAX_WAV_BYTES:
        raise ValueError(f"音频体积超限（上限 {MAX_WAV_BYTES // (1024 * 1024)} MB）")
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            if wf.getcomptype() != "NONE":
                raise ValueError("仅支持未压缩 PCM WAV 音频")
            if wf.getnchannels() != EXPECTED_CHANNELS:
                raise ValueError("音频必须为单声道（1 channel）")
            if wf.getsampwidth() != EXPECTED_SAMPWIDTH:
                raise ValueError("音频必须为 16-bit PCM")
            rate = wf.getframerate()
            if rate != EXPECTED_RATE:
                raise ValueError(f"音频采样率必须为 {EXPECTED_RATE} Hz（当前 {rate} Hz）")
            frames = wf.getnframes()
            duration = frames / float(rate)
    except wave.Error as exc:
        raise ValueError(f"无效的 WAV 文件：{exc}") from exc
    if duration < MIN_DURATION_S:
        raise ValueError("录音过短，请多说几个字")
    if duration > MAX_DURATION_S:
        raise ValueError(f"录音时长超过上限（{int(MAX_DURATION_S)} 秒）")
    return round(duration, 3)


def sanitize_hotwords(raw) -> str:
    """Clamp hotwords list/string to bounded count and total character length."""
    if not raw:
        return ""
    if isinstance(raw, str):
        items = [part.strip() for part in raw.replace("，", ",").split(",")]
    elif isinstance(raw, list):
        items = [str(item).strip() for item in raw]
    else:
        raise ValueError("热词格式无效")
    cleaned = []
    seen = set()
    total = 0
    for item in items:
        item = "".join(ch for ch in item if ch >= " " and ch != "\x7f").strip()
        if not item:
            continue
        item = item[:48]
        key = item.lower()
        if key in seen:
            continue
        added_len = len(item) + (2 if cleaned else 0)
        if len(cleaned) >= MAX_HOTWORDS or total + added_len > MAX_HOTWORDS_CHARS:
            break
        seen.add(key)
        cleaned.append(item)
        total += added_len
    return ", ".join(cleaned)


def decode_wav_payload(payload: dict) -> tuple[bytes, float, str, str, str]:
    if not isinstance(payload, dict):
        raise ValueError("语音请求体无效")
    b64 = payload.get("wav_base64")
    if not isinstance(b64, str) or not b64.strip():
        raise ValueError("缺少 wav_base64 音频数据")
    if len(b64) > int(MAX_WAV_BYTES * 1.45):
        raise ValueError("音频编码体积超限")
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception as exc:
        raise ValueError("wav_base64 解码失败") from exc
    duration = validate_wav(raw)
    mode = payload.get("mode") or "turbo_gpu"
    if mode not in MODES:
        raise ValueError(f"不支持的语音模式：{mode}")
    language = str(payload.get("language") or "auto").strip().lower()
    if language not in ("auto", "zh", "en", "yue"):
        raise ValueError("不支持的语言选项")
    hotwords = sanitize_hotwords(payload.get("hotwords"))
    return raw, duration, mode, language, hotwords


class AsrService:
    def __init__(
        self,
        external_root: Path | None = None,
        temp_dir: Path | None = None,
        idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
        request_timeout_s: float = REQUEST_TIMEOUT_S,
        worker_script: Path | None = None,
    ):
        self.external_root = Path(external_root) if external_root else DEFAULT_EXTERNAL_ROOT
        self.temp_dir = Path(temp_dir) if temp_dir else TEMP_DIR
        self.idle_timeout_s = max(0.15, float(idle_timeout_s))
        self.request_timeout_s = max(0.15, float(request_timeout_s))
        self.worker_script = Path(worker_script) if worker_script else (ROOT / "asr_worker.py")

        self._lock = threading.RLock()
        self._worker: _WorkerHandle | None = None
        self._busy = False
        self._last_used = 0.0
        self._load_ms = 0
        self._idle_timer: threading.Timer | None = None
        self._queue: queue.Queue[_AsrJob] = queue.Queue(maxsize=MAX_QUEUE_DEPTH)

        # Clean any stale temp WAVs left over from an abrupt previous process exit.
        self._cleanup_orphan_wavs()

        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="studyone-asr-dispatch", daemon=True)
        self._dispatcher.start()

    def _python_exe(self) -> Path:
        return self.external_root / ".venv" / "Scripts" / "python.exe"

    def _model_dir(self, mode: str) -> Path:
        return self.external_root / "models" / MODES[mode]["model"]

    def _mode_available(self, mode: str) -> bool:
        py = self._python_exe()
        model_dir = self._model_dir(mode)
        return py.is_file() and (model_dir / "model.bin").is_file()

    def status(self) -> dict:
        with self._lock:
            alive = self._worker is not None and self._worker.alive()
            if not alive and self._worker is not None:
                self._terminate_handle(self._worker, graceful=False)
                self._worker = None
                self._load_ms = 0
            modes_info = {
                key: {**spec, "available": self._mode_available(key)}
                for key, spec in MODES.items()
            }
            return {
                "available": any(m["available"] for m in modes_info.values()),
                "external_root": str(self.external_root),
                "python_ready": self._python_exe().is_file(),
                "worker_running": alive,
                "active_mode": self._worker.mode if alive and self._worker else None,
                "busy": self._busy,
                "queue_size": self._queue.qsize(),
                "queue_limit": MAX_QUEUE_DEPTH,
                "idle_timeout_s": self.idle_timeout_s,
                "request_timeout_s": self.request_timeout_s,
                "load_ms": self._load_ms if alive else 0,
                "limits": {
                    "max_wav_bytes": MAX_WAV_BYTES,
                    "max_duration_s": MAX_DURATION_S,
                    "sample_rate": EXPECTED_RATE,
                    "channels": EXPECTED_CHANNELS,
                    "max_hotwords": MAX_HOTWORDS,
                    "max_hotwords_chars": MAX_HOTWORDS_CHARS,
                },
                "modes": modes_info,
            }

    def _cancel_timer_locked(self):
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _schedule_idle_unload_locked(self):
        self._cancel_timer_locked()
        if self._worker is None:
            return
        timer = threading.Timer(self.idle_timeout_s, self._idle_unload_callback)
        timer.daemon = True
        self._idle_timer = timer
        timer.start()

    def _idle_unload_callback(self):
        with self._lock:
            if self._busy or self._queue.qsize() > 0:
                self._schedule_idle_unload_locked()
                return
            if self._worker is None:
                return
            if time.monotonic() - self._last_used < self.idle_timeout_s - 0.05:
                self._schedule_idle_unload_locked()
                return
            self._shutdown_worker_locked(graceful=True)

    def _cleanup_orphan_wavs(self):
        if not self.temp_dir.is_dir():
            return
        for item in self.temp_dir.glob("asr_*.wav"):
            try:
                item.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _terminate_handle(handle: _WorkerHandle, graceful: bool = True):
        proc = handle.proc
        if graceful and proc.poll() is None and proc.stdin:
            try:
                proc.stdin.write(json.dumps({"cmd": "shutdown"}) + "\n")
                proc.stdin.flush()
                proc.wait(timeout=2.0)
            except Exception:
                pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                pass
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=1.5)
            except Exception:
                pass
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:
                pass

    def _shutdown_worker_locked(self, graceful: bool = True) -> bool:
        self._cancel_timer_locked()
        handle = self._worker
        self._worker = None
        self._load_ms = 0
        if handle is None:
            return False
        self._terminate_handle(handle, graceful=graceful)
        return True

    def unload(self) -> dict:
        with self._lock:
            if self._busy:
                return {"unloaded": False, "deferred": True, "reason": "语音转写正在进行，空闲后将自动释放显存"}
            stopped = self._shutdown_worker_locked(graceful=True)
            return {"unloaded": stopped, "deferred": False}

    def _spawn_worker(self, mode: str, deadline: float) -> _WorkerHandle:
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        spec = MODES[mode]
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        cmd = [
            str(self._python_exe()),
            "-B",
            str(self.worker_script),
            str(self._model_dir(mode)),
            spec["device"],
            spec["compute"],
            "6",
        ]
        proc = subprocess.Popen(
            cmd,
            cwd=str(self.temp_dir),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )
        handle = _WorkerHandle(proc=proc, mode=mode)

        def _pump_stdout():
            try:
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    handle.lines.put(raw_line)
            except Exception:
                pass
            finally:
                handle.lines.put(None)

        def _pump_stderr():
            try:
                assert proc.stderr is not None
                for chunk in proc.stderr:
                    if len(handle.stderr_buf) < 64:
                        handle.stderr_buf.append(chunk)
            except Exception:
                pass

        handle.reader_out = threading.Thread(target=_pump_stdout, name="studyone-asr-stdout", daemon=True)
        handle.reader_err = threading.Thread(target=_pump_stderr, name="studyone-asr-stderr", daemon=True)
        handle.reader_out.start()
        handle.reader_err.start()

        try:
            line = handle.read_line(deadline)
        except TimeoutError as exc:
            self._terminate_handle(handle, graceful=False)
            raise AsrError("语音引擎启动握手超时，已清理进程") from exc

        if not line:
            self._terminate_handle(handle, graceful=False)
            err = handle.stderr_text()
            raise AsrError(f"语音引擎启动失败：{err or '无输出'}")
        try:
            ready = json.loads(line)
        except json.JSONDecodeError as exc:
            self._terminate_handle(handle, graceful=False)
            raise AsrError(f"语音引擎握手异常：{line[:200]}") from exc
        if not ready.get("ok"):
            self._terminate_handle(handle, graceful=False)
            raise AsrError(f"语音引擎初始化失败：{ready.get('error', '未知错误')}")

        with self._lock:
            self._worker = handle
            self._load_ms = int(ready.get("load_ms") or 0)
        return handle

    def _ensure_worker(self, mode: str, deadline: float) -> tuple[_WorkerHandle, bool]:
        if not self._mode_available(mode):
            raise AsrUnavailable(f"本地语音引擎不可用：未找到 {MODES[mode]['label']} 所需环境或模型")
        with self._lock:
            if self._worker is not None and self._worker.alive() and self._worker.mode == mode:
                return self._worker, False
            # Mode switch or dead worker -> shut down old worker BEFORE spawning new one
            if self._worker is not None:
                self._shutdown_worker_locked(graceful=True)
        # Spawn outside _lock so status() / diagnostics never block during model load
        handle = self._spawn_worker(mode, deadline)
        return handle, True

    def _run_job(self, job: _AsrJob) -> dict:
        if job.cancelled.is_set() or time.monotonic() >= job.deadline:
            raise AsrError("语音识别排队超时")

        t_total = time.perf_counter()
        wav_file: Path | None = None
        with self._lock:
            self._busy = True
            self._cancel_timer_locked()
        try:
            # 1. Ensure/switch worker FIRST before writing this job's temp WAV
            handle, cold_start = self._ensure_worker(job.mode, job.deadline)
            if job.cancelled.is_set() or time.monotonic() >= job.deadline:
                raise AsrError("语音识别超时")

            # 2. Write job-owned temp WAV after mode switch is settled
            self.temp_dir.mkdir(parents=True, exist_ok=True)
            wav_file = self.temp_dir / f"asr_{uuid.uuid4().hex}.wav"
            wav_file.write_bytes(job.wav_bytes)

            initial_prompt = f"技术词汇参考：{job.hotwords}" if job.hotwords else ""
            req = {
                "cmd": "transcribe",
                "wav_path": str(wav_file),
                "language": None if job.language == "auto" else job.language,
                "hotwords": job.hotwords,
                "initial_prompt": initial_prompt,
            }
            assert handle.proc.stdin is not None
            handle.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            handle.proc.stdin.flush()

            try:
                line = handle.read_line(job.deadline)
            except TimeoutError as exc:
                with self._lock:
                    if self._worker is handle:
                        self._shutdown_worker_locked(graceful=False)
                    else:
                        self._terminate_handle(handle, graceful=False)
                raise AsrError("语音识别超时，已回收失效引擎") from exc

            if not line:
                with self._lock:
                    if self._worker is handle:
                        self._shutdown_worker_locked(graceful=False)
                    else:
                        self._terminate_handle(handle, graceful=False)
                raise AsrError("语音引擎意外中断，已清理缓存，请重试一次")

            resp = json.loads(line)
            if not resp.get("ok"):
                raise AsrError(resp.get("error") or "语音识别失败")

            spec = MODES[job.mode]
            return {
                "text": resp.get("text", ""),
                "language": resp.get("language", ""),
                "language_probability": resp.get("language_probability", 0.0),
                "duration_s": job.duration_s,
                "elapsed_ms": int((time.perf_counter() - t_total) * 1000),
                "infer_ms": int(resp.get("elapsed_ms") or 0),
                "load_ms": self._load_ms if cold_start else 0,
                "cold_start": cold_start,
                "mode": job.mode,
                "model": spec["model"],
                "device": spec["device"],
                "compute": spec["compute"],
                "hotwords_used": bool(job.hotwords),
            }
        except AsrError:
            raise
        except Exception as exc:
            with self._lock:
                self._shutdown_worker_locked(graceful=False)
            raise AsrError(f"语音引擎执行异常：{exc}") from exc
        finally:
            if wav_file is not None:
                try:
                    wav_file.unlink(missing_ok=True)
                except OSError:
                    pass
            with self._lock:
                self._busy = False
                self._last_used = time.monotonic()
                self._schedule_idle_unload_locked()

    def _dispatch_loop(self):
        while True:
            job = self._queue.get()
            try:
                if job.cancelled.is_set() or time.monotonic() >= job.deadline:
                    job.error = AsrError("语音识别排队超时")
                else:
                    job.result = self._run_job(job)
            except Exception as exc:
                job.error = exc
            finally:
                job.done.set()
                self._queue.task_done()

    def transcribe(self, payload: dict, *, timeout_s: float | None = None) -> dict:
        raw, duration_s, mode, language, hotwords = decode_wav_payload(payload)
        if not self._mode_available(mode):
            raise AsrUnavailable(f"本地语音模式 {mode} 不可用，请检查 LecturePipeline 模型或切换其他模式")
        budget = self.request_timeout_s if timeout_s is None else min(self.request_timeout_s, max(0.05, float(timeout_s)))
        deadline = time.monotonic() + budget
        job = _AsrJob(
            wav_bytes=raw,
            duration_s=duration_s,
            mode=mode,
            language=language,
            hotwords=hotwords,
            deadline=deadline,
        )
        try:
            self._queue.put_nowait(job)
        except queue.Full as exc:
            raise AsrBusy("语音识别队列已满，请稍后再试") from exc

        # Wait slightly past worker deadline so worker finishes terminating & cleaning up before we return.
        wait_budget = max(0.1, deadline - time.monotonic()) + 2.5
        if not job.done.wait(timeout=wait_budget):
            job.cancelled.set()
            raise AsrError("语音识别超时")
        if job.error is not None:
            raise job.error
        assert job.result is not None
        return job.result


_SERVICE: AsrService | None = None
_SERVICE_LOCK = threading.Lock()


def service() -> AsrService:
    global _SERVICE
    with _SERVICE_LOCK:
        if _SERVICE is None:
            _SERVICE = AsrService()
        return _SERVICE
