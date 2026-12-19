/* Local search over parsed paragraphs. No PDF or network requests. */
function normalizeReadingSearch(value) {
  return String(value || '').normalize('NFKC').toLowerCase()
    .replace(/\u00ad/g, '')
    .replace(/([\p{L}\p{N}])[-‐‑]\s*\r?\n\s*(?=[\p{L}\p{N}])/gu, '$1')
    .replace(/\s+/g, ' ').replace(/(?<=\p{Script=Han}) (?=\p{Script=Han})/gu, '').trim();
}
function findReadingMatches(paras, query) {
  const needle = normalizeReadingSearch(query);
  if (!needle) return [];
  const matches = [];
  (paras || []).forEach((para, idx) => {
    if (!para || para.selectable === false) return;
    const text = normalizeReadingSearch(para.text);
    const position = text.indexOf(needle);
    if (position < 0) return;
    let count = 1, cursor = position;
    while ((cursor = text.indexOf(needle, cursor + needle.length)) !== -1) count++;
    const left = Math.max(0, position - 45), right = Math.min(text.length, position + needle.length + 65);
    matches.push({idx, page: para.rects?.[0]?.page || para.page, count,
      before: (left ? '…' : '') + text.slice(left, position),
      match: needle,
      after: text.slice(position + needle.length, right) + (right < text.length ? '…' : '')});
  });
  return matches;
}
function readingSearchOwnsKeys(target, composing, blocked) {
  return !composing && !blocked && !target?.closest?.('textarea,select,[contenteditable]:not([contenteditable="false"]),input:not([data-reading-search])');
}
if (typeof module !== 'undefined' && module.exports) module.exports = {normalizeReadingSearch, findReadingMatches, readingSearchOwnsKeys};

