/* StudyOne Game-style Interactive Skill Tree & Evolving Learning Roadmap */
(function (global) {
  'use strict';

  function esc(text) {
    return global.StudyOneShell
      ? global.StudyOneShell.escapeHtml(text)
      : String(text ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  const DOMAIN_COLORS = {
    cs: '#0ea5e9',
    lang: '#8b5cf6',
    frontend: '#ec4899',
    backend: '#6366f1',
    storage: '#f59e0b',
    ai: '#10b981',
    system: '#ef4444',
    deploy: '#64748b',
    custom: '#14b8a6',
  };

  const STATUS_META = {
    mastered: { label: '已掌握', badge: '★', cls: 'st-mastered' },
    active: { label: '学习中', badge: '●', cls: 'st-active' },
    available: { label: '可解锁', badge: '◎', cls: 'st-available' },
    locked: { label: '前置未满', badge: '○', cls: 'st-locked' },
  };

  function isHashNodeId(id) {
    return /^[a-f0-9]{12,}$/i.test(String(id || '').trim());
  }

  function formatNodeHeading(node) {
    if (!node) return '';
    return isHashNodeId(node.id) ? String(node.title || '') : `${node.id} · ${node.title || ''}`;
  }

  function computeLayout(graph) {
    const nodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
    const edges = Array.isArray(graph?.edges) ? graph.edges : [];
    const stages = Array.isArray(graph?.roadmap?.stages) ? graph.roadmap.stages : [];
    const byId = new Map(nodes.map(n => [n.id, n]));

    // Group by stage order (fallback to domain if unattached)
    let columns = [];
    const placed = new Set();
    stages.forEach((stage, sIdx) => {
      const items = (stage.node_ids || []).map(id => byId.get(id)).filter(Boolean);
      items.forEach(n => placed.add(n.id));
      columns.push({
        id: stage.id,
        title: stage.title,
        goal: stage.goal || '',
        index: sIdx,
        nodes: items,
      });
    });
    const extras = nodes.filter(n => !placed.has(n.id));
    if (extras.length) {
      columns.push({ id: 'stage-extra', title: '拓展与未分阶段', goal: '自由探索节点', index: columns.length, nodes: extras });
    }

    // If a course track currently has only 1 stage with multiple interconnected nodes,
    // spread nodes left-to-right by topological rank so prerequisite curves flow cleanly like a tech tree.
    const isCourseGraph = nodes.some(n => isHashNodeId(n.id) || Boolean(n.lec_id));
    if (isCourseGraph && columns.length === 1 && nodes.length > 1 && edges.length > 0) {
      const indeg = new Map(nodes.map(n => [n.id, 0]));
      const nextMap = new Map(nodes.map(n => [n.id, []]));
      for (const e of edges) {
        if (!byId.has(e.from) || !byId.has(e.to)) continue;
        nextMap.get(e.from).push(e.to);
        indeg.set(e.to, (indeg.get(e.to) || 0) + 1);
      }
      const rank = new Map();
      const queue = [];
      for (const n of nodes) {
        if ((indeg.get(n.id) || 0) === 0) {
          rank.set(n.id, 0);
          queue.push(n.id);
        }
      }
      while (queue.length) {
        const cur = queue.shift();
        const r = rank.get(cur) || 0;
        for (const nxt of nextMap.get(cur) || []) {
          rank.set(nxt, Math.max(rank.get(nxt) || 0, r + 1));
          indeg.set(nxt, (indeg.get(nxt) || 1) - 1);
          if (indeg.get(nxt) === 0) queue.push(nxt);
        }
      }
      const maxRank = Math.max(0, ...Array.from(rank.values()));
      if (maxRank > 0) {
        const layers = Array.from({ length: maxRank + 1 }, (_, i) => ({
          id: `layer-${i}`,
          title: '',
          goal: '',
          index: i,
          nodes: [],
        }));
        for (const n of nodes) {
          const r = rank.has(n.id) ? rank.get(n.id) : maxRank;
          layers[r].nodes.push(n);
        }
        columns = layers.filter(l => l.nodes.length > 0).map((col, idx) => {
          const lead = String(col.nodes[0]?.title || '').trim();
          const shortTopic = lead.length > 12 ? lead.slice(0, 12) + '…' : lead;
          return {
            ...col,
            index: idx,
            title: shortTopic ? `阶段 ${idx + 1} · ${shortTopic}` : `阶段 ${idx + 1}`,
          };
        });
      }
    }

    const colWidth = 250;
    const nodeW = 196;
    const nodeH = 74;
    const padX = 36;
    const padY = 66;
    const rowGap = 24;
    const positions = new Map();
    let maxRows = 1;

    columns.forEach((col, cIdx) => {
      maxRows = Math.max(maxRows, col.nodes.length);
      col.x = padX + cIdx * colWidth;
      col.nodes.forEach((node, rIdx) => {
        const x = col.x;
        const y = padY + rIdx * (nodeH + rowGap);
        positions.set(node.id, { x, y, w: nodeW, h: nodeH, cx: x + nodeW / 2, cy: y + nodeH / 2 });
      });
    });

    const width = Math.max(960, padX * 2 + columns.length * colWidth);
    const height = Math.max(540, padY + maxRows * (nodeH + rowGap) + 48);
    return { columns, positions, width, height, nodeW, nodeH };
  }

  function renderSidebarTree(host, graph, options = {}) {
    if (!host) return;
    const nodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
    const stages = Array.isArray(graph?.roadmap?.stages) ? graph.roadmap.stages : [];
    const focusIds = Array.isArray(graph?.roadmap?.focus_nodes) ? graph.roadmap.focus_nodes : [];
    const byId = new Map(nodes.map(n => [n.id, n]));
    const activeCourse = options.currentCourse || '';

    const masteredCount = nodes.filter(n => n.status === 'mastered').length;
    const activeCount = nodes.filter(n => n.status === 'active').length;

    const focusHtml = focusIds.map(id => {
      const n = byId.get(id);
      if (!n) return '';
      const st = STATUS_META[n.status] || STATUS_META.available;
      const isCur = n.course_id === activeCourse;
      return `<button type="button" class="s1-focus-chip ${st.cls} ${isCur ? 'is-current' : ''}" data-open-node="${esc(n.id)}" title="${esc(n.summary || n.title)}">
        ${isHashNodeId(n.id) ? '' : `<span class="s1-node-id">${esc(n.id)}</span>`}
        <span class="s1-node-name">${esc(n.title)}</span>
        <span class="s1-node-lvl">${esc(n.level === '待评估' ? `${n.completed_count}/${n.steps_total}` : n.level)}</span>
      </button>`;
    }).join('');

    host.innerHTML = `
      <div class="s1-skill-summary">
        <div class="s1-skill-summary-row">
          <strong>学习导航</strong>
          <span class="s1-skill-count">${masteredCount}/${nodes.length}</span>
        </div>
        <div class="s1-skill-actions">
          <button type="button" class="s1-btn s1-btn-sm s1-btn-primary" data-open-modal="tree">全景技能树</button>
          <button type="button" class="s1-btn s1-btn-sm" data-open-modal="matrix">能力矩阵</button>
          <button type="button" class="s1-btn s1-btn-sm" data-open-modal="roadmap">学习路线</button>
        </div>
      </div>
      ${focusIds.length ? `<div class="s1-focus-section">
        <div class="s1-focus-head">
          <span>当前 3 槽位聚焦</span>
        </div>
        <div class="s1-focus-list">${focusHtml}</div>
      </div>` : ''}
    `;

    host.querySelectorAll?.('[data-open-node]').forEach(btn => {
      btn.addEventListener('click', () => options.onOpenNode?.(btn.dataset.openNode));
    });
    host.querySelectorAll?.('[data-select-node]').forEach(btn => {
      btn.addEventListener('click', () => options.onOpenNode?.(btn.dataset.selectNode));
    });
    host.querySelectorAll?.('[data-open-modal]').forEach(btn => {
      btn.addEventListener('click', () => options.onOpenModal?.(btn.dataset.openModal));
    });
  }

  function createModalController(doc = global.document) {
    let modalEl = null;
    let currentGraph = null;
    let currentCallbacks = {};
    let currentTab = 'tree'; // 'tree' | 'matrix' | 'roadmap'
    let selectedNodeId = 'D1';
    let domainFilter = 'all';
    let zoom = 1;

    function ensureModal() {
      if (modalEl) return modalEl;
      if (!doc || typeof doc.createElement !== 'function') return null;
      modalEl = doc.createElement('div');
      modalEl.id = 's1-skill-modal';
      modalEl.className = 's1-skill-modal';
      modalEl.hidden = true;
      modalEl.innerHTML = `
        <div class="s1-skill-backdrop" data-close-skill></div>
        <div class="s1-skill-dialog" role="dialog" aria-modal="true" aria-label="StudyOne 技能树与学习路线">
          <header class="s1-skill-dialog-head">
            <div class="s1-skill-tabs" role="tablist">
              <button type="button" class="s1-tab-btn" data-tab="tree">🎮 游戏化技能树</button>
              <button type="button" class="s1-tab-btn" data-tab="matrix">📊 能力矩阵</button>
              <button type="button" class="s1-tab-btn" data-tab="roadmap">🗺️ 真实学习路线 &amp; 扩展</button>
            </div>
            <button type="button" class="s1-btn" data-close-skill>关闭</button>
          </header>
          <div class="s1-skill-dialog-body" id="s1-skill-modal-body"></div>
        </div>
      `;
      doc.body.appendChild(modalEl);
      modalEl.querySelectorAll('[data-close-skill]').forEach(el => {
        el.addEventListener('click', close);
      });
      modalEl.querySelectorAll('[data-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
          currentTab = btn.dataset.tab;
          render();
        });
      });
      doc.addEventListener('keydown', e => {
        if (e.key === 'Escape' && modalEl && !modalEl.hidden) close();
      });
      return modalEl;
    }

    function courseDisplayDomain(node) {
      const fallback = String(currentCallbacks.trackTitle || '').trim();
      const raw = String(node?.domain || '').trim();
      if (!raw || raw.toLowerCase() === 'course' || raw === '课程') return fallback || '当前课程';
      return raw;
    }

    function renderTreeTab(body) {
      const graph = currentGraph;
      const nodes = graph?.nodes || [];
      const edges = graph?.edges || [];
      const domains = graph?.domains || [];
      const isCourseGraph = nodes.some(n => isHashNodeId(n.id) || Boolean(n.lec_id)) || typeof currentCallbacks.onSaveRoadmap !== 'function';
      const byId = new Map(nodes.map(n => [n.id, n]));
      if (!byId.has(selectedNodeId) && nodes.length) selectedNodeId = nodes[0].id;
      const selected = byId.get(selectedNodeId);

      const layout = computeLayout(graph);
      const svgPaths = edges.map(edge => {
        const from = layout.positions.get(edge.from);
        const to = layout.positions.get(edge.to);
        if (!from || !to) return '';
        const x1 = from.x + from.w;
        const y1 = from.cy;
        const x2 = to.x;
        const y2 = to.cy;
        const dx = Math.max(36, Math.abs(x2 - x1) * 0.45);
        const d = x2 >= x1
          ? `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
          : `M ${from.cx} ${from.y + from.h} C ${from.cx} ${from.cy + 80}, ${to.cx} ${to.cy - 80}, ${to.cx} ${to.y}`;
        const related = edge.from === selectedNodeId || edge.to === selectedNodeId;
        const cls = `st-edge ${edge.unlocked ? 'is-unlocked' : 'is-locked'} ${related ? 'is-related' : ''}`;
        return `<path class="${cls}" d="${d}" fill="none" marker-end="url(#st-arrow-${edge.unlocked ? 'on' : 'off'})"/>`;
      }).join('');

      const colHeaders = layout.columns.map(col =>
        `<div class="st-col-head" style="left:${col.x}px;width:${layout.nodeW}px">
          <strong>${esc(col.title)}</strong>
        </div>`
      ).join('');

      const nodeCards = nodes.map(n => {
        const pos = layout.positions.get(n.id);
        if (!pos) return '';
        const meta = STATUS_META[n.status] || STATUS_META.locked;
        const color = DOMAIN_COLORS[n.domain_id] || '#64748b';
        const dimmed = domainFilter !== 'all' && n.domain_id !== domainFilter;
        const pct = Math.round((n.completed_count / Math.max(1, n.steps_total)) * 100);
        const showCode = !isHashNodeId(n.id);
        return `<button type="button" class="st-node-card ${meta.cls} ${n.id === selectedNodeId ? 'is-selected' : ''} ${dimmed ? 'is-dimmed' : ''}"
            data-pick-node="${esc(n.id)}"
            style="left:${pos.x}px;top:${pos.y}px;width:${pos.w}px;height:${pos.h}px;--node-accent:${color}">
          <div class="st-node-top">
            ${showCode ? `<span class="st-node-code">${esc(n.id)}</span>` : `<span class="st-node-code">${n.completed_count || 0}/${n.steps_total || 0} 步</span>`}
            <span class="st-node-badge">${meta.badge} ${esc(n.level === '待评估' ? meta.label : n.level)}</span>
          </div>
          <div class="st-node-title">${esc(n.title)}</div>
          <div class="st-node-bar"><span style="width:${pct}%"></span></div>
        </button>`;
      }).join('');

      const prereqChips = (selected?.prereq_ids || []).map(pid => {
        const pn = byId.get(pid);
        const ok = pn?.status === 'mastered';
        const label = isHashNodeId(pid) ? esc(pn?.title || '') : `${esc(pid)} ${esc(pn?.title || '')}`;
        return `<button type="button" class="s1-prereq-chip ${ok ? 'is-ok' : ''}" data-pick-node="${esc(pid)}">${ok ? '✅' : '○'} ${label}</button>`;
      }).join('') || '<span class="s1-muted">无硬性前置，可直接开启</span>';

      const inFocus = Boolean(selected?.in_focus);

      body.innerHTML = `
        <div class="st-toolbar">
          <div class="st-filters">
            ${isCourseGraph
              ? `<strong>${esc(currentCallbacks.trackTitle || courseDisplayDomain(nodes[0]))} · 课程知识顺序</strong>`
              : `<button type="button" class="s1-btn s1-btn-sm ${domainFilter === 'all' ? 's1-btn-primary' : ''}" data-domain="all">全部领域</button>
                 ${domains.map(d => `<button type="button" class="s1-btn s1-btn-sm ${domainFilter === d.id ? 's1-btn-primary' : ''}" data-domain="${esc(d.id)}">${esc(d.name)}</button>`).join('')}`}
          </div>
          <div class="st-zoom-controls">
            <button type="button" class="s1-btn s1-btn-sm" data-zoom="-0.15">−</button>
            <span>${Math.round(zoom * 100)}%</span>
            <button type="button" class="s1-btn s1-btn-sm" data-zoom="0.15">+</button>
            <button type="button" class="s1-btn s1-btn-sm" data-zoom="reset">重置</button>
          </div>
        </div>
        <div class="st-legend">
          <span><i class="st-dot st-mastered"></i> 已掌握</span>
          <span><i class="st-dot st-active"></i> 学习中</span>
          <span><i class="st-dot st-available"></i> 可解锁</span>
          <span><i class="st-dot st-locked"></i> 未解锁</span>
        </div>
        <div class="st-workspace">
          <div class="st-viewport">
            <div class="st-canvas" style="width:${layout.width}px;height:${layout.height}px;transform:scale(${zoom});transform-origin:0 0">
              ${colHeaders}
              <svg class="st-svg" width="${layout.width}" height="${layout.height}" viewBox="0 0 ${layout.width} ${layout.height}">
                <defs>
                  <marker id="st-arrow-on" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#10b981"/>
                  </marker>
                  <marker id="st-arrow-off" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8"/>
                  </marker>
                </defs>
                ${svgPaths}
              </svg>
              ${nodeCards}
            </div>
          </div>
          <aside class="st-detail">
            ${selected ? `
              <span class="st-detail-domain" style="background:${DOMAIN_COLORS[selected.domain_id] || '#64748b'}">${esc(isCourseGraph ? courseDisplayDomain(selected) : selected.domain)}${selected.stage_title ? ` · ${esc(selected.stage_title)}` : ''}</span>
              <h3>${esc(formatNodeHeading(selected))}</h3>
              <p class="st-detail-summary">${esc(selected.summary || '暂无简介')}</p>
              <div class="st-detail-kpis">
                <div><small>当前等级</small><strong>${esc(selected.level)}</strong></div>
                <div><small>独立程度</small><strong>${esc(selected.independence)}</strong></div>
                <div><small>目标深度</small><strong>${esc(selected.target_level)}</strong></div>
                <div><small>步骤进度</small><strong>${selected.completed_count}/${selected.steps_total}</strong></div>
              </div>
              <div class="st-detail-block">
                <label>前置依赖</label>
                <div class="st-prereq-list">${prereqChips}</div>
              </div>
              ${(selected.code_refs || []).length ? `<div class="st-detail-block">
                <label>关联源码</label>
                <div class="s1-muted" style="font-size:12px">${selected.code_refs.map(r => `<code>${esc(r)}</code>`).join(' ')}</div>
              </div>` : ''}
              <div class="st-detail-block">
                <label>验证任务</label>
                <p style="margin:4px 0 0;font-size:12.5px">${esc(selected.verification_task || '独立解释核心机制并完成换例验证')}</p>
              </div>
              ${((selected.review_dates || []).length || (selected.evidence || []).length) ? `<div class="st-detail-block">
                <label>复测与证据</label>
                ${(selected.review_dates || []).length ? `<p class="s1-muted" style="margin:4px 0 0;font-size:12px">${esc(selected.review_dates.join(' / '))}</p>` : ''}
                ${(selected.evidence || []).length ? `<ul class="st-evidence-list">${selected.evidence.slice(-4).map(ev => `<li>${esc(ev)}</li>`).join('')}</ul>` : ''}
              </div>` : ''}
              <div class="st-detail-actions">
                <button type="button" class="s1-btn s1-btn-primary" data-launch-node="${esc(selected.id)}">进入该节点学习 →</button>
                ${isCourseGraph ? '' : `<button type="button" class="s1-btn" data-toggle-focus="${esc(selected.id)}">${inFocus ? '移出 3 槽位聚焦' : '加入 3 槽位聚焦'}</button>`}
              </div>
            ` : '<p class="s1-muted">点击左侧技能树中任意节点查看详情。</p>'}
          </aside>
        </div>
      `;

      body.querySelectorAll('[data-domain]').forEach(btn => {
        btn.addEventListener('click', () => { domainFilter = btn.dataset.domain; render(); });
      });
      body.querySelectorAll('[data-zoom]').forEach(btn => {
        btn.addEventListener('click', () => {
          if (btn.dataset.zoom === 'reset') zoom = 1;
          else zoom = Math.min(1.4, Math.max(0.55, Number((zoom + Number(btn.dataset.zoom)).toFixed(2))));
          render();
        });
      });
      body.querySelectorAll('[data-pick-node]').forEach(btn => {
        btn.addEventListener('click', () => { selectedNodeId = btn.dataset.pickNode; render(); });
      });
      body.querySelectorAll('[data-launch-node]').forEach(btn => {
        btn.addEventListener('click', () => {
          const nid = btn.dataset.launchNode;
          close();
          currentCallbacks.onOpenNode?.(nid);
        });
      });
      body.querySelectorAll('[data-toggle-focus]').forEach(btn => {
        btn.addEventListener('click', async () => {
          const nid = btn.dataset.toggleFocus;
          const focus = [...(currentGraph?.roadmap?.focus_nodes || [])];
          const next = focus.includes(nid)
            ? focus.filter(x => x !== nid)
            : [...focus.slice(-2), nid];
          const updated = await currentCallbacks.onSaveRoadmap?.({ action: 'set_focus', focus_nodes: next });
          if (updated) { currentGraph = updated; render(); }
        });
      });
    }

    function renderMatrixTab(body) {
      const nodes = currentGraph?.nodes || [];
      body.innerHTML = `
        <div class="st-matrix-wrap">
          <table class="st-matrix-table">
            <thead>
              <tr><th>节点</th><th>领域</th><th>等级</th><th>独立程度</th><th>步骤进度</th><th>验证任务</th><th>操作</th></tr>
            </thead>
            <tbody>
              ${nodes.map(n => {
                const meta = STATUS_META[n.status] || STATUS_META.locked;
                const cellTitle = isHashNodeId(n.id)
                  ? `<strong>${esc(n.title)}</strong>`
                  : `<strong>${esc(n.id)}</strong> · ${esc(n.title)}`;
                return `<tr>
                  <td>${cellTitle}</td>
                  <td>${esc(isHashNodeId(n.id) ? courseDisplayDomain(n) : n.domain)}</td>
                  <td><span class="st-pill ${meta.cls}">${esc(n.level)}</span></td>
                  <td>${esc(n.independence)}</td>
                  <td>${n.completed_count}/${n.steps_total}</td>
                  <td class="st-matrix-task">${esc(n.verification_task || '—')}</td>
                  <td><button type="button" class="s1-btn s1-btn-sm" data-launch-node="${esc(n.id)}">学习</button></td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      `;
      body.querySelectorAll('[data-launch-node]').forEach(btn => {
        btn.addEventListener('click', () => {
          const nid = btn.dataset.launchNode;
          close();
          currentCallbacks.onOpenNode?.(nid);
        });
      });
    }

    function renderRoadmapTab(body) {
      const rm = currentGraph?.roadmap || {};
      const nodes = currentGraph?.nodes || [];
      const byId = new Map(nodes.map(n => [n.id, n]));
      const stages = rm.stages || [];
      const ns = rm.north_star || {
        title: '主线目标 · 冲刺具身智能 / AI 应用实习',
        note: '主线下分叉为多条相互独立的平行分支，按个人目标分别推进。',
      };
      const branches = Array.isArray(rm.branches) ? rm.branches : [];

      const stagesHtml = stages.map(st => {
        const items = (st.node_ids || []).map(id => byId.get(id)).filter(Boolean);
        return `<div class="st-stage-card">
          <div class="st-stage-card-head">
            <strong>${esc(st.title)}</strong>
            <span class="s1-muted">${items.filter(n => n.status === 'mastered').length}/${items.length} 已掌握</span>
          </div>
          <p style="margin:4px 0 6px;font-size:13px">${esc(st.goal || '')}</p>
          <p class="s1-muted" style="margin:0 0 8px;font-size:12px">退出证据：${esc(st.exit_criteria || '—')}</p>
          <div class="st-stage-chips">
            ${items.map(n => {
              const meta = STATUS_META[n.status] || STATUS_META.locked;
              const chipText = isHashNodeId(n.id) ? esc(n.title) : `${esc(n.id)} ${esc(n.title)}`;
              return `<button type="button" class="st-roadmap-node ${meta.cls}" data-launch-node="${esc(n.id)}">${meta.badge} ${chipText} (${esc(n.level)})</button>`;
            }).join('') || '<span class="s1-muted">暂无节点</span>'}
          </div>
        </div>`;
      }).join('');

      const branchesHtml = branches.map(br => {
        const actionLink = br.href && br.workspace !== 'code'
          ? `<a class="s1-btn s1-btn-sm" style="text-decoration:none" href="${esc(br.href)}">前往对应工作区 →</a>`
          : (br.uses_stages ? '<span class="st-pill st-active">当前工作区</span>' : '');
        const milestonesHtml = (br.milestones || []).length
          ? `<div class="st-tb-chapters">${br.milestones.map(m => `
              <div class="st-tb-ch">
                <strong>${esc(m.title)}</strong>
                <span>${esc(m.task || '')}</span>
              </div>`).join('')}</div>`
          : '';
        return `<section class="st-branch-card ${br.uses_stages ? 'is-engineering' : ''}">
          <div class="st-branch-head">
            <div>
              <span class="st-branch-tag">${esc(br.tag || '平行分支')}</span>
              <h4 style="margin:4px 0 2px">${esc(br.title)}</h4>
              <p class="s1-muted" style="margin:0;font-size:12.5px">${esc(br.summary || '')}</p>
            </div>
            ${actionLink}
          </div>
          ${milestonesHtml}
          ${br.uses_stages ? `<div class="st-stages-list" style="margin-top:10px">${stagesHtml}</div>` : ''}
        </section>`;
      }).join('');

      const editable = typeof currentCallbacks.onSaveRoadmap === 'function';
      const fallbackCourseBranch = (!branches.length && stages.length && !editable)
        ? `<section class="st-branch-card is-engineering">
            <div class="st-branch-head">
              <div>
                <span class="st-branch-tag">分支一</span>
                <h4 style="margin:4px 0 2px">${esc(courseDisplayDomain(nodes[0]))}</h4>
              </div>
              <span class="st-pill st-active">当前课程</span>
            </div>
            <div class="st-stages-list" style="margin-top:10px">${stagesHtml}</div>
          </section>`
        : '';

      const effectiveNs = rm.north_star || (!editable
        ? { title: '课内知识点学习', note: '' }
        : ns);

      body.innerHTML = `
        <div class="st-roadmap-layout${editable ? '' : ' is-readonly'}">
          <div class="st-roadmap-main">
            <div class="st-northstar-card">
              <div class="st-northstar-badge">🎯 总主线</div>
              <h3 style="margin:6px 0 4px">${esc(effectiveNs.title)}</h3>
              ${effectiveNs.note ? `<p class="s1-muted" style="margin:0;font-size:13px">${esc(effectiveNs.note)}</p>` : ''}
            </div>

            <div class="st-branch-connector">课程分支</div>

            <div class="st-branches-stack">
              ${branchesHtml || fallbackCourseBranch || `<div class="st-stages-list">${stagesHtml}</div>`}
            </div>
          </div>

          ${editable ? `<aside class="st-roadmap-forms">
            <form id="st-northstar-form" class="st-form-card">
              <h4>🎯 调整总主线目标</h4>
              <label class="s1-field">
                <span>主线目标</span>
                <input name="title" required maxlength="100" value="${esc(ns.title)}">
              </label>
              <label class="s1-field">
                <span>目标说明</span>
                <textarea name="note" rows="2" maxlength="300">${esc(ns.note || '')}</textarea>
              </label>
              <button type="submit" class="s1-btn">保存主线目标</button>
              <p class="s1-muted" id="st-ns-msg" style="margin:6px 0 0;font-size:12px"></p>
            </form>

            <form id="st-add-branch-form" class="st-form-card">
              <h4>+ 从主线追加新的平行分支</h4>
              <label class="s1-field">
                <span>分支名称</span>
                <input name="title" required maxlength="80" placeholder="如：分支三 · 具身智能论文精读 / 算法刷题">
              </label>
              <label class="s1-field">
                <span>关联工作区（可选）</span>
                <select name="workspace">
                  <option value="literature">文献阅读工作区 (/literature)</option>
                  <option value="books">技术书籍工作区 (/books)</option>
                  <option value="code">代码框架工作区 (/code)</option>
                  <option value="custom">独立方向（无绑定工作区）</option>
                </select>
              </label>
              <label class="s1-field">
                <span>分支说明</span>
                <input name="summary" maxlength="240" placeholder="该分支独立解决什么准备目标？">
              </label>
              <button type="submit" class="s1-btn">添加平行分支</button>
              <p class="s1-muted" id="st-add-branch-msg" style="margin:6px 0 0;font-size:12px"></p>
            </form>

            <form id="st-add-node-form" class="st-form-card">
              <h4>+ 给 StudyOne 代码分支添加知识点</h4>
              <label class="s1-field">
                <span>知识点标题</span>
                <input name="title" required maxlength="80" placeholder="如：ASR 常驻子进程与管道超时回收">
              </label>
              <label class="s1-field">
                <span>所属阶段</span>
                <select name="stage_id">
                  ${stages.map(st => `<option value="${esc(st.id)}">${esc(st.title)}</option>`).join('')}
                </select>
              </label>
              <label class="s1-field">
                <span>领域标签</span>
                <input name="domain" maxlength="40" placeholder="如：后端 / AI 应用 / 自定义方向" value="自定义方向">
              </label>
              <label class="s1-field">
                <span>前置节点 ID（可选，逗号分隔，如 D1,B1）</span>
                <input name="prereqs" maxlength="80" placeholder="例如：D1, B1">
              </label>
              <label class="s1-field">
                <span>学习目标简述</span>
                <textarea name="summary" rows="2" maxlength="300" placeholder="这个知识点解决什么实际开发问题？"></textarea>
              </label>
              <button type="submit" class="s1-btn s1-btn-primary">添加到路线与技能树</button>
              <p class="s1-muted" id="st-add-node-msg" style="margin:6px 0 0;font-size:12px"></p>
            </form>

            <form id="st-add-stage-form" class="st-form-card">
              <h4>+ 给 StudyOne 代码分支追加阶段</h4>
              <label class="s1-field">
                <span>阶段标题</span>
                <input name="title" required maxlength="80" placeholder="如：阶段六 · 本地多模态与语音服务架构">
              </label>
              <label class="s1-field">
                <span>阶段目标</span>
                <input name="goal" maxlength="200" placeholder="如：掌握子进程 IPC、队列限流与显存管理">
              </label>
              <button type="submit" class="s1-btn">创建阶段</button>
              <p class="s1-muted" id="st-add-stage-msg" style="margin:6px 0 0;font-size:12px"></p>
            </form>
          </aside>` : ''}
        </div>
      `;

      body.querySelectorAll('[data-launch-node]').forEach(btn => {
        btn.addEventListener('click', () => {
          const nid = btn.dataset.launchNode;
          close();
          currentCallbacks.onOpenNode?.(nid);
        });
      });

      body.querySelector('#st-northstar-form')?.addEventListener('submit', async e => {
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        const msgEl = body.querySelector('#st-ns-msg');
        try {
          const updated = await currentCallbacks.onSaveRoadmap?.({
            action: 'update_north_star',
            title: fd.get('title'),
            note: fd.get('note'),
          });
          if (updated) { currentGraph = updated; render(); }
        } catch (err) {
          if (msgEl) msgEl.textContent = '保存失败：' + (err.message || err);
        }
      });

      body.querySelector('#st-add-branch-form')?.addEventListener('submit', async e => {
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        const msgEl = body.querySelector('#st-add-branch-msg');
        try {
          const updated = await currentCallbacks.onSaveRoadmap?.({
            action: 'add_branch',
            title: fd.get('title'),
            target_workspace: fd.get('workspace'),
            summary: fd.get('summary'),
          });
          if (updated) { currentGraph = updated; render(); }
        } catch (err) {
          if (msgEl) msgEl.textContent = '添加失败：' + (err.message || err);
        }
      });

      body.querySelector('#st-add-node-form')?.addEventListener('submit', async e => {
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        const msgEl = body.querySelector('#st-add-node-msg');
        const prereqIds = String(fd.get('prereqs') || '').split(/[,，\s]+/).map(s => s.trim()).filter(Boolean);
        try {
          const updated = await currentCallbacks.onSaveRoadmap?.({
            action: 'add_node',
            title: fd.get('title'),
            stage_id: fd.get('stage_id'),
            domain: fd.get('domain'),
            summary: fd.get('summary'),
            prereq_ids: prereqIds,
          });
          if (updated) {
            currentGraph = updated;
            render();
          }
        } catch (err) {
          if (msgEl) msgEl.textContent = '添加失败：' + (err.message || err);
        }
      });

      body.querySelector('#st-add-stage-form')?.addEventListener('submit', async e => {
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        const msgEl = body.querySelector('#st-add-stage-msg');
        try {
          const updated = await currentCallbacks.onSaveRoadmap?.({
            action: 'add_stage',
            title: fd.get('title'),
            goal: fd.get('goal'),
          });
          if (updated) {
            currentGraph = updated;
            render();
          }
        } catch (err) {
          if (msgEl) msgEl.textContent = '创建失败：' + (err.message || err);
        }
      });
    }

    function render() {
      const m = ensureModal();
      if (!m || !currentGraph) return;
      m.querySelectorAll('[data-tab]').forEach(btn => {
        btn.setAttribute('aria-selected', btn.dataset.tab === currentTab ? 'true' : 'false');
      });
      const body = m.querySelector('#s1-skill-modal-body');
      if (!body) return;
      if (currentTab === 'tree') renderTreeTab(body);
      else if (currentTab === 'matrix') renderMatrixTab(body);
      else renderRoadmapTab(body);
    }

    function open(graph, options = {}) {
      currentGraph = graph;
      currentCallbacks = options;
      if (options.tab) currentTab = options.tab;
      if (options.selectedNodeId) selectedNodeId = options.selectedNodeId;
      const m = ensureModal();
      if (!m) return;
      m.hidden = false;
      render();
    }

    function updateGraph(graph) {
      currentGraph = graph;
      if (modalEl && !modalEl.hidden) render();
    }

    function close() {
      if (modalEl) modalEl.hidden = true;
    }

    return { open, close, updateGraph };
  }

  global.StudyOneSkillTree = {
    isHashNodeId,
    computeLayout,
    renderSidebarTree,
    createModalController,
    DOMAIN_COLORS,
    STATUS_META,
  };
})(globalThis);
