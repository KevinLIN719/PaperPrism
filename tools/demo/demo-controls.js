/* Offline v2: the production discussion UI with explicitly prerecorded turns. */
const demoLockedMessage='离线演示：仅回放公开样本的预生成讨论；实时 AI 请使用本地完整版。';
const originalRestoreBundle=restoreBundle;
restoreBundle=async function(b,token=state.annoToken){
  const path=state.path;
  await originalRestoreBundle(b,token);
  if(!currentSession(path,token))return;
  $('#stats').textContent='离线演示 v2 · 多轮与图文讨论 · 不调用模型';
  await renderAsks(window.demoCurrent.discussion.messages[0].id);
  lockDemoControls();
};
initDemo=async function(){ $('#demostrip').hidden=true; lockDemoControls(); };
function lockDemoControls(){
  const navigation=document.querySelector('.s1-reader-nav');if(navigation)navigation.hidden=true;
  $('#zh-drawer').hidden=true;
  for(const id of ['forget','sum','askgo','repro-evaluate','setbtn','delete-paper','zhre','compare-explain']){
    const node=document.getElementById(id);if(node){node.disabled=true;node.title=demoLockedMessage;}
  }
  compareButton.disabled=true;
  $('#askq').disabled=true;$('#askq').placeholder=demoLockedMessage;
  const hint='以下三轮回答由新版讨论引擎生成；未自动核对。';
  if($('#askhint').textContent!==hint)$('#askhint').textContent=hint;
  for(const button of document.querySelectorAll('#askrow button,.discussion-tools [data-new],.discussion-tools [data-list]>div>button:not(:first-child),.discussion-content>button')){
    button.disabled=true;button.title=demoLockedMessage;
  }
}
new MutationObserver(lockDemoControls).observe($('#panel'),{childList:true,subtree:true});
const nativeRun=run;
let demoRequest=0;
run=function(){
  const path=$('#pick').value, request=++demoRequest;
  if(!path)return;
  window.demoReady=(async()=>{
    const paper=await paperPrismDemo.load(path);
    if(request!==demoRequest || path!==$('#pick').value)return;
    window.demoCurrent=paper;await nativeRun();
  })();
  return window.demoReady;
};
$('#go').onclick=run;$('#pick').addEventListener('change',run);
const intro=document.createElement('div');intro.style.cssText='padding:12px 16px;border-bottom:1px solid var(--line)';
intro.innerHTML='<b>离线演示 v2</b><p>新版引擎预生成的连续讨论与图像解读；当前浏览不会调用模型。</p><button id="demo-discussion">连续讨论</button> <button id="demo-image">图文讨论</button>';
$('#panel').prepend(intro);
async function openDemoDiscussion(image=false){
  await window.demoReady;if(!window.demoCurrent)return;
  showTab('ask');const messages=window.demoCurrent.discussion.messages;
  await renderAsks(messages[image?messages.length-1:0].id);
}
$('#demo-discussion').onclick=()=>openDemoDiscussion();
$('#demo-image').onclick=()=>openDemoDiscussion(true);
globalThis.discussFigureRegion=async region=>{
  const source=window.demoCurrent?.image_region;
  if(!source || region.page!==source.page){warnBar(demoLockedMessage);return;}
  if(!region.bounds?.every((n,i)=>Math.abs(n-source.bounds[i])<.015)){warnBar(demoLockedMessage);return;}
  return openDemoDiscussion(true);
};
const nativeDrawPage=drawPage;
drawPage=async function(pno){
  await nativeDrawPage(pno);
  const source=window.demoCurrent?.image_region,wrap=pagesEl.querySelector(`.page[data-page="${pno}"]`);
  if(!wrap||source?.page!==pno||wrap.querySelector('.demo-image-region'))return;
  const button=document.createElement('button');button.className='demo-image-region';button.title='查看本图的预生成讨论';
  button.style.cssText='position:absolute;z-index:5;background:transparent;border:1px dashed var(--accent);cursor:pointer';
  placeFigureBox(button,source.bounds);button.onclick=()=>openDemoDiscussion(true);wrap.append(button);
};
const nativeLayeredExplanation=renderLayeredExplanation;
renderLayeredExplanation=function(idx){
  if(window.demoCurrent&&idx!==window.demoCurrent.idx){return;}
  nativeLayeredExplanation(idx);
};
annotateAll=async()=>{};maybeZhihu=()=>{};
document.addEventListener('dragover',e=>e.preventDefault());
document.addEventListener('drop',e=>{e.preventDefault();warnBar(demoLockedMessage)});
exportSave.onclick=()=>{
  const title=window.demoCurrent?.title||'StudyOne',doc=selectedExport(title),html=exportFormat.value==='html';
  const blob=new Blob(['\ufeff',html?readingExportHTML(doc):readingExportMarkdown(doc)],{type:html?'text/html;charset=utf-8':'text/markdown;charset=utf-8'});
  const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=title+'-阅读笔记.'+(html?'html':'md');link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);exportDialog.close();
};
