const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const reader = fs.readFileSync('web/reader.html', 'utf8');
const source = reader.slice(reader.indexOf('function currentReadingPage()'), reader.indexOf('function gotoPage('));
const bookmark = fs.readFileSync('web/reading-bookmark.js', 'utf8');
const bookmarkSource = bookmark.slice(bookmark.indexOf('function currentBookmarkPage()'), bookmark.indexOf('function updateBookmarkPage()'));
let bounds = [];
const input = {value: '', dataset: {}};
const context = {
  document: {activeElement: null},
  state: {paras: [{rects:[{page:4,bbox:[0,100,100,200]},{page:5,bbox:[0,100,100,200]}]}],sizes:{4:[600,1000],5:[600,1000]}},
  $: selector => selector === '#pnum' ? input : {getBoundingClientRect: () => ({top: 80, bottom: 900})},
  pagesEl: {querySelectorAll: () => bounds.map(([page, top, bottom]) => ({
    dataset: {page}, getBoundingClientRect: () => ({top, bottom, height:bottom-top}),
  }))},
};
vm.createContext(context);
vm.runInContext(source + bookmarkSource, context);

// A target near the top of the next page is centered with the prior page still visible.
bounds = [[4, -450, 365], [5, 385, 1200]];
assert.strictEqual(context.currentReadingPage(), 5);
assert.strictEqual(context.currentBookmarkPage(), 5);
context.updatePageMeter();
assert.strictEqual(input.value, 5);
assert.strictEqual(input.dataset.page, 5);

bounds = [[4, -20, 820], [5, 840, 1680]];
assert.strictEqual(context.currentReadingPage(), 4);
assert.strictEqual(context.currentBookmarkPage(), 4);
// The following page's leading blank margin alone does not advance the meter.
bounds = [[4, -20, 820], [5, 840, 1680]];
assert.strictEqual(context.currentReadingPage(), 4);
// Once its first text lines appear, advance even while most of page 4 is visible.
bounds = [[4, -140, 700], [5, 720, 1560]];
assert.strictEqual(context.currentReadingPage(), 5);
assert.strictEqual(context.currentBookmarkPage(), 5);
bounds = [[4, -20, 820], [5, 840, 1680]];
input.value = '12';
context.document.activeElement = input;
context.updatePageMeter();
assert.strictEqual(input.value, '12');
assert.strictEqual(input.dataset.page, 4);
let reads=0;
context.state.paras=[{get rects(){reads++;return [{page:5,bbox:[0,0,100,100]}];}}];
for(let i=0;i<100;i++)assert.equal(context.currentReadingPage(),5);
assert.equal(reads,1,'Index first text only once per paragraph array');

bounds = [];
assert.strictEqual(context.currentReadingPage(), 0);
assert.strictEqual(context.currentBookmarkPage(), 0);
// Reflow on the same page must move both controls, even with no page change.
const rail={style:{}}, popup={style:{}};
let paperLeft=350,readerLeft=330;
const dock={
  bookmarkRail:rail,bookmarkPopup:popup,readingBookmarkPath:'sample',state:{path:'sample'},
  bookmarkPage:3,currentBookmarkPage:()=>3,
  $:()=>({getBoundingClientRect:()=>({left:readerLeft,right:1040})}),
  pagesEl:{querySelector:selector=>{
    assert.strictEqual(selector,'.page[data-page="3"]');
    return {getBoundingClientRect:()=>({left:paperLeft})};
  }}
};
vm.runInNewContext(bookmark.slice(bookmark.indexOf('function updateBookmarkPage()'),
  bookmark.indexOf('function renderBookmarkRail()')),dock);
for(const [stage,page,expected] of [[330,350,350],[330,392.5,392.5],[0,20,20],[330,110,330]]){
  readerLeft=stage;paperLeft=page;dock.updateBookmarkPage();
  assert.strictEqual(rail.style.left,expected+'px');
  assert.strictEqual(popup.style.left,(expected+48)+'px');
}
context.updatePageMeter();
assert.strictEqual(input.value, '12');
console.log('PASS page meter and bookmarks advance when the next page starts showing text and preserve typed navigation');
