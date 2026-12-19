"""PaperPrism local HTTP backend serving PDF parsing, LLM endpoints, and static assets."""

import json
import os
import re
import sys
import threading
import traceback
from functools import lru_cache
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "vendor", "pymupdf_pkg"))

import llm  # noqa: E402
import ask_check  # noqa: E402
import ask_pipeline  # noqa: E402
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
_STORE_LOCK = threading.Lock()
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
    rel = (payload or {}).get("path", "")
    full = os.path.abspath(os.path.join(ROOT, rel))
    if not full.startswith(os.path.abspath(PAPERS_DIR)):
        raise ValueError("只能解析 papers/ 目录里的 PDF")
    if not full.lower().endswith(".pdf") or not os.path.isfile(full):
        raise ValueError("找不到这个 PDF：%s" % rel)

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
    rel = (payload or {}).get("path", "")
    full = os.path.abspath(os.path.join(ROOT, rel))
    stamp = None
    if os.path.isfile(full):
        stat = os.stat(full)
        stamp = (full, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        hit = _PARSE_CACHE.get(stamp)
        if hit is not None:
            return hit
    data = parse_request(payload)
    if stamp is not None:
        _PARSE_CACHE.clear()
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
    rel = (payload or {}).get("path", "")
    full = os.path.abspath(os.path.join(ROOT, rel))
    if not full.startswith(os.path.abspath(PAPERS_DIR)) or not full.lower().endswith(".pdf") or not os.path.isfile(full):
        raise ValueError("找不到这个 PDF：%s" % rel)
    sha = store.sha_of(full)
    store.allow_updates(sha)
    return sha, full, rel


@lru_cache(maxsize=4)
def _index_sha(path, size, modified, changed):
    return store.sha_of(path)


def page_targets(payload):
    """Read-only lazy geometry. Never reparse the paper or revive a deleted record."""
    number = payload.get('page')
    if type(number) is not int or number < 1:
        raise ValueError('图表页码无效')
    path = (Path(ROOT) / payload.get('path','')).resolve()
    if not path.is_relative_to(Path(PAPERS_DIR).resolve()) or path.suffix.lower() != '.pdf' or not path.is_file():
        raise ValueError('找不到这篇论文')
    stat = path.stat()
    sha = _index_sha(str(path),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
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
        return {"cached": False, "sha": sha, "path": rel, "file": os.path.basename(full)}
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
                "file": os.path.basename(full), "stale": True}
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
    return {"cached": True, "sha": sha, "path": rel, "file": data.get("file"), "bundle": data}


def save_paper(payload):
    """Merge incremental client results (parse, summary, annots, notes, asks) into the store."""
    sha, full, rel = paper_sha(payload)
    patch = {k: payload.get(k) for k in
             ("parse", "summary", "summary_meta", "repro", "annots", "note", "edit_note", "entry", "del_entry", "note_reanchor", "del_note", "ask", "usage", "del_figure", "del_ask", "reading_goal", "reading_discipline", "reading_bookmark", "repro_resources") if k in payload}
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
    }}
    if 'parse' in patch or 'note_reanchor' in patch:
        result['reading_bundle'] = {k: data.get(k) for k in
            ('notes', 'entries', 'asks', 'ask_reviews', 'reading_bookmark', 'figures', 'reading_goal', 'reading_discipline', 'repro_resources')}
    return result


def list_papers():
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


