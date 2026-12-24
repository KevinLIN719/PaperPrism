const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('web/reader.html', 'utf8');

// 1. Selection no longer uses yellow highlighter fill; translate uses underline layer
assert(
  html.includes('.textLayer ::selection { background: rgba(15, 23, 42, 0.08); color: transparent; }'),
  'textLayer selection should use subtle neutral tint instead of yellow highlight'
);
assert(
  html.includes('.tr-underline-rect') && html.includes('border-bottom: 2px solid'),
  'translate underline style should be defined'
);

// 2. Multi-color highlight layer and floating popover exist
for (const color of ['yellow', 'green', 'blue', 'pink', 'purple']) {
  assert(html.includes(`.hl-rect.hl-${color}`), `missing highlight style for ${color}`);
  assert(html.includes(`data-color="${color}"`), `missing popover swatch style for ${color}`);
}
assert(html.includes('id="s1-hl-popover"'), 'missing highlight popover container');
assert(html.includes('data-hl-translate="1"'), 'popover should include explicit translate action button');
assert(html.includes('setTranslateUnderline({ page: payload.page, rects: payload.rects })'), 'explicit/dblclick translate should draw underline after clearing selection');
assert(html.includes('if (!isDbl && e.detail >= 2) return;'), 'mouseup should defer double-click to dblclick handler');
assert(html.includes('saveStore({ highlight: item }'), 'creating highlight should persist via saveStore');
assert(html.includes('saveStore({ del_highlight: id }'), 'deleting highlight should persist via saveStore');

// 3. Execute mergeLineRects from reader.html to verify same-line merging and multi-line preservation
const fnMatch = html.match(/function mergeLineRects\(rects\) \{[\s\S]*?\n\}/);
assert(fnMatch, 'mergeLineRects helper not found');
const ctx = {};
vm.runInNewContext(fnMatch[0] + '\nthis.mergeLineRects = mergeLineRects;', ctx);

const merged = ctx.mergeLineRects([
  { x: 0.10, y: 0.20, w: 0.10, h: 0.02 },
  { x: 0.205, y: 0.201, w: 0.15, h: 0.02 },
  { x: 0.10, y: 0.24, w: 0.25, h: 0.02 },
]);
assert.equal(merged.length, 2, 'adjacent rects on same line should merge while next line stays separate');
assert(Math.abs(merged[0].x - 0.10) < 1e-6);
assert(Math.abs(merged[0].w - 0.255) < 1e-6);
assert(Math.abs(merged[1].y - 0.24) < 1e-6);

console.log('PASS reader highlights & translate underline');
