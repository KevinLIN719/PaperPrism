/* StudyOne workspace bridge for Literature & Technical Books reader workspaces */
(function (global) {
  'use strict';

  const DOC_ROUTES = {
    '/api/papers': 'documents',
    '/api/paper/delete': 'delete',
    '/api/open': 'open',
    '/api/store': 'store',
    '/api/parse': 'parse',
    '/api/jump1': 'jump1',
    '/api/annotate': 'annotate',
    '/api/discussion': 'discussion',
    '/api/ask-check': 'ask-check',
    '/api/claim-check': 'claim-check',
    '/api/explain': 'explain',
    '/api/figure-catalogue': 'figure-catalogue',
    '/api/table-read': 'table-read',
    '/api/table-region': 'table-region',
    '/api/equation-read': 'equation-read',
    '/api/repro': 'repro',
    '/api/compare': 'compare',
    '/api/zhihu': 'zhihu',
    '/api/upload': 'upload',
    '/api/export-notes': 'export-notes',
  };

  function detectWorkspace(loc = global.location) {
    if (!loc) return 'literature';
    const pathname = String(loc.pathname || '').toLowerCase();
    if (pathname === '/books' || pathname.startsWith('/books/')) return 'books';
    try {
      const qs = new URLSearchParams(loc.search || '');
      if (qs.get('workspace') === 'books') return 'books';
    } catch { /* ignore */ }
    return 'literature';
  }

  function initialDocId(loc = global.location) {
    try {
      const val = new URLSearchParams(loc?.search || '').get('doc');
      return val ? val.trim() : '';
    } catch {
      return '';
    }
  }

  const workspace = detectWorkspace();
  const pathToDocId = new Map();
  const docIdToPath = new Map();
  let bridgeInstalled = false;

  function storageKey(feature, id = '') {
    const suffix = id ? ':' + id : '';
    return `studyone:${workspace}:${feature}${suffix}`;
  }

  function apiUrl(url) {
    if (typeof url !== 'string') return url;
    const [base, query] = url.split('?', 2);
    const mapped = DOC_ROUTES[base];
    if (!mapped) return url;
    if (!query) return `/api/workspaces/${workspace}/${mapped}`;
    const clean = typeof global.URLSearchParams === 'function'
      ? (() => { const p = new global.URLSearchParams(query); p.delete('workspace'); return p.toString(); })()
      : query.split('&').filter(part => part && part.split('=')[0] !== 'workspace').join('&');
    return `/api/workspaces/${workspace}/${mapped}` + (clean ? '?' + clean : '');
  }

  function rememberDocument(item) {
    if (!item || !item.doc_id) return;
    if (item.path) pathToDocId.set(item.path, item.doc_id);
    docIdToPath.set(item.doc_id, item.path || item.doc_id);
  }

  function resolveDocId(path, sha) {
    if (sha) return sha;
    if (path && pathToDocId.has(path)) return pathToDocId.get(path);
    return '';
  }

  function pdfUrl(path, sha) {
    const docId = resolveDocId(path, sha);
    if (docId) return `/api/workspaces/${workspace}/pdf/${encodeURIComponent(docId)}`;
    if (workspace === 'books') {
      throw new Error('当前书籍尚未绑定工作区文档 ID，拒绝回退旧库 PDF 路径');
    }
    const rel = String(path || '').replace(/^papers\//, '').split('/').map(encodeURIComponent).join('/');
    return '/pdf/' + rel;
  }

  function installFetchBridge() {
    if (bridgeInstalled || typeof global.fetch !== 'function') return;
    bridgeInstalled = true;
    const nativeFetch = global.fetch.bind(global);
    global.fetch = async function studyOneFetch(input, init) {
      const rawUrl = typeof input === 'string' ? input : input?.url;
      const rewritten = typeof rawUrl === 'string' ? apiUrl(rawUrl) : rawUrl;
      const nextInput = (typeof input === 'string' || !rewritten || rewritten === rawUrl)
        ? (rewritten || input)
        : new Request(rewritten, input);

      const response = await nativeFetch(nextInput, init);
      if (typeof rawUrl === 'string' && rawUrl.split('?')[0] === '/api/papers' && response.ok) {
        const clone = response.clone();
        const data = await clone.json().catch(() => null);
        if (data && Array.isArray(data.documents)) {
          data.documents.forEach(rememberDocument);
          const compat = { ...data, papers: data.documents };
          return new Response(JSON.stringify(compat), {
            status: response.status,
            statusText: response.statusText,
            headers: { 'Content-Type': 'application/json; charset=utf-8' },
          });
        }
      }
      if (typeof rawUrl === 'string' && rawUrl.split('?')[0] === '/api/upload' && response.ok) {
        const clone = response.clone();
        const data = await clone.json().catch(() => null);
        if (data?.doc_id) rememberDocument(data);
      }
      return response;
    };
  }

  function mountWorkspaceChrome() {
    const doc = global.document;
    if (!doc?.body) return;
    doc.body.dataset.workspace = workspace;
    doc.title = workspace === 'books' ? 'StudyOne · 技术书籍学习' : 'StudyOne · 文献阅读';

    const brandSummary = doc.querySelector('#brand-menu > summary');
    if (brandSummary) {
      brandSummary.setAttribute('aria-label', 'StudyOne 菜单');
      brandSummary.innerHTML = 'StudyOne <span aria-hidden="true">⌄</span>';
    }

    const menuPanel = doc.getElementById('brand-menu-panel');
    if (menuPanel && !doc.getElementById('s1-menu-legacy')) {
      const legacyBtn = doc.createElement('button');
      legacyBtn.id = 's1-menu-legacy';
      legacyBtn.type = 'button';
      legacyBtn.textContent = '从旧库复制';
      legacyBtn.title = '浏览旧版书库并按需复制到当前工作区';
      legacyBtn.onclick = () => {
        global.StudyOneShell?.openLegacyImporter?.(workspace, () => {
          if (typeof global.loadList === 'function') void global.loadList();
        });
      };
      const tasksBtn = doc.createElement('button');
      tasksBtn.id = 's1-menu-tasks';
      tasksBtn.type = 'button';
      tasksBtn.textContent = '后台任务';
      tasksBtn.title = '查看或取消按工作区隔离的后台任务';
      tasksBtn.onclick = () => global.StudyOneShell?.openTaskDrawer?.(workspace);
      menuPanel.prepend(tasksBtn);
      menuPanel.prepend(legacyBtn);
    }

    const bar = doc.getElementById('bar');
    if (bar && !doc.getElementById('s1-ws-switcher')) {
      const switcher = doc.createElement('nav');
      switcher.id = 's1-ws-switcher';
      switcher.className = 's1-reader-nav';
      switcher.setAttribute('aria-label', 'StudyOne 工作区切换');
      switcher.innerHTML = `
        <a href="/" class="s1-rnav-link" title="返回 StudyOne 首页">首页</a>
        <a href="/literature" class="s1-rnav-link"${workspace === 'literature' ? ' aria-current="page"' : ''}>文献</a>
        <a href="/books" class="s1-rnav-link"${workspace === 'books' ? ' aria-current="page"' : ''}>书籍</a>
        <a href="/code" class="s1-rnav-link">代码</a>`;
      const brandMenu = doc.getElementById('brand-menu');
      if (brandMenu) brandMenu.after(switcher);
      else bar.prepend(switcher);
      const oldTutorLink = bar.querySelector('a[href="/study.html"]');
      if (oldTutorLink) oldTutorLink.hidden = true;
    }

    const pickEl = doc.getElementById('pick');
    if (pickEl && !pickEl.dataset?.s1TitleSync) {
      if (pickEl.dataset) pickEl.dataset.s1TitleSync = '1';
      const syncPickTitle = () => {
        const opt = pickEl.options?.[pickEl.selectedIndex];
        pickEl.title = opt ? opt.textContent : '';
      };
      pickEl.addEventListener?.('change', syncPickTitle);
      if (typeof global.MutationObserver === 'function') {
        new global.MutationObserver(syncPickTitle).observe(pickEl, { childList: true, subtree: true });
      }
      syncPickTitle();
    }

    const setBtn = doc.getElementById('setbtn');
    if (setBtn && global.StudyOneSettings?.open && !setBtn.onclick) {
      setBtn.onclick = () => global.StudyOneSettings.open({
        onSaved: info => {
          if (global.state && info) {
            const eff = info.effective_text || {};
            global.state.modelName = eff.model || info.model || '';
            if (typeof global.refreshStats === 'function') global.refreshStats();
          }
        },
      });
    }
  }

  global.StudyOneWorkspace = {
    workspace,
    isBooks: () => workspace === 'books',
    isLiterature: () => workspace === 'literature',
    detectWorkspace,
    initialDocId,
    storageKey,
    apiUrl,
    rememberDocument,
    resolveDocId,
    pdfUrl,
    installFetchBridge,
    mountWorkspaceChrome,
    _docIdToPath: docIdToPath,
  };
})(globalThis);
