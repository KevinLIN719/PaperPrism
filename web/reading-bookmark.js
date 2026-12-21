/* Clean standard bookmarks: minimal side-rail ribbon tabs + toolbar global bookmark drawer */
let readingBookmark = {bookmarks:[]};
let readingBookmarkPath = '';
let readingBookmarkFigure = null;
let bookmarkPage = 0;
const bookmarkColors = ['#ffffff','#f5dfcc','#f7e9af','#dce8da','#dae7ee','#e8def0'];
const bookmarkColorNames = ['纸白','暖杏','淡黄','豆沙绿','晴空蓝','丁香紫'];
const bookmarkStyle = document.createElement('style');
bookmarkStyle.textContent = `
  #bookmark-rail {
    position:fixed;left:0;top:42%;z-index:40;
    display:flex;flex-direction:column;gap:8px;
  }
  #bookmark-rail[hidden],#bookmark-popup[hidden],#bookmark-drawer[hidden] {display:none}
  #bookmark-rail .bookmark-add-slot {width:30px;height:34px;flex:none}
  #bookmark-rail .bookmark-saved {display:flex;flex-direction:column;gap:8px}
  #bookmark-rail button[hidden] {display:none}
  body #bookmark-rail button {
    display:flex;align-items:center;justify-content:center;
    width:30px;height:34px;padding:0;background:transparent;border:0;border-radius:0;
    cursor:pointer;transition:transform .14s ease, opacity .16s ease;
  }
  body #bookmark-rail button:hover {background:transparent;transform:translateX(2px)}
  #bookmark-rail svg {width:28px;height:32px;filter:drop-shadow(0 1px 2px rgba(16,20,28,.14))}
  body #bookmark-rail button.bookmark-add {opacity:.58}
  body #bookmark-rail button.bookmark-add:hover,
  body #bookmark-rail button.bookmark-add:focus-visible {opacity:1}
  /* Toolbar global bookmark pill + dropdown overview */
  #s1-bookmark-bar-btn {display:inline-flex;align-items:center;gap:5px}
  #s1-bookmark-bar-btn .s1-bm-count {
    display:inline-flex;align-items:center;justify-content:center;min-width:17px;height:17px;
    padding:0 4px;font-size:11px;font-weight:600;
    background:var(--accent, #171717);color:var(--on-accent, #fff);
  }
  #s1-bookmark-bar-btn .s1-bm-count[data-zero="true"] {
    background:var(--button-hover, #e5e5e5);color:var(--muted, #616161);
  }
  #bookmark-drawer {
    position:fixed;top:52px;left:20px;z-index:82;width:320px;max-width:calc(100vw - 24px);
    max-height:70vh;display:flex;flex-direction:column;
    background:var(--paper, #fff);color:var(--ink, #171717);
    border:1px solid var(--line, #dcdcdc);box-shadow:0 12px 32px rgba(16,20,28,.18);
    font-size:13px;
  }
  #bookmark-drawer header {
    display:flex;align-items:center;justify-content:space-between;gap:8px;
    padding:10px 12px;border-bottom:1px solid var(--line, #dcdcdc);
  }
  #bookmark-drawer .bm-drawer-body {padding:10px 12px;overflow-y:auto;display:flex;flex-direction:column;gap:6px}
  #bookmark-drawer .bm-item {
    display:flex;align-items:flex-start;gap:8px;width:100%;text-align:left;
    padding:8px 10px;border:1px solid var(--line, #dcdcdc);background:var(--button-soft, #f4f4f4);
    color:var(--ink, #171717);cursor:pointer;
  }
  #bookmark-drawer .bm-item:hover {border-color:var(--accent, #171717)}
  #bookmark-drawer .bm-swatch {width:10px;height:28px;flex:none;border:1px solid rgba(0,0,0,.18);margin-top:2px}
  #bookmark-drawer .bm-item-text {flex:1;min-width:0}
  #bookmark-drawer .bm-item-text strong {display:block;font-size:12.5px}
  #bookmark-drawer .bm-item-text small {display:block;color:var(--muted, #616161);overflow-wrap:anywhere;margin-top:2px}
  /* Compact editor popup */
  #bookmark-popup {
    position:fixed;left:40px;top:30%;z-index:84;width:308px;max-width:calc(100vw - 48px);
    max-height:66vh;overflow:auto;background:var(--paper, #fff);color:var(--ink, #171717);
    border:1px solid var(--line, #dcdcdc);padding:14px;
    box-shadow:0 12px 32px rgba(16,20,28,.2);font-size:13px;
  }
  #bookmark-popup header {display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}
  #bookmark-popup textarea {
    width:100%;min-height:84px;resize:vertical;padding:8px;
    background:var(--paper, #fff);border:1px solid var(--line, #dcdcdc);
    font:inherit;color:inherit;
  }
  #bookmark-colors {display:flex;gap:8px;margin:10px 0}
  body #bookmark-colors button {width:24px;height:24px;padding:0;border:1px solid var(--muted, #888);border-radius:50%;cursor:pointer}
  body #bookmark-colors button[aria-pressed=true] {outline:2px solid var(--accent, #171717);outline-offset:2px}
  #bookmark-popup footer {display:flex;gap:8px;align-items:center;flex-wrap:wrap}
`;
document.head.appendChild(bookmarkStyle);

