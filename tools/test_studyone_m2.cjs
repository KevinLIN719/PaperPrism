const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function loadScript(file, ctx) {
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), ctx, { filename: file });
}

function makeFakeDom() {
  const listeners = new Map();
  const makeEl = (tag = 'div') => {
    const el = {
      tagName: tag.toUpperCase(),
      id: '',
      className: '',
      innerHTML: '',
      textContent: '',
      value: '',
      checked: false,
      disabled: false,
      hidden: false,
      placeholder: '',
      dataset: {},
      attributes: {},
      style: { props: {}, setProperty(k, v) { this.props[k] = v; }, removeProperty(k) { delete this.props[k]; } },
      classList: {
        set: new Set(),
        add(c) { this.set.add(c); },
        remove(c) { this.set.delete(c); },
        toggle(c, f) { if (f === undefined) { if (this.set.has(c)) this.set.delete(c); else this.set.add(c); } else if (f) this.set.add(c); else this.set.delete(c); },
        contains(c) { return this.set.has(c); },
      },
      children: [],
      listeners: new Map(),
      addEventListener(type, fn) {
        if (!this.listeners.has(type)) this.listeners.set(type, []);
        this.listeners.get(type).push(fn);
      },
      dispatch(type, event = {}) {
        const list = this.listeners.get(type) || [];
        for (const fn of list) fn({ target: this, ...event });
      },
      appendChild(child) { this.children.push(child); return child; },
      setAttribute(k, v) { this.attributes[k] = String(v); },
      toggleAttribute(k, f) { if (f) this.attributes[k] = ''; else delete this.attributes[k]; },
      focus() { this.focused = true; },
      closest() { return null; },
      querySelector(sel) { return bySelector.get(sel) || null; },
      querySelectorAll(sel) { return bySelectorAll.get(sel) || []; },
    };
    return el;
  };

  const bySelector = new Map();
  const bySelectorAll = new Map();
  const byId = new Map();

  function register(id, el = makeEl()) {
    el.id = id;
    byId.set(id, el);
    bySelector.set('#' + id, el);
    return el;
  }

  const rootEl = makeEl('html');
  const bodyEl = makeEl('body');
  const doc = {
    readyState: 'complete',
    documentElement: rootEl,
    body: bodyEl,
    createElement: makeEl,
    getElementById(id) { return byId.get(id) || null; },
    querySelector(sel) { return bySelector.get(sel) || null; },
    querySelectorAll(sel) { return bySelectorAll.get(sel) || []; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatchEvent(evt) {
      const list = listeners.get(evt.type) || [];
      for (const fn of list) fn(evt);
    },
    _register: register,
    _setAll(sel, arr) { bySelectorAll.set(sel, arr); },
  };
  return doc;
}

(async () => {
  // 1. Verify index.html structure
  const indexHtml = fs.readFileSync('web/index.html', 'utf8');
  assert(indexHtml.includes('href="/literature"'), 'index.html missing literature entry');
  assert(indexHtml.includes('href="/books"'), 'index.html missing books entry');
  assert(indexHtml.includes('href="/code"'), 'index.html missing code entry');
  assert(indexHtml.includes('/studyone-shell.js'));
  assert(indexHtml.includes('/settings-center.js'));
  assert(indexHtml.includes('/studyone-home.js'));

  // 2. Test StudyOneShell theme, tasks, and legacy importer API calls
  const storage = new Map([
    ['paperprism.reader.layout.v1', JSON.stringify({ active: { appearance: { theme: 'warm' } } })],
  ]);
  const calls = [];
  const doc = makeFakeDom();
  const ctx = {
    document: doc,
    localStorage: {
      getItem: k => (storage.has(k) ? storage.get(k) : null),
      setItem: (k, v) => storage.set(k, String(v)),
      removeItem: k => storage.delete(k),
    },
    CustomEvent: function CustomEvent(type, init) { this.type = type; this.detail = init?.detail; },
    async fetch(url, opts) {
      calls.push({ url, opts });
      if (url === '/api/tasks') {
        return { ok: true, status: 200, json: async () => ({ tasks: [{ task_id: 't1', workspace: 'books', status: 'running', kind: 'parse' }] }) };
      }
      if (url === '/api/tasks/t1/cancel?workspace=books') {
        return { ok: true, status: 200, json: async () => ({ task_id: 't1', status: 'cancelled' }) };
      }
      if (url === '/api/legacy/library') {
        return { ok: true, status: 200, json: async () => ({ items: [{ legacy_path: 'papers/old.pdf', name: 'old.pdf', kb: 120, sha: 'a'.repeat(64), suggested_workspace: 'literature' }] }) };
      }
      if (url.startsWith('/api/legacy/preview?path=')) {
        return { ok: true, status: 200, json: async () => ({ name: 'old.pdf', pages: 5, overview: { worth_reading: '值得精读' } }) };
      }
      if (url === '/api/workspaces/books/import-legacy') {
        return { ok: true, status: 200, json: async () => ({ results: [{ legacy_path: 'papers/old.pdf', doc_id: 'a'.repeat(64), already_exists: false }] }) };
      }
      if (url === '/api/settings' && !opts) {
        return {
          ok: true, status: 200,
          json: async () => ({
            provider: 'api', base: 'https://api.deepseek.com/v1', model: 'deepseek-chat',
            key_set: true, key_masked: 'sk-123…abcd', key_source: 'settings',
            vision_provider: 'api', vision_base: 'https://api.deepseek.com/v1', vision_model: 'deepseek-flash', vision_key_set: true,
            zhihu_secret_source: 'settings', config_revision: 'rev-1',
            effective_text: { channel: 'api', model: 'deepseek-chat', ready: true },
            effective_vision: { channel: 'api', model: 'deepseek-flash', ready: true, inherited: false },
          }),
        };
      }
      if (url === '/api/settings' && opts?.method === 'POST') {
        const body = JSON.parse(opts.body);
        return {
          ok: true, status: 200,
          json: async () => ({
            provider: body.provider || 'app',
            vision_provider: body.vision_provider || 'inherit',
            text_codex_model: body.text_codex_model || '',
            vision_codex_model: body.vision_codex_model || '',
            base: 'https://api.deepseek.com/v1', model: 'deepseek-chat',
            key_set: true, key_source: 'settings',
            vision_base: 'https://api.deepseek.com/v1', vision_model: 'deepseek-flash', vision_key_set: true,
            zhihu_secret_source: body.zhihu_access_secret === '' ? 'none' : 'settings',
            config_revision: 'rev-2',
            effective_text: { channel: 'app', model: 'codex-app', ready: true },
            effective_vision: { channel: 'app', model: 'codex-app', ready: true, inherited: true },
          }),
        };
      }
      if (url === '/api/settings/test') {
        const body = JSON.parse(opts.body);
        return {
          ok: true, status: 200,
          json: async () => ({ ok: true, ms: 42, model: body.channel === 'vision' ? 'codex-app' : 'deepseek-chat', reply: body.channel === 'vision' ? 'B' : 'pong' }),
        };
      }
      if (url.startsWith('/api/settings/subscription/status')) {
        if (url.includes('provider=agy')) {
          return {
            ok: true, status: 200,
            json: async () => ({ available: true, version: '1.6.3', supports_vision: true, models: [{ id: 'gemini-4-neon-medium', displayName: 'Gemini Neon (Medium)' }] }),
          };
        }
        return {
          ok: true, status: 200,
          json: async () => ({ available: true, version: 'codex-cli 0.175.0', chatgpt: true, app_server: true, models: [{ id: 'gpt-5.4' }] }),
        };
      }
      if (url === '/api/health') {
        return {
          ok: true, status: 200,
          json: async () => ({
            ok: true, demo: false, brand: 'StudyOne',
            llm: { model: 'codex-app', base: 'codex://local', key_set: true },
            vision: { channel: 'app', model: 'codex-app', ready: true },
            config_revision: 'rev-2',
          }),
        };
      }
      if (url === '/api/workspaces/summary') {
        return {
          ok: true, status: 200,
          json: async () => ({
            workspaces: {
              literature: { doc_count: 3, recent: [{ doc_id: 'd1', name: 'attention.pdf', updated: 1700000000 }], tasks: { queued: 0, running: 1, failed: 0 } },
              books: { doc_count: 1, recent: [{ doc_id: 'b1', name: 'craig.pdf', updated: 1700000100 }], tasks: { queued: 0, running: 0, failed: 0 } },
              code: { course_count: 2, active_sessions: 1, recent: [{ course_id: 'D1/main', session_id: 's1' }], tasks: { queued: 0, running: 0, failed: 0 } },
            },
            legacy: { available: true, pdf_count: 7, store_count: 11 },
          }),
        };
      }
      throw new Error('Unexpected fetch: ' + url);
    },
  };
  ctx.globalThis = ctx;

  loadScript('web/studyone-shell.js', ctx);
  loadScript('web/settings-center.js', ctx);
  loadScript('web/studyone-home.js', ctx);

  // Theme reads legacy warm without overwriting legacy key, persists only to studyone.theme.v1
  assert.equal(ctx.StudyOneShell.readTheme(), 'warm');
  ctx.StudyOneShell.applyTheme('sage', true);
  assert.equal(storage.get('studyone.theme.v1'), 'sage');
  assert(storage.get('paperprism.reader.layout.v1').includes('warm'));
  assert.equal(doc.documentElement.attributes['data-reader-theme'], '');

  // Tasks API + cancellation
  const tasks = await ctx.StudyOneShell.fetchTasks();
  assert.equal(tasks.length, 1);
  const cancelled = await ctx.StudyOneShell.cancelTask('t1', 'books');
  assert.equal(cancelled.status, 'cancelled');

  // Legacy read-only & copy-on-import
  const legacy = await ctx.StudyOneShell.loadLegacyLibrary();
  assert.equal(legacy[0].legacy_path, 'papers/old.pdf');
  const preview = await ctx.StudyOneShell.previewLegacyItem('papers/old.pdf');
  assert.equal(preview.overview.worth_reading, '值得精读');
  const imported = await ctx.StudyOneShell.importLegacyItems('books', ['papers/old.pdf']);
  assert.equal(imported.results[0].already_exists, false);
  await assert.rejects(() => ctx.StudyOneShell.importLegacyItems('code', ['papers/old.pdf']), /文献阅读或技术书籍/);

  // Settings Center pure helpers: incremental patch, unique provider field, Zhihu clear, inherit resolution
  const patch1 = ctx.StudyOneSettings.buildPatch(
    { provider: 'app', base: 'https://api.deepseek.com/v1', model: 'deepseek-chat', vision_provider: 'inherit', key: '', zhihu_access_secret: '' },
    { provider: 'api', base: 'https://api.deepseek.com/v1', model: 'deepseek-chat', vision_provider: 'api' },
    { clearZhihu: true }
  );
  assert.deepEqual(JSON.parse(JSON.stringify(patch1)), { provider: 'app', vision_provider: 'inherit', zhihu_access_secret: '' });
  assert(!('text_provider' in patch1), 'must use provider as sole persisted text provider field');
  assert.equal(ctx.StudyOneSettings.effectiveVisionKind('app', 'inherit'), 'app');
  assert.equal(ctx.StudyOneSettings.effectiveVisionKind('api', 'inherit'), 'api');
  assert.equal(ctx.StudyOneSettings.effectiveVisionKind('api', 'cli'), 'cli');

  // Settings Center full modal flow (open -> edit -> save -> test text & vision -> diagnostics)
  const setIds = [
    's1-eff-text', 's1-eff-vision', 's1-text-provider', 's1-text-codex-model', 's1-text-effort',
    's1-text-codex-group', 's1-text-api-group', 's1-api-preset', 's1-api-base', 's1-api-model',
    's1-api-key', 's1-clear-key-row', 's1-clear-key', 's1-vision-provider', 's1-vision-hint',
    's1-vision-codex-group', 's1-vision-api-group', 's1-vision-codex-model', 's1-vision-effort',
    's1-vision-base', 's1-vision-model', 's1-vision-key', 's1-clear-vkey-row', 's1-clear-vkey',
    's1-zhihu-source', 's1-zhihu-secret', 's1-zhihu-remove-row', 's1-zhihu-remove',
    's1-pref-theme', 's1-pref-mascot', 's1-open-legacy', 's1-set-save', 's1-set-stat',
    's1-test-text', 's1-test-text-stat', 's1-test-vision', 's1-test-vision-stat',
    's1-diag-check', 's1-diag-models', 's1-diag-stat', 's1-diag-cli', 's1-diag-login',
    's1-diag-app', 's1-diag-path', 's1-diag-model-list', 's1-codex-models',
  ];
  for (const id of setIds) doc._register(id);
  doc._setAll('.s1-set-tab', []);
  doc._setAll('.s1-set-pane', []);

  await ctx.StudyOneSettings.open();
  assert.equal(doc.getElementById('s1-text-provider').value, 'api');
  assert.equal(doc.getElementById('s1-vision-provider').value, 'api');
  assert.equal(doc.getElementById('s1-zhihu-remove-row').hidden, false);

  doc.getElementById('s1-text-provider').value = 'app';
  doc.getElementById('s1-vision-provider').value = 'inherit';
  doc.getElementById('s1-zhihu-remove').checked = true;
  const saved = await ctx.StudyOneSettings.save();
  assert.equal(saved.config_revision, 'rev-2');
  const saveCall = calls.find(c => c.url === '/api/settings' && c.opts?.method === 'POST');
  assert.deepEqual(JSON.parse(saveCall.opts.body), {
    provider: 'app',
    vision_provider: 'inherit',
    zhihu_access_secret: '',
  });

  const textTest = await ctx.StudyOneSettings.testChannel('text');
  assert.equal(textTest.ok, true);
  assert.equal(textTest.reply, 'pong');
  const visionTest = await ctx.StudyOneSettings.testChannel('vision');
  assert.equal(visionTest.ok, true);
  assert.equal(visionTest.reply, 'B');

  // Auto-save dirty form before running connection test
  const beforeAutoSaveIdx = calls.length;
  doc.getElementById('s1-vision-provider').value = 'agy';
  const autoSaveVisionTest = await ctx.StudyOneSettings.testChannel('vision');
  assert.equal(autoSaveVisionTest.ok, true);
  const autoSaveCalls = calls.slice(beforeAutoSaveIdx);
  const saveIdx = autoSaveCalls.findIndex(c => c.url === '/api/settings' && c.opts?.method === 'POST');
  const testIdx = autoSaveCalls.findIndex(c => c.url === '/api/settings/test' && c.opts?.method === 'POST');
  assert(saveIdx >= 0 && testIdx > saveIdx, 'testChannel must auto-save dirty changes before /api/settings/test');
  assert.equal(JSON.parse(autoSaveCalls[saveIdx].opts.body).vision_provider, 'agy');

  const diag = await ctx.StudyOneSettings.runDiagnostics(true);
  assert.equal(diag.app_server, true);
  assert(doc.getElementById('s1-codex-models').innerHTML.includes('gpt-5.4'));

  // Antigravity CLI (agy) subscription diagnostics & channel label
  assert(ctx.StudyOneSettings.CHANNEL_LABELS.agy.includes('Antigravity'));
  assert.equal(ctx.StudyOneSettings.effectiveVisionKind('agy', 'inherit'), 'agy');
  const agyDiag = await ctx.StudyOneSettings.runDiagnostics(true, 'agy');
  assert.equal(agyDiag.available, true);
  assert.equal(agyDiag.supports_vision, true);
  assert(doc.getElementById('s1-codex-models').innerHTML.includes('gemini-4-neon-medium'));
  const grouped = ctx.StudyOneSettings.groupAgyModels([
    { id: 'gemini-4-neon-high', displayName: 'Gemini Neon (High)' },
    { id: 'gemini-4-neon-low', displayName: 'Gemini Neon (Low)' },
    { id: 'gemini-4-neon-medium', displayName: 'Gemini Neon (Medium)' },
    { id: 'gemini-pro-orchestrator-neon', displayName: 'Orchestrator (Neon)' },
  ]);
  assert.equal(grouped.length, 2);
  assert.equal(grouped[0].family, 'gemini-4-neon');
  assert.equal(grouped[0].label, 'Gemini Neon');
  assert.equal(grouped[0].efforts.map(e => e.effort).join(','), 'low,medium,high');
  assert.equal(grouped[1].family, 'gemini-pro-orchestrator-neon');
  assert.equal(grouped[1].efforts.length, 0);

  // Extras theme dropdown remains interactive inside data-pane="extras"
  const settingsSrc = fs.readFileSync('web/settings-center.js', 'utf8');
  const extrasIdx = settingsSrc.indexOf('data-pane="extras"');
  const prefIdx = settingsSrc.indexOf('id="s1-pref-theme"');
  const extrasEnd = settingsSrc.indexOf('</section>', extrasIdx);
  assert(extrasIdx > 0 && prefIdx > extrasIdx && prefIdx < extrasEnd, 's1-pref-theme must be inside extras pane');

  // StudyOneMascot selectable A(owl)/B(ori)/D(bot) + preview/cancel/commit lifecycle + layout editor integration
  loadScript('web/studyone-mascot.js', ctx);
  assert.equal(ctx.StudyOneMascot.currentId(), 'owl');
  for (const id of ['owl', 'ori', 'bot']) {
    ctx.StudyOneMascot.set(id);
    assert.equal(ctx.StudyOneMascot.currentId(), id);
    for (const kind of ['idle', 'reading']) {
      const rel = ctx.StudyOneMascot.asset(kind);
      assert(fs.existsSync('web' + rel), 'Missing mascot asset: web' + rel);
    }
  }
  ctx.StudyOneMascot.preview('owl');
  assert.equal(ctx.StudyOneMascot.currentId(), 'owl');
  assert.equal(ctx.StudyOneMascot.savedId(), 'bot');
  ctx.StudyOneMascot.endPreview();
  assert.equal(ctx.StudyOneMascot.currentId(), 'bot');
  ctx.StudyOneMascot.set('off');
  assert.equal(ctx.StudyOneMascot.isHidden(), true);

  // Mascot switcher lives in layout editor only (removed from settings center & kanshan speech bar)
  const layoutEditorSrc = fs.readFileSync('web/reading-layout-editor.js', 'utf8');
  assert(layoutEditorSrc.includes('layout-mascot') && layoutEditorSrc.includes('StudyOneMascot.preview'));
  assert(!settingsSrc.includes('s1-pref-mascot'));
  const kanshanSrc = fs.readFileSync('web/kanshan.js', 'utf8');
  assert(!kanshanSrc.includes('mascot-switch'));
  // Bookmarks use clean standard SVG tabs without mascot image overlay
  const bmSrc = fs.readFileSync('web/reading-bookmark.js', 'utf8');
  assert(!bmSrc.includes('bookmark.png') && !bmSrc.includes('bookmark-peek.png'));

  // Home Hub rendering
  for (const id of [
    's1-health-text', 's1-health-vision', 's1-health-rev', 's1-home-status',
    's1-metrics-literature', 's1-recent-literature',
    's1-metrics-books', 's1-recent-books',
    's1-metrics-code', 's1-recent-code',
    's1-legacy-banner', 's1-legacy-copy',
  ]) doc._register(id);
  await ctx.StudyOneHome.refresh(doc);
  assert(doc.getElementById('s1-metrics-literature').innerHTML.includes('3'));
  assert(doc.getElementById('s1-recent-literature').innerHTML.includes('/literature?doc=d1'));
  assert(doc.getElementById('s1-recent-books').innerHTML.includes('/books?doc=b1'));
  assert(doc.getElementById('s1-recent-code').innerHTML.includes('/code?course=D1%2Fmain&session=s1'));
  assert.equal(doc.getElementById('s1-legacy-banner').hidden, false);
  assert(doc.getElementById('s1-legacy-copy').textContent.includes('7 份 PDF'));

  console.log('PASS StudyOne M2 shell, settings center (text+vision subscription/API), legacy importer and home hub');
})().catch(err => {
  console.error(err);
  process.exitCode = 1;
});
