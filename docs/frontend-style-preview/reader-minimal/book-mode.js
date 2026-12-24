/* The book workspace uses only the open PDF and browser-local study progress. */
const BookMode = (() => {
  'use strict';

  let view, session;
  const outlineLead = 0.025;

  function cleanText(value) {
    return typeof value === 'string' ? value.replace(/\u00ad/g, '').replace(/\s+/g, ' ').trim() : '';
  }

  function validPage(value, count) {
    const page = Number(value);
    return Number.isInteger(page) && page > 0 && page <= count ? page : null;
  }

  function makeOutline(rows, count) {
    const roots = [], stack = [];
    rows.forEach((row, index) => {
      const title = cleanText(row?.title);
      if (!title) return;
      const level = Math.max(1, Number(row.level) || 1);
      while (stack.length && stack.at(-1).level >= level) stack.pop();
      const page = validPage(row.page, count);
      const node = { title, level, page, id: String(index), children: [] };
      (stack.at(-1)?.children || roots).push(node);
      stack.push(node);
    });

    function prune(nodes) {
      return nodes.filter(node => {
        node.children = prune(node.children);
        node.page ??= node.children[0]?.page;
        return Boolean(node.page);
      });
    }

    return prune(roots);
  }

  async function pdfOutline(doc) {
    async function resolvePage(destination) {
      try {
        const target = typeof destination === 'string' ? await doc.getDestination(destination) : destination;
        if (!Array.isArray(target) || target[0] == null) return null;
        const page = Number.isInteger(target[0]) ? target[0] : await doc.getPageIndex(target[0]);
        return page + 1;
      } catch { return null; }
    }

    async function visit(items, level) {
      if (!Array.isArray(items)) return [];
      const list = [];
      for (const item of items) {
        list.push({ title: item.title, level, page: await resolvePage(item.dest) });
        list.push(...await visit(item.items, level + 1));
      }
      return list;
    }

    try { return await visit(await doc.getOutline(), 1); }
    catch { return []; }
  }

  function fallbackOutline(paragraphs, count) {
    const headings = paragraphs.filter(p => p?.kind === 'heading').map(p => {
      const title = cleanText(p.text);
      const numbered = title.match(/^\d+(?:\.\d+)+(?:\s|[\u4e00-\u9fff])/);
      const level = numbered ? numbered[0].split('.').length : 1;
      return { title, page: p.page, level };
    });
    return makeOutline(headings, count);
  }

  const chapterTitle = /^(?:chapter\s+\d+\b|第\s*[\d一二三四五六七八九十百〇零两]+\s*章)/i;
  const partTitle = /^(?:part\s+[\divxlcdm]+\b|第\s*[\d一二三四五六七八九十百〇零两]+\s*[篇编部])/i;
  const referenceTitle = /^(?:封[面底]|书名|版权|目录|序言|前言|译者序|索引|附录|参考文献|(?:部分)?习题(?:的)?[答解]|(?:front |back )?cover\b|(?:title|copyright)(?: page)?$|(?:table of )?contents\b|preface\b|foreword\b|appendi[xc]|index\b|bibliography\b|references\b|(?:solutions?|answers?)\b)/i;
  const introTitle = /^(?:引言|绪论|概述|导言|introduction\b|overview\b)/i;
  const exerciseTitle = /^(?:课后|本章)?(?:习题|练习|编程|思考题|自测|MATLAB\s*(?:练习|习题|编程|exercises?\b)|(?:programming )?(?:exercises?|problems?|assignments?)\b)/i;

  function topicTitle(title) {
    return title.replace(/^\d+(?:[.．]\d+)+(?:[.．])?\s*/, '');
  }

  function studyChapters(roots) {
    return roots.flatMap(node => node.children.length &&
      (partTitle.test(node.title) || node.children.some(child => chapterTitle.test(child.title)))
      ? studyChapters(node.children) : referenceTitle.test(node.title) ? [] : [node]);
  }

  function mainChapters(roots) {
    const candidates = studyChapters(roots);
    const explicit = candidates.filter(node => chapterTitle.test(node.title));
    return explicit.length >= 3 ? explicit : candidates;
  }

  function detectedBook(metadata) {
    if (!Array.isArray(metadata)) return false;
    const chapters = studyChapters(makeOutline(metadata, Infinity)).filter(node => chapterTitle.test(node.title));
    return chapters.length >= 3 && chapters.filter(node => node.children.length).length >= 2;
  }

  function sectionsOf(chapter, page, top) {
    const sections = [];
    let branch = chapter;
    while (branch) {
      sections.push(branch);
      branch = currentNode(branch.children, page, top);
    }
    return sections;
  }

  function currentNode(nodes, page, top = null) {
    let best;
    for (const node of nodes) {
      if (node.page > page || (node.page === page && top != null && node.top != null && node.top > top)) continue;
      if (!best || node.page > best.page || (node.page === best.page &&
        (node.page < page || (node.top != null && top != null && node.top <= top)))) best = node;
    }
    return best;
  }

  function chapterExcerpt(chapter, chapters, paras, count) {
    const nextChapter = chapters.find(other => other !== chapter && other.page > chapter.page);
    const intro = chapter.children.find(node => introTitle.test(topicTitle(node.title)));
    const start = intro?.page || chapter.page;
    const boundary = Math.min(nextChapter?.page || count + 1,
      ...chapter.children.filter(node => node.page > start).map(node => node.page));
    const window = paras.filter(p => validPage(p?.page, count) &&
      p.page >= start && p.page < Math.min(start + 4, boundary));
    const introHeading = intro && window.findIndex(p => Number(p.page) === start &&
      /^(?:\d+(?:[.．，、]\d+)*\s*)?(?:引言|绪论|概述|导言|introduction|overview)$/i.test(cleanText(p.text).replace(/\s*(?=\p{Script=Han})/gu, '')));
    const excerpt = window.slice(start === intro?.page && introHeading >= 0 ? introHeading + 1 : 0).find(p => {
      if (p.kind !== 'body' || p.selectable === false) return false;
      const text = cleanText(p.text);
      return text.length >= 45 && /[。！？!?]|\.(?:\s|$)/.test(text) &&
        !/^(?:图\s*\d|表\s*\d|Fig(?:ure)?\.?\s*\d|Table\s*\d)/i.test(text);
    });
    if (!excerpt) return null;
    const text = cleanText(excerpt.text);
    const characters = Array.from(text);
    return {
      page: Number(excerpt.page), top: excerpt.rects?.[0]?.bbox?.[1],
      text: characters.length > 280 ? `${characters.slice(0, 280).join('')}…` : text,
    };
  }

  function element(name, text = '', className = '') {
    const node = document.createElement(name);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function jump(page, text, className = 'book-jump', offset = 0) {
    const button = element('button', text, className);
    button.type = 'button';
    button.onclick = () => gotoPage(page, offset);
    return button;
  }

  function outlineLink(node) {
    const height = state.sizes?.[node.page]?.[1];
    const offset = height && node.top != null ? Math.max(0, node.top / height - outlineLead) : 0;
    const link = jump(node.page, '', 'book-entry', offset);
    link.append(element('span', node.title), element('span', `第 ${node.page} 页`, 'book-page-label'));
    return link;
  }

  function read(key) {
    try { return JSON.parse(localStorage.getItem(key)); }
    catch { return null; }
  }

  function save() {
    const payload = {
      mode: session.mode,
      completed: [...session.completed],
      recaps: session.recaps || {},
    };
    let ok = false;
    try {
      localStorage.setItem(session.key, JSON.stringify(payload));
      ok = true;
    } catch { ok = false; }
    if (globalThis.StudyOneWorkspace?.isBooks?.() && typeof saveStore === 'function' && state?.path) {
      void saveStore({ book_progress: payload }, state.path);
    }
    return ok;
  }

  function active() { return session?.mode === 'book'; }
  function scan() { return Boolean(session?.scan); }

  function applyMode() {
    if (!view) return;
    document.body.classList.toggle('book-mode', active());
    view.mode.hidden = !session;
    view.mode.value = session?.mode || 'standard';
    view.overview.hidden = view.route.hidden = !active();
  }

  function reset() {
    session = undefined;
    applyMode();
    view?.overview.replaceChildren();
    view?.route.replaceChildren();
  }

  function sanitizeRecaps(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
    const out = {};
    for (const [k, v] of Object.entries(raw)) {
      if (typeof k !== 'string' || !v || typeof v !== 'object') continue;
      const pages = Array.isArray(v.evidence_pages)
        ? [...new Set(v.evidence_pages.map(Number).filter(n => Number.isInteger(n) && n > 0))].sort((a, b) => a - b)
        : [];
      out[k] = {
        summary: typeof v.summary === 'string' ? v.summary.slice(0, 6000) : '',
        recap: typeof v.recap === 'string' ? v.recap.slice(0, 8000) : '',
        evidence_pages: pages.slice(0, 30),
        updated_at: Number(v.updated_at) || 0,
      };
    }
    return out;
  }

  function prepare(path, parse = {}, persisted = null) {
    const ws = globalThis.StudyOneWorkspace;
    const key = ws ? ws.storageKey('book', state.sha || path) : `paperprism-book:${state.sha || path}`;
    const stored = persisted && typeof persisted === 'object' ? persisted : read(key);
    const scanned = Boolean(parse.ocr_book || parse.reading_mode === 'scan');
    const forceBook = Boolean(ws?.isBooks?.());
    const forceLiterature = Boolean(ws && ws.workspace === 'literature');
    session = {
      key, parse, scan: scanned, ready: false,
      mode: forceLiterature ? 'standard' : (['book', 'standard'].includes(stored?.mode) ? stored.mode :
        (forceBook || scanned || parse.reading_mode === 'book' || detectedBook(parse.book_outline) ? 'book' : 'standard')),
      completed: new Set(Array.isArray(stored?.completed) ? stored.completed.filter(id => typeof id === 'string') : []),
      recaps: sanitizeRecaps(stored?.recaps),
    };
    applyMode();
  }

  function init() {
    if (view) return;
    const summaryPane = document.getElementById('sumpane');
    const routePane = document.getElementById('routepane');
    const toolbar = document.getElementById('bar-meta');
    if (!summaryPane || !routePane || !toolbar) return;

    const mode = element('select');
    mode.id = 'book-mode-select';
    mode.setAttribute('aria-label', '当前文档的阅读模式');
    mode.title = '当前文档的阅读模式';
    if (globalThis.StudyOneWorkspace?.workspace === 'literature' || document.body?.dataset?.workspace === 'literature') {
      mode.hidden = true;
    }
    for (const [value, title] of [['standard', '标准阅读'], ['book', '技术书籍']]) {
      const option = element('option', title);
      option.value = value;
      mode.append(option);
    }
    mode.onchange = () => {
      if (!session || !['book', 'standard'].includes(mode.value)) return;
      session.mode = mode.value;
      save();
      applyMode();
      document.dispatchEvent(new CustomEvent('bookmodechange', { detail: { active: active() } }));
      if (session.ready) void render();
    };
    toolbar.before(mode);
    const overview = element('section', '', 'book-reader');
    const route = element('section', '', 'book-reader');
    summaryPane.append(overview);
    routePane.append(route);
    view = { mode, overview, route };
    applyMode();
  }

  function chapterKey(node) {
    return JSON.stringify([node.page, node.title]);
  }

  function completed(node) {
    return session.completed.has(chapterKey(node));
  }

  function progressLabel() {
    const chapters = session.catalog.study;
    return `${chapters.filter(completed).length} / ${chapters.length} 章已完成`;
  }

  function renderExcerpt(excerpt, label = '章首原文摘录') {
    const quote = element('figure', '', 'book-excerpt');
    const caption = element('figcaption', label);
    const height = state.sizes?.[excerpt.page]?.[1];
    const offset = height && Number.isFinite(excerpt.top) ? Math.max(0, excerpt.top / height - 0.07) : 0;
    caption.append(jump(excerpt.page, `第 ${excerpt.page} 页`, 'book-jump', offset));
    quote.append(caption, element('blockquote', excerpt.text));
    return quote;
  }

  function renderChapter(node) {
    const chapter = element('div', '', 'book-card');
    const title = element('h4', node.title);
    chapter.append(title, jump(node.page, `从第 ${node.page} 页开始`));

    const excerpt = chapterExcerpt(node, session.catalog.study, state.paras, state.doc.numPages);
    if (excerpt) chapter.append(renderExcerpt(excerpt));

    if (node.children.length) {
      const topics = element('ul', '', 'book-topics');
      for (const topic of node.children.slice(0, 4)) {
        const item = element('li');
        const link = outlineLink(topic);
        view.topicLinks.set(topic.id, link);
        item.append(link);
        topics.append(item);
      }
      chapter.append(element('h5', '从本章小节开始'), topics);
    }

    const study = element('details', '', 'book-study');
    study.append(element('summary', '学习目标与章后自测'));
    const topics = node.children.map(child => topicTitle(child.title)).filter(title =>
      !introTitle.test(title) && !referenceTitle.test(title) && !exerciseTitle.test(title) &&
      !/^(?:小结|总结|结语|summary\b|conclusions?\b)/i.test(title));
    if (topics.length) {
      study.append(element('p', `学习目标 · 能用自己的话解释「${topics[0]}」，并用本章的一个例子说明。`));
      const question = topics.length > 1
        ? `合上原文，能说出「${topics[0]}」和「${topics[1]}」之间的联系吗？再翻回两节核对。`
        : `合上原文，能从「${topics[0]}」复述一个例子，并指出它依赖的条件吗？`;
      study.append(element('p', question));
    } else {
      study.append(element('p', `学完「${node.title}」后，试着复述一个有原文依据的例子，并标出它的所在页。`));
    }
    chapter.append(study);
    chapter.append(renderChapterRecap(node));
    const exercises = node.children.filter(child => exerciseTitle.test(topicTitle(child.title)));
    if (exercises.length) {
      const practice = element('ul', '', 'book-topics');
      for (const exercise of exercises) {
        const item = element('li');
        item.append(outlineLink(exercise));
        practice.append(item);
      }
      chapter.append(element('h5', '本章练习'), practice);
    }
    return chapter;
  }

  function chapterEndPage(node) {
    const studyList = session?.catalog?.study || [];
    const next = studyList.find(other => other !== node && other.page > node.page);
    return next ? next.page - 1 : (state?.doc?.numPages || node.page);
  }

  function getChapterRecap(node) {
    const key = chapterKey(node);
    const existing = session?.recaps?.[key];
    return existing || { summary: '', recap: '', evidence_pages: [node.page], updated_at: 0 };
  }

  function saveChapterRecap(node, update) {
    const key = chapterKey(node);
    const prev = getChapterRecap(node);
    const pages = Array.isArray(update.evidence_pages)
      ? [...new Set(update.evidence_pages.map(Number).filter(n => Number.isInteger(n) && n > 0))].sort((a, b) => a - b)
      : prev.evidence_pages;
    session.recaps = session.recaps || {};
    session.recaps[key] = {
      summary: typeof update.summary === 'string' ? update.summary.slice(0, 6000) : prev.summary,
      recap: typeof update.recap === 'string' ? update.recap.slice(0, 8000) : prev.recap,
      evidence_pages: pages.length ? pages.slice(0, 30) : [node.page],
      updated_at: Date.now(),
    };
    return save();
  }

  function renderChapterRecap(node) {
    const box = element('section', '', 'book-recap-card');
    const data = getChapterRecap(node);
    const startP = node.page;
    const endP = chapterEndPage(node);

    // Auto-discover evidence pages from notes/entries within this chapter range
    const discovered = new Set(data.evidence_pages && data.evidence_pages.length ? data.evidence_pages : [startP]);
    for (const item of [...(state?.notes || []), ...(state?.entries || [])]) {
      const p = Number(item?.page);
      if (Number.isInteger(p) && p >= startP && p <= endP) discovered.add(p);
    }
    let evidencePages = [...discovered].sort((a, b) => a - b);

    const head = element('div', '', 'book-recap-head');
    head.append(element('strong', '本章小结与复述'));
    const stat = element('small', data.updated_at ? '已保存' : '', 'book-save-status');
    stat.setAttribute('role', 'status');
    head.append(stat);
    box.append(head);

    const evRow = element('div', '', 'book-recap-evidence');
    function renderEvidenceChips() {
      evRow.replaceChildren(element('span', '原文证据页：', 'book-recap-label'));
      for (const p of evidencePages) {
        evRow.append(jump(p, `第 ${p} 页`, 'book-ev-chip'));
      }
      const pinBtn = element('button', '+ 标记当前页', 'book-ev-add');
      pinBtn.type = 'button';
      pinBtn.onclick = () => {
        const cur = typeof currentReadingPage === 'function' ? currentReadingPage() : startP;
        if (Number.isInteger(cur) && cur > 0 && !evidencePages.includes(cur)) {
          evidencePages = [...evidencePages, cur].sort((a, b) => a - b);
          renderEvidenceChips();
          stat.textContent = `已标记第 ${cur} 页（点击保存持久化）`;
        }
      };
      evRow.append(pinBtn);
    }
    renderEvidenceChips();
    box.append(evRow);

    const sumLabel = element('label', '核心概念 / 公式小结', 'book-recap-field');
    const sumInput = element('textarea');
    sumInput.id = 's1-chapter-summary-text';
    sumInput.rows = 3;
    sumInput.placeholder = '记录核心概念与公式…';
    sumInput.value = data.summary || '';
    sumLabel.append(sumInput);
    box.append(sumLabel);

    const recapLabel = element('label', '闭卷复述', 'book-recap-field');
    const voiceSlot = element('div', '', 'book-recap-voice-slot');
    const recapInput = element('textarea');
    recapInput.id = 's1-chapter-recap-text';
    recapInput.rows = 4;
    recapInput.placeholder = '用自己的话复述本章主线…';
    recapInput.value = data.recap || '';
    recapLabel.append(voiceSlot, recapInput);
    box.append(recapLabel);

    if (globalThis.StudyOneVoice?.attach) {
      const chWords = [node.title, ...node.children.slice(0, 8).map(c => topicTitle(c.title))].filter(Boolean);
      globalThis.StudyOneVoice.attach({
        slot: voiceSlot,
        target: recapInput,
        compact: true,
        getHotwords: () => chWords.slice(0, 16),
      });
    }

    const actions = element('div', '', 'book-recap-actions');
    const saveBtn = element('button', '保存本章小结', 'book-jump');
    saveBtn.type = 'button';
    saveBtn.onclick = () => {
      const ok = saveChapterRecap(node, {
        summary: sumInput.value,
        recap: recapInput.value,
        evidence_pages: evidencePages,
      });
      stat.textContent = ok ? '✓ 本章小结与证据页已保存' : '保存失败';
    };

    const doneBtn = element('button', completed(node) ? '✓ 已完成本章' : '保存并完成本章', 'book-jump book-recap-done');
    doneBtn.type = 'button';
    doneBtn.onclick = () => {
      session.completed.add(chapterKey(node));
      const ok = saveChapterRecap(node, {
        summary: sumInput.value,
        recap: recapInput.value,
        evidence_pages: evidencePages,
      });
      doneBtn.textContent = '✓ 已完成本章';
      stat.textContent = ok ? '✓ 已保存并标记本章完成' : '保存失败';
      if (view?.progressLabel) updateRouteProgress(node);
    };
    actions.append(saveBtn, doneBtn);
    box.append(actions);
    return box;
  }

  function renderBookOverview(chapters) {
    const first = chapters[0];
    const card = element('div', '', 'book-card');
    card.append(element('h4', '全书概览'), element('p', `${chapters.length} 个正文章节 · ${state.doc.numPages} 页 PDF`));
    if (first) {
      const excerpt = chapterExcerpt(first, chapters, state.paras, state.doc.numPages);
      if (excerpt) card.append(renderExcerpt(excerpt, `首章原文摘录 · ${first.title}`));
      const list = element('ul', '', 'book-topics');
      for (const node of chapters.slice(0, 3)) {
        const item = element('li');
        item.append(outlineLink(node));
        list.append(item);
      }
      card.append(element('h5', '开始阅读'), list);
    }
    return card;
  }

  function renderTOC(chapters) {
    const links = new Map(), details = new Map();
    const tracked = new Set(session.catalog.study);
    const hasChapter = node => tracked.has(node) || node.children.some(hasChapter);
    const reference = chapters.filter(node => !hasChapter(node));
    const firstPage = session.catalog.study[0]?.page || 1;
    function list(nodes, top = false) {
      const toc = element('ul', '', top ? 'book-toc' : 'book-toc-nested');
      for (const node of nodes) {
        const item = element('li');
        const row = element('div', '', 'book-toc-row');
        const link = outlineLink(node);
        links.set(node.id, link);
        row.append(link);
        item.append(row);
        if (node.children.length) {
          const group = element('details');
          group.append(element('summary', `小节（${node.children.length}）`), list(node.children));
          details.set(node.id, group);
          item.append(group);
        }
        if (tracked.has(node)) {
          const input = element('input');
          input.type = 'checkbox';
          input.checked = completed(node);
          input.setAttribute('aria-label', `${node.title}已完成`);
          const choice = element('label', '已完成', 'book-complete');
          const status = element('small', '', 'book-save-status');
          status.setAttribute('role', 'status');
          input.onchange = () => {
            const key = chapterKey(node);
            if (input.checked) session.completed.add(key);
            else session.completed.delete(key);
            status.textContent = save() ? '' : '浏览器无法保存进度';
            updateRouteProgress(view.currentChapter);
          };
          choice.prepend(input);
          row.append(choice);
          item.append(status);
        }
        toc.append(item);
      }
      return toc;
    }
    const front = reference.filter(node => node.page < firstPage);
    const back = reference.filter(node => node.page >= firstPage);
    function references(nodes, title) {
      if (!nodes.length) return [];
      const drawer = element('details', '', 'book-reference');
      drawer.append(element('summary', title), list(nodes));
      return [drawer];
    }
    return { toc: [...references(front, '前置资料'), list(chapters.filter(node => !reference.includes(node)), true),
      ...references(back, '附录与索引')], links, details };
  }

  function pageForm(count) {
    const form = element('form', '', 'book-page-form');
    const label = element('label', '跳到 PDF 页码');
    const input = element('input');
    input.type = 'number';
    input.min = '1';
    input.max = count;
    input.step = '1';
    input.required = true;
    label.append(input);
    const submit = element('button', '跳转');
    submit.type = 'submit';
    form.append(label, submit);
    form.onsubmit = event => {
      event.preventDefault();
      const page = validPage(input.value, count);
      if (page) gotoPage(page);
    };
    return form;
  }

  function showCatalog(catalog, count) {
    const { chapters, source } = catalog;
    view.position = element('p', '', 'book-position');
    view.chapter = element('div');
    view.progress = element('div', '', 'book-route-progress');
    view.progressLabel = element('p', '', 'book-position');
    view.progressChapter = element('strong');
    view.progressLocate = element('button', '在目录定位');
    view.progressLocate.type = 'button';
    view.progress.append(view.progressLabel, view.progressChapter, view.progressLocate);
    view.overview.replaceChildren(element('h3', '当前阅读'), view.position, view.chapter);
    view.route.replaceChildren(element('h3', '章节路线'));
    view.current = null;
    view.currentChapter = undefined;
    view.links = new Map();
    view.topicLinks = new Map();
    if (chapters.length) {
      updateRouteProgress(null);
      const { toc, links, details } = renderTOC(chapters);
      view.links = links;
      view.details = details;
      view.route.append(view.progress, ...toc);
    } else {
      view.route.append(pageForm(count), element('p', '未找到可定位的章节目录。'));
      view.chapter.append(element('p', '此文档没有可定位的章节目录。'), pageForm(count));
    }
    pageChanged(currentReadingPage() || 1);
  }

  function updateRouteProgress(chapter) {
    view.progressLabel.textContent = progressLabel();
    const title = chapter ? `${chapter.title} · ${completed(chapter) ? '已完成' : '待完成'}` : '';
    view.progressChapter.textContent = title;
    view.progressLocate.hidden = !chapter;
    view.progressLocate.onclick = () => {
      const entry = view.links.get(chapter?.id);
      if (!entry) return;
      entry.scrollIntoView({ block: 'center' });
      entry.focus({ preventScroll: true });
    };
  }

  function pageChanged(value) {
    if (!view || !active() || !session.catalog || !state.doc || !view.position) return;
    const page = validPage(value, state.doc.numPages);
    if (!page) return;
    const chapters = session.catalog.chapters;
    const pageElement = document.querySelector?.(`#pages .page[data-page="${page}"]`);
    const rect = pageElement?.getBoundingClientRect();
    const viewport = document.getElementById('scroll')?.getBoundingClientRect();
    const height = state.sizes?.[page]?.[1];
    // Include the same lead as outlineLink and allow for scroll-pixel rounding.
    const top = rect?.height && viewport && height ?
      (viewport.top + Math.max(34, rect.height * outlineLead + 2) - rect.top) * height / rect.height : null;
    const branch = sectionsOf(currentNode(chapters, page), page, top);
    const chapter = branch.find(node => session.catalog.study.includes(node));
    const node = branch.at(-1);
    const section = node && node !== chapter && !referenceTitle.test(node.title) ? ` · ${node.title}` : '';
    const position = `第 ${page} / ${state.doc.numPages} 页${section}`;
    if (view.position.textContent !== position) view.position.textContent = position;
    if (chapters.length && view.currentChapter !== (chapter || null)) {
      view.links.get(view.currentChapter?.id)?.removeAttribute('data-current-chapter');
      view.links.get(chapter?.id)?.setAttribute('data-current-chapter', '');
      view.topicLinks.clear();
      view.chapter.replaceChildren(chapter ? renderChapter(chapter) : renderBookOverview(session.catalog.study));
      updateRouteProgress(chapter);
      view.currentChapter = chapter || null;
    }
    if (view.current === node) return;
    view.links.get(view.current?.id)?.removeAttribute('aria-current');
    view.links.get(node?.id)?.setAttribute('aria-current', 'location');
    for (const [id, link] of view.topicLinks) {
      if (branch.some(item => item.id === id)) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    }
    const parents = branch.slice(0, -1);
    if (!view.current && branch.length === 1) parents.push(...branch);
    for (const parent of parents) {
      const group = view.details.get(parent.id);
      if (group) group.open = true;
    }
    view.current = node;
  }

  async function catalogFor(opening, doc) {
    const metadata = opening.parse.book_outline;
    let chapters = makeOutline(Array.isArray(metadata) ? metadata : [], doc.numPages);
    if (chapters.length) return { chapters, source: 'PDF 目录' };
    chapters = makeOutline(await pdfOutline(doc), doc.numPages);
    if (chapters.length) return { chapters, source: 'PDF 目录' };
    return { chapters: fallbackOutline(state.doc === doc ? state.paras : [], doc.numPages), source: '从正文标题提取的目录' };
  }

  function addPositions(chapters, paras) {
    function key(page, title) {
      return `${page}:${cleanText(title).normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')}`;
    }
    const positions = new Map();
    for (const para of paras) {
      const top = para?.rects?.[0]?.bbox?.[1];
      if (!Number.isFinite(top) || !para.text || para.text.length > 160) continue;
      const id = key(para.page, para.text);
      positions.set(id, Math.min(positions.get(id) ?? top, top));
    }
    function visit(nodes) {
      for (const node of nodes) {
        node.top = positions.get(key(node.page, node.title));
        visit(node.children);
      }
    }
    visit(chapters);
  }

  async function render() {
    if (!session || !state.doc) return;
    session.ready = true;
    if (!view || !active()) return;
    const opening = session;
    const doc = state.doc;
    if (!opening.catalog) {
      view.overview.replaceChildren(element('p', '正在读取章节目录…', 'book-position'));
      view.route.replaceChildren(pageForm(doc.numPages));
      opening.loading ??= catalogFor(opening, doc);
      const catalog = await opening.loading;
      if (session !== opening || state.doc !== doc || !active()) return;
      opening.catalog = catalog;
      catalog.study = mainChapters(catalog.chapters);
      addPositions(catalog.chapters, state.paras);
    }
    showCatalog(opening.catalog, doc.numPages);
  }

  return { init, prepare, active, scan, render, reset, pageChanged, getChapterRecap, saveChapterRecap };
})();

globalThis.BookMode = BookMode;
