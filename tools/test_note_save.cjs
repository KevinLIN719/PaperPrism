const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const reader = fs.readFileSync('web/reader.html', 'utf8').replace(/\r\n/g, '\n');
const start = reader.indexOf('  const addBtn = panel.querySelector("#noteadd");');
const notesStart = reader.indexOf('function renderNotes(', start);
const end = reader.lastIndexOf('\n}\n', notesStart);
assert(start >= 0 && end > start);

function button() {
  return {disabled: false, addEventListener(event, handler) { this.click = handler; }};
}

function setup(notes = []) {
  const add = button(), remove = button();
  remove.dataset = {id: 'existing'};
  const box = {value: 'Keep this draft', focus() {}};
  const panel = {
    querySelector: selector => selector === '#noteadd' ? add : box,
    querySelectorAll: () => [remove],
  };
  const calls = [];
  let resolve, redraws = 0;
  const context = {
    panel, state: {path: 'papers/first.pdf', notes, sel: 3, annoToken: 1},
    editor: {box, key: 'first:3', token: 1, path: 'papers/first.pdf'},
    crypto: {randomUUID: () => 'new-note'}, Date,
    select: () => { redraws++; },
    saveStore: (patch, path) => {
      calls.push({patch, path});
      return new Promise(done => { resolve = done; });
    },
  };
  vm.createContext(context);
  vm.runInContext(reader.slice(reader.indexOf('const noteDrafts ='),reader.indexOf('async function run()')),context);
  vm.runInContext('noteEditor = editor; rememberNoteDraft();',context);
  vm.runInContext('(function(i) {\n' + reader.slice(start, end) + '\n})(3)', context);
  return {context, add, remove, box, calls, finish: result => resolve(result), redraws: () => redraws};
}

async function test() {
  let ui = setup();
  let pending = ui.add.click();
  await ui.add.click();
  assert.strictEqual(ui.calls.length, 1);
  assert.strictEqual(ui.context.state.notes.length, 0);
  ui.finish(null);
  await pending;
  assert.strictEqual(ui.box.value, 'Keep this draft');
  assert.strictEqual(ui.context.state.notes.length, 0);
  assert.strictEqual(ui.add.disabled, false);
  assert.strictEqual(ui.redraws(), 0);

  pending = ui.add.click();
  ui.finish({ok: true});
  await pending;
  assert.strictEqual(ui.context.state.notes.length, 1);
  assert.strictEqual(ui.calls[1].path, 'papers/first.pdf');
  assert.strictEqual(ui.redraws(), 1);

  ui = setup();
  pending = ui.add.click();
  ui.box.value = 'New draft typed during save';
  ui.finish({ok: true});
  await pending;
  assert.strictEqual(ui.box.value, 'New draft typed during save');
  assert.strictEqual(ui.context.state.notes[0].text, 'Keep this draft');

  ui = setup([{id: 'existing', text: 'Retain until deletion succeeds'}]);
  pending = ui.remove.click();
  ui.finish(null);
  await pending;
  assert.strictEqual(ui.context.state.notes.length, 1);
  assert.strictEqual(ui.remove.disabled, false);
  pending = ui.remove.click();
  ui.finish({ok: true});
  await pending;
  assert.strictEqual(ui.context.state.notes.length, 0);

  ui = setup();
  pending = ui.add.click();
  ui.context.state.path = 'papers/second.pdf';
  ui.context.state.notes = [];
  ui.finish({ok: true});
  await pending;
  assert.strictEqual(ui.context.state.notes.length, 0);
  assert.strictEqual(ui.calls[0].path, 'papers/first.pdf');
  assert.strictEqual(ui.redraws(), 0);

  ui = setup();
  pending = ui.add.click();
  ui.context.state.sel = 7;
  ui.finish({ok: true});
  await pending;
  assert.strictEqual(ui.context.state.notes.length, 1);
  assert.strictEqual(ui.redraws(), 0);
  console.log('PASS failed note writes preserve drafts and records, retry succeeds, duplicate clicks and document switches remain safe');
}

test().catch(error => { console.error(error); process.exitCode = 1; });
