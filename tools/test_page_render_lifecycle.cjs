const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const reader = fs.readFileSync('web/reader.html', 'utf8');
const source = reader.slice(reader.indexOf('async function drawPage('), reader.indexOf('const KIND_CN'));

function fixture() {
  let resolvePage;
  const inserted = [], overlays = [];
  const original = {insertBefore: node => inserted.push(node), appendChild: node => overlays.push(node)};
  let current = original;
  let paints = 0;
  const context = {
    state: {
      doc: {getPage: () => new Promise(resolve => {resolvePage = resolve;})},
      drawn: new Set(), sizes:{'1':[600,800]}, zoom:1, sel:0,
      paras:[{kind:'body',rects:[{page:1,bbox:[60,80,300,120]}]}],
    },
    pagesEl: {querySelector: () => current},
    window: {devicePixelRatio:1},
    document: {createElement: () => ({getContext: () => ({}),style:{},dataset:{}})},
    paintFigureRecordTargets: () => {paints++;}, paintReadAlongLinks(){}, paintMarks(){},
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  const page = {getViewport: () => ({}),render: () => ({promise:Promise.resolve()})};
  return {context, inserted, overlays, paints: () => paints, resolve: () => resolvePage(page),
    replace: () => {current = {};}, changeDocument: () => {context.state.doc = {};}};
}

(async () => {
  for (const action of ['replace','changeDocument']) {
    const f = fixture();
    const pending = f.context.drawPage(1);
    f[action]();
    f.resolve();
    await pending;
    assert.strictEqual(f.inserted.length, 0);
    assert.strictEqual(f.paints(), 0);
  }
  const f = fixture();
  const pending = f.context.drawPage(1);
  let jumped = false;
  const overlayReady = f.context.drawPage(1).then(()=>{jumped=true;});
  await new Promise(resolve=>setImmediate(resolve));
  assert.strictEqual(jumped,false,'reveal must wait for the observer-triggered render');
  f.resolve();
  await Promise.all([pending,overlayReady]);
  await f.context.drawPage(1);
  assert(f.context.state.drawn.has(1));
  assert.strictEqual(f.inserted.length, 1);
  assert.strictEqual(f.overlays.length, 1);
  assert.strictEqual(f.paints(), 1);
  const metadata = fixture();
  metadata.context.state.paras[0].selectable = false;
  const skipped = metadata.context.drawPage(1);
  metadata.resolve();
  await skipped;
  assert.strictEqual(metadata.overlays.length, 0);
  const retry=fixture();
  const wrapper=retry.context.pagesEl.querySelector();
  wrapper.isConnected=true;
  wrapper.querySelectorAll=()=>[];
  retry.context.warnBar=()=>{};
  retry.context.console={warn(){}};
  const getPage=retry.context.state.doc.getPage;
  retry.context.state.doc.getPage=async()=>{throw Error('interrupted');};
  await retry.context.drawPage(1);
  assert(!retry.context.state.drawn.has(1));
  retry.context.state.doc.getPage=getPage;
  const retried=retry.context.drawPage(1);
  retry.resolve();
  await retried;
  assert.equal(retry.overlays.length,1);
  console.log('PASS late page loading cannot paint into replaced pages or another document');
})().catch(error => {console.error(error);process.exitCode=1;});
