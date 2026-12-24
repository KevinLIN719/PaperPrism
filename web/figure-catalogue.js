const catalogueDrawer=document.createElement('details');catalogueDrawer.style.margin='10px 0';
const catalogueTitle=document.createElement('summary');catalogueTitle.textContent='图表与公式目录';
const catalogueBody=document.createElement('div');catalogueDrawer.append(catalogueTitle,catalogueBody);
$('#catalogue-anchor').before(catalogueDrawer);
let cataloguePath='',cataloguePending=false;
let catalogueVersion=0;
const tableReaderDialog=document.createElement('dialog');
tableReaderDialog.style.cssText='width:min(1100px,calc(100vw - 40px));max-height:calc(100dvh - 40px);padding:20px;background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:14px;overflow:auto;font:inherit';
document.body.appendChild(tableReaderDialog);
let tableReaderRequest=0;
const equationDialog=document.createElement('dialog');equationDialog.style.cssText=tableReaderDialog.style.cssText;document.body.appendChild(equationDialog);
let equationRequest=0;
$('#equation-manual')?.addEventListener('click',()=>{
  if(figureSelection?.manual)openEquationReader(figureSelection);
});
$('#table-manual')?.addEventListener('click',()=>{
  if(figureSelection?.manual)openTableReader({...figureSelection,label:'框选表格'});
});
async function openEquationReader(equation){
  const request=++equationRequest,path=state.path,token=state.annoToken;
  const close=document.createElement('button');close.textContent='返回原文';close.onclick=()=>{equationRequest++;equationDialog.close();};
  const status=document.createElement('p');status.textContent='正在转写并核对公式…';
  const title=document.createElement('h3');title.textContent=`公式 LaTeX 与释义 · 第 ${equation.page} 页`;
  equationDialog.replaceChildren(close,title,status);if(!equationDialog.open)equationDialog.showModal();
  try{
    const response=await fetch('/api/equation-read',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(equation.manual?{path,region:{page:equation.page,bounds:equation.bounds}}:{path,equation_id:equation.id})});
    const data=await response.json();if(!response.ok||data.error)throw new Error(data.error||'公式读取失败');
    if(path!==state.path||token!==state.annoToken)return;
    if(data.meta&&!data.cached){
      usageAdd(data.meta);
      saveStore({usage:state.usage},path);
    }
    if(request!==equationRequest||!equationDialog.open)return;
    status.textContent=data.status==='model_reviewed'?'模型复核已完成，仍请对照原式使用。':
      data.transcription_status==='model_reviewed'?'转写已经模型复核，释义仍有待确认项。':'转写待确认，请先检查原式与不确定项。';
    const source=document.createElement('button');source.textContent='核对原式';source.onclick=()=>{equationDialog.close();locateFigureRecord(equation);};equationDialog.appendChild(source);
    const save=document.createElement('button');save.className='formula-save';save.textContent='保存公式到阅读笔记';let savedId;
    equationDialog.appendChild(save);
    const preview=document.createElement('div');preview.className='equation-preview';equationDialog.appendChild(preview);
    const edit=document.createElement('details'),editTitle=document.createElement('summary');editTitle.textContent='LaTeX 源码与修正';
    const latex=document.createElement('textarea');latex.value=data.result.latex||'';latex.rows=4;latex.setAttribute('aria-label','公式 LaTeX 源码');latex.style.cssText='width:100%;box-sizing:border-box;font-family:monospace';
    edit.append(editTitle,latex);equationDialog.appendChild(edit);
    const transcription=document.createElement('p'),interpretation=document.createElement('p');equationDialog.append(transcription,interpretation);
    const review=data.review||{};
    const reviewNote=value=>value==='model_reviewed'?'同模型第二轮复核完成，非人工验证':value==='needs_review'?'需对照原文复核':'未获得分项复核结果，请对照原文';
    const original=data.result.latex||'';
    const sourceTex=()=>typeof readingTexSource==='function'?readingTexSource(latex.value):latex.value.trim();
    const updatePreview=()=>{
      if(typeof renderReadingMath==='function')renderReadingMath(preview,latex.value);
      else{const raw=document.createElement('pre');raw.textContent=latex.value||'未能可靠转写';preview.replaceChildren(raw);}
      transcription.textContent=sourceTex()===original?`转写状态：${reviewNote(data.transcription_status)}`:'转写状态：用户已修正，尚未重新复核';
      interpretation.textContent=`释义状态：${reviewNote(data.interpretation_status)}${sourceTex()===original?'':'；当前释义对应原转写，修改后须重新核对'}`;
    };latex.addEventListener('input',updatePreview);updatePreview();
    const copy=document.createElement('button');copy.textContent='复制 LaTeX';copy.onclick=async()=>{try{await navigator.clipboard.writeText(sourceTex());copy.textContent='已复制';}catch{edit.open=true;copy.textContent='复制失败，可直接选中源码复制';}};equationDialog.appendChild(copy);
    const meaning=document.createElement('p');meaning.textContent=data.result.meaning;equationDialog.appendChild(meaning);
    if(typeof renderInlineMath==='function')renderInlineMath(meaning);
    const symbols=document.createElement('table');symbols.style.cssText='width:100%;border-collapse:collapse';
    const symbolHead=document.createElement('tr');for(const label of ['符号','含义','证据']){const cell=document.createElement('th');cell.textContent=label;cell.style.textAlign='left';symbolHead.appendChild(cell);}symbols.appendChild(symbolHead);
    for(const symbol of data.result.symbols){const row=document.createElement('tr'),math=document.createElement('td'),definition=document.createElement('td'),evidence=document.createElement('td');
      if(typeof renderReadingMath==='function')renderReadingMath(math,symbol.symbol,false);else math.textContent=symbol.symbol;
      definition.textContent=symbol.meaning;
      if(typeof renderInlineMath==='function')renderInlineMath(definition);
      if(!symbol.sources.length)evidence.textContent='所给材料未提供定义证据';
      for(const idx of symbol.sources){
        const cite=document.createElement('button');cite.textContent='原文段 '+(idx+1);
        cite.onclick=()=>{equationDialog.close();revealPara(idx);};evidence.appendChild(cite);
      }
      for(const cell of [math,definition,evidence])cell.style.cssText='padding:8px;border-bottom:1px solid var(--line);vertical-align:top';row.append(math,definition,evidence);symbols.appendChild(row);}
    if(data.result.symbols.length)equationDialog.appendChild(symbols);
    for(const [heading,values] of [['理解条件',data.result.assumptions],['待确认（仅针对所给材料）',data.result.uncertainties],['核对意见',review.issues||[]]]){
      if(!values.length)continue;
      const details=document.createElement('details'),title=document.createElement('summary');title.textContent=`${heading}（${values.length}）`;details.open=heading==='核对意见';details.appendChild(title);equationDialog.appendChild(details);
      for(const text of values){const p=document.createElement('p');p.textContent=text;details.appendChild(p);if(typeof renderInlineMath==='function')renderInlineMath(p);}
    }
    for(const source of data.sources.filter(s=>data.result.sources.includes(s.idx)||data.result.symbols.some(v=>v.sources.includes(s.idx)))){const b=document.createElement('button');b.textContent=`原文段 ${source.idx+1} · 第 ${source.page} 页`;b.onclick=()=>{equationDialog.close();revealPara(source.idx);};equationDialog.appendChild(b);}
    const note=document.createElement('textarea');note.rows=3;note.placeholder='个人备注';note.setAttribute('aria-label','公式个人备注');note.style.cssText='display:block;width:100%;box-sizing:border-box;margin:12px 0';equationDialog.appendChild(note);
    save.onclick=async()=>{
      if(request!==equationRequest||path!==state.path||token!==state.annoToken)return;
      save.disabled=true;
      try{
        if(typeof saveReadingEntry!=='function')throw new Error('阅读笔记暂不可用');
        const mathLabel=s=>typeof readingTexSource==='function'?'\\('+readingTexSource(s)+'\\)':s;
        const detail=[`原始转写：${original||'未能可靠转写'}`,`原始释义：${data.result.meaning}`,...data.result.symbols.map(s=>`${mathLabel(s.symbol)}：${s.meaning}；证据：${s.sources.map(i=>`原文段 ${i+1}`).join('、')||'未提供'}`),transcription.textContent,interpretation.textContent,...data.result.assumptions.map(s=>`条件：${s}`),...data.result.uncertainties.map(s=>`待确认：${s}`),...(review.issues||[]).map(s=>`核对意见：${s}`),...data.sources.filter(s=>data.result.sources.includes(s.idx)||data.result.symbols.some(v=>v.sources.includes(s.idx))).map(s=>`原文段 ${s.idx+1}（第 ${s.page} 页）：${s.text}`)].join('\n');
        const entry=await saveReadingEntry({...(savedId?{id:savedId}:{}),kind:'formula',title:`公式 · 第 ${equation.page} 页`,text:note.value,latex:sourceTex(),page:equation.page,bounds:equation.bounds,detail});
        if(entry){savedId=entry.id;save.textContent='已保存，可继续更新';}else save.textContent='保存未完成，请重试';
      }catch(error){save.textContent=error.message||'保存失败，请重试';}finally{save.disabled=false;}
    };
  }catch(error){if(request===equationRequest)status.textContent=error.message||String(error);}
}
let pageQueue=Promise.resolve(),activePageRequest=null;
const pageItems=new Map(),captionItems=new Map();
function resetFigureCatalogue(){
  activePageRequest?.abort();activePageRequest=null;pageQueue=Promise.resolve();
  pageItems.clear();captionItems.clear();
  catalogueVersion++;cataloguePath='';cataloguePending=false;catalogueBody.replaceChildren();
  catalogueDrawer.open=false;tableReaderRequest++;tableReaderDialog.close();equationRequest++;equationDialog.close();
}
function chooseCatalogueRegion(item,region){
  if (readingByRegion()) return;
  if (typeof globalThis.discussFigureRegion === 'function') return globalThis.discussFigureRegion(region,item.label);
  clearFigure();
  figureSelection={...region,context:{...collectFigureContext(state.paras,region,state.sizes,item),item_id:item.id}};
  $('#figure-preview').hidden=true;$('#figure-preview').removeAttribute('src');$('#figure-result').replaceChildren();
  $('#figure-explain').hidden=false;$('#figure-explain').disabled=false;$('#figure-explain').textContent='解读图表';
  $('#figure-return').hidden=$('#figure-clear').hidden=false;
  $('#figure-status').textContent=`${item.label} · 自动候选范围，请确认后解读或重新框选。`;
  locateFigureRecord(region);showTab('figure');
}
function appendCatalogueLinks(root,i){
  const item=captionItems.get(i);
  if(!item)return;
  const action=(text,fn)=>{
    const b=document.createElement('button');b.textContent=text;b.onclick=fn;b.style.margin='4px';
    root.appendChild(b);
  };
  if(item.kind==='table')action('阅读表格',()=>openTableReader(item));
  item.regions.forEach((r,n)=>action(item.regions.length===1?'查看选区':'选区 '+(n+1),()=>chooseCatalogueRegion(item,r)));
}
function paintPageTargets(wrap,pno,items){
  const size=state.sizes[String(pno)];
  if(!size)return;
  for(const item of items){
    if(!item.id || item.page!==pno || item.regions.length!==1)continue;
    // Verified landscape tables already carry bounds in the original PDF coordinates.
    if(item.rotation && !(item.kind==='table' && item.verified_grid))continue;
    const region=item.regions[0];
    if(region.page!==pno || region.bounds.some(v=>!Number.isFinite(v)||v<0||v>1))continue;
    const [x,y,right,bottom]=region.bounds;
    if((right-x)*size[0]<24 || (bottom-y)*size[1]<16)continue;
    const idx=item.idx,cap=item.caption_bounds;
    if(Number.isInteger(idx)){
      const para=state.paras[idx];
      if(!para || para.kind!=='caption' || para.selectable===false || para.page!==pno)continue;
      captionItems.set(idx,item);
      if(state.sel===idx)renderFigureLinks(idx);
      const hits=Array.from(wrap.querySelectorAll('.hit.caption[data-i="'+idx+'"]'));
      // Keep the paragraph identity and the saved source untouched. Replace
      // only the visual overlay when there is verified geometry or just a title.
      const titleOnly=para.rects.every(r=>r.page===pno && r.bbox[1]>=cap[1]*size[1]-4 && r.bbox[3]<=cap[3]*size[1]+4);
      if(!hits.length || (!item.verified_grid && !titleOnly))continue;
      if(!item.verified_grid && Math.min(bottom,cap[3])-Math.max(y,cap[1])>0.005)continue;
      const title=hits[0];
      placeFigureBox(title,cap);
      hits.slice(1).forEach(el=>el.remove());
      const body=title.cloneNode(false);
      body.dataset.pageItem=item.id;
      placeFigureBox(body,region.bounds);
      wrap.appendChild(body);
    }else{
      // Independent catalogue entries do not have paragraph numbers. Keep
      // unverified regions behind normal text so they cannot steal a click.
      const button=document.createElement('button');
      button.type='button';button.className='page-index-target';button.dataset.pageItem=item.id;
      button.title=item.label+(item.kind==='table'?' · 阅读表格':' · 查看选区');
      button.setAttribute('aria-label',button.title);
      placeFigureBox(button,region.bounds);
      button.onclick=()=>{
        if(figureMode)return;
        if(item.kind==='table')openTableReader(item);
        else chooseCatalogueRegion(item,region);
      };
      wrap.insertBefore(button,item.verified_grid?null:wrap.querySelector('.hit'));
    }
  }
}
function requestPageTargets(wrap,pno){
  if (readingByRegion()) return;
  const path=state.path,sha=state.sha,version=catalogueVersion;
  if(!path||!sha)return;
  const current=()=>version===catalogueVersion && path===state.path && sha===state.sha && wrap.isConnected;
  pageQueue=pageQueue.then(async()=>{
    if(!current())return;
    if(!pageItems.has(pno)){
      const controller=new AbortController();
      activePageRequest=controller;
      try{
        const response=await fetch('/api/figure-catalogue',{method:'POST',signal:controller.signal,
          headers:{'Content-Type':'application/json'},body:JSON.stringify({path,sha,page:pno})});
        if(!response.ok || version!==catalogueVersion)return;
        const data=await response.json();
        if(version!==catalogueVersion || !Array.isArray(data.items))return;
        pageItems.set(pno,data.items);
      }finally{if(activePageRequest===controller)activePageRequest=null;}
    }
    if(current())paintPageTargets(wrap,pno,pageItems.get(pno));
  }).catch(error=>{if(error.name!=='AbortError')console.warn('单页图表定位失败',error);});
}
function locateCatalogueItem(item) {
  if (Number.isInteger(item.idx)) return revealPara(item.idx);
  const bounds=item.caption_bounds || item.bounds;
  if (bounds) locateFigureRecord({page:item.page,bounds});
}
function tableRowClip(item,segment,row){
  const header=row.header||segment.header||[];
  const values=Array.from({length:Math.max(header.length,row.cells.length)},(_,i)=>{
    const value=row.cells[i];
    return (header[i]||'列 '+(i+1))+' · '+(value==null || value===''?'（空白）':value);
  });
  const label=item.label||'表格';
  const source=[segment.caption||item.caption||label,segment.header_note,row.section,
    row.group_label?'跨行标签 · '+row.group_label:'',...values,segment.warning].filter(Boolean).join('\n');
  const title=[label,row.group_label,...row.cells.slice(0,2)].filter(Boolean).join(' · ').replace(/\s+/g,' ');
  return {kind:'clip',title:Array.from(title).slice(0,160).join(''),
    text:'',tags:['表格'],page:row.page,bounds:row.bounds,
    source:{kind:'table-row',page:row.page,item_id:segment.item_id||item.id,text:source}};
}
function tableSections(segment){
  const sections=[];
  for(const row of segment.rows){
    const header=row.header||segment.header||[];
    const last=sections[sections.length-1];
    if(!last || last.title!==row.section || last.header.length!==header.length ||
       header.some((h,i)=>last.header[i]!==h)){
      sections.push({title:row.section,header,rows:[]});
    }
    sections[sections.length-1].rows.push(row);
  }
  return sections;
}
async function openTableReader(item){
  const path=state.path,token=state.annoToken,request=++tableReaderRequest;
  const close=document.createElement('button');close.textContent='← 返回原文';close.onclick=()=>tableReaderDialog.close();
  const title=document.createElement('h3');title.textContent=`${item.label} · 表格阅读`;
  const status=document.createElement('p');status.className='hint';status.setAttribute('role','status');
  status.textContent=item.manual?'正在从选区读取本地表格…':'正在提取原生表格与续页…';
  const content=document.createElement('div');
  tableReaderDialog.replaceChildren(close,title,status,content);if(!tableReaderDialog.open)tableReaderDialog.showModal();
  const sourceButton=(text,source)=>{
    const button=document.createElement('button');button.textContent=text;
    button.onclick=()=>{tableReaderDialog.close();if(source.bounds)locateFigureRecord(source);else locateCatalogueItem(source);};
    return button;
  };
  function collectButton(segment,row){
    const button=document.createElement('button'),clip=tableRowClip(item,segment,row);
    const alreadySaved=()=>state.entries?.some(e=>e.source?.kind==='table-row' && e.page===clip.page &&
      e.source.text===clip.source.text && JSON.stringify(e.bounds)===JSON.stringify(clip.bounds));
    function saved(){button.textContent='已收藏';button.disabled=true;}
    button.textContent='收藏此行';
    if(alreadySaved()) saved();
    button.onclick=async()=>{
      if(button.disabled || path!==state.path || token!==state.annoToken || request!==tableReaderRequest)return;
      if(alreadySaved())return saved();
      button.disabled=true;
      try {
        if(await saveReadingEntry(clip))return saved();
      }catch(error){console.warn('表格行保存失败',error);}
      button.textContent='重试收藏';button.disabled=false;
    };
    return button;
  }
  function drawTable(header,rows,segments){
    const scroll=document.createElement('div');scroll.className='table-reader-scroll';
    scroll.tabIndex=0;scroll.setAttribute('aria-label',item.label+' 数据和原文定位');
    const table=document.createElement('table');table.style.cssText='width:100%;border-collapse:collapse;font-size:13px;line-height:1.6';
    const columns=Math.max(header.length,...rows.map(row=>row.cells.length),0);
      if(columns>=8){
        const hint=document.createElement('p');hint.className='hint';hint.textContent='宽表可左右滚动查看全部列。';content.appendChild(hint);
        scroll.tabIndex=0;scroll.title='左右滚动查看全部列';table.style.minWidth=`${columns*80+180}px`;
      }
    const head=document.createElement('tr');
    for(const text of [...Array.from({length:columns},(_,i)=>header[i]||`列 ${i+1}`),'原文与收藏']){
      const th=document.createElement('th');th.textContent=text;th.style.cssText='text-align:left;padding:8px 10px;background:var(--button-soft);border-bottom:1px solid var(--line);white-space:pre-wrap';head.appendChild(th);
    }
    const thead=document.createElement('thead');thead.appendChild(head);table.appendChild(thead);
    const body=document.createElement('tbody');
    for(const row of rows){
      const tr=document.createElement('tr');
      for(let index=0;index<columns;index++){
        const td=document.createElement('td');td.textContent=row.cells[index] ?? '';td.style.cssText='vertical-align:top;padding:7px 10px;border-bottom:1px solid var(--line);white-space:pre-wrap';tr.appendChild(td);
          if(columns>=8 && index===0)td.style.minWidth='160px';
      }
      const source=document.createElement('td');source.style.cssText='padding:5px;white-space:nowrap;vertical-align:top';
      source.appendChild(sourceButton(`第 ${row.page} 页`,row));
      const segment=segments.find(s=>s.page===row.page);
      if(segment && row.bounds)source.appendChild(collectButton(segment,row));
      tr.appendChild(source);body.appendChild(tr);
    }
    table.appendChild(body);scroll.appendChild(table);content.appendChild(scroll);
  }
  try{
    const target=item.manual?{path,page:item.page,bounds:item.bounds}:item.id?{path,item_id:item.id}:{path,idx:item.idx};
    const response=await fetch(item.manual?'/api/table-region':'/api/table-read',
      {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(target)});
    const data=await response.json();if(!response.ok || data.error)throw new Error(data.error || '表格读取失败');
    const current=()=>path===state.path&&token===state.annoToken&&request===tableReaderRequest&&tableReaderDialog.open;
    if(!current())return;
    const preview=data.segments.length===1&&data.segments[0].preview_targets?.length;
    status.textContent=preview
      ? `原表有 ${preview} 个可定位的位置。单元格内容尚未可靠识别，暂不提供按行摘录。`
      : `${data.message} ${data.note}`;
    if(item.manual){
      const hint=document.createElement('p');hint.className='hint';
      hint.textContent='请对照下方原图核对。需要解释内容时，可返回选区并选择「解读图表」。';
      content.appendChild(hint);
    }
    for(const segment of data.segments){
      const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent=`第 ${segment.page} 页 · 表注与原文`;
      const caption=document.createElement('p');caption.textContent=segment.caption;
      details.append(summary,caption,sourceButton('查看原页',segment));content.appendChild(details);
      if(typeof addTableOriginal==='function'){
        addTableOriginal(content,segment,sourceButton,tableReaderDialog,current,
          item.manual||(!segment.rows.length&&data.segments.length===1));
      }
      if(segment.header_note){const note=document.createElement('p');note.className='hint';note.textContent=`原表表头：${segment.header_note}`;content.appendChild(note);}
      if(data.mode==='separate'){
        if(segment.warning&&(!preview||segment.issue)){const hint=document.createElement('p');hint.className='hint';hint.textContent=segment.warning;content.appendChild(hint);}
        for(const section of tableSections(segment)){
          if(section.title){
            const heading=document.createElement('h4');heading.textContent=section.title;
            content.appendChild(heading);
          }
          drawTable(section.header,section.rows,[segment]);
        }
      }
    }
    if(data.mode==='merged')drawTable(data.header,data.rows,data.segments);
  }catch(error){if(request===tableReaderRequest)status.textContent=error.message || String(error);}
}
catalogueDrawer.addEventListener('toggle',async()=>{
  if(!catalogueDrawer.open || readingByRegion())return;
  if(cataloguePath===state.path && catalogueBody.childElementCount)return;
  if(cataloguePending)return;
  const path=state.path,token=state.annoToken;
  const version=catalogueVersion;
  if(!path){catalogueBody.textContent='请先打开论文';return;}
  cataloguePending=true;catalogueBody.textContent='正在整理图表与可识别标签…';
  try{
    const response=await fetch('/api/figure-catalogue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path})});
    const data=await response.json();if(!response.ok || data.error)throw new Error(data.error || '目录生成失败');
    if(path!==state.path || token!==state.annoToken || version!==catalogueVersion)return;
    cataloguePath=path;catalogueBody.replaceChildren();
    const hint=document.createElement('p');hint.className='hint';hint.textContent='逐页索引包含正文、后置图表及附录。选区为自动候选，请核对范围；表格提取结果另行检查。';catalogueBody.appendChild(hint);
    for(const item of data.items){
      const row=document.createElement('details'),title=document.createElement('summary');title.textContent=`${item.label} · 第 ${item.page} 页${item.continued ? ' · 续表' : ''}`;row.appendChild(title);
      const caption=document.createElement('p');caption.textContent=item.caption;row.appendChild(caption);
      const button=(text,action)=>{const b=document.createElement('button');b.textContent=text;b.style.margin='3px';b.onclick=action;row.appendChild(b);return b;};
      button('查看图注',()=>locateCatalogueItem(item));
      if(item.kind==='table')button((item.continuation_ids || item.continuations).length?'合并阅读续表':'阅读表格',()=>openTableReader(item));
      if(item.geometry_status==='caption_only'){
        const note=document.createElement('p');note.className='hint';note.textContent='已找到图注，图区边界尚未确认，可查看原页手动框选。';row.appendChild(note);
      }
      item.regions.forEach((region,index)=>button(`选区 ${index+1}`,()=>chooseCatalogueRegion(item,region)));
      for(const panel of item.panels)button(panel.label,()=>{
        const size=state.sizes[String(panel.page)] || [612,792];
        locateFigureRecord({page:panel.page,bounds:panel.bbox.map((v,n)=>v/size[n%2])});
      });
      if(item.continuation_ids){
        for(const id of item.continuation_ids){const target=data.items.find(other=>other.id===id);if(target)button('查看续接页',()=>locateCatalogueItem(target));}
      }else for(const idx of item.continuations)button('查看续接页',()=>revealPara(idx));
      catalogueBody.appendChild(row);
    }
    if(!data.items.length)catalogueBody.textContent='逐页扫描未找到可确认的图注，可继续手动框选。';
    if(data.equations?.length){
      const group=document.createElement('details'),heading=document.createElement('summary');heading.textContent=`公式候选 · ${data.equations.length} 项`;group.appendChild(heading);
      const note=document.createElement('p');note.className='hint';note.textContent='点页码在本机定位。点「LaTeX 与释义」会发送选区和附近原文给视觉模型，转写和复核可能计费。结果可保存到「笔记 → 公式」。';group.appendChild(note);
      for(const [index,equation] of data.equations.entries()){
        const b=document.createElement('button');b.textContent=`公式 ${index+1} · 第 ${equation.page} 页`;b.style.margin='3px';
        b.className='equation-location';
        b.onclick=()=>locateFigureRecord(equation);
        const read=document.createElement('button');read.className='equation-read';read.textContent='LaTeX 与释义';read.onclick=()=>openEquationReader(equation);
        const row=document.createElement('div');row.append(b,read);group.appendChild(row);
      }
      catalogueBody.prepend(group);
    }else{
      const empty=document.createElement('p');empty.className='hint';empty.textContent='未检测到公式候选，可用「区域解读」手动选择公式。';catalogueBody.prepend(empty);
    }
  }catch(error){if(version===catalogueVersion)catalogueBody.textContent=error.message || String(error);}finally{if(version===catalogueVersion)cataloguePending=false;}
});
