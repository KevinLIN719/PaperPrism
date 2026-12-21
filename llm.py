"""OpenAI-compatible LLM client, cost estimation, quote matching, summary, annotation, and Q&A helpers."""

import json
import os
import re
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"

# Precedence: settings.json > .env / environment variables > defaults.
SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
_SETTINGS = None

WORTH = ("值得精读", "扫结论即可", "与你不相关")
STRENGTH = ("强", "中", "弱")

# Pricing in USD per 1M tokens (DeepSeek Flash tier).
PRICES = {
    "flash": {"peak": {"hit": 0.006, "miss": 0.30, "out": 1.20},
              "offpeak": {"hit": 0.003, "miss": 0.15, "out": 0.60}},
}

# Unpriced models map to None rather than guessing.
PRICE_BY_MODEL = {
    "deepseek-chat": "flash",
    "deepseek-flash": "flash",
}

# Fixed USD-to-CNY conversion rate; overridable via USD_CNY.
USD_CNY = float(os.environ.get("USD_CNY") or "7.10")


def cost_cny(usd):
    """Convert USD cost to CNY, preserving None for unpriced models."""
    if usd is None:
        return None
    return round(float(usd) * USD_CNY, 6)


def price_key(model):
    return PRICE_BY_MODEL.get((model or "").strip().lower())


def is_peak(ts=None):
    """Return True during DeepSeek peak UTC hours (Mon-Fri 01:00-04:00 and 06:00-10:00)."""
    t = time.gmtime(time.time() if ts is None else ts)
    if t.tm_wday >= 5:
        return False
    return 1 <= t.tm_hour < 4 or 6 <= t.tm_hour < 10


def merge_usage(total, usage):
    """Accumulate token usage across multiple calls before computing cost."""
    out = dict(total or {})
    for k in ("prompt_tokens", "completion_tokens", "total_tokens",
              "prompt_cache_hit_tokens", "prompt_cache_miss_tokens"):
        out[k] = int(out.get(k) or 0) + int((usage or {}).get(k) or 0)
    for key in ("provider", "billing"):
        if (usage or {}).get(key):
            out[key] = usage[key]
    return out


def cost_usd(usage, model=None, ts=None):
    """Compute USD cost from token usage, separating cache hits and misses; None if unpriced."""
    pk = price_key(model or config()["model"])
    if not pk:
        return None
    u = usage or {}
    hit = int(u.get("prompt_cache_hit_tokens") or 0)
    miss = int(u.get("prompt_cache_miss_tokens") or 0)
    if not (hit or miss):
        miss = int(u.get("prompt_tokens") or 0)
    out = int(u.get("completion_tokens") or 0)
    p = PRICES[pk]["peak" if is_peak(ts) else "offpeak"]
    return round((hit * p["hit"] + miss * p["miss"] + out * p["out"]) / 1000000.0, 6)


def usage_info(usage, model=None, ts=None):
    """Format token usage and cost summary in USD and CNY."""
    u = usage or {}
    usd = None if u.get("billing") == "subscription" else cost_usd(u, model, ts)
    return {
        "model": model or config()["model"],
        "prompt_tokens": int(u.get("prompt_tokens") or 0),
        "completion_tokens": int(u.get("completion_tokens") or 0),
        "cache_hit_tokens": int(u.get("prompt_cache_hit_tokens") or 0),
        "cache_miss_tokens": int(u.get("prompt_cache_miss_tokens") or 0),
        "tokens": int(u.get("total_tokens") or 0),
        "cost_usd": usd,
        "cost_cny": cost_cny(usd),
        "usd_cny": USD_CNY,
        "peak": is_peak(ts),
    }