class Handler(SimpleHTTPRequestHandler):
    server_version = "PaperPrism/0.2"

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

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/health":
            return self.send_json({
                "ok": True,
                "demo": DEMO,
                "usd_cny": llm.USD_CNY,
                "llm": {
                    "model": llm.config()["model"],
                    "base": llm.config()["base"],
                    "key_set": llm.has_key(),
                },
                "zhihu": zhihu.quota_hint(),
            })
        if path == "/api/papers":
            return self.send_json({"papers": list_papers()})
        if path == "/api/settings":
            return self.send_json(llm.settings_info())
        if path == "/api/library":
            return self.send_json({"library": store.library()})
        if path.startswith("/api/"):
            return self.send_json({"error": "unknown api"}, 404)

        if path.startswith("/pdf/"):
            from urllib.parse import unquote
            rel = unquote(path[5:].lstrip("/"))
            target = os.path.abspath(os.path.join(PAPERS_DIR, rel))
            if not target.startswith(os.path.abspath(PAPERS_DIR)):
                return self.send_json({"error": "forbidden"}, 403)
            return self.send_file(target)

        if path in ("/", "", "/index.html"):
            path = "/reader.html"
        target = os.path.abspath(os.path.join(WEB_DIR, path.lstrip("/")))
        if not target.startswith(WEB_DIR):
            return self.send_json({"error": "forbidden"}, 403)
        self.send_file(target)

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

    def do_POST(self):
        route = self.path.split("?")[0]
        if route == '/api/export-notes':
            from urllib.parse import parse_qs, quote
            try:
                length=int(self.headers.get('Content-Length') or 0)
                if not 0 < length <= 12*1024*1024:
                    raise ValueError('导出内容大小无效')
                fields=parse_qs(self.rfile.read(length).decode('utf-8'))
                name=fields.get('name',[''])[0].replace('\\','/').split('/')[-1]
                ext=os.path.splitext(name)[1].lower()
                if ext not in ('.md','.html'):raise ValueError('导出格式无效')
                body=('\ufeff'+fields.get('content',[''])[0]).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8' if ext=='.html' else 'text/markdown; charset=utf-8')
                self.send_header('Content-Disposition',"attachment; filename=paperprism-notes%s; filename*=UTF-8''%s" % (ext,quote(name,safe='')))
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.end_headers();self.wfile.write(body)
            except (ValueError,UnicodeError) as exc:
                self.send_json({'error':str(exc)},400)
            return
        if route == "/api/upload":
            return self.handle_upload()
        if route not in ("/api/equation-read", "/api/table-read", "/api/table-region", "/api/figure-catalogue", "/api/compare", "/api/parse", "/api/jump1", "/api/annotate", "/api/ask", "/api/repro",
                         "/api/open", "/api/store", "/api/zhihu", "/api/paper/delete", "/api/explain",
                         "/api/settings", "/api/settings/test", "/api/figure", "/api/claim-check", "/api/ask-check"):
            return self.send_json({"error": "unknown api"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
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
            if route == "/api/settings":
                if DEMO:
                    return self.send_json({"error": "演示实例已锁定模型设置"}, 403)
                llm.save_settings(payload)
                return self.send_json(llm.settings_info())
            if route == "/api/settings/test":
                if DEMO:
                    return self.send_json({"ok": False, "error": "演示实例已锁定模型设置"})
                return self.send_json(llm.test_connection())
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
            if route == "/api/figure":
                sha, full, rel = paper_sha(payload)
                parsed = reader_parse(payload, sha, full)
                try:
                    result = figure.explain(full, parsed, payload)
                except figure.FigureOutputError as exc:
                    return self.send_json({"error": str(exc), "meta": exc.meta}, 400)
                with _STORE_LOCK:
                    store.merge(sha, {"figure_record": result["record"]}, path=rel)
                return self.send_json(result)
            if route == "/api/ask":
                q = (payload.get("question") or "").strip()
                if not q:
                    return self.send_json({"error": "问题为空"}, 400)
                idx = payload.get("idx")
                idx = int(idx) if isinstance(idx, (int, float)) else None
                sha, _full, rel = paper_sha(payload)
                parsed = reader_parse(payload, sha, _full)
                res = ask_pipeline.complete(parsed,q,idx=idx,summary=payload.get("summary"))
                patch = {"ask":res["record"]}
                if res.get("review"):patch["ask_review"] = res["review"]
                with _STORE_LOCK:
                    store.merge(sha,patch,path=rel)
                return self.send_json({"file":parsed["file"],**res})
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
            traceback.print_exc()
            self.send_json({"error": str(exc)}, 400)


def main():
    addr = (HOST, PORT)
    srv = ThreadingHTTPServer(addr, Handler)
    print("PaperPrism backend  ->  http://%s:%d" % addr)
    print("papers/ 里有 %d 篇 PDF" % len(list_papers()))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
