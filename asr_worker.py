"""Persistent local ASR worker spawned by StudyOne using LecturePipeline's read-only venv & models.

Runs with `-B` and `PYTHONDONTWRITEBYTECODE=1` in StudyOne's own temp directory so
nothing is ever written into LecturePipeline.
Protocol: one JSON line per request on stdin, one JSON line per response on stdout.
"""
import json
import os
from pathlib import Path
import site
import sys
import time

_DLL_HANDLES = []


def _setup_nvidia_dlls():
    if os.name != "nt" or _DLL_HANDLES:
        return
    paths = []
    for prefix in site.getsitepackages():
        for directory in Path(prefix).glob("nvidia/*/bin"):
            if directory.is_dir():
                try:
                    _DLL_HANDLES.append(os.add_dll_directory(str(directory)))
                    paths.append(str(directory))
                except OSError:
                    pass
    if paths:
        os.environ["PATH"] = os.pathsep.join([*paths, os.environ.get("PATH", "")])


def _emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    if len(sys.argv) < 4:
        _emit({"ok": False, "error": "usage: asr_worker.py <model_dir> <device> <compute> [threads]"})
        return 2

    model_dir = sys.argv[1]
    device = sys.argv[2]
    compute = sys.argv[3]
    threads = int(sys.argv[4]) if len(sys.argv) > 4 else 6

    t0 = time.perf_counter()
    try:
        if device == "cuda":
            _setup_nvidia_dlls()
        from faster_whisper import WhisperModel
        engine = WhisperModel(
            model_dir,
            device=device,
            compute_type=compute,
            cpu_threads=threads,
            local_files_only=True,
        )
        load_ms = int((time.perf_counter() - t0) * 1000)
        _emit({"ok": True, "event": "ready", "device": device, "compute": compute, "load_ms": load_ms})
    except Exception as exc:
        _emit({"ok": False, "event": "init_error", "error": f"{type(exc).__name__}: {exc}"})
        return 1

    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            _emit({"ok": False, "error": f"invalid request json: {exc}"})
            continue
        cmd = req.get("cmd")
        if cmd == "shutdown":
            _emit({"ok": True, "event": "bye"})
            return 0
        if cmd == "ping":
            _emit({"ok": True, "event": "pong"})
            continue
        if cmd != "transcribe":
            _emit({"ok": False, "error": f"unknown cmd: {cmd}"})
            continue

        wav_path = req.get("wav_path") or ""
        language = req.get("language") or None
        hotwords = req.get("hotwords") or ""
        initial_prompt = req.get("initial_prompt") or ""
        t_req = time.perf_counter()
        try:
            kwargs = {
                "task": "transcribe",
                "beam_size": 5,
                "temperature": 0.0,
                "vad_filter": True,
                "condition_on_previous_text": False,
                "vad_parameters": {"min_silence_duration_ms": 450, "speech_pad_ms": 200},
            }
            if language and language != "auto":
                kwargs["language"] = language
            if hotwords:
                kwargs["hotwords"] = hotwords
            if initial_prompt:
                kwargs["initial_prompt"] = initial_prompt
            segments, info = engine.transcribe(wav_path, **kwargs)
            parts = []
            for seg in segments:
                piece = (seg.text or "").strip()
                if piece:
                    parts.append(piece)
            text = " ".join(parts).strip()
            elapsed_ms = int((time.perf_counter() - t_req) * 1000)
            _emit({
                "ok": True,
                "text": text,
                "language": getattr(info, "language", "") or "",
                "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
                "elapsed_ms": elapsed_ms,
            })
        except Exception as exc:
            _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
