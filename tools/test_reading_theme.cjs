const assert=require('node:assert/strict');
const fs=require('fs'),vm=require('vm');
const core=require('../web/reading-layout-core.js');
const styles=new Map(),flags=new Set();
const media={matches:false,addEventListener(_,callback){this.update=callback;}};
const context={ReadingLayoutCore:core,matchMedia:()=>media,document:{documentElement:{
  style:{setProperty:(k,v)=>styles.set(k,v),removeProperty:k=>styles.delete(k)},
  toggleAttribute:(key,on)=>on?flags.add(key):flags.delete(key)
}}};
vm.runInNewContext(fs.readFileSync('web/reading-theme.js','utf8'),context);
const theme=context.ReadingTheme;
assert.deepEqual(core.appearance({theme:'constructor',custom:'url(bad)',accent:'yellow',tint:'false'}),core.appearance());
assert.deepEqual(core.decode('{"current":{"left":[],"right":["notes"]}}').current.appearance,core.appearance());
assert.equal(core.widthValue(600,330),520);
assert.equal(core.widthValue(32,460),300);
assert.equal(core.widthValue(319.6,330),320);
assert.equal(core.widthValue(NaN,337),337);
const custom={theme:'custom',custom:'#202a37',accent:'#2356fa',tint:true};
const next=core.move({...core.presets[1],appearance:custom},'notes','left');
const saved=core.decode(JSON.stringify({current:next,saved:[{name:'My layout',layout:next}]}));
assert.deepEqual(saved.current.appearance,custom);
assert.deepEqual(saved.saved[0].layout.appearance,custom);
theme.apply({theme:'system',tint:true});
assert.equal(flags.size,0);
media.matches=true;media.update();
assert(flags.has('data-reader-dark')&&flags.has('data-reader-tint'));
theme.apply({theme:'warm'});
assert(!flags.has('data-reader-dark')&&!flags.has('data-reader-tint'));
media.update();
assert.equal(styles.get('--paper'),core.themes.warm[1]);
theme.apply({});
assert.equal(styles.get('--paper'),core.themes.gray[1]);
assert.equal(core.decode(null).current.appearance.theme,'gray');
assert.equal(core.clean({...core.presets[0],appearance:{theme:'white'}}).appearance.theme,'white');
theme.apply({theme:'white'});
assert.equal(styles.size,0);
for(const name of Object.keys(core.themes)){
  for(const color of ['#000000','#ffffff','#757575','#767676','#777777','#7a7877','#218473','#ffdd33','#17004b']){
    const {colors:c}=theme.palette(core.appearance({theme:name,custom:color,accent:color}));
    for(const [text,background] of [['ink','paper'],['muted','paper'],['muted','button-soft'],
      ['button-ink','button-soft'],['ink','button-hover'],['on-accent','accent']]){
      assert(theme.contrast(c[text],c[background])>=4.5,[name,color,text,background].join(' '));
    }
  }
}
console.log('PASS theme contrast, persistence, system appearance and width limits');
