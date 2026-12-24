const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('web/reader.html','utf8');
const fit=html.match(/function fitWidth\(width\) \{[\s\S]*?\n\}/)[0];
const scroll={clientWidth:1000};
let padding=20;
const ctx={$:()=>scroll,getComputedStyle:()=>({paddingLeft:String(padding),paddingRight:String(padding)})};
vm.createContext(ctx);vm.runInContext(fit,ctx);
for(const width of [1000,700,400])for(const space of [20,12,0]){
  scroll.clientWidth=width;padding=space;
  assert(Math.abs(ctx.fitWidth(612)*612-(width-space*2))<1e-8);
}
// Mixed page sizes and oversized sheets must grow the strip instead of
// centering into negative, unreachable scroll space in the narrow column.
assert.match(html,/#pages\s*\{[^}]*width:\s*max-content;[^}]*min-width:\s*100%/);
assert.match(html,/#pages > \.page\s*\{\s*flex:\s*none/);
console.log('PASS column-local fit width across viewport/padding changes and nonnegative overflow layout');
