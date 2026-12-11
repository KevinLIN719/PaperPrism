const themes = {
  warm: {letter:'A', name:'暖色仪表盘', caption:'陶土色外框 · 奶油白面板 · 青绿操作', source:'warm-dashboard'},
  minimal: {letter:'B', name:'极简扁平', caption:'黑白结构 · 直角分区 · 高亮标记', source:'minimalist-flat'},
  clean: {letter:'C', name:'企业简洁', caption:'蓝灰工作区 · 清晰导航 · 紧凑工具栏', source:'corporate-clean'},
  dark: {letter:'D', name:'暗黑模式', caption:'深板岩界面 · 分层面板 · 蓝色焦点', source:'dark-mode'},
};
const theme = themes[document.body.dataset.style];
let page = 1;
let zoom = 100;
const storageKey = 'paperprism-style-preview-notes';
const $ = selector => document.querySelector(selector);
document.title = `PaperPrism · ${theme.letter} ${theme.name}`;
document.body.innerHTML = `
  <header class="preview-bar">
    <a href="index.html">风格对比</a>
    <nav aria-label="候选风格">${Object.entries(themes).map(([key,t])=>`<a href="${key}.html" ${key===document.body.dataset.style?'aria-current="page"':''}>${t.letter} ${t.name}</a>`).join('')}</nav>
    <a class="source" href="https://www.stylekit.top/zh/styles/${theme.source}" target="_blank" rel="noreferrer">StyleKit 参考</a>
  </header>
  <div class="workspace">
    <aside class="navigation">
      <a class="brand" href="index.html"><span class="brand-icon">P</span>PaperPrism</a>
      <button class="library-button" id="library-toggle">我的书库 <span>3</span></button>
      <div class="nav-label">正在阅读</div>
      <div class="current-paper"><span class="paper-mini">PDF</span><div><strong>Attention Is All You Need</strong><small>Vaswani et al. · 2017</small></div></div>
      <div class="nav-label">论文目录</div>
      <nav class="outline" aria-label="论文目录">
        <button data-page="1" class="active">Abstract</button>
        <button data-page="2">Introduction</button>
        <button data-page="2">Background</button>
        <button data-page="3">Model Architecture</button>
      </nav>

      <footer class="navigation-footer">本地阅读工作台<small>界面选型原型 · 示例内容</small></footer>
    </aside>
    <main class="main">
      <header class="document-header"><div><div class="breadcrumb">我的书库 / 深度学习</div><h1>Attention Is All You Need</h1><p>Ashish Vaswani et al. <span>·</span> arXiv:1706.03762</p></div><button class="primary" id="focus">专注阅读</button></header>
      <div class="reading-layout">
        <section class="document-panel" aria-label="论文原文">
          <div class="pdf-toolbar"><div class="toolbar-label">PDF 原文</div><div class="page-controls"><button id="previous" aria-label="上一页">‹</button><label><select id="page" aria-label="选择示例页"><option value="1">1</option><option value="2">2</option><option value="3">3</option></select> / 15</label><button id="next" aria-label="下一页">›</button></div><div class="zoom-controls"><button id="zoom-out" aria-label="缩小">−</button><span id="zoom-value">100%</span><button id="zoom-in" aria-label="放大">＋</button></div></div>
          <div class="pdf-scroll" id="scroll"><div class="paper page" data-page="1"><img id="pdf-image" src="assets/page-1.png" alt="Attention Is All You Need 原文第一页"></div></div>
          <div class="pdf-footer"><span id="page-status">第 1 页 · 共 15 页</span><span>预览提供前 3 页</span></div>
        </section>
        <aside class="assistant-panel" aria-label="阅读辅助">
          <div class="tabs" role="tablist" aria-label="阅读辅助视图"><button role="tab" aria-selected="true" data-tab="summary">导读</button><button role="tab" aria-selected="false" data-tab="source">原文</button><button role="tab" aria-selected="false" data-tab="notes">笔记</button></div>
          <div class="tab-content" id="tab-summary" role="tabpanel">
            <div class="section-heading"><div><span class="eyebrow">READING GUIDE</span><h2>先理解核心思路</h2></div><span class="chapter-tag">Abstract</span></div>
            <section class="insight"><span class="insight-label">研究问题</span><h3>序列建模，能否只依靠注意力？</h3><p>从摘要出发，观察作者怎样描述 Transformer 的设计，再回到正文核对结构与实验依据。</p><button class="text-button" data-page="1">查看摘要原文 <span>第 1 页</span></button></section>
            <section class="reading-step"><span class="step-mark">✓</span><div><h3>读清模型结构</h3><p>先看编码器与解码器的组成，再理解注意力模块如何连接。</p><button class="text-button" data-page="3">定位 Model Architecture</button></div></section>
            <section class="question-card"><h3>带着问题往下读</h3><p>位置编码提供了什么信息？<br>多头注意力与单个注意力模块有什么区别？</p></section>
            <section class="source-card"><h3>本段原文</h3><p>打开摘要段落，结合原文理解作者的论述。</p><button class="secondary" id="show-source">展开原文依据</button></section>
            <p class="preview-note">导读为界面示例，可切换原文与笔记。</p>
          </div>
          <div class="tab-content" id="tab-source" role="tabpanel" hidden><span class="eyebrow">SOURCE CONTEXT</span><h2>回到论文核对</h2><p>左侧展示论文原版页面。先读摘要，再对照模型结构，保留英文术语和上下文。</p><button class="source-row" data-page="1"><b>Abstract</b><span>第 1 页 · 研究动机与概述</span></button><button class="source-row" data-page="3"><b>Model Architecture</b><span>第 3 页 · 编码器与解码器</span></button><div class="question-card"><h3>阅读记录</h3><p>把需要追问的问题留在笔记里，后续再补充实验与来源。</p><button class="text-button" id="write-note">写一条笔记</button></div></div>
          <div class="tab-content" id="tab-notes" role="tabpanel" hidden><span class="eyebrow">MY NOTES</span><h2>留住你的理解</h2><label class="note-label" for="note">本篇阅读笔记</label><textarea id="note" placeholder="例如：重看位置编码与注意力的关系……"></textarea><div class="note-actions"><button class="primary" id="save-note">保存笔记</button><button class="secondary" id="export-note">导出</button></div><p class="preview-note">示例笔记保存在当前浏览器。</p><p role="status" id="note-status"></p></div>
        </aside>
      </div>
      <section class="library-view" id="library" hidden><div class="section-heading"><h2>我的书库</h2><button class="secondary" id="back-to-reader">返回阅读</button></div><div class="library-grid"><button id="open-paper"><img src="assets/page-1.png" alt="论文封面"><strong>Attention Is All You Need</strong><span>Vaswani et al. · 2017</span><small>继续阅读</small></button><article><div class="book-placeholder">Generative AI<br>at Work</div><strong>Generative AI at Work</strong><span>经济学 · 示例条目</span></article><article><div class="book-placeholder">Continuous<br>Self-Modeling</div><strong>Resilient Machines</strong><span>机器人 · 示例条目</span></article></div></section>
    </main>
  </div><div class="toast" role="status" hidden></div>`;

