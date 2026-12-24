/* Assemble offline reading notes from saved records with source snapshots preserved. */
function buildReadingExport(bundle) {
  const sources=[],sections=[];
  function source(item) {
    if (!item?.text) return null;
    const match=sources.find(s=>s.page===item.page && s.idx===item.idx && s.text===item.text);
    if (match) return match.id;
    const id='source-'+(sources.length+1);
    sources.push({...item,id});return id;
  }
  function current(idx) {
    const para=bundle.paras[idx];
    return para ? source({idx,page:para.page,text:para.text}) : null;
  }
  const add=(title,blocks)=>{if(blocks.length) sections.push({title,blocks});};
  const summary=bundle.summary;
  if (summary) {
    add('论文概括',(summary.tl_dr || []).map(text=>({text,refs:[]})));
    add('核心主张',(summary.claims || []).map(claim=>({
      title:claim.claim,
      text:`${claim.statement_type || '旧记录待核对'} · 强度 ${claim.strength || '未标注'}\n${claim.evidence || ''}`,
      refs:[current(claim.idx),...(claim.evidence_sources || []).map(s=>source(s))].filter(Boolean)
    })));
  }
  add('我的批注',(bundle.notes || []).map(note=>{
    const pending=note.anchor_status==='unresolved' || note.idx==null;
    const indices=note.anchor_indices?.length ? note.anchor_indices : [note.idx];
    const refs=pending ? [] : indices.map(current);
    if (note.source?.text) refs.push(source(note.source));
    return {title:pending ? (refs.length?'待重新定位 · 原始快照':'待重新定位 · 缺少原始快照') : '',unresolved:pending,text:note.text,refs:[...new Set(refs.filter(Boolean))]};
  }));
  add('书签与未解问题',(bundle.bookmarks || []).map(mark=>({
    title:`第 ${mark.page} 页 · ${mark.question || '未填写问题'}`,
    text:`书签颜色 ${mark.color || '#ffffff'}`,
    refs:[source({page:mark.page,text:mark.text,idx:mark.idx})].filter(Boolean)
  })));
  add('讨论记录',(bundle.asks || []).filter(ask=>!ask.pending).map(ask=>{
    const evidence=ask.evidence;
    const records=evidence ? evidence.sources.filter(s=>evidence.cited.includes(s.idx)) : ask.sources || [];
    const warnings=[];
    if (evidence?.legacy) warnings.push('旧记录的当次输入未核实，以下保留当前可用来源。');
    if (evidence?.invalid.length) warnings.push('来源未核实的段号：'+evidence.invalid.join('、'));
    return {title:ask.q,text:[ask.a,...warnings].filter(Boolean).join('\n'),refs:records.map(s=>source(s)).filter(Boolean)};
  }));
  add('图表解读',(bundle.figures || []).map(record=>({
    title:record.title,
    text:[`选区坐标 ${JSON.stringify(record.bounds)}`,
      ...[['reading','怎么看'],['observations','图中观察'],['claim','作者主张与解释'],['limits','支持边界与未知项']]
        .map(([key,title])=>record.result?.[key] ? title+'\n'+record.result[key] : '')].filter(Boolean).join('\n\n'),
    refs:(record.sources || []).map(s=>source(s)).filter(Boolean)
  })));
  for (const [kind,label] of Object.entries({note:'独立笔记',formula:'公式',clip:'收藏',question:'问题',review:'读后回顾'})) {
    add(label,(bundle.entries||[]).filter(e=>e.kind===kind).map(e=>({
      title:[e.title,e.page?'第 '+e.page+' 页':'',kind==='question'?(e.resolved?'已解决':'待解决'):''].filter(Boolean).join(' · '),
      text:[e.text,(e.tags||[]).map(t=>'#'+t).join(' '),e.detail?'模型内容与来源\n'+e.detail:''].filter(Boolean).join('\n\n'),
      latex:e.latex && typeof readingTexSource==='function'?readingTexSource(e.latex):e.latex,refs:[source(e.source)].filter(Boolean)
    })));
  }
  if(bundle.include){
    const selected=sections.filter(s=>bundle.include.includes(s.title));
    const ids=new Set(selected.flatMap(s=>s.blocks.flatMap(b=>b.refs)));
    return {title:bundle.title,date:bundle.date,sections:selected,sources:sources.filter(s=>ids.has(s.id))};
  }
  return {title:bundle.title,date:bundle.date,sections,sources};
}
function exportSummary(sections){
  const sources=new Set(),warnings=[];
  let total=0;
  for(const section of sections){
    total+=section.blocks.length;
    let missing=0,unresolved=0;
    for(const block of section.blocks){
      for(const id of block.refs) sources.add(id);
      if(!block.refs.length) missing++;
      if(block.unresolved) unresolved++;
    }
    if(missing && ['核心主张','我的批注','讨论记录','书签与未解问题','图表解读'].includes(section.title))
      warnings.push(section.title+'中有 '+missing+' 条未附原文快照。');
    if(unresolved) warnings.push(unresolved+' 条批注仍待定位。');
  }
  return '已选 '+sections.length+' 类，共 '+total+' 条，附 '+sources.size+' 份原文快照。仅导出已保存内容。'+warnings.join('');
}
function readingExportMarkdown(doc) {
  const lines=[`# ${doc.title}`,`导出时间 ${doc.date}`,''];
  for (const section of doc.sections) {
    lines.push('## '+section.title,'');
    for (const block of section.blocks) {
      if (block.title) lines.push('### '+block.title,'');
      if(block.latex) lines.push('$$',block.latex,'$$','');
      lines.push(block.text || '');
      if (block.refs.length) lines.push('',block.refs.map(id=>`[原文 ${id.replace('source-','')}](#${id})`).join(' · '));
      lines.push('');
    }
  }
  if (doc.sources.length) lines.push('## 原文来源','');
  for (const s of doc.sources) {
    lines.push(`<a id="${s.id}"></a>`,`### 原文 ${s.id.replace('source-','')} · 第 ${s.page || '未知'} 页${s.idx != null ? ' · 段号 '+s.idx : ''}`,'');
    if(s.kind==='table-row'){
      // Keep literal cell content, including angle brackets, pipes and line breaks.
      const fence='`'.repeat((s.text.match(/`+/g)||[]).reduce((n,v)=>Math.max(n,v.length+1),3));
      lines.push(fence+'text',s.text,fence,'');
    }else lines.push(s.text,'');
  }
  return lines.join('\n');
}
function readingExportHTML(doc) {
  const escape=value=>String(value ?? '').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  // Embed native MathML. Export needs neither script execution nor an external font server.
  function formatted(block){
    if(typeof renderNoteMarkup!=='function')return escape([block.latex,block.text].filter(Boolean).join('\n'));
    const root=document.createElement('div');
    renderNoteMarkup(root,block.text);
    if(block.latex){
      const formula=document.createElement('div');renderReadingMath(formula,block.latex);root.prepend(formula);
    }
    for(const node of root.querySelectorAll('.katex')){
      const math=node.querySelector('math');
      if(math)node.replaceWith(math);
    }
    return root.innerHTML;
  }
  const sections=doc.sections.map(section=>`<section><h2>${escape(section.title)}</h2>${section.blocks.map(block=>
    `<article>${block.title ? `<h3>${escape(block.title)}</h3>` : ''}<div class="text">${formatted(block)}</div><p>${block.refs.map(id=>`<a href="#${id}">原文 ${escape(id.replace('source-',''))}</a>`).join(' · ')}</p></article>`).join('')}</section>`).join('');
  const sources=doc.sources.map(s=>`<article id="${s.id}"><h3>原文 ${s.id.replace('source-','')} · 第 ${escape(s.page || '未知')} 页${s.idx != null ? ' · 段号 '+escape(s.idx) : ''}</h3><div class="text">${escape(s.text)}</div></article>`).join('');
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(doc.title)}</title><style>body{max-width:880px;margin:40px auto;padding:0 24px;background:#fffdf8;color:#30281f;font:15px/1.8 system-ui,sans-serif}h1,h2,h3{line-height:1.4}h2{margin-top:32px}article{margin:18px 0;padding:16px;border:1px solid #e4ddcf;border-radius:8px;break-inside:avoid}a{color:#a4512b}.text{white-space:pre-wrap;overflow-wrap:anywhere}small{color:#8a8275}@media print{body{max-width:none;margin:0;background:white}a{color:inherit}}</style><h1>${escape(doc.title)}</h1><small>导出时间 ${escape(doc.date)}</small>${sections}${sources ? '<section><h2>原文来源</h2>'+sources+'</section>' : ''}</html>`;
}

const exportButton=document.createElement('button');exportButton.textContent='导出笔记';exportButton.id='reading-export';
$('#setbtn').before(exportButton);
const exportDialog=document.createElement('dialog');
exportDialog.style.cssText='max-width:360px;background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:12px;padding:20px;font:inherit';
const exportTitle=document.createElement('h3');exportTitle.textContent='导出阅读笔记';
const exportHint=document.createElement('p');exportHint.textContent='保存已有阅读记录及原文来源，离线继续查看。';
const exportFormat=document.createElement('select');exportFormat.setAttribute('aria-label','导出格式');
for (const [value,text] of [['md','Markdown（便于编辑）'],['html','HTML（浏览器查看／打印）']]) {
  const option=document.createElement('option');option.value=value;option.textContent=text;exportFormat.appendChild(option);
}
const exportStatus=document.createElement('p');exportStatus.setAttribute('role','status');
const exportCancel=document.createElement('button');exportCancel.textContent='取消';exportCancel.onclick=()=>exportDialog.close();
const exportSave=document.createElement('button');exportSave.textContent='下载';
const exportActions=document.createElement('div');exportActions.style.cssText='display:flex;justify-content:flex-end;gap:8px;margin-top:16px';exportActions.append(exportCancel,exportSave);
const exportSections=document.createElement('fieldset');
exportSections.style.cssText='display:flex;flex-wrap:wrap;gap:6px 12px;border:1px solid #ccc;margin:14px 0';
function currentExport(title,include){
  return buildReadingExport({title,date:new Date().toLocaleString('zh-CN'),paras:state.paras,summary:state.summary,
    notes:state.notes,bookmarks:readingBookmark.bookmarks,figures:figureRecords,entries:state.entries,include,
    asks:state.asks.map(ask=>({...ask,evidence:askCitationState(ask,state.paras)}))});
}
function selectedExport(title){
  return currentExport(title,[...exportSections.querySelectorAll('input:checked')].map(input=>input.value));
}
const exportDrafts=document.createElement('details');
exportDrafts.className='export-drafts';
function updateExportDrafts(){
  const drafts=resumableDrafts(),path=state.path,token=state.annoToken;
  exportDrafts.replaceChildren();
  exportDrafts.open=false;
  exportDrafts.hidden=!drafts.length;
  if(!drafts.length) return;
  const summary=document.createElement('summary');
  summary.textContent=drafts.length+' 份草稿未导出 · 展开继续编辑';
  exportDrafts.appendChild(summary);
  for(const draft of drafts){
    const button=document.createElement('button');
    button.type='button';button.textContent=draft.label;
    button.onclick=async()=>{
      if(!currentSession(path,token))return;
      exportDialog.close();
      if(draft.idx==null) return openReadingEditor(draft.record,draft.annotation);
      await revealPara(draft.idx);
      if(currentSession(path,token) && state.sel===draft.idx) $('#notetext')?.focus();
    };
    exportDrafts.appendChild(button);
  }
}
exportDialog.append(exportTitle,exportHint,exportFormat,exportSections,exportStatus,exportDrafts,exportActions);document.body.appendChild(exportDialog);
exportButton.onclick=()=>{
  exportSections.replaceChildren();
  updateExportDrafts();
  const {sections}=currentExport('');
  exportSections.onchange=()=>{
    const checked=new Set([...exportSections.querySelectorAll('input:checked')].map(input=>input.value));
    exportSave.disabled=!checked.size;
    exportStatus.textContent=sections.length ? exportSummary(sections.filter(s=>checked.has(s.title))) : '暂无可导出的记录。';
  };
  for(const section of sections){
    const label=document.createElement('label'),input=document.createElement('input');
    input.type='checkbox';input.checked=true;input.value=section.title;
    label.append(input,' '+section.title+' ('+section.blocks.length+')');exportSections.appendChild(label);
  }
  if (!state.path || !state.paras.length) {exportStatus.textContent='请先打开一篇论文。';exportSave.disabled=true;}
  else exportSections.onchange();
  exportDialog.showModal();
};
exportSave.onclick=()=>{
  const title=state.path.split('/').pop().replace(/\.pdf$/i,'');
  const doc=selectedExport(title);
  const html=exportFormat.value==='html';
  const form=document.createElement('form');form.method='POST';form.action=globalThis.StudyOneWorkspace ? globalThis.StudyOneWorkspace.apiUrl('/api/export-notes') : '/api/export-notes';form.hidden=true;
  for(const [name,value] of [['name',title+'-阅读笔记.'+(html ? 'html' : 'md')],['content',html ? readingExportHTML(doc) : readingExportMarkdown(doc)]]) {
    const field=document.createElement('input');field.type='hidden';field.name=name;field.value=value;form.appendChild(field);
  }
  document.body.appendChild(form);form.submit();form.remove();exportDialog.close();
};
