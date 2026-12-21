/* StudyOne Code & Framework Learning Workspace (D1-style Tutor + Skill Tree + Roadmap) */
(function (global) {
  'use strict';

  function escapeHtml(text) {
    return global.StudyOneShell
      ? global.StudyOneShell.escapeHtml(text)
      : String(text ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  function storageGet(key) {
    try { return global.localStorage?.getItem(key) ?? null; }
    catch { return null; }
  }

  function storageSet(key, val) {
    try {
      if (val == null || val === '') global.localStorage?.removeItem(key);
      else global.localStorage?.setItem(key, val);
    } catch { /* ignore */ }
  }

  function draftStorageKey(sessionId) {
    return `studyone:code:draft:${sessionId}`;
  }

  function legacyBrowserHistory(courseId) {
    try {
      const raw = storageGet('studyprism:' + courseId);
      if (!raw) return null;
      const arr = JSON.parse(raw);
      return Array.isArray(arr) && arr.length >= 2 && arr.length % 2 === 0 ? arr : null;
    } catch {
      return null;
    }
  }

  function formatInlineMarkdown(raw) {
    let s = escapeHtml(raw);
    const codeTokens = [];
    s = s.replace(/`([^`]+)`/g, (_, inner) => {
      const idx = codeTokens.length;
      const refMatch = inner.match(/^([A-Za-z0-9_./-]+\.(?:py|js|html|yml|json)|Dockerfile):(\d+)(?:[–-](\d+))?$/);
      if (refMatch) {
        const normalized = `${refMatch[1]}:${refMatch[2]}-${refMatch[3] || refMatch[2]}`;
        codeTokens.push(`<button type="button" class="s1-md-ref-btn" data-jump-ref="${normalized}">📄 ${inner}</button>`);
      } else {
        codeTokens.push(`<code>${inner}</code>`);
      }
      return `\u0000CODE${idx}\u0000`;
    });
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    s = s.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeTokens[Number(idx)] || '');
    return s;
  }

  function extractRefsFromMarkdown(markdown) {
    const src = String(markdown ?? '');
    if (!src) return [];
    const seen = new Set();
    const out = [];
    const re = /`([A-Za-z0-9_./-]+\.(?:py|js|html|yml|json)|Dockerfile):(\d+)(?:[–-](\d+))?`/g;
    let m;
    while ((m = re.exec(src)) !== null) {
      const normalized = `${m[1]}:${m[2]}-${m[3] || m[2]}`;
      if (!seen.has(normalized)) {
        seen.add(normalized);
        out.push(normalized);
      }
    }
    return out;
  }

  function renderTutorMarkdown(markdown) {
    const src = String(markdown ?? '').replace(/\r\n/g, '\n');
    if (!src.trim()) return '';
    const lines = src.split('\n');
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^```([A-Za-z0-9_-]*)\s*$/);
      if (fence) {
        const lang = fence[1] || 'text';
        const buf = [];
        i++;
        while (i < lines.length && !lines[i].startsWith('```')) {
          buf.push(lines[i]);
          i++;
        }
        i++; // skip closing fence
        out.push(`<div class="s1-md-codewrap"><div class="s1-md-codelang">${escapeHtml(lang)}</div><pre><code>${escapeHtml(buf.join('\n'))}</code></pre></div>`);
        continue;
      }

      if (!line.trim()) {
        i++;
        continue;
      }

      if (/^---+$/.test(line.trim())) {
        out.push('<hr class="s1-divider">');
        i++;
        continue;
      }

      const hMatch = line.match(/^(#{1,3})\s+(.+)$/);
      if (hMatch) {
        const level = hMatch[1].length;
        out.push(`<h${level}>${formatInlineMarkdown(hMatch[2])}</h${level}>`);
        i++;
        continue;
      }

      // Markdown table
      if (line.trim().startsWith('|') && i + 1 < lines.length && /^\s*\|[\s:| -]+\|\s*$/.test(lines[i + 1])) {
        const headerCells = line.trim().slice(1, -1).split('|').map(c => c.trim());
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          rows.push(lines[i].trim().slice(1, -1).split('|').map(c => c.trim()));
          i++;
        }
        out.push(
          `<table><thead><tr>${headerCells.map(c => `<th>${formatInlineMarkdown(c)}</th>`).join('')}</tr></thead>` +
          `<tbody>${rows.map(r => `<tr>${r.map(c => `<td>${formatInlineMarkdown(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`
        );
        continue;
      }

      // Blockquote
      if (line.trim().startsWith('>')) {
        const qLines = [];
        while (i < lines.length && lines[i].trim().startsWith('>')) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ''));
          i++;
        }
        out.push(`<blockquote>${qLines.map(formatInlineMarkdown).join('<br>')}</blockquote>`);
        continue;
      }

      // Unordered list
      if (/^\s*[-*]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*[-*]\s+/, ''));
          i++;
        }
        out.push(`<ul>${items.map(it => `<li>${formatInlineMarkdown(it)}</li>`).join('')}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*\d+\.\s+/, ''));
          i++;
        }
        out.push(`<ol>${items.map(it => `<li>${formatInlineMarkdown(it)}</li>`).join('')}</ol>`);
        continue;
      }

      // Paragraph
      const pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !lines[i].startsWith('```') &&
        !/^(#{1,3})\s+/.test(lines[i]) &&
        !/^---+$/.test(lines[i].trim()) &&
        !lines[i].trim().startsWith('>') &&
        !/^\s*[-*]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i]) &&
        !(lines[i].trim().startsWith('|') && i + 1 < lines.length && /^\s*\|[\s:| -]+\|\s*$/.test(lines[i + 1]))
      ) {
        pLines.push(lines[i]);
        i++;
      }
      out.push(`<p>${pLines.map(formatInlineMarkdown).join('<br>')}</p>`);
    }
    return out.join('');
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

  function createController(doc = global.document) {
    const state = {
      currentTrack: 'studyone-code',
      tracks: [{ track_id: 'studyone-code', title: 'StudyOne 代码框架', builtin: true }],
      trackAssets: new Map(),
      frameworkCache: new Map(),
      layoutMode: 'code',
      activeExerciseId: null,
      courses: {},
      learning: {},
      skillGraph: null,
      configRevision: '',
      currentCourse: '',
      sessions: [],
      activeSession: null,
      selectedHelp: null,
      highlightedRef: '',
      sourceCache: new Map(),
      activeTaskId: null,
      inFlight: false,
      draftTimer: null,
    };

    const $ = id => doc.getElementById(id);
    const skillModal = global.StudyOneSkillTree?.createModalController?.(doc) || null;
    const mediaStage = global.StudyOneMediaStage?.createStageController?.(doc, {
      onJumpStep: (idx, autoPlay) => {
        void jumpToStepIndex(idx, autoPlay);
      },
      onSelectExercise: (ex, optText) => {
        selectExercise(ex, optText);
      },
      onRevealAnswer: exId => {
        void revealAnswer(exId);
      },
      onToggleLayout: () => {
        setLayoutMode(state.layoutMode === 'video' ? 'code' : 'video');
      },
      onScrollToTutor: () => {
        $('s1-panel-tutor')?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
      },
    }) || null;
    const ingestModal = global.StudyOneCourseIngest?.createModalController?.(doc, {
      onTracksChanged: nextTracks => {
        state.tracks = Array.isArray(nextTracks) ? nextTracks : state.tracks;
        renderTrackSelect();
      },
      onPublished: async (tid) => {
        await loadTracks();
        await switchTrack(tid);
      },
    }) || null;

    function isCourseTrack() {
      return Boolean(state.currentTrack && state.currentTrack !== 'studyone-code');
    }

    function trackQs(params = {}) {
      const qs = new URLSearchParams();
      if (isCourseTrack()) qs.set('track', state.currentTrack);
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      }
      const str = qs.toString();
      return str ? '?' + str : '';
    }

    function setStatus(id, text, cls = 's1-muted') {
      const el = $(id);
      if (!el) return;
      el.className = cls;
      el.textContent = text || '';
    }

    function renderLearningDocs() {
      const mapping = [
        ['s1-doc-path', 'LEARNING_PATH.md'],
        ['s1-doc-tree', 'TECH_TREE.md'],
        ['s1-doc-matrix', 'SKILL_MATRIX.md'],
      ];
      for (const [id, key] of mapping) {
        const el = $(id);
        if (el) el.textContent = state.learning[key] || '未找到对应学习文档';
      }
    }

    function renderSkillSidebar() {
      const host = $('s1-skill-tree-sidebar');
      if (!host || !state.skillGraph || !global.StudyOneSkillTree?.renderSidebarTree) return;
      global.StudyOneSkillTree.renderSidebarTree(host, state.skillGraph, {
        currentCourse: state.currentCourse,
        onOpenNode: nodeId => void openNodeById(nodeId),
        onOpenModal: tab => openSkillModal(tab),
      });
    }

    function currentTrackTitle() {
      const found = state.tracks.find(t => t.track_id === state.currentTrack);
      return found?.title || state.currentTrack || '';
    }

    function openSkillModal(tab = 'tree') {
      if (!skillModal || !state.skillGraph) return;
      const currentNodeId = state.activeSession?.node_id
        || state.courses[state.currentCourse]?.node_id
        || (state.skillGraph?.nodes?.[0]?.id)
        || 'D1';
      skillModal.open(state.skillGraph, {
        tab,
        selectedNodeId: currentNodeId,
        trackTitle: currentTrackTitle(),
        onOpenNode: nodeId => void openNodeById(nodeId),
        onSaveRoadmap: isCourseTrack() ? undefined : async payload => {
          const updatedGraph = await apiJson('/api/workspaces/code/roadmap', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          await refreshCoursesMeta();
          state.skillGraph = updatedGraph;
          populateCourseSelect();
          renderSkillSidebar();
          return updatedGraph;
        },
      });
    }

    async function loadTracks() {
      try {
        const res = await apiJson('/api/workspaces/code/tracks');
        if (Array.isArray(res?.tracks) && res.tracks.length) {
          state.tracks = res.tracks;
        }
      } catch {
        // Backward-compatible fallback for older servers or isolated unit mocks
        if (!state.tracks.length) {
          state.tracks = [{ track_id: 'studyone-code', title: 'StudyOne 代码框架', builtin: true }];
        }
      }
      renderTrackSelect();
      return state.tracks;
    }

    function renderTrackSelect() {
      const sel = $('s1-track-select');
      if (!sel) return;
      sel.innerHTML = state.tracks.map(t =>
        `<option value="${escapeHtml(t.track_id)}">${escapeHtml(t.title || t.track_id)}</option>`
      ).join('');
      sel.value = state.currentTrack;
    }

    function renderCourseRoadmap() {
      const host = $('s1-course-roadmap');
      if (!host) return;
      if (!isCourseTrack()) {
        host.hidden = true;
        host.innerHTML = '';
        return;
      }
      const nodes = Array.isArray(state.skillGraph?.nodes) ? state.skillGraph.nodes : [];
      if (!nodes.length) {
        host.hidden = false;
        host.innerHTML = '<div class="s1-roadmap-empty"><p class="s1-muted" style="margin:0 0 8px">本课程空间尚未发布讲次。</p><button type="button" class="s1-btn s1-btn-sm s1-btn-primary" id="s1-empty-ingest-btn">导入第一讲</button></div>';
        host.querySelector?.('#s1-empty-ingest-btn')?.addEventListener?.('click', () => void openIngestModal());
        return;
      }
      host.hidden = false;
      const fmtClock = sec => global.StudyOnePlayer?.formatClock
        ? global.StudyOnePlayer.formatClock(sec)
        : `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, '0')}`;
      host.innerHTML = `
        <div class="s1-roadmap-head">
          <strong>课程总路线 (${nodes.length} 节点)</strong>
        </div>
        <div class="s1-roadmap-list">
          ${nodes.map((n, idx) => {
            const cur = n.course_id === state.currentCourse;
            const icon = n.status === 'mastered' ? '✅' : (n.status === 'active' ? '●' : '○');
            const span = Array.isArray(n.video_span) && n.video_span.length === 2
              ? `${fmtClock(n.video_span[0])}–${fmtClock(n.video_span[1])}`
              : '';
            return `<button type="button" class="s1-roadmap-item${cur ? ' is-current' : ''}${n.status === 'mastered' ? ' is-mastered' : ''}" data-rm-node="${escapeHtml(n.id)}">
              <span class="s1-rm-icon">${icon}</span>
              <span class="s1-rm-main">
                <span class="s1-rm-title">${idx + 1}. ${escapeHtml(n.title)}</span>
                ${span ? `<small class="s1-rm-span">${escapeHtml(span)}</small>` : ''}
              </span>
              <small class="s1-rm-prog">${n.completed_count || 0}/${n.steps_total || 0}</small>
            </button>`;
          }).join('')}
        </div>
      `;
      host.querySelectorAll?.('[data-rm-node]').forEach(btn => {
        btn.addEventListener('click', () => void openNodeById(btn.dataset.rmNode));
      });
    }

    function setSidebarCollapsed(collapsed) {
      state.sidebarCollapsed = Boolean(collapsed);
      storageSet('studyone:code:sidebarCollapsed', state.sidebarCollapsed ? '1' : '');
      const root = $('s1-code-root');
      if (root?.classList?.toggle) root.classList.toggle('is-sidebar-collapsed', state.sidebarCollapsed);
      const btn = $('s1-sidebar-toggle-btn');
      if (btn) {
        btn.textContent = state.sidebarCollapsed ? '›' : '‹';
        btn.setAttribute?.('aria-expanded', String(!state.sidebarCollapsed));
      }
    }

    function clearSourceStageDom() {
      const tabsEl = $('s1-source-tabs');
      const listEl = $('s1-source-list');
      const extraDetails = $('s1-extra-sources-details');
      const extraList = $('s1-extra-sources-list');
      if (tabsEl) tabsEl.innerHTML = '';
      if (listEl) listEl.innerHTML = '';
      if (extraList) extraList.innerHTML = '';
      if (extraDetails) extraDetails.hidden = true;
    }

    function setLayoutMode(mode) {
      const next = mode === 'video' && isCourseTrack() ? 'video' : 'code';
      state.layoutMode = next;
      const root = $('s1-code-root');
      if (root?.classList?.toggle) root.classList.toggle('is-video-layout', next === 'video');
      if (doc.body?.classList?.toggle) doc.body.classList.toggle('s1-layout-video', next === 'video');
      const srcStage = $('s1-source-stage');
      const mediaEl = $('s1-media-stage');
      const slidesPanel = $('s1-slides-panel');
      const midDrawers = $('s1-mid-drawers');
      const courseSelectWrap = $('s1-course-select-wrap');
      const toggleBtn = $('s1-layout-toggle-btn');
      const scrollTopBtn = $('s1-scroll-top-btn');
      const courseMode = isCourseTrack();
      const isVideo = courseMode && next === 'video';
      if (srcStage) srcStage.hidden = courseMode;
      if (courseMode) clearSourceStageDom();
      if (mediaEl) mediaEl.hidden = !isVideo;
      if (slidesPanel) slidesPanel.hidden = !isVideo;
      if (midDrawers) midDrawers.hidden = courseMode;
      if (courseSelectWrap) courseSelectWrap.hidden = courseMode;
      if (scrollTopBtn) scrollTopBtn.hidden = !isVideo;
      if (toggleBtn) {
        toggleBtn.hidden = !courseMode;
        toggleBtn.textContent = next === 'video' ? '精简讲练' : '视频课件布局';
      }
      if (isVideo) {
        void syncMediaStage();
      } else {
        mediaStage?.destroy?.();
      }
    }

    async function openIngestModal() {
      if (!ingestModal) return;
      await loadTracks();
      await ingestModal.open({ tracks: state.tracks, trackId: state.currentTrack });
    }

    async function loadTrackAssetsMeta(tid) {
      if (!tid || tid === 'studyone-code') return [];
      try {
        const res = await apiJson(`/api/workspaces/code/tracks/${encodeURIComponent(tid)}/assets`);
        const list = Array.isArray(res?.assets) ? res.assets : [];
        state.trackAssets.set(tid, list);
        return list;
      } catch {
        return [];
      }
    }

    async function loadLectureFramework(tid, lecId, publishedVersion) {
      if (!tid || !lecId || !publishedVersion) return null;
      const key = `${tid}|${lecId}|${publishedVersion}`;
      if (state.frameworkCache.has(key)) return state.frameworkCache.get(key);
      try {
        const qs = new URLSearchParams({ version: publishedVersion });
        const fw = await apiJson(`/api/workspaces/code/tracks/${encodeURIComponent(tid)}/lectures/${encodeURIComponent(lecId)}/framework?${qs.toString()}`);
        state.frameworkCache.set(key, fw);
        return fw;
      } catch {
        return null;
      }
    }

    async function syncMediaStage() {
      const container = $('s1-media-stage');
      if (!container || !mediaStage) return;
      if (!isCourseTrack() || state.layoutMode !== 'video') {
        mediaStage.destroy();
        return;
      }
      const course = state.courses[state.currentCourse];
      const session = state.activeSession;
      if (!course || !session) {
        mediaStage.destroy();
        return;
      }
      const lecId = session.lec_id || (state.skillGraph?.nodes || []).find(n => n.course_id === state.currentCourse)?.lec_id || '';
      const pubVer = session.published_version || (state.skillGraph?.nodes || []).find(n => n.course_id === state.currentCourse)?.published_version || '';
      const [fw, assets] = await Promise.all([
        loadLectureFramework(state.currentTrack, lecId, pubVer),
        state.trackAssets.has(state.currentTrack)
          ? Promise.resolve(state.trackAssets.get(state.currentTrack))
          : loadTrackAssetsMeta(state.currentTrack),
      ]);
      const videoAsset = course.video_asset_id
        ? (assets || []).find(a => a.asset_id === course.video_asset_id) || null
        : null;
      mediaStage.render(container, {
        trackId: state.currentTrack,
        course,
        session,
        framework: fw,
        videoAsset,
        slidesHost: $('s1-slides-panel'),
        activeExerciseId: state.activeExerciseId,
      });
    }

    function renderActiveExerciseBar() {
      const bar = $('s1-active-exercise-bar');
      if (!bar) return;
      if (!isCourseTrack() || !state.activeExerciseId) {
        bar.hidden = true;
        bar.innerHTML = '';
        return;
      }
      const ex = (state.activeSession?.exercises || []).find(e => e.exercise_id === state.activeExerciseId);
      if (!ex) {
        bar.hidden = true;
        bar.innerHTML = '';
        return;
      }
      bar.hidden = false;
      bar.innerHTML = `<span>正在提交练习：<strong>${escapeHtml(ex.prompt.slice(0, 48))}${ex.prompt.length > 48 ? '…' : ''}</strong></span>
        <button type="button" class="s1-btn s1-btn-sm" id="s1-clear-exercise-btn">取消绑定</button>`;
      bar.querySelector?.('#s1-clear-exercise-btn')?.addEventListener?.('click', () => {
        state.activeExerciseId = null;
        renderActiveExerciseBar();
        void syncMediaStage();
      });
    }

    function selectExercise(ex, optionText) {
      if (!ex?.exercise_id) return;
      state.activeExerciseId = ex.exercise_id;
      const input = $('s1-answer');
      if (state.layoutMode === 'video') {
        $('s1-panel-tutor')?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
      }
      if (input && optionText) {
        input.value = `${optionText}\n理由：`;
        input.focus?.();
      } else if (input) {
        input.focus?.();
      }
      renderActiveExerciseBar();
      void syncMediaStage();
    }

    async function revealAnswer(exerciseId) {
      const session = state.activeSession;
      if (!session || !isCourseTrack() || !exerciseId) return null;
      try {
        const res = await apiJson(`/api/workspaces/code/sessions/${encodeURIComponent(session.session_id)}/reveal-answer${trackQs()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ exercise_id: exerciseId, revision: session.revision }),
        });
        if (res?.session) replaceSession(res.session);
        setStatus('s1-chat-stat', '已展开参考解析（本步已记为使用帮助）。', 's1-muted');
        return res;
      } catch (err) {
        setStatus('s1-chat-stat', '展开解析失败：' + (err.message || err), 's1-status-bad');
        return null;
      }
    }

    async function jumpToStepIndex(nextIdx, autoPlay = false) {
      const session = state.activeSession;
      if (!session || !Array.isArray(session.steps) || nextIdx < 0 || nextIdx >= session.steps.length) return null;
      if (nextIdx === Number(session.current_step_index || 0)) {
        if (autoPlay && Array.isArray(session.steps[nextIdx]?.video_span)) {
          mediaStage?.seekTo?.(session.steps[nextIdx].video_span[0]);
        }
        return session;
      }
      try {
        const updated = await apiJson(`/api/workspaces/code/sessions${trackQs()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: session.session_id,
            revision: session.revision,
            current_step_index: nextIdx,
            ...(isCourseTrack() ? { track_id: state.currentTrack } : {}),
          }),
        });
        state.activeExerciseId = null;
        replaceSession(updated);
        if (autoPlay && Array.isArray(updated.steps?.[nextIdx]?.video_span)) {
          mediaStage?.seekTo?.(updated.steps[nextIdx].video_span[0]);
        }
        return updated;
      } catch (err) {
        setStatus('s1-chat-stat', '切换步骤失败：' + (err.message || err), 's1-status-bad');
        return null;
      }
    }

    async function switchTrack(trackId, preferredCourseId = null, preferredSessionId = null) {
      const next = String(trackId || 'studyone-code').trim() || 'studyone-code';
      state.currentTrack = next;
      state.activeExerciseId = null;
      state.highlightedRef = '';
      state.activeSession = null;
      state.sessions = [];
      renderTrackSelect();
      await refreshCoursesMeta();
      populateCourseSelect();
      renderCourseRoadmap();
      renderSkillSidebar();
      setLayoutMode(isCourseTrack() ? 'video' : 'code');
      const ids = Object.keys(state.courses);
      const targetCourse = (preferredCourseId && state.courses[preferredCourseId])
        ? preferredCourseId
        : (next === 'studyone-code' && state.courses['D1/main'] ? 'D1/main' : ids[0]);
      if (targetCourse) {
        const sel = $('s1-course-select');
        if (sel) sel.value = targetCourse;
        await loadCourseSessions(targetCourse, preferredSessionId);
      } else {
        state.currentCourse = '';
        renderCourseHeader();
        mediaStage?.destroy?.();
        setStatus('s1-code-status', isCourseTrack() ? '该课程空间尚未发布讲次，请点击「+ 导入课程」。' : '未在 docs/tutor/modules/ 发现课程模块。');
      }
    }

    async function openNodeById(nodeId) {
      const node = (state.skillGraph?.nodes || []).find(n => n.id === nodeId);
      const cid = node?.course_id || (nodeId === 'D1' ? 'D1/main' : `node/${nodeId}`);
      if (!state.courses[cid]) {
        await refreshCoursesMeta();
        populateCourseSelect();
      }
      if (!state.courses[cid]) {
        setStatus('s1-code-status', `未找到节点 ${nodeId} 对应的课程`, 's1-status-bad');
        return;
      }
      const sel = $('s1-course-select');
      if (sel) sel.value = cid;
      await loadCourseSessions(cid);
    }

    function populateCourseSelect() {
      const courseSelect = $('s1-course-select');
      if (!courseSelect) return;
      const ids = Object.keys(state.courses);
      courseSelect.innerHTML = ids.map(id =>
        `<option value="${escapeHtml(id)}">${escapeHtml(state.courses[id].title || id)}</option>`).join('');
      if (state.currentCourse && state.courses[state.currentCourse]) {
        courseSelect.value = state.currentCourse;
      }
    }

    function renderOutlineAndStepper() {
      const session = state.activeSession;
      const course = state.courses[state.currentCourse];
      const steps = session?.steps || course?.steps || [];
      const curIdx = Number(session?.current_step_index ?? course?.default_step_index ?? 0);
      const doneSet = new Set(session?.completed_steps || []);

      const badge = $('s1-step-badge');
      if (badge) badge.textContent = `${doneSet.size}/${steps.length} 步`;

      // Pending exploration outline card
      const outlineCard = $('s1-outline-card');
      const outlineList = $('s1-outline-list');
      if (outlineCard) {
        const pending = session?.outline_status === 'pending';
        outlineCard.hidden = !pending;
        if (pending && outlineList) {
          outlineList.innerHTML = steps.map(s =>
            `<li><strong>${escapeHtml(s.title)}</strong> — <span class="s1-muted">${escapeHtml(s.goal || '')}</span></li>`
          ).join('');
        }
      }

      // Ordered Stepper
      const stepper = $('s1-stepper');
      if (!stepper) return;
      if (!steps.length) {
        stepper.innerHTML = '<li class="s1-muted">该课程暂无分步链路</li>';
        return;
      }
      let prevPhase = '';
      stepper.innerHTML = steps.map((step, idx) => {
        const isDone = doneSet.has(step.id);
        const isCur = idx === curIdx;
        const cls = isCur ? 'is-current' : (isDone ? 'is-done' : 'is-todo');
        const icon = isDone ? '✅' : (isCur ? '▶' : '○');
        const boundary = (prevPhase === 'frontend' && (step.phase === 'boundary' || step.phase === 'backend'))
          ? '<li class="s1-step-boundary">════ 前后端分界线 ════</li>'
          : '';
        prevPhase = step.phase || '';
        const primaryRef = (step.refs || [])[0] || '';
        return `${boundary}<li>
          <button type="button" class="s1-step-row ${cls}" data-step-idx="${idx}" data-step-ref="${escapeHtml(primaryRef)}" title="${escapeHtml(step.goal || '')}">
            <span class="s1-step-icon">${icon}</span>
            <span>${idx + 1}. ${escapeHtml(step.title)}${isCur ? ' <small class="s1-muted">← 当前</small>' : ''}</span>
          </button>
        </li>`;
      }).join('');

      stepper.querySelectorAll?.('[data-step-ref]').forEach(btn => {
        btn.addEventListener('click', () => {
          const ref = btn.dataset.stepRef;
          if (ref) void focusSourceRef(ref);
        });
      });
    }

    function renderCourseHeader() {
      const course = state.courses[state.currentCourse];
      const fields = course?.fields || {};
      const session = state.activeSession;
      const steps = session?.steps || course?.steps || [];
      const curIdx = Number(session?.current_step_index ?? course?.default_step_index ?? 0);
      const curStep = steps[curIdx] || null;
      const pending = session?.outline_status === 'pending';

      if ($('s1-code-title')) $('s1-code-title').textContent = course?.title || '请选择学习模块';
      if ($('s1-code-state')) {
        $('s1-code-state').textContent = pending
          ? '待确认提纲 · '
          : (curStep ? `第 ${curIdx + 1} 步 · ${curStep.title}：` : (fields['课程状态'] ? `${fields['课程状态']} · ` : ''));
      }
      if ($('s1-code-goal')) {
        $('s1-code-goal').textContent = curStep?.goal || fields['本课目标'] || '';
      }

      const nextQ = session?.next_question || fields['待回答的问题或待交任务'] || fields['下一步'] || '';
      if ($('s1-code-question')) $('s1-code-question').textContent = nextQ;
      const qRow = $('s1-code-question-row');
      if (qRow) {
        const hasTurns = Array.isArray(session?.turns) && session.turns.length > 0;
        qRow.hidden = hasTurns || !nextQ;
      }

      const exportLink = $('s1-export-md');
      if (exportLink) {
        if (session?.session_id) {
          exportLink.href = `/api/workspaces/code/sessions/${encodeURIComponent(session.session_id)}/export-markdown${trackQs()}`;
          exportLink.removeAttribute('aria-disabled');
        } else {
          exportLink.href = '#';
          exportLink.setAttribute('aria-disabled', 'true');
        }
      }

      const reviewEl = $('s1-review-dates');
      if (reviewEl) {
        const dates = Array.isArray(session?.review_dates) && session.review_dates.length ? session.review_dates : [];
        reviewEl.hidden = dates.length === 0;
        reviewEl.textContent = dates.length ? ('复测：' + dates.join(' · ')) : '';
      }

      const stepperTitle = $('s1-stepper-title');
      if (stepperTitle) {
        const doneCount = (session?.completed_steps || []).length;
        stepperTitle.textContent = `本课步骤 (${doneCount}/${steps.length})`;
      }

      const ckBtn = $('s1-start-checkpoint-btn');
      const llmBtn = $('s1-start-llm-btn');
      if (ckBtn) ckBtn.disabled = pending || state.inFlight;
      if (llmBtn) llmBtn.disabled = pending || state.inFlight;

      renderOutlineAndStepper();
      renderSkillSidebar();
    }

    function getTurnSourceRefs() {
      const course = state.courses[state.currentCourse];
      const session = state.activeSession;
      const allSources = Array.isArray(course?.sources) ? course.sources : [];
      const steps = session?.steps || course?.steps || [];
      const curIdx = Number(session?.current_step_index ?? course?.default_step_index ?? 0);
      const curStep = steps[curIdx] || null;

      const active = [];
      const seen = new Set();
      const pushRef = ref => {
        const clean = String(ref || '').trim();
        if (!clean || seen.has(clean)) return;
        seen.add(clean);
        active.push(clean);
      };

      // 1. Refs declared by the current step (preserve fixed order!)
      if (Array.isArray(curStep?.refs)) {
        curStep.refs.forEach(pushRef);
      }

      // 2. Refs cited by the latest Tutor reply
      const turns = Array.isArray(session?.turns) ? session.turns : [];
      for (let i = turns.length - 1; i >= 0; i--) {
        if (turns[i]?.role === 'assistant') {
          extractRefsFromMarkdown(turns[i].text).forEach(pushRef);
          break;
        }
      }

      // 3. Only append explicitly selected ref if it is not already in the natural order
      if (state.highlightedRef) pushRef(state.highlightedRef);

      // 4. Fallback: at most 1 entry source if current step has none
      if (!active.length && allSources.length) {
        pushRef(allSources[0]);
      }

      const extra = allSources.filter(r => !seen.has(r));
      return { active, extra };
    }

    function renderSourceRefs() {
      const listEl = $('s1-source-list');
      const tabsEl = $('s1-source-tabs');
      const refreshBtn = $('s1-source-refresh-btn');
      const extraDetails = $('s1-extra-sources-details');
      const extraTitle = $('s1-extra-sources-title');
      const extraList = $('s1-extra-sources-list');
      if (!listEl) return;

      const { active, extra } = getTurnSourceRefs();
      const selectedRef = (state.highlightedRef && active.includes(state.highlightedRef))
        ? state.highlightedRef
        : (active[0] || '');

      if (tabsEl) {
        tabsEl.innerHTML = active.map(ref => {
          const isSel = ref === selectedRef;
          return `<button type="button" class="s1-source-tab${isSel ? ' is-active' : ''}" role="tab" aria-selected="${isSel ? 'true' : 'false'}" data-tab-ref="${escapeHtml(ref)}">${escapeHtml(ref)}</button>`;
        }).join('');
        tabsEl.querySelectorAll?.('[data-tab-ref]').forEach(btn => {
          btn.addEventListener('click', () => void focusSourceRef(btn.dataset.tabRef));
        });
      }

      if (refreshBtn) {
        refreshBtn.hidden = !selectedRef;
        refreshBtn.dataset.ref = selectedRef;
      }

      if (!selectedRef) {
        listEl.innerHTML = '';
      } else {
        const cached = state.sourceCache.get(`${state.currentCourse}|${selectedRef}`);
        const staleHtml = cached?.stale ? '<div class="s1-source-stale-bar">源码已变化，请核对定位</div>' : '';
        if (cached) {
          const numbered = cached.lines
            .map((line, i) => `${String(cached.start + i).padStart(4, ' ')}  ${line}`)
            .join('\n');
          listEl.innerHTML = `<div class="s1-source-item is-highlight" data-source-ref="${escapeHtml(selectedRef)}">
            ${staleHtml}
            <pre class="s1-source-code">${escapeHtml(numbered)}</pre>
          </div>`;
        } else {
          listEl.innerHTML = `<div class="s1-source-item" data-source-ref="${escapeHtml(selectedRef)}">
            <div class="s1-source-empty">
              <span>${escapeHtml(selectedRef)}</span>
              <button type="button" class="s1-btn s1-btn-sm" data-load-ref="${escapeHtml(selectedRef)}">加载源码</button>
            </div>
          </div>`;
          listEl.querySelectorAll?.('[data-load-ref]').forEach(btn => {
            btn.addEventListener('click', () => void focusSourceRef(btn.dataset.loadRef));
          });
        }
      }

      if (extraDetails && extraList) {
        extraDetails.hidden = extra.length === 0;
        if (extraTitle) extraTitle.textContent = `本课其余源码 (${extra.length})`;
        extraList.innerHTML = extra.map(ref =>
          `<button type="button" class="s1-extra-ref-btn" data-extra-ref="${escapeHtml(ref)}">${escapeHtml(ref)}</button>`
        ).join('');
        extraList.querySelectorAll?.('[data-extra-ref]').forEach(btn => {
          btn.addEventListener('click', () => void focusSourceRef(btn.dataset.extraRef));
        });
      }
    }

    function ensureCurrentTurnSourceLoaded() {
      const { active } = getTurnSourceRefs();
      const target = (state.highlightedRef && active.includes(state.highlightedRef))
        ? state.highlightedRef
        : (active[0] || '');
      if (!target) return;
      state.highlightedRef = target;
      const key = `${state.currentCourse}|${target}`;
      if (!state.sourceCache.has(key)) {
        void loadSource(target);
      } else {
        renderSourceRefs();
      }
    }

    async function focusSourceRef(ref) {
      state.highlightedRef = ref;
      const excerpt = await loadSource(ref);
      const midPanel = doc.querySelector?.('.s1-panel-mid');
      if (midPanel) midPanel.scrollTop = 0;
      return excerpt;
    }

    async function loadSource(ref) {
      const key = `${state.currentCourse}|${ref}`;
      const prior = state.sourceCache.get(key);
      const qs = new URLSearchParams({ course: state.currentCourse, ref });
      if (prior?.content_sha) qs.set('content_sha', prior.content_sha);
      try {
        const excerpt = await apiJson('/api/workspaces/code/source?' + qs.toString());
        state.sourceCache.set(key, excerpt);
        state.highlightedRef = ref;
        setStatus('s1-source-status', '');
        renderSourceRefs();
        return excerpt;
      } catch (err) {
        setStatus('s1-source-status', '读取源码失败：' + (err.message || err), 's1-status-bad');
        return null;
      }
    }

    function renderSessionsList() {
      const listEl = $('s1-session-list');
      if (!listEl) return;
      if (!state.sessions.length) {
        listEl.innerHTML = '<p class="s1-muted">尚无会话，正在初始化…</p>';
        return;
      }
      listEl.innerHTML = state.sessions.map(row => {
        const active = state.activeSession?.session_id === row.session_id;
        return `<button type="button" class="s1-session-btn" data-session-id="${escapeHtml(row.session_id)}" aria-current="${active ? 'true' : 'false'}">
          <span>${escapeHtml(row.topic_id)} <small class="s1-muted">(${escapeHtml((row.turns || []).length)} 轮)</small></span>
          <small class="s1-muted">r${escapeHtml(row.revision)}</small>
        </button>`;
      }).join('');
      listEl.querySelectorAll?.('[data-session-id]').forEach(btn => {
        btn.addEventListener('click', () => {
          const found = state.sessions.find(s => s.session_id === btn.dataset.sessionId);
          if (found) selectSession(found);
        });
      });
    }

    function renderTurnsAndHelp() {
      const session = state.activeSession;
      const turnsEl = $('s1-turns');
      const helpBox = $('s1-help-menu');
      const helpOpts = $('s1-help-options');
      const exBox = $('s1-exercise-options');
      const exList = $('s1-exercise-options-list');
      if (!session || !turnsEl) return;

      const turns = Array.isArray(session.turns) ? session.turns : [];
      if (!turns.length) {
        const hint = session.outline_status === 'pending'
          ? '请先在左侧确认教学提纲。'
          : '点击「恢复断点」或「导师讲授」开始本步。';
        turnsEl.innerHTML = `<div class="s1-turn s1-turn-assistant"><p class="s1-muted" style="margin:0">${escapeHtml(hint)}</p></div>`;
      } else {
        const citedLookup = [];
        turnsEl.innerHTML = turns.map(turn => {
          const isUser = turn.role === 'user';
          const badge = isUser
            ? (turn.help_choice ? `使用帮助 #${escapeHtml(turn.help_choice)}` : '独立作答')
            : (turn.step_advanced ? '导师反馈 · 已推进下一步 ✅' : (turn.kind === 'lesson_intro' ? '断点开讲' : '导师反馈'));
          const bodyHtml = isUser
            ? `<div style="white-space:pre-wrap">${escapeHtml(turn.text)}</div>`
            : `<div class="s1-md-body">${renderTutorMarkdown(turn.text)}</div>`;
          const citeList = !isUser && Array.isArray(turn.cited_evidence) ? turn.cited_evidence : [];
          const citeHtml = citeList.length
            ? `<div class="s1-cite-row">${citeList.map(ev => {
              const ci = citedLookup.length;
              citedLookup.push(ev);
              return `<button type="button" class="s1-cite-pill" data-cite-idx="${ci}">${ev.kind === 'slide' ? '📄' : '🎬'} ${escapeHtml(ev.label || ev.evidence_id)}</button>`;
            }).join('')}</div>`
            : '';
          return `<div class="s1-turn ${isUser ? 's1-turn-user' : 's1-turn-assistant'}">
            <div class="s1-turn-meta"><strong>${isUser ? '我' : 'StudyOne Tutor'}</strong><span>${badge}</span></div>
            ${bodyHtml}
            ${citeHtml}
          </div>`;
        }).join('');
        turnsEl.querySelectorAll?.('[data-jump-ref]').forEach(btn => {
          btn.addEventListener('click', () => void focusSourceRef(btn.dataset.jumpRef));
        });
        turnsEl.querySelectorAll?.('[data-cite-idx]').forEach(btn => {
          btn.addEventListener('click', () => {
            const ev = citedLookup[Number(btn.dataset.citeIdx)];
            if (ev) {
              if (state.layoutMode !== 'video' && isCourseTrack()) setLayoutMode('video');
              mediaStage?.jumpToEvidence?.(ev);
            }
          });
        });
        turnsEl.scrollTop = turnsEl.scrollHeight;
      }

      // Exercise multiple-choice quick options
      const opts = Array.isArray(session.exercise_options) ? session.exercise_options : [];
      if (exBox && exList) {
        exBox.hidden = opts.length === 0;
        exList.innerHTML = opts.map(opt =>
          `<button type="button" class="s1-btn s1-btn-sm" data-pick-opt="${escapeHtml(opt)}">${escapeHtml(opt)}</button>`
        ).join('');
        exList.querySelectorAll?.('[data-pick-opt]').forEach(btn => {
          btn.addEventListener('click', () => {
            const input = $('s1-answer');
            if (!input) return;
            const chosen = btn.dataset.pickOpt;
            input.value = input.value.trim() ? `${chosen}\n理由：${input.value}` : `${chosen}\n理由：`;
            input.focus?.();
          });
        });
      }

      const menu = Array.isArray(session.help_menu) ? session.help_menu : [];
      if (helpBox && helpOpts) {
        helpBox.hidden = menu.length === 0;
        helpOpts.innerHTML = menu.map((label, idx) => {
          const num = idx + 1;
          const pressed = state.selectedHelp === num;
          return `<button type="button" class="s1-btn s1-btn-sm s1-help-opt" data-help-num="${num}" aria-pressed="${pressed ? 'true' : 'false'}">${num}. ${escapeHtml(label)}</button>`;
        }).join('');
        helpOpts.querySelectorAll?.('[data-help-num]').forEach(btn => {
          btn.addEventListener('click', () => {
            const num = Number(btn.dataset.helpNum);
            state.selectedHelp = state.selectedHelp === num ? null : num;
            renderTurnsAndHelp();
            const input = $('s1-answer');
            if (state.selectedHelp && input && !input.value.trim()) {
              input.value = `我选择帮助 ${num}：${menu[num - 1]}`;
            }
          });
        });
      }
    }

    function updateLegacyBrowserBanner() {
      const box = $('s1-legacy-browser-box');
      if (!box) return;
      const oldHist = legacyBrowserHistory(state.currentCourse);
      box.hidden = !oldHist || !state.activeSession;
      const copy = $('s1-legacy-browser-copy');
      if (copy && oldHist) {
        copy.textContent = `检测到浏览器保存的 ${oldHist.length / 2} 轮旧版练习，可复制到当前会话。`;
      }
    }

    function selectSession(session) {
      state.activeSession = session;
      state.selectedHelp = null;
      state.highlightedRef = '';
      state.activeExerciseId = null;
      const input = $('s1-answer');
      if (input) {
        const localDraft = storageGet(draftStorageKey(session.session_id));
        input.value = localDraft ?? session.draft ?? '';
      }
      renderSessionsList();
      renderCourseHeader();
      renderCourseRoadmap();
      renderTurnsAndHelp();
      renderActiveExerciseBar();
      if (isCourseTrack()) {
        if (state.layoutMode === 'video') void syncMediaStage();
      } else {
        renderSourceRefs();
        ensureCurrentTurnSourceLoaded();
        updateLegacyBrowserBanner();
      }
    }

    async function loadCourseSessions(courseId, preferredSessionId = null) {
      state.currentCourse = courseId;
      state.highlightedRef = '';
      setStatus('s1-code-status', '');
      const queryStr = isCourseTrack()
        ? trackQs({ course: courseId })
        : ('?course=' + encodeURIComponent(courseId));
      const data = await apiJson('/api/workspaces/code/sessions' + queryStr);
      state.sessions = Array.isArray(data.sessions) ? data.sessions : [];
      if (!state.sessions.length) {
        const created = await apiJson('/api/workspaces/code/sessions' + trackQs(), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            course_id: courseId,
            topic_id: 'main',
            ...(isCourseTrack() ? { track_id: state.currentTrack } : {}),
          }),
        });
        state.sessions = [created];
      }
      const target = (preferredSessionId && state.sessions.find(s => s.session_id === preferredSessionId))
        || state.sessions[0];
      selectSession(target);
      return target;
    }

    async function createTopic(topicName) {
      const clean = String(topicName || '').trim();
      if (!clean) throw new Error('请输入专题名称（字母、数字、下划线或短横线）');
      const created = await apiJson('/api/workspaces/code/sessions' + trackQs(), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          course_id: state.currentCourse,
          topic_id: clean,
          ...(isCourseTrack() ? { track_id: state.currentTrack } : {}),
        }),
      });
      state.sessions = [created, ...state.sessions];
      selectSession(created);
      return created;
    }

    async function confirmOutline() {
      const session = state.activeSession;
      if (!session) return null;
      try {
        const updated = await apiJson(`/api/workspaces/code/sessions/${encodeURIComponent(session.session_id)}/confirm-outline`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ revision: session.revision }),
        });
        replaceSession(updated);
        setStatus('s1-chat-stat', '教学提纲已确认，现在可以点击开讲或直接作答。', 's1-status-ok');
        return updated;
      } catch (err) {
        setStatus('s1-chat-stat', '确认提纲失败：' + (err.message || err), 's1-status-bad');
        return null;
      }
    }

    async function startLesson(mode = 'checkpoint') {
      const session = state.activeSession;
      if (!session || state.inFlight) return null;
      state.inFlight = true;
      const sendBtn = $('s1-send-btn');
      const cancelBtn = $('s1-cancel-btn');
      const ckBtn = $('s1-start-checkpoint-btn');
      const llmBtn = $('s1-start-llm-btn');
      if (sendBtn) sendBtn.disabled = true;
      if (ckBtn) ckBtn.disabled = true;
      if (llmBtn) llmBtn.disabled = true;
      if (cancelBtn) cancelBtn.hidden = false;
      setStatus('s1-chat-stat', mode === 'checkpoint' ? '正在从断点生成本步讲练卡…' : '正在由 AI 导师结合真实源码开讲本步…');
      try {
        const submitted = await apiJson(`/api/workspaces/code/sessions/${encodeURIComponent(session.session_id)}/start${trackQs()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mode,
            revision: session.revision,
            config_revision: state.configRevision,
            ...(isCourseTrack() ? { track_id: state.currentTrack } : {}),
          }),
        });
        state.activeTaskId = submitted.task_id;
        const detail = await pollTask(submitted.task_id);
        if (detail.status === 'cancelled') {
          setStatus('s1-chat-stat', '已取消本次开讲任务。', 's1-muted');
          return detail;
        }
        if (detail.status !== 'completed') {
          throw new Error(detail.error || `开讲未完成 (${detail.status})`);
        }
        if (detail.result?.session) {
          replaceSession(detail.result.session);
        }
        setStatus('s1-chat-stat', submitted.reused ? '已复用进行中的开讲任务并同步结果。' : '已按断点开讲，请先思考并作答。', 's1-status-ok');
        return detail;
      } catch (err) {
        setStatus('s1-chat-stat', '开讲失败：' + (err.message || err), 's1-status-bad');
        return null;
      } finally {
        state.inFlight = false;
        state.activeTaskId = null;
        if (sendBtn) sendBtn.disabled = false;
        if (cancelBtn) cancelBtn.hidden = true;
        renderCourseHeader();
      }
    }

    async function saveDraftToServer() {
      const session = state.activeSession;
      const input = $('s1-answer');
      if (!session || !input) return null;
      try {
        const updated = await apiJson('/api/workspaces/code/sessions' + trackQs(), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: session.session_id,
            revision: session.revision,
            draft: input.value,
            ...(isCourseTrack() ? { track_id: state.currentTrack } : {}),
          }),
        });
        replaceSession(updated);
        setStatus('s1-chat-stat', '草稿已持久化保存。');
        return updated;
      } catch (err) {
        if (err.status === 409) {
          setStatus('s1-chat-stat', '会话在其他标签页有更新，正在重新同步…', 's1-status-bad');
          await loadCourseSessions(state.currentCourse, session.session_id);
        }
        return null;
      }
    }

    function replaceSession(updated) {
      const prevStep = state.activeSession?.current_step_index;
      state.sessions = state.sessions.map(s => (s.session_id === updated.session_id ? updated : s));
      if (state.activeSession?.session_id === updated.session_id) {
        state.activeSession = updated;
        if (prevStep !== updated.current_step_index) {
          state.highlightedRef = '';
          state.activeExerciseId = null;
        }
      }
      renderSessionsList();
      renderCourseHeader();
      renderCourseRoadmap();
      renderTurnsAndHelp();
      renderActiveExerciseBar();
      if (isCourseTrack()) {
        if (state.layoutMode === 'video') void syncMediaStage();
      } else {
        renderSourceRefs();
        ensureCurrentTurnSourceLoaded();
      }
    }

    async function importBrowserHistory() {
      const session = state.activeSession;
      const hist = legacyBrowserHistory(state.currentCourse);
      if (!session || !hist) return null;
      const updated = await apiJson(`/api/workspaces/code/sessions/${encodeURIComponent(session.session_id)}/import-browser`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ history: hist }),
      });
      replaceSession(updated);
      setStatus('s1-code-status', '已复制旧浏览器练习历史到当前持久化会话（原浏览器数据未改动）。', 's1-status-ok');
      return updated;
    }

    async function pollTask(taskId, onDelta) {
      let cursor = 0;
      const trackSuffix = isCourseTrack() ? `&track=${encodeURIComponent(state.currentTrack)}` : '';
      while (true) {
        const detail = await apiJson(`/api/tasks/${encodeURIComponent(taskId)}?workspace=code&cursor=${cursor}${trackSuffix}`);
        if (Array.isArray(detail.deltas) && detail.deltas.length) {
          cursor = detail.cursor ?? (cursor + detail.deltas.length);
          if (typeof onDelta === 'function') onDelta(detail.deltas.join(''));
        }
        if (detail.status !== 'queued' && detail.status !== 'running') {
          return detail;
        }
        await new Promise(resolve => global.setTimeout(resolve, 180));
      }
    }

    async function submitAnswer(messageOverride) {
      const session = state.activeSession;
      const input = $('s1-answer');
      const text = String(messageOverride ?? input?.value ?? '').trim();
      if (!session || !text || state.inFlight) return null;
      state.inFlight = true;
      const sendBtn = $('s1-send-btn');
      const cancelBtn = $('s1-cancel-btn');
      if (sendBtn) sendBtn.disabled = true;
      if (cancelBtn) cancelBtn.hidden = false;
      setStatus('s1-chat-stat', '已提交到代码区后台任务，导师正在结合源码审阅…');
      const streamEl = $('s1-stream-preview');
      if (streamEl) { streamEl.hidden = false; streamEl.textContent = ''; }
      let streamed = '';
      try {
        const payload = {
          message: text,
          help_choice: state.selectedHelp,
          revision: session.revision,
          config_revision: state.configRevision,
        };
        if (isCourseTrack()) {
          payload.track_id = state.currentTrack;
          if (state.activeExerciseId) payload.exercise_id = state.activeExerciseId;
        }
        const submitted = await apiJson(`/api/workspaces/code/sessions/${encodeURIComponent(session.session_id)}/chat${trackQs()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        state.activeTaskId = submitted.task_id;
        const detail = await pollTask(submitted.task_id, chunk => {
          streamed += chunk;
          if (streamEl) streamEl.innerHTML = renderTutorMarkdown(streamed);
        });
        if (detail.status === 'cancelled') {
          setStatus('s1-chat-stat', '已取消本次导师任务。', 's1-muted');
          return detail;
        }
        if (detail.status === 'interrupted') {
          setStatus('s1-chat-stat', '服务重启导致本次导师任务中断，你的草稿已保留，请直接重新提交。', 's1-status-bad');
          return detail;
        }
        if (detail.status !== 'completed') {
          throw new Error(detail.error || `任务未完成 (${detail.status})`);
        }
        const updatedSession = detail.result?.session;
        if (updatedSession) {
          storageSet(draftStorageKey(updatedSession.session_id), '');
          state.selectedHelp = null;
          if (input) input.value = '';
          replaceSession(updatedSession);
          // Refresh skill graph to reflect server-calculated mastery updates
          try {
            const refreshed = await refreshCoursesMeta();
            if (refreshed?.skill_graph) {
              renderSkillSidebar();
              skillModal?.updateGraph(refreshed.skill_graph);
            }
          } catch { /* non-fatal */ }
        }
        setStatus('s1-chat-stat', '导师已回复并持久化进度。', 's1-status-ok');
        return detail;
      } catch (err) {
        if (err.status === 409) {
          await refreshCoursesMeta();
          setStatus('s1-chat-stat', '会话或模型配置已更新，已自动同步最新版本，请重新提交。', 's1-status-bad');
        } else {
          setStatus('s1-chat-stat', '提交失败：' + (err.message || err), 's1-status-bad');
        }
        return null;
      } finally {
        state.inFlight = false;
        state.activeTaskId = null;
        if (sendBtn) sendBtn.disabled = false;
        if (cancelBtn) cancelBtn.hidden = true;
        if (streamEl) streamEl.hidden = true;
      }
    }

    async function cancelActiveTask() {
      if (!state.activeTaskId) return;
      try {
        const trackSuffix = isCourseTrack() ? `&track=${encodeURIComponent(state.currentTrack)}` : '';
        await apiJson(`/api/tasks/${encodeURIComponent(state.activeTaskId)}/cancel?workspace=code${trackSuffix}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        });
        setStatus('s1-chat-stat', '已发送取消指令…');
      } catch (err) {
        setStatus('s1-chat-stat', '取消失败：' + (err.message || err), 's1-status-bad');
      }
    }

    function collectCourseHotwords() {
      const words = new Set(['JSON', 'HTTP', 'POST', 'API', 'Python', 'JavaScript', 'async', 'await', 'ValueError', 'upsert', 'payload', 'entry', 'saveStore', 'saveReadingEntry', 'json.loads', 'JSON.stringify']);
      const course = state.courses[state.currentCourse];
      if (course?.title) words.add(course.title);
      const steps = state.activeSession?.steps || course?.steps || [];
      const idx = Number(state.activeSession?.current_step_index || 0);
      if (steps[idx]?.title) words.add(steps[idx].title);
      for (const ref of (course?.sources || []).slice(0, 4)) {
        const file = String(ref).split(':')[0].split('/').pop();
        if (file) words.add(file);
      }
      return Array.from(words).slice(0, 20);
    }

    async function refreshCoursesMeta() {
      const catalog = await apiJson('/api/workspaces/code/courses' + trackQs());
      state.courses = catalog.courses || {};
      state.learning = catalog.learning || {};
      state.skillGraph = catalog.skill_graph || state.skillGraph;
      state.configRevision = catalog.config_revision || '';
      return catalog;
    }

    async function init() {
      const headerHost = $('s1-shell-root');
      if (headerHost && global.StudyOneShell?.mountHeader) {
        global.StudyOneShell.mountHeader(headerHost, {
          current: 'code',
          onOpenSettings: () => global.StudyOneSettings?.open({
            onSaved: info => {
              if (info?.config_revision) state.configRevision = info.config_revision;
            },
          }),
        });
      }
      doc.addEventListener('studyone:settings-saved', evt => {
        if (evt.detail?.config_revision) state.configRevision = evt.detail.config_revision;
      });

      const params = new URLSearchParams(global.location?.search || '');
      const initialTrack = params.get('track') || 'studyone-code';
      state.currentTrack = initialTrack;
      await loadTracks();
      const catalog = await refreshCoursesMeta();
      renderLearningDocs();
      populateCourseSelect();
      renderCourseRoadmap();
      renderSkillSidebar();
      setLayoutMode(isCourseTrack() ? 'video' : 'code');

      $('s1-track-select')?.addEventListener('change', e => void switchTrack(e.target.value));
      $('s1-open-ingest-btn')?.addEventListener('click', () => void openIngestModal());
      $('s1-sidebar-toggle-btn')?.addEventListener('click', () => setSidebarCollapsed(!state.sidebarCollapsed));
      $('s1-scroll-top-btn')?.addEventListener('click', () => {
        global.scrollTo?.({ top: 0, behavior: 'smooth' });
      });
      setSidebarCollapsed(storageGet('studyone:code:sidebarCollapsed') === '1');
      $('s1-layout-toggle-btn')?.addEventListener('click', () => {
        setLayoutMode(state.layoutMode === 'video' ? 'code' : 'video');
      });

      const courseSelect = $('s1-course-select');
      const ids = Object.keys(state.courses);
      if (courseSelect) {
        courseSelect.addEventListener('change', () => void loadCourseSessions(courseSelect.value));
      }

      $('s1-topic-form')?.addEventListener('submit', async e => {
        e.preventDefault();
        const inp = $('s1-topic-input');
        try {
          await createTopic(inp?.value);
          if (inp) inp.value = '';
          setStatus('s1-code-status', '已新建独立专题断点。', 's1-status-ok');
        } catch (err) {
          setStatus('s1-code-status', err.message || String(err), 's1-status-bad');
        }
      });

      $('s1-legacy-browser-import')?.addEventListener('click', () => void importBrowserHistory());
      $('s1-confirm-outline-btn')?.addEventListener('click', () => void confirmOutline());
      $('s1-start-checkpoint-btn')?.addEventListener('click', () => void startLesson('checkpoint'));
      $('s1-start-llm-btn')?.addEventListener('click', () => void startLesson('llm'));
      $('s1-source-refresh-btn')?.addEventListener('click', e => {
        const ref = e.currentTarget?.dataset?.ref;
        if (ref) void loadSource(ref);
      });
      $('s1-source-tabs-prev')?.addEventListener('click', () => {
        $('s1-source-tabs')?.scrollBy?.({ left: -180, behavior: 'smooth' });
      });
      $('s1-source-tabs-next')?.addEventListener('click', () => {
        $('s1-source-tabs')?.scrollBy?.({ left: 180, behavior: 'smooth' });
      });

      $('s1-answer')?.addEventListener('input', e => {
        if (!state.activeSession) return;
        storageSet(draftStorageKey(state.activeSession.session_id), e.target.value);
        if (state.draftTimer) global.clearTimeout(state.draftTimer);
        if (typeof global.setTimeout === 'function') {
          state.draftTimer = global.setTimeout(() => void saveDraftToServer(), 1500);
        }
      });

      $('s1-chat-form')?.addEventListener('submit', e => {
        e.preventDefault();
        void submitAnswer();
      });
      $('s1-cancel-btn')?.addEventListener('click', () => void cancelActiveTask());

      // Mount voice input into code answer draft slot if available
      const voiceSlot = $('s1-voice-slot');
      const answerEl = $('s1-answer');
      if (voiceSlot && answerEl && global.StudyOneVoice?.attach) {
        global.StudyOneVoice.attach({
          slot: voiceSlot,
          target: answerEl,
          workspace: 'code',
          getHotwords: collectCourseHotwords,
          onDraftInserted: () => {
            if (!state.activeSession) return;
            storageSet(draftStorageKey(state.activeSession.session_id), answerEl.value);
          },
        });
      }

      const initialCourse = params.get('course') && state.courses[params.get('course')]
        ? params.get('course')
        : (state.courses['D1/main'] ? 'D1/main' : ids[0]);
      if (initialCourse) {
        if (courseSelect) courseSelect.value = initialCourse;
        await loadCourseSessions(initialCourse, params.get('session'));
      } else {
        setStatus('s1-code-status', isCourseTrack()
          ? '该课程空间尚未发布讲次，请点击「+ 导入课程」。'
          : '未在 docs/tutor/modules/ 发现课程模块。', isCourseTrack() ? 's1-muted' : 's1-status-bad');
      }
      return catalog;
    }

    return {
      state,
      init,
      loadTracks,
      switchTrack,
      setLayoutMode,
      setSidebarCollapsed,
      openIngestModal,
      selectExercise,
      revealAnswer,
      jumpToStepIndex,
      loadCourseSessions,
      createTopic,
      confirmOutline,
      startLesson,
      loadSource,
      focusSourceRef,
      importBrowserHistory,
      submitAnswer,
      cancelActiveTask,
      saveDraftToServer,
      openSkillModal,
      openNodeById,
    };
  }

  global.StudyOneCode = {
    createController,
    draftStorageKey,
    legacyBrowserHistory,
    renderTutorMarkdown,
    extractRefsFromMarkdown,
  };

  if (global.document && global.document.readyState !== 'loading' && global.document.getElementById('s1-code-root')) {
    void createController(global.document).init();
  } else if (global.document?.addEventListener) {
    global.document.addEventListener('DOMContentLoaded', () => {
      if (global.document.getElementById('s1-code-root')) void createController(global.document).init();
    });
  }
})(globalThis);
