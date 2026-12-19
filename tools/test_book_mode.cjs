const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function app() {
  class Element {
    constructor(tagName) {
      this.tagName = tagName;
      this.children = [];
      this.attributes = new Map();
      this.classList = { toggle() {} };
      this.text = '';
    }
    append(...children) { this.children.push(...children); }
    prepend(child) { this.children.unshift(child); }
    before(child) { this.inserted = child; }
    replaceChildren(...children) { this.children = children; }
    setAttribute(key, value) { this.attributes.set(key, value); }
    removeAttribute(key) { this.attributes.delete(key); }
    set textContent(text) { this.text = text; this.children = []; }
    get textContent() { return this.text + this.children.map(node => node.textContent).join(''); }
    find(predicate) { return this.all(predicate)[0]; }
    all(predicate) { return [...(predicate(this) ? [this] : []), ...this.children.flatMap(node => node.all(predicate))]; }
  }
  const panes = Object.fromEntries(['sumpane', 'routepane', 'bar-meta'].map(id => [id, new Element('div')]));
  const records = new Map();
  const jumps = [];
  let page = 1;
  let pageRect;
  const state = { sha: 'craig', doc: { numPages: 318 }, paras: [] };
  const context = {
    document: {
      body: new Element('body'), getElementById: id => id === 'scroll' ? { getBoundingClientRect: () => ({ top: 0 }) } : panes[id],
      createElement: tag => new Element(tag), dispatchEvent() {},
      querySelector: () => pageRect && { getBoundingClientRect: () => pageRect },
    },
    localStorage: { getItem: key => records.get(key), setItem: (key, value) => records.set(key, value) },
    CustomEvent: class {}, state, gotoPage: (target, offset) => jumps.push([target, offset]), currentReadingPage: () => page,
  };
  vm.runInNewContext(fs.readFileSync('web/book-mode.js', 'utf8'), context);
  context.BookMode.init();
  return {
    mode: context.BookMode, state, jumps, selector: panes['bar-meta'].inserted,
    summary: panes.sumpane, route: panes.routepane,
    pageChanged(value) { page = value; context.BookMode.pageChanged(value); },
    jumpViewport(page, offset, height) {
      pageRect = { top: -Math.floor(offset * height), height };
      this.pageChanged(page);
    },
  };
}

function launch(parse) {
  const reader = app();
  reader.state.paras = parse.paras;
  reader.mode.prepare('papers/textbook.pdf', parse);
  return reader;
}

const openingPages = [12, 24, 55, 75, 100, 120, 145, 165, 183, 203, 225, 254, 276];
const row = (title, page, level = 1) => ({ title, page, level });
const chapters = openingPages.flatMap((page, index) => {
  const number = index + 1;
  const title = ['概述', '空间描述和变换', '操作臂运动学'][index] || `正文 ${number}`;
  const topic = ['机器人系统', '描述：位置、姿态与位姿', '连杆的描述'][index] || `内容 ${number}`;
  return [row(`第${number}章 ${title}`, page), row(`${number}.1 引言`, page, 2),
    row(`${number}.2 ${topic}`, page, 2), row(`${number}.3 习题`, page + 7, 2),
    row(`${number}.4 MATLAB练习`, page + 8, 2)];
});
const body = (text, page) => ({ kind: 'body', page, text });
const bookTitle = 'Introduction to Robotics: Mechanics and Control, Fourth Edition';
const synthetic = {
  ocr_book: true,
  book_outline: [row('封面', 1), row('版权', 4), row('目录', 9), ...chapters, row('附录A', 293), row('索引', 309)],
  paras: [body('本章概述工业机器人和机械臂的应用。接下来将介绍描述机械臂运动的方法，以及为什么需要用坐标系表示工具和零件的位置。', 12),
    body(bookTitle, 24), body('2.1引言', 24),
    body('机器人操作的定义是指通过某种机构使零件和工具在空间运动。要描述这种运动，需要建立坐标系并规定位置和姿态的表示方法。', 24),
    body(bookTitle, 55), body('3.1 引言', 55),
    body('运动学研究操作臂的运动特性，而不考虑使操作臂产生运动时施加的力。这个例子使用位置和姿态描述各个连杆的运动。', 55)],
};