def _load_dotenv():
    """Load KEY=VALUE pairs from .env into os.environ without overriding existing env vars."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as source:
            for line in source:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


from contextvars import ContextVar
from threading import RLock
from pathlib import Path

_SETTINGS_LOCK = RLock()
_REQUEST_CONFIG = ContextVar("studyone_model_config", default=None)
_TASK_CANCEL = ContextVar("studyone_model_cancel", default=None)
_DEADLINE = ContextVar("studyone_model_deadline", default=None)
_MODEL_FIELDS = ("text_codex_model", "text_reasoning_effort", "vision_provider",
                 "vision_codex_model", "vision_reasoning_effort")
_LEGACY_SETTINGS_PATH = SETTINGS_PATH


def _write_path():
    if SETTINGS_PATH != _LEGACY_SETTINGS_PATH:
        return Path(SETTINGS_PATH)
    from workspace_store import WorkspaceContext
    return WorkspaceContext.isolated(
        Path(SETTINGS_PATH).parent.resolve() / "store" / "workspaces" / "settings.json"
    )


def _settings():
    """Load settings.json, returning an empty dict if missing or malformed."""
    global _SETTINGS
    if _SETTINGS is None:
        try:
            path = _write_path()
            with open(path if path.is_file() else SETTINGS_PATH, encoding="utf-8") as f:
                _SETTINGS = json.load(f) or {}
        except (OSError, ValueError):
            _SETTINGS = {}
    return _SETTINGS


def save_settings(patch):
    """Persist settings.json updates; empty strings clear keys to fall back to env vars."""
    with _SETTINGS_LOCK:
        return _save_settings(patch)


def _save_settings(patch):
    global _SETTINGS
    from workspace_store import atomic_json
    patch = dict(patch)
    if "text_provider" in patch:
        alias = patch.pop("text_provider")
        if "provider" in patch and patch["provider"] != alias:
            raise ValueError("文本来源声明冲突")
        patch["provider"] = alias
    if patch.get("vision_provider", "") not in ("", "api", "inherit", "app", "cli"):
        raise ValueError("视觉来源无效")
    cur = dict(_settings())
    if "authorized_course_roots" in patch:
        from course_tracks import validate_roots
        project = Path(_LEGACY_SETTINGS_PATH).resolve().parent
        cur["authorized_course_roots"] = validate_roots(patch["authorized_course_roots"], project)
    if patch.get("provider", "api") not in ("", "api", "cli", "app"):
        raise ValueError("Invalid provider")
    for k in ("provider", "base", "model", "key", "vision_base", "vision_model", "vision_key", "zhihu_access_secret", *_MODEL_FIELDS):
        if k in patch:
            if not isinstance(patch[k], str):
                raise ValueError("设置值必须为字符串")
            v = patch[k].strip()
            if k.endswith("_reasoning_effort") and v not in ("", "none", "minimal", "low", "medium", "high", "xhigh"):
                raise ValueError("推理强度无效")
            if k == "zhihu_access_secret" and v and not all(33 <= ord(c) <= 126 for c in v):
                raise ValueError("请输入知乎 Access Secret 原值，不含空格、换行或 Bearer 前缀")
            if k in ("base", "vision_base") and v:            # Strip trailing completion paths if pasted as full endpoint URL.
                v = v.rstrip("/")
                for tail in ("/chat/completions", "/completions"):
                    if v.endswith(tail):
                        v = v[: -len(tail)].rstrip("/")
            if v:
                cur[k] = v
            else:
                cur.pop(k, None)
    atomic_json(_write_path(), cur)
    _SETTINGS = cur
    return cur


def zhihu_access_secret():
    _load_dotenv()
    return (_settings().get("zhihu_access_secret") or os.environ.get("ZHIHU_ACCESS_SECRET") or "").strip()


def authorized_course_roots():
    roots = _settings().get("authorized_course_roots", [])
    return [value for value in roots if isinstance(value, str)] if isinstance(roots, list) else []


def mask_key(k):
    k = k or ""
    if len(k) <= 10:
        return "***" if k else ""
    return k[:6] + "…" + k[-4:]


def settings_info(*, include_course_roots=True):
    """Return active settings values, their sources, and masked keys for the settings panel."""
    s = _settings()
    cfg = api_config()
    _load_dotenv()
    env_key = os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""

    def src(field, envname):
        if s.get(field):
            return "settings"
        return "env" if os.environ.get(envname) else "default"

    snap = snapshot()
    return {
        **({"authorized_course_roots": authorized_course_roots()} if include_course_roots else {}),
        **{k: s.get(k, "") for k in _MODEL_FIELDS},
        "vision_provider": s.get("vision_provider", "api"),
        "vision_provider_source": "settings" if "vision_provider" in s else "default",
        "effective_text": channel_info(snap["text"]),
        "effective_vision": {**channel_info(snap["vision"]), "inherited": s.get("vision_provider") == "inherit"},
        "config_revision": snap["revision"],
        "base": cfg["base"],
        "model": cfg["model"],
        "provider": s.get("provider","api"),
        "key_set": bool(cfg["key"]),
        "key_masked": mask_key(cfg["key"]),
        "base_source": src("base", "LLM_BASE_URL"),
        "model_source": src("model", "LLM_MODEL"),
        "key_source": "settings" if s.get("key") else ("env" if env_key else "default"),
        "priced": bool(price_key(cfg["model"])),
        "settings_path": str(_write_path()),
        "vision_base": _legacy_vision_config()["base"],
        "vision_model": _legacy_vision_config()["model"],
        "vision_key_set": bool(_legacy_vision_config()["key"]),
        "zhihu_secret_source": ("settings" if s.get("zhihu_access_secret") else
                                "env" if zhihu_access_secret() else "none"),
    }


def config():
    bound = _REQUEST_CONFIG.get()
    return bound["text"] if bound is not None else _text_config()


def _codex_config(mode, prefix, inherited=None):
    saved = _settings()
    inherited = inherited or {}
    model = saved.get(f"{prefix}_codex_model") or inherited.get("codex_model", "")
    effort = saved.get(f"{prefix}_reasoning_effort") or inherited.get("effort", "")
    return dict(provider=mode, base="codex://local", model=model or "codex-" + mode,
                codex_model=model, effort=effort, key="")


def _text_config():
    mode = _settings().get("provider", "api")
    return _codex_config(mode, "text") if mode in ("cli", "app") else api_config()


def channel_info(cfg):
    return dict(channel=cfg.get("provider", "api"), model=cfg.get("model", ""), base=cfg.get("base", ""),
                ready=bool(cfg.get("provider") or (cfg.get("key") and cfg.get("model"))))


def snapshot():
    import hashlib
    with _SETTINGS_LOCK:
        token = _REQUEST_CONFIG.set(None)
        try:
            text = config()
            vision = _vision_config(text)
        finally:
            _REQUEST_CONFIG.reset(token)
        # Settings secrets never cross the API boundary. Use a process-local keyed revision.
        revision = hashlib.blake2s(json.dumps([text, vision], sort_keys=True).encode(),
                                   key=_REVISION_KEY, digest_size=12).hexdigest()
        return dict(text=text, vision=vision, revision="rev-" + revision)


_REVISION_KEY = os.urandom(32)


def api_config():
    _load_dotenv()
    s = _settings()
    key = s.get("key") or os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    return {
        "base": (s.get("base") or os.environ.get("LLM_BASE_URL") or DEFAULT_BASE).rstrip("/"),
        "key": key,
        "model": s.get("model") or os.environ.get("LLM_MODEL") or DEFAULT_MODEL,
    }


def vision_config():
    bound = _REQUEST_CONFIG.get()
    return bound["vision"] if bound is not None else _vision_config(_text_config())


def _vision_config(text):
    mode = _settings().get("vision_provider", "api")
    if mode == "inherit":
        if text.get("provider"):
            return _codex_config(text["provider"], "vision", text)
        vision = _legacy_vision_config()
        return {**text, "model": vision["model"] or text["model"]}
    return _codex_config(mode, "vision") if mode in ("cli", "app") else _legacy_vision_config()


def _legacy_vision_config():
    _load_dotenv()
    s = _settings()
    main = api_config()
    base = (s.get("vision_base") or os.environ.get("VISION_BASE_URL") or main["base"]).rstrip("/")
    return {"base": base,
            "model": s.get("vision_model") or os.environ.get("VISION_MODEL")
            or ("deepseek-flash" if base in ("https://api.deepseek.com", "https://api.deepseek.com/v1") else ""),
            "key": s.get("vision_key") or os.environ.get("VISION_API_KEY")
            or (main["key"] if base == main["base"] else "")}


def has_key():
    cfg = config()
    return bool(cfg.get("provider") or cfg["key"])


def test_connection(channel="text"):
    t0 = time.monotonic()
    cfg = vision_config() if channel == "vision" else config()
    messages = [{"role": "user", "content": "只回复 pong"}]
    if channel == "vision":
        import subscription
        messages = subscription.vision_probe()
    try:
        text, usage = chat(messages, temperature=0, max_tokens=30,
                           timeout=90 if cfg.get("provider") else 30, json_mode=False, cfg=cfg)
        if channel == "vision" and (text or "").strip().upper().rstrip(".。") != "B":
            raise RuntimeError("视觉探针结果与测试图不符")
    except (RuntimeError, ValueError) as exc:
        return {"ok": False, "error": str(exc), "ms": int((time.monotonic() - t0) * 1000)}
    return {"ok": True, "ms": int((time.monotonic() - t0) * 1000),
            "model": cfg["model"], "base": cfg["base"], "reply": (text or "").strip()[:40],
            "usage": usage_info(usage, cfg["model"])}


# Prefer direct connection over system proxy by default (avoids proxy TLS EOF),
# falling back to system proxy if available; set LLM_USE_SYSTEM_PROXY=1 to invert.
_OPENER_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_OPENER_SYS = urllib.request.build_opener()


def _use_system_proxy():
    return (os.environ.get("LLM_USE_SYSTEM_PROXY") or "").strip().lower() in (
        "1", "true", "yes", "on")


def _has_system_proxy():
    try:
        return bool(urllib.request.getproxies())
    except Exception:
        return False


def _open(req, timeout):
    """Open HTTP request using configured direct/proxy order with automatic fallback."""
    order = (_OPENER_SYS, _OPENER_DIRECT) if _use_system_proxy() else (_OPENER_DIRECT, _OPENER_SYS)
    first_err = None
    for opener in order:
        if opener is _OPENER_SYS and not _has_system_proxy():
            continue
        try:
            return opener.open(req, timeout=timeout)
        except urllib.error.HTTPError:
            raise                      # Server already responded; do not retry via fallback channel.
        except Exception as exc:
            if first_err is None:
                first_err = exc
    if first_err is not None:
        raise first_err
    raise RuntimeError("没有可用的网络通道（直连与系统代理都没通）")


def _invalid_json_constant(value):
    raise ValueError("JSON 中不允许非常量数值 " + value)


def output_object(**fields):
    properties = {name: {"type": schema} if isinstance(schema, str) else schema
                  for name, schema in fields.items()}
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def output_array(item):
    return {"type": "array", "items": {"type": item} if isinstance(item, str) else item}


def chat(messages, temperature=0.3, max_tokens=2400, timeout=120, json_mode=True, cfg=None, thinking=None, output_schema=None):
    """Call /chat/completions and return (content_text, usage_dict)."""
    cfg = cfg or config()
    deadline = _DEADLINE.get()
    if deadline is not None:
        timeout = min(timeout, deadline - time.monotonic())
        if timeout <= 0:
            raise RuntimeError("模型任务超时")
    if cfg.get("provider") in ("cli", "app"):
        import subscription
        options = {}
        if cfg.get("codex_model"):
            options["model"] = cfg["codex_model"]
        if cfg.get("effort"):
            options["effort"] = cfg["effort"]
        if output_schema is not None:
            options["output_schema"] = output_schema
        if _TASK_CANCEL.get() is not None:
            options["cancel"] = _TASK_CANCEL.get()
        text = subscription.run(cfg["provider"], messages, timeout, json_mode, **options)
        if json_mode:
            try:
                if not isinstance(json.loads(text, parse_constant=_invalid_json_constant), dict):
                    raise ValueError("需要 JSON 对象")
            except (ValueError, TypeError) as exc:
                raise RuntimeError("订阅模型未返回有效 JSON 对象") from exc
        return text, {"transport_completed": True, "provider": cfg["provider"], "billing": "subscription"}
    if not cfg["key"]:
        raise RuntimeError(
            r"没有配置 API key：点右上角「设置」填进去（或写 .env 的一行 "
            "DEEPSEEK_API_KEY=sk-...）"
        )
    body = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if thinking is not None:
        body["thinking"] = {"type": "enabled" if thinking else "disabled"}
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    req = urllib.request.Request(
        cfg["base"] + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["key"],
        },
        method="POST",
    )
    try:
        with _open(req, timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError("模型接口返回 HTTP %s：%s" % (exc.code, detail))
    except urllib.error.URLError as exc:
        reason = exc.reason
        hint = ""
        if "UNEXPECTED_EOF" in str(reason) or "SSL" in str(reason):
            hint = ("｜这多半是本机代理/加速器掐断了 TLS（本项目默认已改直连）；"
                    "仍不行就关掉代理，或反向设 LLM_USE_SYSTEM_PROXY=1 强制走代理")
        raise RuntimeError("连不上模型接口（%s）：%s%s" % (cfg["base"], reason, hint))

    try:
        data = json.loads(raw)
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
    except Exception:
        raise RuntimeError("模型返回的结构不认识：%s" % raw[:400])
    usage = dict(data.get("usage") or {})
    usage["finish_reason"] = choice.get("finish_reason")
    return text, usage


def chat_json(messages, temperature=0.3, max_tokens=2400, timeout=120, thinking=None):
    """Call chat() and parse loose JSON response, raising ValueError on failure."""
    text, usage = chat(messages, temperature=temperature, max_tokens=max_tokens, timeout=timeout, thinking=thinking)
    return parse_json_loose(text), usage


def _salvage_json(s):
    """Recover truncated JSON by trimming incomplete trailing tokens and closing open brackets."""
    try:
        tail = s[s.find("{"):]
    except Exception:
        return None
    if not tail:
        return None
    for cut in range(len(tail) - 1, max(0, len(tail) // 2), -1):
        if tail[cut] not in "}]":
            continue
        frag = tail[: cut + 1]
        opens, in_str, esc = [], False, False
        for ch in frag:
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch in "{[":
                opens.append(ch)
            elif ch in "}]":
                if opens:
                    opens.pop()
        if in_str:
            continue
        closers = "".join("}" if o == "{" else "]" for o in reversed(opens))
        try:
            return json.loads(frag + closers)
        except Exception:
            continue
    return None


def parse_json_loose(text):
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except Exception:
        i, j = s.find("{"), s.rfind("}")
        if i >= 0 and j > i:
            try:
                return json.loads(s[i : j + 1])
            except Exception:
                pass
        fixed = _salvage_json(s)
        if fixed is not None:
            return fixed
        raise ValueError("模型没返回合法 JSON：%s" % s[:300])


SYSTEM = (
    "你是一位帮中文读者快速判断英文论文价值的研究助理。"
    "读者是计算机专业学生，英文能读但慢，需要你替他做第一轮筛选与导航。"
    "你只输出 JSON，不要任何解释文字、不要 Markdown 代码围栏。"
)

SCHEMA_HINT = """请严格输出下面这个 JSON 结构（字段一个都不能少，也不要多）：

