const assert=require('node:assert/strict');
const {tableCropPlan,tableGuideBands}=require('../web/table-original.js');
const targets=[.05,.12,.16,.99].map((position,i)=>({label:String(i+1),position}));
const bands=tableGuideBands(targets);
for(let i=0;i<targets.length;i++){
  assert.ok(bands[i]>0 && bands[i]<=.065);
  assert.ok(targets[i].position-bands[i]/2>(targets[i-1]?.position??0));
  assert.ok(targets[i].position+bands[i]/2<(targets[i+1]?.position??1));
}
for(const bad of [[],null,[null],targets.slice().reverse(),[targets[0],targets[0]],[{position:NaN,label:'x'}]]){
  assert.equal(tableGuideBands(bad),null);
}
const bounds=[.1,.2,.6,.5];
for(const angle of [0,90,180,270]){
  const plan=tableCropPlan(bounds,angle,500,1000);
  const [a,b,c,d,e,f]=plan.transform;
  const corners=[[50,200],[300,200],[50,500],[300,500]]
    .map(([x,y])=>[Math.round((a*x+c*y)*plan.scale+e),Math.round((b*x+d*y)*plan.scale+f)]);
  assert.deepEqual(corners.map(p=>p.join(',')).sort(),
    [[0,0],[plan.width,0],[0,plan.height],[plan.width,plan.height]].map(p=>p.join(',')).sort());
  assert.deepEqual(corners[0],({0:[0,0],90:[0,plan.height],180:[plan.width,plan.height],270:[plan.width,0]})[angle]);
}
for(const invalid of [null,[0,1,2],[.4,.4,.4,.6],[.2,.4,1.1,.6],[0,0,NaN,1]]){
  assert.equal(tableCropPlan(invalid,0,600,800),null);
}
assert.equal(tableCropPlan(bounds,45,600,800),null);
const large=tableCropPlan([0,0,1,1],0,20000,23000);
assert(large.width<=2400 && large.height<=2300 && large.width*large.height<3210000);
console.log('PASS table preview transforms, rotation, invalid geometry and pixel budget');
