"""Document-local discussions; one generation, explicit evidence review."""
import copy
import json
import re
import threading
import time
import uuid
import urllib.request
import tempfile

import llm
import store
import workspace_store as workspaces

ACTIVE = {}


def sessions(book):
    result = copy.deepcopy(book.get('discussion_sessions', {}))
    linked = {r['id'] for session in result.values() for r in session.get('messages', [])}
    for record in book.get('asks', []):
        if record['id'] in linked:
            continue
        sid = 'legacy-' + record['id']
        result.setdefault(sid, {'id': sid, 'title': record['q'][:80], 'messages': [record]})
    return result


def validate_images(images):
    if not isinstance(images, list) or len(images) > 2:
        raise ValueError('每条消息最多两张图片')
    if any(not isinstance(image, dict) or not isinstance(image.get('url'), str) or len(image['url']) > 2_000_000 for image in images):
        raise ValueError('图片过大，请缩小后重试')
    clean = [{'url': image['url'], 'label': str(image.get('label', '图片'))[:120]} for image in images]
    for original, image in zip(images, clean):
        bounds = original.get('bounds')
        page = original.get('page')
        if type(page) is int and page > 0 and isinstance(bounds, list) and len(bounds) == 4:
            if all(type(n) in (int, float) and 0 <= n <= 1 for n in bounds) and bounds[2] > bounds[0] and bounds[3] > bounds[1]:
                image.update(page=page, bounds=bounds)
    if clean:
        import subscription
        with tempfile.TemporaryDirectory() as directory:
            subscription.prepare([{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': image['url']}} for image in clean]}], directory, False)
    return clean


def answer(parsed, question, idx, prior, emit, cancel, images=None):
    images = images or []
    context_images = images or next((r['images'] for r in reversed(prior) if r.get('images')), [])
    paras = parsed['paras']
    ids = []
    if type(idx) is int and 0 <= idx < len(paras):
        ids.append(idx)
    for record in prior[-3:]:
        ids.extend(record.get('used', []))
    ids.extend(llm.retrieve(parsed, question, 4, exclude=idx))
    ids = list(dict.fromkeys(i for i in ids if type(i) is int and 0 <= i < len(paras)))[:8]
    if not ids:
        ids = list(range(min(3, len(paras))))
    sources = [{'idx': i, 'page': paras[i]['page'], 'text': paras[i]['text'][:2500]} for i in ids]
    messages = [{'role': 'system', 'content': llm.ASK_SYSTEM + '\n历史回答仅为对话上下文，不是原文证据。仅引用本轮提供的原文；材料不足明确说明。'}]
    for record in prior[-3:]:
        messages.extend([{'role': 'user', 'content': record['q'][:2000]},
                         {'role': 'assistant', 'content': record['a'][:4000]}])
    prompt = json.dumps({'sources': sources, 'question': question,
                         'image_labels': [image.get('label', '图片') for image in context_images]}, ensure_ascii=False)
    content = [{'type': 'text', 'text': prompt}]
    content.extend({'type': 'image_url', 'image_url': {'url': image['url']}} for image in context_images)
    messages.append({'role': 'user', 'content': content if context_images else prompt})
    cfg = llm.vision_config() if context_images else llm.config()
    emit(status='正在连接模型')
    if cfg.get('provider') in ('cli', 'app', 'agy'):
        import subscription
        text = subscription.run(cfg['provider'], messages, 180, delta=lambda t: emit(delta=t),
                                model=cfg.get('codex_model', ''), effort=cfg.get('effort', ''), cancel=cancel)
    else:
        body = {'model': cfg['model'], 'messages': messages, 'stream': True, 'max_tokens': 1800}
        req = urllib.request.Request(cfg['base'] + '/chat/completions', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + cfg['key']})
        parts = []
        with llm._open(req, 180) as response:
            for line in response:
                if cancel.is_set():
                    raise RuntimeError('已停止')
                if not line.startswith(b'data:'):
                    continue
                raw = line[5:].strip()
                if raw == b'[DONE]':
                    break
                event = json.loads(raw)
                for choice in event.get('choices', []):
                    if choice.get('finish_reason') in ('length', 'content_filter'):
                        raise RuntimeError('回答未完整生成，请重试')
                    chunk = choice.get('delta', {}).get('content') or ''
                    parts.append(chunk)
                    if chunk:
                        emit(delta=chunk)
        text = ''.join(parts)
    if cancel.is_set() or not text.strip():
        raise RuntimeError('已停止或未返回回答')
    refs = [int(a or b) for a, b in re.findall(r'\[\s*#(\d+)\s*\]|#(\d+)', text)]
    return {'id': 'q' + uuid.uuid4().hex, 'q': question, 'a': text, 'idx': idx,
            'ts': int(time.time()), 'sources': sources, 'used': ids,
            'cited': [i for i in refs if i in ids], 'unverified_citations': [i for i in refs if i not in ids],
            'citation_version': 1, 'auto_review': 'manual', 'images': images, 'uses_image': bool(context_images)}


def handle(handler, payload):
    import server
    if not handler.local_study():
        return handler.send_json({'error': '仅限本机同源使用'}, 403)
    sha, full, rel = server.paper_sha(payload)
    action = payload.get('action', 'list')
    images = validate_images(payload.get('images', [])) if action == 'send' else []
    def prepare_request():
        sid = payload.get("session_id")
        key = (store.store_path(sha), sid)
        with workspaces.LOCK:
            all_sessions = sessions(store.load(sha) or {})
            if action == 'list':
                return ({'sessions': list(all_sessions.values())}, 200)
            if action == 'stop':
                if key in ACTIVE:
                    ACTIVE[key].set()
                return ({'ok': True}, 200)
            if sid and sid not in all_sessions and not (action == 'send' and isinstance(sid, str) and re.fullmatch(r'[a-f0-9]{32}', sid)):
                return ({'error': '讨论不存在'}, 404)
            if key in ACTIVE:
                return ({'error': '该讨论正在生成，请先停止'}, 409)
            if action in ('rename', 'delete'):
                if not sid:
                    return ({'error': '请选择讨论'}, 400)
                # Materialize legacy discussions once, retaining original asks for review.
                if action == 'delete':
                    all_sessions[sid]['deleted'] = True
                else:
                    all_sessions[sid]['title'] = str(payload.get('title', '')).strip()[:80] or '讨论'
                store.merge(sha, {'discussion_sessions': all_sessions}, path=rel)
                return ({'ok': True}, 200)
            question = str(payload.get('question', '')).strip() or ('请解读这张图，说明图中信息、结论与不确定性。' if images else '')
            if action != 'send' or not 1 <= len(question) <= 8000:
                return ({'error': '问题长度应为 1–8000 字'}, 400)
            sid = sid or uuid.uuid4().hex
            key = (store.store_path(sha), sid)
            session = all_sessions.get(sid) or {'id': sid, 'title': question[:40], 'messages': []}
            if session.get('deleted'):
                return ({'error': '讨论已删除'}, 404)
            cancel = threading.Event()
            all_sessions[sid] = session
            store.merge(sha, {'discussion_sessions': all_sessions}, path=rel)
            ACTIVE[key] = cancel
        return {"session": session, "sid": sid, "cancel": cancel, "key": key, "question": question}

    prepared = prepare_request()
    if isinstance(prepared, tuple):
        return handler.send_json(*prepared)
    session, sid, cancel, key, question = (prepared[k] for k in ("session", "sid", "cancel", "key", "question"))
    token = llm._TASK_CANCEL.set(cancel)
    try:
        handler.connection.settimeout(15)
        handler.send_response(200)
        handler.send_header('Content-Type', 'application/x-ndjson; charset=utf-8')
        handler.send_header('Connection', 'close')
        handler.end_headers()
        handler.close_connection = True

        def emit(**event):
            handler.wfile.write((json.dumps(event, ensure_ascii=False) + '\n').encode())
            handler.wfile.flush()

        emit(session_id=sid, status='正在读取原文')
        parsed = server.reader_parse(payload, sha, full)
        emit(status='等待模型名额')
        record = answer(parsed, question, payload.get('idx'), session['messages'], emit, cancel, images=images)
        record['discussion_id'] = sid
        record['discussion_title'] = session['title']
        with workspaces.LOCK:
            if cancel.is_set():
                raise RuntimeError('已停止')
            current = sessions(store.load(sha) or {})
            latest = current.get(sid, session)
            if latest.get('deleted'):
                raise RuntimeError('讨论已删除')
            latest['messages'].append(record)
            current[sid] = latest
            store.merge(sha, {'discussion_sessions': current, 'ask': record}, path=rel)
        emit(record=record)
    except (ConnectionError, OSError):
        cancel.set()
    except Exception as exc:
        try:
            emit(error=str(exc))
        except (ConnectionError, OSError, UnboundLocalError):
            cancel.set()
    finally:
        llm._TASK_CANCEL.reset(token)
        with workspaces.LOCK:
            ACTIVE.pop(key, None)
