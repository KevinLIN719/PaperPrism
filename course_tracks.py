"""Versioned course tracks and read-only media assets for the local Tutor."""
import codecs
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import time
from uuid import uuid4

from workspace_store import LOCK, atomic_json

BUILTIN = "studyone-code"
CHUNK = 256 * 1024
LIMITS = {"pdf": 100 * 1024**2, "transcript": 20 * 1024**2, "video": 2 * 1024**3}
QUOTA = 5 * 1024**3
SUFFIXES = {"pdf": {".pdf"}, "transcript": {".md", ".txt"},
            "video": {".mp4", ".mov", ".mkv", ".webm"}}
PUBLIC_ASSET = ("asset_id", "track_id", "kind", "source_type", "display_name", "size_bytes",
                "asset_version", "duration_s", "video_codec", "audio_codec", "browser_playable",
                "status", "created_at")
_RESERVED_BYTES = {}
_UPLOAD_PREFIX = ".m1a-upload-"


class CourseError(ValueError):
    def __init__(self, message, status=400, code="invalid_request"):
        super().__init__(message)
        self.status = status
        self.code = code


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def identifier(value, pattern=r"[a-z0-9][a-z0-9-]{1,40}"):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise CourseError("编号无效")
    return value


def text_field(value, limit, *, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise CourseError("文本字段无效")
    return value.strip()


def within(path, root):
    return path == root or root in path.parents


def protected(root):
    return [root / name for name in (
        ".env", "settings.json", "store", "papers", "docs/tutor", "docs/learning",
        "data/workspaces/literature", "data/workspaces/books"
    )] + ([Path("D:/Projects/LecturePipeline")] if os.name == "nt" else [])


def local_path(raw):
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise CourseError("本机路径无效")
    path = Path(raw)
    if not path.is_absolute() or ".." in path.parts or raw.startswith(("\\\\", "//")):
        raise CourseError("须提供本机绝对路径")
    if os.name == "nt":
        import ctypes
        if (not re.fullmatch(r"[A-Za-z]:", path.drive) or ":" in raw[2:]
                or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3):
            raise CourseError("仅允许本机固定磁盘路径")
        if any(part.endswith((" ", ".")) for part in path.parts[1:]):
            raise CourseError("路径组件无效")
    return path


def check_components(path):
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise CourseError("路径包含链接或重解析点", 403, "reparse_point")
    return info


def validate_roots(values, root):
    if not isinstance(values, list) or len(values) > 50:
        raise CourseError("课程根目录须为路径数组")
    result = []
    for value in values:
        path = local_path(value)
        try:
            info = check_components(path)
        except OSError:
            raise CourseError("课程根目录不存在") from None
        if not stat.S_ISDIR(info.st_mode):
            raise CourseError("课程根目录须为真实目录")
        path = path.resolve()
        if any(within(path, item) or within(item, path) for item in protected(root)):
            raise CourseError("课程根目录与受保护路径重叠", 403, "protected_root")
        if path not in result:
            result.append(path)
    return [str(path) for path in result]


def _opened_path(file):
    if os.name != "nt":
        # Linux test/runtime support resolves the open descriptor, independent of the input path.
        fd_path = Path(f"/proc/self/fd/{file.fileno()}")
        if fd_path.is_symlink():
            return Path(os.readlink(fd_path))
        raise CourseError("当前平台无法校验打开的文件路径", 403, "identity_unavailable")
    import ctypes
    from ctypes import wintypes
    import msvcrt
    get_path = ctypes.windll.kernel32.GetFinalPathNameByHandleW
    get_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    get_path.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    length = get_path(msvcrt.get_osfhandle(file.fileno()), buffer, len(buffer), 0)
    if not 0 < length < len(buffer) or not buffer.value.startswith("\\\\?\\"):
        raise CourseError("无法核对文件句柄", 403, "identity_unavailable")
    return local_path(buffer.value[4:])


def file_identity(file):
    info = os.fstat(file.fileno())
    if not stat.S_ISREG(info.st_mode):
        raise CourseError("仅允许普通文件", 403, "invalid_file")
    volume, index, size, links = info.st_dev, info.st_ino, info.st_size, info.st_nlink
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        import msvcrt

        class FileInfo(ctypes.Structure):
            _fields_ = [("attributes", wintypes.DWORD), ("created", wintypes.FILETIME),
                        ("accessed", wintypes.FILETIME), ("written", wintypes.FILETIME),
                        *[(key, wintypes.DWORD) for key in (
                            "volume", "size_high", "size_low", "links", "index_high", "index_low")]]

        result = FileInfo()
        query = ctypes.windll.kernel32.GetFileInformationByHandle
        query.argtypes = (wintypes.HANDLE, ctypes.POINTER(FileInfo))
        query.restype = wintypes.BOOL
        if not query(msvcrt.get_osfhandle(file.fileno()), ctypes.byref(result)) or result.attributes & 0x400:
            raise CourseError("无法核对普通文件句柄", 403, "identity_unavailable")
        volume, index = result.volume, (result.index_high << 32) | result.index_low
        size, links = (result.size_high << 32) | result.size_low, result.links
    return {"volume_serial": volume, "file_index": index, "size_bytes": size,
            "mtime_ns": info.st_mtime_ns, "links": links}


def fingerprint(file, size):
    file.seek(0)
    digest = hashlib.sha256(file.read(65536))
    file.seek(max(0, size - 65536))
    digest.update(file.read(65536))
    file.seek(0)
    return digest.hexdigest()


def _atoms(file, start, end):
    for _ in range(10000):
        if end - start < 8:
            return
        file.seek(start)
        size, tag = struct.unpack(">I4s", file.read(8))
        header = 8
        if size == 1:
            size, = struct.unpack(">Q", file.read(8))
            header = 16
        elif size == 0:
            size = end - start
        if size < header or size > end - start:
            raise ValueError("invalid MP4 atom")
        yield tag, start + header, start + size
        start += size
    raise ValueError("MP4 atom budget exceeded")


def _media_info(file, size):
    result = dict(duration_s=None, video_codec="unknown", audio_codec="unknown", browser_playable=None)
    try:
        movie = next((box for box in _atoms(file, 0, size) if box[0] == b"moov"), None)
        if not movie:
            return result
        audio, video = [], []
        duration = None
        containers = {b"trak", b"mdia", b"minf", b"stbl"}

        def inspect(start, end):
            nonlocal duration
            for tag, body, stop in _atoms(file, start, end):
                if tag in containers:
                    inspect(body, stop)
                elif tag == b"mvhd":
                    file.seek(body)
                    data = file.read(min(32, stop - body))
                    if data[:1] == b"\0":
                        scale, ticks = struct.unpack_from(">II", data, 12)
                    elif data[:1] == b"\1":
                        scale, ticks = struct.unpack_from(">IQ", data, 20)
                    else:
                        continue
                    duration = ticks / scale if scale and ticks not in (2**32-1, 2**64-1) else None
                elif tag == b"stsd" and stop - body >= 8:
                    for codec, _, _ in _atoms(file, body + 8, stop):
                        if codec in (b"avc1", b"avc3", b"hvc1", b"hev1", b"vp09", b"av01", b"mp4v"):
                            video.append(codec.decode("ascii"))
                        if codec in (b"mp4a", b"ac-3", b"ec-3", b"Opus", b"alac"):
                            audio.append(codec.decode("ascii"))

        inspect(movie[1], movie[2])
        if duration is not None and video:
            result.update(duration_s=duration, video_codec=video[0],
                          audio_codec=audio[0] if audio else None,
                          browser_playable=video[0] in ("avc1", "avc3") and (not audio or audio[0] == "mp4a"))
    except (ValueError, struct.error):
        pass
    finally:
        file.seek(0)
    return result


def byte_range(header, size):
    match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", header or "", re.ASCII)
    if not match or not any(match.groups()):
        return 200, 0, size
    first, last = match.groups()
    if first:
        start = int(first)
        if last and int(last) < start:
            return 200, 0, size
        end = min(int(last) + 1, size) if last else size
    else:
        start, end = max(0, size - int(last)), size
    return (206, start, end) if start < end else (416, 0, 0)


def public_asset(row):
    return {key: row.get(key) for key in PUBLIC_ASSET}


class CourseTrack:
    def __init__(self, context, track_id, *, existing=True):
        self.context = context
        self.track_id = identifier(track_id)
        if track_id == BUILTIN:
            raise CourseError("内置课程空间不支持此操作")
        self.state = context.isolated(context.state / "tracks" / track_id)
        self.uploads = context.isolated(context.root / "data/workspaces/code/tracks" / track_id / "uploads")
        if existing and not self.state.joinpath("track.json").is_file():
            raise CourseError("课程空间不存在", 404, "track_missing")

    def isolated(self, path):
        return self.context.isolated(path)

    @classmethod
    def create(cls, context, payload):
        track = cls(context, payload.get("track_id"), existing=False)
        row = dict(track_id=track.track_id, title=text_field(payload.get("title"), 200, required=True),
                   summary=text_field(payload.get("summary", ""), 2000),
                   branch_id=text_field(payload.get("branch_id") or "", 100) or None,
                   created_at=time.time())
        with LOCK:
            if (track.state / "track.json").exists():
                raise CourseError("课程空间已存在", 409, "track_exists")
            atomic_json(track.state / "track.json", row)
        return track.summary()

    def lecture(self, lec_id):
        return self.context.isolated(self.state / "lectures" / identifier(lec_id))

    @contextmanager
    def release(self, release_id=None):
        # Publication snapshots are retained. No reader or saved session can race reclamation.
        with LOCK:
            pointer = read_json(self.state / "release.json")
            selected = release_id or (pointer or {}).get("release_id")
            if selected is None:
                yield {}, {}, {"nodes": [], "edges": []}
                return
            base = self.state / "releases" / identifier(selected, r"[a-f0-9]{32}")
            manifest = read_json(self.context.isolated(base / "manifest.json"))
            graph = read_json(self.context.isolated(base / "graph.json"))
            if manifest is None or graph is None:
                raise CourseError("课程发布版本不存在", 404, "release_missing")
        yield {"release_id": selected}, manifest, graph

    def summary(self):
        meta = read_json(self.state / "track.json")
        with self.release() as (pointer, _, graph):
            return {**meta, "builtin": False, "lecture_count": len(self.lectures()),
                    "node_count": len(graph["nodes"]), "release_id": pointer.get("release_id")}

    def lectures(self):
        return [row for path in sorted((self.state / "lectures").glob("*/manifest.json"))
                if (row := read_json(self.context.isolated(path)))]

    def assets(self):
        return read_json(self.state / "assets.json", {})

    def asset(self, aid, kind=None):
        row = self.assets().get(identifier(aid, r"[a-f0-9]{32}"))
        if row is None or (kind and row["kind"] != kind):
            raise CourseError("资产不存在", 404, "asset_missing")
        return row

    def blob_path(self, aid):
        return self.context.isolated(self.uploads / aid / "asset")

    @contextmanager
    def external(self, raw, *, registered=False):
        import llm
        path = local_path(raw)

        def authorize(candidate):
            if any(within(candidate, item) for item in protected(self.context.root)):
                raise CourseError("课程文件属于受保护路径", 403, "protected_asset")
            if not any(within(candidate, Path(root)) for root in llm.authorized_course_roots()):
                code = "asset_root_revoked" if registered else "asset_root_required"
                raise CourseError("课程目录未授权", 403, code)

        authorize(path)
        try:
            before = check_components(path)
            if not stat.S_ISREG(before.st_mode):
                raise CourseError("仅允许普通文件", 403, "invalid_file")
            file = path.open("rb")
        except OSError:
            raise CourseError("课程文件不可用", 404, "asset_missing") from None
        with file:
            actual = _opened_path(file)
            authorize(actual)
            if actual != path.resolve() or check_components(actual).st_ino != os.fstat(file.fileno()).st_ino:
                raise CourseError("课程文件身份已变化", 409, "asset_identity_changed")
            identity = file_identity(file)
            if identity["links"] != 1:
                raise CourseError("课程文件存在硬链接", 409 if registered else 403,
                                  "asset_identity_changed" if registered else "hardlink_rejected")
            yield file, identity

    @contextmanager
    def resolve_track_asset(self, aid, kind=None):
        row = self.asset(aid, kind)
        if row["source_type"] == "linked":
            with self.external(row["source_path"], registered=True) as (file, ident):
                if any(ident[key] != row[key] for key in ("volume_serial", "file_index")):
                    raise CourseError("课程文件身份已变化", 409, "asset_identity_changed")
                if (any(ident[key] != row[key] for key in ("size_bytes", "mtime_ns"))
                        or fingerprint(file, ident["size_bytes"]) != row["asset_version"]):
                    raise CourseError("课程文件内容已变化", 409, "asset_changed")
                yield row, file
        else:
            path = self.blob_path(aid)
            try:
                file = path.open("rb")
            except OSError:
                raise CourseError("课程文件不可用", 404, "asset_missing") from None
            with file:
                yield row, file

    def _metadata(self, kind, name, source, size):
        return dict(asset_id=uuid4().hex, track_id=self.track_id, kind=kind, display_name=name,
                    source_type=source, size_bytes=size, status="ready", created_at=time.time())

    def _filename(self, kind, name):
        if not isinstance(kind, str) or kind not in SUFFIXES:
            raise CourseError("资产类型无效")
        name = text_field(name, 240, required=True)
        if Path(name).suffix.lower() not in SUFFIXES[kind] or re.search(r"[/\\:\x00-\x1f]", name):
            raise CourseError("资产文件名无效")
        return name

    def link(self, payload):
        raw, kind = payload.get("path"), payload.get("kind")
        path = local_path(raw)
        self._filename(kind, path.name)
        name = text_field(payload.get("display_name", path.name), 240, required=True)
        if re.search(r"[/\\:\x00-\x1f]", name):
            raise CourseError("资产显示名无效")
        with self.external(raw) as (file, ident):
            if kind != "video":
                return self.upload(kind, path.name, file, ident["size_bytes"],
                                   display_name=name, snapshot=True, identity=ident)
            row = self._metadata(kind, name, "linked", ident["size_bytes"])
            row.update(source_name=path.name, suffix=path.suffix.lower())
            row.update(ident, source_path=str(path), asset_version=fingerprint(file, ident["size_bytes"]))
            row.update(_media_info(file, ident["size_bytes"]))
            with LOCK:
                rows = self.assets()
                for old in rows.values():
                    if (old["kind"] == kind and old["source_type"] == "linked"
                            and all(old[key] == row[key] for key in (
                                "volume_serial", "file_index", "asset_version", "size_bytes", "mtime_ns"))):
                        return public_asset(old)
                rows[row["asset_id"]] = row
                atomic_json(self.state / "assets.json", rows)
            return public_asset(row)

    def upload(self, kind, name, stream, size, *, display_name=None, snapshot=False, identity=None):
        import pymupdf
        name = self._filename(kind, name)
        if not 0 < size <= LIMITS[kind]:
            raise CourseError("资产字节数超限", 413, "asset_too_large")
        row = self._metadata(kind, display_name or name, "snapshot" if snapshot else "upload", size)
        row.update(source_name=name, suffix=Path(name).suffix.lower())
        self.uploads.mkdir(parents=True, exist_ok=True)
        target = self.blob_path(row["asset_id"])
        temporary = None
        digest = hashlib.sha256()
        decoder = codecs.getincrementaldecoder("utf-8-sig")() if kind == "transcript" else None
        with LOCK:
            reserved = _RESERVED_BYTES.get(self.state, 0)
            used = sum(old["size_bytes"] for old in self.assets().values() if old["source_type"] != "linked")
            if used + reserved + size > QUOTA:
                raise CourseError("课程空间磁盘配额不足", 413, "track_quota")
            _RESERVED_BYTES[self.state] = reserved + size
        try:
            with tempfile.NamedTemporaryFile(dir=self.uploads, prefix=_UPLOAD_PREFIX, delete=False) as output:
                temporary = Path(output.name)
                remaining = size
                while remaining:
                    data = stream.read(min(CHUNK, remaining))
                    if not data:
                        raise CourseError("上传中断", 400, "upload_incomplete")
                    if decoder:
                        decoder.decode(data, final=len(data) == remaining)
                    digest.update(data)
                    output.write(data)
                    remaining -= len(data)
                output.flush()
                os.fsync(output.fileno())
            if identity is not None and file_identity(stream) != identity:
                raise CourseError("课程文件在复制期间已变化", 409, "asset_changed")
            row["asset_version"] = digest.hexdigest()
            if kind == "pdf":
                try:
                    with pymupdf.open(temporary, filetype="pdf") as doc:
                        if doc.needs_pass or not doc.page_count or doc.is_repaired:
                            raise ValueError("invalid PDF")
                except (ValueError, RuntimeError):
                    raise CourseError("PDF 损坏或需要密码") from None
            if kind == "video":
                with temporary.open("rb") as file:
                    prefix = file.read(12)
                    if (prefix[4:8] not in (b"ftyp", b"moov", b"mdat", b"wide", b"free")
                            and not prefix.startswith(b"\x1a\x45\xdf\xa3")):
                        raise CourseError("无法识别视频容器")
                    row.update(_media_info(file, size))
            with LOCK:
                rows = self.assets()
                for old in rows.values():
                    if (old["source_type"] == row["source_type"] and old["kind"] == kind
                            and old["asset_version"] == row["asset_version"]):
                        return public_asset(old)
                target.parent.mkdir()
                os.replace(temporary, target)
                rows[row["asset_id"]] = row
                try:
                    atomic_json(self.state / "assets.json", rows)
                except OSError:
                    target.unlink()
                    target.parent.rmdir()
                    raise
            return public_asset(row)
        finally:
            try:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            finally:
                with LOCK:
                    _RESERVED_BYTES[self.state] -= size
                    if not _RESERVED_BYTES[self.state]:
                        del _RESERVED_BYTES[self.state]

    def delete_asset(self, aid):
        with LOCK:
            row = self.asset(aid)
            if row["source_type"] != "linked":
                if any(aid in lecture.get("asset_ids", []) for lecture in self.lectures()):
                    raise CourseError("资产仍被课程引用", 409, "asset_in_use")
            rows = self.assets()
            del rows[aid]
            atomic_json(self.state / "assets.json", rows)
            if row["source_type"] != "linked":
                path = self.blob_path(aid)
                try:
                    path.unlink(missing_ok=True)
                    if path.parent.exists():
                        path.parent.rmdir()
                except OSError:
                    # Re-establish the catalog entry if the file is still in use.
                    if path.exists():
                        atomic_json(self.state / "assets.json", {**rows, aid: row})
                        raise
        return {"deleted": True, "asset_id": aid}

    def page(self, aid, page, output, dpi):
        import pymupdf
        if output not in ("png", "text") or not 72 <= dpi <= 240 or page < 1:
            raise CourseError("课件页参数无效")
        row = self.asset(aid, "pdf")
        with self.resolve_track_asset(aid, "pdf") as (_, file):
            # This path refers to an application-owned immutable snapshot, never to a linked file.
            with pymupdf.open(file.name, filetype="pdf") as pdf:
                if page > pdf.page_count:
                    raise CourseError("课件页不存在", 404, "page_missing")
                if output == "text":
                    return pdf[page - 1].get_text().encode("utf-8"), "text/plain; charset=utf-8"
                cache = self.context.isolated(self.state / "caches/pages" / row["asset_version"] / f"{page}-{dpi}.png")
                if cache.is_file():
                    return cache.read_bytes(), "image/png"
                target = pdf[page - 1]
                if target.rect.width * target.rect.height * (dpi / 72)**2 > 25_000_000:
                    raise CourseError("课件页图超过渲染尺寸上限", 413, "page_too_large")
                content = target.get_pixmap(dpi=dpi, alpha=False).tobytes("png")
        with LOCK:
            cache.parent.mkdir(parents=True, exist_ok=True)
            if not cache.exists():
                with tempfile.NamedTemporaryFile(dir=cache.parent, delete=False) as stream:
                    staging = Path(stream.name)
                    stream.write(content)
                try:
                    os.replace(staging, cache)
                finally:
                    staging.unlink(missing_ok=True)
        return content, "image/png"


def tracks(context, builtin_count):
    base = context.isolated(context.state / "tracks")
    result = [{"track_id": BUILTIN, "title": "StudyOne 代码框架", "summary": "", "builtin": True,
               "lecture_count": 0, "node_count": builtin_count, "release_id": None, "created_at": None}]
    for path in sorted(base.glob("*/track.json")):
        result.append(CourseTrack(context, path.parent.name).summary())
    return result


def recover_staged_uploads(context):
    """Remove only M1a staging files before accepting any HTTP connections."""
    base = context.isolated(context.root / "data/workspaces/code/tracks")
    for raw in base.glob(f"*/uploads/{_UPLOAD_PREFIX}*"):
        if raw.is_symlink():
            continue
        path = context.isolated(raw)
        if path.is_file():
            path.unlink()


def _detect_kind(suffix):
    low = suffix.lower()
    for kind, allowed in SUFFIXES.items():
        if low in allowed:
            return kind
    return None


def _resolve_pairing_file(raw, base_dir, anchor_root, protected_items):
    raw = str(raw or "").strip()
    if not raw or raw.startswith(("\\\\", "//")):
        return None
    md_link = re.fullmatch(r"\[[^\]]+\]\(([^)]+)\)", raw)
    rel = md_link[1].strip() if md_link else raw
    if not rel or ":" in rel or rel.startswith(("/", "\\")):
        return None
    candidate = base_dir / rel
    try:
        info = check_components(candidate)
        if not stat.S_ISREG(info.st_mode):
            return None
        resolved = candidate.resolve()
    except (OSError, CourseError):
        return None
    if not within(resolved, anchor_root) or any(within(resolved, item) for item in protected_items):
        return None
    return resolved


def _quick_lectures(directory, anchor_root, protected_items):
    candidates = [
        (directory / "AI_Ready" / "课件配对说明.md", directory / "AI_Ready", directory),
        (directory / "课件配对说明.md", directory, directory.parent),
    ]
    results = []
    for table_file, md_dir, course_root in candidates:
        try:
            info = check_components(table_file)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 256 * 1024:
                continue
            resolved_table = table_file.resolve()
            if not within(resolved_table, anchor_root) or any(within(resolved_table, item) for item in protected_items):
                continue
            text = resolved_table.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError, CourseError):
            continue
        for line in text.splitlines():
            if not line.startswith("|") or line.count("|") < 4:
                continue
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) < 3 or cells[0].startswith(("---", "逐字稿")):
                continue
            t_path = _resolve_pairing_file(cells[0], md_dir, anchor_root, protected_items)
            v_path = _resolve_pairing_file(cells[1], course_root, anchor_root, protected_items)
            p_path = _resolve_pairing_file(cells[2], course_root, anchor_root, protected_items)
            if not (t_path and p_path):
                continue
            title = re.sub(r"\.(md|txt)$", "", t_path.name, flags=re.IGNORECASE)
            p_path = _prefer_specific_pdf(p_path, title, anchor_root, protected_items)
            results.append({
                "course": course_root.name or directory.name,
                "title": title,
                "transcript_path": str(t_path),
                "pdf_path": str(p_path),
                "video_path": str(v_path) if v_path else None,
            })
            if len(results) >= 50:
                return results
        if results:
            return results
    return results


