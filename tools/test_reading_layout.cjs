const assert=require('node:assert/strict');
const core=require('../web/reading-layout-core.js');
const [standard,quick,detail]=core.presets.map(core.clean);
const ids=Object.keys(core.names);
assert.deepEqual(core.decode(null),{current:standard,saved:[]});
assert.throws(()=>core.decode('{'),SyntaxError);
assert.deepEqual(core.clean({left:['legacy'],right:[]}),standard);
assert.deepEqual(core.clean({left:['ask','ask','bad'],right:['ask','figure'],off:['rerun','bad','rerun'],width:[0,1e5]}),
  {left:['ask'],right:['figure'],off:['rerun'],width:[300,520],appearance:core.appearance()});
assert.deepEqual(core.decode(JSON.stringify({current:detail,saved:[{name:' a ',layout:quick},{name:'a'},null,{}]})),
  {current:detail,saved:[{name:'a',layout:quick}]});
assert.deepEqual(core.groups(detail,true).right,[...detail.right,...detail.left]);
assert.deepEqual(core.expand(detail,null,{left:'route',right:'ask'},'notes'),{left:'notes',right:'ask'});
assert.deepEqual(core.expand(detail,null,{left:'route',right:'ask'},'sum'),{left:'route',right:'sum'});
const leftOnly=core.clean({left:['notes'],right:[]});
assert.equal(core.groups(leftOnly,false).primary,'left');
assert.deepEqual(core.groups(leftOnly,false,'ask').left,['notes','ask']);
assert.deepEqual(core.expand(leftOnly,'ask',null,'ask'),{left:'ask',right:undefined});
assert.deepEqual(core.groups(leftOnly,true,'ask').right,['notes','ask']);
assert.deepEqual(core.move(detail,'route','left','notes').left,['route','notes']);
assert.deepEqual(core.move(detail,'notes','left').left,['route','notes']);
assert.deepEqual(core.move(detail,'ask','left','route').left,['notes','ask','route']);
assert.deepEqual(core.move(detail,'ask','bogus'),detail);
assert.deepEqual(core.move(detail,'ask','hidden').right,['para','figure','sum']);
const none=ids.reduce((state,id)=>core.move(state,id,'hidden'),standard);
assert.deepEqual(core.hidden(none),ids);
assert.deepEqual(core.groups(none,false,'sum').right,['sum']);
assert.deepEqual(core.decode(JSON.stringify({current:none})).current,none);
for(const preset of core.presets){
  const source=core.clean(preset);
  for(const id of ids)for(const side of ['left','right','hidden'])for(const before of [null,...ids]){
    const next=core.move(source,id,side,before);
    assert.deepEqual([...next.left,...next.right,...core.hidden(next)].sort(),[...ids].sort());
    assert.deepEqual(core.clean(next),next);
    assert.deepEqual(source,core.clean(preset));
  }
}
console.log('PASS workspace layout presets, normalization, move invariants, persistence and folded tabs');
