const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const code = fs.readFileSync('web/reading-navigation.js', 'utf8');
const elements = new Map();
function element(id) {
  const el = {id, children: [], scrollTop: 0, scrollLeft: 0, clientTop: 0,
    style: {}, dataset: {}, appendChild(child) { this.children.push(child); },
    after(child) { elements.set(child.id, child); }, setAttribute() {},
    getBoundingClientRect: () => ({top: 0}),
    scrollTo({top, left}) { this.scrollTop = top; this.scrollLeft = left; }};
  if (id) elements.set(id, el); return el;
}
const scroll = element('scroll'); element('pagemeter');
const pane = element('sumcard'); pane.scrollTop = 66;
let tab = 'sum', drawGate = null, pageHeight = 1000, clickHit;
const ctx = {
  console, state: {path: 'A', annoToken: 1, doc: {}, sel: -1, paras: [{page: 2}]},
  document: {
    getElementById: id => elements.get(id), createElement: () => element(),
    querySelector: () => ({dataset: {tab}}),
    querySelectorAll: selector => selector.includes('#panel') ? [pane] : [],
  },
  pagesEl: {addEventListener(name,handler){if(name==='click')clickHit=handler;},querySelector: selector => {
    const page = Number(selector.match(/data-page="(\d+)"/)?.[1]);
    return page > 0 && page <= 4 ? {getBoundingClientRect: () => ({top: (page - 1) * pageHeight - scroll.scrollTop, height: pageHeight})} : null;
  }},
  currentReadingPage: () => Math.floor(scroll.scrollTop / pageHeight) + 1,
  updatePageMeter() {}, drawPage: () => drawGate || Promise.resolve(),
  select(i) { ctx.state.sel = i; tab = 'para'; }, showTab(name) { tab = name; },
  gotoPage(p) { scroll.scrollTop = (Number(p) - 1) * 1000; },
  async revealPara(i) { await ctx.drawPage(); ctx.select(i); scroll.scrollTop = 1200; },
  locateFigureRecord(record) { scroll.scrollTop = (record.page - 1) * 1000 + 200; },
};
ctx.window = ctx; vm.createContext(ctx); vm.runInContext(code, ctx);
const [previous, next] = elements.get('reading-navigation').children;
(async () => {
  assert(previous.disabled && next.disabled);
  scroll.scrollTop = 123; scroll.scrollLeft = 17;
  await ctx.revealPara(0); assert.equal(previous.disabled, false); assert.equal(tab, 'para');
  pane.scrollTop = 7;
  await previous.onclick(); assert.equal(scroll.scrollTop, 123); assert.equal(scroll.scrollLeft, 17);
  assert.equal(tab, 'sum'); assert.equal(pane.scrollTop, 66); assert.equal(ctx.state.sel, -1);
  await next.onclick(); assert.equal(scroll.scrollTop, 1200); assert.equal(tab, 'para'); assert.equal(ctx.state.sel, 0);
  ctx.gotoPage(4); await previous.onclick(); assert.equal(scroll.scrollTop, 1200);
  ctx.locateFigureRecord({page: 3}); assert.equal(next.disabled, true);
  await previous.onclick(); assert.equal(scroll.scrollTop, 1200);
  await next.onclick(); assert.equal(scroll.scrollTop, 2200);
  // Manual reading between jumps becomes the return position of the next jump.
  scroll.scrollTop = 2450; ctx.gotoPage(2); await previous.onclick(); assert.equal(scroll.scrollTop, 2450);
  // Page-relative restoration survives zoom/reflow between the jump and return.
  ctx.gotoPage(2); pageHeight = 1500; await previous.onclick(); assert.equal(scroll.scrollTop, 3675);
  pageHeight = 1000;
  // A document identity change invalidates both directions even without an explicit reset.
  ctx.state.path = 'B'; ctx.state.annoToken++; await next.onclick(); assert(previous.disabled && next.disabled);
  ctx.gotoPage(3); ctx.resetReadingNavigation(); assert(previous.disabled && next.disabled);
  let unblock;
  scroll.scrollTop=300;
  ctx.gotoPage(2);
  drawGate=new Promise(resolve=>unblock=resolve);
  const interrupted=previous.onclick();
  ctx.gotoPage(3);unblock();await interrupted;
  drawGate=null;
  await previous.onclick();assert.equal(scroll.scrollTop,1000);
  await previous.onclick();assert.equal(scroll.scrollTop,300,'interrupted return preserved original destination');
  drawGate=new Promise(resolve=>unblock=resolve);
  const manual=next.onclick();
  clickHit({target:{closest:()=>true}});scroll.scrollTop=456;
  unblock();await manual;
  assert.equal(scroll.scrollTop,456);assert.equal(next.disabled,false);
  drawGate=null;await next.onclick();assert.equal(scroll.scrollTop,1000);
  ctx.resetReadingNavigation();
  // A pending restore may not change the newly opened document or reenable history.
  ctx.gotoPage(4); let release; drawGate = new Promise(resolve => release = resolve);
  const pending = previous.onclick(); ctx.state.path = 'C'; ctx.state.annoToken++; ctx.resetReadingNavigation();
  scroll.scrollTop = 88; release(); await pending; assert.equal(scroll.scrollTop, 88); assert(previous.disabled && next.disabled);
  drawGate = null;
  // A late paragraph jump does not publish a trail in the next document.
  drawGate = new Promise(resolve => release = resolve); const jump = ctx.revealPara(0);
  ctx.state.annoToken++; ctx.resetReadingNavigation(); release(); await jump;
  assert(previous.disabled && next.disabled);
  const html = fs.readFileSync('web/reader.html', 'utf8');
  assert(html.indexOf('src="/reading-navigation.js"') > html.indexOf('src="/figure-catalogue.js"'));
  const packager = fs.readFileSync('tools/package_browser_demo.py', 'utf8');
  assert(packager.includes("source.suffix in ('.css', '.js')"));
  console.log('PASS navigation return/forward, tab and panel scroll, source jump, branch, manual scroll, document reset and async isolation');
})().catch(error => { console.error(error); process.exitCode = 1; });
