/* Every reader settings entry opens the unified settings center. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('web/reader.html','utf8');
const start=html.indexOf('function openSettings('),end=html.indexOf('async function initDemo()',start);
const button={},calls=[];
const ctx={globalThis:null,$:()=>button,state:{},refreshStats(){ctx.refreshed=true;},StudyOneSettings:{open(options){calls.push(options);return Promise.resolve();}}};
ctx.globalThis=ctx;
vm.createContext(ctx);vm.runInContext(html.slice(start,end),ctx);
ctx.openSettings(true);
assert.equal(calls[0].focusZhihu,true);
calls[0].onSaved({effective_text:{model:'exact-model'}});
assert.equal(ctx.state.modelName,'exact-model');assert(ctx.refreshed);
button.onclick();assert.equal(calls[1].focusZhihu,false);
const handler=button.onclick;
ctx.document={body:{dataset:{}},querySelector:()=>null,getElementById:id=>id==='setbtn'?button:null};
ctx.location={pathname:'/literature',search:''};
vm.runInContext(fs.readFileSync('web/studyone-workspace.js','utf8'),ctx);
ctx.StudyOneWorkspace.mountWorkspaceChrome();
assert.equal(button.onclick,handler); // Workspace chrome must preserve the reader's callback.
assert(!html.includes('id="setmask"'));
assert(!html.includes('async function saveSettings('));
console.log('PASS reader settings and Zhihu entry use unified center and preserve model update');