{
  "worth_reading": "值得精读 | 扫结论即可 | 与你不相关（三选一，原样输出）",
  "why": "一句话说明理由，中文，不超过 40 字",
  "tl_dr": ["第一句", "第二句", "第三句"],
  "claims": [
    {"idx": 12, "claim": "这篇论文的主张，中文，不超过 30 字",
     "evidence": "它的证据是什么，中文，不超过 30 字",
     "quote": "从idx对应原文逐字摘录支持该主张的连续片段，不超过220字符；找不到则空字符串",
     "statement_type": "作者陈述 | 系统解释 | 待确认",
     "strength": "强 | 中 | 弱"}
  ],
  "glossary": [
    {"term": "masked language model", "zh": "掩码语言模型", "def": "中文解释，不超过 25 字"}
  ]
}

硬性要求：
- "idx" 必须是我给你的段落编号（方括号里的数字），指认「这句话出现在哪一段」，不许编造。
- claims 给 6 到 8 条，且必须覆盖全文不同部分：至少 1 条来自引言/动机，1 到 2 条来自方法，至少 2 条来自实验或结果（Results / Experiments 小节，含关键数字），至少 1 条来自结论或局限。读完整篇再选，不要只用前半篇。
- tl_dr 正好 3 句，分别回答：这篇解决什么问题、怎么做的、结果如何（有数字就写数字），不要「本文提出…」这种空话。
- glossary 给 10 到 15 个术语，是读者读这篇最容易卡住的词（领域专有名词、缩写、方法名），不要给 AI/ML 的常识词。
- quote 保留原文语言，不翻译、不拼接跨段句子、不改变数字或条件；该段不足以支持时标待确认，不能借段号掩盖不确定性。
- 作者明确陈述与模型归纳推论分别标为作者陈述、系统解释；无法确定则待确认。
- 除 quote 与 term 保留原文外，其他表述使用中文。"""


def pidx(p):
    """Return paragraph index supporting both 'idx' and 'i' keys."""
    return p["idx"] if "idx" in p else p["i"]


def build_messages(parsed, budget=48000):
    """Pack parsed paragraphs into chat messages, shrinking per-paragraph length before truncating."""
    paras = parsed["paras"]
    title = next((p["text"] for p in paras if p["kind"] == "title"), "")
    headings = [p["text"] for p in paras if p["kind"] == "heading"][:30]

    def pack(limit):
        chunks, used = [], 0
        for p in paras:
            if p["kind"] == "title":
                continue
            t = p["text"]
            if limit and len(t) > limit:
                t = t[:limit].rstrip() + "…"
            line = "[%d] %s" % (pidx(p), t)
            chunks.append(line)
            used += len(line)
        return chunks, used

    if pack(0)[1] <= budget:
        chunks, used = pack(0)
    else:
        for limit in (700, 400, 240):
            chunks, used = pack(limit)
            if used <= budget:
                break
        else:                      # Very long papers: cap at budget and note omitted paragraphs.
            chunks, used = [], 0
            for p in paras:
                if p["kind"] == "title":
                    continue
                line = "[%d] %s" % (pidx(p), p["text"][:240])
                if used + len(line) > budget:
                    chunks.append("（后面还有 %d 段，长度超限省略）" % (len(paras) - len(chunks) - 1))
                    break
                chunks.append(line)
                used += len(line)

    head = []
    if title:
        head.append("论文标题：" + title)
    if headings:
        head.append("小节标题：" + " | ".join(headings))
    user = (
        "\n".join(head)
        + "\n\n以下是按阅读顺序切好的段落（[编号] 正文）：\n\n"
        + "\n\n".join(chunks)
        + "\n\n"
        + SCHEMA_HINT
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], used


def _s(v, limit):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:limit]


def match_source_quote(quote, source, recover_omissions=False, max_quote_chars=600, max_span_chars=1200):
    """Match a candidate quote back to source text while normalizing whitespace/subscripts."""
    if not isinstance(quote,str) or not quote.strip() or len(quote)>max_quote_chars:return ''
    def canonical(text):
        chars=[];positions=[];ends=[];groups=[];i=0
        while i<len(text):
            sub=re.match(r'_\{([A-Za-z0-9]{1,4})\}',text[i:])
            if sub:
                group_start=len(chars)
                for j,c in enumerate(sub[1]):
                    chars.append(c);positions.append(i if j==0 else i+2+j)
                    ends.append(i+len(sub[0]) if j==len(sub[1])-1 else i+3+j)
                groups.append((group_start,len(chars)))
                i+=len(sub[0]);continue
            c=text[i]
            if c in '\u200b\u200c\u200d':i+=1;continue
            if c.isspace():
                if chars and chars[-1]!=' ':chars.append(' ');positions.append(i);ends.append(i+1)
            else:chars.append('μ' if c=='µ' else c);positions.append(i);ends.append(i+1)
            i+=1
        return ''.join(chars),positions,ends,groups
    original,positions,ends,groups=canonical(source)
    candidate,_,_,_=canonical(quote.strip())
    candidate=candidate.strip()
    start=original.find(candidate)
    end=start+len(candidate)
    if start<0 and recover_omissions:
        parts=[s.strip() for s in re.split(r'\.\.\.|…',candidate)]
        if not 2<=len(parts)<=4 or any(len(s)<5 for s in parts):return ''
        cursor=0;start=-1
        for part in parts:
            found=original.find(part,cursor)
            if found<0:return ''
            if start<0:start=found
            cursor=found+len(part)
        end=cursor
    if start<0 or end<=start or end-start>max_span_chars:return ''
    if any(a<start<b or a<end<b for a,b in groups):return ''
    return ' '.join(source[positions[start]:ends[end-1]].split())


def validate(summary, parsed):
    """Validate and sanitize summary fields against parsed paragraphs, dropping ungrounded claims."""
    paras = parsed["paras"]
    by_idx = {pidx(p): p for p in paras}

    worth = _s(summary.get("worth_reading"), 20)
    if worth not in WORTH:
        worth = "扫结论即可"

    tl = summary.get("tl_dr") or []
    if isinstance(tl, str):
        tl = [tl]
    tl_dr = [_s(x, 120) for x in tl if _s(x, 120)][:3]

    claims, seen = [], set()
    for c in summary.get("claims") or []:
        if not isinstance(c, dict):
            continue
        try:
            idx = int(c.get("idx"))
        except Exception:
            continue
        para = by_idx.get(idx)
        if para is None or para["kind"] not in ("body", "heading") or idx in seen:
            continue
        seen.add(idx)
        claims.append({
            "idx": idx,
            "claim": _s(c.get("claim"), 80),
            "evidence": _s(c.get("evidence"), 80),
            "quote": match_source_quote(c.get("quote"), para["text"]),
            "statement_type": c.get("statement_type") if c.get("statement_type") in ("作者陈述", "系统解释", "待确认") else "待确认",
            "strength": _s(c.get("strength"), 2) if _s(c.get("strength"), 2) in STRENGTH else "中",
            "anchor": {"idx": idx, "head": para["anchor"]["head"]},
        })
        if len(claims) >= 8:
            break

    glossary, got = [], set()
    for g in summary.get("glossary") or []:
        if not isinstance(g, dict):
            continue
        term = _s(g.get("term"), 60)
        if not term or term.lower() in got:
            continue
        got.add(term.lower())
        glossary.append({"term": term, "zh": _s(g.get("zh"), 30), "def": _s(g.get("def"), 80)})
        if len(glossary) >= 15:
            break

    ok = bool(tl_dr) and bool(claims) and bool(glossary)
    return {
        "worth_reading": worth,
        "why": _s(summary.get("why"), 100),
        "tl_dr": tl_dr,
        "claims": claims,
        "glossary": glossary,
    }, ok


# Input character budgets by page count tier; chunked map-reduce is used when exceeded.
BUDGET_TIERS = ((15, 30000), (40, 70000), (80, 120000), (10 ** 9, 150000))

MAP_CHUNK = 26000
MAP_MAX_CHUNKS = 12


def page_count(parsed):
    pages = parsed.get("pages") or parsed.get("page_count")
    if pages:
        return int(pages)
    return max((p["page"] for p in parsed["paras"]), default=0)


def budget_for(parsed):
    """Select input character budget based on page count."""
    pages = page_count(parsed)
    for limit, budget in BUDGET_TIERS:
        if pages <= limit:
            return budget
    return BUDGET_TIERS[-1][1]


MAP_SYSTEM = (
    "你是一位替读者精读英文论文的研究助理。"
    "你只输出 JSON，不要任何解释文字、不要 Markdown 代码围栏。"
)

MAP_HINT = """请输出下面这个 JSON（字段一个都不能少）：
{
  "points": [{"idx": 12, "point": "这一段/这一小节说了什么，中文，不超过 40 字",
              "why": "为什么重要（结论、数字、方法关键点），不超过 30 字"}],
  "numbers": ["关键数字，如 28.4 BLEU / 提升 7.7 个点"],
  "terms": [{"term": "英文术语", "zh": "中文译名"}]
}
要求：points 给 6 到 10 条，覆盖这一段的每个小节；idx 用文中段落编号（方括号里的数字）。"""


def _chunk(paras, max_chars):
    """Split paragraphs sequentially into chunks up to max_chars."""
    chunks, cur, used = [], [], 0
    for p in paras:
        if p["kind"] == "title":
            continue
        line = "[%d] %s" % (pidx(p), p["text"])
        if cur and used + len(line) > max_chars:
            chunks.append(cur)
            cur, used = [], 0
        cur.append(line)
        used += len(line)
    if cur:
        chunks.append(cur)
    return chunks


def _map_notes(parsed, budget):
    """Run map phase on chunked long documents."""
    paras = parsed["paras"]
    chunks = _chunk(paras, MAP_CHUNK)
    if len(chunks) > MAP_MAX_CHUNKS:          # Truncate individual paragraphs to cap total chunk count.
        short = []
        for p in paras:
            if p["kind"] == "title":
                continue
            short.append(dict(p, text=p["text"][:240]))
        chunks = _chunk(short, MAP_CHUNK)[:MAP_MAX_CHUNKS]

    notes, used_tokens, all_usage = [], 0, {}
    for i, lines in enumerate(chunks, 1):
        body = "\n".join(lines)
        user = (
            "下面是论文的第 %d/%d 部分（按原文顺序，方括号是段落编号）：\n\n%s\n\n%s"
            % (i, len(chunks), body, MAP_HINT)
        )
        msg = [{"role": "system", "content": MAP_SYSTEM}, {"role": "user", "content": user}]
        try:
            raw, usage = chat_json(msg, temperature=0.2, max_tokens=2600)
        except Exception:
            # Retry once per chunk; mark failed and continue so one chunk does not abort the document.
            try:
                raw, usage = chat_json(msg, temperature=0.0, max_tokens=2600)
            except Exception:
                notes.append({"part": i, "of": len(chunks), "points": [],
                              "numbers": [], "terms": [], "failed": True})
                continue
        used_tokens += int((usage or {}).get("total_tokens") or 0)
        all_usage = merge_usage(all_usage, usage)
        pts = raw.get("points") if isinstance(raw, dict) else None
        notes.append({
            "part": i,
            "of": len(chunks),
            "points": pts if isinstance(pts, list) else [],
            "numbers": (raw.get("numbers") or [])[:10] if isinstance(raw, dict) else [],
            "terms": (raw.get("terms") or [])[:12] if isinstance(raw, dict) else [],
        })
    return notes, used_tokens, all_usage


def build_reduce_messages(parsed, notes):
    """Build reduce-phase messages from chunk notes and cited source excerpts."""
    paras = parsed["paras"]
    title = next((p["text"] for p in paras if p["kind"] == "title"), "")
    headings = [p["text"] for p in paras if p["kind"] == "heading"][:40]

    lines = []
    for n in notes:
        lines.append("【第 %d/%d 部分】" % (n["part"], n["of"]))
        for pt in n["points"][:12]:
            if isinstance(pt, dict):
                lines.append("  - [%s] %s（%s）" % (pt.get("idx", "?"),
                                                   pt.get("point", ""), pt.get("why", "")))
            else:
                lines.append("  - %s" % pt)
        if n["numbers"]:
            lines.append("  数字：" + "；".join(str(x) for x in n["numbers"][:8]))
        if n["terms"]:
            lines.append("  术语：" + "、".join(
                (t.get("term", "") if isinstance(t, dict) else str(t)) for t in n["terms"][:10]))

    # Include cited original paragraphs so quotes are extracted from source text, not notes.
    by_idx = {pidx(p): p for p in paras}
    source_ids = list(dict.fromkeys(pt.get("idx") for n in notes for pt in n.get("points", [])[:12]
                                   if isinstance(pt, dict) and type(pt.get("idx")) is int and pt["idx"] in by_idx))
    allowance = min(1800, 32000 // max(1, len(source_ids)))
    originals = ["[%d] %s" % (idx, by_idx[idx]["text"][:allowance]) for idx in source_ids]
    head = []
    if title:
        head.append("论文标题：" + title)
    if headings:
        head.append("小节标题：" + " | ".join(headings))
    user = (
        "\n".join(head)
        + "\n\n这是一篇长论文的分块精读笔记（按原文顺序）：\n"
        + "\n".join(lines)
        + "\n\n以下为笔记所引段落的原文选段，quote只能从这些原文摘录，不能把中文笔记当原文：\n"
        + "\n\n".join(originals)
        + "\n\n请基于整篇的笔记做总结（不要只看开头几块；claims 的 idx 用笔记里方括号中的编号）。\n\n"
        + SCHEMA_HINT
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def jump1(parsed, budget_override=None):
    """Generate initial structured summary (worth_reading, tl_dr, claims, glossary) and metadata."""
    t0 = time.time()
    budget = budget_override if budget_override is not None else budget_for(parsed)
    total = sum(len(p["text"]) + 8 for p in parsed["paras"] if p["kind"] != "title")
    mode, chunks, map_tokens, map_usage = "single", 0, 0, {}
    if total > budget:
        notes, map_tokens, map_usage = _map_notes(parsed, budget)
        messages = build_reduce_messages(parsed, notes)
        mode, chars, chunks = "map-reduce", len(messages[1]["content"]), len(notes)
    else:
        messages, chars = build_messages(parsed, budget)

    last_err = None
    for attempt, temp in enumerate((0.3, 0.1)):
        try:
            raw, usage = chat_json(messages, temperature=temp, max_tokens=4096,
                                   thinking=False if config()["base"] in ("https://api.deepseek.com", "https://api.deepseek.com/v1") else None)
            summary, ok = validate(raw, parsed)
            if ok:
                return summary, {
                    "ms": int((time.time() - t0) * 1000),
                    "chars": chars,
                    "budget": budget,
                    "doc_chars": total,
                    "mode": mode,
                    "chunks": chunks,
                    "attempt": attempt + 1,
                    "usage": usage,
                    "map_usage": map_usage,
                    "map_tokens": map_tokens,
                    "model": config()["model"],
                    # Combine map and reduce usage for accurate cost accounting.
                    "cost": usage_info(merge_usage(usage, map_usage), config()["model"]),
                }
            last_err = ValueError("模型输出缺少必要字段（tl_dr / claims / glossary）")
        except Exception as exc:
            last_err = exc
    raise RuntimeError("第一跳失败：%s" % last_err)


ANNO_SYSTEM = "你是论文精读助手，给论文的每一段写一句批注。只输出 JSON，不要任何解释文字。"

ROLES = ("背景", "缺口", "方法", "证据", "局限")

ANNO_HINT = """只输出这个 JSON：
{"items":[{"idx":段落编号(整数，必须是我给的编号),
           "role":"这段在论证链条里担任什么角色，只能从这五个里选一个：背景 / 缺口 / 方法 / 证据 / 局限",
           "one_line":"这段话在说什么（≤30 字，中文，具体，不要空话）",
           "note":"读这段要抓什么，或它和全文哪部分有关（≤25 字）",
           "terms":[{"t":"英文术语原文","zh":"中文译名",
                     "selfmade":这个术语是不是本文作者自己造的/命名的（true/false，判断见下）,
                     "why":"写 true 时给一句话依据（≤20 字，引用本段的命名动作）"}],
           "selfmade":本段是否在给本文自己造的术语下定义（等价于 terms 里有 true）}]}

