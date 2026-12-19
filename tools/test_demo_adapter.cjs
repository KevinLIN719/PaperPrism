const fs=require('fs'),vm=require('vm'),assert=require('assert');
const records=new Map(),network=[];
const sample={id:'sample',file:'public.pdf',parse:{paras:[]},annots:{},ask:{record:{}},figure:{}};
const context={URL,Response,TextEncoder,location:{href:'https://local.invalid/PaperPrism/'},
  localStorage:{getItem:k=>records.get(k)||null,setItem:(k,v)=>records.set(k,v)},
  window:{fetch:async url=>{network.push(url);return new Response(JSON.stringify(url==='./catalog.json'?[{id:'sample',field:'Sample',title:'Public'}]:sample));}}};
vm.createContext(context);vm.runInContext(fs.readFileSync('browser-demo/dist/demo-adapter.js','utf8'),context);
const call=(route,payload={})=>context.window.fetch('/api/'+route,{method:'POST',body:JSON.stringify(payload)});
(async()=>{
  assert.strictEqual((await (await call('health')).json()).llm.key_set,false);
  for(const route of ['ask','figure','settings','figure-catalogue']){
    const response=await call(route,{path:'sample'});assert.strictEqual(response.status,403);
    assert((await response.json()).error);
  }
  assert.strictEqual(network.length,0);
  await call('store',{path:'sample',note:{id:'note-a',text:'Browser-local note'}});
  let opened=await (await call('open',{path:'sample'})).json();assert.strictEqual(opened.bundle.notes.length,1);
  await call('store',{path:'sample',del_note:'note-a'});
  opened=await (await call('open',{path:'sample'})).json();assert.strictEqual(opened.bundle.notes.length,0);
  assert(network.every(url=>url==='./catalog.json'||url==='./sample.json'));
  console.log('PASS static demo locks live endpoints and preserves browser-local note storage');
})().catch(error=>{console.error(error);process.exitCode=1});
