"""StudyOne local HTTP backend serving PDF parsing, LLM endpoints, and static assets."""

import json
import os
import re
import sys
import threading
import io
import copy
import time
import socket
from urllib.parse import parse_qs, unquote, urlsplit

import workspace_store as workspaces
import workspace_tasks
import course_tracks
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "vendor", "pymupdf_pkg"))

import llm  # noqa: E402
import ask_check  # noqa: E402
import summary_pipeline  # noqa: E402
import claim_check  # noqa: E402
import figure  # noqa: E402
import paragraph_explain  # noqa: E402
import repro  # noqa: E402
import paper_compare
import figure_catalogue
import table_reader
import store  # noqa: E402
import note_anchors  # noqa: E402
import zhihu  # noqa: E402
import m1_parse  # noqa: E402

WEB_DIR = os.path.join(ROOT, "web")
PAPERS_DIR = os.path.join(ROOT, "papers")
IMPORT_DIR = os.path.join(PAPERS_DIR, "imported")
# Default to loopback locally; platforms like Railway inject $PORT and expect 0.0.0.0.
PORT = int(os.environ.get("PORT") or os.environ.get("PAPERPRISM_PORT") or "8765")
HOST = os.environ.get("PAPERPRISM_HOST", "127.0.0.1")
# Demo mode locks model/key settings and disables paper deletion.
DEMO = os.environ.get("PAPERPRISM_DEMO") == "1"

# Serialize all store read-modify-write operations and concurrent uploads.
_STORE_LOCK = workspaces.LOCK
_POOLS = {}
_LEGACY_TUTOR_LIMIT = threading.BoundedSemaphore(2)
_COURSE_INGEST = {}
_COURSE_UPLOAD_SLOTS = threading.BoundedSemaphore(2)
_COURSE_STREAM_SLOTS = threading.BoundedSemaphore(6)


def task_pool():
    root = workspaces.WorkspaceContext("code", Path(ROOT).resolve()).state.parent
    with _STORE_LOCK:
        if root not in _POOLS:
            _POOLS[root] = workspace_tasks.TaskPool(root)
        return _POOLS[root]


def course_ingest_manager(context):
    from course_ingest import CourseIngestManager
    with _STORE_LOCK:
        if context.state not in _COURSE_INGEST:
            _COURSE_INGEST[context.state] = CourseIngestManager(context)
        return _COURSE_INGEST[context.state]


def document(payload):
    context = workspaces.ACTIVE.get()
    if context:
        item, full = context.resolve(payload.get("doc_id"), payload.get("path"))
        versions = workspaces.DOCUMENTS.get()
        if versions is not None:
            if versions.setdefault(item["sha"], item["generation"]) != item["generation"]:
                raise ValueError("文档代次已变更")
        return item["sha"], str(full), item["path"]
    rel = payload.get("path", "")
    full = (Path(ROOT) / rel).resolve()
    if not full.is_relative_to(Path(PAPERS_DIR).resolve()) or full.suffix.lower() != ".pdf" or not full.is_file():
        raise ValueError("找不到这个 PDF")
    return store.sha_of(full), str(full), rel

_UPLOAD_LOCK = threading.Lock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".gif": "image/gif",
    ".png": "image/png",
    ".pdf": "application/pdf",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
}


def anchor_of(idx, text):
    """Build paragraph anchor from index and first 8 words for stale-annotation detection."""
    words = re.findall(r"[A-Za-z0-9''-]+", text)
    return {"idx": idx, "head": " ".join(words[:8])}


def parse_request(payload):
    _, full, _ = document(payload or {})

    with m1_parse.PARSE_LOCK, m1_parse.pymupdf.open(full) as doc:
        scan = m1_parse.ocr_layout.is_scan(doc)
        outline = m1_parse.ocr_layout.book_outline(doc)
        paras = m1_parse._parse_pdf(doc, None, scan=scan)
        sizes = {n: list(size) for n, size in m1_parse.LAST_PAGE_SIZES.items()}
    out = []
    for i, p in enumerate(paras):
        out.append({
            "i": i,
            "page": p["page"],
            "col": p.get("col", "full"),
            "kind": p["kind"],
            "chars": len(p["text"]),
            "rects": p.get("rects", []),
            **({"selectable":False} if p.get("selectable") is False else {}),
            **({"figure_rects":p["figure_rects"]} if p.get("figure_rects") else {}),
            "text": p["text"],
            "anchor": anchor_of(i, p["text"]),
        })
    return {
        "file": os.path.basename(full),
        "pages": max(sizes, default=0),
        "count": len(out),
        "reading_mode": "scan" if scan else "standard",
        "book_outline": outline,
        "ocr_book": scan,
        "ocr_layout_version": m1_parse.ocr_layout.VERSION,
        "parse_version": m1_parse.PARSE_VERSION,
        "geometry_version": m1_parse.GEOMETRY_VERSION,
        "page_sizes": sizes,
        "paras": out,
    }


_PARSE_CACHE = {}



def repro_cached(payload):
    discipline = payload.get("discipline", "general")
    repro.discipline_profile(discipline)
    resources = repro.normalize_resources(payload.get('resources'))
    cache_key = repro.resource_cache_key(discipline, resources)
    sha, _full, rel = paper_sha(payload)
    cfg = llm.config()
    signature = (cfg["base"], cfg["model"], repro.REPRO_VERSION)
    with _STORE_LOCK:
        data = store.load(sha) or {}
        hit = (data.get("repro_profiles") or {}).get(cache_key)
    if hit and hit.get("signature") == list(signature):
        return {**hit, "cached": True}
    parsed = reader_parse(payload, sha, _full)
    card, meta = repro.repro_check(parsed, discipline=discipline, resources=resources)
    out = {"file": parsed["file"], "card": card, "meta": meta, "signature": list(signature)}
    with _STORE_LOCK:
        store.merge(sha, {"repro_profile": {"key": cache_key, "result": out}}, path=rel)
    return {**out, "cached": False}


def zhihu_cached(payload):
    """Return or compute Zhihu discussion card; only persist 'ok' or 'empty' states."""
    sha, _full, rel = paper_sha(payload)
    data = store.load(sha) or {}
    # Overlay unsaved summary/annots from the client request without persisting them.
    snap = dict(data)
    if (payload or {}).get("summary"):
        snap["summary"] = payload["summary"]
    ann = (payload or {}).get("annots")
    if ann:
        if isinstance(ann, list):
            ann = {str(a["idx"]): a for a in ann if isinstance(a, dict) and a.get("idx") is not None}
        snap["annots"] = ann
    card, cached = zhihu.build_card(snap, refresh=bool((payload or {}).get("refresh")))
    card["cached"] = cached
    if not cached and card.get("status") in ("ok", "empty"):
        stored = dict(card)
        stored.pop("cached", None)
        with _STORE_LOCK:
            store.merge(sha, {"zhihu": stored}, path=rel)
    return {"sha": sha, "card": card, "cached": cached}


def parse_cached(payload):
    """Serialize cache misses so concurrent requests share a complete snapshot."""
    with m1_parse.PARSE_LOCK:
        return _parse_cached_locked(payload)