role 的判断标准（务必区分，不要全填一个）：
- 背景：领域现状、前人都做了什么、常识前提
- 缺口：现有方法的不足、限制、作者要解决的空位
- 方法：作者提出的做法、架构、训练/推理流程
- 证据：实验、数字、对比、消融、可视化结果
- 局限：作者承认的不足、失败情形、未来工作

要求：
- 每段都要有一条，idx 用我给的 [#编号]，不要改。
- one_line 要具体：出现数字/结论就把数字写进去，禁止“介绍了背景”这种废话。
- terms 每段 0–5 个，只挑读者可能不认识的专业词。
- **优先挑本段真正被命名的专名**：段首「术语.」这种写法给出的术语、专名后面跟括号缩写的
  （如 residual nets (ResNets)、RAX (Robot Agent eXploration)）、被 we modify/call/term/define 直接指向的名词短语；
  building block、module、network、framework 这类泛化词不要列（它们不是本文的命名）。

selfmade 的判定（重要，按四步走，不要凭“这段里有自创词”就写 true）：
1) 先在这一段里找**命名/定义动作**：we propose / introduce / present / call / term / name / define、
   “we refer to X as / X is dubbed / we coin”、专名后紧跟括号全称或缩写（如 RAX (Robot Agent eXploration)）、
   或段首「术语.」后紧跟一句定义。找不到 → false。
   注意：只在定义/计量某个量（counts、measures、is the number of）不算命名；
   另外我把段落所在的小节标题写进了段落头，标题本身就在命名时，也算本段有命名证据。
