const fs=require('fs'),vm=require('vm'),assert=require('assert');
const storage=new Map();
const sample={id:'sample',file:'sample.pdf',parse:{paras:[]},annots:{},discussion:{id:'demo-sample',messages:[{id:'ask'}]}};
const originalFetch=async url=>new Response(JSON.stringify(url==='./catalog.json'?[{id:'sample'}]:sample));
const context={window:{fetch:originalFetch},Response,URL,TextEncoder,location:{href:'https://example.test/'},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)}};
vm.createContext(context);
vm.runInContext(fs.readFileSync('tools/demo/demo-adapter.js','utf8'),context);
async function api(route,body={}){const response=await context.window.fetch('/api/'+route,{body:JSON.stringify({path:'sample',...body})});return {status:response.status,data:await response.json()}}
(async()=>{
  for(const kind of ['note','formula','clip','question','review'])assert.equal((await api('store',{entry:{id:kind,kind,text:'saved',tags:['tag']}})).status,200);
  await api('store',{entry:{id:'question',kind:'question',text:'answered',resolved:true}});
  let opened=(await api('open')).data.bundle;
  assert.equal(opened.entries.length,5);assert.equal(opened.entries.find(n=>n.id==='question').resolved,true);
  const note={id:'personal',text:'before',idx:0,source:{text:'original'},anchor_status:'unresolved',anchor_indices:[]};
  await api('store',{note});await api('store',{edit_note:{id:note.id,text:'after'}});
  opened=(await api('open')).data.bundle;
  assert.deepEqual(opened.notes,[{...note,text:'after'}]);
  await api('store',{del_note:note.id});await api('store',{note});await api('store',{note});
  assert.deepEqual((await api('open')).data.bundle.notes,[note]);
  const before=storage.get('paperprism-browser-records:sample');
  for(const entry of [{id:'bad',kind:'note',tags:'bad'},{id:'bad',kind:'note',page:true},{id:'bad',kind:'note',bounds:[0,0,2,1]},{id:'bad',kind:'note',source:{text:'x'.repeat(65536)}}]){
    assert.equal((await api('store',{entry})).status,400);assert.equal(storage.get('paperprism-browser-records:sample'),before);
  }
  await api('store',{del_entry:'clip'});
  assert.equal((await api('store',{parse:{}})).data.reading_bundle.entries.length,4);
  assert.equal((await api('open')).data.bundle.asks[0].id,'ask');
  console.log('PASS: demo notebook CRUD, anchored edits, undo, persistence, validation, and parse bundle');
})().catch(error=>{console.error(error);process.exitCode=1});
