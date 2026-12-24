/* Keep only normalized viewport coordinates, never PDF text, in this browser. */
let positionKey = '', positionTimer = null;
let resumePrompt = null, resumePromptTimer = null;
function dismissReadingResume() {
  clearTimeout(resumePromptTimer); resumePromptTimer = null;
  if (resumePrompt) resumePrompt.hidden = true;
}
function showReadingResume(button) {
  if (typeof document === 'undefined') return;
  if (!resumePrompt) {
    resumePrompt = document.createElement('aside'); resumePrompt.id = 'reading-resume-prompt';
    resumePrompt.setAttribute('aria-label', '上次阅读位置');
    const go = document.createElement('button'), close = document.createElement('button');
    go.className = 'resume-go'; close.textContent = '×'; close.setAttribute('aria-label', '忽略本次继续阅读提示');
    close.onclick = dismissReadingResume; resumePrompt.append(go, close);
    document.body.appendChild(resumePrompt);
    resumePrompt.addEventListener('pointerenter', () => clearTimeout(resumePromptTimer));
    resumePrompt.addEventListener('focusin', () => clearTimeout(resumePromptTimer));
    resumePrompt.addEventListener('pointerleave', scheduleResumeDismiss);
    resumePrompt.addEventListener('focusout', event => {
      if (!resumePrompt.contains(event.relatedTarget)) scheduleResumeDismiss();
    });
  }
  const go = resumePrompt.querySelector('.resume-go');
  go.textContent = button.textContent+' / 共 '+state.doc.numPages+' 页  →'; go.onclick = () => button.onclick?.();
  resumePrompt.hidden = false; scheduleResumeDismiss();
}
function scheduleResumeDismiss() {
  clearTimeout(resumePromptTimer);
  if (resumePrompt?.matches?.(':hover, :focus-within')) return;
  resumePromptTimer = setTimeout(dismissReadingResume, 12000);
}

function validReadingPosition(value, count) {
  return value && Number.isInteger(Number(value.page)) && Number(value.page)>0 && Number(value.page)<=count &&
    [value.x,value.y].every(n=>Number.isFinite(n) && n>=0 && n<=1);
}
function saveReadingPosition() {
  clearTimeout(positionTimer);
  positionTimer = null;
  if (!positionKey || !state.doc) return;
  const scroll=$('#scroll');
  const anchor=captureZoomAnchor(scroll,pagesEl.querySelectorAll('.page'));
  if (!validReadingPosition(anchor,state.doc.numPages)) return;
  try {
    if (scroll.scrollTop<8) localStorage.removeItem(positionKey);
    else localStorage.setItem(positionKey,JSON.stringify(anchor));
  } catch { /* Storage may be disabled in private browsing. */ }
}
function leaveReadingPosition() {
  if (positionTimer!==null) saveReadingPosition();
  dismissReadingResume();
  positionKey='';
  $('#resume-reading').hidden=true;
  $('#resume-reading').onclick=null;
}
function loadReadingPosition() {
  dismissReadingResume();
  $('#resume-reading').hidden=true;
  $('#resume-reading').onclick=null;
  if (!state.sha || !state.doc) return;
  const ws = globalThis.StudyOneWorkspace;
  positionKey = ws ? ws.storageKey('position', state.sha) : 'paperprism-position:' + state.sha;
  let anchor;
  try { anchor=JSON.parse(localStorage.getItem(positionKey)); } catch { return; }
  if (!validReadingPosition(anchor,state.doc.numPages)) return;
  const button=$('#resume-reading'), path=state.path, token=state.annoToken;
  button.textContent='继续阅读 · 第 '+Number(anchor.page)+' 页';
  button.hidden=false;
  button.onclick=()=>{
    if (!currentSession(path,token)) return;
    const page=pagesEl.querySelector('.page[data-page="'+Number(anchor.page)+'"]');
    if (!page) return;
    dismissReadingResume();
    gotoPage(anchor.page);
    restoreZoomAnchor($('#scroll'),page,anchor);
    button.hidden=true;
  };
  showReadingResume(button);
}
$('#scroll').addEventListener('scroll',()=>{
  if (!positionKey) return;
  clearTimeout(positionTimer);
  positionTimer=setTimeout(saveReadingPosition,350);
},{passive:true});
window.addEventListener('pagehide',()=>{ if (positionTimer!==null) saveReadingPosition(); });

// Intent signals distinguish active reading from lazy layout and programmatic scrolling.
if (typeof document !== 'undefined') {
  const scroll = $('#scroll');
  scroll.addEventListener('wheel', dismissReadingResume, {passive:true});
  scroll.addEventListener('touchmove', dismissReadingResume, {passive:true});
  scroll.addEventListener('pointerdown', dismissReadingResume, {passive:true});
  document.addEventListener('keydown', event => {
    if (event.isComposing || event.target?.closest?.('input,textarea,select,[contenteditable]')) return;
    if (['ArrowDown','ArrowUp','PageDown','PageUp','Home','End',' '].includes(event.key)) dismissReadingResume();
  });
  document.addEventListener('click', event => {
    if (event.target?.closest?.('#pnum,#prev,#next,[data-page],[data-i],.cite,.claim')) dismissReadingResume();
  }, true);
}
