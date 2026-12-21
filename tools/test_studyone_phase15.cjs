const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function loadScript(file, ctx) {
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), ctx, { filename: file });
}

(async () => {
  // 1. Safe Markdown renderer in studyone-code.js (tables, code blocks, ref buttons, XSS protection)
  const codeCtx = {
    globalThis: null,
    URLSearchParams,
  };
  codeCtx.globalThis = codeCtx;
  loadScript('web/studyone-code.js', codeCtx);

  const md = [
    '# D1 · HTTP 与 JSON',
    '## 从前端进入后端',
    '',
    '📄 `server.py:517`',
    '',
    '```python',
    'payload = json.loads("<script>alert(1)</script>")',
    '```',
    '',
    '| 操作 | 函数 |',
    '|---|---|',
    '| 序列化 | `JSON.stringify()` |',
    '| 反序列化 | `json.loads()` |',
    '',
    '> 禁止 <img src=x onerror=alert(1)> 注入',
  ].join('\n');

  const html = codeCtx.StudyOneCode.renderTutorMarkdown(md);
  assert(html.includes('<h1>D1 · HTTP 与 JSON</h1>'));
  assert(html.includes('data-jump-ref="server.py:517-517"'));
  assert(html.includes('<table><thead><tr><th>操作</th><th>函数</th></tr></thead>'));
  assert(html.includes('class="s1-md-codewrap"'));
  assert(!html.includes('<script>alert(1)</script>'), 'raw script must be escaped');
  assert(!html.includes('<img src=x'), 'raw html tags must be escaped');

  // 2. Game-style Skill Tree layout computation & sidebar rendering
  const treeCtx = { globalThis: null };
  treeCtx.globalThis = treeCtx;
  loadScript('web/studyone-skill-tree.js', treeCtx);

  const sampleGraph = {
    domains: [{ id: 'backend', name: '后端' }, { id: 'lang', name: '编程语言' }],
    nodes: [
      { id: 'D1', title: 'HTTP 与 JSON', domain: '后端', domain_id: 'backend', status: 'active', level: 'L1', independence: '独立完成', completed_count: 6, steps_total: 10, course_id: 'D1/main', prereq_ids: [] },
      { id: 'B2', title: 'JS 异步', domain: '编程语言', domain_id: 'lang', status: 'available', level: '待评估', independence: '未验证', completed_count: 0, steps_total: 5, course_id: 'node/B2', prereq_ids: ['D1'] },
    ],
    edges: [{ from: 'D1', to: 'B2', unlocked: false }],
    roadmap: {
      focus_nodes: ['D1', 'B2'],
      stages: [{ id: 'stage-1', title: '阶段一', node_ids: ['D1', 'B2'] }],
    },
  };
  const layout = treeCtx.StudyOneSkillTree.computeLayout(sampleGraph);
  assert.equal(layout.columns.length, 1);
  assert(layout.positions.has('D1'));
  assert(layout.positions.has('B2'));

  const host = { innerHTML: '', querySelectorAll: () => [] };
  treeCtx.StudyOneSkillTree.renderSidebarTree(host, sampleGraph, { currentCourse: 'D1/main' });
  assert(host.innerHTML.includes('全景技能树'));
  assert(host.innerHTML.includes('能力矩阵'));
  assert(host.innerHTML.includes('学习路线'));
  assert(host.innerHTML.includes('当前 3 槽位聚焦'));
  assert(!host.innerHTML.includes('s1-tree-stages'), 'sidebar must not duplicate full stage tree already shown in skill modal');
  assert(host.innerHTML.includes('D1'));

  const refs = codeCtx.StudyOneCode.extractRefsFromMarkdown('先看 `server.py:517-550`，再核对 `web/reader.html:240`。');
  assert.deepEqual(Array.from(refs), ['server.py:517-550', 'web/reader.html:240-240']);

  // 3. Voice module: 16kHz mono PCM WAV encoding + draft-only insertion (never auto-submit)
  const voiceCtx = {
    globalThis: null,
    Buffer,
    ArrayBuffer,
    DataView,
    Float32Array,
    Uint8Array,
    localStorage: new Map(),
  };
  voiceCtx.localStorage.getItem = k => voiceCtx.localStorage.get(k) ?? null;
  voiceCtx.localStorage.setItem = (k, v) => voiceCtx.localStorage.set(k, String(v));
  voiceCtx.globalThis = voiceCtx;
  loadScript('web/studyone-voice.js', voiceCtx);

  const samples = new Float32Array(1600); // 0.1s at 16kHz
  samples[100] = 0.5;
  const wav = voiceCtx.StudyOneVoice.encodePcm16Wav(samples, 16000);
  assert.equal(wav.length, 44 + 1600 * 2);
  const view = new DataView(wav.buffer);
  assert.equal(String.fromCharCode(wav[0], wav[1], wav[2], wav[3]), 'RIFF');
  assert.equal(view.getUint16(20, true), 1); // PCM
  assert.equal(view.getUint16(22, true), 1); // mono
  assert.equal(view.getUint32(24, true), 16000); // 16kHz
  assert.equal(view.getUint16(34, true), 16); // 16-bit

  let inputFired = false;
  let submitted = false;
  const fakeTextarea = {
    value: '我的想法：',
    selectionStart: 5,
    selectionEnd: 5,
    focus() {},
    setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; },
    dispatchEvent(evt) { if (evt.type === 'input') inputFired = true; },
    form: { submit() { submitted = true; } },
  };
  voiceCtx.Event = class Event { constructor(type) { this.type = type; } };
  voiceCtx.StudyOneVoice.insertIntoDraft(fakeTextarea, 'payload["entry"]["text"]');
  assert.equal(fakeTextarea.value, '我的想法： payload["entry"]["text"]');
  assert.equal(inputFired, true);
  assert.equal(submitted, false, 'voice transcription must enter editable draft, never auto-submit');

  // 4. BookMode chapter recap & evidence persistence
  const storeMap = new Map();
  const savedPatches = [];
  const bookCtx = {
    globalThis: null,
    location: { pathname: '/books', search: '' },
    document: { body: { classList: { toggle() {} } }, getElementById: () => null },
    localStorage: {
      getItem: k => storeMap.get(k) ?? null,
      setItem: (k, v) => storeMap.set(k, String(v)),
    },
    state: { sha: 'craig-sha', path: 'data/workspaces/books/files/craig.pdf', doc: { numPages: 318 } },
    saveStore: async (patch, path) => { savedPatches.push({ patch, path }); return { ok: true }; },
  };
  bookCtx.globalThis = bookCtx;
  loadScript('web/studyone-workspace.js', bookCtx);
  loadScript('web/book-mode.js', bookCtx);

  const chNode = { page: 12, title: '第 1 章 概述', children: [] };
  bookCtx.BookMode.prepare(bookCtx.state.path, {}, { mode: 'book', completed: [] });
  bookCtx.BookMode.saveChapterRecap(chNode, {
    summary: '连杆、关节与自由度',
    recap: '机械臂末端位姿由关节变量决定',
    evidence_pages: [12, 15, 15],
  });
  assert.equal(savedPatches.length, 1);
  const persisted = savedPatches[0].patch.book_progress;
  assert.deepEqual(Array.from(persisted.recaps['[12,"第 1 章 概述"]'].evidence_pages), [12, 15]);

  // Simulate page refresh & restore
  bookCtx.BookMode.prepare(bookCtx.state.path, {}, persisted);
  const restored = bookCtx.BookMode.getChapterRecap(chNode);
  assert.equal(restored.summary, '连杆、关节与自由度');
  assert.equal(restored.recap, '机械臂末端位姿由关节变量决定');
  assert.deepEqual(Array.from(restored.evidence_pages), [12, 15]);

  console.log('PASS StudyOne Phase 1.5 (Tutor Markdown, Skill Tree, Voice WAV/Draft, Books Chapter Recap)');
})();
