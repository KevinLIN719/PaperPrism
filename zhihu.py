"""Zhihu discussion search integration for paper terminology with per-paper caching."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import llm

ENDPOINT = "https://developer.zhihu.com/api/v1/content/zhihu_search"
SEARCH_PAGE = "https://www.zhihu.com/search?type=content&q="

MAX_QUERIES = 3
PER_QUERY = 3
COUNT = 5

CODE_MSG = {
    10001: ("error", "知乎说请求参数不对（10001）"),
    20001: ("auth", "知乎鉴权失败（20001）：Access Secret 不对或已过期"),
    30001: ("quota", "知乎额度/频率受限（30001）：今天的搜索额度用完了"),
    90001: ("error", "知乎内部错误（90001），过一会儿再试"),
}

EMPTY_MSG = {
    "nokey": "请在 PaperPrism 设置的「知乎拓展阅读」中填写自己的 Access Secret，保存后点「重试」。",
    "auth": "知乎鉴权失败：Access Secret 不对或已过期（去 developer.zhihu.com 个人中心看一眼）",
    "quota": "知乎今天的搜索额度用完了（5000 次/天），明天再来",
    "net": "连不上知乎（网络或代理问题）",
    "error": "知乎接口报错",
    "empty": "知乎上没有搜到和这些概念相关的讨论",
    "nocontent": "还没有摘要和批注，挑不出要搜的概念",
}


def has_secret():
    return bool(llm.zhihu_access_secret())


def manual_url(q):
    return SEARCH_PAGE + urllib.parse.quote(q or "")


def search(query, count=COUNT, timeout=20):
    """Run one Zhihu search, returning (items, err) without raising on network/API failures."""
    secret = llm.zhihu_access_secret()
    if not secret:
        return [], ("nokey", EMPTY_MSG["nokey"], None)
    qs = urllib.parse.urlencode({"Query": query, "Count": str(count)})
    req = urllib.request.Request(
        ENDPOINT + "?" + qs,
        headers={
            "Authorization": "Bearer " + secret,
            "X-Request-Timestamp": str(int(time.time())),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        msg = None
        try:
            msg = json.loads(body).get("Message")
        except Exception:
            pass
        if exc.code in (401, 403):
            return [], ("auth", EMPTY_MSG["auth"], exc.code)
        if exc.code == 429:
            return [], ("quota", EMPTY_MSG["quota"], exc.code)
        return [], ("net", "知乎返回 HTTP %s%s" % (exc.code, ("：" + msg) if msg else ""), exc.code)
    except Exception as exc:
        return [], ("net", "%s（%s）" % (EMPTY_MSG["net"], exc), None)

    try:
        data = json.loads(body)
    except Exception:
        return [], ("error", "知乎返回的不是 JSON：%s" % body[:120], None)

    code = data.get("Code")
    if code != 0:
        kind, text = CODE_MSG.get(code, ("error", "知乎报错 %s：%s" % (code, data.get("Message"))))
        return [], (kind, text, code)

    items = ((data.get("Data") or {}).get("Items")) or []
    return [_slim(it) for it in items if isinstance(it, dict)], None


_TAG = re.compile(r"<[^>]+>")


def _slim(it):
    """Trim Zhihu result item fields for UI display and storage."""
    text = _TAG.sub("", it.get("ContentText") or "")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 110:
        text = text[:110] + "…"
    return {
        "title": (it.get("Title") or "").strip(),
        "type": it.get("ContentType") or "",
        "url": it.get("Url") or "",
        "vote": it.get("VoteUpCount"),
        "comment": it.get("CommentCount"),
        "author": it.get("AuthorName") or "",
        "snippet": text,
        "auth": it.get("AuthorityLevel") or "",
    }


def _vocab(bundle):
    """Extract paper-specific Chinese/English vocabulary to filter off-topic Zhihu results."""
    toks = set()
    summary = bundle.get("summary") or {}
    for g in (summary.get("glossary") or []):
        if isinstance(g, dict):
            for k in ("term", "zh"):
                t = (g.get(k) or "").strip()
                if len(t) >= 2:
                    toks.add(t)
    for a in (bundle.get("annots") or {}).values():
        if not isinstance(a, dict):
            continue
        for t in (a.get("terms") or []):
            if isinstance(t, dict):
                for k in ("t", "zh"):
                    v = (t.get(k) or "").strip()
                    if len(v) >= 2:
                        toks.add(v)
    return [t for t in toks if len(t) >= 2]


def _score(item, vocab, q):
    """Count paper vocabulary hits in a Zhihu result excluding the query term itself."""
    text = ((item.get("title") or "") + " " + (item.get("snippet") or "")).lower()
    ql = (q or "").lower()
    hits = 0
    for t in vocab:
        tl = t.lower()
        if tl and tl not in ql and tl in text:
            hits += 1
    return hits


GENERIC = {"集成", "冗余", "正则化", "损失函数", "随机梯度下降", "反向传播", "过拟合",
           "归一化", "梯度下降", "神经网络", "深度学习", "机器学习"}


def pick_queries(bundle):
    """Select up to MAX_QUERIES specific terms from summary glossary and self-made annotations."""
    picks, seen = [], set()

    def add(term, zh, why):
        zh = (zh or "").strip()
        term = (term or "").strip()
        q = zh if len(zh) >= 2 else term
        if not q or q.lower() in seen or q in GENERIC:
            return
        seen.add(q.lower())
        picks.append({"q": q, "term": term or q, "zh": zh, "why": why})

    summary = bundle.get("summary") or {}
    for g in (summary.get("glossary") or []):
        if isinstance(g, dict):
            add(g.get("term"), g.get("zh"), "术语")

    for a in (bundle.get("annots") or {}).values():
        if not isinstance(a, dict) or not a.get("selfmade"):
            continue
        for t in (a.get("terms") or [])[:2]:
            if isinstance(t, dict):
                add(t.get("t"), t.get("zh"), "本文自创概念")

    # Prefer terms of 3+ characters while preserving relative glossary order.
    picks.sort(key=lambda p: 0 if len(p["zh"] or p["q"]) >= 3 else 1)
    return picks[:MAX_QUERIES]


DISCUSSION_TOPICS = (
    ('concept', '概念理解', ''),
    ('experiment', '实验设计', '实验设计'),
    ('reproduce', '复现困难', '复现 问题'),
)


def pick_topic_queries(bundle):
    terms = pick_queries(bundle)
    if not terms:
        return []
    # Reuse the primary paper term across all three discussion topics.
    anchor = terms[0]
    return [{**anchor, 'q': (anchor['q'] + ' ' + suffix).strip(),
             'topic': key, 'topic_name': name, 'why': name}
            for key, name, suffix in DISCUSSION_TOPICS][:MAX_QUERIES]


def topic_matches(item, topic):
    text = (item.get('title') or '') + ' ' + (item.get('snippet') or '')
    patterns = {
        'experiment': r'实验|测试|对照|样本|评测|测量|温度|experimental|protocol|evaluation|test',
        'reproduce': r'复现|代码|源码|超参数|训练设置|训练参数|依赖|环境配置|报错|踩坑|复做|reproduc|implement|github|source code',
    }
    return topic not in patterns or bool(re.search(patterns[topic], text, re.I))

def build_card(bundle, refresh=False):
    """Build or return cached Zhihu discussion card as (card, is_cached)."""
    cached = bundle.get("zhihu")
    if cached and cached.get("status") in ("ok", "empty") and not refresh:
        card = dict(cached)
        if any(q.get('topic') for q in cached.get('queries', [])):
            card['queries'] = [{**q, 'items':[item for item in q.get('items',[]) if topic_matches(item,q.get('topic'))]}
                               for q in cached['queries']]
            card['total'] = sum(len(q['items']) for q in card['queries'])
            if not card['total']:
                card['status'],card['error']='empty',EMPTY_MSG['empty']
        card["cached"] = True
        return card, True

    queries = pick_topic_queries(bundle)
    if not queries:
        return {
            "status": "nocontent",
            "error": EMPTY_MSG["nocontent"],
            "ts": int(time.time()),
            "queries": [],
            "total": 0,
            "asked": 0,
        }, False

    if not has_secret():
        return {
            "status": "nokey",
            "error": EMPTY_MSG["nokey"],
            "ts": int(time.time()),
            "queries": [{**q, "url": manual_url(q["q"]),
                         "items": [], "error": None} for q in queries],
            "total": 0,
            "asked": 0,
        }, False

    vocab = _vocab(bundle)
    out, seen_ids, kinds, weak = [], set(), [], []
    for q in queries:
        items, err = search(q["q"])
        scored = []
        for it in items:
            key = it.get("url") or it.get("title")
            if not it.get("title") or not it.get("url") or key in seen_ids:
                continue
            it["score"] = _score(it, vocab, q["q"])
            scored.append(it)
        strong = sorted([it for it in scored if it["score"] > 0 and topic_matches(it,q.get('topic'))], key=lambda x: -x["score"])
        kept = strong[:PER_QUERY]
        for it in kept:
            seen_ids.add(it.get("url") or it.get("title"))
        if not kept:
            weak.append(q["q"])
        e = None
        if err:
            kinds.append(err[0])
            e = err[1]
        out.append({**q, "url": manual_url(q["q"]),
                    "items": kept, "error": e})

    total = sum(len(x["items"]) for x in out)
    if total:
        status, error = "ok", None
    else:
        # Report the most actionable error reason when all queries yield empty results.
        for k in ("auth", "quota", "net", "error", "nokey"):
            if k in kinds:
                status, error = k, EMPTY_MSG[k]
                break
        else:
            status, error = "empty", EMPTY_MSG["empty"]

    return {
        "status": status,
        "error": error,
        "ts": int(time.time()),
        "queries": out,
        "total": total,
        "asked": len(queries),
        "weak": weak,          # Queries that returned results unrelated to paper vocabulary.
    }, False


def quota_hint():
    """Return Zhihu integration availability and quota status for /api/health."""
    if not has_secret():
        return {"key_set": False, "note": EMPTY_MSG["nokey"]}
    return {"key_set": True, "endpoint": ENDPOINT, "daily_quota": 5000}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    path = sys.argv[1]
    with open(path, encoding="utf-8") as f:
        b = json.load(f)
    print("选词：", [q["q"] + "（" + q["why"] + "）" for q in pick_queries(b)])
    card, cached = build_card(b)
    print("状态：", card["status"], "| 条数:", card["total"], "| 缓存:", cached)
    for q in card["queries"]:
        print("\n[%s] %s" % (q["q"], q["why"]))
        if q.get("error"):
            print("   ! ", q["error"])
        for it in q["items"]:
            print("   -", it["type"], "|", it["title"][:50], "| 赞", it["vote"], "| 权威", it["auth"])
            print("     ", it["snippet"][:70])