def _parse_cached_locked(payload):
    _, full, _ = document(payload or {})
    stamp = None
    if os.path.isfile(full):
        stat = os.stat(full)
        context = workspaces.ACTIVE.get()
        namespace = (context.root, context.workspace) if context else None
        stamp = (namespace, full, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        hit = _PARSE_CACHE.get(stamp)
        if hit is not None:
            return hit
    data = parse_request(payload)
    if stamp is not None:
        workspace_keys = [key for key in _PARSE_CACHE if key[0] == stamp[0]]
        if len(workspace_keys) >= 8:
            _PARSE_CACHE.pop(workspace_keys[0])
        _PARSE_CACHE[stamp] = data
    return data


def parse_is_current(parsed):
    return (parsed.get("parse_version") == m1_parse.PARSE_VERSION
            and (not parsed.get("ocr_book")
                 or parsed.get("ocr_layout_version") == m1_parse.ocr_layout.VERSION))


def reader_parse(payload, sha, full):
    """Use the same OCR paragraph numbers as the book currently serves from disk."""
    with _STORE_LOCK:
        parsed = (store.load(sha) or {}).get("parse") or {}
    if parsed.get("ocr_book") and parse_is_current(parsed):
        # Client-saved parses predate the inclusion of the file name.
        return {**parsed, "file": os.path.basename(full)}
    return parse_cached(payload)


def paper_sha(payload):
    sha, full, rel = document(payload or {})
    if not workspaces.ACTIVE.get():
        store.allow_updates(sha)
    return sha, full, rel


def page_targets(payload):
    """Read-only lazy geometry. Never reparse the paper or revive a deleted record."""
    number = payload.get('page')
    if type(number) is not int or number < 1:
        raise ValueError('图表页码无效')
    sha, full, _ = document(payload)
    path = Path(full)
    if sha != payload.get('sha'):
        raise ValueError('论文已更换，请重新打开')
    with _STORE_LOCK:
        parsed = (store.load(sha) or {}).get('parse') or {}
    if parsed.get('parse_version') != m1_parse.PARSE_VERSION:
        return {'items':[]}
    return {'items':figure_catalogue.catalogue(path,parsed,page_no=number)}


def delete_paper(payload):
    """Delete a PDF from papers/ and optionally remove its stored reading records."""
    if DEMO:
        raise ValueError("演示实例不允许删除论文")
    rel = payload.get('path','')
    keep = payload.get('keep_records',True)
    context = workspaces.ACTIVE.get()
    if context:
        if type(keep) is not bool:
            raise ValueError("删除选项无效")
        item, full = context.resolve(payload.get("doc_id"), payload.get("path"))
        context.delete(item, full, keep)
        return {"ok": True, "keep_records": keep}
    if not isinstance(rel,str) or type(keep) is not bool:
        raise ValueError('删除选项无效')
    full = os.path.realpath(os.path.join(ROOT,rel))
    root = os.path.realpath(PAPERS_DIR)
    allowed = {os.path.normcase(root),os.path.normcase(os.path.join(root,'imported'))}
    if (os.path.commonpath([root,full]) != root or os.path.normcase(os.path.dirname(full)) not in allowed
            or not full.lower().endswith('.pdf') or not os.path.isfile(full)):
        raise ValueError('只能删除论文列表中的PDF文件')
    with _STORE_LOCK:
        sha = store.sha_of(full)
        os.remove(full)
        if not keep:
            store.delete(sha,block_updates=True)
        _PARSE_CACHE.clear()
    return {'ok':True,'keep_records':keep}


def open_paper(payload):
    """Open a paper and replay cached store data without calling an LLM."""
    sha, full, rel = paper_sha(payload)
    with _STORE_LOCK:
        return _open_locked(sha, full, rel)


def _open_locked(sha, full, rel):
    data = store.load(sha)
    if not data or not data.get("parse"):
        return {"cached": False, "sha": sha, "path": rel, "file": os.path.basename(full),
                "book_progress": (data or {}).get("book_progress")}
    parsed = data["parse"]
    if (parsed.get("parse_version") == m1_parse.PARSE_VERSION
            and ("reading_mode" not in parsed or "book_outline" not in parsed)):
        try:
            with m1_parse.pymupdf.open(full) as doc:
                scan = m1_parse.ocr_layout.is_scan(doc)
                outline = m1_parse.ocr_layout.book_outline(doc)
        except m1_parse.pymupdf.FileDataError:
            # A previously parsed library record can still carry reading work.
            scan, outline = bool(parsed.get("ocr_book")), []
        parsed["reading_mode"] = "scan" if scan else "standard"
        parsed["book_outline"] = outline
        if scan and not parsed.get("ocr_book"):
            parsed["ocr_layout_version"] = None
        parsed["ocr_book"] = scan
        store.save(sha, data)
    # Invalidate derived artifacts when parse/layout version is stale.
    if not parse_is_current(parsed):
        data['notes'] = note_anchors.migrate(data.get('notes', []), data.get('parse'), None)
        for k in ("parse", "summary", "summary_meta", "annots", "repro", "zhihu", "usage"):
            data.pop(k, None)
        store.save(sha, data)
        return {"cached": False, "sha": sha, "path": rel,
                "file": os.path.basename(full), "stale": True,
                "book_progress": data.get("book_progress")}
    data = store.merge(sha, {}, path=rel)
    if m1_parse.refresh_caption_geometry(full,data["parse"]):
        data = store.save(sha,data)
    if data.get("summary"):
        repaired = summary_pipeline.repair_cached_overview(data["summary"])
        if repaired is not data["summary"]:
            data["summary"] = repaired
            data = store.save(sha,data)
    if data.get("figures"):
        data["figures"] = figure.refresh_partial_labels(full, data["parse"], data["figures"])
        data = store.save(sha, data)
    return {"cached": True, "sha": sha, "path": rel, "file": data.get("file"), "bundle": data,
            "book_progress": data.get("book_progress")}


def save_paper(payload):
    """Merge incremental client results (parse, summary, annots, notes, asks) into the store."""
    sha, full, rel = paper_sha(payload)
    patch = {k: payload.get(k) for k in
             ("parse", "summary", "summary_meta", "repro", "annots", "note", "edit_note", "entry", "del_entry", "note_reanchor", "del_note", "ask", "usage", "del_figure", "del_ask", "reading_goal", "reading_discipline", "reading_bookmark", "repro_resources", "highlight", "del_highlight") if k in payload}
    context = workspaces.ACTIVE.get()
    if context and context.workspace == "books" and "book_progress" in payload:
        if not isinstance(payload["book_progress"], dict):
            raise ValueError("书籍进度必须为对象")
        patch["book_progress"] = payload["book_progress"]
    patch["file"] = os.path.basename(full)
    patch["size"] = os.path.getsize(full)
    with _STORE_LOCK:
        data = store.merge(sha, patch, path=rel)
        if "annots" in patch:
            # Deduplicate self-made terms across incremental annotation batches.
            ann, _n = llm.dedupe_selfmade_annots(data.get("annots") or {})
            if _n:
                data = store.merge(sha, {"annots": ann}, path=rel)
    result = {"ok": True, "sha": sha, "counts": {
        "notes": len(data.get("notes") or []),
        "entries": len(data.get("entries") or []),
        "asks": len(data.get("asks") or []),
        "annots": len(data.get("annots") or {}),
        "highlights": len(data.get("highlights") or []),
    }}
    if 'parse' in patch or 'note_reanchor' in patch:
        result['reading_bundle'] = {k: data.get(k) for k in
            ('notes', 'entries', 'asks', 'ask_reviews', 'reading_bookmark', 'figures', 'reading_goal', 'reading_discipline', 'repro_resources', 'book_progress', 'highlights')}
    return result


def list_papers():
    context = workspaces.ACTIVE.get()
    if context:
        return [document_row(item) for item in context.documents()]
    if not os.path.isdir(PAPERS_DIR):
        return []
    items = []
    for name in sorted(os.listdir(PAPERS_DIR)):
        if name.lower().endswith(".pdf"):
            items.append({
                "name": name,
                "path": "papers/" + name,
                "kb": round(os.path.getsize(os.path.join(PAPERS_DIR, name)) / 1024),
            })
    if os.path.isdir(IMPORT_DIR):
        for name in sorted(os.listdir(IMPORT_DIR)):
            if name.lower().endswith(".pdf"):
                items.append({
                    "name": name,
                    "path": "papers/imported/" + name,
                    "kb": round(os.path.getsize(os.path.join(IMPORT_DIR, name)) / 1024),
                    "imported": True,
                })
    for it in items:
        try:
            sha = store.sha_of(os.path.join(ROOT, it["path"]))
            d = store.load(sha)
            if d and d.get("parse"):
                it["cached"] = {"sha": sha,
                                "summary": bool(d.get("summary")),
                                "annots": len(d.get("annots") or {}),
                                "notes": len(d.get("notes") or []),
                                "asks": len(d.get("asks") or [])}
        except Exception:
            pass
    return items


def document_row(item):
    data = store.load(item["sha"]) or {}
    cached = None
    if data.get("parse"):
        cached = {"sha": item["sha"], "summary": bool(data.get("summary")),
                  **{key: len(data.get(key) or []) for key in ("annots", "notes", "asks")}}
    return {**item, "updated": data.get("updated", item["updated"]),
            "cached": cached, "book_progress": data.get("book_progress")}


class Handler(SimpleHTTPRequestHandler):
    server_version = "StudyOne/0.2"

    def log_message(self, fmt, *args):
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if getattr(self, "command", None) != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Ignore client disconnects (e.g. aborted requests on page turn) during response write.
            self.close_connection = True

    def send_file(self, path):
        if not os.path.isfile(path):
            self.send_json({"error": "not found"}, 404)
            return
        ext = os.path.splitext(path)[1].lower()
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        # Disable browser caching for static assets so UI updates take effect immediately.
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def local_study(self):
        if not hasattr(self, "server") or not hasattr(self, "client_address"):
            return False
        host = self.headers.get("Host", "")
        port = self.server.server_port
        return (not DEMO and HOST in ("127.0.0.1","localhost")
                and self.server.server_address[0] == "127.0.0.1"
                and self.client_address[0] == "127.0.0.1"
                and host in (f"localhost:{port}",f"127.0.0.1:{port}")
                and self.headers.get("Origin","http://"+host)=="http://"+host
                and self.headers.get("Sec-Fetch-Site","none") in ("none","same-origin"))

    def context(self, workspace, *, legacy=False):
        if legacy and workspace == "literature" and store.STORE_DIR != store.DEFAULT_STORE_DIR:
            # Embedders can supply an alternate standalone library via the original roots.
            return None
        return workspaces.WorkspaceContext(workspace, Path(ROOT).resolve())

    def course_error(self, exc):
        return self.send_json({"error": str(exc), "code": exc.code}, exc.status)

    def course_route(self, context, parts, query, *, method="GET", payload=None):
        from course_ingest import confirm_framework, framework
        if not self.local_study():
            return self.send_json({"error": "仅限本机同源访问"}, 403)
        if self.command == "HEAD" and not (len(parts) >= 4 and parts[1] == "assets"
                                           and parts[3] in ("stream", "page")):
            return self.send_json({"error": "unknown api"}, 404)
        if not parts:
            if method == "GET":
                import study
                return self.send_json({"tracks": course_tracks.tracks(context, len(study.tech_tree()))})
            if method == "POST":
                return self.send_json(course_tracks.CourseTrack.create(context, payload), 201)
        track = course_tracks.CourseTrack(context, parts[0])
        tail = parts[1:]
        if tail == ["assets"] and method == "GET":
            return self.send_json({"assets": [course_tracks.public_asset(asset) for asset in track.assets().values()]})
        if tail == ["assets", "link"] and method == "POST":
            return self.send_json(track.link(payload))
        if tail == ["assets", "upload"] and method == "POST":
            return self.course_upload(track)
        if len(tail) == 2 and tail[0] == "assets" and method == "DELETE":
            return self.send_json(track.delete_asset(tail[1]))
        if len(tail) >= 3 and tail[0] == "assets" and method == "GET":
            if tail[2:] == ["stream"]:
                return self.course_stream(track, tail[1])
            if len(tail) == 4 and tail[2] == "page":
                data, mime = track.page(tail[1], int(tail[3]), query.get("format", ["png"])[0],
                                        int(query.get("dpi", ["150"])[0]))
                return self.course_bytes(data, mime)
        if tail == ["course-source"] and method == "GET":
            name = (query.get("name") or [""])[0]
            rel = (query.get("rel") or [None])[0]
            info = track.summary()
            return self.send_json(course_tracks.find_course_source(
                context.root, info.get("title") or track.track_id, name, rel_path=rel))
        if tail == ["lectures"] and method == "GET":
            with track.release() as (_, published, _):
                return self.send_json({"lectures": [
                    {
                        **row,
                        "published_version": published.get(row["lec_id"], {}).get("published_version"),
                        "published_draft_version": published.get(row["lec_id"], {}).get("draft_version"),
                    }
                    for row in track.lectures()]})
        if tail == ["lectures", "ingest"] and method == "POST":
            row = course_ingest_manager(context).submit(track, payload, llm.snapshot())
            return self.send_json(row, 202)
        if len(tail) == 3 and tail[0] == "lectures":
            lec_id, action = tail[1:]
            if action == "framework" and method == "GET":
                version = query.get("version", [None])[0]
                draft = "draft" in query or version == "draft"
                if not draft and not version:
                    with track.release() as (_, published, _):
                        draft = lec_id not in published
                return self.send_json(framework(track, lec_id, version=version, draft=draft))
            if action == "confirm-framework" and method == "POST":
                return self.send_json(confirm_framework(track, lec_id, payload))
            if action == "status" and method == "GET":
                return self.send_json(course_ingest_manager(context).status(track, lec_id))
            if action == "cancel" and method == "POST":
                return self.send_json(course_ingest_manager(context).cancel(track, lec_id))
            if action == "retry" and method == "POST":
                return self.send_json(course_ingest_manager(context).submit(
                    track, {**payload, "lec_id": lec_id}, llm.snapshot(), retry=True), 202)
        return self.send_json({"error": "unknown api"}, 404)

    def course_bytes(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def course_upload(self, track):
        self.close_connection = True
        lengths = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
            raise course_tracks.CourseError("上传须提供一个有效的 Content-Length", 400, "upload_length")
        if not _COURSE_UPLOAD_SLOTS.acquire(blocking=False):
            raise course_tracks.CourseError("上传并发已满", 429, "upload_busy")
        timeout = self.connection.gettimeout()
        try:
            self.connection.settimeout(20)
            result = track.upload(self.headers.get("X-Asset-Kind"), unquote(self.headers.get("X-Filename", "")),
                                  self.rfile, int(lengths[0]))
            return self.send_json(result, 201)
        except (TimeoutError, ConnectionError):
            raise course_tracks.CourseError("上传连接中断", 400, "upload_incomplete") from None
        finally:
            self.connection.settimeout(timeout)
            _COURSE_UPLOAD_SLOTS.release()

    def course_stream(self, track, asset_id):
        if not _COURSE_STREAM_SLOTS.acquire(blocking=False):
            raise course_tracks.CourseError("视频连接已满", 429, "stream_busy")
        timeout = self.connection.gettimeout()
        try:
            self.connection.settimeout(20)
            with track.resolve_track_asset(asset_id, "video") as (row, file):
                total = row["size_bytes"]
                code, start, end = course_tracks.byte_range(self.headers.get("Range"), total)
                mime = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
                        ".mkv": "video/x-matroska"}.get(row["suffix"],
                                                        "application/octet-stream")
                self.send_response(code)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(end - start))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                if code in (206, 416):
                    value = f"{start}-{end - 1}/{total}" if code == 206 else f"*/{total}"
                    self.send_header("Content-Range", "bytes " + value)
                self.end_headers()
                if self.command == "HEAD":
                    return
                file.seek(start)
                remaining = end - start
                while remaining:
                    data = file.read(min(remaining, course_tracks.CHUNK))
                    if not data:
                        self.close_connection = True
                        return
                    self.wfile.write(data)
                    remaining -= len(data)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        finally:
            self.connection.settimeout(timeout)
            _COURSE_STREAM_SLOTS.release()

    def do_HEAD(self):
        path = urlsplit(self.path).path
        if path.startswith("/api/workspaces/code/tracks/"):
            return self.do_GET()
        return self.send_json({"error": "unknown api"}, 404)

    def do_DELETE(self):
        url = urlsplit(self.path)
        parts = url.path.split("/")
        if parts[:5] != ["", "api", "workspaces", "code", "tracks"]:
            return self.send_json({"error": "unknown api"}, 404)
        try:
            query = parse_qs(url.query)
            self.check_workspace("code", query.get("workspace", []))
            return self.course_route(self.context("code"), parts[5:], query, method="DELETE")
        except course_tracks.CourseError as exc:
            return self.course_error(exc)
        except ValueError:
            return self.send_json({"error": "课程参数无效"}, 400)
        except OSError:
            return self.send_json({"error": "课程资产操作失败"}, 409)

    def do_GET(self):
        url = urlsplit(self.path)
        path, query = url.path, parse_qs(url.query, keep_blank_values=True)
        try:
            if path == "/api/study":
                self.check_workspace("code", query.get("workspace", []))
                if not self.local_study():
                    return self.send_json({"error": "仅限本机学习"}, 403)
                import study
                return self.send_json(study.lesson())
            if path == "/api/health":
                settings = llm.snapshot()
                vision = llm.channel_info(settings["vision"])
                return self.send_json({
                    "ok": True, "demo": DEMO, "usd_cny": llm.USD_CNY,
                    "llm": {"model": llm.config()["model"], "base": llm.config()["base"],
                            "key_set": llm.has_key()},
                    "zhihu": zhihu.quota_hint(), "brand": "StudyOne",
                    "workspaces": list(workspaces.WORKSPACES),
                    "vision": {key: vision[key] for key in ("channel", "model", "ready")},
                    "config_revision": settings["revision"],
                })
            if path == "/api/settings":
                return self.send_json(llm.settings_info(include_course_roots=self.local_study()))
            if path == "/api/settings/subscription/status":
                if not self.local_study():
                    return self.send_json({"error": "仅限本机使用"}, 403)
                import subscription
                if query.get("provider") == ["agy"]:
                    return self.send_json(subscription.agy_status(query.get("refresh_models") == ["1"]))
                return self.send_json(subscription.status(query.get("refresh_models") == ["1"]))
            if path == "/api/asr/status":
                if not self.local_study():
                    return self.send_json({"error": "语音引擎仅限本机同源使用"}, 403)
                import asr_service
                return self.send_json(asr_service.service().status())
            if path == "/api/workspaces/summary":
                return self.send_json(self.workspace_summary())
            if path in ("/api/legacy/library", "/api/legacy/preview", "/api/legacy/pdf"):
                if not self.local_study():
                    return self.send_json({"error": "旧库仅限本机"}, 403)
                root = Path(ROOT)
                if path.endswith("/library"):
                    return self.send_json({"items": workspaces.legacy_library(root)})
                item, full, record = workspaces.legacy_item(root, query.get("path", [""])[0])
                if path.endswith("/pdf"):
                    return self.send_file(full)
                summary = (record or {}).get("summary") or {}
                return self.send_json({**item, "overview": {key: summary[key] for key in
                                       ("worth_reading", "overview") if key in summary}})
            if path.startswith("/api/tasks"):
                return self.task_get(path, query)
            if path.startswith("/api/workspaces/"):
                _, _, _, ws, *pieces = path.split("/")
                context = self.context(ws)
                self.check_workspace(ws, query.get("workspace", []))
                if ws == "code":
                    if not self.local_study():
                        return self.send_json({"error": "仅限本机学习"}, 403)
                    return self.code_get(context, pieces, query)
                token = workspaces.ACTIVE.set(context)
                try:
                    if pieces == ["documents"]:
                        return self.send_json({"documents": list_papers()})
                    if len(pieces) == 2 and pieces[0] == "pdf":
                        return self.send_file(context.resolve(pieces[1])[1])
                finally:
                    workspaces.ACTIVE.reset(token)
            if path == "/api/papers" or path.startswith("/pdf/"):
                self.check_workspace("literature", query.get("workspace", []))
                context = self.context("literature", legacy=True)
                token = workspaces.ACTIVE.set(context)
                try:
                    if path == "/api/papers":
                        return self.send_json({"papers": list_papers()})
                    rel = unquote(path[5:].lstrip("/"))
                    if context:
                        return self.send_file(context.resolve(path=rel)[1])
                    target = (Path(PAPERS_DIR) / rel).resolve()
                    if not target.is_relative_to(Path(PAPERS_DIR).resolve()) or target.suffix.lower() != ".pdf":
                        raise ValueError("PDF 路径无效")
                    return self.send_file(target)
                finally:
                    workspaces.ACTIVE.reset(token)
            if path.startswith("/api/"):
                return self.send_json({"error": "unknown api"}, 404)
            if path in ("/", "/index.html"):
                path = "/index.html" if (Path(WEB_DIR) / "index.html").is_file() else "/reader.html"
            elif path in ("/literature", "/books"):
                path = "/reader.html"
            elif path in ("/code", "/learn"):
                path = "/code.html" if (Path(WEB_DIR) / "code.html").is_file() else "/study.html"
            target = (Path(WEB_DIR) / path.lstrip("/")).resolve()
            if not target.is_relative_to(Path(WEB_DIR).resolve()):
                return self.send_json({"error": "forbidden"}, 403)
            return self.send_file(target)
        except course_tracks.CourseError as exc:
            self.course_error(exc)
        except KeyError as exc:
            self.send_json({"error": str(exc)}, 404)
        except (ValueError, OSError) as exc:
            self.send_json({"error": str(exc)}, 400)

    @staticmethod
    def check_workspace(workspace, claims):
        if any(claim != workspace for claim in claims):
            raise ValueError("工作区声明冲突")

    def workspace_summary(self):
        import study
        tasks = task_pool().summaries()
        result = {}
        for ws in workspaces.WORKSPACES:
            context = self.context(ws)
            if ws == "code":
                rows = study.sessions(context) if self.local_study() else []
                item = {"course_count": len(study.courses()), "active_sessions": len(rows),
                        "recent": [{"course_id": row["course_id"], "session_id": row["session_id"]}
                                   for row in rows[:5]]}
            else:
                rows = context.documents()
                item = {"doc_count": len(rows),
                        "recent": [{k: row[k] for k in ("doc_id", "name", "updated")} for row in rows[:5]]}
            item["tasks"] = {state: sum(row["workspace"] == ws and row["status"] == state for row in tasks)
                             for state in ("queued", "running", "failed")}
            result[ws] = item
        root = Path(ROOT)
        return {"workspaces": result,
                "legacy": {"available": (root / "papers").is_dir(),
                           "pdf_count": sum(p.suffix.lower() == ".pdf" for p in (root / "papers").rglob("*")),
                           "store_count": len(list((root / "store").glob("*.json")))}}

    def task_get(self, path, query):
        if not self.local_study():
            return self.send_json({"error": "仅限本机任务"}, 403)
        workspace = query.get("workspace", [None])[0]
        if workspace is not None and workspace not in workspaces.WORKSPACES:
            raise ValueError("工作区无效")
        track = query.get("track", [None])[0]
        pool = task_pool()
        if path == "/api/tasks":
            rows = [row for row in pool.summaries(workspace)
                    if self.task_matches_track(row["workspace"], row["doc_id"], track)]
            return self.send_json({"tasks": rows})
        parts = path.split("/")
        if len(parts) == 4 and parts[2] == "tasks":
            cursor = int(query.get("cursor", ["0"])[0])
            if cursor < 0:
                raise ValueError("游标无效")
            task = pool.get(parts[3], workspace)
            if not self.task_matches_track(task.workspace, task.doc_id, track):
                raise KeyError("任务不存在")
            return self.send_json(pool.detail(parts[3], cursor, workspace))
        return self.send_json({"error": "unknown api"}, 404)

    @staticmethod
    def task_matches_track(workspace, doc_id, track):
        if workspace != "code":
            return track is None
        selected = None if track == course_tracks.BUILTIN else track
        return doc_id == selected

    def code_get(self, context, parts, query):
        import study
        course = query.get("course", [None])[0]
        if parts == ["authorized-browse"]:
            return self.send_json(course_tracks.browse_authorized(
                context.root, query.get("path", [None])[0], query.get("kind", ["all"])[0]
            ))
        if parts and parts[0] == "tracks":
            return self.course_route(context, parts[1:], query)
        context = study.course_context(context, query.get("track", [None])[0], course)
        scoped = isinstance(context, course_tracks.CourseTrack)
        if parts == ["courses"]:
            if scoped:
                return self.send_json(study.course_index(context))
            courses = study.courses()
            for name, entry in courses.items():
                entry["sources"] = study.references(name)
            graph = study.skill_graph(context)
            for node in graph["nodes"]:
                cid = node["course_id"]
                if cid not in courses:
                    spec = study._resolve_course_spec(context, cid)
                    courses[cid] = {
                        "title": spec["title"],
                        "fields": spec["fields"],
                        "node_id": spec["node_id"],
                        "steps": spec["steps"],
                        "default_step_index": spec["default_step_index"],
                        "preset": spec["preset"],
                        "sources": spec["sources"],
                    }
            sessions = study.sessions(context)
            return self.send_json({"courses": courses, "sessions": [
                {k: row[k] for k in ("session_id", "course_id", "topic_id", "revision", "updated_at")}
                for row in sessions], "learning": study.learning_resources(),
                "skill_graph": graph,
                "config_revision": llm.snapshot()["revision"]})
        if parts == ["source"]:
            if scoped:
                return self.send_json({"error": "此课程使用课件证据"}, 404)
            return self.send_json(study.source_excerpt(course, query.get("ref", [None])[0],
                                                       query.get("content_sha", [None])[0], context=context))
        if parts == ["sessions"]:
            if course is not None and not scoped:
                study._resolve_course_spec(context, course)
            return self.send_json({"sessions": [study.public_session(row) for row in study.sessions(context, course)]})
        if parts == ["roadmap"]:
            return self.send_json(study.course_index(context)["skill_graph"] if scoped else study.skill_graph(context))
        if scoped and len(parts) == 2 and parts[0] == "sessions":
            return self.send_json(study.public_session(study.session(context, parts[1])))
        if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "export-markdown":
            markdown = study.export_markdown(study.session(context, parts[1])).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="studyone-checkpoint.md"')
            self.send_header("Content-Length", str(len(markdown)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(markdown)
            return
        return self.send_json({"error": "unknown api"}, 404)

    def handle_upload(self):
        import tempfile
        from urllib.parse import unquote

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError, OverflowError):
            return self.send_json({"error": "无效的 Content-Length"}, 400)
        if length <= 0:
            return self.send_json({"error": "空文件"}, 400)
        if length > 80 * 1024 * 1024:
            return self.send_json({"error": "文件太大（>80MB）"}, 400)

        try:
            name = unquote(self.headers.get("X-Filename") or "upload.pdf")
            name = os.path.basename(name).replace("\\", "_").strip() or "upload.pdf"
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
            if "\x00" in name:
                return self.send_json({"error": "文件名无效"}, 400)

            data = self.rfile.read(length)
            if not data:
                return self.send_json({"error": "空文件"}, 400)
            if len(data) != length:
                return self.send_json({"error": "上传内容不完整，请重新上传"}, 400)

            # PyMuPDF can recognize other document formats and repair damaged PDFs.
            # Require an actual PDF that opens without repair and is readable now.
            try:
                with m1_parse.pymupdf.open(stream=data, filetype="pdf") as document:
                    if not document.is_pdf:
                        return self.send_json({"error": "文件不是有效的 PDF"}, 400)
                    if document.needs_pass:
                        return self.send_json({"error": "不支持加密 PDF，请先移除密码"}, 400)
                    if document.is_repaired or document.page_count <= 0:
                        return self.send_json({"error": "PDF 已损坏或没有页面"}, 400)
                    document.load_page(0)
            except Exception:
                return self.send_json({"error": "文件不是可读取的完整 PDF"}, 400)

            context = workspaces.ACTIVE.get()
            if context:
                return self.send_json(context.publish(name, io.BytesIO(data)))
            os.makedirs(IMPORT_DIR, exist_ok=True)
            stem, ext = os.path.splitext(name)
            # Keep incomplete files out of PDF listings. Serialize publication so two
            # request threads never choose the same available filename.
            staged = None
            try:
                with tempfile.NamedTemporaryFile(dir=IMPORT_DIR, suffix=".tmp", delete=False) as output:
                    staged = output.name
                    output.write(data)
                with _UPLOAD_LOCK:
                    base = name
                    suffix = 1
                    while os.path.lexists(os.path.join(IMPORT_DIR, base)):
                        base = "%s-%d%s" % (stem, suffix, ext)
                        suffix += 1
                    os.replace(staged, os.path.join(IMPORT_DIR, base))
                    staged = None
            finally:
                if staged is not None:
                    os.unlink(staged)

            return self.send_json({
                "path": "papers/imported/" + base,
                "name": base,
                "kb": round(len(data) / 1024),
            })
        except Exception as exc:
            return self.send_json({"error": "上传失败：%s" % exc}, 500)

    def request_json(self, limit=24 * 1024 * 1024):
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 <= size <= limit:
            raise ValueError("请求大小无效")
        body = self.rfile.read(size)
        if len(body) != size:
            raise ValueError("请求内容不完整")
        data = json.loads(body.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("请求必须为对象")
        return data

    def do_POST(self):
        import study
        url = urlsplit(self.path)
        route = url.path
        query = parse_qs(url.query)
        namespace = route.startswith("/api/workspaces/")
        ws = "code" if route == "/api/study" else "literature"
        parts = []
        context_token = doc_token = cfg_token = deadline_token = None
        try:
            origin = self.headers.get("Origin")
            site = self.headers.get("Sec-Fetch-Site", "none")
            if site not in ("none", "same-origin") or (origin is not None and origin not in (
                    "http://" + self.headers.get("Host", ""),
                    "https://" + self.headers.get("Host", ""))):
                return self.send_json({"error": "拒绝跨站请求"}, 403)
            if namespace:
                _, _, _, ws, *parts = route.split("/")
                context = Handler.context(self, ws)
                route = "/api/" + "/".join(parts)
                if route == "/api/delete":
                    route = "/api/paper/delete"
            else:
                context = Handler.context(self, ws, legacy=True)
            Handler.check_workspace(ws, query.get("workspace", []))
            context_token = workspaces.ACTIVE.set(context)
            doc_token = workspaces.DOCUMENTS.set({})
            snapshot = llm.snapshot()
            cfg_token = llm._REQUEST_CONFIG.set(snapshot)
            if namespace and ws == "code" and parts and parts[0] == "tracks":
                if not self.local_study():
                    return self.send_json({"error": "仅限本机同源访问"}, 403)
                if parts[2:] == ["assets", "upload"]:
                    return self.course_route(context, parts[1:], query, method="POST")
                payload = Handler.request_json(self, 2 * 1024 * 1024)
                Handler.check_workspace(ws, [payload["workspace"]] if "workspace" in payload else [])
                return self.course_route(context, parts[1:], query, method="POST", payload=payload)
            media_type = self.headers.get("Content-Type", "").split(";", 1)[0].lower()
            form = route == "/api/export-notes" and media_type != "application/json"
            if route == "/api/upload" or form:
                if route == "/api/upload" and not self.local_study() and not DEMO:
                    return self.send_json({"error": "本机文件操作需要同源请求"}, 403)
                Handler.check_workspace(ws, [self.headers["X-Workspace"]] if "X-Workspace" in self.headers else [])
                if ws == "code":
                    raise ValueError("代码区不接收 PDF 操作")
                return Handler.dispatch_post(self, route, {})
            payload = Handler.request_json(self, 250000 if route == "/api/study" else 24 * 1024 * 1024)
            Handler.check_workspace(ws, [payload["workspace"]] if "workspace" in payload else [])
            if route == "/api/study":
                return self.legacy_study(payload)
            if namespace and ws == "code":
                if not self.local_study():
                    return self.send_json({"error": "仅限本机学习"}, 403)
                track_id = query.get("track", [payload.get("track_id")])[0]
                if payload.get("track_id") and payload["track_id"] != track_id:
                    raise ValueError("课程空间声明冲突")
                context = study.course_context(context, track_id, payload.get("course_id"))
                return self.code_post(context, parts, payload, snapshot)
            if route == "/api/import-legacy" and namespace:
                if not self.local_study():
                    return self.send_json({"error": "旧库导入仅限本机"}, 403)
                paths = payload.get("legacy_paths", [payload.get("legacy_path")])
                if not isinstance(paths, list) or not 1 <= len(paths) <= 100:
                    raise ValueError("导入列表无效")
                entries = [workspaces.legacy_item(context.root, path) for path in paths]
                results = []
                for item, full, record in entries:
                    with full.open("rb") as source:
                        result = context.publish(item["name"], source, record, item["sha"])
                    results.append({**result, "legacy_path": item["legacy_path"]})
                return self.send_json({"results": results})
            if route.startswith("/api/tasks/") and route.endswith("/cancel"):
                if not self.local_study():
                    return self.send_json({"error": "仅限本机任务"}, 403)
                task_id = route.split("/")[3]
                requested = ws if namespace else query.get("workspace", [None])[0]
                if requested is not None and requested not in workspaces.WORKSPACES:
                    raise ValueError("工作区无效")
                pool = task_pool()
                task = pool.get(task_id, requested)
                if not self.task_matches_track(task.workspace, task.doc_id, query.get("track", [None])[0]):
                    raise KeyError("任务不存在")
                return self.send_json(pool.cancel(task_id, requested))
            if route == "/api/asr/transcribe":
                if namespace:
                    return self.send_json({"error": "请使用全局语音接口"}, 404)
                if not self.local_study():
                    return self.send_json({"error": "语音引擎仅限本机同源使用"}, 403)
                import asr_service
                try:
                    return self.send_json(asr_service.service().transcribe(payload))
                except asr_service.AsrBusy as exc:
                    return self.send_json({"error": str(exc)}, 429)
                except asr_service.AsrUnavailable as exc:
                    return self.send_json({"error": str(exc)}, 503)
            if route == "/api/asr/unload":
                if namespace:
                    return self.send_json({"error": "请使用全局语音接口"}, 404)
                if not self.local_study():
                    return self.send_json({"error": "语音引擎仅限本机同源使用"}, 403)
                import asr_service
                return self.send_json(asr_service.service().unload())
            if namespace and route in ("/api/settings", "/api/settings/test"):
                return self.send_json({"error": "请使用全局设置接口"}, 404)
            if route == "/api/settings":
                if not self.local_study():
                    return self.send_json({"error": "设置写入仅限本机"}, 403)
                llm.save_settings(payload)
                return self.send_json(llm.settings_info(include_course_roots=True))
            if route == "/api/settings/test":
                channel = payload.get("channel", "text")
                if channel not in ("text", "vision"):
                    raise ValueError("模型通道无效")
                if DEMO or (snapshot[channel].get("provider") and not self.local_study()):
                    return self.send_json({"ok": False, "error": "此处无法测试模型通道"}, 403)
                return self.send_json(llm.test_connection(channel))
            if route == "/api/translate":
                if not self.local_study():
                    return self.send_json({"error": "翻译仅限本机使用"}, 403)
                text = str(payload.get("text") or "").strip()
                if not text or len(text) > 2000:
                    raise ValueError("翻译文本长度须在 1–2000 字符内")
                mode = str(payload.get("mode") or "fast").strip()
                context_text = str(payload.get("context") or "").strip()[:1500]
                if mode == "context":
                    prompt_body = f"选词/句子：\n{text}" + (f"\n\n所在段落语境：\n{context_text}" if context_text else "")
                    reply, _ = llm.chat([
                        {"role": "system", "content": (
                            "你是科研文献双语阅读助手。请用简洁中文给出准确译文，并结合所在段落语境用 1–2 句话点出关键术语或长难句结构。"
                            "不要输出寒暄、免责声明或多余标题。"
                        )},
                        {"role": "user", "content": prompt_body},
                    ], temperature=0.2, max_tokens=600, timeout=60, json_mode=False)
                    return self.send_json({"ok": True, "mode": "context", "translated": (reply or "").strip(), "dict": []})
                import urllib.parse
                import urllib.request
                qs = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": "zh-CN", "q": text}) + "&dt=t&dt=bd"
                req = urllib.request.Request(
                    "https://translate.googleapis.com/translate_a/single?" + qs,
                    headers={"User-Agent": "Mozilla/5.0"},
                    method="GET",
                )
                try:
                    with llm._open(req, 12) as resp:
                        raw = json.loads(resp.read().decode("utf-8", "replace"))
                    translated = "".join(str(seg[0]) for seg in (raw[0] or []) if isinstance(seg, list) and seg and seg[0]).strip()
                    dict_entries = []
                    if isinstance(raw, list) and len(raw) > 1 and isinstance(raw[1], list):
                        for group in raw[1][:4]:
                            if isinstance(group, list) and len(group) >= 2:
                                pos = str(group[0] or "").strip()
                                terms = [str(t).strip() for t in (group[1] or [])[:6] if t]
                                if pos and terms:
                                    dict_entries.append({"pos": pos, "terms": terms})
                    source_lang = str(raw[2]) if isinstance(raw, list) and len(raw) > 2 and raw[2] else "auto"
                    return self.send_json({"ok": True, "mode": "fast", "translated": translated, "dict": dict_entries, "source_lang": source_lang})
                except Exception as exc:
                    return self.send_json({"ok": False, "mode": "fast", "error": f"即时翻译请求失败（{type(exc).__name__}），可点击「语境精解」改用当前模型翻译"}, 502)
            vision = route == "/api/equation-read"
            text_routes = {"/api/jump1", "/api/annotate", "/api/ask-check",
                           "/api/claim-check", "/api/explain", "/api/repro"}
            calls_model = vision or route in text_routes or (route == "/api/compare" and payload.get("explain") is True)
            if calls_model and snapshot["vision" if vision else "text"].get("provider") and not Handler.local_study(self):
                return self.send_json({"error": "订阅仅限本机使用"}, 403)
            if vision:
                deadline_token = llm._DEADLINE.set(time.monotonic() + 360)
            if namespace and payload.get("async") is True:
                if route not in text_routes | {"/api/equation-read", "/api/parse"}:
                    raise ValueError("此操作暂不支持后台提交")
                if not self.local_study():
                    return self.send_json({"error": "仅限本机任务"}, 403)
                return self.submit_document(context, route, payload)
            return Handler.dispatch_post(self, route, payload)
        except course_tracks.CourseError as exc:
            return self.course_error(exc)
        except workspace_tasks.QueueFull as exc:
            return self.send_json({"error": str(exc)}, 429)
        except study.SessionConflict as exc:
            return self.send_json({"error": str(exc)}, 409)
        except KeyError as exc:
            return self.send_json({"error": str(exc)}, 404)
        except (ValueError, RuntimeError, OSError) as exc:
            return self.send_json({"error": str(exc)}, 400)
        finally:
            for variable, token in ((llm._DEADLINE, deadline_token), (llm._REQUEST_CONFIG, cfg_token),
                                    (workspaces.DOCUMENTS, doc_token), (workspaces.ACTIVE, context_token)):
                if token is not None:
                    variable.reset(token)

    def submit_document(self, context, route, payload):
        doc_id, _, _ = document(payload)
        generation = workspaces.DOCUMENTS.get()[doc_id]

        def perform(task):
            workspaces.TASK.set(task)
            llm._TASK_CANCEL.set(task.cancelled)

            def respond(result, code=200):
                if code >= 400:
                    raise ValueError(result.get("error", "任务失败"))
                return result
            handler = copy.copy(self)
            handler.send_json = respond
            return handler.dispatch_post(route, payload)

        task = task_pool().submit(context.workspace, route.removeprefix("/api/"), perform,
                                  doc_id=doc_id, doc_generation=generation)
        return self.send_json({"task_id": task.task_id}, 202)

    def code_post(self, context, parts, payload, snapshot):
        import study
        scoped = isinstance(context, course_tracks.CourseTrack)
        if parts == ["roadmap"]:
            if scoped:
                return self.send_json({"error": "课程路线通过已发布框架管理"}, 400)
            study.save_roadmap(context, payload)
            return self.send_json(study.skill_graph(context))
        if parts == ["sessions"]:
            return self.send_json(study.public_session(study.save_session(context, payload)))
        if len(parts) == 3 and parts[0] == "sessions":
            if scoped and parts[2] == "reveal-answer":
                return self.send_json(study.reveal_course_answer(context, parts[1], payload))
            if scoped and parts[2] not in ("start", "chat"):
                return self.send_json({"error": "unknown api"}, 404)
            if parts[2] == "import-browser":
                return self.send_json(study.import_browser(context, parts[1], payload))
            if parts[2] == "confirm-outline":
                return self.send_json(study.confirm_outline(context, parts[1], payload))
            if parts[2] == "start":
                mode = payload.get("mode") or "checkpoint"
                if mode not in ("checkpoint", "llm"):
                    raise ValueError("开讲模式无效")
                if mode == "llm" and payload.get("config_revision") != snapshot["revision"]:
                    raise study.SessionConflict("模型配置已变化，请刷新")
                row = study.session(context, parts[1])
                if payload.get("revision") is not None and payload.get("revision") != row["revision"]:
                    raise study.SessionConflict("会话已变化，请刷新")
                pool = task_pool()
                with workspaces.LOCK:
                    existing = study.get_active_start_task(row["session_id"], row["revision"], pool)
                    if existing:
                        return self.send_json({"task_id": existing, "reused": True,
                                               **({"track_id": context.track_id} if scoped else {})}, 202)
                    def perform(task):
                        llm._TASK_CANCEL.set(task.cancelled)
                        try:
                            return study.start_lesson_session(context, row, task, mode=mode)
                        finally:
                            study.clear_start_task(row["session_id"], row["revision"], task.task_id)

                    token = llm._DEADLINE.set(time.monotonic() + 180)
                    try:
                        task = pool.submit("code", "tutor-start", perform, doc_id=context.track_id if scoped else None)
                        study.register_start_task(row["session_id"], row["revision"], task.task_id)
                        return self.send_json({"task_id": task.task_id, "reused": False,
                                               **({"track_id": context.track_id} if scoped else {})}, 202)
                    finally:
                        llm._DEADLINE.reset(token)
            if parts[2] == "chat":
                if payload.get("config_revision") != snapshot["revision"]:
                    raise study.SessionConflict("模型配置已变化，请刷新")
                row = study.session(context, parts[1])
                if payload.get("revision") is not None and payload.get("revision") != row["revision"]:
                    raise study.SessionConflict("会话已变化，请刷新")
                message, choice = payload.get("message"), payload.get("help_choice")
                def perform(task):
                    llm._TASK_CANCEL.set(task.cancelled)
                    if scoped:
                        return study.coach_session(context, row, message, choice, task,
                                                   exercise_id=payload.get("exercise_id"))
                    return study.coach_session(context, row, message, choice, task)

                token = llm._DEADLINE.set(time.monotonic() + 180)
                try:
                    task = task_pool().submit("code", "tutor", perform, doc_id=context.track_id if scoped else None)
                    return self.send_json({"task_id": task.task_id,
                                           **({"track_id": context.track_id} if scoped else {})}, 202)
                finally:
                    llm._DEADLINE.reset(token)
        return self.send_json({"error": "unknown api"}, 404)

    def legacy_study(self, payload):
        import study
        if not self.local_study():
            return self.send_json({"error": "仅限本机学习"}, 403)
        if self.headers.get("X-Study") != "1" or not payload:
            return self.send_json({"error": "请求无效"}, 400)
        if not _LEGACY_TUTOR_LIMIT.acquire(blocking=False):
            return self.send_json({"error": "导师连接已满"}, 429)
        cancelled = threading.Event()
        token = llm._TASK_CANCEL.set(cancelled)
        try:
            self.connection.settimeout(15)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            def emit(**event):
                try:
                    self.wfile.write((json.dumps(event) + "\n").encode())
                    self.wfile.flush()
                except (ConnectionError, socket.timeout):
                    cancelled.set()
                    raise

            try:
                emit(answer=study.coach(payload, lambda text: emit(delta=text)))
            except (ConnectionError, socket.timeout):
                self.close_connection = True
            except Exception as exc:
                try:
                    emit(error=str(exc))
                except (ConnectionError, socket.timeout):
                    self.close_connection = True
        finally:
            llm._TASK_CANCEL.reset(token)
            _LEGACY_TUTOR_LIMIT.release()

    def dispatch_post(self, route, payload):
        if route == "/api/discussion":
            import discussion
            return discussion.handle(self, payload)
        if route == '/api/export-notes':
            from urllib.parse import parse_qs, quote
            try:
                length=int(self.headers.get('Content-Length') or 0)
                if not 0 < length <= 12*1024*1024:
                    raise ValueError('导出内容大小无效')
                fields = ({key: [str(payload.get(key, ""))] for key in ("name", "content")}
                          if self.headers.get("Content-Type", "").split(";", 1)[0].lower() == "application/json"
                          else parse_qs(self.rfile.read(length).decode("utf-8")))
                context = workspaces.ACTIVE.get()
                Handler.check_workspace(context.workspace if context else "literature",
                                        fields.get("workspace", []))
                name=fields.get('name',[''])[0].replace('\\','/').split('/')[-1]
                ext=os.path.splitext(name)[1].lower()
                if ext not in ('.md','.html'):raise ValueError('导出格式无效')
                body=('\ufeff'+fields.get('content',[''])[0]).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8' if ext=='.html' else 'text/markdown; charset=utf-8')
                self.send_header('Content-Disposition',"attachment; filename=studyone-notes%s; filename*=UTF-8''%s" % (ext,quote(name,safe='')))
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.end_headers();self.wfile.write(body)
            except (ValueError,UnicodeError) as exc:
                self.send_json({'error':str(exc)},400)
            return
        if route == "/api/upload":
            return self.handle_upload()
        if route not in ("/api/equation-read", "/api/table-read", "/api/table-region", "/api/figure-catalogue", "/api/compare", "/api/parse", "/api/jump1", "/api/annotate", "/api/repro",
                         "/api/open", "/api/store", "/api/zhihu", "/api/paper/delete", "/api/explain",
                         "/api/settings", "/api/settings/test", "/api/claim-check", "/api/ask-check"):
            return self.send_json({"error": "unknown api"}, 404)
        try:
            if route == '/api/table-region':
                _, full, _ = paper_sha(payload)
                return self.send_json(table_reader.read_region(full, payload))
            if route == '/api/table-read':
                sha,full,rel = paper_sha(payload)
                parsed = reader_parse(payload, sha, full)
                idx = payload.get('idx')
                identifier = payload.get('item_id')
                if identifier is not None and (not isinstance(identifier, str) or not identifier or len(identifier) > 120):
                    raise ValueError('表格标识无效')
                if identifier is None and type(idx) is not int:
                    raise ValueError('表格段号无效')
                return self.send_json(table_reader.read_table(full, parsed, idx, item_id=identifier))
            if route == '/api/figure-catalogue':
                if 'page' in payload:
                    return self.send_json(page_targets(payload))
                sha,full,rel=paper_sha(payload)
                parsed = reader_parse(payload, sha, full)
                import equation_catalogue
                items=figure_catalogue.catalogue(full,parsed)
                return self.send_json({'index_version':figure_catalogue.INDEX_VERSION,'items':items,
                                       'equations':[] if parsed.get("ocr_book") else equation_catalogue.catalogue(full,items)})
            if route == '/api/equation-read':
                import equation_reader
                sha, full, _ = paper_sha(payload)
                parsed = reader_parse(payload, sha, full)
                return self.send_json(equation_reader.complete(full,parsed,payload.get('equation_id'),payload.get('region')))
            if route == '/api/compare':
                paths = payload.get('paths')
                if not isinstance(paths,list) or not 2 <= len(paths) <= 3 or any(not isinstance(path,str) for path in paths) or len(set(paths)) != len(paths):
                    raise ValueError('请选择两到三篇不同论文')
                documents=[]
                seen_hashes=set()
                for path in paths:
                    sha,full,rel=paper_sha({'path':path})
                    if sha in seen_hashes:
                        raise ValueError('所选文件包含同一论文的副本，请选择不同论文')
                    seen_hashes.add(sha)
                    bundle=store.load(sha) or {}
                    parsed=bundle.get('parse')
                    if not parsed or parsed.get('parse_version') != m1_parse.PARSE_VERSION:
                        raise ValueError('请先打开并完成所选论文的解析')
                    documents.append({'path':rel,'file':os.path.basename(full),'parse':parsed,'sha':sha})
                comparison = paper_compare.compare_documents(documents)
                if payload.get('explain') is True:
                    cfg = llm.config()
                    summaries = []
                    total = {}
                    for column, document in enumerate(documents):
                        sources = paper_compare.summary_sources(comparison, column, document['parse'])
                        key = paper_compare.cache_key(sources, cfg)
                        with _STORE_LOCK:
                            cached = ((store.load(document['sha']) or {}).get('comparison_summaries') or {}).get(key)
                        if cached and (payload.get('refresh') is not True or
                                       all(topic in cached.get('items', {}) for topic in paper_compare.TOPICS)):
                            summaries.append({**cached, 'cached': True, 'sources':sources})
                            continue
                        try:
                            result = paper_compare.summarize(sources, cfg)
                            total = llm.merge_usage(total, result['usage'])
                            if result['items']:
                                with _STORE_LOCK:
                                    store.merge(document['sha'], {'comparison_summary': {'key':key, 'result':result}}, path=document['path'])
                            summaries.append({**result, 'cached':False, 'sources':sources})
                        except (ValueError, RuntimeError, TypeError, KeyError) as error:
                            summaries.append({'items':{}, 'error':str(error), 'cached':False})
                    comparison['summaries'] = summaries
                    comparison['meta'] = {'usage':total, 'cost':llm.usage_info(total, cfg['model'])}
                    comparison['note'] = '中文概括已逐篇自动核对原文；仅覆盖下列候选材料，缺失不代表全文未讨论。不同任务、样本与指标不直接排名。'
                return self.send_json(comparison)
            if route == "/api/paper/delete":
                return self.send_json(delete_paper(payload))
            if route == "/api/explain":
                sha, full, rel = paper_sha(payload)
                parsed = reader_parse(payload, sha, full)
                idx = payload.get('idx')
                if type(idx) is not int:
                    raise ValueError('段号无效')
                sources = paragraph_explain.sources_for(parsed,idx)
                cfg = llm.config()
                key = paragraph_explain.cache_key(sources,cfg)
                with _STORE_LOCK:
                    cached = ((store.load(sha) or {}).get('paragraph_explanations') or {}).get(key)
                if cached:
                    return self.send_json({'explanation':cached,'cached':True})
                result = paragraph_explain.complete(sources,cfg)
                with _STORE_LOCK:
                    store.merge(sha,{'paragraph_explanation':result},path=rel)
                return self.send_json({'explanation':result,'cached':False})
            if route == "/api/parse":
                return self.send_json(parse_cached(payload))
            if route == "/api/zhihu":
                return self.send_json(zhihu_cached(payload))
            if route == "/api/open":
                return self.send_json({**open_paper(payload), 'page_index':figure_catalogue.INDEX_VERSION})
            if route == "/api/store":
                return self.send_json(save_paper(payload))
            if route == "/api/repro":
                return self.send_json(repro_cached(payload))
            if route == "/api/ask-check":
                sha, _full, rel = paper_sha(payload)
                with _STORE_LOCK:
                    book = store.load(sha) or {}
                record = next((r for r in book.get("asks",[]) if r.get("id")==payload.get("ask_id")), None)
                if not record:
                    return self.send_json({"error":"追问记录不存在或已删除"},400)
                key = ask_check.cache_key(record,llm.config())
                cached = (book.get("ask_reviews") or {}).get(key)
                if cached:return self.send_json({"review":cached,"cached":True})
                result = ask_check.review(record)
                with _STORE_LOCK:
                    current = store.load(sha) or {}
                    if not any(r.get("id")==record["id"] for r in current.get("asks",[])):
                        return self.send_json({"error":"该记录已被删除，核查结果未保存"},400)
                    store.merge(sha,{"ask_review":result},path=rel)
                return self.send_json({"review":result,"cached":False})
            if route == "/api/claim-check":
                sha, _full, rel = paper_sha(payload)
                parsed = reader_parse(payload, sha, _full)
                with _STORE_LOCK:
                    book = store.load(sha) or {}
                claim = next((c for c in (book.get("summary") or {}).get("claims", [])
                              if c.get("idx") == payload.get("idx") and c.get("claim") == payload.get("claim")), None)
                if not claim:
                    return self.send_json({"error":"摘要记录已变化或尚未保存，请重新打开论文后核查"}, 400)
                source = next((p["text"] for p in parsed["paras"] if llm.pidx(p) == claim["idx"]), None)
                if source is None:
                    return self.send_json({"error":"所引段落不可用"}, 400)
                key = claim_check.cache_key(claim,source,llm.config())
                cached = (book.get("claim_reviews") or {}).get(key)
                if cached:
                    return self.send_json({"review":cached,"cached":True})
                result = claim_check.review(claim,source)
                with _STORE_LOCK:
                    store.merge(sha,{"claim_review":result},path=rel)
                return self.send_json({"review":result,"cached":False})
            if route == "/api/annotate":
                batch = [int(x) for x in (payload.get("batch") or [])][:6]
                if not batch:
                    return self.send_json({"error": "batch 为空"}, 400)
                sha, full, _ = paper_sha(payload)
                parsed = reader_parse(payload, sha, full)
                items, meta = llm.annotate_batch(parsed, batch)
                return self.send_json({"file": parsed["file"], "items": items, "meta": meta})
            sha, _full, rel = paper_sha(payload)
            parsed = reader_parse(payload, sha, _full)
            summary, meta = summary_pipeline.complete(parsed)
            with _STORE_LOCK:
                store.merge(sha,{"summary":summary,"summary_meta":meta},path=rel)
            return self.send_json({
                "file": parsed["file"],
                "count": parsed["count"],
                "summary": summary,
                "meta": meta,
            })
        except Exception as exc:
            return self.send_json({"error": str(exc)}, 400)


def main():
    addr = (HOST, PORT)
    task_pool()
    if not DEMO and HOST in ("localhost", "127.0.0.1"):
        context = workspaces.WorkspaceContext("code", Path(ROOT).resolve())
        course_tracks.recover_staged_uploads(context)
        course_ingest_manager(context)
    srv = ThreadingHTTPServer(addr, Handler)
    print("StudyOne backend  ->  http://%s:%d" % addr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