2) 若命名动作发生在**别的段落**（本段只是使用它、复述、或写 “as we discussed in the introduction”）→ false。
   例外：那个段落的小节标题就是这个词（如 3.2.2 Multi-Head Attention），或本段头标注的小节标题就是这个词。
3) 若本段在给某词下定义时**带文献标号**（如 [2, 34, 49]、(26)），或出现 familiar from / adopted from /
   following prior work / has been suggested / 行业通行指标 → false（那是沿用的既有概念，不是本文自创）。
4) 以下一律 false：匿名化代称（hereafter, the “AI firm”）、变量名与分组口径（quintile、high-skill 等）、
   产品名 / 公司名、他人数据集或 benchmark、某个任务里造出来的具体实例、普通英文词被临时借用但没有本文定义。
只有「本文提出的方法 / 模块 / 指标 / 自建数据集 / 理论概念」这类**论文级命名**才算 true。

正例（应写 true）：
- “In this work we propose the Transformer, a model architecture eschewing recurrence…”（we propose + 专名）
- “We introduce RAX (Robot Agent eXploration), an open-source framework…”（专名 + 括号全称）
- “We term this procedure rehearsal.”（we term + 专名）
- “3.2.2 Multi-Head Attention” 这种小节标题本身就是命名——我会在段落开头用小括号标出所在小节。
反例（应写 false）：
- “Shortcut connections [2, 34, 49] are those skipping one or more layers.”（带引用标号 = 沿用既有概念）
- “... provides AI-based customer service support software (hereafter, the “AI firm”)”（匿名化代称）
- “In this section, we demonstrate how RAX achieves continual learning…”（只是使用，不是定义）
- “The exploration budget counts exploration episodes.”（实验设置在定义/计量一个量，不是给东西起名字）