let readingSearchUI = null;
function resetReadingSearch() { readingSearchUI?.reset(); }
if (typeof document !== 'undefined') (() => {
  const style = document.createElement('style');
  style.textContent = `
  #reading-search {position:fixed;right:16px;top:64px;z-index:85;width:350px;max-width:calc(100vw - 32px);max-height:58vh;overflow:auto;padding:10px;border:1px solid var(--line);border-radius:12px;background:var(--paper);color:var(--ink);box-shadow:0 8px 32px #0002}
  #reading-search[hidden] {display:none}
  #reading-search header,#reading-search nav {display:flex;align-items:center;gap:8px;margin-bottom:8px}
  #reading-search input {min-width:0;flex:1;width:100%;padding:8px;border:1px solid var(--line);border-radius:6px;background:var(--paper);color:inherit;font:inherit}
  #reading-search p {font-size:12px;margin:8px 0}
  #reading-search-results {max-height:28vh;overflow:auto;display:flex;flex-direction:column;gap:6px}
  body #reading-search-results button {flex:none;white-space:normal;text-align:left;line-height:1.5;width:100%;height:auto;padding:8px}
  #reading-search-results button[aria-current=true] {outline:2px solid var(--accent);outline-offset:-2px}
  #pages .hit.reading-search-match {background:transparent;border-color:var(--muted)}
  #pages .hit.reading-search-active {border-color:var(--accent);outline:1px solid var(--accent)}
  #reading-search mark {background:transparent;color:var(--ink);font-weight:bold;text-decoration:underline}
  `;
  document.head.appendChild(style);
  const entry = document.createElement('button');
  entry.id = 'reading-search-toggle'; entry.textContent = '查找'; entry.title = '查找已解析段落（Ctrl+F）';
  entry.setAttribute('aria-expanded', 'false'); entry.setAttribute('aria-controls', 'reading-search');
  const bar = document.querySelector('#bar'), figure = document.querySelector('#figure-toggle');
  if (!bar) return;
  bar.insertBefore(entry, figure?.parentNode === bar ? figure : null);
  const panel = document.createElement('section'); panel.id = 'reading-search'; panel.hidden = true;
  panel.setAttribute('role', 'search'); panel.setAttribute('aria-label', '查找已解析段落');
  const header = document.createElement('header'), input = document.createElement('input'), close = document.createElement('button');
  input.dataset.readingSearch = 'true'; input.type = 'search'; input.placeholder = '查找关键词'; input.setAttribute('aria-label', '查找关键词');
  close.textContent = '×'; close.setAttribute('aria-label', '关闭查找'); header.append(input, close);
  const help = document.createElement('p'); help.textContent = '按段落跳转，仅搜索已解析的文字。图片内文字不在范围内。';
  const nav = document.createElement('nav'), previous = document.createElement('button'), next = document.createElement('button'), status = document.createElement('span');
  previous.textContent = '上一段'; next.textContent = '下一段'; status.setAttribute('role', 'status');
  nav.append(previous, next, status);
  const results = document.createElement('div'); results.id = 'reading-search-results';
  panel.append(header, help, nav, results); document.body.appendChild(panel);
  let hits = [], active = -1, path = null, token = null, paragraphs = null;
  let composing = false, jumpVersion = 0;
  function paintMatches() {
    const indices = new Set(panel.hidden ? [] : hits.map(hit => hit.idx));
    const selected = panel.hidden ? -1 : hits[active]?.idx;
    document.querySelectorAll('.hit').forEach(el => {
      el.classList.toggle('reading-search-match', indices.has(Number(el.dataset.i)));
      el.classList.toggle('reading-search-active', selected === Number(el.dataset.i));
    });
  }
  new MutationObserver(() => {
    if (!panel.hidden && hits.length) paintMatches();
  }).observe(pagesEl, {childList:true, subtree:true});
  function reset() {
    jumpVersion++; hits = []; active = -1; input.value = ''; path = state.path; token = state.annoToken; paragraphs = state.paras;
    panel.hidden = true; entry.setAttribute('aria-expanded', 'false'); render();
  }
  function sync() { if (!currentSession(path, token) || paragraphs !== state.paras) reset(); }
  function render() {
    previous.disabled = next.disabled = !hits.length;
    status.textContent = hits.length ? `${active + 1} / ${hits.length} 段` : input.value.trim() ? '未找到' : '输入关键词';
    paintMatches();
    results.replaceChildren();
    const first = Math.max(0, active - 10), last = Math.min(hits.length, first + 30);
    hits.slice(first, last).forEach((hit, offset) => {
      const button = document.createElement('button'), label = document.createElement('div'), snippet = document.createElement('div'), mark = document.createElement('mark');
      label.textContent = `第 ${hit.page || '?'} 页 · 段落 ${hit.idx + 1} · ${hit.count} 处`;
      mark.textContent = hit.match; snippet.append(hit.before, mark, hit.after); button.append(label, snippet);
      button.setAttribute('aria-current', String(first + offset === active));
      button.onclick = () => jump(first + offset); results.appendChild(button);
      if (first+offset===active && button.scrollIntoView) button.scrollIntoView({block:'nearest'});
    });
  }
  let jumped=false;
  function search() { sync(); jumped=false; hits = findReadingMatches(state.paras, input.value); active = hits.length ? 0 : -1; render(); }
  function jump(index) {
    sync(); if (!hits.length) return;
    jumped=true;
    active = (index + hits.length) % hits.length; const hit = hits[active]; render();
    if (currentSession(path, token)) {
      const version = ++jumpVersion;
      if (typeof dismissReadingResume === 'function') dismissReadingResume();
      void Promise.resolve(revealPara(hit.idx)).then(() => {
        if (version === jumpVersion && currentSession(path, token)) paintMatches();
      });
    }
  }
  function open() { sync(); panel.hidden = false; entry.setAttribute('aria-expanded', 'true'); paintMatches(); input.focus(); input.select(); }
  function hide() { jumpVersion++; panel.hidden = true; entry.setAttribute('aria-expanded', 'false'); paintMatches(); entry.focus(); }
  entry.onclick = () => panel.hidden ? open() : hide(); close.onclick = hide;
  input.addEventListener('input', search);
  previous.onclick = () => jump(active - 1); next.onclick = () => jump(active + 1);
  document.addEventListener('compositionstart', () => { composing = true; });
  document.addEventListener('compositionend', () => { composing = false; });
  document.addEventListener('keydown', event => {
    const blocked = document.querySelector('dialog[open],#setmask.on,[role="dialog"][aria-modal="true"]');
    if (!readingSearchOwnsKeys(event.target, composing || event.isComposing || event.keyCode === 229, blocked)) return;
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'f' && state.doc) {
      event.preventDefault(); open(); return;
    }
    if (panel.hidden) return;
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); hide(); return; }
    if (event.key === 'Enter' && event.target?.closest?.('button,a,[role="button"]') && !results.contains(event.target)) return;
    if ((event.key === 'Enter' || event.key === 'F3') && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault(); event.stopPropagation();
      jump(event.shiftKey ? active - 1 : jumped ? active + 1 : active);
    }
  });
  readingSearchUI = {reset}; reset();
})();
