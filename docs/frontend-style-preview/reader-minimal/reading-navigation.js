/* In-memory reading trail: explicit source jumps only, scoped to this open session. */
(() => {
  const scroll = document.getElementById('scroll');
  const meter = document.getElementById('pagemeter');
  if (!scroll || !meter) return;
  let session = '', back = [], forward = [], revision = 0, restoring = false;
  let pendingOrigin = null;
  const buttons = document.createElement('span');
  buttons.id = 'reading-navigation';
  buttons.style.cssText = 'display:inline-flex;gap:3px;flex:none';
  const previous = document.createElement('button'), next = document.createElement('button');
  for (const [button, label, text] of [[previous, '返回阅读位置', '←'], [next, '前进阅读位置', '→']]) {
    button.type = 'button'; button.textContent = text; button.title = label;
    button.setAttribute('aria-label', label); buttons.appendChild(button);
  }
  meter.after(buttons);
  function key() { return JSON.stringify([state.path, state.annoToken]); }
  function update() {
    previous.disabled = restoring || !back.length;
    next.disabled = restoring || !forward.length;
  }
  function reset() {
    session = key(); back = []; forward = []; pendingOrigin = null; restoring = false; revision++; update();
  }
  function ensureSession() { if (session !== key()) reset(); }
  const disclosures = ['#full-route','#term-drawer','#pbody .srcbox'];
  function figureSnapshot() {
    const box=pagesEl.querySelector('.located-figure');
    if (!box) return null;
    return {page:box.closest('.page').dataset.page,style:box.style.cssText,
      id:typeof readingBookmarkFigure==='undefined'?null:readingBookmarkFigure};
  }
  function restoreFigure(figure) {
    // Manual selections have their own preview and must not be replaced by history.
    if (pagesEl.querySelector('.figure-selection:not(.located-figure)')) return;
    pagesEl.querySelector('.located-figure')?.remove();
    if (typeof readingBookmarkFigure!=='undefined') readingBookmarkFigure=figure?.id ?? null;
    if (!figure) return;
    const page=pagesEl.querySelector(`.page[data-page="${figure.page}"]`);
    if (!page) return;
    const box=document.createElement('div');
    box.className='figure-selection located-figure';box.style.cssText=figure.style;
    page.appendChild(box);
  }
  function capture() {
    const page = currentReadingPage();
    const element = pagesEl.querySelector(`.page[data-page="${page}"]`);
    const rect = element?.getBoundingClientRect();
    const edge = scroll.getBoundingClientRect();
    return {
      session: key(), page, selected: state.sel,
      figure:figureSnapshot(),
      collapsed:document.getElementById('panel')?.hidden,
      expanded:disclosures.map(selector=>document.querySelector(selector)?.open),
      anchor:typeof captureZoomAnchor==='function' ? captureZoomAnchor(scroll,pagesEl.querySelectorAll('.page')) : null,
      top: scroll.scrollTop, left: scroll.scrollLeft,
      offset: rect?.height ? (edge.top + scroll.clientTop - rect.top) / rect.height : null,
      tab: document.querySelector('#tabs .tab.on')?.dataset.tab,
      workspace:typeof readerLayout!=='undefined'?readerLayout.snapshot():null,
      panes: [...document.querySelectorAll('#panel .pane, #panel .body')]
        .filter(el => el.id).map(el => ({id: el.id, top: el.scrollTop, left: el.scrollLeft})),
    };
  }
  function changed(a, b) {
    return a.page !== b.page || a.selected !== b.selected || a.tab !== b.tab ||
      a.workspace?.left!==b.workspace?.left ||
      a.workspace?.temporary!==b.workspace?.temporary ||
      a.figure?.style!==b.figure?.style || a.figure?.page!==b.figure?.page ||
      Math.abs(a.top - b.top) > 1 || Math.abs(a.left - b.left) > 1;
  }
  function wrap(name, valid) {
    const original = window[name];
    if (typeof original !== 'function') return;
    window[name] = function (...args) {
      ensureSession();
      if (!state.doc || !valid(...args)) return original.apply(this, args);
      state.pendingParagraphJump=null;
      // A new explicit jump takes precedence over a still-rendering return.
      if (restoring) { revision++; restoring = false; update(); }
      // Multiple fast requests can scroll to placeholders before any page
      // finishes painting. Only the original reading position belongs in history.
      const origin = pendingOrigin || capture(), ticket = ++revision;
      pendingOrigin = origin;
      const finish = () => {
        if (ticket !== revision || origin.session !== key()) return;
        pendingOrigin = null;
        if (changed(origin, capture())) {
          back.push(origin); if (back.length > 100) back.shift(); forward = []; update();
        }
      };
      const fail = error => {
        if (ticket === revision) pendingOrigin = null;
        throw error;
      };
      let result;
      try { result = original.apply(this, args); } catch(error) { return fail(error); }
      if (result && typeof result.then === 'function') return result.then(value => { finish(); return value; },fail);
      finish(); return result;
    };
  }
  async function restore(from, to) {
    ensureSession();
    if (restoring || !from.length) return;
    const target = from.at(-1), origin = pendingOrigin || capture(), ticket = ++revision;
    pendingOrigin = null;
    if (target.session !== key()) { reset(); return; }
    state.pendingParagraphJump=null;
    restoring = true; update();
    try {
      // Draw before selection: paragraph hot zones are created lazily.
      await drawPage(Number(target.anchor?.page || target.page));
      if (ticket !== revision || target.session !== key()) return;
      if (target.selected >= 0 && state.paras[target.selected]) select(target.selected, true);
      else if (typeof clearParagraphSelection === 'function') clearParagraphSelection();
      else {
        document.querySelectorAll('.hit.on').forEach(el => el.classList.remove('on'));
        state.sel = -1;
      }
      if (typeof setSidebarCollapsed==='function' && target.collapsed!==document.getElementById('panel').hidden)
        setSidebarCollapsed(target.collapsed);
      if (target.workspace && typeof readerLayout!=='undefined') readerLayout.restore(target.workspace);
      else if (target.tab) showTab(target.tab);
      disclosures.forEach((selector,i)=>{
        const element=document.querySelector(selector);
        if (element && typeof target.expanded[i]==='boolean') element.open=target.expanded[i];
      });
      restoreFigure(target.figure);
      for (const pane of target.panes) {
        const el = document.getElementById(pane.id);
        if (el) { el.scrollTop = pane.top; el.scrollLeft = pane.left; }
      }
      // An immediate scroll also cancels an unfinished smooth paragraph jump.
      scroll.scrollTo({top: target.top, left: target.left, behavior: 'instant'});
      const page = pagesEl.querySelector(`.page[data-page="${target.page}"]`);
      if (target.anchor && typeof restoreZoomAnchor==='function') {
        const center=pagesEl.querySelector(`.page[data-page="${target.anchor.page}"]`);
        restoreZoomAnchor(scroll,center,target.anchor);
      } else if (page && target.offset !== null) {
        const rect = page.getBoundingClientRect();
        scroll.scrollTop += rect.top + target.offset * rect.height - scroll.getBoundingClientRect().top - scroll.clientTop;
      }
      updatePageMeter();
      from.pop(); to.push(origin);
    } catch (error) {
      console.warn('恢复阅读位置失败', error);
    } finally {
      if (ticket === revision) { restoring = false; update(); }
    }
  }
  previous.onclick = () => restore(back, forward);
  next.onclick = () => restore(forward, back);
  // A direct paragraph click while a return is loading wins. The cancelled
  // destination stays on the stack until the next successful return.
  pagesEl.addEventListener?.('click',event=>{
    if (!event.target.closest('.hit') || (!restoring && !pendingOrigin)) return;
    revision++; restoring=false; pendingOrigin=null; state.pendingParagraphJump=null; update();
  },true);
  wrap('gotoPage', () => true);
  wrap('revealPara', i => !!state.paras[i] && state.paras[i].selectable !== false);
  wrap('locateFigureRecord', record => !!record && !!pagesEl.querySelector(`.page[data-page="${record.page}"]`));
  // Called before an open starts, including reopening the same path and demo papers.
  window.resetReadingNavigation = reset;
  reset();
})();
