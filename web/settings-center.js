/* StudyOne unified Settings Center: Text & Vision channels (ChatGPT subscription + API), diagnostics, Zhihu & preferences */
(function (global) {
  'use strict';

  const API_PRESETS = [
    { id: 'deepseek', label: 'DeepSeek 官方', base: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
    { id: 'openai', label: 'OpenAI 兼容', base: 'https://api.openai.com/v1', model: 'gpt-4.1-mini' },
    { id: 'siliconflow', label: '硅基流动', base: 'https://api.siliconflow.cn/v1', model: 'deepseek-ai/DeepSeek-V3' },
    { id: 'moonshot', label: 'Moonshot (Kimi)', base: 'https://api.moonshot.cn/v1', model: 'moonshot-v1-8k' },
    { id: 'zhipu', label: '智谱 BigModel', base: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4-flash' },
    { id: 'qwen', label: '通义千问 DashScope', base: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
    { id: 'custom', label: '自定义兼容 API', base: '', model: '' },
  ];

  const CHANNEL_LABELS = {
    api: '兼容 API',
    app: 'ChatGPT 订阅 · Codex App Server',
    cli: 'ChatGPT 订阅 · Codex CLI',
    agy: 'Antigravity 订阅 · agy CLI',
    inherit: '跟随文本来源',
  };

  const SOURCE_LABELS = {
    settings: '界面设置',
    env: '环境变量 / .env',
    default: '默认值',
    none: '未配置',
  };

  function escapeHtml(text) {
    return String(text ?? '').replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function channelLabel(ch) {
    return CHANNEL_LABELS[ch] || ch || '兼容 API';
  }

  function buildPatch(currentValues, baselineValues, flags = {}) {
    const patch = {};
    const plainFields = [
      'provider', 'base', 'model',
      'text_codex_model', 'text_reasoning_effort',
      'vision_provider', 'vision_base', 'vision_model',
      'vision_codex_model', 'vision_reasoning_effort',
    ];
    for (const field of plainFields) {
      if (!(field in currentValues)) continue;
      const next = String(currentValues[field] ?? '').trim();
      const prev = String(baselineValues[field] ?? '').trim();
      if (next !== prev) patch[field] = next;
    }
    if (flags.clearKey) patch.key = '';
    else if (String(currentValues.key ?? '').trim()) patch.key = String(currentValues.key).trim();

    if (flags.clearVisionKey) patch.vision_key = '';
    else if (String(currentValues.vision_key ?? '').trim()) patch.vision_key = String(currentValues.vision_key).trim();

    if (flags.clearZhihu) patch.zhihu_access_secret = '';
    else if (String(currentValues.zhihu_access_secret ?? '').trim()) {
      patch.zhihu_access_secret = String(currentValues.zhihu_access_secret).trim();
    }

    if ('authorized_course_roots' in currentValues && Array.isArray(currentValues.authorized_course_roots)) {
      const nextRoots = currentValues.authorized_course_roots.map(v => String(v ?? '').trim()).filter(Boolean);
      const prevRoots = Array.isArray(baselineValues.authorized_course_roots)
        ? baselineValues.authorized_course_roots.map(v => String(v ?? '').trim()).filter(Boolean)
        : [];
      if (JSON.stringify(nextRoots) !== JSON.stringify(prevRoots)) {
        patch.authorized_course_roots = nextRoots;
      }
    }
    return patch;
  }

  function effectiveVisionKind(textProvider, visionProvider) {
    if (visionProvider === 'inherit') return textProvider === 'api' ? 'api' : textProvider;
    return visionProvider || 'api';
  }

  let overlay = null;
  let baseline = {};
  let latestInfo = null;
  let activeTab = 'text';
  let onSavedCallback = null;
  let hasCourseRootsField = false;
  let draftCourseRoots = [];
  const modelsByBucket = { codex: [], agy: [] };

  const EFFORT_ORDER = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'];
  const EFFORT_SUFFIX_RE = /-(none|minimal|low|medium|high|xhigh|max)$/i;
  const EFFORT_LABELS = {
    none: 'None', minimal: 'Minimal', low: 'Low', medium: 'Medium', high: 'High', xhigh: 'XHigh', max: 'Max',
  };
  const ALL_EFFORT_OPTIONS_HTML = `
      <option value="">默认（由模型决定）</option>
      <option value="none">none</option>
      <option value="minimal">minimal</option>
      <option value="low">low</option>
      <option value="medium">medium</option>
      <option value="high">high</option>
      <option value="xhigh">xhigh</option>
      <option value="max">max</option>`;

  function providerBucket(prov) {
    return prov === 'agy' ? 'agy' : 'codex';
  }

  function groupAgyModels(list) {
    const groups = new Map();
    for (const m of (list || [])) {
      const id = typeof m === 'string' ? m : (m.id || m.model || m.slug || '');
      if (!id) continue;
      const disp = (typeof m === 'object' && m.displayName) ? String(m.displayName).trim() : id;
      const match = id.match(EFFORT_SUFFIX_RE);
      const effort = match ? match[1].toLowerCase() : '';
      const family = match ? id.slice(0, -(effort.length + 1)) : id;
      const label = match
        ? disp.replace(/\s*\((None|Minimal|Low|Medium|High|XHigh|Max)\)\s*$/i, '').trim() || family
        : disp;
      let grp = groups.get(family);
      if (!grp) {
        grp = { family, label, fixedId: match ? '' : id, efforts: [] };
        groups.set(family, grp);
      }
      if (effort && !grp.efforts.some(e => e.effort === effort)) {
        grp.efforts.push({ effort, id });
      }
    }
    const result = Array.from(groups.values());
    for (const grp of result) {
      grp.efforts.sort((a, b) => EFFORT_ORDER.indexOf(a.effort) - EFFORT_ORDER.indexOf(b.effort));
    }
    return result;
  }

  function syncAgyEffortSelect(effortSel, family, preferredEffort) {
    if (!effortSel) return;
    const grp = groupAgyModels(modelsByBucket.agy).find(g => g.family === family);
    if (!family || !grp || !grp.efforts.length) {
      effortSel.innerHTML = '<option value="">默认（由模型决定）</option>';
      effortSel.value = '';
      effortSel.disabled = true;
      return;
    }
    effortSel.disabled = false;
    effortSel.innerHTML = grp.efforts.map(e =>
      `<option value="${escapeHtml(e.effort)}">${escapeHtml(EFFORT_LABELS[e.effort] || e.effort)}</option>`
    ).join('');
    const picked = grp.efforts.some(e => e.effort === preferredEffort)
      ? preferredEffort
      : (grp.efforts.some(e => e.effort === 'medium') ? 'medium' : grp.efforts[0].effort);
    effortSel.value = picked;
  }

  function populateModelSelect(sel, prov, preferredVal, effortSel, preferredEffort) {
    if (!sel) return;
    const bucket = providerBucket(prov);
    const list = modelsByBucket[bucket] || [];
    const rawCur = preferredVal !== undefined ? String(preferredVal ?? '').trim() : String(sel.value ?? '').trim();

    if (bucket === 'agy') {
      const groups = groupAgyModels(list);
      const match = rawCur.match(EFFORT_SUFFIX_RE);
      const parsedEff = match ? match[1].toLowerCase() : (preferredEffort || '');
      const parsedFam = match ? rawCur.slice(0, -(parsedEff.length + 1)) : rawCur;
      const seen = new Set(['']);
      const opts = ['<option value="">默认（由 CLI 自动选择）</option>'];
      for (const grp of groups) {
        if (seen.has(grp.family)) continue;
        seen.add(grp.family);
        opts.push(`<option value="${escapeHtml(grp.family)}">${escapeHtml(grp.label)}</option>`);
      }
      let targetVal = seen.has(parsedFam) ? parsedFam : rawCur;
      if (targetVal && !seen.has(targetVal)) {
        opts.push(`<option value="${escapeHtml(targetVal)}">${escapeHtml(targetVal)}（当前已保存）</option>`);
      }
      sel.innerHTML = opts.join('');
      sel.value = targetVal;
      syncAgyEffortSelect(effortSel, targetVal, parsedEff);
      return;
    }

    const seen = new Set(['']);
    const opts = ['<option value="">默认（由 CLI 自动选择）</option>'];
    for (const m of list) {
      const id = typeof m === 'string' ? m : (m.id || m.model || m.slug || '');
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const label = (typeof m === 'object' && m.displayName && m.displayName !== id)
        ? `${m.displayName} — ${id}`
        : id;
      opts.push(`<option value="${escapeHtml(id)}">${escapeHtml(label)}</option>`);
    }
    if (rawCur && !seen.has(rawCur)) {
      opts.push(`<option value="${escapeHtml(rawCur)}">${escapeHtml(rawCur)}（当前已保存）</option>`);
    }
    sel.innerHTML = opts.join('');
    sel.value = rawCur;
    if (effortSel) {
      const keepEff = preferredEffort !== undefined ? String(preferredEffort ?? '') : String(effortSel.value ?? '');
      effortSel.disabled = false;
      effortSel.innerHTML = ALL_EFFORT_OPTIONS_HTML;
      effortSel.value = keepEff;
    }
  }

  function resolveModelAndEffort(prov, rawModel, rawEffort) {
    const model = String(rawModel ?? '').trim();
    const effort = String(rawEffort ?? '').trim();
    if (prov !== 'agy') return { model, effort };
    if (!model) return { model: '', effort: '' };
    const grp = groupAgyModels(modelsByBucket.agy).find(g => g.family === model);
    if (!grp) return { model, effort: '' };
    if (!grp.efforts.length) return { model: grp.fixedId || model, effort: '' };
    const hit = grp.efforts.find(e => e.effort === effort)
      || grp.efforts.find(e => e.effort === 'medium')
      || grp.efforts[0];
    return { model: hit.id, effort: '' };
  }

  async function fetchModelsIntoSelect(prov, triggerBtn) {
    if (!overlay || prov === 'api') return;
    const bucket = providerBucket(prov);
    if (triggerBtn) triggerBtn.disabled = true;
    try {
      const url = bucket === 'agy'
        ? '/api/settings/subscription/status?provider=agy&refresh_models=1'
        : '/api/settings/subscription/status?refresh_models=1';
      const res = await global.fetch(url);
      const data = await res.json().catch(() => ({}));
      if (res.ok && Array.isArray(data.models) && data.models.length) {
        modelsByBucket[bucket] = data.models;
        const tProv = overlay.querySelector('#s1-text-provider')?.value || 'api';
        const vProv = effectiveVisionKind(tProv, overlay.querySelector('#s1-vision-provider')?.value || 'api');
        if (providerBucket(tProv) === bucket && tProv !== 'api') {
          populateModelSelect(overlay.querySelector('#s1-text-codex-model'), tProv, undefined, overlay.querySelector('#s1-text-effort'));
        }
        if (providerBucket(vProv) === bucket && vProv !== 'api') {
          populateModelSelect(overlay.querySelector('#s1-vision-codex-model'), vProv, undefined, overlay.querySelector('#s1-vision-effort'));
        }
      }
    } catch { /* non-fatal */ } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  function ensureModal() {
    if (overlay || !global.document?.body) return overlay;
    const root = global.document.createElement('div');
    root.className = 's1-set-overlay';
    root.id = 's1-settings-overlay';
    const presetOptions = API_PRESETS.map(p => `<option value="${p.id}">${escapeHtml(p.label)}</option>`).join('');
    const effortOptions = `
      <option value="">默认（由模型决定）</option>
      <option value="none">none</option>
      <option value="minimal">minimal</option>
      <option value="low">low</option>
      <option value="medium">medium</option>
      <option value="high">high</option>
      <option value="xhigh">xhigh</option>
      <option value="max">max</option>`;
    root.innerHTML = `
      <div class="s1-set-box" role="dialog" aria-modal="true" aria-label="StudyOne 设置中心">
        <div class="s1-set-head">
          <h2>StudyOne 设置中心</h2>
          <button type="button" class="s1-btn" data-set-close>关闭</button>
        </div>
        <div class="s1-set-summary" id="s1-set-summary">
          <div class="s1-set-summary-card">
            <span class="s1-muted">当前生效 · 文本通道</span>
            <strong id="s1-eff-text">读取中…</strong>
          </div>
          <div class="s1-set-summary-card">
            <span class="s1-muted">当前生效 · 视觉通道</span>
            <strong id="s1-eff-vision">读取中…</strong>
          </div>
        </div>
        <div class="s1-set-tabs" role="tablist" aria-label="设置分组">
          <button type="button" class="s1-set-tab" role="tab" data-tab="text" aria-selected="true">文本模型</button>
          <button type="button" class="s1-set-tab" role="tab" data-tab="vision" aria-selected="false">视觉模型</button>
          <button type="button" class="s1-set-tab" role="tab" data-tab="subscription" aria-selected="false">订阅诊断</button>
          <button type="button" class="s1-set-tab" role="tab" data-tab="extras" aria-selected="false">拓展与偏好</button>
        </div>
        <datalist id="s1-codex-models"></datalist>
        <div class="s1-set-body">
          <section class="s1-set-pane active" data-pane="text">
            <label class="s1-set-row">
              <span>文本来源</span>
              <select id="s1-text-provider">
                <option value="api">兼容 API</option>
                <option value="app">ChatGPT 订阅 · Codex App Server（推荐，支持流式）</option>
                <option value="cli">ChatGPT 订阅 · Codex CLI</option>
                <option value="agy">Antigravity 订阅 · agy CLI</option>
              </select>
            </label>
            <p class="s1-set-hint" id="s1-text-hint">兼容 API 按令牌计费；订阅通道复用本机登录，失败不静默回退至付费 API。</p>
            <div class="s1-set-group" id="s1-text-codex-group" hidden>
              <label class="s1-set-row">
                <span>订阅模型</span>
                <div style="display:flex;gap:6px;flex:1;min-width:0">
                  <select id="s1-text-codex-model" style="flex:1;min-width:0"><option value="">默认（由 CLI 自动选择）</option></select>
                  <button type="button" class="s1-btn s1-btn-sm" id="s1-text-model-refresh" title="从本机 CLI 拉取最新可用模型">刷新</button>
                </div>
              </label>
              <label class="s1-set-row">
                <span>推理强度</span>
                <select id="s1-text-effort">${effortOptions}</select>
              </label>
            </div>
            <div class="s1-set-group" id="s1-text-api-group">
              <label class="s1-set-row">
                <span>API 预设</span>
                <select id="s1-api-preset">${presetOptions}</select>
              </label>
              <label class="s1-set-row">
                <span>接口地址</span>
                <input id="s1-api-base" type="text" spellcheck="false" placeholder="https://api.deepseek.com/v1">
              </label>
              <label class="s1-set-row">
                <span>模型名</span>
                <input id="s1-api-model" type="text" spellcheck="false" placeholder="deepseek-chat">
              </label>
              <label class="s1-set-row">
                <span>API Key</span>
                <input id="s1-api-key" type="password" spellcheck="false" autocomplete="off" placeholder="留空 = 不修改">
              </label>
              <label class="s1-set-check" id="s1-clear-key-row" hidden>
                <input id="s1-clear-key" type="checkbox"> 清除界面保存的文本密钥（回退到环境变量或 .env）
              </label>
            </div>
            <div class="s1-set-actions">
              <button type="button" class="s1-btn" id="s1-test-text">测试文本模型</button>
              <span class="s1-muted" id="s1-test-text-stat" role="status"></span>
            </div>
          </section>

          <section class="s1-set-pane" data-pane="vision">
            <label class="s1-set-row">
              <span>视觉来源</span>
              <select id="s1-vision-provider">
                <option value="api">兼容 API（默认）</option>
                <option value="inherit">跟随文本来源</option>
                <option value="app">ChatGPT 订阅 · Codex App Server</option>
                <option value="cli">ChatGPT 订阅 · Codex CLI</option>
                <option value="agy">Antigravity 订阅 · agy CLI</option>
              </select>
            </label>
            <p class="s1-set-hint" id="s1-vision-hint">用于图表解读、证据交叉核对与公式 LaTeX 转写。选择 ChatGPT 订阅时通过本机临时图片安全传递，不永久留存截图。</p>
            <div class="s1-set-group" id="s1-vision-codex-group" hidden>
              <label class="s1-set-row">
                <span>订阅视觉模型</span>
                <div style="display:flex;gap:6px;flex:1;min-width:0">
                  <select id="s1-vision-codex-model" style="flex:1;min-width:0"><option value="">默认（由 CLI 自动选择）</option></select>
                  <button type="button" class="s1-btn s1-btn-sm" id="s1-vision-model-refresh" title="从本机 CLI 拉取最新可用模型">刷新</button>
                </div>
              </label>
              <label class="s1-set-row">
                <span>推理强度</span>
                <select id="s1-vision-effort">${effortOptions}</select>
              </label>
            </div>
            <div class="s1-set-group" id="s1-vision-api-group">
              <label class="s1-set-row">
                <span>视觉接口地址</span>
                <input id="s1-vision-base" type="text" spellcheck="false" placeholder="留空则使用正文 API 地址">
              </label>
              <label class="s1-set-row">
                <span>视觉模型名</span>
                <input id="s1-vision-model" type="text" spellcheck="false" placeholder="DeepSeek 默认 deepseek-flash">
              </label>
              <label class="s1-set-row">
                <span>视觉 API Key</span>
                <input id="s1-vision-key" type="password" spellcheck="false" autocomplete="off" placeholder="留空不修改；同地址可复用正文密钥">
              </label>
              <label class="s1-set-check" id="s1-clear-vkey-row" hidden>
                <input id="s1-clear-vkey" type="checkbox"> 清除界面保存的视觉密钥（回退到环境变量或复用正文密钥）
              </label>
            </div>
            <div class="s1-set-actions">
              <button type="button" class="s1-btn" id="s1-test-vision">测试视觉模型（红蓝方块探针）</button>
              <span class="s1-muted" id="s1-test-vision-stat" role="status"></span>
            </div>
          </section>

          <section class="s1-set-pane" data-pane="subscription">
            <p class="s1-set-hint">检查本机 Codex / Antigravity (agy) CLI 安装、登录与可用模型列表。所有订阅推理均运行在只读隔离环境，失败不静默回退付费 API。</p>
            <label class="s1-set-row" style="margin-bottom:8px">
              <span>诊断通道</span>
              <select id="s1-diag-provider">
                <option value="codex">ChatGPT Codex 订阅</option>
                <option value="agy">Antigravity CLI (agy) 订阅</option>
              </select>
            </label>
            <div class="s1-set-actions" style="margin-top:0">
              <button type="button" class="s1-btn" id="s1-diag-check">检查本机订阅状态</button>
              <button type="button" class="s1-btn" id="s1-diag-models">刷新可用模型列表</button>
              <span class="s1-muted" id="s1-diag-stat" role="status"></span>
            </div>
            <div class="s1-diag-grid" id="s1-diag-grid">
              <div class="s1-diag-item"><small>本地 CLI</small><strong id="s1-diag-cli">未检测</strong></div>
              <div class="s1-diag-item"><small>登录 / 能力</small><strong id="s1-diag-login">未检测</strong></div>
              <div class="s1-diag-item"><small>传输状态</small><strong id="s1-diag-app">未检测</strong></div>
              <div class="s1-diag-item"><small>配置保存位置</small><strong id="s1-diag-path">—</strong></div>
            </div>
            <div class="s1-diag-models" id="s1-diag-model-list" hidden></div>
          </section>

          <section class="s1-set-pane" data-pane="extras">
            <p class="s1-set-hint">知乎拓展阅读密钥（可选）。保存到本机后，仅在文献工作区显式触发时向知乎发送论文检索词。</p>
            <label class="s1-set-row">
              <span>知乎来源</span>
              <span id="s1-zhihu-source" class="s1-muted">—</span>
            </label>
            <label class="s1-set-row">
              <span>知乎密钥</span>
              <input id="s1-zhihu-secret" type="password" spellcheck="false" autocomplete="off" placeholder="Access Secret，留空不修改">
            </label>
            <label class="s1-set-check" id="s1-zhihu-remove-row" hidden>
              <input id="s1-zhihu-remove" type="checkbox"> 清除界面保存的知乎密钥，回退到环境变量或 .env
            </label>
            <div class="s1-set-group">
              <label class="s1-set-row">
                <span>本地语音引擎</span>
                <select id="s1-asr-mode">
                  <option value="turbo_gpu">Large-v3-Turbo（RTX GPU · 高精度）</option>
                  <option value="small_cpu">Small（CPU INT8 · 显式省显存模式）</option>
                </select>
              </label>
              <label class="s1-set-row">
                <span>语音识别语言</span>
                <select id="s1-asr-lang">
                  <option value="auto">自动检测（推荐中英混说）</option>
                  <option value="zh">中文为主</option>
                  <option value="en">英文为主</option>
                  <option value="yue">粤语</option>
                </select>
              </label>
              <div class="s1-set-actions" style="align-items:center">
                <button type="button" class="s1-btn" id="s1-asr-check">检测本地引擎</button>
                <button type="button" class="s1-btn" id="s1-asr-unload">释放显存</button>
                <span class="s1-muted" id="s1-asr-stat" style="font-size:12px">只读复用本机 LecturePipeline 模型</span>
              </div>
            </div>
            <div class="s1-set-group">
              <label class="s1-set-row">
                <span>界面外观主题</span>
                <select id="s1-pref-theme">
                  <option value="white">经典白</option>
                  <option value="gray">柔和灰</option>
                  <option value="warm">暖白纸</option>
                  <option value="sage">豆沙绿</option>
                  <option value="dark">深色黑</option>
                  <option value="system">跟随系统</option>
                </select>
              </label>
              <div class="s1-set-actions">
                <button type="button" class="s1-btn" id="s1-open-legacy">查看和复制旧版书库</button>
              </div>
            </div>
            <div class="s1-set-group" id="s1-course-roots-group">
              <label class="s1-set-row" style="align-items:flex-start">
                <span>本机授权课程根目录</span>
                <div style="flex:1;min-width:0">
                  <div class="s1-muted" style="font-size:12px;margin-bottom:6px">只读零拷贝绑定录像与课件时使用（例如 <code>D:\CityU</code>），禁止添加 <code>LecturePipeline</code> 或敏感目录。</div>
                  <div id="s1-course-roots-list" style="display:flex;flex-direction:column;gap:4px;margin-bottom:6px"></div>
                  <div style="display:flex;gap:6px">
                    <input id="s1-course-root-input" type="text" spellcheck="false" placeholder="例如 D:\CityU" style="flex:1">
                    <button type="button" class="s1-btn" id="s1-course-root-add">添加</button>
                  </div>
                </div>
              </label>
            </div>
          </section>
        </div>
        <div class="s1-set-foot">
          <span class="s1-muted" id="s1-set-stat" role="status"></span>
          <div style="display:flex;gap:8px;align-items:center">
            <button type="button" class="s1-btn" data-set-close>关闭</button>
            <button type="button" class="s1-btn s1-btn-primary" id="s1-set-save">保存更改</button>
          </div>
        </div>
      </div>`;

    root.addEventListener('click', e => {
      if (e.target === root || e.target.closest('[data-set-close]')) close();
    });
    root.querySelectorAll('.s1-set-tab').forEach(btn => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });
    root.querySelector('#s1-text-provider').addEventListener('change', () => {
      syncVisibility();
      const prov = root.querySelector('#s1-text-provider').value;
      if (prov !== 'api') {
        populateModelSelect(root.querySelector('#s1-text-codex-model'), prov, undefined, root.querySelector('#s1-text-effort'));
        if (!modelsByBucket[providerBucket(prov)].length) void fetchModelsIntoSelect(prov, root.querySelector('#s1-text-model-refresh'));
      }
    });
    root.querySelector('#s1-text-codex-model').addEventListener('change', () => {
      const prov = root.querySelector('#s1-text-provider').value;
      if (prov === 'agy') {
        syncAgyEffortSelect(root.querySelector('#s1-text-effort'), root.querySelector('#s1-text-codex-model').value, root.querySelector('#s1-text-effort').value);
      }
    });
    root.querySelector('#s1-vision-provider').addEventListener('change', () => {
      syncVisibility();
      const eff = effectiveVisionKind(root.querySelector('#s1-text-provider').value, root.querySelector('#s1-vision-provider').value);
      if (eff !== 'api') {
        populateModelSelect(root.querySelector('#s1-vision-codex-model'), eff, undefined, root.querySelector('#s1-vision-effort'));
        if (!modelsByBucket[providerBucket(eff)].length) void fetchModelsIntoSelect(eff, root.querySelector('#s1-vision-model-refresh'));
      }
    });
    root.querySelector('#s1-vision-codex-model').addEventListener('change', () => {
      const eff = effectiveVisionKind(root.querySelector('#s1-text-provider').value, root.querySelector('#s1-vision-provider').value);
      if (eff === 'agy') {
        syncAgyEffortSelect(root.querySelector('#s1-vision-effort'), root.querySelector('#s1-vision-codex-model').value, root.querySelector('#s1-vision-effort').value);
      }
    });
    root.querySelector('#s1-text-model-refresh')?.addEventListener('click', e => {
      const prov = root.querySelector('#s1-text-provider').value;
      if (prov !== 'api') void fetchModelsIntoSelect(prov, e.currentTarget);
    });
    root.querySelector('#s1-vision-model-refresh')?.addEventListener('click', e => {
      const eff = effectiveVisionKind(root.querySelector('#s1-text-provider').value, root.querySelector('#s1-vision-provider').value);
      if (eff !== 'api') void fetchModelsIntoSelect(eff, e.currentTarget);
    });
    root.querySelector('#s1-api-preset').addEventListener('change', () => {
      const preset = API_PRESETS.find(p => p.id === root.querySelector('#s1-api-preset').value);
      if (preset && preset.base) {
        root.querySelector('#s1-api-base').value = preset.base;
        root.querySelector('#s1-api-model').value = preset.model;
      }
    });
    root.querySelector('#s1-clear-key').addEventListener('change', e => {
      const inp = root.querySelector('#s1-api-key');
      inp.disabled = e.target.checked;
      if (e.target.checked) inp.value = '';
    });
    root.querySelector('#s1-clear-vkey').addEventListener('change', e => {
      const inp = root.querySelector('#s1-vision-key');
      inp.disabled = e.target.checked;
      if (e.target.checked) inp.value = '';
    });
    root.querySelector('#s1-zhihu-remove').addEventListener('change', e => {
      const inp = root.querySelector('#s1-zhihu-secret');
      inp.disabled = e.target.checked;
      if (e.target.checked) inp.value = '';
    });
    root.querySelector('#s1-pref-theme').addEventListener('change', e => {
      if (global.StudyOneShell?.applyTheme) {
        global.StudyOneShell.applyTheme(e.target.value, true);
        const headerTheme = global.document.querySelector('#s1-theme-select');
        if (headerTheme) headerTheme.value = e.target.value;
      }
    });
    root.querySelector('#s1-asr-mode')?.addEventListener('change', e => {
      global.StudyOneVoice?.setMode?.(e.target.value);
    });
    root.querySelector('#s1-asr-lang')?.addEventListener('change', e => {
      global.StudyOneVoice?.setLanguage?.(e.target.value);
    });
    root.querySelector('#s1-asr-check')?.addEventListener('click', async () => {
      const stat = root.querySelector('#s1-asr-stat');
      if (stat) stat.textContent = '检测中…';
      try {
        const info = await (global.StudyOneVoice?.fetchStatus
          ? global.StudyOneVoice.fetchStatus()
          : global.fetch('/api/asr/status').then(r => r.json()));
        if (stat) {
          const tOk = info.modes?.turbo_gpu?.available ? 'Turbo GPU 就绪' : 'Turbo GPU 未找到';
          const sOk = info.modes?.small_cpu?.available ? 'Small CPU 就绪' : 'Small CPU 未找到';
          const run = info.worker_running ? `运行中 (${info.active_mode})` : '空闲待命';
          stat.textContent = `${tOk} · ${sOk} · ${run}`;
        }
      } catch (err) {
        if (stat) stat.textContent = '检测失败：' + (err.message || err);
      }
    });
    root.querySelector('#s1-asr-unload')?.addEventListener('click', async () => {
      const stat = root.querySelector('#s1-asr-stat');
      try {
        const res = await (global.StudyOneVoice?.unloadWorker
          ? global.StudyOneVoice.unloadWorker()
          : global.fetch('/api/asr/unload', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then(r => r.json()));
        if (stat) stat.textContent = res.deferred ? res.reason : (res.unloaded ? '已释放语音进程显存' : '当前无常驻语音进程');
      } catch (err) {
        if (stat) stat.textContent = '释放失败：' + (err.message || err);
      }
    });
    root.querySelector('#s1-open-legacy').addEventListener('click', () => {
      close();
      global.StudyOneShell?.openLegacyImporter?.('literature');
    });
    root.querySelector('#s1-course-root-add')?.addEventListener('click', () => {
      const inp = root.querySelector('#s1-course-root-input');
      const val = String(inp?.value || '').trim();
      if (!val) return;
      hasCourseRootsField = true;
      if (!draftCourseRoots.includes(val)) draftCourseRoots = [...draftCourseRoots, val];
      if (inp) inp.value = '';
      renderCourseRoots();
    });
    root.querySelector('#s1-set-save').addEventListener('click', () => save());
    root.querySelector('#s1-test-text').addEventListener('click', () => testChannel('text'));
    root.querySelector('#s1-test-vision').addEventListener('click', () => testChannel('vision'));
    root.querySelector('#s1-diag-check').addEventListener('click', () => runDiagnostics(false));
    root.querySelector('#s1-diag-models').addEventListener('click', () => runDiagnostics(true));

    global.document.body.appendChild(root);
    overlay = root;
    return root;
  }

  function switchTab(tab) {
    activeTab = tab;
    if (!overlay) return;
    overlay.querySelectorAll('.s1-set-tab').forEach(btn => {
      btn.setAttribute('aria-selected', String(btn.dataset.tab === tab));
    });
    overlay.querySelectorAll('.s1-set-pane').forEach(pane => {
      pane.classList.toggle('active', pane.dataset.pane === tab);
    });
  }

  function syncVisibility() {
    if (!overlay) return;
    const textProv = overlay.querySelector('#s1-text-provider').value;
    const visProv = overlay.querySelector('#s1-vision-provider').value;
    const effVis = effectiveVisionKind(textProv, visProv);

    overlay.querySelector('#s1-text-codex-group').hidden = textProv === 'api';
    overlay.querySelector('#s1-text-api-group').hidden = textProv !== 'api';

    const tHint = overlay.querySelector('#s1-text-hint');
    if (tHint) {
      tHint.textContent = textProv === 'agy'
        ? 'Antigravity 订阅通过本机 agy CLI 运行，使用精确模型 ID，失败不静默回退付费 API。'
        : '兼容 API 按令牌计费；ChatGPT 订阅复用本机 Codex 登录，失败不静默回退至付费 API。';
    }

    overlay.querySelector('#s1-vision-codex-group').hidden = effVis === 'api';
    overlay.querySelector('#s1-vision-api-group').hidden = effVis !== 'api';

    const vHint = overlay.querySelector('#s1-vision-hint');
    if (effVis === 'agy') {
      vHint.textContent = '通过 Antigravity 订阅识别图表与公式，图片按请求隔离传递，完成后清理临时文件。';
    } else if (visProv === 'inherit') {
      vHint.textContent = textProv === 'api'
        ? '当前选择「跟随文本来源」，将沿用兼容 API 通道（可覆盖视觉模型名）。'
        : `当前选择「跟随文本来源」，将继承 ${channelLabel(textProv)} 执行图表与公式多模态解读。`;
    } else if (visProv === 'app' || visProv === 'cli') {
      vHint.textContent = `使用 ${channelLabel(visProv)} 解读图表与公式，通过请求专属临时图安全传递，失败不回退至付费 API。`;
    } else {
      vHint.textContent = '使用兼容 API 执行图表与公式视觉解读（保留原有 DeepSeek / OpenAI 兼容配置）。';
    }
  }

  function matchPreset(base, model) {
    const found = API_PRESETS.find(p => p.base && p.base === base && (!p.model || p.model === model));
    return found ? found.id : (API_PRESETS.find(p => p.base && p.base === base)?.id || 'custom');
  }

  function renderCourseRoots() {
    const listEl = overlay?.querySelector?.('#s1-course-roots-list');
    if (!listEl) return;
    if (!draftCourseRoots.length) {
      listEl.innerHTML = '<span class="s1-muted" style="font-size:12px">尚未添加授权目录（添加后点击「保存更改」生效）</span>';
      return;
    }
    listEl.innerHTML = draftCourseRoots.map((item, idx) =>
      `<div style="display:flex;align-items:center;gap:6px;font-size:12px">
        <code style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escapeHtml(item)}</code>
        <button type="button" class="s1-btn s1-btn-sm" data-rm-root="${idx}">移除</button>
      </div>`
    ).join('');
    listEl.querySelectorAll?.('[data-rm-root]').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.rmRoot);
        draftCourseRoots = draftCourseRoots.filter((_, i) => i !== idx);
        renderCourseRoots();
      });
    });
  }

  function applySettingsToForm(s) {
    latestInfo = s;
    const effText = s.effective_text || { channel: s.provider || 'api', model: s.model || '', ready: Boolean(s.key_set) };
    const effVis = s.effective_vision || { channel: s.vision_provider || 'api', model: s.vision_model || '', ready: Boolean(s.vision_key_set), inherited: false };

    overlay.querySelector('#s1-eff-text').textContent =
      `${channelLabel(effText.channel)} · ${effText.model || '未设置'} ${effText.ready ? '（就绪）' : '（需配置）'}`;
    overlay.querySelector('#s1-eff-vision').textContent =
      `${channelLabel(effVis.channel)}${effVis.inherited ? '（继承）' : ''} · ${effVis.model || '未设置'} ${effVis.ready ? '（就绪）' : '（需配置）'}`;

    const setVal = (sel, val) => { overlay.querySelector(sel).value = val ?? ''; };
    setVal('#s1-text-provider', s.provider || 'api');
    populateModelSelect(overlay.querySelector('#s1-text-codex-model'), s.provider || 'api', s.text_codex_model || '', overlay.querySelector('#s1-text-effort'), s.text_reasoning_effort || '');
    setVal('#s1-api-base', s.base || '');
    setVal('#s1-api-model', s.model || '');
    setVal('#s1-api-preset', matchPreset(s.base || '', s.model || ''));

    const keyInput = overlay.querySelector('#s1-api-key');
    keyInput.value = '';
    keyInput.disabled = false;
    keyInput.placeholder = s.key_set
      ? `已配置 ${s.key_masked || '***'}（${SOURCE_LABELS[s.key_source] || ''}），留空不修改`
      : '兼容 API 模式必填（sk-...）';
    const clearKeyRow = overlay.querySelector('#s1-clear-key-row');
    overlay.querySelector('#s1-clear-key').checked = false;
    clearKeyRow.hidden = s.key_source !== 'settings';

    setVal('#s1-vision-provider', s.vision_provider || 'api');
    populateModelSelect(
      overlay.querySelector('#s1-vision-codex-model'),
      effectiveVisionKind(s.provider || 'api', s.vision_provider || 'api'),
      s.vision_codex_model || '',
      overlay.querySelector('#s1-vision-effort'),
      s.vision_reasoning_effort || ''
    );
    setVal('#s1-vision-base', s.vision_base || '');
    setVal('#s1-vision-model', s.vision_model || '');

    const vKeyInput = overlay.querySelector('#s1-vision-key');
    vKeyInput.value = '';
    vKeyInput.disabled = false;
    vKeyInput.placeholder = s.vision_key_set ? '已配置视觉密钥，留空不修改' : '留空可复用同地址正文密钥';
    overlay.querySelector('#s1-clear-vkey').checked = false;
    overlay.querySelector('#s1-clear-vkey-row').hidden = !s.vision_key_set;

    const zhSrc = s.zhihu_secret_source || 'none';
    overlay.querySelector('#s1-zhihu-source').textContent = SOURCE_LABELS[zhSrc] || zhSrc;
    const zhInput = overlay.querySelector('#s1-zhihu-secret');
    zhInput.value = '';
    zhInput.disabled = false;
    overlay.querySelector('#s1-zhihu-remove').checked = false;
    overlay.querySelector('#s1-zhihu-remove-row').hidden = zhSrc !== 'settings';

    overlay.querySelector('#s1-diag-path').textContent = s.settings_path || 'store/workspaces/settings.json';
    const diagSel = overlay.querySelector('#s1-diag-provider');
    if (diagSel) diagSel.value = s.provider === 'agy' ? 'agy' : 'codex';
    if (global.StudyOneShell?.readTheme) {
      setVal('#s1-pref-theme', global.StudyOneShell.readTheme());
    }
    if (global.StudyOneVoice?.getMode) {
      setVal('#s1-asr-mode', global.StudyOneVoice.getMode());
      setVal('#s1-asr-lang', global.StudyOneVoice.getLanguage());
    }

    baseline = {
      provider: s.provider || 'api',
      base: s.base || '',
      model: s.model || '',
      text_codex_model: s.text_codex_model || '',
      text_reasoning_effort: s.text_reasoning_effort || '',
      vision_provider: s.vision_provider || 'api',
      vision_base: s.vision_base || '',
      vision_model: s.vision_model || '',
      vision_codex_model: s.vision_codex_model || '',
      vision_reasoning_effort: s.vision_reasoning_effort || '',
    };
    if (Array.isArray(s.authorized_course_roots)) {
      hasCourseRootsField = true;
      draftCourseRoots = s.authorized_course_roots.map(v => String(v));
      baseline.authorized_course_roots = [...draftCourseRoots];
    } else {
      hasCourseRootsField = false;
      draftCourseRoots = [];
    }
    renderCourseRoots();
    syncVisibility();
  }

  function readFormValues() {
    const textProv = overlay.querySelector('#s1-text-provider').value;
    const visProv = overlay.querySelector('#s1-vision-provider').value;
    const effVis = effectiveVisionKind(textProv, visProv);
    const textResolved = resolveModelAndEffort(
      textProv,
      overlay.querySelector('#s1-text-codex-model').value,
      overlay.querySelector('#s1-text-effort').value
    );
    const visResolved = resolveModelAndEffort(
      effVis,
      overlay.querySelector('#s1-vision-codex-model').value,
      overlay.querySelector('#s1-vision-effort').value
    );
    return {
      values: {
        provider: textProv,
        base: overlay.querySelector('#s1-api-base').value,
        model: overlay.querySelector('#s1-api-model').value,
        key: overlay.querySelector('#s1-api-key').value,
        text_codex_model: textResolved.model,
        text_reasoning_effort: textResolved.effort,
        vision_provider: visProv,
        vision_base: overlay.querySelector('#s1-vision-base').value,
        vision_model: overlay.querySelector('#s1-vision-model').value,
        vision_key: overlay.querySelector('#s1-vision-key').value,
        vision_codex_model: visResolved.model,
        vision_reasoning_effort: visResolved.effort,
        zhihu_access_secret: overlay.querySelector('#s1-zhihu-secret').value,
        ...(hasCourseRootsField ? { authorized_course_roots: [...draftCourseRoots] } : {}),
      },
      flags: {
        clearKey: overlay.querySelector('#s1-clear-key').checked,
        clearVisionKey: overlay.querySelector('#s1-clear-vkey').checked,
        clearZhihu: overlay.querySelector('#s1-zhihu-remove').checked,
      },
    };
  }

  async function save() {
    const { values, flags } = readFormValues();
    const patch = buildPatch(values, baseline, flags);
    const statEl = overlay.querySelector('#s1-set-stat');
    if (!Object.keys(patch).length) {
      statEl.className = 's1-muted';
      statEl.textContent = '没有未保存的改动。';
      return latestInfo;
    }
    const saveBtn = overlay.querySelector('#s1-set-save');
    saveBtn.disabled = true;
    statEl.className = 's1-muted';
    statEl.textContent = '正在保存设置…';
    try {
      const res = await global.fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `保存失败 (${res.status})`);
      applySettingsToForm(data);
      const tProv = data.provider || 'api';
      if (tProv !== 'api' && !modelsByBucket[providerBucket(tProv)].length) {
        void fetchModelsIntoSelect(tProv, overlay?.querySelector?.('#s1-text-model-refresh'));
      }
      const vEff = effectiveVisionKind(tProv, data.vision_provider || 'api');
      if (vEff !== 'api' && providerBucket(vEff) !== providerBucket(tProv) && !modelsByBucket[providerBucket(vEff)].length) {
        void fetchModelsIntoSelect(vEff, overlay?.querySelector?.('#s1-vision-model-refresh'));
      }
      statEl.className = 's1-status-ok';
      statEl.textContent = `已保存（配置版本 ${data.config_revision || '最新'}），新请求立即生效。`;
      if (typeof onSavedCallback === 'function') onSavedCallback(data);
      if (typeof global.CustomEvent === 'function' && global.document?.dispatchEvent) {
        global.document.dispatchEvent(new global.CustomEvent('studyone:settings-saved', { detail: data }));
      }
      return data;
    } catch (err) {
      statEl.className = 's1-status-bad';
      statEl.textContent = '保存失败：' + (err.message || err);
      throw err;
    } finally {
      saveBtn.disabled = false;
    }
  }

  async function testChannel(channel) {
    const btn = overlay.querySelector(channel === 'vision' ? '#s1-test-vision' : '#s1-test-text');
    const statEl = overlay.querySelector(channel === 'vision' ? '#s1-test-vision-stat' : '#s1-test-text-stat');
    const { values, flags } = readFormValues();
    const dirty = Object.keys(buildPatch(values, baseline, flags)).length > 0;
    btn.disabled = true;
    statEl.className = 's1-muted';
    try {
      if (dirty) {
        statEl.textContent = '正在自动保存当前设置…';
        await save();
      }
      statEl.textContent = channel === 'vision' ? '正在发送视觉探针测试图…' : '正在测试文本模型连接…';
      const res = await global.fetch('/api/settings/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `连接失败 (${res.status})`);
      statEl.className = 's1-status-ok';
      statEl.textContent = `连接成功 · ${data.model || ''} · ${data.ms || 0} ms · 回复「${data.reply || 'ok'}」`;
      return data;
    } catch (err) {
      statEl.className = 's1-status-bad';
      statEl.textContent = '测试失败：' + (err.message || err);
      return { ok: false, error: String(err.message || err) };
    } finally {
      btn.disabled = false;
    }
  }

  async function runDiagnostics(refreshModels, providerOverride) {
    const statEl = overlay.querySelector('#s1-diag-stat');
    const checkBtn = overlay.querySelector('#s1-diag-check');
    const modelBtn = overlay.querySelector('#s1-diag-models');
    const diagProv = providerOverride || overlay.querySelector('#s1-diag-provider')?.value || 'codex';
    const isAgy = diagProv === 'agy';
    checkBtn.disabled = true;
    modelBtn.disabled = true;
    statEl.className = 's1-muted';
    statEl.textContent = refreshModels
      ? (isAgy ? '正在拉取 Antigravity CLI 可用模型列表…' : '正在握手并拉取模型列表…')
      : (isAgy ? '正在检测本机 Antigravity CLI (agy) 状态…' : '正在检测本机 Codex 订阅状态…');
    try {
      const qs = [];
      if (isAgy) qs.push('provider=agy');
      if (refreshModels) qs.push('refresh_models=1');
      const url = '/api/settings/subscription/status' + (qs.length ? '?' + qs.join('&') : '');
      const res = await global.fetch(url);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `检测失败 (${res.status})`);
      overlay.querySelector('#s1-diag-cli').textContent = data.available ? (data.version || '已安装') : '未安装';
      if (isAgy) {
        overlay.querySelector('#s1-diag-login').textContent = data.available
          ? (data.supports_vision ? '文本与视觉通道可用（可测试连接）' : '文本通道可用') : '未就绪';
        overlay.querySelector('#s1-diag-app').textContent = data.available ? 'CLI 隔离模式' : '不可用';
      } else {
        overlay.querySelector('#s1-diag-login').textContent = data.chatgpt ? '已登录 ChatGPT' : '未登录 ChatGPT';
        overlay.querySelector('#s1-diag-app').textContent = data.app_server ? '握手正常' : '不可用';
      }
      const models = Array.isArray(data.models) ? data.models : [];
      const listEl = overlay.querySelector('#s1-diag-model-list');
      const datalist = overlay.querySelector('#s1-codex-models');
      if (models.length) {
        modelsByBucket[isAgy ? 'agy' : 'codex'] = models;
        const tProv = overlay.querySelector('#s1-text-provider')?.value || 'api';
        const vProv = effectiveVisionKind(tProv, overlay.querySelector('#s1-vision-provider')?.value || 'api');
        if (tProv !== 'api' && providerBucket(tProv) === (isAgy ? 'agy' : 'codex')) {
          populateModelSelect(overlay.querySelector('#s1-text-codex-model'), tProv, undefined, overlay.querySelector('#s1-text-effort'));
        }
        if (vProv !== 'api' && providerBucket(vProv) === (isAgy ? 'agy' : 'codex')) {
          populateModelSelect(overlay.querySelector('#s1-vision-codex-model'), vProv, undefined, overlay.querySelector('#s1-vision-effort'));
        }
        const names = models.map(m => (typeof m === 'string' ? m : (m.id || m.model || m.slug || ''))).filter(Boolean);
        datalist.innerHTML = names.map(n => `<option value="${escapeHtml(n)}"></option>`).join('');
        listEl.hidden = false;
        listEl.textContent = `可用模型（${names.length}）：\n` + models.map(m => {
          if (typeof m === 'string') return m;
          const id = m.id || m.model || m.slug || '';
          return m.displayName ? `${id}  (${m.displayName})` : id;
        }).filter(Boolean).join('\n');
      } else if (refreshModels) {
        listEl.hidden = false;
        listEl.textContent = isAgy ? '未返回可用模型列表，留空将使用 agy 默认模型。' : '未返回可用模型列表，留空可继续使用 Codex 默认模型。';
      }
      statEl.className = data.error ? 's1-status-bad' : 's1-status-ok';
      statEl.textContent = data.error ? data.error : '检测完成。';
      return data;
    } catch (err) {
      statEl.className = 's1-status-bad';
      statEl.textContent = '检测失败：' + (err.message || err);
      return null;
    } finally {
      checkBtn.disabled = false;
      modelBtn.disabled = false;
    }
  }

  async function open(options = {}) {
    const root = ensureModal();
    if (!root) return null;
    onSavedCallback = typeof options.onSaved === 'function' ? options.onSaved : null;
    switchTab(options.focusZhihu ? 'extras' : (options.tab || 'text'));
    root.classList.add('open');
    const statEl = root.querySelector('#s1-set-stat');
    statEl.className = 's1-muted';
    statEl.textContent = '正在读取配置…';
    root.querySelector('#s1-test-text-stat').textContent = '';
    root.querySelector('#s1-test-vision-stat').textContent = '';
    try {
      const res = await global.fetch('/api/settings');
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `设置读取失败 (${res.status})`);
      applySettingsToForm(data);
      const tProv = data.provider || 'api';
      if (tProv !== 'api' && !modelsByBucket[providerBucket(tProv)].length) {
        void fetchModelsIntoSelect(tProv, overlay?.querySelector?.('#s1-text-model-refresh'));
      }
      const vEff = effectiveVisionKind(tProv, data.vision_provider || 'api');
      if (vEff !== 'api' && providerBucket(vEff) !== providerBucket(tProv) && !modelsByBucket[providerBucket(vEff)].length) {
        void fetchModelsIntoSelect(vEff, overlay?.querySelector?.('#s1-vision-model-refresh'));
      }
      statEl.textContent = `配置版本 ${data.config_revision || '—'} · 修改后点击「保存更改」即时生效`;
      if (options.focusZhihu) root.querySelector('#s1-zhihu-secret')?.focus?.();
      if (options.focusCourseRoots) root.querySelector('#s1-course-root-input')?.focus?.();
      return data;
    } catch (err) {
      statEl.className = 's1-status-bad';
      statEl.textContent = '读取失败：' + (err.message || err);
      return null;
    }
  }

  function close() {
    if (!overlay) return;
    overlay.classList.remove('open');
    const zh = overlay.querySelector('#s1-zhihu-secret');
    if (zh) zh.value = '';
    const k = overlay.querySelector('#s1-api-key');
    if (k) k.value = '';
    const vk = overlay.querySelector('#s1-vision-key');
    if (vk) vk.value = '';
  }

  if (global.document) {
    global.document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && overlay?.classList.contains('open')) close();
    });
  }

  global.StudyOneSettings = {
    API_PRESETS,
    CHANNEL_LABELS,
    buildPatch,
    effectiveVisionKind,
    groupAgyModels,
    open,
    close,
    save,
    testChannel,
    runDiagnostics,
  };
})(globalThis);
