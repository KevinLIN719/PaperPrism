const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function loadScript(file, ctx) {
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), ctx, { filename: file });
}

function makeFakeEl(tag = 'div', registry = null) {
  const listeners = new Map();
  const children = [];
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
    currentTime: 0,
    duration: 0,
    scrollHeight: 0,
    scrollTop: 0,
    dataset: {},
    attributes: {},
    classList: {
      set: new Set(),
      add(c) { this.set.add(c); },
      remove(c) { this.set.delete(c); },
      toggle(c, f) {
        if (f === undefined) {
          if (this.set.has(c)) this.set.delete(c);
          else this.set.add(c);
        } else if (f) this.set.add(c);
        else this.set.delete(c);
      },
      contains(c) { return this.set.has(c); },
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatch(type, evt = {}) {
      for (const fn of listeners.get(type) || []) fn({ target: this, currentTarget: this, ...evt });
    },
    setAttribute(k, v) { this.attributes[k] = String(v); },
    removeAttribute(k) { delete this.attributes[k]; },
    appendChild(child) { children.push(child); return child; },
    focus() { this.focused = true; },
    pause() { this._paused = true; },
    play() { this._played = true; return Promise.resolve(); },
    load() {},
    querySelector(sel) {
      if (registry && sel.startsWith('#')) return registry.get(sel.slice(1)) || null;
      if (registry && sel.startsWith('[data-') && sel.endsWith(']')) return registry.get(sel) || null;
      if (registry && sel.startsWith('.')) return registry.get(sel) || null;
      return null;
    },
    querySelectorAll() { return []; },
  };
  return el;
}

function makeFakeDom() {
  const byId = new Map();
  const listeners = new Map();
  const body = makeFakeEl('body', byId);
  return {
    readyState: 'complete',
    body,
    documentElement: makeFakeEl('html', byId),
    createElement(tag) { return makeFakeEl(tag, byId); },
    getElementById(id) {
      if (!byId.has(id)) {
        const el = makeFakeEl('div', byId);
        el.id = id;
        byId.set(id, el);
      }
      return byId.get(id);
    },
    querySelector(sel) {
      if (sel.startsWith('#')) return byId.get(sel.slice(1)) || null;
      return null;
    },
    querySelectorAll() { return []; },
    addEventListener(t, fn) {
      if (!listeners.has(t)) listeners.set(t, []);
      listeners.get(t).push(fn);
    },
    dispatchEvent(evt) {
      for (const fn of listeners.get(evt.type) || []) fn(evt);
    },
    _registry: byId,
  };
}

