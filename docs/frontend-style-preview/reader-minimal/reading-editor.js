/* Browser drafts never enter model requests or exports. Persisted records use /api/store. */
const entryNames={note:'独立笔记',formula:'公式',clip:'收藏',question:'待解决',review:'读后回顾'};
const undoStack=[];
const entryDialog=document.createElement('dialog');
entryDialog.id='entry-dialog';
entryDialog.setAttribute('aria-labelledby','entry-heading');
entryDialog.innerHTML=`
<form id="entry-form">
 <header><strong id="entry-heading">新建笔记</strong><button type="button" id="entry-close" aria-label="关闭编辑器">×</button></header>
 <label>类型<select id="entry-kind"><option value="note">独立笔记</option><option value="question">问题</option><option value="review">读后回顾</option><option value="formula">公式</option><option value="clip">收藏</option></select></label>
 <label>标题<input id="entry-title" maxlength="500" placeholder="可选"></label>
 <label>标签<input id="entry-tags" placeholder="方法、实验、复现（用逗号分隔）"></label>
 <label>LaTeX<textarea id="entry-tex" rows="3" spellcheck="false" maxlength="8000"></textarea></label>
 <label>我的笔记<textarea id="entry-body" rows="7" maxlength="20000" placeholder="支持标题、列表、粗体、代码和数学公式"></textarea></label>
 <details open><summary>预览</summary><div id="entry-preview"></div></details>
 <footer><span id="entry-status" role="status"></span><button type="button" id="entry-discard">放弃草稿</button><button id="entry-save" class="primary">保存</button></footer>
</form>`;
document.body.appendChild(entryDialog);
const draftCache=new Map();
function readDraft(key) {
  if (!key) return null;
  if (draftCache.has(key)) return draftCache.get(key);
  try { return JSON.parse(localStorage.getItem(key)); } catch { return null; }
}
function writeDraft(key,value) {
  if (!key) return false;
  draftCache.set(key,value);
  try {
    if (value==null) localStorage.removeItem(key);
    else localStorage.setItem(key,JSON.stringify(value));
    return true;
  } catch { return false; }
}
function draftKey(name) {
  if (!state.sha) return null;
  const ws = globalThis.StudyOneWorkspace;
  return ws ? ws.storageKey('draft', state.sha + ':' + name) : 'paperprism-draft:' + state.sha + ':' + name;
}
// Only offer drafts that the current paper's editors can safely reopen.
function resumableDrafts() {
  const prefix=draftKey('');
  if(!prefix) return [];
  const names=new Set();
  function collect(key) {
    if(key?.startsWith(prefix)) names.add(key.slice(prefix.length));
  }
  draftCache.forEach((_,key)=>collect(key));
  try {
    for(let i=0;i<localStorage.length;i++) collect(localStorage.key(i));
  } catch { /* Browser storage may be disabled. In-memory edits still count. */ }
  const result=[],paragraphPrefix='paragraph:'+state.parseVersion+':';
  for(const name of names) {
    const draft=readDraft(prefix+name);
    if(!draft || typeof draft!=='object') continue;
    if(name.startsWith(paragraphPrefix)) {
      const idx=Number(name.slice(paragraphPrefix.length)),para=state.paras[idx];
      if(!para || para.selectable===false || !draft.text || draft.key!==paragraphDraftKey(idx)) continue;
      result.push({label:'第 '+para.page+' 页 · 段落 '+(idx+1)+' 批注',idx});
    } else if(name==='entry:new') {
      result.push({label:'新建'+(entryNames[draft.kind]||'笔记'),record:{}});
    } else if(name==='review:new') {
      result.push({label:'读后回顾',record:{kind:'review'}});
    } else if(name.startsWith('entry:') || name.startsWith('annotation:')) {
      const annotation=name.startsWith('annotation:'),id=name.slice(name.indexOf(':')+1);
      const record=(annotation?state.notes:state.entries)?.find(item=>item.id===id);
      if(!record) continue;
      const label=annotation?'个人批注':entryNames[record.kind]||'笔记';
      result.push({label:label+' · '+String(record.title||record.text||'编辑中').slice(0,28),record,annotation});
    }
  }
  return result;
}
function bindPersistentDraft(editor,i) {
  editor.storage=draftKey('paragraph:'+state.parseVersion+':'+i);
  const prior=readDraft(editor.storage);
  const status=$('#draft-state');
  if (prior?.key===editor.key && !editor.box.value) editor.box.value=prior.text;
  if (editor.box.value) status.textContent='已恢复草稿';
  editor.box.addEventListener('input',()=>{
    if (noteEditor!==editor || !currentSession(editor.path,editor.token)) return;
    const text=editor.box.value;
    const ok=writeDraft(editor.storage,text ? {key:editor.key,text} : null);
    status.textContent=ok ? (text ? '草稿已存本机浏览器' : '') : '无法持久保存，请在关闭前保存批注';
  });
}
function finishPersistentDraft(editor,text) {
  const prior=readDraft(editor.storage);
  if (prior?.key===editor.key && prior.text===text) writeDraft(editor.storage,null);
}
function renderNoteMarkup(root,value) {
  root.replaceChildren();
  let pre=null, list=null, math=null;
  for (const line of String(value || '').split('\n')) {
    if (math) {
      if (line.trim()==='$$') { const box=document.createElement('div');root.append(box);renderReadingMath(box,math.join('\n'));math=null; }
      else math.push(line);
      continue;
    }
    if (/^\x60{3}/.test(line)) {
      if (pre) pre=null;
      else { pre=document.createElement('pre');root.append(pre); }
      list=null;continue;
    }
    if (pre) { pre.append(line+'\n');continue; }
    if (line.trim()==='$$') { math=[];list=null;continue; }
    const heading=line.match(/^(#{1,3})\s+(.+)/), bullet=line.match(/^\s*([-*]|\d+\.)\s+(.+)/);
    const node=document.createElement(heading?'h'+(heading[1].length+2):bullet?'li':'div');
    if (bullet) {
      const tag=bullet[1].endsWith('.')?'ol':'ul';
      if (!list || list.localName!==tag) { list=document.createElement(tag);root.append(list); }
      list.append(node);
    } else { list=null;root.append(node); }
    const content=heading?.[2] || bullet?.[2] || line;
    if (!content) node.append(document.createElement('br'));
    for (const part of content.split(/(\x60[^\x60]+\x60|\*\*[^*]+\*\*)/g)) {
      const tag=/^\x60.+\x60$/.test(part)?'code':/^\*\*.+\*\*$/.test(part)?'strong':'';
      if (!tag) node.append(part);
      else { const inline=document.createElement(tag),n=tag==='code'?1:2;inline.textContent=part.slice(n,-n);node.append(inline); }
    }
  }
  if (math) root.append('$$\n'+math.join('\n'));
  renderInlineMath(root);
}
function refreshEntries() {
  if (state.sel>=0 && $('#parapane').classList.contains('on')) select(state.sel,true);
  syncReadingOverview();
}
async function saveReadingEntry(input) {
  const path=state.path,token=state.annoToken;
  if (!state.doc || !path) return null;
  const item={id:crypto.randomUUID(),tags:[],resolved:false,...input,ts:Math.floor(Date.now()/1000)};
  const ok=await saveStore({entry:item},path);
  if (!ok || !currentSession(path,token)) return null;
  state.entries=[item,...(state.entries || []).filter(e=>e.id!==item.id)];
  syncReadingOverview();
  return item;
}
function notebookScope(){
  return JSON.stringify([$('#notebook-kind').value,$('#notebook-query').value,$('#notebook-tag').value]);
}
function offerUndo(type,item,index,scope,slot) {
  undoStack.push({type,item,index,scope,slot,token:state.annoToken});
  if (undoStack.length>20) undoStack.shift();
  $('#entry-undo').disabled=false;
}
function renderInlineUndo(container,scope) {
  const last=undoStack.at(-1);
  if (!last || last.scope!==scope || last.token!==state.annoToken) return;
  const row=document.createElement('div'),button=document.createElement('button');
  row.className='inline-undo';row.setAttribute('role','status');
  row.textContent=last.type==='note'?'已删除批注':'已删除'+(entryNames[last.item.kind]||'笔记');
  button.textContent='撤销删除';button.disabled=!!last.pending;
  button.onclick=()=>undoDeletion(last,button);
  row.appendChild(button);
  const anchor=typeof scope==='number' ? container.querySelectorAll('.notecard')[last.slot] || container.querySelector('textarea') : container.children[last.slot];
  container.insertBefore(row,anchor||null);
}
async function removeNotebookItem(type,item,button) {
  const path=state.path,token=state.annoToken;
  const scope=notebookScope(),slot=[...$('#notebook-list').children].indexOf(button.closest('article'));
  button.disabled=true;
  try {
    if (!await saveStore({['del_'+type]:item.id},path) || !currentSession(path,token)) return;
    const arr=type==='entry'?state.entries:state.notes;
    const index=arr.findIndex(e=>e.id===item.id);
    if(index<0) return;
    offerUndo(type,arr.splice(index,1)[0],index,scope,slot);refreshEntries();
  } finally {button.disabled=false;}
}
$('#entry-undo').onclick=()=>undoDeletion(undoStack.at(-1),$('#entry-undo'));
async function undoDeletion(last,button){
  if (!last || last.pending || !undoStack.includes(last) || last.token!==state.annoToken) return;
  last.pending=true;button.disabled=true;
  $('#entry-undo').disabled=true;
  try {
    if (!await saveStore({[last.type]:last.item},state.path) || last.token!==state.annoToken) return;
    const arr=last.type==='entry'?state.entries:state.notes;
    if (!arr.some(e=>e.id===last.item.id)) arr.splice(last.index,0,last.item);
    const index=undoStack.indexOf(last);
    if(index>=0) undoStack.splice(index,1);
    refreshEntries();
  } finally {
    last.pending=false;button.disabled=false;
    $('#entry-undo').disabled=!undoStack.length || !!undoStack.at(-1).pending;
    if(undoStack.at(-1)===last) refreshEntries();
  }
}
function addClipButton(root,title,detail,source) {
  renderInlineMath(root);
  const button=document.createElement('button');
  button.textContent='收藏到笔记';root.append(button);
  const path=state.path,token=state.annoToken;
  button.onclick=async()=>{
    if(!currentSession(path,token))return;
    button.disabled=true;
    const snapshot=source?.text ? {page:source.page,idx:source.idx??source.i,text:source.text} : null;
    const saved=await saveReadingEntry({kind:'clip',title:String(title).slice(0,500),detail:String(detail||''),text:'',page:snapshot?.page,source:snapshot});
    button.textContent=saved?'已收藏':'保存失败，重试';button.disabled=!!saved;
  };
}
function reviewTemplate(){
  const sections=[];
  function section(heading,lines){
    // Leave space to write conclusions even in heavily annotated papers.
    const body=['## '+heading];
    let remaining=3500;
    for(const line of lines){
      const text='- '+line.replace(/\s+/g,' ').trim();
      if(text.length>remaining){
        body.push('- 其余内容请查看笔记列表。');break;
      }
      body.push(text);remaining-=text.length+1;
    }
    sections.push(body.join('\n'));
  }
  function pageLabel(page){return page?'第 '+page+' 页 · ':'';}
  section('研究问题与贡献',(state.summary?.tl_dr||[]).map(t=>'摘要摘录 · '+t));
  section('证据与个人判断',state.notes.map(note=>{
    const page=note.anchor_status==='unresolved'||note.idx==null?null:state.paras[note.idx]?.page;
    return (page?pageLabel(page):'待定位 · ')+note.text;
  }));
  const highlights=state.entries.filter(e=>e.kind==='formula'||e.kind==='clip');
  if(highlights.length) section('公式与收藏',highlights.map(e=>pageLabel(e.page)+
    [e.title,e.latex?'$'+e.latex+'$':'',e.text].filter(Boolean).join(' · ')));
  section('局限与未解决问题',[
    ...readingBookmark.bookmarks.filter(b=>b.question).map(b=>pageLabel(b.page)+b.question),
    ...state.entries.filter(e=>e.kind==='question'&&!e.resolved).map(e=>pageLabel(e.page)+[e.title,e.text].filter(Boolean).join(' · '))
  ]);
  return sections.join('\n\n')+'\n\n## 下一步\n- ';
}
function openReadingEditor(record={},annotation=false) {
  if (!state.doc || !state.sha) return warnBar('请先打开论文。');
  const path=state.path,token=state.annoToken;
  const newReview=!record.id && record.kind==='review';
  const key=draftKey(newReview?'review:new':(annotation?'annotation:':'entry:')+(record.id || 'new'));
  const draft=readDraft(key), original=draft || record;
  const form=$('#entry-form'),body=$('#entry-body'),title=$('#entry-title'),tags=$('#entry-tags'),tex=$('#entry-tex'),kind=$('#entry-kind');
  const status=$('#entry-status'),save=$('#entry-save');
  $('#entry-heading').textContent=annotation?'编辑批注':newReview?'整理读后回顾':record.id?'编辑笔记':'新建笔记';
  kind.value=original.kind||'note';title.value=original.title||'';tags.value=(original.tags||[]).join('，');
  tex.value=original.latex||'';body.value=original.text||'';
  kind.disabled=!!record.id || newReview;
  for(const field of [title,tags,kind])field.closest('label').hidden=annotation;
  status.textContent=draft?'已恢复本机草稿':'';
  function values(){
    const data={...record,kind:kind.value,title:title.value.trim(),text:body.value,
      tags:[...new Set(tags.value.split(/[,，、]/).map(s=>s.trim()).filter(Boolean))]};
    if (kind.value==='formula') {
      data.latex=typeof readingTexSource==='function'?readingTexSource(tex.value):tex.value.trim();
      const notice='笔记中的公式已修订，以下复核与释义仅对应原转写。';
      if(record.detail && data.latex!==record.latex && !record.detail.startsWith(notice))data.detail=notice+'\n'+record.detail;
    }
    return data;
  }
  function preview(){
    tex.closest('label').hidden=annotation||kind.value!=='formula';
    const root=$('#entry-preview');renderNoteMarkup(root,body.value);
    if(!tex.closest('label').hidden){
      const box=document.createElement('div');root.prepend(box);renderReadingMath(box,tex.value);
    }
  }
  form.oninput=()=>{
    preview();
    status.textContent=writeDraft(key,values())?'草稿已存本机浏览器':'仅暂存于本页，请及时保存';
  };
  form.onsubmit=async event=>{
    event.preventDefault();
    if(save.disabled || !currentSession(path,token))return;
    const data=values();
    if(data.tags.length>30 || data.tags.some(t=>Array.from(t).length>80)){
      status.textContent='最多 30 个标签，每个不超过 80 个字符。';tags.focus();return;
    }
    if(!data.text.trim() && !data.latex && !record.detail && !record.source?.text) {status.textContent='请填写内容';return;}
    if(data.kind==='formula' && !data.latex){status.textContent='请填写公式';return;}
    save.disabled=true;status.textContent='正在保存…';
    const locked=[...form.elements].filter(el=>el!==save&&!el.disabled);
    for(const el of locked)el.disabled=true;
    entryDialog.oncancel=e=>e.preventDefault();
    let ok;
    try {
      ok=annotation ? await saveStore({edit_note:{id:record.id,text:data.text}},path) : await saveReadingEntry(data);
    } finally {
      for(const el of locked)el.disabled=false;
      entryDialog.oncancel=null;
      save.disabled=false;
    }
    if (!currentSession(path,token) || form.onsubmit!==eventHandler) return;
    if (!ok) {status.textContent='保存失败，草稿已保留';return;}
    if (annotation) record.text=data.text;
    if (JSON.stringify(values())!==JSON.stringify(data)) {status.textContent='已保存前一版，请保存新改动';return;}
    writeDraft(key,null);entryDialog.close();refreshEntries();
  };
  const eventHandler=form.onsubmit;
  $('#entry-discard').onclick=()=>{if(confirm('放弃这份未保存的草稿？')){writeDraft(key,null);entryDialog.close();}};
  save.disabled=false;preview();entryDialog.showModal();body.focus();
}
$('#entry-close').onclick=()=>entryDialog.close();
$('#entry-new').onclick=()=>openReadingEditor();
$('#entry-review').onclick=()=>{
  const review=state.entries?.find(r=>r.kind==='review');
  openReadingEditor(review || {kind:'review',title:'读后回顾',text:reviewTemplate()});
};
$('#pbody').addEventListener('click',event=>{
  const id=event.target.closest('.noteedit')?.dataset.id;
  if(id){const note=state.notes.find(n=>n.id===id);if(note)openReadingEditor(note,true);}
});
