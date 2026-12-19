/* Read through the current paper's records. No duplicate notebook store. */
function notebookEntries(paras, notes, marks, asks, figures, saved=[]) {
  const entries = [];
  for (const item of saved) entries.push({kind:item.kind==='question'&&item.resolved?'已解决':entryNames[item.kind],
    page:item.page,text:item.title,detail:item.source?.kind==='table-row'?item.source.text:item.detail,record:item,custom:true});
  for (const note of notes) {
    const para = note.idx != null && note.anchor_status !== 'unresolved' ? paras[note.idx] : null;
    const attached = para && para.selectable !== false;
    entries.push({kind:attached ? '个人批注' : '待定位', page:attached ? para.page : note.source?.page,
      text:note.text, detail:note.source?.text || para?.text, record:note});
  }
  for (const mark of marks) entries.push({kind:'书签', page:mark.page, text:mark.question || '未填写问题', detail:mark.text, record:mark});
  for (const ask of asks) if (!ask.pending && !ask.error) {
    entries.push({kind:'追问',page:ask.sources?.[0]?.page,text:ask.q,detail:ask.a,record:ask});
  }
  for (const fig of figures) entries.push({kind:'图表',page:fig.page,text:fig.title || '图表解读',
    detail:fig.result?.reading,record:fig});
  return entries.sort((a,b) => Number(b.kind==='待定位')-Number(a.kind==='待定位') ||
    (a.page || Infinity)-(b.page || Infinity));
}
function notebookTagKey(tag){
  return tag.trim().normalize('NFKC').toLowerCase();
}
function notebookTags(entries){
  const tags=new Map();
  for(const item of entries){
    const seen=new Set();
    for(const tag of item.record.tags||[]){
      const key=notebookTagKey(tag);
      if(!key || seen.has(key)) continue;
      seen.add(key);
      if(!tags.has(key)) tags.set(key,{label:tag,count:0});
      tags.get(key).count++;
    }
  }
  return tags;
}
function filterNotebook(entries, kind, query, tag='') {
  const term = query.trim().normalize('NFKC').toLowerCase();
  return entries.filter(item => (!kind || kind===item.kind) &&
    (!tag || item.record.tags?.some(t=>notebookTagKey(t)===tag)) &&
    [item.text,item.detail,item.record.text,item.record.latex,...(item.record.tags||[])].some(s=>String(s || '').normalize('NFKC').toLowerCase().includes(term)));
}
function clearParagraphSelection() {
  rememberNoteDraft();
  noteEditor = null;
  state.sel = -1;
  document.querySelectorAll('.hit.on').forEach(el=>el.classList.remove('on'));
  $('#pbody').innerHTML = '<p class="hint">选择原文段落后，可在这里阅读和批注。</p>';
}
function updateAskScope() {
  const root = $('#ask-scope'), p = state.paras[state.sel];
  root.textContent = p ? '引用第 '+p.page+' 页 · '+p.text.slice(0,55) : '根据问题检索本篇原文选段';
  if (!$('#askq').disabled) $('#askhint').textContent = p ? '选中段落和相关原文将随问题发送' : '根据问题检索相关原文';
  if (p) {
    const clear = document.createElement('button');
    clear.textContent = '取消选段';
    clear.onclick = () => { clearParagraphSelection(); updateAskScope(); };
    root.append(' ',clear);
  }
}
function resetNotebook() {
  undoStack.length=0; $('#entry-undo').disabled=true;
  if(entryDialog.open)entryDialog.close();
  $('#notebook-query').value=''; $('#notebook-kind').value=''; $('#notebook-tag').replaceChildren();
  $('#notebook-list').replaceChildren();
  $('#notes-count').textContent=''; $('#notebook-status').textContent='';
  $('#zh-drawer').open=false;
  $('#sumpane').scrollTop=0;
  if(typeof readerLayout!=='undefined')readerLayout.resetTabs();
  else showTab('sum');
}
function syncReadingOverview() {
  $('#overview-goal').value = $('#reading-goal').value;
  const pending = state.notes.filter(n=>n.anchor_status==='unresolved').length;
  $('#notes-count').textContent = pending ? ' · '+pending : '';
  $('#notes-count').title = pending ? pending+' 条批注待定位' : '';
  if ($('#notespane').classList.contains('on')) renderNotebook();
}
async function attachNotebookItem(note, button) {
  const idx=state.sel, para=state.paras[idx], path=state.path, token=state.annoToken;
  if (!para || !note.id || button.disabled) return;
  if (!window.confirm('将这条批注关联到第 '+para.page+' 页的以下段落？原始快照会保留。\n\n'+para.text.slice(0,260))) return;
  button.disabled=true;
  try {
    const result=await saveStore({note_reanchor:{id:note.id,idx,parse_version:state.parseVersion}},path);
    if (!currentSession(path,token)) return;
    const updated=result?.reading_bundle?.notes?.find(n=>n.id===note.id);
    if (!updated) return;
    Object.assign(note,updated);
    if (state.sel===idx) select(idx,true);
    syncReadingOverview();
  } finally { button.disabled=false; }
}
function renderNotebook() {
  const entries=notebookEntries(state.paras,state.notes,readingBookmarkPath===state.path ? readingBookmark.bookmarks : [],state.asks,figureRecords,state.entries);
  const selectTag=$('#notebook-tag'),tag=selectTag.value,kind=$('#notebook-kind').value,query=$('#notebook-query').value;
  const tags=notebookTags(entries);
  // Preserve an empty selection after deleting the last matching note so its
  // inline undo stays in the same filtered view.
  if(tag && !tags.has(tag)) tags.set(tag,{label:tag,count:0});
  selectTag.hidden=!tags.size;
  selectTag.replaceChildren(new Option('全部标签',''));
  for(const [key,{label,count}] of tags) selectTag.add(new Option('#'+label+' · '+count,key));
  selectTag.value=tag;
  const matches=filterNotebook(entries,kind,query,tag);
  const pending=entries.filter(e=>e.kind==='待解决').length;
  $('#notebook-pending').hidden=!pending || kind==='待解决';
  $('#notebook-pending').textContent='待解决 '+pending;
  $('#notebook-reset').hidden=!(kind||query||tag);
  const list=$('#notebook-list');
  list.replaceChildren();
  $('#notebook-status').textContent = entries.length ? (matches.length?'显示 '+matches.length+' / '+entries.length+' 条':'没有匹配的记录') :
    '暂无记录。选择原文段落写下批注，或用 PDF 左侧书签记下问题。';
  for (const item of matches) {
    const row=document.createElement('article'), label=document.createElement('small'), text=document.createElement('p');
    const record=item.record;
    label.textContent=item.kind+(item.page ? ' · '+(item.kind==='待定位'?'原':'')+'第 '+item.page+' 页' : '');
    if(item.custom) {
      label.textContent+=(record.tags||[]).map(t=>'  #'+t).join('');
      text.className='entry-title';
      text.textContent=item.text||'';
    } else if(item.kind==='个人批注'||item.kind==='待定位')renderNoteMarkup(text,item.text);
    else text.textContent=item.text;
    row.append(label,text);
    if(item.custom) {
      if(record.latex) {
        const formula=document.createElement('div');renderReadingMath(formula,record.latex);row.append(formula);
      }
      const body=document.createElement('div');renderNoteMarkup(body,record.text);row.append(body);
    }
    if (item.detail) {
      const details=document.createElement('details'), summary=document.createElement('summary'), source=document.createElement('p');
      summary.textContent=item.kind==='追问' ? '查看回答' : item.kind==='图表' ? '查看解读' : '查看原文快照';
      if(item.custom) summary.textContent=record.source?.kind==='table-row'?'查看表头与行数据':'模型解读与来源';
      source.textContent=item.detail; details.append(summary,source); row.appendChild(details);
      if(item.custom && record.source?.kind!=='table-row') renderInlineMath(source);
    }
    function action(title,fn) {
      const button=document.createElement('button');button.textContent=title;
      if(title==='删除') button.className='entry-delete';
      button.onclick=()=>fn(button);row.appendChild(button);
    }
    if (item.custom) {
      action('编辑',()=>openReadingEditor(record));
      if (record.page) action('回到原页',()=>record.bounds ? locateFigureRecord(record) : gotoPage(record.page));
      if(record.kind==='question') action(record.resolved?'重新打开':'标记已解决',()=>saveReadingEntry({...record,resolved:!record.resolved}));
      action('删除',button=>removeNotebookItem('entry',record,button));
    } else if (item.kind==='待定位') {
      const hint=document.createElement('p');hint.className='hint';
      hint.textContent='未能唯一匹配原文。请先选中正确段落，再回到笔记确认关联。';
      row.appendChild(hint);
      if (item.page) action('查看原页',()=>gotoPage(item.page));
      if (state.sel>=0 && record.id) action('关联当前选段',button=>attachNotebookItem(record,button));
    } else if (item.kind==='个人批注') action('回到原文',()=>revealPara(Number(record.idx)));
    else if (item.kind==='书签') action('回到书签',()=>revealReadingBookmark(record));
    else if (item.kind==='图表') action('查看图表',()=>openFigureRecord(record.id));
    else action('查看追问',()=>{
      showTab('ask');renderAsks(record.id);
      [...$('#askhist').querySelectorAll('.qhis')].find(el=>el.dataset.askId===String(record.id))?.scrollIntoView({block:'nearest'});
    });
    if(!item.custom && record.id && ['个人批注','待定位'].includes(item.kind)) {
      action('编辑',()=>openReadingEditor(record,true));
      action('删除',button=>removeNotebookItem('note',record,button));
    }
    list.appendChild(row);
  }
  renderInlineUndo(list,notebookScope());
}
function applyNotebookFilters(){
  renderNotebook();
  $('#notespane').scrollTop=0;
}
function resetNotebookFilters(kind=''){
  $('#notebook-query').value='';$('#notebook-kind').value=kind;$('#notebook-tag').value='';
  applyNotebookFilters();
}
$('#notebook-query').oninput=applyNotebookFilters;
$('#notebook-kind').onchange=applyNotebookFilters;
$('#notebook-tag').onchange=applyNotebookFilters;
$('#notebook-reset').onclick=()=>resetNotebookFilters();
$('#notebook-pending').onclick=()=>resetNotebookFilters('待解决');
$('#notebook-export').onclick=()=>$('#reading-export').click();
$('#overview-goal').innerHTML=$('#reading-goal').innerHTML;
$('#overview-goal').onchange=()=>{
  $('#reading-goal').value=$('#overview-goal').value;
  $('#reading-goal').dispatchEvent(new Event('change'));
};
$('#reading-goal').addEventListener('change',syncReadingOverview);
$('#overview-route').onclick=()=>showTab('route');
