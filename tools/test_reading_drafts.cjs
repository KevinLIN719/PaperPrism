const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const code=fs.readFileSync('web/reading-editor.js','utf8');
const storage=new Map(),state={sha:'paper1',parseVersion:3,paras:[{page:1},{page:2}],
  entries:[{id:'saved',kind:'note'}],notes:[{id:'comment',text:'original'}]};
const ctx={state,entryNames:{note:'笔记'},paragraphDraftKey:i=>'key'+i,localStorage:{
  get length(){return storage.size;},key:i=>[...storage.keys()][i],getItem:key=>storage.get(key),
  setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)}};
vm.createContext(ctx);
vm.runInContext(code.slice(code.indexOf('const draftCache'),code.indexOf('function bindPersistentDraft')),ctx);
for(const name of ['entry:new','entry:saved','annotation:comment','entry:deleted','paragraph:2:0','paragraph:3:0','paragraph:3:1'])
  storage.set(ctx.draftKey(name),JSON.stringify({key:'key0',text:'unsaved'}));
storage.set(ctx.draftKey('entry:malformed'),'{');
assert.equal(ctx.resumableDrafts().length,4);
assert.equal(ctx.resumableDrafts().filter(d=>d.idx!=null).length,1);
assert.equal(ctx.resumableDrafts().find(d=>d.annotation).record,state.notes[0]);
ctx.writeDraft(ctx.draftKey('review:new'),{kind:'review',text:'review-in-progress'});
assert.equal(ctx.resumableDrafts().length,5);
assert.equal(ctx.readDraft(ctx.draftKey('entry:new')).text,'unsaved');
assert.equal(ctx.resumableDrafts().find(d=>d.record?.kind==='review').label,'读后回顾');
ctx.readingBookmark={bookmarks:[{page:7,question:'confirm sample'}]};
vm.runInContext(code.slice(code.indexOf('function reviewTemplate'),code.indexOf('function openReadingEditor')),ctx);
state.notes.push({idx:1,text:'my evidence'});
state.entries.push({kind:'formula',page:4,latex:'a=b'},{kind:'question',title:'open',text:'problem'},
  {kind:'question',resolved:true,text:'closed'});
const review=ctx.reviewTemplate();
for(const t of ['第 2 页 · my evidence','第 7 页 · confirm sample','待定位 · original','第 4 页 · $a=b$','open · problem'])assert(review.includes(t));
assert(!review.includes('closed'));
state.notes.push({text:'a'.repeat(30000)});
assert(ctx.reviewTemplate().length<20000 && ctx.reviewTemplate().includes('其余内容'));
state.sha='paper2';
assert.equal(ctx.resumableDrafts().length,0);
ctx.localStorage=null;
assert.equal(ctx.writeDraft(ctx.draftKey('entry:new'),{text:'offline'}),false);
assert.equal(ctx.resumableDrafts().length,1);
ctx.writeDraft(ctx.draftKey('entry:new'),null);
assert.equal(ctx.resumableDrafts().length,0);
console.log('PASS draft isolation, deleted items, stale anchors and disabled storage');
