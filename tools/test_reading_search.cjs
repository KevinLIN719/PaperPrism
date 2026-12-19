const assert = require('node:assert/strict');
const {normalizeReadingSearch, findReadingMatches} = require('../web/reading-search.js');
assert.equal(normalizeReadingSearch('Multi-\n modal\tMODEL'), 'multimodal model');
assert.equal(normalizeReadingSearch('inter-\nnational'), 'international');
assert.equal(normalizeReadingSearch('中 文\n检 索'), '中文检索');
assert.equal(normalizeReadingSearch('ＦＯＯ soft\u00adhyphen'), 'foo softhyphen');
const paras = [
  {text: 'International inter-\nnational studies', page: 2},
  {text: '中文检索以及中文检索', rects: [{page: 4}]},
  {text: 'international', page: 5, selectable: false},
  {text: '<script>alert(1)</script>', page: 6}
];
const english = findReadingMatches(paras, 'INTERNATIONAL');
assert.deepEqual(english.map(hit => [hit.idx, hit.page,hit.count]), [[0, 2, 2]]);
const chinese = findReadingMatches(paras, '中 文检索');
assert.equal(chinese.length, 1);
assert.equal(chinese[0].count, 2);
assert.equal(chinese[0].page, 4);
assert.equal(findReadingMatches(paras, '').length, 0);
assert.equal(findReadingMatches(paras, 'absent').length, 0);
assert.equal(findReadingMatches(null, 'query').length, 0);
assert.equal(findReadingMatches(paras, '<script>')[0].match, '<script>');
console.log('Reading search tests passed');