async function checkCraig(parse) {
  const reader = launch(parse);
  assert.equal(reader.mode.active(), true);
  assert.equal(reader.mode.scan(), true);
  await reader.mode.render();
  assert.match(reader.summary.textContent, /全书概览/);
  assert.match(reader.summary.textContent, /开始阅读.*第\s*1\s*章/);
  assert.equal(reader.summary.all(node => node.className === 'book-entry').length, 3);
  const overviewExcerpt = reader.summary.find(node => node.tagName === 'figcaption');
  assert.match(overviewExcerpt.textContent, /首章原文摘录/);
  overviewExcerpt.find(node => node.tagName === 'button').onclick();
  assert.equal(reader.jumps.at(-1)[0], 12);
  assert.match(reader.route.textContent, /0 \/ 13 章已完成/);
  assert.ok(reader.route.find(node => node.tagName === 'summary' && node.textContent === '前置资料'));
  assert.ok(reader.route.find(node => node.tagName === 'summary' && node.textContent === '附录与索引'));
  assert.equal(reader.route.all(node => node.type === 'checkbox').length, 13);

  reader.pageChanged(24);
  assert.match(reader.summary.find(node => node.tagName === 'blockquote').textContent, /^机器人操作的定义是指/);
  assert.match(reader.summary.textContent, /本章练习/);
  assert.match(reader.summary.find(node => node.className === 'book-topics' && /MATLAB/.test(node.textContent)).textContent, /MATLAB/);
  assert.match(reader.summary.textContent, /位置、姿态与位姿/);
  const source = reader.summary.find(node => node.tagName === 'figcaption');
  source.find(node => node.tagName === 'button').onclick();
  assert.equal(reader.jumps.at(-1)[0], 24);
  assert.match(reader.route.find(node => node.attributes.has('data-current-chapter')).textContent, /第\s*2\s*章/);
  const chapterTwo = reader.route.find(node => /^第\s*2\s*章/.test(node.attributes.get('aria-label') || '') && node.type === 'checkbox');
  chapterTwo.checked = true;
  chapterTwo.onchange();
  assert.match(reader.route.textContent, /1 \/ 13 章已完成/);

  reader.pageChanged(25);
  assert.match(reader.summary.find(node => node.className === 'book-position').textContent, /2\.2/);
  reader.pageChanged(55);
  assert.match(reader.summary.find(node => node.tagName === 'blockquote').textContent, /^运动学研究操作臂/);
  reader.selector.value = 'standard';
  reader.selector.onchange();
  reader.mode.reset();
  reader.mode.prepare('papers/another-name.pdf', parse);
  assert.equal(reader.mode.active(), false);
  assert.equal(reader.mode.scan(), true);
  reader.selector.value = 'book';
  reader.selector.onchange();
  await reader.mode.render();
  assert.match(reader.route.textContent, /1 \/ 13 章已完成/);
}

(async () => {
  await checkCraig(synthetic);
  if (process.argv[2]) {
    const actual = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
    await checkCraig(actual.parse || actual);
  }
  const native = launch({ ...synthetic, ocr_book: false });
  assert.equal(native.mode.active(), true);
  assert.equal(native.mode.scan(), false);

  const geometry = launch({ ...synthetic, paras: [
    ...synthetic.paras,
    { ...body('2.1引言', 24), rects: [{ bbox: [40, 161, 90, 175] }] },
    { ...body('2.2描述：位置、姿态与位姿', 24), rects: [{ bbox: [40, 302, 200, 320] }] },
  ] });
  geometry.state.sizes = { 24: [506, 730] };
  await geometry.mode.render();
  for (const height of [610, 1362, 1893]) {
    for (const prefix of ['2.1', '2.2']) {
      const section = geometry.route.find(node => node.className === 'book-entry' && node.textContent.startsWith(prefix));
      section.onclick();
      const destination = geometry.jumps.at(-1);
      assert.equal(destination[0], 24);
      assert.ok(destination[1] > 0);
      geometry.jumpViewport(...destination, height);
      assert.equal(section.attributes.get('aria-current'), 'location');
    }
  }

  const plain = launch({ paras: [] });
  assert.equal(plain.mode.active(), false);
  plain.selector.value = 'book';
  plain.selector.onchange();
  await plain.mode.render();
  assert.match(plain.route.textContent, /未找到可定位的章节目录/);
  assert.ok(plain.route.find(node => node.tagName === 'form'));

  const bookmarks = launch({ ocr_book: true, paras: [] });
  bookmarks.state.doc.getOutline = async () => [{ title: 'Part IV', items: [{ title: 'Chapter 1', dest: 'chapter' }] }];
  bookmarks.state.doc.getDestination = async name => name === 'chapter' ? [{ num: 5 }] : null;
  bookmarks.state.doc.getPageIndex = async ref => ref.num;
  await bookmarks.mode.render();
  assert.match(bookmarks.route.textContent, /Chapter 1第 6 页/);
  const bookmark = bookmarks.route.find(node => node.className === 'book-entry' && node.textContent.startsWith('Chapter 1'));
  bookmark.onclick();
  assert.equal(bookmarks.jumps.at(-1)[0], 6);

  console.log('PASS: source excerpts, nested route, chapter progress, page tracking, per-document mode and PDF bookmark/page fallbacks');
})().catch(error => { console.error(error); process.exitCode = 1; });
