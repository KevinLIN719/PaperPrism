/* StudyOne shared shell: theme sync, top navigation, per-workspace task drawer, legacy copy-on-import */
(function (global) {
  'use strict';

  const THEME_KEY = 'studyone.theme.v1';
  const LEGACY_LAYOUT_KEY = 'paperprism.reader.layout.v1';
  const WORKSPACES = [
    { id: 'literature', label: '文献阅读', href: '/literature' },
    { id: 'books', label: '技术书籍', href: '/books' },
    { id: 'code', label: '课程与知识学习', href: '/code' },
  ];
  const WS_LABELS = { literature: '文献阅读', books: '技术书籍', code: '课程与知识学习' };
  const TASK_STATUS_LABELS = {
    queued: '排队中',
    running: '进行中',
    completed: '已完成',
    failed: '失败',
    cancelled: '已取消',
    interrupted: '已中断',
  };
  const THEMES = {
    white: { label: '经典白', bg: '#f4f4f4', paper: '#ffffff', ink: '#171717', muted: '#616161', line: '#dedede', soft: '#f1f1f1', hover: '#e5e5e5', dark: false },
    gray: { label: '柔和灰', bg: '#e6e8ec', paper: '#f2f3f5', ink: '#17181a', muted: '#5a5f69', line: '#cfd3da', soft: '#e8eaee', hover: '#dcdfe6', dark: false },
    warm: { label: '暖白纸', bg: '#eae2d3', paper: '#f5f0e6', ink: '#25211a', muted: '#685f51', line: '#d8ceb9', soft: '#ece5d6', hover: '#e0d6c2', dark: false },
    sage: { label: '豆沙绿', bg: '#d5e2d8', paper: '#e3ede5', ink: '#1a2720', muted: '#4f6257', line: '#bed0c3', soft: '#d8e4db', hover: '#cad9ce', dark: false },
    dark: { label: '深色黑', bg: '#111214', paper: '#191a1c', ink: '#efefef', muted: '#a5aab3', line: '#33363d', soft: '#232529', hover: '#2e3138', dark: true },
    system: { label: '跟随系统', system: true },
  };

  function escapeHtml(text) {
    return String(text ?? '').replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function storageGet(key) {
    try { return global.localStorage?.getItem(key) ?? null; }
    catch { return null; }
  }

  function storageSet(key, value) {
    try { global.localStorage?.setItem(key, value); return true; }
    catch { return false; }
  }

  function readTheme() {
    const saved = storageGet(THEME_KEY);
    if (saved && Object.prototype.hasOwnProperty.call(THEMES, saved)) return saved;
    try {
      const legacy = JSON.parse(storageGet(LEGACY_LAYOUT_KEY) || '{}');
      const name = legacy?.active?.appearance?.theme || legacy?.appearance?.theme;
      if (name && Object.prototype.hasOwnProperty.call(THEMES, name)) return name;
    } catch { /* ignore legacy parse error */ }
    return 'white';
  }

  function resolveThemePalette(name) {
    let mode = Object.prototype.hasOwnProperty.call(THEMES, name) ? name : 'white';
    if (mode === 'system') {
      const dark = Boolean(global.matchMedia?.('(prefers-color-scheme: dark)')?.matches);
      mode = dark ? 'dark' : 'white';
    }
    return { mode, ...THEMES[mode] };
  }

  function applyTheme(name, persist = false) {
    const chosen = Object.prototype.hasOwnProperty.call(THEMES, name) ? name : 'white';
    if (persist) storageSet(THEME_KEY, chosen);
    if (global.ReadingTheme && typeof global.ReadingTheme.apply === 'function') {
      global.ReadingTheme.apply({ theme: chosen });
    } else if (global.document?.documentElement) {
      const root = global.document.documentElement;
      const palette = resolveThemePalette(chosen);
      const styled = palette.mode !== 'white';
      const vars = {
        bg: palette.bg, paper: palette.paper, ink: palette.ink, muted: palette.muted,
        line: palette.line, accent: palette.ink, 'on-accent': palette.paper,
        'button-ink': palette.ink, 'button-soft': palette.soft,
        'button-hover': palette.hover, 'button-primary': palette.ink,
      };
      for (const [key, val] of Object.entries(vars)) {
        if (styled) root.style.setProperty('--' + key, val);
        else root.style.removeProperty('--' + key);
      }
      root.toggleAttribute('data-reader-theme', styled);
      root.toggleAttribute('data-reader-dark', palette.dark);
    }
    return chosen;
  }

  function workspaceLabel(ws) {
    return WS_LABELS[ws] || ws || '未知工作区';
  }

  function taskStatusLabel(status) {
    return TASK_STATUS_LABELS[status] || status || '';
  }

  function formatTime(ts) {
    if (!ts) return '';
    const d = new Date(Number(ts) * 1000);
    if (Number.isNaN(d.getTime())) return '';
    const pad = n => String(n).padStart(2, '0');
    return `${d.getMonth() + 1}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  async function apiJson(url, options) {
    const res = await global.fetch(url, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || `请求失败 (${res.status})`);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  // Global Task Drawer
  let taskOverlay = null;
  let taskFilter = 'all';
  let taskPollTimer = null;
  let taskBadgeEl = null;

  async function fetchTasks(workspace) {
    const qs = workspace && workspace !== 'all' ? `?workspace=${encodeURIComponent(workspace)}` : '';
    const data = await apiJson('/api/tasks' + qs);
    return Array.isArray(data.tasks) ? data.tasks : [];
  }

  async function cancelTask(taskId, workspace) {
    const qs = workspace ? `?workspace=${encodeURIComponent(workspace)}` : '';
    return apiJson(`/api/tasks/${encodeURIComponent(taskId)}/cancel${qs}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
  }

  function updateTaskBadge(tasks) {
    if (!taskBadgeEl) return;
    const active = tasks.filter(t => t.status === 'queued' || t.status === 'running').length;
    taskBadgeEl.textContent = String(active);
    taskBadgeEl.classList.toggle('s1-badge-muted', active === 0);
  }

  function ensureTaskDrawer() {
    if (taskOverlay || !global.document?.body) return taskOverlay;
    const overlay = global.document.createElement('div');
    overlay.className = 's1-overlay';
    overlay.id = 's1-task-overlay';
    overlay.innerHTML = `
      <div class="s1-dialog" role="dialog" aria-modal="true" aria-label="后台任务管理">
        <div class="s1-dialog-head">
          <h2>后台任务（按工作区隔离）</h2>
          <button type="button" class="s1-btn" data-s1-close>关闭</button>
        </div>
        <div class="s1-dialog-body">
          <div class="s1-filter-bar" role="group" aria-label="按工作区筛选任务">
            <button type="button" class="s1-btn" data-ws-filter="all" aria-pressed="true">全部</button>
            <button type="button" class="s1-btn" data-ws-filter="literature" aria-pressed="false">文献阅读</button>
            <button type="button" class="s1-btn" data-ws-filter="books" aria-pressed="false">技术书籍</button>
            <button type="button" class="s1-btn" data-ws-filter="code" aria-pressed="false">课程与知识学习</button>
            <button type="button" class="s1-btn" data-s1-refresh style="margin-left:auto">刷新</button>
          </div>
          <p class="s1-muted" id="s1-task-status" role="status"></p>
          <div class="s1-task-list" id="s1-task-list"></div>
        </div>
      </div>`;
    overlay.addEventListener('click', e => {
      if (e.target === overlay || e.target.closest('[data-s1-close]')) closeTaskDrawer();
    });
    overlay.querySelector('[data-s1-refresh]').addEventListener('click', () => refreshTaskDrawer());
    overlay.querySelectorAll('[data-ws-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        taskFilter = btn.dataset.wsFilter;
        overlay.querySelectorAll('[data-ws-filter]').forEach(b => {
          b.setAttribute('aria-pressed', String(b.dataset.wsFilter === taskFilter));
        });
        refreshTaskDrawer();
      });
    });
    global.document.body.appendChild(overlay);
    taskOverlay = overlay;
    return overlay;
  }

  async function refreshTaskDrawer() {
    const overlay = ensureTaskDrawer();
    if (!overlay) return;
    const statusEl = overlay.querySelector('#s1-task-status');
    const listEl = overlay.querySelector('#s1-task-list');
    statusEl.textContent = '正在读取任务…';
    try {
      const allTasks = await fetchTasks('all');
      updateTaskBadge(allTasks);
      const visible = taskFilter === 'all' ? allTasks : allTasks.filter(t => t.workspace === taskFilter);
      if (!visible.length) {
        statusEl.textContent = '当前筛选范围内没有后台任务。';
        listEl.innerHTML = '';
        return;
      }
      statusEl.textContent = `共 ${visible.length} 条记录（仅展示脱敏摘要，各工作区互不干扰）。`;
      listEl.innerHTML = visible.map(task => {
        const cancellable = task.status === 'queued' || task.status === 'running';
        return `<div class="s1-task-row" data-task-id="${escapeHtml(task.task_id)}">
          <div class="s1-legacy-meta">
            <div class="s1-chip-row">
              <span class="s1-dot s1-dot-${escapeHtml(task.workspace)}"></span>
              <strong>${escapeHtml(workspaceLabel(task.workspace))}</strong>
              <span class="s1-chip">${escapeHtml(task.kind || 'task')}</span>
              <span class="s1-chip">${escapeHtml(taskStatusLabel(task.status))}</span>
            </div>
            <span class="s1-muted">任务 ID：${escapeHtml(task.task_id)}${task.updated_at ? ' · ' + escapeHtml(formatTime(task.updated_at)) : ''}</span>
            ${task.error ? `<span class="s1-status-bad">${escapeHtml(task.error)}</span>` : ''}
          </div>
          <div>${cancellable
            ? `<button type="button" class="s1-btn" data-cancel-task="${escapeHtml(task.task_id)}" data-cancel-ws="${escapeHtml(task.workspace)}">取消任务</button>`
            : ''}</div>
        </div>`;
      }).join('');
      listEl.querySelectorAll('[data-cancel-task]').forEach(btn => {
        btn.addEventListener('click', async () => {
          btn.disabled = true;
          try {
            await cancelTask(btn.dataset.cancelTask, btn.dataset.cancelWs);
            await refreshTaskDrawer();
          } catch (err) {
            statusEl.textContent = '取消失败：' + (err.message || err);
            btn.disabled = false;
          }
        });
      });
    } catch (err) {
      statusEl.textContent = '无法读取后台任务：' + (err.message || err);
    }
  }

  function openTaskDrawer(defaultWs = 'all') {
    const overlay = ensureTaskDrawer();
    if (!overlay) return;
    taskFilter = ['literature', 'books', 'code'].includes(defaultWs) ? defaultWs : 'all';
    overlay.querySelectorAll('[data-ws-filter]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.dataset.wsFilter === taskFilter));
    });
    overlay.classList.add('open');
    return refreshTaskDrawer();
  }

  function closeTaskDrawer() {
    if (taskOverlay) taskOverlay.classList.remove('open');
  }

  // Legacy Read-Only Library & Copy-on-Import Modal
  let legacyOverlay = null;
  let legacyOnImported = null;

  async function loadLegacyLibrary() {
    const data = await apiJson('/api/legacy/library');
    return Array.isArray(data.items) ? data.items : [];
  }

  async function previewLegacyItem(legacyPath) {
    return apiJson('/api/legacy/preview?path=' + encodeURIComponent(legacyPath));
  }

  async function importLegacyItems(workspace, legacyPaths) {
    if (!['literature', 'books'].includes(workspace)) {
      throw new Error('旧库文档仅支持复制到文献阅读或技术书籍工作区');
    }
    return apiJson(`/api/workspaces/${encodeURIComponent(workspace)}/import-legacy`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ legacy_paths: legacyPaths }),
    });
  }

  function ensureLegacyModal() {
    if (legacyOverlay || !global.document?.body) return legacyOverlay;
    const overlay = global.document.createElement('div');
    overlay.className = 's1-overlay';
    overlay.id = 's1-legacy-overlay';
    overlay.innerHTML = `
      <div class="s1-dialog" role="dialog" aria-modal="true" aria-label="旧版书库（只读）">
        <div class="s1-dialog-head">
          <h2>旧版书库（只读）</h2>
          <button type="button" class="s1-btn" data-s1-close>关闭</button>
        </div>
        <div class="s1-dialog-body">
          <p class="s1-muted">原有 <code>papers/</code> 与 <code>store/*.json</code> 全程保持只读不动。你可以勾选需要的文档，显式复制到指定工作区（重复导入幂等并保留已新增笔记）。</p>
          <div class="s1-filter-bar">
            <label>复制到工作区：
              <select id="s1-legacy-target" class="s1-theme-select">
                <option value="literature">文献阅读</option>
                <option value="books">技术书籍</option>
              </select>
            </label>
            <button type="button" class="s1-btn" id="s1-legacy-select-suggested">按推荐勾选</button>
            <button type="button" class="s1-btn" id="s1-legacy-refresh">刷新列表</button>
          </div>
          <p class="s1-muted" id="s1-legacy-status" role="status"></p>
          <div class="s1-legacy-list" id="s1-legacy-list"></div>
          <div class="s1-preview-box" id="s1-legacy-preview" hidden></div>
        </div>
        <div class="s1-dialog-foot">
          <span class="s1-muted" id="s1-legacy-result" role="status"></span>
          <div style="display:flex;gap:8px">
            <button type="button" class="s1-btn" data-s1-close>关闭</button>
            <button type="button" class="s1-btn s1-btn-primary" id="s1-legacy-import-btn" disabled>复制所选到目标工作区</button>
          </div>
        </div>
      </div>`;
    overlay.addEventListener('click', e => {
      if (e.target === overlay || e.target.closest('[data-s1-close]')) closeLegacyImporter();
    });
    overlay.querySelector('#s1-legacy-refresh').addEventListener('click', () => refreshLegacyList());
    overlay.querySelector('#s1-legacy-target').addEventListener('change', () => updateLegacyImportButton());
    overlay.querySelector('#s1-legacy-select-suggested').addEventListener('click', () => {
      const target = overlay.querySelector('#s1-legacy-target').value;
      overlay.querySelectorAll('input[name="s1-legacy-pick"]').forEach(box => {
        box.checked = box.dataset.suggested === target;
      });
      updateLegacyImportButton();
    });
    overlay.querySelector('#s1-legacy-import-btn').addEventListener('click', async () => {
      const target = overlay.querySelector('#s1-legacy-target').value;
      const picks = [...overlay.querySelectorAll('input[name="s1-legacy-pick"]:checked')].map(el => el.value);
      if (!picks.length) return;
      const btn = overlay.querySelector('#s1-legacy-import-btn');
      const resultEl = overlay.querySelector('#s1-legacy-result');
      btn.disabled = true;
      resultEl.className = 's1-muted';
      resultEl.textContent = `正在复制 ${picks.length} 份文档到「${workspaceLabel(target)}」…`;
      try {
        const res = await importLegacyItems(target, picks);
        const rows = res.results || [];
        const created = rows.filter(r => !r.already_exists).length;
        const existed = rows.length - created;
        resultEl.className = 's1-status-ok';
        resultEl.innerHTML = `完成：新复制 ${created} 份${existed ? `，已存在并保留笔记 ${existed} 份` : ''}。<a href="/${escapeHtml(target)}" style="color:inherit;margin-left:6px">前往${escapeHtml(workspaceLabel(target))} →</a>`;
        await refreshLegacyList();
        if (typeof legacyOnImported === 'function') legacyOnImported(target, rows);
      } catch (err) {
        resultEl.className = 's1-status-bad';
        resultEl.textContent = '复制失败：' + (err.message || err);
      } finally {
        updateLegacyImportButton();
      }
    });
    global.document.body.appendChild(overlay);
    legacyOverlay = overlay;
    return overlay;
  }

  function updateLegacyImportButton() {
    if (!legacyOverlay) return;
    const count = legacyOverlay.querySelectorAll('input[name="s1-legacy-pick"]:checked').length;
    const btn = legacyOverlay.querySelector('#s1-legacy-import-btn');
    btn.disabled = count === 0;
    btn.textContent = count ? `复制所选（${count} 份）到目标工作区` : '复制所选到目标工作区';
  }

  async function refreshLegacyList() {
    const overlay = ensureLegacyModal();
    if (!overlay) return;
    const statusEl = overlay.querySelector('#s1-legacy-status');
    const listEl = overlay.querySelector('#s1-legacy-list');
    const previewEl = overlay.querySelector('#s1-legacy-preview');
    previewEl.hidden = true;
    statusEl.textContent = '正在扫描原有只读书库…';
    try {
      const items = await loadLegacyLibrary();
      if (!items.length) {
        statusEl.textContent = '未在 papers/ 目录发现可导入的旧 PDF。';
        listEl.innerHTML = '';
        updateLegacyImportButton();
        return;
      }
      statusEl.textContent = `发现 ${items.length} 份旧库 PDF（只读视图）。`;
      listEl.innerHTML = items.map(item => {
        const imported = Array.isArray(item.imported_in) ? item.imported_in : [];
        const badges = [
          `<span class="s1-chip">${escapeHtml(item.kb)} KB</span>`,
          item.has_record ? `<span class="s1-chip">含旧记录 · ${escapeHtml(item.notes || 0)} 笔记 · ${escapeHtml(item.asks || 0)} 问</span>` : '<span class="s1-chip">无旧记录</span>',
          `<span class="s1-chip">推荐：${escapeHtml(workspaceLabel(item.suggested_workspace || 'literature'))}</span>`,
          ...imported.map(ws => `<span class="s1-chip">已导入：${escapeHtml(workspaceLabel(ws))}</span>`),
        ].join('');
        return `<div class="s1-legacy-row">
          <label>
            <input type="checkbox" name="s1-legacy-pick" value="${escapeHtml(item.legacy_path)}" data-suggested="${escapeHtml(item.suggested_workspace || 'literature')}">
            <div class="s1-legacy-meta">
              <span class="s1-legacy-name">${escapeHtml(item.name)}</span>
              <div class="s1-chip-row">${badges}</div>
            </div>
          </label>
          <div style="display:flex;gap:6px;flex:none">
            <button type="button" class="s1-btn" data-preview-path="${escapeHtml(item.legacy_path)}">只读预览</button>
            <a class="s1-btn" style="text-decoration:none" href="/api/legacy/pdf?path=${encodeURIComponent(item.legacy_path)}" target="_blank" rel="noopener">查看原 PDF</a>
          </div>
        </div>`;
      }).join('');
      listEl.querySelectorAll('input[name="s1-legacy-pick"]').forEach(box => {
        box.addEventListener('change', updateLegacyImportButton);
      });
      listEl.querySelectorAll('[data-preview-path]').forEach(btn => {
        btn.addEventListener('click', async () => {
          previewEl.hidden = false;
          previewEl.innerHTML = '<p class="s1-muted">正在读取只读摘要…</p>';
          try {
            const info = await previewLegacyItem(btn.dataset.previewPath);
            const ov = info.overview || {};
            previewEl.innerHTML = `
              <h4>只读预览：${escapeHtml(info.name || info.legacy_path)}</h4>
              <p class="s1-muted">SHA：${escapeHtml((info.sha || '').slice(0, 16))}… · 页数：${escapeHtml(info.pages || '未知')} · 批注 ${escapeHtml(info.annots || 0)} · 笔记 ${escapeHtml(info.notes || 0)}</p>
              ${ov.worth_reading ? `<p><strong>阅读建议：</strong>${escapeHtml(ov.worth_reading)}</p>` : ''}
              ${ov.overview ? `<p>${escapeHtml(ov.overview)}</p>` : '<p class="s1-muted">暂无已保存摘要概览（只读模式不会触发解析或模型调用）。</p>'}`;
          } catch (err) {
            previewEl.innerHTML = `<p class="s1-status-bad">预览失败：${escapeHtml(err.message || err)}</p>`;
          }
        });
      });
      updateLegacyImportButton();
    } catch (err) {
      statusEl.textContent = '读取旧库失败：' + (err.message || err);
    }
  }

  function openLegacyImporter(defaultWorkspace = 'literature', onImported = null) {
    const overlay = ensureLegacyModal();
    if (!overlay) return;
    legacyOnImported = onImported;
    const select = overlay.querySelector('#s1-legacy-target');
    if (select && ['literature', 'books'].includes(defaultWorkspace)) select.value = defaultWorkspace;
    const resultEl = overlay.querySelector('#s1-legacy-result');
    if (resultEl) resultEl.textContent = '';
    overlay.classList.add('open');
    return refreshLegacyList();
  }

  function closeLegacyImporter() {
    if (legacyOverlay) legacyOverlay.classList.remove('open');
  }

  function mountHeader(container, options = {}) {
    if (!container) return null;
    const current = options.current || 'home';
    const currentTheme = applyTheme(readTheme(), false);
    const navLinks = WORKSPACES.map(ws => `
      <a class="s1-nav-link" href="${ws.href}" data-ws="${ws.id}"${current === ws.id ? ' aria-current="page"' : ''}>
        <span class="s1-dot s1-dot-${ws.id}" aria-hidden="true"></span>${ws.label}
      </a>`).join('');
    const themeOptions = Object.entries(THEMES).map(([id, cfg]) =>
      `<option value="${id}"${id === currentTheme ? ' selected' : ''}>${cfg.label}</option>`).join('');
    container.innerHTML = `
      <header class="s1-shell-bar" role="banner">
        <div class="s1-shell-left">
          <a class="s1-brand" href="/" aria-label="StudyOne 首页">
            <span class="s1-brand-mark" aria-hidden="true">S1</span>
            <span>StudyOne</span>
          </a>
          <nav class="s1-shell-nav" aria-label="学习工作区导航">${navLinks}</nav>
        </div>
        <div class="s1-shell-right">
          <button type="button" class="s1-btn" id="s1-tasks-btn" title="查看按工作区隔离的后台任务">
            任务 <span class="s1-badge s1-badge-muted" id="s1-tasks-badge">0</span>
          </button>
          <select class="s1-theme-select" id="s1-theme-select" aria-label="外观主题" title="切换界面外观主题">${themeOptions}</select>
          <button type="button" class="s1-btn" id="s1-settings-btn" title="打开 StudyOne 设置中心">设置中心</button>
        </div>
      </header>`;
    taskBadgeEl = container.querySelector('#s1-tasks-badge');
    const tasksBtn = container.querySelector('#s1-tasks-btn');
    const themeSelect = container.querySelector('#s1-theme-select');
    const settingsBtn = container.querySelector('#s1-settings-btn');

    tasksBtn.addEventListener('click', () => openTaskDrawer(current === 'home' ? 'all' : current));
    themeSelect.addEventListener('change', () => applyTheme(themeSelect.value, true));
    settingsBtn.addEventListener('click', () => {
      if (typeof options.onOpenSettings === 'function') options.onOpenSettings();
      else if (global.StudyOneSettings?.open) global.StudyOneSettings.open();
    });

    const pollTasks = async () => {
      try { updateTaskBadge(await fetchTasks('all')); }
      catch { /* non-local or offline; keep badge quiet */ }
    };
    if (options.pollTasks !== false && typeof global.fetch === 'function') {
      void pollTasks();
      if (taskPollTimer) global.clearInterval(taskPollTimer);
      if (typeof global.setInterval === 'function') {
        taskPollTimer = global.setInterval(pollTasks, 10000);
      }
    }
    return { refreshTasks: pollTasks, openTasks: openTaskDrawer, openLegacyImporter };
  }

  if (global.document) {
    global.document.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        closeTaskDrawer();
        closeLegacyImporter();
      }
    });
  }

  global.StudyOneShell = {
    THEME_KEY,
    WORKSPACES,
    THEMES,
    escapeHtml,
    workspaceLabel,
    taskStatusLabel,
    formatTime,
    readTheme,
    applyTheme,
    mountHeader,
    fetchTasks,
    cancelTask,
    openTaskDrawer,
    closeTaskDrawer,
    loadLegacyLibrary,
    previewLegacyItem,
    importLegacyItems,
    openLegacyImporter,
    closeLegacyImporter,
  };
})(globalThis);
