const fs=require('fs'),vm=require('vm'),assert=require('assert');
const katex=require('../web/vendor/katex/katex.min.js');
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.dataset={};}
  replaceChildren(...items){this.children=items;}appendChild(item){this.children.push(item);return item;}
  setAttribute(){} closest(){return null;}
}
const calls=[];
const document={createElement:tag=>new Element(tag),createDocumentFragment:()=>new Element('fragment'),createTextNode:nodeValue=>({nodeValue}),
  createTreeWalker:root=>{let index=0;return {nextNode:()=>root.nodes[index++]||null};}};
const context={document,NodeFilter:{SHOW_TEXT:4},katex:{render:(tex,element,options)=>{
  calls.push({tex,options});element.html=katex.renderToString(tex,options);
}}};vm.createContext(context);vm.runInContext(fs.readFileSync('web/reading-math.js','utf8'),context);
const box=new Element('div');
assert(context.renderReadingMath(box,String.raw`\frac{x_i}{2}+\sum_{j=1}^{n}a_j`));
assert(box.html.includes('<math'));assert(box.html.includes('mfrac'));assert(box.html.includes('msub'));
assert.strictEqual(calls[0].options.trust,false);assert.strictEqual(calls[0].options.maxExpand,100);
for(const raw of ['$x_i$', '$$x_i$$',String.raw`\[x_i\]`,String.raw`\(x_i\)`]){
  assert(context.renderReadingMath(box,raw));
  assert.strictEqual(calls.at(-1).tex,'x_i');
}
assert.strictEqual(context.readingTexSource('$x$ and $y$'),'$x$ and $y$');
assert.strictEqual(context.readingTexSource(String.raw`\(a\) + \(b\)`),String.raw`\(a\) + \(b\)`);
const count=calls.length;
assert(!context.renderReadingMath(box,String.raw`\href{javascript:alert(1)}{x}`));assert.strictEqual(calls.length,count);
assert(!context.renderReadingMath(box,String.raw`\htmlClass{evil}{x}`));
assert(!context.renderReadingMath(box,String.raw`\frac{`));assert.strictEqual(box.dataset.mathError,'invalid');
function inline(text,skip=false){const node={nodeValue:text,parentElement:{closest:()=>skip?{}:null},replaceWith(fragment){this.replaced=fragment;}};context.renderInlineMath({nodes:[node]});return node;}
const prose=inline(String.raw`正文 $x_i$ 与 \(y^2\)，$$\frac{a}{b}$$`);
assert.strictEqual(prose.replaced.children.filter(e=>e.tag==='span').length,2);
assert.strictEqual(prose.replaced.children.filter(e=>e.tag==='div').length,1);
assert(!inline('Costs $20 and $30.').replaced);assert(!inline('bare x_i + y^2').replaced);
assert(!inline('$x$',true).replaced);assert(!inline(String.raw`escaped \$x$`).replaced);
delete context.katex;assert(!context.renderReadingMath(box,'x'));assert.strictEqual(box.dataset.mathError,'renderer-unavailable');
const css=fs.readFileSync('web/vendor/katex/katex.min.css','utf8');
for(const match of css.matchAll(/url\((fonts\/[^)]+)\)/g))assert(fs.existsSync('web/vendor/katex/'+match[1]),match[1]);
assert.strictEqual(katex.version,'0.16.47');
console.log('PASS local KaTeX MathML, safe fallback, inline delimiters, currency/code exclusions and local font paths');