_LEC_NUM_RE = re.compile(
    r"(?:lecture|lec|lesson|week|wk|topic|chapter|chap|ch|unit|lab|第)\s*[_-]?\s*0*(\d{1,3})",
    re.IGNORECASE,
)
_COMBINED_PDF_RE = re.compile(r"(to\d|all|full|complete|合集|汇总|\d+[-_]\d+)", re.IGNORECASE)


def _prefer_specific_pdf(pdf_path, title, anchor_root, protected_items):
    """When pairing points to a combined multi-topic PDF, prefer a dedicated same-number PDF if present."""
    if not pdf_path or not _COMBINED_PDF_RE.search(pdf_path.stem):
        return pdf_path
    key = _lecture_match_key(title)
    if not key or key[0] != "num":
        return pdf_path
    try:
        with os.scandir(pdf_path.parent) as entries:
            ordered = sorted(entries, key=lambda e: e.name.casefold())
    except OSError:
        return pdf_path
    for entry in ordered:
        if entry.name.startswith("."):
            continue
        try:
            st = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            candidate = Path(entry.path).resolve()
            if candidate.suffix.lower() != ".pdf" or _COMBINED_PDF_RE.search(candidate.stem):
                continue
            if not within(candidate, anchor_root) or any(within(candidate, item) for item in protected_items):
                continue
            if _lecture_match_key(candidate.name) == key:
                return candidate
        except OSError:
            continue
    return pdf_path