const bookmarkRail=document.createElement('div');bookmarkRail.id='bookmark-rail';bookmarkRail.hidden=true;
const bookmarkPopup=document.createElement('section');bookmarkPopup.id='bookmark-popup';bookmarkPopup.hidden=true;
bookmarkPopup.setAttribute('role','dialog');bookmarkPopup.setAttribute('aria-label','编辑此页书签');
const bookmarkDrawer=document.createElement('section');bookmarkDrawer.id='bookmark-drawer';bookmarkDrawer.hidden=true;
bookmarkDrawer.setAttribute('role','dialog');bookmarkDrawer.setAttribute('aria-label','文档书签总览');
document.body.append(bookmarkRail,bookmarkPopup,bookmarkDrawer);

const bookmarkAddSlot=document.createElement('div');bookmarkAddSlot.className='bookmark-add-slot';
const bookmarkSavedIcons=document.createElement('div');bookmarkSavedIcons.className='bookmark-saved';
bookmarkRail.append(bookmarkSavedIcons,bookmarkAddSlot);
const bookmarkAddButton=addBookmarkIcon(null);
bookmarkAddSlot.appendChild(bookmarkAddButton);

// Toolbar global bookmark pill next to #pagemeter
let bookmarkBarButton = null;
let bookmarkBarCount = null;
(function mountBookmarkBarButton() {
  const meter = document.getElementById('pagemeter');
  if (!meter || document.getElementById('s1-bookmark-bar-btn')) return;
  const btn = document.createElement('button');
  btn.id = 's1-bookmark-bar-btn';
  btn.type = 'button';
  btn.title = '查看整篇文档书签或标记当前页（快捷键 B）';
  btn.setAttribute('aria-haspopup', 'dialog');
  btn.setAttribute('aria-expanded', 'false');
  const label = document.createElement('span');
  label.textContent = '书签';
  const badge = document.createElement('span');
  badge.className = 's1-bm-count';
  badge.textContent = '0';
  badge.dataset.zero = 'true';
  btn.append(label, badge);
  btn.onclick = () => toggleBookmarkDrawer();
  meter.after(btn);
  bookmarkBarButton = btn;
  bookmarkBarCount = badge;
})();

function updateBookmarkBarCount() {
  const total = (readingBookmark.bookmarks || []).length;
  if (bookmarkBarCount) {
    bookmarkBarCount.textContent = String(total);
    bookmarkBarCount.dataset.zero = String(total === 0);
  }
  if (!bookmarkDrawer.hidden) renderBookmarkDrawer();
}

