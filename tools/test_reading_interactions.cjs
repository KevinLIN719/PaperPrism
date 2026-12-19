const assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
class Element {
  constructor(tag='div') { this.tag=tag; this.children=[]; this.listeners={}; this.dataset={}; this.attributes={}; this.hidden=false; this.value=''; this.classList={toggle:(name,on)=>{this.attributes[name]=on;}}; }
  append(...children) { this.children.push(...children); children.forEach(c=>{if(typeof c==='object') c.parentNode=this;}); }
  appendChild(c) { this.append(c); return c; }
  insertBefore(c) {this.append(c);}
  replaceChildren(...c) {this.children=c;}
  setAttribute(k,v) {this.attributes[k]=v;}
  addEventListener(k,f) {(this.listeners[k] ||= []).push(f);}
  emit(k,event={}) {(this.listeners[k]||[]).forEach(f=>f(event));}
  focus() {} select() {}
  closest(selector) { return this.editor ? {} : null; }
  contains(target) {return this.children.includes(target);}
  querySelector(selector) {return this.children.find(c=>c.className===selector.slice(1));}
}
const body=new Element(), bar=new Element(), pages=new Element(), hit=new Element(), scroll=new Element(), resume=new Element();
hit.dataset.i='0'; scroll.scrollTop=900; pages.querySelector=()=>new Element();
const document=new Element(); document.body=body; document.head=new Element();
document.createElement=tag=>new Element(tag);
document.querySelector=s=>s==='#bar'?bar:s.includes('dialog')&&document.blocked?{}:null;
document.querySelectorAll=s=>s==='.hit'?[hit]:[];
let reveals=[], timers=new Map(), nextTimer=0, restored=0;
const ctx={document,pagesEl:pages,state:{path:'one',annoToken:1,sha:'one',doc:{numPages:8},paras:[{text:'foo foo',page:3},{text:'foo',page:4}]},
  currentSession:(p,t)=>p==='one'&&t===1,revealPara:i=>{reveals.push(i);},MutationObserver:class {observe() {}},
  setTimeout:f=>{timers.set(++nextTimer,f);return nextTimer;},clearTimeout:id=>timers.delete(id),
  $:id=>id==='#scroll'?scroll:resume,localStorage:{getItem:()=>JSON.stringify({page:3,x:.5,y:.4})},
  window:{addEventListener(){}},gotoPage:()=>{},restoreZoomAnchor:()=>restored++};
vm.createContext(ctx); vm.runInContext(fs.readFileSync('web/reading-search.js','utf8'),ctx);
const panel=body.children.find(c=>c.id==='reading-search'), input=panel.children[0].children[0], entry=bar.children[0];
function key(key,target=input,extra={}) {let prevented=false;document.emit('keydown',{key,target,preventDefault:()=>prevented=true,stopPropagation(){},...extra});return prevented;}
entry.onclick(); input.value='foo';input.emit('input');
assert.equal(hit.attributes['reading-search-match'],true);
key('Enter');assert.equal(reveals.length,1);
const results=panel.children[3];results.children[1].onclick();key('Enter',hit);assert.equal(reveals.length,3,'Enter continues after a result click and PDF focus');
key('F3',hit,{shiftKey:true});assert.equal(reveals.length,4);
assert.deepEqual(reveals,[0,1,0,1]);
const editor=new Element();editor.editor=true;
assert.equal(key('Enter',editor),false);assert.equal(key('Escape',editor),false);
assert.equal(key('Enter',hit,{isComposing:true}),false);
document.emit('compositionstart');assert.equal(key('Enter',hit),false);document.emit('compositionend');
document.blocked=true;assert.equal(key('Enter',hit),false);document.blocked=false;
key('Escape',hit);assert.equal(panel.hidden,true);assert.equal(hit.attributes['reading-search-match'],false);
entry.onclick();input.value='absent';input.emit('input');assert.equal(hit.attributes['reading-search-match'],false);
vm.runInContext(fs.readFileSync('web/reading-position.js','utf8'),ctx);ctx.loadReadingPosition();
const prompt=body.children.find(c=>c.id==='reading-resume-prompt');assert.equal(prompt.hidden,false);assert.equal(resume.hidden,false);
prompt.emit('pointerenter');assert.equal(timers.size,0,'hover pauses automatic dismissal');
prompt.emit('pointerleave');assert.equal(timers.size,1);
scroll.emit('wheel');assert.equal(prompt.hidden,true);assert.equal(resume.hidden,false,'overview entry stays available');
ctx.loadReadingPosition();prompt.children[1].onclick();assert.equal(prompt.hidden,true);assert.equal(resume.hidden,false);
ctx.loadReadingPosition();prompt.children[0].onclick();assert.equal(restored,1);assert.equal(prompt.hidden,true);
ctx.loadReadingPosition();[...timers.values()][0]();assert.equal(prompt.hidden,true);assert.equal(resume.hidden,false);
console.log('PASS search continuation, editor/IME/dialog guards, match clearing and resume prompt behavior');