def _lecture_match_key(name):
    stem = Path(name).stem
    match = _LEC_NUM_RE.search(stem)
    if match:
        return ("num", int(match[1]))
    norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", stem.lower())
    return ("stem", norm) if norm else None


def _auto_match_lectures(directory, anchor_root, protected_items):
    """Zero-config heuristic pairing of PDF / transcript / video files without requiring a Markdown table."""
    buckets = {"pdf": [], "transcript": [], "video": []}
    stack = [(directory, 0)]
    scanned = 0
    while stack and scanned < 400:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as entries:
                ordered = sorted(entries, key=lambda e: e.name.casefold())
        except OSError:
            continue
        for entry in ordered:
            if scanned >= 400:
                break
            scanned += 1
            if entry.name.startswith("."):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                    continue
                resolved = Path(entry.path).resolve()
                if not within(resolved, anchor_root) or any(within(resolved, item) for item in protected_items):
                    continue
                if stat.S_ISDIR(st.st_mode):
                    if depth < 3 and entry.name not in (".git", ".venv", "__pycache__", "node_modules"):
                        stack.append((resolved, depth + 1))
                elif stat.S_ISREG(st.st_mode):
                    kind = _detect_kind(resolved.suffix)
                    if not kind:
                        continue
                    low = entry.name.lower()
                    if kind == "transcript" and low in ("readme.md", "课件配对说明.md", "index.md"):
                        continue
                    buckets[kind].append(resolved)
            except OSError:
                continue

    if not buckets["pdf"] and not buckets["transcript"] and not buckets["video"]:
        return []

    by_key = {}
    fallback_pdf = buckets["pdf"][0] if len(buckets["pdf"]) == 1 else None
    if fallback_pdf is None and buckets["pdf"]:
        # Prefer a combined slides PDF (e.g., Topics01to09 / All / Complete) as fallback when a lecture has no dedicated PDF.
        combined = [p for p in buckets["pdf"] if _COMBINED_PDF_RE.search(p.stem)]
        if combined:
            fallback_pdf = max(combined, key=lambda p: p.stat().st_size if p.exists() else 0)

    for kind in ("transcript", "video", "pdf"):
        for path in buckets[kind]:
            if kind == "pdf" and _COMBINED_PDF_RE.search(path.stem):
                continue
            key = _lecture_match_key(path.name)
            if not key:
                continue
            slot = by_key.setdefault(key, {"pdf": None, "transcript": None, "video": None})
            if slot[kind] is None:
                slot[kind] = path

    course_name = directory.name or str(directory)
    results = []
    ordered_keys = sorted(by_key.keys(), key=lambda k: (0 if k[0] == "num" else 1, k[1]))
    for key in ordered_keys:
        slot = by_key[key]
        pdf_path = slot["pdf"] or fallback_pdf
        tr_path = slot["transcript"]
        vid_path = slot["video"]
        if not pdf_path:
            continue
        if not tr_path and not vid_path and key[0] != "num":
            continue
        primary = tr_path or vid_path or pdf_path
        title = primary.stem
        results.append({
            "course": course_name,
            "title": title,
            "transcript_path": str(tr_path) if tr_path else None,
            "pdf_path": str(pdf_path),
            "video_path": str(vid_path) if vid_path else None,
            "match_source": "auto",
        })
        if len(results) >= 50:
            break
    return results


