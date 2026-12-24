const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const source=fs.readFileSync('web/reading-notebook.js','utf8');
const ctx={}; vm.createContext(ctx);
vm.runInContext(source.slice(0,source.indexOf('function clearParagraphSelection')),ctx);
const notes=[{idx:0,text:'原始批注'},{idx:null,anchor_status:'unresolved',text:'待处理',source:{text:'old quote',page:3}}];
const entries=ctx.notebookEntries([{page:1,text:'new quote'}],notes,[{page:2,question:'书签问题'}],
  [{q:'ask',a:'answer'},{pending:true,q:'pending'},{error:'failed'}],[{page:4,title:'Figure 1'}]);
assert.equal(entries.length,5);
assert.equal(entries[0].kind,'待定位');
assert.equal(entries[0].detail,'old quote');
assert.equal(ctx.filterNotebook(entries,'','OLD').length,1);
assert.equal(ctx.filterNotebook(entries,'个人批注','old').length,0);
assert.equal(ctx.filterNotebook(entries,'','Ｆｉｇｕｒｅ').length,1);
assert.equal(ctx.filterNotebook(entries,'','answer')[0].kind,'讨论');
const tagged=[{kind:'待解决',text:'模型',record:{tags:['ＬＬＭ','LLM','视觉']}},
  {kind:'独立笔记',text:'模型',record:{tags:['LLM应用','视觉']}}];
assert.equal(ctx.notebookTags(tagged).get('llm').count,1);
assert.equal(ctx.notebookTags(tagged).get('视觉').count,2);
assert.equal(ctx.filterNotebook(tagged,'','模型','llm').length,1);
assert.equal(ctx.filterNotebook(tagged,'独立笔记','','llm').length,0);
assert.equal(ctx.filterNotebook(tagged,'独立笔记','','视觉').length,1);
const exporter=fs.readFileSync('web/reading-export.js','utf8');
vm.runInContext(exporter.slice(0,exporter.indexOf('const exportButton')),ctx);
const doc=ctx.buildReadingExport({notes:[notes[1]],paras:[{page:1,text:'wrong quote'}]});
assert.equal(doc.sources.length,1);
assert.equal(doc.sources[0].text,'old quote');
assert.match(ctx.readingExportMarkdown(doc),/待重新定位/);
assert(!ctx.readingExportHTML(doc).includes('wrong quote'));
const position=fs.readFileSync('web/reading-position.js','utf8');
const scroll={scrollTop:900,addEventListener(){}}, resume={}, memory=new Map();
Object.assign(ctx,{state:{sha:'one',doc:{numPages:8}},$:id=>id==='#scroll'?scroll:resume,
  localStorage:{getItem:key=>memory.get(key),setItem:(key,val)=>memory.set(key,val),removeItem:key=>memory.delete(key)},
  clearTimeout,window:{addEventListener(){}},pagesEl:{querySelectorAll:()=>[]},captureZoomAnchor:()=>({x:.5,y:.4,page:'3'})});
vm.runInContext(position,ctx);
ctx.loadReadingPosition();ctx.saveReadingPosition();ctx.leaveReadingPosition();
ctx.state.sha='two';ctx.loadReadingPosition();assert.equal(resume.hidden,true);
ctx.state.sha='one';ctx.loadReadingPosition();assert.equal(resume.hidden,false);assert.match(resume.textContent,/3/);
assert(!ctx.validReadingPosition({x:0,y:9,page:'3'},8));
assert(!ctx.validReadingPosition({x:0,y:0,page:'9'},8));
console.log('PASS notebook filtering, original snapshots and resume by PDF content');
