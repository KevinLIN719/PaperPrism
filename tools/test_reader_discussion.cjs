const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
class Element {
  constructor() { this.children=[]; this.handlers={}; this.value=''; this.style={}; this.hidden=false; this.nodes={}; this.dataset={}; }
  append(...els) { this.children.push(...els); }
  prepend(el) { this.children.unshift(el); }
  after(el) { this.afterNode=el; }
  before(...els) { this.beforeNodes=els; }
  dispatchEvent() {}
  replaceChildren() { this.children=[]; }
  querySelector(key) { return this.nodes[key] ||= new Element(); }
  addEventListener(type, fn) { this.handlers[type]=fn; }
  focus() {}
  querySelectorAll() { return this.children; }
  scrollIntoView() { this.scrolled=true; }
  getContext() { return {drawImage(){}}; }
  toDataURL() { return 'data:image/png;base64,crop'; }
}
(async () => {
  const nodes={}; const requests=[]; let history=[];
  const document={querySelector: key=>nodes[key] ||= new Element(), createElement:()=>new Element(), head:new Element()};
  const context={document, console, TextDecoder, Uint8Array, Event:class {}, FileReader:class {readAsDataURL(){this.result='data:image/png;base64,example';this.onload();}}, location:{pathname:'/literature'},
    crypto:{randomUUID:()=> '12345678-1234-1234-1234-123456789012'},
    state:{path:'paper.pdf',sel:2,paras:[{page:1},{page:1},{page:2}]}, localStorage:{setItem(){},getItem(){return null;}},
    renderAsks(){}, renderAskAnswer(root,record){root.textContent=record.a;}, showTab(name){context.currentTab=name;}, clearParagraphSelection(){context.state.sel=-1;}, prompt(){}, confirm(){return true;},
    fetch:async (url, options)=> {
      const data=JSON.parse(options.body); requests.push({url,...data});
      if(data.action==='list') return {ok:true,json:async()=>({sessions:history})};
      const record={id:'q1',q:data.question,a:'answer',sources:[],used:[]};
      history=[{id:data.session_id,title:'topic',messages:[record]}];
      const bytes=new TextEncoder().encode(JSON.stringify({session_id:data.session_id})+'\n'+JSON.stringify({delta:'answer'})+'\n'+JSON.stringify({record})+'\n');
      let read=false;
      return {ok:true,body:{getReader:()=>({read:async()=>read?{done:true}:(read=true,{done:false,value:bytes})})}};
    }};
  vm.createContext(context);
  vm.runInContext(fs.readFileSync('web/reader-discussion.js','utf8'),context);
  context.renderAsks(); await new Promise(resolve=>setImmediate(resolve));
  nodes['#askq'].value='follow up';
  await nodes['#askq'].handlers.paste({clipboardData:{files:[{type:'image/png',size:10,name:'figure.png'}]},preventDefault(){}});
  let captured=false;
  nodes['#askgo'].handlers.click({stopImmediatePropagation(){captured=true;}});
  assert.equal(nodes['#askq'].value,''); // Clear synchronously, before the network response.
  nodes['#askq'].value='next question draft';
  await new Promise(resolve=>setImmediate(resolve));
  assert(captured);
  const sent=requests.find(r=>r.action==='send');
  assert.equal(sent.idx,2); assert.equal(sent.question,'follow up');
  assert.match(sent.session_id,/^[a-f0-9]{32}$/);
  assert.equal(sent.images.length,1);
  assert.equal(nodes['#askq'].value,'next question draft');
  assert.equal(nodes['#askgo'].disabled,false);
  assert.equal(nodes['#askhist'].children.length,1);
  const card=nodes['#askhist'].children[0];
  assert.equal(card.children[0].className,'discussion-bubble discussion-user');
  assert.equal(card.children[1].className,'discussion-bubble discussion-assistant');
  context.updateAskScope();
  assert.match(nodes['#ask-scope'].children[0].textContent,/第 2 页/);
  nodes['#ask-scope'].children[2].onclick();
  assert.equal(context.currentTab,'para');
  nodes['#ask-scope'].children[1].onclick();
  assert.equal(context.state.sel,-1);
  assert.equal(nodes['#ask-scope'].children.length,0);
  await context.renderAsks('q1');
  assert(nodes['#askhist'].children[0].scrolled);
  assert.equal(context.state.asks[0].discussion_title,'topic');
  context.state.doc={getPage:async()=>({getViewport:({scale})=>({width:600*scale,height:800*scale}),render:()=>({promise:Promise.resolve()})})};
  await context.discussFigureRegion({page:2,bounds:[0.1,0.2,0.8,0.7]},'Figure 1');
  const cropped=requests.filter(r=>r.action==='send').at(-1);
  assert.equal(cropped.images[0].page,2);
  assert.deepEqual(Array.from(cropped.images[0].bounds),[0.1,0.2,0.8,0.7]);
  assert.equal(nodes['#askq'].value,'');
  console.log('PASS discussion capture, streamed response, stable session id and history rendering');
})().catch(error=>{ console.error(error); process.exitCode=1; });