def _scan_quick_lectures(valid_roots, protected_items):
    results, seen = [], set()
    for anchor in valid_roots:
        dirs_to_check = [anchor]
        try:
            with os.scandir(anchor) as entries:
                ordered = sorted(entries, key=lambda e: e.name.casefold())
        except OSError:
            ordered = []
        for entry in ordered[:80]:
            if entry.name.startswith("."):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                    continue
                if not stat.S_ISDIR(st.st_mode):
                    continue
                child = Path(entry.path).resolve()
                if within(child, anchor) and not any(within(child, item) for item in protected_items):
                    dirs_to_check.append(child)
            except OSError:
                continue
        for folder in dirs_to_check:
            found = _quick_lectures(folder, anchor, protected_items)
            if not found and folder != anchor:
                found = _auto_match_lectures(folder, anchor, protected_items)
            for item in found:
                dedup = (item.get("transcript_path") or "", item["pdf_path"], item.get("video_path") or "")
                if dedup in seen:
                    continue
                seen.add(dedup)
                results.append(item)
                if len(results) >= 100:
                    return results
        if not results:
            for item in _auto_match_lectures(anchor, anchor, protected_items):
                dedup = (item.get("transcript_path") or "", item["pdf_path"], item.get("video_path") or "")
                if dedup in seen:
                    continue
                seen.add(dedup)
                results.append(item)
                if len(results) >= 100:
                    return results
    return results


