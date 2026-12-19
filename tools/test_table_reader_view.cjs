const fs=require('fs'),vm=require('vm'),assert=require('assert');
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.dataset={};this.open=false;}
  append(...items){this.children.push(...items);}
  appendChild(item){this.append(item);return item;}
  replaceChildren(...items){this.children=items;}
  before(){} addEventListener(name,handler){this[name]=handler;} setAttribute(){}
  showModal(){this.open=true;} close(){this.open=false;}
}
function all(e){return e.children.flatMap(c=>c instanceof Element?[c,...all(c)]:[]);}
const body=new Element('body'),history=new Element('history'),jumps=[],requests=[],saved=[],usageWrites=[];
const row={cells:['Steel','12.5'],page:2,bounds:[.1,.2,.7,.3]};
const data={mode:'merged',header:['Object','Force (N)'],rows:[row],message:'已整理',note:'无OCR',
  segments:[{idx:3,page:2,caption:'Table 1. Continued.',header:['Object','Force (N)'],rows:[row],bounds:row.bounds}]};
const equationData={status:'needs_review',result:{latex:'x=y',meaning:'关系待核对',symbols:[],assumptions:[],uncertainties:['下标模糊'],sources:[]},review:{issues:[]},sources:[]};
const context={document:{body,createElement:tag=>new Element(tag)},$:()=>history,state:{path:'sample.pdf',annoToken:4},
  locateFigureRecord:source=>jumps.push(source),revealPara:idx=>jumps.push(idx),
  usageAdd:meta=>{context.state.usage=(context.state.usage||0)+meta.cost.tokens;},
  saveStore:async(payload,path)=>{usageWrites.push({payload,path});},
  saveReadingEntry:async entry=>{saved.push(entry);return {...entry,id:'saved-formula'};},
  fetch:async(url,options)=>{requests.push({url,payload:JSON.parse(options.body)});return {ok:true,json:async()=>url==='/api/equation-read'?equationData:data};}};