terms 里每个词单独给 selfmade（术语级，不要整段一个结论）：
- 同一段里可能既有既有概念又有本文命名：既有概念写 false，本文命名的写 true。
- 写 true 时必须满足上面四步里的“本段命名动作”，且那句动作指向的就是这个词；why 里摘出那句动作（如 “we propose the Transformer”）。
- 段落级 selfmade = terms 里是否有 true；terms 为空时按上面四步单独判。
"""


# Require deterministic naming/definition evidence when selfmade=True.
SELF_MADE_GUARD = True

# Disabled by default to avoid treating standard section titles as author-coined terms.
HEADING_AS_NAMING = False

_SM_NAMING = re.compile(
    r"(?i)\b(we|this paper|our (?:work|paper|study))\s+(?:hereby\s+)?"
    r"(propose|introduce|present|call|term|name|define|establish|coined|dub)|"
    r"\bwe\s+refer\s+to\b|\breferred\s+to\s+as\b|\bdubbed\b|\bcoined\b|\buse\s+the\s+term\b|"
    r"\bwe\s+(?:modify|re-?design|design|change)\b[^.]{0,60}?\bas\b")
_SM_DEF = re.compile(
    r"(?i)\b(is|are)\s+defined\s+as\b|\bdefined\s+as\b|\bdenotes?\b|\bwe\s+define\b|"
    r"\bwe\s+call\b")
_SM_LEAD_TERM = re.compile(r"^([A-Z][A-Za-z\-]*(?:\s+[A-Za-z\-]+){0,4})\.\s")
_SM_ACRO = re.compile(r"\b([A-Z][A-Za-z\-]+(?:\s+[A-Za-z\-]+){0,4})\s*\(([A-Z]{2,}[A-Za-z0-9\-]*)\)")
_SM_ACRO2 = re.compile(r"\b([A-Z]{2,}[A-Za-z0-9\-]*)\s*\(([A-Z][A-Za-z\-]+(?:\s+[A-Za-z\-]+){1,6})\)")
_SM_QUOTED = re.compile(r"(?i)\b(call|term|name|dub|refer to)\b[^.]{0,60}[\"“]")
_SM_ANON = re.compile(r"(?i)hereafter,?\s+the\s+[\"“]")
_SM_FAMILIAR = re.compile(r"(?i)\b(familiar from|adopted from|borrowed from|following prior work)\b")

# Explicit naming/definition patterns.
_SM_DEFINE_AS = re.compile(
    r"(?i)\bwe\s+(?:define|call|term|name|refer\s+to)\s+[^.()]{0,80}?\s+as\s|"
    r"\bwhich\s+we\s+call\b|\bhereafter\s+(?:called|referred\s+to\s+as)\b")


_NUM_PREFIX = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+")
_SM_STOP = {"the", "a", "an", "of", "for", "in", "on", "and", "to", "self"}


def _canon_term(t):
    """Canonicalize term variants (case, hyphens, plurals, 'self-' prefix) for deduplication."""
    x = _NUM_PREFIX.sub("", (t or "").strip().lower())
    x = x.replace("-", " ").replace("–", " ").replace("—", " ").replace("_", " ")
    x = re.sub(r"[^a-z0-9 ]+", " ", x)
    words = []
    for w in x.split():
        if w in _SM_STOP:
            continue
        if w == "headed":
            w = "head"
        if w.endswith("s") and len(w) > 3 and not w.endswith("ss"):
            w = w[:-1]
        words.append(w)
    return " ".join(words)


_GENERIC_TERMS = {
    "building block", "block", "module", "layer", "network", "model", "framework",
    "architecture", "feature", "map", "embedding", "attention", "encoder", "decoder",
    "training", "result", "experiment", "conclusion", "background", "introduction",
    "related work", "method", "approach", "analysis", "discussion", "setup",
}


def _heading_names(heading, term):
    """Return True if a non-generic section heading names the term."""
    h = _canon_term(heading)
    c = _canon_term(term)
    if not h or not c:
        return False
    if len(c.split()) < 2 and len(c) < 8:
        return False
    if c in _GENERIC_TERMS:
        return False
    return c == h or (" " + c + " ") in (" " + h + " ")


def selfmade_ok(text):
    """Verify paragraph-level evidence of naming or defining a term."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if not t:
        return False
    if _SM_ANON.search(t) or _SM_FAMILIAR.search(t):
        return False
    if _SM_NAMING.search(t) or _SM_ACRO.search(t) or _SM_ACRO2.search(t):
        return True
    if _SM_QUOTED.search(t):
        return True
    return strong_definition(t)


