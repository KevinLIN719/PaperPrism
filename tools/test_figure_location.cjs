const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync('web/figure.js', 'utf8');
let displayed;
let clears = 0;
const context = {
  figureSelection: null,
  state: {sizes: {'3':[612,792]}},
  pagesEl: {querySelector: () => ({appendChild() {}}), querySelectorAll: () => []},
  document: {createElement: () => ({scrollIntoView() {}})},
  placeFigureBox: (node, bounds) => { displayed = bounds; },
  clearFigure() { clears++; context.figureSelection = null; },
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
context.figureSelection = {manual:true,page:3,bounds:record.location_bounds};
context.locateFigureRecord(record);
assert(context.figureSelection);
assert.strictEqual(clears,0);
const another = {...legacy, page:4};
context.locateFigureRecord(another);
assert.strictEqual(context.figureSelection,null);
assert.strictEqual(clears,1);
assert.deepStrictEqual(displayed,another.bounds);
context.figureSelection = {page:4,bounds:another.bounds};
context.locateFigureRecord(record);
assert(context.figureSelection);
assert.strictEqual(clears,1);
console.log('PASS corrected figure location excludes following text and preserves legacy crop fallback');
vm.runInContext(source.slice(source.indexOf('function figureDistance('), source.indexOf("$('#figure-explain').onclick")),context);
const paras=[
  {kind:'caption',page:1,text:'Figure 4: previous',rects:[{page:1,bbox:[10,20,90,30]}]},
  {kind:'caption',page:1,text:'Figure 5: selected',rects:[{page:1,bbox:[10,70,90,80]}]},
  {kind:'body',page:2,text:'Results in Figure 4'},
  {kind:'body',page:2,text:'Results in Figure 5'}
];
const select=item=>context.collectFigureContext(paras,{page:1,bounds:[.1,.31,.9,.6]},{1:[100,100]},item);
assert.strictEqual(select().caption.idx,0);
const bound=select({idx:1,caption:paras[1].text});
assert.strictEqual(bound.caption.idx,1);
assert.strictEqual(bound.paragraphs[0].idx,3);
const independent=select({idx:null,caption:paras[1].text});
assert.strictEqual(independent.caption,null);
assert.strictEqual(independent.paragraphs[0].idx,3);
console.log('PASS indexed caption and reference override proximity, manual selection retains proximity');