vm.createContext(context);vm.runInContext(fs.readFileSync('web/figure-catalogue.js','utf8'),context);
{
  const targets=[];
  const page={insertBefore:(button,anchor)=>{assert.strictEqual(anchor,null);targets.push(button);}};
  context.state.sizes={'6':[595,842]};
  context.placeFigureBox=(button,bounds)=>{button.bounds=bounds;};
  const bounds=[.25,.13,.86,.94];
  const table={page:6,rotation:90,id:'sideways',kind:'table',regions:[{page:6,bounds}]};
  context.paintPageTargets(page,6,[table,{...table,kind:'figure',verified_grid:true}]);
  assert.strictEqual(targets.length,0);
  context.paintPageTargets(page,6,[{...table,verified_grid:true}]);
  assert.strictEqual(targets.length,1);
  assert.strictEqual(targets[0].dataset.pageItem,table.id);
  assert.deepStrictEqual(targets[0].bounds,bounds);
}
(async()=>{
  await context.openTableReader({idx:3,label:'Table 1'});
  assert.strictEqual(requests[0].url,'/api/table-read');
  const dialog=body.children[0];assert(dialog.open);
  assert(all(dialog).some(e=>e.textContent==='12.5'));
  all(dialog).find(e=>e.textContent==='第 2 页').onclick();assert(!dialog.open);assert.strictEqual(jumps[0].page,2);
  data.mode='separate';data.message='列不一致';data.segments[0].warning='单位不同';
  await context.openTableReader({idx:3,label:'Table 1'});
  assert(all(dialog).some(e=>e.textContent==='单位不同'));
  data.segments[0].header_note='ELI5';
  await context.openTableReader({idx:3,label:'Table 1'});
  assert(all(dialog).some(e=>e.textContent==='原表表头：ELI5'));
  context.resetFigureCatalogue();assert(!dialog.open);
  await context.openTableReader({id:'table-1-p2-stable',idx:null,label:'Table 1'});
  assert.strictEqual(requests.at(-1).payload.item_id,'table-1-p2-stable');
  assert(!('idx' in requests.at(-1).payload));
  context.locateCatalogueItem({idx:null,page:53,caption_bounds:[.1,.2,.7,.3]});
  assert.strictEqual(jumps.at(-1).page,53);
  data.segments[0].header=Array.from({length:12},(_,i)=>`Metric ${i}`);
  data.segments[0].rows=[{cells:Array.from({length:12},(_,i)=>`${i}`),page:2,bounds:row.bounds}];
  await context.openTableReader({idx:3,label:'Wide table'});
  assert(all(dialog).some(e=>e.textContent==='宽表可左右滚动查看全部列。'));
  assert.strictEqual(all(dialog).find(e=>e.tag==='table').style.minWidth,'1140px');
  assert(all(dialog).some(e=>e.tag==='td' && e.style.minWidth==='160px'));
  await context.openEquationReader({id:'equation-demo',page:2,bounds:row.bounds});
  const equations=body.children[1];assert(equations.open);
  assert(all(equations).some(e=>e.tag==='pre' && e.textContent==='x=y'));
  assert(all(equations).some(e=>e.tag==='textarea' && e.value==='x=y'));
  assert(all(equations).some(e=>e.textContent==='转写状态：未获得分项复核结果，请对照原文'));
  assert(all(equations).some(e=>e.tag==='summary' && e.textContent==='待确认（仅针对所给材料）（1）'));
  assert(all(equations).some(e=>e.textContent==='转写待确认，请先检查原式与不确定项。'));
  assert.strictEqual(requests.at(-1).payload.equation_id,'equation-demo');
  const editor=all(equations).find(e=>e.tag==='textarea' && e.value==='x=y');editor.value='x=z';editor.input();
  assert(all(equations).some(e=>e.textContent==='转写状态：用户已修正，尚未重新复核'));
  assert(all(equations).some(e=>(e.textContent||'').includes('当前释义对应原转写')));
  const note=all(equations).find(e=>e.placeholder==='个人备注');note.value='我的备注';
  const save=all(equations).find(e=>e.textContent==='保存公式到阅读笔记');await save.onclick();
  assert.strictEqual(saved[0].kind,'formula');assert.strictEqual(saved[0].latex,'x=z');assert.strictEqual(saved[0].text,'我的备注');
  assert(saved[0].detail.includes('下标模糊'));assert(!saved[0].id);
  assert(saved[0].detail.includes('原始转写：x=y'));
  await save.onclick();assert.strictEqual(saved[1].id,'saved-formula');
  equationData.transcription_status='model_reviewed';equationData.interpretation_status='needs_review';
  await context.openEquationReader({id:'equation-demo',page:2,bounds:row.bounds});
  assert(all(equations).some(e=>e.textContent==='转写状态：同模型第二轮复核完成，非人工验证'));
  assert(all(equations).some(e=>e.textContent==='释义状态：需对照原文复核'));
  context.resetFigureCatalogue();assert(!equations.open);
  const pair={page:2,bounds:row.bounds,cells:['','test','0'],group_label:'COCO'};
  data.segments[0]={header:['Dataset','Run','Seconds'],header_note:'s',warning:'保留空白',rows:[pair],page:2,caption:'Table 5'};
  await context.openTableReader({id:'table-5',label:'Table 5'});
  let collect=all(dialog).find(e=>e.textContent==='收藏此行');
  const previous=saved.length;
  await Promise.all([collect.onclick(),collect.onclick()]);
  assert.equal(saved.length,previous+1);
  const clip=saved.at(-1);
  assert.equal(clip.kind,'clip');assert.equal(clip.source.kind,'table-row');
  assert.equal(clip.bounds,row.bounds);
  for(const text of ['COCO','（空白）','Run · test','Seconds · 0','保留空白'])
    assert(clip.source.text.includes(text));
  context.state.entries=[clip];
  await context.openTableReader({id:'table-5',label:'Table 5'});
  assert(all(dialog).some(e=>e.disabled && e.textContent==='已收藏'));
  context.state.entries=[];
  await context.openTableReader({id:'table-5',label:'Table 5'});
  collect=all(dialog).find(e=>e.textContent==='收藏此行');
  context.state.annoToken++;
  await collect.onclick();assert.equal(saved.length,previous+1);
  const continued={...row,section:'Run B',header:['Language','Mean'],cells:['fr','0']};
  const seg={header:['Name','Value'],rows:[row,continued,{...continued},{...row,section:'Run C'}]};
  const groups=context.tableSections(seg);
  assert.equal(groups.length,3);
  assert.equal(groups[1].rows.length,2);
  const ref=context.tableRowClip({label:'Table 6'},seg,continued).source.text;
  assert(ref.includes('Run B') && ref.includes('Mean · 0') && !ref.includes('Value ·'));
  assert.equal(context.tableRowClip({label:'Table 6'},seg,{...continued,cells:['a\nb']}).title,'Table 6 · a b');
  equationData.result.symbols=[{symbol:'a_i',meaning:'分量',sources:[9]}];
  await context.openEquationReader({id:'eq-2',page:2,bounds:row.bounds});
  all(equations).find(e=>e.tag==='button' && e.textContent==='原文段 10').onclick();
  assert.equal(jumps.at(-1),9);assert(!equations.open);
  const manual={manual:true,page:7,bounds:[.125,.21,.735,.41],label:'框选表格'};
  data.segments=[{page:7,rows:[],bounds:manual.bounds,original_bounds:manual.bounds}];
  data.message='未能可靠读取表格';
  let preview;
  context.addTableOriginal=(_parent,segment,_source,_dialog,isCurrent,expanded)=>{
    preview={bounds:segment.original_bounds,current:isCurrent(),expanded};
  };
  await context.openTableReader(manual);
  assert.deepStrictEqual(requests.at(-1),{url:'/api/table-region',
    payload:{path:'sample.pdf',page:7,bounds:manual.bounds}});
  assert.deepStrictEqual(preview,{bounds:manual.bounds,current:true,expanded:true});
  assert(all(dialog).some(e=>e.textContent.startsWith('未能可靠读取表格')));
  assert(!all(dialog).some(e=>e.tag==='table'));
  await context.openEquationReader(manual);
  assert.deepStrictEqual(requests.at(-1),{url:'/api/equation-read',
    payload:{path:'sample.pdf',region:{page:7,bounds:manual.bounds}}});
  const billedEquation={...equationData,meta:{cost:{tokens:35}}};
  context.state.usage=17;
  let finish;
  context.fetch=()=>new Promise(resolve=>{finish=resolve;});
  const closing=context.openEquationReader(manual);
  all(equations).find(e=>e.tag==='button'&&e.textContent==='返回原文').onclick();
  finish({ok:true,json:async()=>billedEquation});
  await closing;
  assert.equal(context.state.usage,52);
  assert.deepStrictEqual(usageWrites.map(({payload,path})=>[payload.usage,path]),[[52,'sample.pdf']]);
  assert(!equations.open);
  assert(!all(equations).some(e=>e.textContent==='复制 LaTeX'));
  const reopening=context.openEquationReader(manual);
  context.state.annoToken++;
  finish({ok:true,json:async()=>billedEquation});
  await reopening;
  assert.equal(context.state.usage,52);
  assert.equal(usageWrites.length,1);
  context.fetch=async()=>({ok:true,json:async()=>({...billedEquation,cached:true})});
  await context.openEquationReader(manual);
  assert.equal(usageWrites.length,1);
  context.fetch=async()=>({ok:true,json:async()=>billedEquation});
  await context.openEquationReader(manual);
  assert.equal(context.state.usage,87);
  assert.equal(usageWrites.length,2);
  console.log('PASS native table, exact manual region, source preview and paper-switch cleanup');
})().catch(error=>{console.error(error);process.exitCode=1;});