def strong_definition(text, heading=""):
    """Check for explicit definition phrasing or a leading term matching its section heading."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if not t or len(t) >= 700:
        return False
    if _SM_NAMING.search(t) or _SM_DEFINE_AS.search(t):
        return True
    lead = _SM_LEAD_TERM.match(t)
    return bool(lead) and bool(heading) and _heading_names(heading, lead.group(1))


_CITE_TAIL = re.compile(r"^\s*(?:\[\d|\(\d)")


def _lead_term_def(text, term):
    """Match glossary-style 'Term. <definition>' openings."""
    t = re.sub(r"\s+", " ", text or "").strip()
    m = _SM_LEAD_TERM.match(t)
    if not m:
        return False
    if _canon_term(m.group(1)) != _canon_term(term):
        return False
    tail = t[m.end():m.end() + 320]
    return bool(
        _SM_DEF.search(tail) or _SM_NAMING.search(tail) or _SM_DEFINE_AS.search(tail)
        or re.search(r"(?i)\b(is|are)\s+(a|an|the)\b", tail)
        or re.search(r"(?i)\b(means|refers\s+to|consists\s+of|works\s+by)\b", tail)
        or (re.search(r"(?i)\bwhen\b", tail)
            and re.search(re.escape(term), tail, re.I))
        or len(tail.strip()) >= 80
    )


def _acronym_near(text, term, back=120, fwd=120):
    """Check for parenthetical acronym/expansion pairing near the term."""
    t = text or ""
    if not term:
        return False
    pat = re.compile(r"\W+".join(re.escape(w) for w in term.split()), re.I)
    for m in pat.finditer(t):
        win = t[max(0, m.start() - back):m.end() + fwd]
        if _SM_ACRO.search(win) or _SM_ACRO2.search(win) or _SM_QUOTED.search(win):
            return True
        if re.search(re.escape(term) + r"\s*\([\w-]{2,10}\)", win, re.I):
            return True
    return False


def _naming_near(text, term, back=200, fwd=80):
    """Verify naming/definition cues occur near the term itself."""
    t = text or ""
    if not term:
        return False
    pat = re.compile(r"\W+".join(re.escape(w) for w in term.split()), re.I)
    for m in pat.finditer(t):
        win = t[max(0, m.start() - back):m.end() + fwd]
        if _SM_NAMING.search(win) or _SM_DEFINE_AS.search(win) or _SM_DEF.search(win):
            return True
    return _acronym_near(text, term)


def _generic_term(term):
    """Return True for generic technical terms excluded from selfmade attribution."""
    return _canon_term(term) in _GENERIC_TERMS


def _familiar_near(text, term, back=200, fwd=120):
    """Check for prior-work attribution cues near the term."""
    t = text or ""
    if not term:
        return False
    pat = re.compile(r"\W+".join(re.escape(w) for w in term.split()), re.I)
    for m in pat.finditer(t):
        if _SM_FAMILIAR.search(t[max(0, m.start() - back):m.end() + fwd]):
            return True
    return False


def term_selfmade_ok(text, term, heading=""):
    """Verify term-level selfmade attribution, rejecting cited or prior-work terms."""
    text = text or ""
    if _generic_term(term) or _familiar_near(text, term):
        return False
    if HEADING_AS_NAMING and bool(heading) and _heading_names(heading, term):
        return True
    if not (_naming_near(text, term) or _lead_term_def(text, term)):
        return False
    words = re.findall(r"[A-Za-z]+", (term or "").lower())
    if not words:
        return False
    pat = r"\b" + r"\W+".join(re.escape(w) for w in words[:3])
    low = text.lower()
    m = re.search(pat, low)
    if not m:
        return False
    if _CITE_TAIL.match(low[m.end():m.end() + 40]):
        return False
    return True


def dedupe_selfmade_annots(annots):
    """Keep only the earliest occurrence of each canonical selfmade term across annotations."""
    if not isinstance(annots, dict):
        return annots, 0
    seen = {}
    changed = 0
    for k in sorted(annots, key=lambda x: int(x)):
        a = annots.get(k) or {}
        for t in a.get("terms") or []:
            if not t.get("selfmade"):
                continue
            key = _canon_term(t.get("t"))
            if not key:
                continue
            if key in seen:
                t["selfmade"] = False
                t["why"] = ""
                changed += 1
            else:
                seen[key] = k
        if a.get("terms"):
            a["selfmade"] = any(t.get("selfmade") for t in a["terms"])
    return annots, changed


def _heading_before(paras, i):
    """Return the nearest preceding heading text for paragraph i."""
    for j in range(i - 1, -1, -1):
        p = paras[j]
        if p.get("kind") == "heading":
            return p.get("text") or ""
        if p.get("kind") == "title":
            return ""
    return ""


def _heading_ctx(paras, i):
    """Return section heading context for paragraph i (using itself if heading/title)."""
    p = paras[i]
    if p.get("kind") in ("heading", "title"):
        return p.get("text") or ""
    return _heading_before(paras, i)


def annotate_batch(parsed, idxs, timeout=120):
    """Annotate a batch of paragraphs, retrying once at temperature 0 on failure."""
    paras = parsed["paras"]
    title = parsed.get("title") or ""
    blocks = []
    for i in idxs:
        p = paras[i]
        text = p["text"]
        if len(text) > 900:
            text = text[:900] + "…"
        sec = _heading_before(paras, i)
        head = p.get("anchor", {}).get("head", "")
        if sec:
            head = "%s（小节：%s）" % (head, sec)
        blocks.append("[#%d] %s\n%s" % (i, head, text))
    user = "论文标题：%s\n\n下面是这篇论文的 %d 段原文。逐段给批注：\n\n%s\n\n%s" % (
        title, len(idxs), "\n\n".join(blocks), ANNO_HINT
    )
    msg = [{"role": "system", "content": ANNO_SYSTEM}, {"role": "user", "content": user}]
    import time as _t

    t0 = _t.time()
    try:
        raw, usage = chat_json(msg, temperature=0.2, max_tokens=1600, timeout=timeout)
    except Exception:
        raw, usage = chat_json(msg, temperature=0.0, max_tokens=1600, timeout=timeout)

    want = set(int(x) for x in idxs)
    items = raw.get("items") if isinstance(raw, dict) else None
    if not items:
        items = []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            i = int(it.get("idx"))
        except Exception:
            continue
        if i not in want:
            continue
        one = _s(it.get("one_line"), 80)
        if not one:
            continue
        text_i = paras[i].get("text") or ""
        sec_i = _heading_ctx(paras, i)
        any_sm = False
        picked = {}  # Deduplicate term variants within the same paragraph.
        for t in (it.get("terms") or [])[:5]:
            if isinstance(t, dict) and t.get("t"):
                tt = _s(t.get("t"), 40)
                sm = bool(t.get("selfmade")) and (
                    not SELF_MADE_GUARD or term_selfmade_ok(text_i, tt, sec_i))
                any_sm = any_sm or sm
                tobj = {"t": tt, "zh": _s(t.get("zh"), 40),
                        "selfmade": sm,
                        "why": _s(t.get("why"), 40) if sm else ""}
                key = _canon_term(tt)
                old = picked.get(key)
                if old is None or (sm and not old["selfmade"]):
                    picked[key] = tobj
        terms = list(picked.values())
        role = _s(it.get("role"), 8).strip()
        if role not in ROLES:
            role = ""
        out.append({
            "idx": i,
            "role": role,
            "one_line": one,
            "note": _s(it.get("note"), 60),
            "terms": terms,
            "selfmade": any_sm
                        or (bool(it.get("selfmade")) and (not SELF_MADE_GUARD or selfmade_ok(text_i)))
                        or (SELF_MADE_GUARD and strong_definition(text_i, sec_i)),
            "anchor": paras[i].get("anchor"),
        })
    meta = {
        "ms": int((_t.time() - t0) * 1000),
        "usage": usage or {},
        "asked": len(idxs),
        "got": len(out),
        "cost": usage_info(usage, config()["model"]),
    }
    return out, meta


ASK_SYSTEM = (
    "你是论文精读助手，回答读者对这篇论文的具体疑问。只依据给你的材料回答；"
    "材料不足以回答时直接说「本次提供的材料不足」，并指出还需要哪部分内容；不能据此断言整篇论文没写。"
    "摘要要点是辅助理解，不是原文证据；只引用本次明确提供的原文段落，不为摘要补造段号。"
    "中文，先给结论再给依据，180 字以内，不要寒暄。引用材料时写成 [#段落编号]。"
)

_STOP = set(
    "the a an of to in on for with and or is are was were be been being it its this that these those as by at "
    "from we our their they them which what how why when does do did can could should would may might must not no "
    "than then there here also such more most much many use used using paper".split()
)


def _tokens(t):
    return [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", (t or "").lower()) if w not in _STOP]


def retrieve(parsed, question, k=3, exclude=None):
    """Rank body/heading paragraphs by TF-IDF-style overlap with query terms."""
    import math
    paras = parsed["paras"]
    stem = lambda word: word[:-1] if len(word)>4 and word.endswith('s') else word
    terms={stem(t) for t in _tokens(question)}
    docs={i:[stem(t) for t in _tokens(p.get('text',''))] for i,p in enumerate(paras)
          if i!=exclude and p.get('kind') in ('body','heading')}
    scored=[]
    for i,tokens in docs.items():
        present=set(tokens)&terms
        if not present:continue
        score=sum((1+math.log(1+tokens.count(term)))*math.log(1+len(docs)/(1+sum(term in other for other in docs.values()))) for term in present)
        scored.append((score,i))
    return [i for _,i in sorted(scored,key=lambda v:(-v[0],v[1]))[:k]]


def search_query(parsed, question, idx=None):
    """Expand a Chinese question into English retrieval terms without inventing facts."""
    if not re.search(r'[\u4e00-\u9fff]',question):return question,{}
    cfg=config()
    options={'thinking':False} if cfg['base'] in ('https://api.deepseek.com','https://api.deepseek.com/v1') else {}
    title=parsed.get('title') or next((p['text'] for p in parsed['paras'] if p.get('kind')=='title'),'')
    selected=parsed['paras'][idx]['text'][:300] if idx is not None and 0<=idx<len(parsed['paras']) else ''
    usage={}
    aliases={'原料':'synthesis formulation monomer curing agent ingredients composition',
             '组成':'synthesis constituent composition monomer ingredients',
             '形变':'deformation glass transition temperature heating cooling shape fixation recovery',
             '优点':'advantages benefits discussion', '缺点':'limitations drawbacks discussion',
             '优缺点':'advantages limitations discussion challenges'}
    intent=' '.join(v for key,v in aliases.items() if key in question)
    try:
        text,usage=chat([{'role':'system','content':'将中文论文阅读问题转换成英文原文检索词。只生成检索词，不回答问题，不虚构论文事实。给出问题的专业词、通用同义词和相关章节词；避免只输出在全文重复的论文主题或缩写。只输出JSON {"terms":[5到12个英文词或短语]}。'},
                         {'role':'user','content':json.dumps({'question':question,'paper_title':title,'selected_context':selected},ensure_ascii=False)}],
                        cfg=cfg,json_mode=True,max_tokens=500,**options)
        raw=json.loads(text)
        terms=raw.get('terms',[])
        if isinstance(terms,list) and any(isinstance(t,str) for t in terms):
            return intent+' '+' '.join(t[:80] for t in terms[:12] if isinstance(t,str)),usage
    except (ValueError,RuntimeError,TypeError,AttributeError):pass
    return question+' '+intent,usage


def ask(parsed, question, idx=None, summary=None, timeout=120):
    """Answer a reader question using selected/retrieved source paragraphs and summary context."""
    import time as _t

    paras = parsed["paras"]
    query, query_usage = search_query(parsed, question, idx)
    picked = retrieve(parsed, query, 4, exclude=idx)
    if not picked and summary:
        # Fall back to summary claim paragraphs when retrieval finds no matches.
        picked = [c["idx"] for c in (summary.get("claims") or [])[:3]
                  if isinstance(c.get("idx"), int) and 0 <= c["idx"] < len(paras)]
    blocks = []
    provided = []
    if idx is not None and 0 <= idx < len(paras):
        blocks.append("[#%d 读者选中] %s" % (idx, paras[idx]["text"][:3500]))
        provided.append(idx)
    for i in picked:
        blocks.append("[#%d] %s" % (i, paras[i]["text"][:3500]))
        provided.append(i)
    if not blocks:
        for i in range(min(3, len(paras))):
            blocks.append("[#%d] %s" % (i, paras[i]["text"][:3500]))
            provided.append(i)
    ctx = ""
    if summary:
        ctx = "摘要要点：%s\n关键主张：%s\n" % (
            "；".join(summary.get("tl_dr") or []),
            "；".join(c.get("claim", "") for c in (summary.get("claims") or [])[:5]),
        )
    user = "论文标题：%s\n%s\n材料段落：\n\n%s\n\n读者的问题：%s" % (
        parsed.get("title") or "",
        ctx,
        "\n\n".join(blocks),
        question,
    )
    t0 = _t.time()
    text, usage = chat(
        [{"role": "system", "content": ASK_SYSTEM}, {"role": "user", "content": user}],
        temperature=0.2,
        max_tokens=900,
        timeout=timeout,
        json_mode=False,
        thinking=False if config()["base"] in ("https://api.deepseek.com", "https://api.deepseek.com/v1") else None,
    )
    if not isinstance(text, str) or not text.strip() or usage.get("finish_reason") == "length":
        raise ValueError("追问未返回完整回答，请重试")
    usage = merge_usage(usage, query_usage)
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text, flags=re.S)
    used = list(dict.fromkeys(provided))
    references = list(dict.fromkeys(int(a or b) for a, b in re.findall(r"\[\s*#(\d+)\s*\]|#(\d+)", text)))
    sources = [{"idx":i,"page":paras[i]["page"],"text":paras[i]["text"][:3500],
                "truncated":len(paras[i]["text"]) > 3500} for i in used]
    return {
        "answer": text.strip(),
        "used": used,
        "sources": sources,
        "cited": [i for i in references if i in used],
        "unverified_citations": [i for i in references if i not in used],
        "citation_version": 1,
        "meta": {"ms": int((_t.time() - t0) * 1000), "usage": usage or {},
                 "retrieved": picked, "cost": usage_info(usage, config()["model"])},
    }