def browse_authorized(root, raw_path=None, kind="all"):
    """Read-only folder & file listing strictly confined to authorized_course_roots."""
    import llm
    if kind not in ("all", *SUFFIXES):
        raise CourseError("浏览类型无效")
    protected_items = protected(root)
    valid_roots = []
    for raw in llm.authorized_course_roots():
        try:
            r_path = local_path(raw)
            info = check_components(r_path)
            if not stat.S_ISDIR(info.st_mode):
                continue
            resolved = r_path.resolve()
            if any(within(resolved, item) or within(item, resolved) for item in protected_items):
                continue
            valid_roots.append(resolved)
        except (OSError, CourseError):
            continue
    roots_payload = [{"name": p.name or str(p), "path": str(p)} for p in valid_roots]
    if not raw_path:
        return {
            "roots": roots_payload,
            "current": None,
            "parent": None,
            "breadcrumbs": [],
            "dirs": [],
            "files": [],
            "quick_lectures": _scan_quick_lectures(valid_roots, protected_items) if kind == "all" else [],
        }

    target = local_path(raw_path)
    try:
        info = check_components(target)
    except OSError:
        raise CourseError("目录不存在", 404, "dir_missing") from None
    if not stat.S_ISDIR(info.st_mode):
        raise CourseError("目标不是目录", 400, "not_directory")
    current = target.resolve()
    if any(within(current, item) for item in protected_items):
        raise CourseError("目录属于受保护路径", 403, "protected_asset")
    anchor = next((r for r in valid_roots if within(current, r)), None)
    if anchor is None:
        raise CourseError("课程目录未授权", 403, "asset_root_required")

    breadcrumbs = []
    cursor = current
    while True:
        breadcrumbs.append({"name": cursor.name or str(cursor), "path": str(cursor)})
        if cursor == anchor:
            break
        cursor = cursor.parent
    breadcrumbs.reverse()
    parent = str(current.parent) if current != anchor else None

    allowed_suffixes = set().union(*SUFFIXES.values()) if kind == "all" else SUFFIXES[kind]
    dirs, files = [], []
    try:
        with os.scandir(current) as entries:
            ordered = sorted(entries, key=lambda e: e.name.casefold())
    except OSError:
        raise CourseError("无法读取目录内容", 403, "dir_unreadable") from None

    for entry in ordered:
        if len(dirs) + len(files) >= 500:
            break
        if entry.name.startswith(".") and entry.name in (".git", ".venv", ".ruff_cache"):
            continue
        try:
            st = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                continue
            entry_path = Path(entry.path).resolve()
            if not within(entry_path, anchor) or any(within(entry_path, item) for item in protected_items):
                continue
            if stat.S_ISDIR(st.st_mode):
                dirs.append({"name": entry.name, "path": str(entry_path)})
            elif stat.S_ISREG(st.st_mode):
                suf = entry_path.suffix.lower()
                if suf in allowed_suffixes:
                    files.append({
                        "name": entry.name,
                        "path": str(entry_path),
                        "kind": _detect_kind(suf),
                        "size_bytes": st.st_size,
                    })
        except OSError:
            continue

    return {
        "roots": roots_payload,
        "current": str(current),
        "parent": parent,
        "breadcrumbs": breadcrumbs,
        "dirs": dirs,
        "files": files,
        "quick_lectures": _quick_lectures(current, anchor, protected_items),
    }