function tab(name) {
  document.querySelectorAll('[data-tab]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.tab===name)));
  for (const key of ['summary','source','notes']) $(`#tab-${key}`).hidden=key!==name;
}
function showPage(value) {
  page=Math.max(1,Math.min(3,Number(value)));
  $('#page').value=page;
  $('#previous').disabled=page===1;
  $('#next').disabled=page===3;
  $('#pdf-image').src=`assets/page-${page}.png`;
  $('#pdf-image').alt=`论文原文第 ${page} 页`;
  $('#page-status').textContent=`第 ${page} 页 · 共 15 页`;
  $('.paper').dataset.page=page;
  renderParagraphHits();
  if (typeof updateBookmarkPage === 'function') updateBookmarkPage();
  positionBookmarkRail();
  $('.pdf-scroll').scrollTop=0;
  document.querySelectorAll('.outline button').forEach(button=>button.classList.toggle('active',Number(button.dataset.page)===page));
}
document.querySelectorAll('[data-tab]').forEach(button=>button.onclick=()=>tab(button.dataset.tab));
document.querySelectorAll('[data-page]').forEach(button=>button.onclick=()=>{showPage(button.dataset.page);if(innerWidth<780) $('.document-panel').scrollIntoView({block:'start'});});
$('#page').onchange=event=>showPage(event.target.value);
$('#previous').onclick=()=>showPage(page-1);
$('#next').onclick=()=>showPage(page+1);
for (const [id,delta] of [['zoom-in',10],['zoom-out',-10]]) $(`#${id}`).onclick=()=>{
  zoom=Math.max(60,Math.min(160,zoom+delta));
  $('.paper').style.width=zoom+'%';
  $('#zoom-value').textContent=zoom+'%';
  positionBookmarkRail();
};

$('#show-source').onclick=()=>tab('source');
$('#write-note').onclick=()=>{tab('notes');$('#note').focus();};
try { $('#note').value=localStorage.getItem(storageKey)||''; } catch {}
$('#save-note').onclick=()=>{
  try {localStorage.setItem(storageKey,$('#note').value);$('#note-status').textContent='已保存';}
  catch {$('#note-status').textContent='保存失败，请使用导出保留笔记。';}
};
$('#export-note').onclick=()=>{
  const url=URL.createObjectURL(new Blob(['# Attention Is All You Need\n\n'+$('#note').value],{type:'text/markdown;charset=utf-8'}));
  const anchor=document.createElement('a');anchor.href=url;anchor.download='PaperPrism-示例笔记.md';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$('#focus').onclick=()=>{
  document.body.classList.toggle('focused');
  $('#focus').textContent=document.body.classList.contains('focused')?'退出专注':'专注阅读';
  positionBookmarkRail();
};
function library(open) {$('#library').hidden=!open;$('.reading-layout').hidden=open;positionBookmarkRail();}
$('#library-toggle').onclick=()=>library($('#library').hidden);
$('#back-to-reader').onclick=()=>library(false);
$('#open-paper').onclick=()=>library(false);



// Reuse the reader's bookmark component with the prototype's local-only storage.
const state = {path:'preview/attention', paras:window.previewPaper.paras, sel:-1, notes:[]};
const pagesEl = $('#scroll');
const figureRecords = [];
const bookmarkKey = 'paperprism-style-preview-bookmarks';
function currentReadingPage() {return page;}
function gotoPage(value) {showPage(value);}
async function saveStore(patch) {
  try {
    localStorage.setItem(bookmarkKey,JSON.stringify(patch.reading_bookmark));
    return {ok:true};
  } catch {return null;}
}
function renderParagraphHits() {
  document.querySelectorAll('.paragraph-hit').forEach(node=>node.remove());
  const size=window.previewPaper.page_sizes[String(page)];
  state.paras.forEach((para,index)=>{
    for (const rect of para.rects || []) {
      if (Number(rect.page)!==page) continue;
      const [x0,y0,x1,y1]=rect.bbox;
      const hit=document.createElement('button');
      hit.className='paragraph-hit'+(index===state.sel?' selected':'');
      hit.dataset.i=index;
      hit.setAttribute('aria-label', '选中第 '+(index+1)+' 段');
      hit.setAttribute('aria-pressed',String(index===state.sel));
      hit.style.left=(x0/size[0]*100)+'%';
      hit.style.top=(y0/size[1]*100)+'%';
      hit.style.width=((x1-x0)/size[0]*100)+'%';
      hit.style.height=((y1-y0)/size[1]*100)+'%';
      hit.onclick=()=>selectParagraph(index);
      $('.paper').appendChild(hit);
    }
  });
}
function selectParagraph(index) {
  state.sel=index;
  renderParagraphHits();
  tab('source');
  const root=$('#tab-source');
  root.replaceChildren();
  const title=document.createElement('h2');title.textContent='选中段落';
  const label=document.createElement('p');label.textContent='第 '+state.paras[index].page+' 页 · 第 '+(index+1)+' 段';
  const text=document.createElement('p');text.className='selected-source';text.textContent=state.paras[index].text;
  root.append(title,label,text);
}
async function revealPara(index) {
  const rect=(state.paras[index].rects || []).find(r=>r.page<=3);
  if (!rect) return;
  showPage(rect.page);
  selectParagraph(index);
  const target=document.querySelector('.paragraph-hit[data-i="'+index+'"]');
  if (target) target.scrollIntoView({block:'center'});
}
function positionBookmarkRail() {
  const rail=$('#bookmark-rail'),popup=$('#bookmark-popup');
  if (!rail) return;
  const reader=$('.document-panel').getBoundingClientRect();
  rail.style.visibility=$('#library').hidden?'visible':'hidden';
  const left=Math.max(0,reader.left);
  rail.style.left=left+'px';
  rail.style.top=Math.min(innerHeight-100,Math.max(100,$('#scroll').getBoundingClientRect().top+120))+'px';
  popup.style.left=Math.min(innerWidth-310,Math.max(8,left+40))+'px';
}
window.addEventListener('resize',positionBookmarkRail);
showPage(1);
const bookmarkScript=document.createElement('script');
bookmarkScript.src='assets/reading-bookmark.js';
bookmarkScript.onload=()=>{
  // Resolve the existing reader component's local mascot URL in this preview.
  $('#bookmark-rail .bookmark-add img').src='assets/bookmark-peek.png';
  let saved=null;
  try {saved=JSON.parse(localStorage.getItem(bookmarkKey));} catch {}
  loadReadingBookmark(saved);
  positionBookmarkRail();
};
document.body.appendChild(bookmarkScript);