function renderBookmarkDrawer() {
  bookmarkDrawer.replaceChildren();
  const header = document.createElement('header');
  const title = document.createElement('strong');
  const all = [...(readingBookmark.bookmarks || [])].sort((a,b)=>a.page-b.page);
  title.textContent = `全部书签（${all.length}）`;
  const actions = document.createElement('div');
  actions.style.cssText = 'display:flex;gap:6px;align-items:center';
  const addCur = document.createElement('button');
  addCur.type = 'button';
  addCur.textContent = bookmarkPage ? `＋ 第 ${bookmarkPage} 页` : '＋ 当前页';
  addCur.disabled = !bookmarkPage || all.filter(b => b.page === bookmarkPage).length >= 3;
  addCur.onclick = () => {
    bookmarkDrawer.hidden = true;
    if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded', 'false');
    openBookmarkEditor(null, bookmarkAddButton);
  };
  const close = document.createElement('button');
  close.type = 'button';
  close.textContent = '×';
  close.setAttribute('aria-label', '关闭书签总览');
  close.onclick = () => {
    bookmarkDrawer.hidden = true;
    if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded', 'false');
  };
  actions.append(addCur, close);
  header.append(title, actions);

  const body = document.createElement('div');
  body.className = 'bm-drawer-body';
  if (!all.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.style.margin = '4px 0';
    empty.textContent = '尚无书签。点击上方「＋ 当前页」、页面左侧书签图标或按快捷键 B 添加。';
    body.appendChild(empty);
  } else {
    for (const mark of all) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'bm-item';
      const swatch = document.createElement('span');
      swatch.className = 'bm-swatch';
      swatch.style.background = bookmarkColors.includes(mark.color) ? mark.color : '#ffffff';
      const txt = document.createElement('span');
      txt.className = 'bm-item-text';
      const head = document.createElement('strong');
      head.textContent = `第 ${mark.page} 页${mark.page === bookmarkPage ? ' · 当前页' : ''}`;
      const sub = document.createElement('small');
      sub.textContent = mark.question || (mark.text ? mark.text.slice(0, 56) : '已标记书签（点击跳转与编辑）');
      txt.append(head, sub);
      btn.append(swatch, txt);
      btn.onclick = async () => {
        bookmarkDrawer.hidden = true;
        if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded', 'false');
        gotoPage(mark.page);
        await revealReadingBookmark(mark);
        if (readingBookmarkPath !== state.path) return;
        bookmarkPage = currentBookmarkPage();
        renderBookmarkRail();
        positionBookmarkRail(bookmarkPage);
      };
      body.appendChild(btn);
    }
  }
  bookmarkDrawer.append(header, body);
}

function toggleBookmarkDrawer() {
  if (!readingBookmarkPath) return;
  const willOpen = bookmarkDrawer.hidden;
  bookmarkPopup.hidden = true;
  bookmarkDrawer.hidden = !willOpen;
  if (bookmarkBarButton) {
    bookmarkBarButton.setAttribute('aria-expanded', String(willOpen));
    if (willOpen) {
      const rect = bookmarkBarButton.getBoundingClientRect();
      bookmarkDrawer.style.top = Math.round(rect.bottom + 6) + 'px';
      bookmarkDrawer.style.left = Math.max(12, Math.min(rect.left, window.innerWidth - 336)) + 'px';
      renderBookmarkDrawer();
    }
  }
}

