"""Content-hashed local paper library persisting parse, summary, annotations, repro, notes, and asks."""
import hashlib
import json
import os
import time
import note_anchors
import notebook_records

ROOT = os.path.dirname(os.path.abspath(__file__))
STORE_DIR = os.path.join(ROOT, "store")
DEFAULT_STORE_DIR = STORE_DIR
_REMOVED_RECORDS = set()


def allow_updates(sha):
    _REMOVED_RECORDS.discard(sha)


def _active():
    from workspace_store import ACTIVE
    return ACTIVE.get()


def _ensure_dir():
    if _active():
        return
    if not os.path.isdir(STORE_DIR):
        os.makedirs(STORE_DIR, exist_ok=True)


def sha_of(path, chunk=1 << 20):
    """Compute chunked SHA-256 content hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def store_path(sha):
    context = _active()
    return context.record(sha) if context else os.path.join(STORE_DIR, "%s.json" % sha[:12])


def load(sha):
    p = store_path(sha)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("sha") != sha:
        return None
    return data


def save(sha, data):
    context = _active()
    if context:
        from workspace_store import DOCUMENTS, LOCK, TASK, atomic_json
        with LOCK:
            current = context.lookup(sha)
            expected = (DOCUMENTS.get() or {}).get(sha)
            if current is None or (expected is not None and current["generation"] != expected):
                raise ValueError("文档代次已变更，结果未保存")
            data = {**data, "sha": sha, "updated": int(time.time())}
            task = TASK.get()
            if task is None:
                atomic_json(context.record(sha), data)
            else:
                task.commit(lambda: atomic_json(context.record(sha), data))
            return data
    if sha in _REMOVED_RECORDS:
        raise ValueError('论文记录已删除，本次后台结果不再保存')
    _ensure_dir()
    data = dict(data)
    data["sha"] = sha
    data["updated"] = int(time.time())
    p = store_path(sha)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, p)
    return data


def delete(sha, block_updates=False):
    """Delete paper store record; optionally block background updates from recreating it."""
    p = store_path(sha)
    if block_updates:
        _REMOVED_RECORDS.add(sha)
    if os.path.isfile(p):
        os.remove(p)
        return True
    return False


def merge(sha, patch, path=None):
    """Incrementally merge partial paper results and user records into the store file."""
    bookmark = patch.get('reading_bookmark')
    if isinstance(bookmark, dict) and 'bookmarks' in bookmark:
        marks = bookmark['bookmarks']
        if not isinstance(marks, list):
            raise ValueError('书签格式不正确')
        counts = {}
        for mark in marks:
            if not isinstance(mark, dict) or type(mark.get('page')) is not int or mark['page'] < 1:
                raise ValueError('书签页码不正确')
            page = mark['page']
            counts[page] = counts.get(page, 0) + 1
            if counts[page] > 3:
                raise ValueError('每页最多添加三个书签')
    data = load(sha) or {"sha": sha, "notes": [], "entries": [], "asks": [], "annots": {}, "highlights": []}
    if isinstance(patch.get('parse'), dict):
        data['notes'] = note_anchors.migrate(data.get('notes', []), data.get('parse'), patch['parse'])
    for k in ("parse", "summary", "summary_meta", "repro", "zhihu", "usage", "file", "size", "reading_goal", "reading_discipline", "reading_bookmark", "repro_resources", "book_progress"):
        if k in patch and patch[k] is not None:
            data[k] = patch[k]
    if path:
        data["path"] = path

    if "annots" in patch:
        cur = data.get("annots") or {}
        incoming = patch["annots"] or {}
        if isinstance(incoming, dict):
            for k, v in incoming.items():
                cur[str(k)] = v
        elif isinstance(incoming, list):
            for v in incoming:
                if isinstance(v, dict) and v.get("idx") is not None:
                    cur[str(v["idx"])] = v
        data["annots"] = cur

    if "ask_review" in patch:
        item=patch["ask_review"]
        data.setdefault("ask_reviews",{})[item["id"]]=item

    if "claim_review" in patch:
        item = patch["claim_review"]
        data.setdefault("claim_reviews", {})[item["id"]] = item
    if "paragraph_explanation" in patch:
        item = patch['paragraph_explanation']
        data.setdefault('paragraph_explanations',{})[item['id']] = item

    if "comparison_summary" in patch:
        entry = patch["comparison_summary"]
        data.setdefault("comparison_summaries", {})[entry["key"]] = entry["result"]
    if "repro_profile" in patch:
        entry = patch["repro_profile"]
        data.setdefault("repro_profiles", {})[entry["key"]] = entry["result"]

    if "figure_record" in patch:
        record = patch["figure_record"]
        # Constructed only by the figure endpoint without screenshots or base64 data.
        if isinstance(record, dict) and record.get("id"):
            records = data.setdefault("figures", [])
            records[:] = [r for r in records if r.get("id") != record["id"]]
            records.append(record)

    if 'entry' in patch:
        item = notebook_records.entry(patch['entry'])
        data['entries'] = notebook_records.upsert(data.get('entries', []), item)
    if 'del_entry' in patch:
        nid = notebook_records.record_id(patch['del_entry'])
        data['entries'] = [n for n in data.get('entries', []) if n.get('id') != nid]

    if "note" in patch:
        item = notebook_records.note(patch['note'])
        # Undo supplies the full original record: preserve its anchor exactly.
        if 'anchor_status' not in item:
            item = note_anchors.attach_current(item, data.get('parse'))
        data['notes'] = notebook_records.upsert(data.get('notes', []), item)

    if 'edit_note' in patch:
        request = patch['edit_note']
        if not isinstance(request, dict) or set(request) != {'id', 'text'}:
            raise ValueError('批注编辑格式无效')
        nid = notebook_records.record_id(request['id'])
        content = notebook_records.text(request['text'], '批注', 20000, required=True)
        note = next((n for n in data.get('notes', []) if n.get('id') == nid), None)
        if note is None:
            raise ValueError('批注不存在')
        note['text'] = content

    if "del_note" in patch:
        nid = notebook_records.record_id(patch["del_note"])
        data["notes"] = [n for n in data.get("notes", []) if n.get("id") != nid]

    if 'note_reanchor' in patch:
        request = patch['note_reanchor']
        parsed = data.get('parse') or {}
        if not isinstance(request, dict) or request.get('parse_version') != parsed.get('parse_version'):
            raise ValueError('解析版本已变更，请重新打开论文后定位')
        idx = request.get('idx')
        para = next((p for p in parsed.get('paras', []) if type(idx) is int and p.get('i') == idx), None)
        if para is None or para.get('selectable') is False:
            raise ValueError('定位段落不存在')
        note = next((n for n in data.get('notes', []) if n.get('id') == request.get('id')), None)
        if note is None:
            raise ValueError('笔记不存在')
        note['anchor_source'] = {'idx': idx, 'page': para.get('page'), 'text': para['text'], 'parse_version': parsed.get('parse_version')}
        note.update(idx=idx, anchor_indices=[idx], anchor_status='attached', anchor_reason='manual')

    if "discussion_sessions" in patch:
        data["discussion_sessions"] = patch["discussion_sessions"]

    if "ask" in patch and isinstance(patch["ask"], dict):
        data.setdefault("asks", []).append(patch["ask"])

    if "del_figure" in patch:
        data["figures"] = [r for r in data.get("figures", []) if r.get("id") != patch["del_figure"]]
    if "del_ask" in patch:
        data["asks"] = [r for r in data.get("asks", []) if r.get("id") != patch["del_ask"]]
        data["ask_reviews"] = {k:r for k,r in data.get("ask_reviews",{}).items() if r.get("ask_id") != patch["del_ask"]}

    if "highlight" in patch:
        hl = _normalize_highlight(patch["highlight"])
        items = list(data.get("highlights") or [])
        items = [r for r in items if isinstance(r, dict) and r.get("id") != hl["id"]]
        items.append(hl)
        data["highlights"] = items

    if "del_highlight" in patch:
        hid = str(patch["del_highlight"] or "").strip()
        if hid:
            data["highlights"] = [r for r in (data.get("highlights") or []) if isinstance(r, dict) and r.get("id") != hid]

    return save(sha, data)


HIGHLIGHT_COLORS = ("yellow", "green", "blue", "pink", "purple")


def _normalize_highlight(raw):
    if not isinstance(raw, dict):
        raise ValueError("荧光标记格式不正确")
    hid = str(raw.get("id") or "").strip()
    if not hid or len(hid) > 80:
        raise ValueError("荧光标记 ID 无效")
    page = raw.get("page")
    if type(page) is not int or page < 1:
        raise ValueError("荧光标记页码无效")
    color = str(raw.get("color") or "").strip().lower()
    if color not in HIGHLIGHT_COLORS:
        raise ValueError("不支持的荧光标记颜色")
    rects_raw = raw.get("rects")
    if not isinstance(rects_raw, list) or not rects_raw or len(rects_raw) > 200:
        raise ValueError("荧光标记区域无效")
    rects = []
    for r in rects_raw:
        if not isinstance(r, dict):
            raise ValueError("荧光标记矩形无效")
        try:
            x, y, w, h = float(r["x"]), float(r["y"]), float(r["w"]), float(r["h"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("荧光标记坐标无效") from exc
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0):
            raise ValueError("荧光标记坐标超出范围")
        rects.append({"x": round(x, 6), "y": round(y, 6), "w": round(w, 6), "h": round(h, 6)})
    text = str(raw.get("text") or "").strip()[:4000]
    ts = raw.get("ts")
    ts_val = int(ts) if isinstance(ts, (int, float)) and ts > 0 else int(time.time() * 1000)
    return {"id": hid, "page": page, "color": color, "text": text, "rects": rects, "ts": ts_val}


def library():
    """Return locally stored paper records sorted by most recently updated."""
    _ensure_dir()
    rows = []
    context = _active()
    directory = context.state / "records" if context else STORE_DIR
    for name in os.listdir(directory) if os.path.isdir(directory) else []:
        if not name.endswith(".json"):
            continue
        if context and not context.lookup(name.removesuffix(".json")):
            continue
        try:
            with open(os.path.join(directory, name), "r", encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        parse = d.get("parse") or {}
        summary = d.get("summary") or {}
        rows.append({
            "sha": d.get("sha"),
            "file": d.get("file"),
            "path": d.get("path"),
            "updated": d.get("updated"),
            "paras": parse.get("count"),
            "pages": parse.get("pages"),
            "worth": summary.get("worth_reading"),
            "claims": len(summary.get("claims") or []),
            "terms": len(summary.get("glossary") or []),
            "annots": len(d.get("annots") or {}),
            "notes": len(d.get("notes") or []),
            "asks": len(d.get("asks") or []),
            "has_repro": bool(d.get("repro")),
        })
    rows.sort(key=lambda r: r.get("updated") or 0, reverse=True)
    return rows
