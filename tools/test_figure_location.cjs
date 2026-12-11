const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync('web/figure.js', 'utf8');
let displayed;
const context = {
  state: {sizes: {'3':[612,792]}},
  pagesEl: {querySelector: () => ({appendChild() {}}), querySelectorAll: () => []},
  document: {createElement: () => ({scrollIntoView() {}})},
  placeFigureBox: (node, bounds) => { displayed = bounds; },
  drawPage() {},
};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function locateFigureRecord('), source.indexOf('function renderFigureLinks(')), context);
const record = {page:3, bounds:[.1,.08,.9,.58], location_bounds:[184/612,64/792,428/612,416.7/792], sources:[]};
const following = {text:'The Transformer follows this overall architecture', rects:[{page:3,bbox:[107.7,436.8,505.2,468.6]}]};
assert.strictEqual(context.recordMatchesParagraph(record, following), false);
context.locateFigureRecord(record);
assert.deepStrictEqual(displayed, record.location_bounds);
const legacy = {...record};
delete legacy.location_bounds;
context.locateFigureRecord(legacy);
assert.deepStrictEqual(displayed, legacy.bounds);
console.log('PASS corrected figure location excludes following text and preserves legacy crop fallback');