function loadReadingBookmark(saved) {
  readingBookmarkPath=state.path;
  readingBookmarkFigure=null;
  readingBookmark={bookmarks:Array.isArray(saved?.bookmarks) ? saved.bookmarks : []};
  if (!readingBookmark.bookmarks.length && saved?.pinned) {
    readingBookmark.bookmarks.push({...saved.pinned,id:'migrated',color:'#ffffff'});
  }
  bookmarkPage=0;bookmarkPopup.hidden=true;bookmarkDrawer.hidden=true;
  if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded','false');
  updateBookmarkBarCount();
  updateBookmarkPage();
}
function leaveReadingBookmark() {
  readingBookmarkPath='';bookmarkPopup.hidden=bookmarkRail.hidden=bookmarkDrawer.hidden=true;bookmarkPage=0;
  if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded','false');
  updateBookmarkBarCount();
}
function currentBookmarkPage() {
  return currentReadingPage();
}
function updateBookmarkPage() {
  if (!readingBookmarkPath || readingBookmarkPath!==state.path) { bookmarkRail.hidden=true;return; }
  const page=currentBookmarkPage();
  positionBookmarkRail(page);
  if (page===bookmarkPage) return;
  bookmarkPage=page;bookmarkPopup.hidden=true;renderBookmarkRail();
}
// A layout change can move the paper without changing its page number.
function positionBookmarkRail(page){
  const viewport=$('#scroll').getBoundingClientRect();
  const sheet=pagesEl.querySelector('.page[data-page="'+page+'"]');
  const left=Math.max(viewport.left,sheet?.getBoundingClientRect().left??viewport.left);
  bookmarkRail.style.left=left+'px';
  bookmarkPopup.style.left=Math.max(viewport.left,Math.min(left+48,viewport.right-312))+'px';
}
function renderBookmarkRail() {
  bookmarkSavedIcons.replaceChildren();bookmarkRail.hidden=!bookmarkPage;
  if (!bookmarkPage) return;
  const records=readingBookmark.bookmarks.filter(b=>b.page===bookmarkPage);
  for (const record of records) bookmarkSavedIcons.appendChild(addBookmarkIcon(record));
  bookmarkAddButton.hidden=records.length>=3;
  bookmarkAddButton.setAttribute('aria-label',`在第${bookmarkPage}页添加书签`);
  bookmarkAddButton.title=`第${bookmarkPage}页 · 添加书签（最多三个，快捷键 B）`;
  if (typeof updateBookmarkBarCount==='function') updateBookmarkBarCount();
}
function addBookmarkIcon(record) {
  const button=document.createElement('button');
  button.type='button';
  button.setAttribute('aria-label',record ? `第${bookmarkPage}页书签：${record.question || '未填写问题'}` : `在第${bookmarkPage}页添加书签`);
  button.title=record ? `第${bookmarkPage}页 · ${record.question || '点击编辑书签'}` : `第${bookmarkPage}页 · 添加书签（最多三个，快捷键 B）`;
  if (record) {
    button.innerHTML='<svg viewBox="0 0 30 34" aria-hidden="true"><path d="M1 3 H27 L19 17 L27 31 H1 Z" stroke="rgba(23,24,26,.45)" stroke-width="1.3" stroke-linejoin="round"/></svg>';
    button.querySelector('path').setAttribute('fill',bookmarkColors.includes(record.color) ? record.color : '#ffffff');
  } else {
    button.classList.add('bookmark-add');
    button.innerHTML='<svg viewBox="0 0 30 34" aria-hidden="true"><path d="M1 3 H27 L19 17 L27 31 H1 Z" fill="var(--paper, #ffffff)" stroke="var(--muted, #616161)" stroke-width="1.3" stroke-dasharray="3 2" stroke-linejoin="round"/><path d="M9.5 13 V21 M5.5 17 H13.5" stroke="var(--ink, #171717)" stroke-width="1.5" stroke-linecap="round"/></svg>';
  }
  button.onclick=()=>openBookmarkEditor(record,button);
  return button;
}
function bookmarkPageNotes(page) {
  return (state.notes || []).filter(note=>{
    const para=state.paras[Number(note.idx)];
    return para && ((para.rects || []).some(rect=>Number(rect.page)===page) || Number(para.page)===page);
  });
}
async function revealReadingBookmark(mark) {
  const figure=figureRecords.find(record=>record.id===mark.figureId);
  if (figure) { locateFigureRecord(figure); return; }
  const idx=state.paras.findIndex(para=>para.selectable!==false && mark.text && para.text===mark.text &&
    (Number(para.page)===mark.page || (para.rects || []).some(rect=>Number(rect.page)===mark.page)));
  if (idx>=0) { await revealPara(idx); return; }
  if (pagesEl.querySelector(`.page[data-page="${mark.page}"]`)) gotoPage(mark.page,mark.offset);
}
function openBookmarkEditor(record,trigger) {
  const path=readingBookmarkPath,page=record?.page || bookmarkPage;
  const existing=record;
  let color=record?.color || '#ffffff';
  bookmarkDrawer.hidden=true;
  if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded','false');
  bookmarkPopup.replaceChildren();bookmarkPopup.hidden=false;
  const header=document.createElement('header'),title=document.createElement('strong'),close=document.createElement('button');
  title.textContent=`第 ${page} 页 · ${record ? '编辑书签' : '新书签'}`;
  close.type='button';close.textContent='×';close.setAttribute('aria-label','关闭书签');close.onclick=()=>{bookmarkPopup.hidden=true;trigger?.focus?.({preventScroll:true});};
  header.append(title,close);
  const question=document.createElement('textarea');question.maxLength=1000;question.placeholder='记下这一页的问题、灵感或待回看要点…';question.setAttribute('aria-label','此处的问题');question.value=record?.question || '';
  question.style.background=bookmarkColors.includes(color) ? color : '#ffffff';
  if (document.documentElement.hasAttribute('data-reader-dark') && color !== '#ffffff') question.style.color='#171717';
  const related=document.createElement('select');related.setAttribute('aria-label','关联本页批注');
  related.style.cssText='width:100%;margin:8px 0;font:inherit;padding:6px;border:1px solid var(--line);background:var(--paper)';
  const notes=bookmarkPageNotes(page);
  const empty=document.createElement('option');empty.value='';empty.textContent=notes.length ? '选用本页批注（可选）' : '本页暂无批注';related.appendChild(empty);
  for (const item of notes) {
    const option=document.createElement('option');option.value=JSON.stringify({kind:'note',id:item.id});
    option.textContent=item.text.slice(0,60);
    related.appendChild(option);
  }
  if (existing?.questionRef?.kind==='note' && notes.some(note=>note.id===existing.questionRef.id)) related.value=JSON.stringify(existing.questionRef);
  related.onchange=()=>{
    if (!related.value) return;
    const ref=JSON.parse(related.value);
    const item=notes.find(item=>item.id===ref.id);
    if (item) question.value=(item.text || item.q || '').slice(0,1000);
  };
  const colors=document.createElement('div');colors.id='bookmark-colors';
  bookmarkColors.forEach((value,index)=>{
    const swatch=document.createElement('button');swatch.type='button';swatch.style.background=value;
    swatch.setAttribute('aria-label',bookmarkColorNames[index]);
    swatch.setAttribute('aria-pressed',String(value===color));
    swatch.onclick=()=>{
      color=value;question.style.background=value;
      question.style.color=(document.documentElement.hasAttribute('data-reader-dark') && value !== '#ffffff') ? '#171717' : '';
      [...colors.children].forEach((el,i)=>el.setAttribute('aria-pressed',String(bookmarkColors[i]===color)));
    };
    colors.appendChild(swatch);
  });
  const footer=document.createElement('footer'),save=document.createElement('button'),status=document.createElement('p');status.setAttribute('role','status');
  save.type='button';save.className='primary';save.textContent='保存书签';
  let pending=false;
  async function commit(next) {
    if (pending || path!==readingBookmarkPath) return;
    pending=true;save.disabled=true;
    try {
      const result=await saveStore({reading_bookmark:{bookmarks:next}},path);
      if (path!==readingBookmarkPath) return;
      if (!result) {status.textContent='保存未完成，请重试';return;}
      readingBookmark={bookmarks:next};bookmarkPopup.hidden=true;renderBookmarkRail();
      if (typeof syncReadingOverview==='function') syncReadingOverview();
    } finally {pending=false;save.disabled=false;}
  }
  save.onclick=()=>{
    const records=readingBookmark.bookmarks;
    if (!existing && records.filter(b=>b.page===page).length>=3) {status.textContent='此页已有三个书签';return;}
    const pageEl=pagesEl.querySelector(`.page[data-page="${page}"]`);
    const top=$('#scroll').getBoundingClientRect().top,rect=pageEl.getBoundingClientRect();
    const para=state.paras[state.sel];
    const selected=para?.rects.some(r=>Number(r.page)===page);
    const mark={...(existing || {}),id:existing?.id || crypto.randomUUID(),page,
      offset:existing?.offset ?? Math.max(0,Math.min(1,(top-rect.top)/rect.height)),
      text:existing?.text || (selected ? para.text : ''),
      figureId:existing?.figureId || figureRecords.find(r=>r.id===readingBookmarkFigure && r.page===page)?.id,
      question:question.value.trim(),questionRef:related.value ? JSON.parse(related.value) : null,color};
    commit(existing ? records.map(b=>b.id===mark.id ? mark : b) : [...records,mark]);
  };
  footer.appendChild(save);
  if (existing) {
    const remove=document.createElement('button');remove.type='button';remove.textContent='删除书签';remove.onclick=()=>commit(readingBookmark.bookmarks.filter(b=>b.id!==existing.id));footer.appendChild(remove);
    const jump=document.createElement('button');jump.type='button';jump.textContent='回到此处';jump.onclick=async()=>{
      await revealReadingBookmark(existing);
    };footer.appendChild(jump);
  }
  bookmarkPopup.append(header,question,related,colors,footer,status);question.focus({preventScroll:true});
}
let bookmarkScrollFrame=0;
function scheduleBookmarkPageUpdate() {
  if (bookmarkScrollFrame) return;
  bookmarkScrollFrame=requestAnimationFrame(()=>{bookmarkScrollFrame=0;updateBookmarkPage();});
}
$('#scroll').addEventListener('scroll',scheduleBookmarkPageUpdate,{passive:true});
window.addEventListener('resize',scheduleBookmarkPageUpdate);
const bookmarkResize=new ResizeObserver(scheduleBookmarkPageUpdate);
bookmarkResize.observe($('#scroll'));
if (typeof pagesEl!=='undefined' && pagesEl) bookmarkResize.observe(pagesEl);
document.addEventListener('pointerdown', event => {
  if (!bookmarkDrawer.hidden && !bookmarkDrawer.contains(event.target) && event.target !== bookmarkBarButton && !bookmarkBarButton?.contains(event.target)) {
    bookmarkDrawer.hidden = true;
    if (bookmarkBarButton) bookmarkBarButton.setAttribute('aria-expanded', 'false');
  }
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    if (!bookmarkDrawer.hidden) { bookmarkDrawer.hidden = true; bookmarkBarButton?.setAttribute('aria-expanded', 'false'); }
    if (!bookmarkPopup.hidden) bookmarkPopup.hidden = true;
    return;
  }
  if ((event.key === 'b' || event.key === 'B') && !event.ctrlKey && !event.metaKey && !event.altKey) {
    const tag = (event.target?.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || event.target?.isContentEditable) return;
    if (!readingBookmarkPath || !bookmarkPage) return;
    const marks = readingBookmark.bookmarks.filter(b => b.page === bookmarkPage);
    openBookmarkEditor(marks.length >= 3 ? marks[0] : null, bookmarkAddButton);
  }
});
