const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const html = fs.readFileSync('web/reader.html', 'utf8');
const script = html.split('<script>')[1].split('</script>')[0];
new vm.Script(script); // Parse the full production script, even though tests isolate functions below.
function section(start, end) { return script.slice(script.indexOf(start), script.indexOf(end, script.indexOf(start))); }
const source = section('const noteDrafts =', 'async function run()') +
  section('async function run()', 'async function restoreBundle(') +
  section('function select(', 'function renderNotes(') +
  section('async function askQuestion()', 'function bindCites(') +
  section('async function annotateAll(', 'function renderAnnotations(') +
  section('async function summarize()', 'function renderSummary(');
const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => {resolve=a;reject=b;}); return {promise,resolve,reject}; };
class Element {
  constructor(){ this.value=''; this.disabled=false; this.style={}; this.events={}; this.classList={remove(){},add(){}}; }
  addEventListener(name, fn){this.events[name]=fn;}
  querySelector(){return null;} querySelectorAll(){return [];}
  focus(){ctx.document.activeElement=this;}
  setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}
}
const elements = new Map();
const el = id => { if(!elements.has(id)) elements.set(id,new Element()); return elements.get(id); };
const panel = el('#pbody');
Object.defineProperty(panel,'innerHTML',{set(value){this.html=value;this.box=new Element();this.button=new Element();},get(){return this.html;}});
panel.querySelector=id=>id==='#notetext'?panel.box:id==='#noteadd'?panel.button:null;
let requests=[], stores=[], tabs=[], saved=async()=>({ok:true});
let bookMode=false;
const para = text => ({text,page:1,chars:60,kind:'body',rects:[],anchor:{page:1}});
const ctx={console,Map,Set,JSON,Date,Promise,performance:{now:()=>0},crypto:{randomUUID:()=>String(Math.random())},
 state:{path:'A',annoToken:1,paras:[para('one'),para('two')],notes:[],asks:[],annots:{},summary:null,sel:-1},
 document:{querySelector:el,querySelectorAll:()=>[],activeElement:null}, $:el, pagesEl:el('#pages'),statsEl:el('#stats'),
 KIND_CN:{body:'正文'},DEBUG:false,showTab:t=>tabs.push(t),renderAnnots:()=>'',renderAnnotations:()=>'',renderNotes:()=>'',
 escapeHtml:String,formatMathText:String,renderFigureLinks(){},renderReadAlongLinks(){},renderLayeredExplanation(){},
 saveStore:async(p,path)=>{stores.push({p,path});return saved();},fetch:async(url,options)=>{requests.push({url,body:JSON.parse(options.body)});return {ok:true,json:async()=>({items:[]})};},
 renderAsks(){},usageAdd(){ctx.state.usage=(ctx.state.usage||0)+1;},annoLine(){},markAnnotated(){},renderLegend(){},
 warnBar(){},setTimeout:fn=>{fn();},setInterval:()=>1,clearInterval(){},renderSummary(){},refreshStats(){},maybeZhihu(){},zhihuFetch(){},
 resetFigureCatalogue(){},leaveReadingBookmark(){},restoreReproResources(){},normalizeRects:p=>p,showLayoutWarn(){},
 BookMode:{reset(){}},clearFigure(){},readingByRegion:()=>bookMode,
 renderPdf:async()=>{},loadReadingBookmark(){},restoreBundle:async()=>{},zhihuKey:''};