(async () => {
  // 1. Static HTML checks
  const codeHtml = fs.readFileSync('web/code.html', 'utf8');
  assert(codeHtml.includes('id="s1-track-select"'));
  assert(codeHtml.includes('id="s1-open-ingest-btn"'));
  assert(codeHtml.includes('id="s1-course-roadmap"'));
  assert(codeHtml.includes('id="s1-media-stage"'));
  assert(codeHtml.includes('id="s1-active-exercise-bar"'));
  assert(codeHtml.includes('/studyone-player.js'));
  assert(codeHtml.includes('/studyone-media-stage.js'));
  assert(codeHtml.includes('/studyone-course-ingest.js'));
  assert(codeHtml.includes('/studyone-code.js'));

  const indexHtml = fs.readFileSync('web/index.html', 'utf8');
  assert(indexHtml.includes('href="/literature"'));
  assert(indexHtml.includes('href="/books"'));
  assert(indexHtml.includes('href="/code"'));
  assert(indexHtml.includes('课程与知识学习'));

  // 2. StudyOnePlayer pure auto-pause tracker & LocalVideoPlayer
  const playerCtx = { URLSearchParams };
  playerCtx.globalThis = playerCtx;
  loadScript('web/studyone-player.js', playerCtx);
  assert.equal(playerCtx.StudyOnePlayer.formatClock(0), '00:00');
  assert.equal(playerCtx.StudyOnePlayer.formatClock(125), '02:05');
  assert.equal(playerCtx.StudyOnePlayer.formatClock(3661), '01:01:01');

  const tracker = playerCtx.StudyOnePlayer.createAutoPauseTracker();
  tracker.setChapter({ id: 's1', title: 'Intro', start_s: 10, end_s: 60 });
  assert.equal(tracker.onTimeUpdate(55).shouldPause, false);
  assert.equal(tracker.onTimeUpdate(59.7).shouldPause, true);
  // Does not infinitely re-pause after resuming past end_s
  assert.equal(tracker.onTimeUpdate(60.2).shouldPause, false);
  // Seeking back before end_s - 0.8 resets latch so chapter pauses again
  tracker.onSeek(20);
  assert.equal(tracker.onTimeUpdate(59.8).shouldPause, true);
  // Switching chapter enables pausing for the new chapter
  tracker.setChapter({ id: 's2', title: 'Next', start_s: 60, end_s: 120 });
  assert.equal(tracker.onTimeUpdate(119.8).shouldPause, true);
  tracker.setEnabled(false);
  tracker.resetLatch();
  assert.equal(tracker.onTimeUpdate(119.9).shouldPause, false);

  const playerHost = makeFakeEl('div');
  const videoStub = makeFakeEl('video');
  const markersStub = makeFakeEl('div');
  const bannerStub = makeFakeEl('div');
  const warnStub = makeFakeEl('div');
  const errStub = makeFakeEl('div');
  playerHost.querySelector = sel => ({
    '.s1-video-el': videoStub,
    '[data-player-markers]': markersStub,
    '#s1-autopause-banner': bannerStub,
    '[data-player-warn]': warnStub,
    '[data-player-error]': errStub,
  }[sel] || null);
  let pausedCount = 0;
  const player = playerCtx.StudyOnePlayer.createPlayer('local', {});
  assert.equal(player.capabilities.canAutoPause, true);
  player.onChapterEnd(() => { pausedCount += 1; });
  player.mount(playerHost, { streamUrl: '/api/workspaces/code/tracks/cs2312/assets/vid1/stream', duration_s: 300, video_codec: 'hvc1', browser_playable: false });
  assert.equal(warnStub.hidden, false);
  player.setChapters([{ id: 's1', title: 'Intro', start_s: 0, end_s: 60, done: false }], 's1');
  assert.equal(markersStub.hidden, false);
  assert(markersStub.innerHTML.includes('data-ch-id="s1"'));
  videoStub.currentTime = 59.8;
  videoStub.dispatch('timeupdate');
  assert.equal(pausedCount, 1);
  assert.equal(videoStub._paused, true);
  assert.equal(bannerStub.hidden, false);
  player.destroy();

  // 3. StudyOneMediaStage helpers & staged exercise answer disclosure
  const stageCtx = {
    StudyOnePlayer: playerCtx.StudyOnePlayer,
    fetch: async () => ({ ok: true, text: async () => 'Slide text' }),
  };
  stageCtx.globalThis = stageCtx;
  loadScript('web/studyone-media-stage.js', stageCtx);

  const sampleFw = {
    knowledge_units: [
      { title: 'Unit A', text: 'Details A', source: 'slide_text', evidence_ids: ['ev_s1', 'ev_t1'] },
      { title: 'Unit B', text: 'Details B', source: 'teacher_oral', evidence_ids: ['ev_t2'] },
      { title: 'Exam', text: 'Closed book', source: 'exam_notice', evidence_ids: ['ev_t1'] },
    ],
    verify_points: [
      { text: 'Check IDE output', evidence_ids: ['ev_t1'] },
      { text: 'Other verify', evidence_ids: ['ev_t2'] },
    ],
    exam_notice: [{ title: 'Exam', text: 'Closed book' }],
    evidence: {
      ev_s1: { evidence_id: 'ev_s1', kind: 'slide', page: 4, text: 'Slide 4 text' },
      ev_t1: { evidence_id: 'ev_t1', kind: 'transcript', segment_id: 'seg-1', start_s: 120, end_s: 180, text: 'Oral 1', page_hint: 4, confidence: 'inferred' },
      ev_t2: { evidence_id: 'ev_t2', kind: 'transcript', segment_id: 'seg-2', start_s: 600, end_s: 660, text: 'Oral 2', page_hint: 8, confidence: 'manual' },
    },
  };
  assert.equal(stageCtx.StudyOneMediaStage.filterNodeUnits(sampleFw, ['ev_s1']).length, 1);
  assert.equal(stageCtx.StudyOneMediaStage.filterNodeUnits(sampleFw, ['ev_s1', 'ev_t1']).length, 2);
  assert.equal(stageCtx.StudyOneMediaStage.filterNodeVerifyPoints(sampleFw, ['ev_t1']).length, 1);
  const splitEv = stageCtx.StudyOneMediaStage.filterStepEvidence(sampleFw, ['ev_s1', 'ev_t1']);
  assert.equal(splitEv.slides.length, 1);
  assert.equal(splitEv.transcripts.length, 1);

  const stageHost = makeFakeEl('div');
  const videoCol = makeFakeEl('div');
  const slidesCol = makeFakeEl('div');
  const bottomBody = makeFakeEl('div');
  const stripEl = makeFakeEl('div');
  const topEl = makeFakeEl('div');
  topEl.dataset = {};
  stageHost.querySelector = sel => ({
    '[data-stage-top]': topEl,
    '[data-video-col]': videoCol,
    '[data-slides-col]': slidesCol,
    '[data-bottom-body]': bottomBody,
    '[data-step-strip]': stripEl,
  }[sel] || null);

  const stage = stageCtx.StudyOneMediaStage.createStageController(makeFakeDom(), {});
  stage.setBottomTab('exercises');
  // Hidden answer must NOT leak into DOM even if framework had it!
  stage.render(stageHost, {
    trackId: 'cs2312',
    course: {
      title: 'Java Basics',
      pdf_asset_id: 'pdf1',
      video_asset_id: 'vid1',
      pairing_status: 'matched',
      pass_b_status: 'deferred_to_m1b',
      video_span: [100, 300],
      steps: [{ id: 'st1', title: 'Step 1', goal: 'Understand args', evidence_ids: ['ev_s1', 'ev_t1'], video_span: [120, 180] }],
    },
    session: {
      current_step_index: 0,
      completed_steps: [],
      steps: [{ id: 'st1', title: 'Step 1', goal: 'Understand args', evidence_ids: ['ev_s1', 'ev_t1'], video_span: [120, 180] }],
      exercises: [{
        exercise_id: 'ex1', step_id: 'st1', kind: 'choice', prompt: 'What is args[0]?',
        options: ['A. class', 'B. first arg'], answer_revealed: false,
      }],
    },
    framework: sampleFw,
    videoAsset: { duration_s: 900, video_codec: 'avc1', audio_codec: 'mp4a', browser_playable: true },
  });
  assert(bottomBody.innerHTML.includes('参考答案已隐藏'));
  assert(!bottomBody.innerHTML.includes('SECRET_ANS'));

  // Revealed answer renders cleanly
  stage.render(stageHost, {
    trackId: 'cs2312',
    course: {
      title: 'Java Basics',
      pdf_asset_id: 'pdf1',
      video_asset_id: 'vid1',
      pairing_status: 'matched',
      pass_b_status: 'deferred_to_m1b',
      video_span: [100, 300],
      steps: [{ id: 'st1', title: 'Step 1', goal: 'Understand args', evidence_ids: ['ev_s1', 'ev_t1'], video_span: [120, 180] }],
    },
    session: {
      current_step_index: 0,
      completed_steps: [],
      steps: [{ id: 'st1', title: 'Step 1', goal: 'Understand args', evidence_ids: ['ev_s1', 'ev_t1'], video_span: [120, 180] }],
      exercises: [{
        exercise_id: 'ex1', step_id: 'st1', kind: 'choice', prompt: 'What is args[0]?',
        options: ['A. class', 'B. first arg'], answer_revealed: true,
        reference_answer: 'SECRET_ANS', explanation: 'Because JVM omits class name.',
      }],
    },
    framework: sampleFw,
    videoAsset: { duration_s: 900, video_codec: 'avc1', audio_codec: 'mp4a', browser_playable: true },
  });
  assert(bottomBody.innerHTML.includes('SECRET_ANS'));
  assert(bottomBody.innerHTML.includes('已解锁解析'));

  // jumpToEvidence switches slides page & transcript
  stage.jumpToEvidence({ kind: 'slide', page: 9 });
  assert.equal(stage.getState().slidePage, 9);
  stage.jumpToEvidence({ kind: 'transcript', segment_id: 'seg-1', start_s: 120 });
  assert.equal(stage.getState().bottomTab, 'transcript');
  assert(bottomBody.innerHTML.includes('is-highlight'));
  stage.destroy();

  // 4. StudyOneCourseIngest helpers & full mock flow
  const ingestCalls = [];
  let publishedInfo = null;
  const ingestCtx = {
    document: makeFakeDom(),
    setTimeout: () => 1,
    clearTimeout() {},
    async fetch(url, opts) {
      ingestCalls.push({ url, opts });
      if (url === '/api/workspaces/code/tracks' && opts?.method === 'POST') {
        const b = JSON.parse(opts.body);
        return { ok: true, status: 201, json: async () => ({ ...b, builtin: false, node_count: 0 }) };
      }
      if (url.endsWith('/assets')) {
        return { ok: true, status: 200, json: async () => ({ assets: [] }) };
      }
      if (url.endsWith('/lectures') && !opts) {
        return { ok: true, status: 200, json: async () => ({ lectures: [] }) };
      }
      if (url.endsWith('/assets/link')) {
        return { ok: true, status: 200, json: async () => ({ asset_id: 'a1', display_name: 'Topic01.pdf', kind: 'pdf', source_type: 'linked' }) };
      }
      if (url.endsWith('/lectures/ingest')) {
        return { ok: true, status: 202, json: async () => ({ lec_id: 'lec1', status: 'queued', pipeline: { stage: 'prepare' } }) };
      }
      if (url.endsWith('/lectures/lec1/status')) {
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec1', status: 'draft_ready', pipeline: { stage: 'complete', pairing_status: 'matched' } }) };
      }
      if (url.endsWith('/lectures/lec1/framework?draft')) {
        return {
          ok: true, status: 200,
          json: async () => ({
            draft_version: 'd'.repeat(32),
            nodes: [{ node_id: 'n1', title: 'Java Intro', summary: 'Overview', steps: [{ id: 's1' }], exercises: [{ exercise_id: 'e1' }], video_span: [0, 120] }],
            edges: [],
          }),
        };
      }
      if (url.endsWith('/lectures/lec1/confirm-framework')) {
        return { ok: true, status: 200, json: async () => ({ release_id: 'r'.repeat(32), published_version: 'p'.repeat(32), already_published: false }) };
      }
      throw new Error('Unexpected ingest fetch: ' + url);
    },
  };
  ingestCtx.globalThis = ingestCtx;
  loadScript('web/studyone-course-ingest.js', ingestCtx);
  assert.equal(ingestCtx.StudyOneCourseIngest.slugifyTrackId('studyone-code'), 'course-custom');
  assert.equal(ingestCtx.StudyOneCourseIngest.slugifyTrackId('CS2312 OOP!'), 'cs2312-oop');
  const hdrs = ingestCtx.StudyOneCourseIngest.buildUploadHeaders('pdf', '课件 01.pdf');
  assert.equal(hdrs['X-Asset-Kind'], 'pdf');
  assert.equal(hdrs['Content-Type'], 'application/octet-stream');
  assert.equal(decodeURIComponent(hdrs['X-Filename']), '课件 01.pdf');

  const ingestCtrl = ingestCtx.StudyOneCourseIngest.createModalController(ingestCtx.document, {
    onPublished: async (tid, lid, res) => { publishedInfo = { tid, lid, res }; },
  });
  await ingestCtrl.open({ tracks: [{ track_id: 'studyone-code', title: 'Code', builtin: true }] });
  const created = await ingestCtrl.createTrack('cs2312', 'CS2312', 'OOP');
  assert.equal(created.track_id, 'cs2312');
  const linked = await ingestCtrl.linkLocalAsset('pdf', 'D:\\CityU\\CS2312\\Topic01.pdf');
  assert.equal(linked.asset_id, 'a1');
  await ingestCtrl.startIngest({ mode: 'slides_only', title: 'Lec 1', pdf_asset_id: 'a1' });
  await ingestCtrl.pollOnce();
  const pub = await ingestCtrl.publishFramework('stage-1', ['n1']);
  assert.equal(pub.already_published, false);
  assert.equal(publishedInfo.tid, 'cs2312');

  // 4b. Horizontal layout CSS, separated Quick Import vs Inline Slot Picker, Pass C timer & Completed Collapse Card
  const codeCss = fs.readFileSync('web/studyone-code.css', 'utf8');
  assert(codeCss.includes('.s1-ingest-options-row'));
  assert(codeCss.includes('.s1-page-range-field'));
  assert(codeCss.includes('.s1-ingest-section label.s1-check-inline'));
  assert(codeCss.includes('flex-direction: row'));
  assert(codeCss.includes('.s1-quick-import-card'));
  assert(codeCss.includes('.s1-slot-picker'));
  assert(codeCss.includes('.s1-stage-timer'));
  assert(codeCss.includes('.s1-ingest-done-card'));

  // P0-3 z-index guard: global Settings Center must sit above course ingest / skill modal
  const settingsCss = fs.readFileSync('web/settings-center.css', 'utf8');
  const setZ = Number((settingsCss.match(/\.s1-set-overlay\s*\{[^}]*z-index:\s*(\d+)/) || [])[1] || 0);
  const modalZ = Number((codeCss.match(/\.s1-skill-modal\s*\{[^}]*z-index:\s*(\d+)/) || [])[1] || 0);
  assert(setZ > modalZ && modalZ >= 1200, `Expected .s1-set-overlay z-index (${setZ}) > .s1-skill-modal (${modalZ})`);
  assert.equal(ingestCtx.StudyOneCourseIngest.formatDuration(3665), '1时01分05秒');

  const pipSummary = ingestCtx.StudyOneCourseIngest.summarizePipeline({
    status: 'running',
    pipeline: {
      stage: 'pass_c_exercises',
      stage_label: '正在生成练习题与解析（节点 2/6）',
      stage_progress: { done: 2, total: 6 },
      stage_started_at: Math.floor(Date.now() / 1000) - 18,
      windows: { t0: 'complete', t1: 'complete', t2: 'complete', t3: 'complete' },
    },
  });
  assert.equal(pipSummary.completed, 4);
  assert.equal(pipSummary.isPassC, true);
  assert.equal(pipSummary.stageLabel, '正在生成练习题与解析（节点 2/6）');
  assert(pipSummary.elapsedSec >= 17);
  assert(pipSummary.pct >= 90 && pipSummary.pct < 100);

  const uxDoc = makeFakeDom();
  const bodySlot = uxDoc.getElementById('s1-ingest-body');
  const progSlot = uxDoc.getElementById('s1-ingest-progress-slot');
  const draftSlot = uxDoc.getElementById('s1-draft-preview-slot');
  const quickSlot = uxDoc.getElementById('s1-quick-import-slot');
  const pdfPickerSlot = makeFakeEl('div', uxDoc._registry);
  uxDoc._registry.set('[data-slot-picker="pdf"]', pdfPickerSlot);
  const titleInput = uxDoc.getElementById('s1-ingest-title');
  titleInput.value = 'User Typed Title';
  const linkedKinds = [];
  let pollStep = 0;
  const uxCtx = {
    document: uxDoc,
    URLSearchParams,
    setTimeout: () => 1,
    clearTimeout() {},
    setInterval: () => 2,
    clearInterval() {},
    async fetch(url, opts) {
      if (url.startsWith('/api/workspaces/code/authorized-browse')) {
        if (!url.includes('path=')) {
          return {
            ok: true, status: 200,
            json: async () => ({
              roots: [{ name: 'CityU', path: 'D:\\CityU' }],
              current: null,
              dirs: [],
              files: [],
              quick_lectures: [{
                course: 'CS2312',
                title: 'CS2312_Lecture01',
                pdf_path: 'D:\\CityU\\CS2312\\Lectures\\pdf\\Topic01.pdf',
                transcript_path: 'D:\\CityU\\CS2312\\AI_Ready\\CS2312_Lecture01.md',
                video_path: 'D:\\CityU\\CS2312\\Lecture01.mp4',
              }],
            }),
          };
        }
        return {
          ok: true, status: 200,
          json: async () => ({
            roots: [{ name: 'CityU', path: 'D:\\CityU' }],
            current: 'D:\\CityU\\CS2312',
            parent: 'D:\\CityU',
            breadcrumbs: [{ name: 'CityU', path: 'D:\\CityU' }, { name: 'CS2312', path: 'D:\\CityU\\CS2312' }],
            dirs: [{ name: 'AI_Ready', path: 'D:\\CityU\\CS2312\\AI_Ready' }, { name: 'Lectures', path: 'D:\\CityU\\CS2312\\Lectures' }],
            files: [{ name: 'Topic01.pdf', path: 'D:\\CityU\\CS2312\\Lectures\\pdf\\Topic01.pdf', kind: 'pdf', size_bytes: 204800 }],
            quick_lectures: [{
              course: 'CS2312',
              title: 'CS2312_Lecture01',
              pdf_path: 'D:\\CityU\\CS2312\\Lectures\\pdf\\Topic01.pdf',
              transcript_path: 'D:\\CityU\\CS2312\\AI_Ready\\CS2312_Lecture01.md',
              video_path: 'D:\\CityU\\CS2312\\Lecture01.mp4',
            }],
          }),
        };
      }
      if (url.endsWith('/assets') && (!opts || opts.method === 'GET')) return { ok: true, status: 200, json: async () => ({ assets: [] }) };
      if (url.endsWith('/lectures') && (!opts || opts.method === 'GET')) return { ok: true, status: 200, json: async () => ({ lectures: [] }) };
      if (url.endsWith('/assets/link')) {
        const b = JSON.parse(opts.body);
        linkedKinds.push(b.kind);
        return { ok: true, status: 200, json: async () => ({ asset_id: 'aid_' + b.kind, display_name: b.kind + '.file', kind: b.kind, source_type: 'linked' }) };
      }
      if (url.endsWith('/lectures/ingest')) {
        return { ok: true, status: 202, json: async () => ({ lec_id: 'lec_ux', title: 'CS2312_Lecture01', status: 'running', pipeline: { stage: 'pass_a', windows: { t0: 'complete', t1: 'running' } } }) };
      }
      if (url.endsWith('/lectures/lec_ux/status')) {
        pollStep += 1;
        if (pollStep === 1) {
          return {
            ok: true, status: 200,
            json: async () => ({
              lec_id: 'lec_ux',
              title: 'CS2312_Lecture01',
              status: 'running',
              pipeline: {
                stage: 'pass_c_outline',
                stage_label: '正在编排知识框架大纲（Pass C1）',
                stage_started_at: Math.floor(Date.now() / 1000) - 25,
                windows: { t0: 'complete', t1: 'complete', t2: 'complete', t3: 'complete' },
              },
            }),
          };
        }
        return {
          ok: true, status: 200,
          json: async () => ({
            lec_id: 'lec_ux',
            title: 'CS2312_Lecture01',
            status: 'draft_ready',
            pipeline: {
              stage: 'complete',
              pairing_status: 'matched',
              windows: { t0: 'complete', t1: 'complete', t2: 'complete', t3: 'complete' },
            },
          }),
        };
      }
      if (url.endsWith('/lectures/lec_ux/framework?draft')) {
        return { ok: true, status: 200, json: async () => ({ draft_version: 'd'.repeat(32), nodes: [{ node_id: 'n1', title: 'Node 1', summary: 'S', steps: [{ id: 's1' }], exercises: [{ exercise_id: 'e1' }] }], edges: [] }) };
      }
      throw new Error('Unexpected UX ingest fetch: ' + url);
    },
  };
  uxCtx.globalThis = uxCtx;
  loadScript('web/studyone-course-ingest.js', uxCtx);
  const uxCtrl = uxCtx.StudyOneCourseIngest.createModalController(uxDoc, {});
  await uxCtrl.open({ tracks: [{ track_id: 'cs2312', title: 'CS2312', builtin: false }], trackId: 'cs2312' });
  assert(bodySlot.innerHTML.includes('s1-ingest-options-row'));
  assert(bodySlot.innerHTML.includes('s1-quick-import-card'));

  // Inline slot picker must stay inside pdf slot only and NOT show pairing table
  assert(codeCss.includes('height: 216px;'));
  assert(codeCss.includes('width: min(860px, 94vw);'));
  assert(codeCss.includes('.s1-submodal-overlay'));
  await uxCtrl.browseSlotFolder('pdf', 'D:\\CityU\\CS2312');
  assert(pdfPickerSlot.innerHTML.includes('s1-slot-dir-row'));
  assert(pdfPickerSlot.innerHTML.includes('Topic01.pdf'));
  assert(!pdfPickerSlot.innerHTML.includes('课件配对说明.md'));

  // Secondary track creation modal opens and closes cleanly
  uxCtrl.openNewTrackModal();
  assert.equal(uxCtrl.getState().newTrackOpen, true);
  uxCtrl.closeNewTrackModal();
  assert.equal(uxCtrl.getState().newTrackOpen, false);

  // Standalone Quick Import card shows ONLY detected pairing lectures (NO folder chips / dir nav)
  const browseRes = await uxCtrl.browseQuickImport(null);
  assert.equal(browseRes.quick_lectures.length, 1);
  assert(quickSlot.innerHTML.includes('CS2312_Lecture01'));
  assert(!quickSlot.innerHTML.includes('s1-folder-chip'), 'Quick Import card must not display folder chips');
  assert(!quickSlot.innerHTML.includes('↑ 上一级'), 'Quick Import card must not display folder navigation');
  const batchRes = await uxCtrl.batchLinkQuickLecture(browseRes.quick_lectures[0]);
  assert.deepEqual(linkedKinds, ['pdf', 'transcript', 'video']);
  assert.equal(batchRes.pdf.asset_id, 'aid_pdf');
  assert.equal(uxCtrl.getState().formDraft.title, 'CS2312_Lecture01');

  // Partial poll update during Pass C1 shows live timer + progress bar with NO t0..p0 chips and NO matched text
  const bodyBeforePoll = bodySlot.innerHTML;
  titleInput.value = 'Should Not Be Wiped';
  await uxCtrl.startIngest({ mode: 'transcript_slides', title: 'CS2312_Lecture01', pdf_asset_id: 'aid_pdf', transcript_asset_id: 'aid_transcript', video_asset_id: 'aid_video' });
  await uxCtrl.pollOnce();
  assert.equal(bodySlot.innerHTML, bodyBeforePoll, 'pollOnce must not wipe full modal body DOM');
  assert.equal(titleInput.value, 'Should Not Be Wiped');
  assert(progSlot.innerHTML.includes('id="s1-stage-elapsed"'));
  assert(progSlot.innerHTML.includes('正在编排知识框架大纲'));
  assert(!progSlot.innerHTML.includes('s1-win-chip'), 'Progress block must not render t0..p0 chips');
  assert(!progSlot.innerHTML.includes('配对校验'), 'Progress block must not render pairing matched text');
  assert.equal(draftSlot.innerHTML, '');

  // When completed (draft_ready), shows pure clean Completed card with NO chips and NO details drawer
  await uxCtrl.pollOnce();
  assert(progSlot.innerHTML.includes('s1-ingest-done-card'));
  assert(progSlot.innerHTML.includes('✓ CS2312_Lecture01 已完成'));
  assert(!progSlot.innerHTML.includes('s1-win-chip'));
  assert(!progSlot.innerHTML.includes('<details'));
  assert(draftSlot.innerHTML.includes('知识框架预览'));

  // 4c. Cancelled lecture auto-restores on open; full-asset submit delegates to backend exact match (supporting rename & draft reuse); title-only lookup requires unique match
  const resumeDoc = makeFakeDom();
  let ingestSubmitted = null;
  const resumeCtx = {
    document: resumeDoc,
    URLSearchParams,
    setTimeout: () => 1,
    clearTimeout() {},
    setInterval: () => 2,
    clearInterval() {},
    async fetch(url, opts) {
      if (url.startsWith('/api/workspaces/code/authorized-browse')) {
        return { ok: true, status: 200, json: async () => ({ roots: [], current: null, dirs: [], files: [], quick_lectures: [] }) };
      }
      if (url.endsWith('/assets')) return { ok: true, status: 200, json: async () => ({ assets: [] }) };
      if (url.endsWith('/lectures')) {
        return {
          ok: true, status: 200,
          json: async () => ({
            lectures: [{
              lec_id: 'lec_prev_01',
              title: 'Lec01',
              status: 'cancelled',
              inputs: { mode: 'transcript_slides', pdf_asset_id: 'p1', transcript_asset_id: 't1', video_asset_id: 'v1', page_range: null },
            }],
          }),
        };
      }
      if (url.endsWith('/lectures/lec_prev_01/status')) {
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec_prev_01', title: 'Lec01', status: 'cancelled', pipeline: { stage: 'pass_c_outline', windows: { t0: 'complete' } } }) };
      }
      if (url.endsWith('/lectures/ingest') && opts?.method === 'POST') {
        ingestSubmitted = JSON.parse(opts.body);
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec_prev_01', title: ingestSubmitted.title, status: 'draft_ready', pipeline: { stage: 'complete', windows: { t0: 'complete' } } }) };
      }
      if (url.endsWith('/lectures/lec_prev_01/framework?draft')) {
        return { ok: true, status: 200, json: async () => ({ draft_version: 'd'.repeat(32), nodes: [{ node_id: 'n1', title: 'Reused', summary: 'S', steps: [{ id: 's1' }], exercises: [{ exercise_id: 'e1' }] }], edges: [] }) };
      }
      throw new Error('Unexpected resume fetch: ' + url);
    },
  };
  resumeCtx.globalThis = resumeCtx;
  loadScript('web/studyone-course-ingest.js', resumeCtx);
  const resumeCtrl = resumeCtx.StudyOneCourseIngest.createModalController(resumeDoc, {});
  await resumeCtrl.open({ tracks: [{ track_id: 'cs2312', title: 'CS2312', builtin: false }], trackId: 'cs2312', autoLoadQuick: false });
  assert.equal(resumeCtrl.getState().currentLecId, 'lec_prev_01', 'Cancelled lecture must auto-restore on open');
  assert.equal(resumeCtrl.findUniqueResumableByTitle('lec01').match.lec_id, 'lec_prev_01');
  await resumeCtrl.startIngest({ mode: 'transcript_slides', title: 'CS2312_Lecture01', pdf_asset_id: 'p1', transcript_asset_id: 't1', video_asset_id: 'v1' });
  assert.equal(ingestSubmitted.title, 'CS2312_Lecture01', 'Full-asset submit must send new title to backend exact matcher');
  assert.equal(ingestSubmitted.lec_id, undefined, 'Frontend must not attach guessed lec_id when assets are present');
  assert.equal(resumeCtrl.getState().draftFramework.nodes[0].title, 'Reused', 'Reused draft_ready response must load draft preview immediately');

  // 4d. Multi-task progress stack: submitting Lec02 while Lec01 is running keeps BOTH visible; cancelling disables cancel button
  const multiDoc = makeFakeDom();
  const multiProg = multiDoc.getElementById('s1-ingest-progress-slot');
  const multiCtx = {
    document: multiDoc,
    URLSearchParams,
    setTimeout: () => 1,
    clearTimeout() {},
    setInterval: () => 2,
    clearInterval() {},
    async fetch(url, opts) {
      if (url.endsWith('/assets')) return { ok: true, status: 200, json: async () => ({ assets: [] }) };
      if (url.endsWith('/lectures')) {
        return {
          ok: true, status: 200,
          json: async () => ({
            lectures: [
              { lec_id: 'lec1', title: 'CS2312_Lecture01', status: 'running' },
              { lec_id: 'lec2', title: 'CS2312_Lecture02', status: 'cancelling' },
            ],
          }),
        };
      }
      if (url.endsWith('/lectures/lec1/status')) {
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec1', title: 'CS2312_Lecture01', status: 'running', pipeline: { stage: 'pass_c_exercises', stage_label: '正在生成练习题与解析（节点 2/8）', stage_progress: { done: 1, total: 8 }, windows: { t0: 'complete' } } }) };
      }
      if (url.endsWith('/lectures/lec2/status')) {
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec2', title: 'CS2312_Lecture02', status: 'cancelling', pipeline: {} }) };
      }
      throw new Error('Unexpected multi fetch: ' + url);
    },
  };
  multiCtx.globalThis = multiCtx;
  loadScript('web/studyone-course-ingest.js', multiCtx);
  const multiCtrl = multiCtx.StudyOneCourseIngest.createModalController(multiDoc, {});
  await multiCtrl.open({ tracks: [{ track_id: 'cs2312', title: 'CS2312', builtin: false }], trackId: 'cs2312', autoLoadQuick: false });
  assert.equal(multiCtrl.getState().trackedCount, 2);
  assert(multiProg.innerHTML.includes('CS2312_Lecture01'));
  assert(multiProg.innerHTML.includes('CS2312_Lecture02'));
  assert(multiProg.innerHTML.includes('节点 2/8'));
  assert(multiProg.innerHTML.includes('取消中…'));

  // 4e. Polling while draft_ready must NOT re-render or reset unchecked draft nodes
  const draftPollDoc = makeFakeDom();
  const dpDraftSlot = draftPollDoc.getElementById('s1-draft-preview-slot');
  const dpProgSlot = draftPollDoc.getElementById('s1-ingest-progress-slot');
  let draftFetchCount = 0;
  const dpCtx = {
    document: draftPollDoc,
    URLSearchParams,
    setTimeout: () => 1,
    clearTimeout() {},
    setInterval: () => 2,
    clearInterval() {},
    async fetch(url) {
      if (url.endsWith('/assets')) return { ok: true, status: 200, json: async () => ({ assets: [] }) };
      if (url.endsWith('/lectures')) {
        return {
          ok: true, status: 200,
          json: async () => ({
            lectures: [
              { lec_id: 'lec1', title: 'CS2312_Lecture01', status: 'draft_ready', draft_version: 'v'.repeat(32) },
              { lec_id: 'lec2', title: 'CS2312_Lecture02', status: 'running' },
            ],
          }),
        };
      }
      if (url.endsWith('/lectures/lec1/status')) {
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec1', title: 'CS2312_Lecture01', status: 'draft_ready', draft_version: 'v'.repeat(32), pipeline: { stage: 'complete', windows: { t0: 'complete' } } }) };
      }
      if (url.endsWith('/lectures/lec2/status')) {
        return { ok: true, status: 200, json: async () => ({ lec_id: 'lec2', title: 'CS2312_Lecture02', status: 'running', pipeline: { stage: 'pass_a', windows: { t0: 'running' } } }) };
      }
      if (url.endsWith('/lectures/lec1/framework?draft')) {
        draftFetchCount += 1;
        return {
          ok: true, status: 200,
          json: async () => ({
            draft_version: 'v'.repeat(32),
            nodes: [
              { node_id: 'intro', title: 'Course Intro', summary: 'Admin', steps: [{ id: 's1' }], exercises: [{ exercise_id: 'e1' }] },
              { node_id: 'core', title: 'Java Classes', summary: 'Core', steps: [{ id: 's1' }], exercises: [{ exercise_id: 'e1' }] },
            ],
            edges: [],
          }),
        };
      }
      throw new Error('Unexpected draftPoll fetch: ' + url);
    },
  };
  dpCtx.globalThis = dpCtx;
  loadScript('web/studyone-course-ingest.js', dpCtx);
  const dpCtrl = dpCtx.StudyOneCourseIngest.createModalController(draftPollDoc, {});
  await dpCtrl.open({ tracks: [{ track_id: 'cs2312', title: 'CS2312', builtin: false }], trackId: 'cs2312', autoLoadQuick: false });
  assert.equal(draftFetchCount, 1);
  assert(dpDraftSlot.innerHTML.includes('已选 <span id="s1-draft-selected-count">2</span> / 2 个知识点'));
  const sentinel = dpDraftSlot.innerHTML + '<!-- user-unchecked -->';
  dpDraftSlot.innerHTML = sentinel;
  await dpCtrl.pollOnce();
  await dpCtrl.pollOnce();
  assert.equal(draftFetchCount, 1, 'Repeated polls for unchanged draft_version must not re-fetch draft');
  assert.equal(dpDraftSlot.innerHTML, sentinel, 'Repeated polls must not wipe/reset draft preview checkboxes');
  assert(dpProgSlot.innerHTML.includes('CS2312_Lecture01'));

  // 5. StudyOneCode multi-track switching, exercise_id, reveal-answer, cited_evidence & task track param
  const codeDoc = makeFakeDom();
  codeDoc.readyState = 'loading';
  const codeUrls = [];
  const courseSessionsDb = [];
  let taskPolled = 0;

  const codeCtx = {
    document: codeDoc,
    location: { pathname: '/learn', search: '?track=cs2312' },
    URLSearchParams,
    setTimeout: fn => { fn(); return 1; },
    clearTimeout() {},
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    StudyOnePlayer: playerCtx.StudyOnePlayer,
    StudyOneMediaStage: stageCtx.StudyOneMediaStage,
    async fetch(url, opts) {
      codeUrls.push({ url, body: opts?.body ? JSON.parse(opts.body) : null });
      if (url === '/api/workspaces/code/tracks') {
        return {
          ok: true, status: 200,
          json: async () => ({
            tracks: [
              { track_id: 'studyone-code', title: 'StudyOne 代码框架', builtin: true },
              { track_id: 'cs2312', title: 'CS2312 OOP', builtin: false },
            ],
          }),
        };
      }
      if (url === '/api/workspaces/code/courses?track=cs2312') {
        return {
          ok: true, status: 200,
          json: async () => ({
            courses: {
              'track/cs2312/node1': {
                title: 'Java Day Class',
                node_id: 'node1',
                pdf_asset_id: 'pdf1',
                video_asset_id: 'vid1',
                pairing_status: 'matched',
                pass_b_status: 'deferred_to_m1b',
                video_span: [0, 300],
                steps: [{ id: 'st1', title: 'Shadowing', goal: 'Understand this.year', evidence_ids: ['ev_s1'], video_span: [0, 120] }],
              },
            },
            skill_graph: {
              nodes: [{ id: 'node1', title: 'Java Day Class', course_id: 'track/cs2312/node1', lec_id: 'lec1', published_version: 'p'.repeat(32), status: 'available', steps_total: 1, completed_count: 0, video_span: [0, 300] }],
              edges: [],
              roadmap: { stages: [{ id: 'stage-1', title: 'Stage 1', node_ids: ['node1'] }], focus_nodes: [] },
            },
            release_id: 'r'.repeat(32),
            config_revision: 'rev-c2',
          }),
        };
      }
      if (url.endsWith('/assets')) return { ok: true, status: 200, json: async () => ({ assets: [] }) };
      if (url.includes('/framework?version=')) return { ok: true, status: 200, json: async () => sampleFw };
      if (url.startsWith('/api/workspaces/code/sessions?track=cs2312') && (!opts?.method || opts.method === 'GET')) {
        return { ok: true, status: 200, json: async () => ({ sessions: courseSessionsDb }) };
      }
      if (url === '/api/workspaces/code/sessions?track=cs2312' && opts?.method === 'POST') {
        const created = {
          session_id: 'cs_sess_1',
          track_id: 'cs2312',
          course_id: 'track/cs2312/node1',
          node_id: 'node1',
          lec_id: 'lec1',
          release_id: 'r'.repeat(32),
          published_version: 'p'.repeat(32),
          topic_id: 'main',
          revision: 1,
          turns: [],
          draft: '',
          next_question: 'Explain year = year',
          help_menu: ['Hint 1'],
          current_step_index: 0,
          completed_steps: [],
          steps: [{ id: 'st1', title: 'Shadowing', goal: 'Understand this.year', evidence_ids: ['ev_s1'], video_span: [0, 120] }],
          exercises: [{ exercise_id: 'ex1', step_id: 'st1', kind: 'fill', prompt: 'Fix year = year', options: [], answer_revealed: false }],
          review_dates: [],
        };
        courseSessionsDb.push(created);
        return { ok: true, status: 200, json: async () => created };
      }
      if (url.endsWith('/reveal-answer?track=cs2312')) {
        const updated = {
          ...courseSessionsDb[0],
          revision: 2,
          exercises: [{ ...courseSessionsDb[0].exercises[0], answer_revealed: true, reference_answer: 'this.year = year;', explanation: 'Use this.' }],
        };
        courseSessionsDb[0] = updated;
        return { ok: true, status: 200, json: async () => ({ session: updated, reference_answer: 'this.year = year;' }) };
      }
      if (url.endsWith('/chat?track=cs2312')) {
        const b = JSON.parse(opts.body);
        assert.equal(b.track_id, 'cs2312');
        assert.equal(b.exercise_id, 'ex1');
        return { ok: true, status: 202, json: async () => ({ task_id: 't_cs_1', track_id: 'cs2312' }) };
      }
      if (url.startsWith('/api/tasks/t_cs_1?workspace=code&cursor=')) {
        assert(url.includes('&track=cs2312'), 'course task polling must include track parameter');
        taskPolled += 1;
        const updated = {
          ...courseSessionsDb[0],
          revision: 3,
          turns: [
            { role: 'user', text: 'this.year = year;' },
            { role: 'assistant', text: 'Correct!', cited_evidence: [{ evidence_id: 'ev_s1', kind: 'slide', page: 4, label: '课件第 4 页' }] },
          ],
        };
        courseSessionsDb[0] = updated;
        return { ok: true, status: 200, json: async () => ({ status: 'completed', deltas: ['Correct!'], cursor: 1, result: { session: updated } }) };
      }
      throw new Error('Unexpected code fetch: ' + url);
    },
  };
  codeCtx.globalThis = codeCtx;
  loadScript('web/studyone-code.js', codeCtx);

  const codeCtrl = codeCtx.StudyOneCode.createController(codeDoc);
  await codeCtrl.init();
  assert.equal(codeCtrl.state.currentTrack, 'cs2312');
  assert.equal(codeCtrl.state.layoutMode, 'video');
  assert.equal(codeDoc.getElementById('s1-media-stage').hidden, false);
  assert.equal(codeDoc.getElementById('s1-source-stage').hidden, true);
  assert(codeDoc.getElementById('s1-export-md').href.includes('?track=cs2312'), 'got href=' + codeDoc.getElementById('s1-export-md').href + ' course=' + codeCtrl.state.currentCourse + ' sess=' + (codeCtrl.state.activeSession && codeCtrl.state.activeSession.session_id));

  await codeCtrl.revealAnswer('ex1');
  assert.equal(codeCtrl.state.activeSession.exercises[0].answer_revealed, true);

  codeCtrl.selectExercise(codeCtrl.state.activeSession.exercises[0]);
  await codeCtrl.submitAnswer('this.year = year;');
  assert.equal(taskPolled, 1);
  assert(codeDoc.getElementById('s1-turns').innerHTML.includes('课件第 4 页'));

  // Toggle back to concise code/tutor layout and return
  codeCtrl.setLayoutMode('code');
  assert.equal(codeCtrl.state.layoutMode, 'code');
  assert.equal(codeDoc.getElementById('s1-media-stage').hidden, true);
  assert.equal(codeDoc.getElementById('s1-slides-panel').hidden, true);

  // Collapsible sidebar toggle works cleanly
  codeCtrl.setSidebarCollapsed(true);
  assert.equal(codeCtrl.state.sidebarCollapsed, true);
  assert(codeDoc.getElementById('s1-code-root').classList.contains('is-sidebar-collapsed'));
  codeCtrl.setSidebarCollapsed(false);
  assert.equal(codeCtrl.state.sidebarCollapsed, false);

  // 5b. StudyOneSkillTree hides 24-char hex node IDs and spreads single-stage course DAG horizontally
  const stCtx = {};
  stCtx.globalThis = stCtx;
  loadScript('web/studyone-skill-tree.js', stCtx);
  assert.equal(stCtx.StudyOneSkillTree.isHashNodeId('5848085dc8532d04737a598d'), true);
  assert.equal(stCtx.StudyOneSkillTree.isHashNodeId('D1'), false);
  const dagLayout = stCtx.StudyOneSkillTree.computeLayout({
    nodes: [
      { id: '5848085dc8532d04737a598d', title: 'Java 平台' },
      { id: '5f3c7cdcf91ddf23e5f7e2da', title: 'Welcome 编译' },
      { id: 'f41f06d4b7f2bb83118f3307', title: '循环方法' },
    ],
    edges: [
      { from: '5848085dc8532d04737a598d', to: '5f3c7cdcf91ddf23e5f7e2da' },
      { from: '5f3c7cdcf91ddf23e5f7e2da', to: 'f41f06d4b7f2bb83118f3307' },
    ],
    roadmap: { stages: [{ id: 'stage-1', title: 'Stage 1', node_ids: ['5848085dc8532d04737a598d', '5f3c7cdcf91ddf23e5f7e2da', 'f41f06d4b7f2bb83118f3307'] }] },
  });
  assert.equal(dagLayout.columns.length, 3, 'Single-stage course DAG must spread horizontally by topological depth');
  assert(dagLayout.positions.get('5f3c7cdcf91ddf23e5f7e2da').x > dagLayout.positions.get('5848085dc8532d04737a598d').x);
  assert(dagLayout.columns[0].title.startsWith('阶段 1 · '), 'Course DAG column title should use Stage N + topic style');
  assert(dagLayout.columns[1].title.startsWith('阶段 2 · '));

  // Verify fixed source tab order on click (clicking second ref must NOT reorder it to front)
  const ordDoc = makeFakeDom();
  ordDoc.readyState = 'loading';
  const ordCtx = {
    document: ordDoc,
    location: { pathname: '/code', search: '' },
    URLSearchParams,
    setTimeout: () => 1,
    clearTimeout() {},
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    async fetch(url) {
      if (url === '/api/workspaces/code/tracks') return { ok: true, status: 200, json: async () => ({ tracks: [{ track_id: 'studyone-code', title: 'StudyOne', builtin: true }] }) };
      if (url === '/api/workspaces/code/courses') {
        return {
          ok: true, status: 200,
          json: async () => ({
            courses: {
              'D1/main': {
                title: 'D1', sources: ['a.py:1-5', 'b.py:1-5', 'c.py:1-5'],
                steps: [{ id: 's1', title: 'Step 1', goal: 'G', refs: ['a.py:1-5', 'b.py:1-5', 'c.py:1-5'] }],
              },
            },
            skill_graph: { nodes: [], edges: [], roadmap: { stages: [], focus_nodes: [] } },
          }),
        };
      }
      if (url.startsWith('/api/workspaces/code/sessions')) {
        return { ok: true, status: 200, json: async () => ({ sessions: [{ session_id: 's1', course_id: 'D1/main', topic_id: 'main', revision: 1, turns: [], steps: [{ id: 's1', title: 'Step 1', goal: 'G', refs: ['a.py:1-5', 'b.py:1-5', 'c.py:1-5'] }], current_step_index: 0, completed_steps: [] }] }) };
      }
      if (url.startsWith('/api/workspaces/code/source')) {
        return { ok: true, status: 200, json: async () => ({ ref: 'b.py:1-5', content_sha: 'abc', lines: ['1: x'] }) };
      }
      throw new Error('Unexpected ord fetch: ' + url);
    },
  };
  ordCtx.globalThis = ordCtx;
  loadScript('web/studyone-code.js', ordCtx);
  const ordCtrl = ordCtx.StudyOneCode.createController(ordDoc);
  await ordCtrl.init();
  await ordCtrl.focusSourceRef('b.py:1-5');
  const tabsHtml = ordDoc.getElementById('s1-source-tabs').innerHTML;
  assert(tabsHtml.indexOf('a.py:1-5') < tabsHtml.indexOf('b.py:1-5') && tabsHtml.indexOf('b.py:1-5') < tabsHtml.indexOf('c.py:1-5'),
    'Clicking b.py must keep original tab order a -> b -> c');

  // 6. StudyOneSettings buildPatch for authorized_course_roots
  const setCtx = {};
  setCtx.globalThis = setCtx;
  loadScript('web/settings-center.js', setCtx);
  const unchanged = setCtx.StudyOneSettings.buildPatch(
    { provider: 'api', authorized_course_roots: ['D:\\CityU'] },
    { provider: 'api', authorized_course_roots: ['D:\\CityU'] },
  );
  assert.deepEqual(JSON.parse(JSON.stringify(unchanged)), {});
  const changed = setCtx.StudyOneSettings.buildPatch(
    { provider: 'api', authorized_course_roots: ['D:\\CityU', 'D:\\Courses'] },
    { provider: 'api', authorized_course_roots: ['D:\\CityU'] },
  );
  assert.deepEqual(JSON.parse(JSON.stringify(changed)), { authorized_course_roots: ['D:\\CityU', 'D:\\Courses'] });

  console.log('PASS StudyOne Phase 2A-M2 (Player, Auto-Pause, Multimodal Stage, Course Ingest, Multi-Track Code UI, Authorized Roots)');
})().catch(err => {
  console.error(err);
  process.exitCode = 1;
});