_SOURCE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}\.(?:java|py|c|cpp|h|hpp|js|ts|cs|go|rs|sql|txt)$", re.IGNORECASE)


def find_course_source(root, track_title, filename, rel_path=None):
    """Read-only lookup of a course source file strictly inside authorized_course_roots."""
    import llm
    clean_name = str(filename or "").strip()
    if not _SOURCE_NAME_RE.fullmatch(clean_name) or ".." in clean_name:
        raise CourseError("源码文件名无效", 400, "invalid_source_name")
    protected_items = protected(root)
    valid_roots = []
    for raw in llm.authorized_course_roots():
        try:
            r_path = local_path(raw)
            info = check_components(r_path)
            if not stat.S_ISDIR(info.st_mode):
                continue
            resolved = r_path.resolve()
            if any(within(resolved, item) or within(item, resolved) for item in protected_items):
                continue
            valid_roots.append(resolved)
        except (OSError, CourseError):
            continue
    if not valid_roots:
        return {"found": False, "filename": clean_name, "matches": [], "content": "", "line_count": 0}

    title_norm = re.sub(r"[^a-z0-9]+", "", str(track_title or "").lower())
    matches = []
    seen = set()
    target_low = clean_name.casefold()
    for anchor in valid_roots:
        stack = [(anchor, 0)]
        scanned = 0
        while stack and scanned < 2500:
            cur, depth = stack.pop()
            try:
                with os.scandir(cur) as entries:
                    ordered = sorted(entries, key=lambda e: e.name.casefold())
            except OSError:
                continue
            for entry in ordered:
                if scanned >= 2500:
                    break
                scanned += 1
                if entry.name.startswith("."):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                        continue
                    resolved = Path(entry.path).resolve()
                    if not within(resolved, anchor) or any(within(resolved, item) for item in protected_items):
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        if depth < 6 and entry.name not in (".git", ".venv", "__pycache__", "node_modules"):
                            stack.append((resolved, depth + 1))
                    elif stat.S_ISREG(st.st_mode) and entry.name.casefold() == target_low:
                        rel = resolved.relative_to(anchor).as_posix()
                        if rel in seen:
                            continue
                        seen.add(rel)
                        in_track = bool(title_norm and title_norm in re.sub(r"[^a-z0-9]+", "", rel.lower()))
                        matches.append((0 if in_track else 1, len(rel), rel, resolved))
                except OSError:
                    continue

    if not matches:
        return {"found": False, "filename": clean_name, "matches": [], "content": "", "line_count": 0}
    matches.sort(key=lambda item: (item[0], item[1], item[2].casefold()))
    chosen = matches[0]
    if rel_path:
        clean_rel = str(rel_path).replace("\\", "/").strip("/")
        chosen = next((m for m in matches if m[2] == clean_rel), chosen)
    target_file = chosen[3]
    try:
        raw_bytes = target_file.read_bytes()[:128 * 1024]
        text = raw_bytes.decode("utf-8-sig", errors="replace")
    except OSError:
        raise CourseError("无法读取源码文件", 403, "source_unreadable") from None
    lines = text.splitlines()
    return {
        "found": True,
        "filename": target_file.name,
        "relative_path": chosen[2],
        "matches": [{"label": m[2], "rel": m[2]} for m in matches[:12]],
        "content": text,
        "line_count": len(lines),
        "truncated": target_file.stat().st_size > 128 * 1024,
    }

