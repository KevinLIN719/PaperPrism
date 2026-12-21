/* StudyOne Home Hub controller */
(function (global) {
  'use strict';

  const CHANNEL_SHORT = {
    api: '兼容 API',
    app: 'ChatGPT · App Server',
    cli: 'ChatGPT · CLI',
  };

  function escapeHtml(text) {
    return global.StudyOneShell
      ? global.StudyOneShell.escapeHtml(text)
      : String(text ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  function formatTime(ts) {
    return global.StudyOneShell ? global.StudyOneShell.formatTime(ts) : '';
  }

  function renderHealth(doc, health) {
    const textEl = doc.getElementById('s1-health-text');
    const visEl = doc.getElementById('s1-health-vision');
    const revEl = doc.getElementById('s1-health-rev');
    if (!health) return;
    const llm = health.llm || {};
    const vis = health.vision || {};
    if (textEl) {
      const ch = llm.base === 'codex://local' ? (llm.model === 'codex-cli' ? 'cli' : 'app') : 'api';
      textEl.textContent = `${CHANNEL_SHORT[ch] || ch} · ${llm.model || '未配置'}`;
      textEl.className = 's1-pill ' + (llm.key_set ? 's1-pill-ok' : '');
    }
    if (visEl) {
      visEl.textContent = `${CHANNEL_SHORT[vis.channel] || vis.channel || '兼容 API'} · ${vis.model || '未配置'}`;
      visEl.className = 's1-pill ' + (vis.ready ? 's1-pill-ok' : '');
    }
    if (revEl) {
      revEl.textContent = `配置版本 ${health.config_revision || '—'}${health.demo ? ' · 演示只读模式' : ''}`;
    }
  }

  function renderWorkspaceCard(doc, wsId, info) {
    const metricsEl = doc.getElementById(`s1-metrics-${wsId}`);
    const recentEl = doc.getElementById(`s1-recent-${wsId}`);
    if (!info || !metricsEl || !recentEl) return;
    const tasks = info.tasks || {};
    const activeTasks = (tasks.queued || 0) + (tasks.running || 0);
    if (wsId === 'code') {
      metricsEl.innerHTML = `
        <span class="s1-metric"><strong>${escapeHtml(info.course_count ?? 0)}</strong>门课程</span>
        <span class="s1-metric"><strong>${escapeHtml(info.active_sessions ?? 0)}</strong>个练习会话</span>
        <span class="s1-metric"><strong>${escapeHtml(activeTasks)}</strong>项进行中任务</span>`;
      const recent = Array.isArray(info.recent) ? info.recent : [];
      recentEl.innerHTML = recent.length
        ? recent.map(row => `<li><a href="/code?course=${encodeURIComponent(row.course_id)}&session=${encodeURIComponent(row.session_id)}">
            <span class="s1-recent-name">${escapeHtml(row.course_id)}</span>
            <span class="s1-muted">继续练习 →</span>
          </a></li>`).join('')
        : '<li class="s1-muted">尚无已保存的代码学习会话，进入后可从 D1 断点开始。</li>';
      return;
    }

    const unit = wsId === 'books' ? '本书籍' : '篇文献';
    metricsEl.innerHTML = `
      <span class="s1-metric"><strong>${escapeHtml(info.doc_count ?? 0)}</strong>${unit}</span>
      <span class="s1-metric"><strong>${escapeHtml(activeTasks)}</strong>项进行中任务</span>
      ${tasks.failed ? `<span class="s1-metric"><strong class="s1-status-bad">${escapeHtml(tasks.failed)}</strong>项失败</span>` : ''}`;
    const recent = Array.isArray(info.recent) ? info.recent : [];
    recentEl.innerHTML = recent.length
      ? recent.map(row => `<li><a href="/${wsId}?doc=${encodeURIComponent(row.doc_id)}">
          <span class="s1-recent-name">${escapeHtml(row.name || row.doc_id)}</span>
          <span class="s1-muted">${escapeHtml(formatTime(row.updated))}</span>
        </a></li>`).join('')
      : `<li class="s1-muted">该工作区暂无文档，可进入后上传 PDF 或从旧书库按需复制。</li>`;
  }

  function renderSummary(doc, summary) {
    const workspaces = summary?.workspaces || {};
    renderWorkspaceCard(doc, 'literature', workspaces.literature);
    renderWorkspaceCard(doc, 'books', workspaces.books);
    renderWorkspaceCard(doc, 'code', workspaces.code);

    const banner = doc.getElementById('s1-legacy-banner');
    const copy = doc.getElementById('s1-legacy-copy');
    const legacy = summary?.legacy || {};
    if (banner && copy) {
      const show = Boolean(legacy.available && (legacy.pdf_count > 0 || legacy.store_count > 0));
      banner.hidden = !show;
      if (show) {
        copy.textContent = `检测到旧版书库（${legacy.pdf_count || 0} 份 PDF，${legacy.store_count || 0} 份阅读记录）。可按需复制到文献阅读或技术书籍工作区。`;
      }
    }
  }

  async function refresh(doc = global.document) {
    const statusEl = doc.getElementById('s1-home-status');
    try {
      const [healthRes, summaryRes] = await Promise.all([
        global.fetch('/api/health'),
        global.fetch('/api/workspaces/summary'),
      ]);
      const health = healthRes.ok ? await healthRes.json() : null;
      const summary = summaryRes.ok ? await summaryRes.json() : null;
      renderHealth(doc, health);
      renderSummary(doc, summary);
      if (statusEl) statusEl.textContent = '三工作区存储、缓存、笔记与后台任务彼此独立。';
      return { health, summary };
    } catch (err) {
      if (statusEl) statusEl.textContent = '摘要加载失败：' + (err.message || err);
      return null;
    }
  }

  function init(doc = global.document) {
    const headerHost = doc.getElementById('s1-shell-root');
    if (headerHost && global.StudyOneShell?.mountHeader) {
      global.StudyOneShell.mountHeader(headerHost, {
        current: 'home',
        onOpenSettings: () => global.StudyOneSettings?.open({ onSaved: () => refresh(doc) }),
      });
    }
    doc.getElementById('s1-hero-settings')?.addEventListener('click', () => {
      global.StudyOneSettings?.open({ onSaved: () => refresh(doc) });
    });
    doc.getElementById('s1-legacy-open')?.addEventListener('click', () => {
      global.StudyOneShell?.openLegacyImporter('literature', () => refresh(doc));
    });
    doc.querySelectorAll('[data-import-legacy]').forEach(btn => {
      btn.addEventListener('click', () => {
        global.StudyOneShell?.openLegacyImporter(btn.dataset.importLegacy, () => refresh(doc));
      });
    });
    doc.addEventListener('studyone:settings-saved', () => void refresh(doc));
    return refresh(doc);
  }

  global.StudyOneHome = { init, refresh, renderHealth, renderSummary };

  if (global.document && global.document.readyState !== 'loading' && global.document.getElementById('s1-shell-root')) {
    void init(global.document);
  } else if (global.document?.addEventListener) {
    global.document.addEventListener('DOMContentLoaded', () => {
      if (global.document.getElementById('s1-shell-root')) void init(global.document);
    });
  }
})(globalThis);
