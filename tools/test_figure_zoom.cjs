const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync('web/reader.html', 'utf8');
const start = source.indexOf('async function paintPages()');
const end = source.indexOf('let meterTick = false;', start);
const box = {style: {left:'30%', top:'8%', width:'40%', height:'45%'}};
let selected = {closest: () => ({dataset:{page:'3'}}), cloneNode: () => box};
let children = [];
const context = {
  state: {doc:{numPages:3}, sizes:{'1':[612,792]}, zoom:1, obs:{disconnect(){}, observe(){}}},
  pagesEl: {
    querySelector: () => selected,
    set innerHTML(value) { children = []; },
    appendChild(node) { children.push(node); },
    querySelectorAll: () => children,
  },
  document: {createElement: () => ({style:{},dataset:{},children:[],appendChild(node){this.children.push(node);}})},
  cancelFigureDrag(){}, paintReadAlongLinks(){}, setPageTotal(){}, updatePageMeter(){},
};
vm.createContext(context);
vm.runInContext(source.slice(start, end), context);
(async () => {
  await context.paintPages();
  assert.strictEqual(children[0].children.length, 0);
  assert.strictEqual(children[2].children[0], box);
  assert.strictEqual(box.style.top, '8%');
  selected = null;
  await context.paintPages();
  assert(children.every(page => page.children.length === 0));
  console.log('PASS page repaint retains the current figure outline on its source page without restoring cleared selections');
})().catch(error => {console.error(error);process.exitCode=1;});
