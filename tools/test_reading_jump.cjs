const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const reader=fs.readFileSync('web/reader.html','utf8');
const state={paras:[1,2,3].map(page=>({page})),path:'example',annoToken:1};
const pending=[],selected=[];
const ctx={state,pagesEl:{querySelector:()=>null},document:{querySelector:()=>null},
  currentSession:(path,token)=>path===state.path && token===state.annoToken,
  drawPage:page=>new Promise(resolve=>pending[page]=resolve),
  select:idx=>selected.push(idx)};
vm.createContext(ctx);
vm.runInContext(reader.slice(reader.indexOf('async function revealPara('),reader.indexOf('function formatMathText(')),ctx);
(async()=>{
  const old=ctx.revealPara(0),recent=ctx.revealPara(1);
  pending[2]();await recent;
  pending[1]();await old;
  assert.deepEqual(selected,[1]);
  const cancelled=ctx.revealPara(2);
  state.pendingParagraphJump=null;
  pending[3]();await cancelled;
  assert.deepEqual(selected,[1]);
  const stale=ctx.revealPara(0);
  state.annoToken++;
  pending[1]();await stale;
  assert.deepEqual(selected,[1]);
  console.log('PASS latest paragraph jump wins across interrupted rendering and paper changes');
})().catch(e=>{console.error(e);process.exitCode=1;});
