const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const reader = fs.readFileSync('web/reader.html', 'utf8');
let queried = 0;
const context = {
  state: {sel:-1, zoom:1, paras:[{selectable:false,kind:'body',rects:[{page:1,bbox:[60,80,400,100]}]}],annots:{0:{role:'背景'}}},
  showTab() {throw new Error('Nonreading metadata must not open a paragraph');},
  document: {querySelectorAll: () => []},
  pagesEl: {querySelector() {queried++;}},
};
vm.createContext(context);
vm.runInContext(reader.slice(reader.indexOf('function select('),reader.indexOf('function renderNotes(')),context);
vm.runInContext(reader.slice(reader.indexOf('async function revealPara('),reader.indexOf('function formatMathText(')),context);
vm.runInContext(reader.slice(reader.indexOf('function paintMarks()'),reader.indexOf('const tipEl = $("#ztip");')),context);
(async () => {
  context.select(0);
  await context.revealPara(0);
  context.paintMarks();
  assert.strictEqual(context.state.sel,-1);
  assert.strictEqual(queried,0);
  console.log('PASS author and contents metadata cannot be selected or draw stale annotation bars');
})().catch(error => {console.error(error);process.exitCode=1;});