vm.createContext(ctx); vm.runInContext(source,ctx);
const run=code=>vm.runInContext(code,ctx);
function reset(){requests=[];stores=[];tabs=[];saved=async()=>({ok:true});ctx.state={path:'A',annoToken:10,paras:[para('one'),para('two')],notes:[],asks:[],annots:{},summary:null,sel:-1,statsBase:''};el('#pick').value='B';el('#askgo').disabled=false;}
(async()=>{
 reset();ctx.select(0);panel.box.value='draft A';panel.box.events.input();panel.box.focus();panel.box.selectionStart=2;panel.box.selectionEnd=4;
 ctx.select(0,true);assert.equal(panel.box.value,'draft A');assert.equal(ctx.document.activeElement,panel.box);assert.equal(panel.box.selectionStart,2);assert.deepEqual(tabs,['para']);
 ctx.select(1);panel.box.value='draft two';ctx.select(0);assert.equal(panel.box.value,'draft A');
 ctx.state.path='B';ctx.state.annoToken++;ctx.select(0);assert.equal(panel.box.value,'');ctx.state.path='A';ctx.state.annoToken++;ctx.select(0);assert.equal(panel.box.value,'draft A');
 // Changed source text must not inherit a draft merely because its paragraph index matches.
 ctx.state.paras[0]=para('new source');ctx.select(0);assert.equal(panel.box.value,'');
 panel.box.value='save me';panel.box.events.input();let gate=deferred();saved=()=>gate.promise;let save=panel.button.events.click();
 panel.box.value='newer version';panel.box.events.input();gate.resolve({});await save;assert.equal(panel.box.value,'newer version');assert.equal(ctx.state.notes[0].text,'save me');assert.equal(stores[0].path,'A');
 saved=async()=>null;await panel.button.events.click();assert.equal(panel.box.value,'newer version');
 // A detached editor cannot save into a newer opening of the same paper.
 const oldButton=panel.button;ctx.state.annoToken++;await oldButton.events.click();assert.equal(stores.length,2);
 reset();gate=deferred();ctx.fetch=async(url,o)=>{requests.push({url,body:JSON.parse(o.body)});return gate.promise;};
 let task=ctx.annotateAll();assert.equal(requests[0].body.path,'A');ctx.state.annoToken++;
 gate.resolve({ok:true,json:async()=>({items:[{idx:0}],meta:{}})});await task;assert.deepEqual(ctx.state.annots,{});assert.equal(ctx.state.usage,undefined);assert.equal(stores.length,0);
 // Failed first attempt retries against the loaded paper even when the picker points elsewhere.
 reset();let count=0;ctx.fetch=async(url,o)=>{requests.push({url,body:JSON.parse(o.body)});if(!count++)throw Error('temporary');return {ok:true,json:async()=>({items:[{idx:0},{idx:1}]})};};await ctx.annotateAll();assert.equal(requests.length,2);assert(requests.every(r=>r.body.path==='A'));assert.equal(stores[0].path,'A');
 reset();gate=deferred();ctx.fetch=async(url,o)=>{requests.push({url,body:JSON.parse(o.body)});return gate.promise;};task=ctx.summarize();assert.equal(requests[0].body.path,'A');ctx.state.annoToken++;el('#sumcard').innerHTML='new paper';el('#sum').disabled=true;
 gate.resolve({json:async()=>({error:'old error'})});await task;assert.equal(el('#sumcard').innerHTML,'new paper');assert.equal(el('#sum').disabled,true);
 reset();gate=deferred();ctx.fetch=()=>gate.promise;el('#askq').value='question';task=ctx.askQuestion();ctx.state.annoToken++;ctx.state.asks=[];el('#askgo').disabled=true;gate.reject(Error('late error'));await task;assert.equal(ctx.state.asks.length,0);assert.equal(el('#askgo').disabled,true);
 // Opening immediately invalidates old controls; late /open responses never restore A over B.
 reset();ctx.select(0);panel.box.value='survive open';el('#askq').value='A question';const opens=[];ctx.restoreBundle=async(b)=>opens.push(b.name);
 const a=deferred(), b=deferred();ctx.fetch=async(url,o)=>JSON.parse(o.body).path==='A'?a.promise:b.promise;
 el('#pick').value='A';const openA=ctx.run();assert.equal(ctx.state.paras.length,0);assert.equal(ctx.state.sel,-1);assert(el('#askgo').disabled);assert.equal(panel.html.includes('notetext'),false);
 el('#pick').value='B';const openB=ctx.run();b.resolve({json:async()=>({cached:true,bundle:{name:'B'}})});await openB;a.resolve({json:async()=>({cached:true,bundle:{name:'A'}})});await openA;assert.deepEqual(opens,['B']);assert.equal(ctx.state.path,'B');assert.equal(el('#askq').value,'');
 el('#pick').value='A';await ctx.run();assert.equal(el('#askq').value,'A question');
 // A stale parse must not populate paragraphs or save under the current paper.
 reset();const parseGate=deferred();ctx.fetch=async(url,o)=>url==='/api/open'?{json:async()=>({cached:false})}:parseGate.promise;
 el('#pick').value='A';task=ctx.run();await Promise.resolve();await Promise.resolve();ctx.state.path='B';ctx.state.annoToken++;
 parseGate.resolve({json:async()=>({paras:[para('old parse')],page_sizes:{},pages:1})});await task;assert.equal(ctx.state.paras.length,0);assert.equal(stores.length,0);
 // A failed open keeps the old editor detached and its draft recoverable.
 reset();ctx.select(0);panel.box.value='failure draft';panel.box.events.input();ctx.fetch=async(url)=>{if(url==='/api/open')return {json:async()=>({cached:false})};throw Error('parse offline');};el('#pick').value='A';await ctx.run();assert.equal(ctx.state.paras.length,0);assert(el('#askgo').disabled);assert.match(ctx.statsEl.textContent,/parse offline/);
 ctx.state.paras=[para('one')];ctx.select(0);assert.equal(panel.box.value,'failure draft');
 // PDF loading is a second asynchronous boundary, independent of /open and /parse.
 const pdfGate=deferred();let destroyed=false;
 Object.assign(ctx,{routeFilter:'',clearFigure(){},figureRecords:[],renderFigureHistory(){},pdfjsLib:{getDocument:()=>({promise:pdfGate.promise})}});
 vm.runInContext(section('async function renderPdf(', 'async function paintPages('),ctx);
 const pdfTask=ctx.renderPdf('/pdf/A');ctx.state.annoToken++;ctx.state.doc=null;pdfGate.resolve({destroy(){destroyed=true;}});await pdfTask;assert(destroyed);assert.equal(ctx.state.doc,null);
 // Recompute must use the active PDF and preserve old results on partial failure.
 reset();
 vm.runInContext(section('async function regenerateAnalysis()', '$("#forget").addEventListener'),ctx);
 const calls=[];
 ctx.window={confirm:()=>true};
 ctx.fetch=async(url,o)=>{
   calls.push([url,JSON.parse(o.body)]);
   return {ok:true,json:async()=>url==='/api/jump1'?{error:'offline'}:{items:[{idx:0,one:'new'}]}};
 };
 const previous={tl_dr:['previous']};
 ctx.state.summary=previous;
 ctx.state.notes=[{text:'mine'}];
 ctx.state.annots={0:{idx:0,one:'old'},1:{idx:1,one:'keep'}};
 el('#sum').disabled=false;
 await ctx.regenerateAnalysis();
 assert.equal(calls.length,0);
 el('#pick').value='A';
 ctx.state.annoRunningToken=ctx.state.annoToken;
 await ctx.regenerateAnalysis();
 assert.equal(calls.length,0);
 ctx.state.annoRunningToken=null;
 await ctx.regenerateAnalysis();
 assert.deepEqual(calls.map(c=>c[0]),['/api/jump1','/api/annotate']);
 assert.deepEqual(calls[1][1].batch,[0,1]);
 assert.equal(ctx.state.summary,previous);
 assert.equal(ctx.state.annots[0].one,'new');
 assert.equal(ctx.state.annots[1].one,'keep');
 assert.equal(ctx.state.notes[0].text,'mine');
 // Book and OCR reading gate model requests even if controls are invoked directly.
 calls.length=0;
 bookMode=true;
 await Promise.all([ctx.summarize(),ctx.annotateAll(),ctx.regenerateAnalysis()]);
 assert.equal(calls.length,0);
 // Switching a native paper to book mode also stops queuing further batches.
 reset();bookMode=false;ctx.state.paras=Array.from({length:12},(_,i)=>para(String(i)));
 const pending=deferred();
 ctx.fetch=async(url,options)=>{requests.push({url,body:JSON.parse(options.body)});return pending.promise;};
 const started=ctx.annotateAll();
 assert.equal(requests.length,2);
 bookMode=true;
 pending.resolve({ok:true,json:async()=>({items:[]})});
 await started;
 assert.equal(requests.length,2);
 console.log('reader workflow: draft isolation, source anchors, delayed responses, retries, open ordering and partial refresh passed');
})().catch(err=>{console.error(err);process.exitCode=1;});

