const assert = require('node:assert/strict');
const html = require('node:fs').readFileSync('web/study.html', 'utf8');
const code = html.split('<script type="module">')[1].split('</script>')[0];
const saved = new Map(), requests = [];
const localStorage = {
  setItem:(k,v)=>saved.set(k,v), getItem:k=>saved.get(k), removeItem:k=>saved.delete(k)
};
async function mount() {
  const nodes = {};
  const node = () => ({value:'', children:[], add(o){if(!this.value)this.value=o.value},
    replaceChildren(){this.children=[]},append(...items){this.children.push(...items);
      this.firstChild=this.children[0];this.lastChild=this.children.at(-1)}});
  const get = id => nodes[id] ||= node();
  const document = {getElementById:get,createElement:node,querySelector:get};
  const courses = {'D1/main':{title:'HTTP',fields:{}}, 'D2/main':{title:'JSON',fields:{}}};
  const fetch = async (_,opts) => {
    if(!opts)return Response.json({courses,sources:{'server.py':'snippet'},provider:'codex-app'});
    requests.push(JSON.parse(opts.body));
    return new Response('{"delta":"A"}\n{"answer":"AB"}\n');
  };
  const Option = function(label,value){this.value=value};
  const AsyncFunction = Object.getPrototypeOf(async()=>{}).constructor;
  await new AsyncFunction('document','localStorage','fetch','Option',code)(document,localStorage,fetch,Option);
  assert.equal(nodes.title.textContent,'HTTP');
  return nodes;
}
(async()=>{
  let ui=await mount();
  ui.answer.value='draft';
  ui.answer.oninput({target:ui.answer});
  ui=await mount();
  assert.equal(ui.answer.value,'draft');
  await ui.form.onsubmit({preventDefault(){}});
  ui=await mount();
  assert.equal(ui.log.children.length,2);
  ui.answer.value='next';
  await ui.form.onsubmit({preventDefault(){}});
  assert.deepEqual(requests[1].history,['draft','AB','next']);
  ui.course.value='D2/main';
  ui.course.onchange();
  assert.equal(ui.log.children.length,0);
  console.log('PASS Tutor draft, history, streaming and module isolation');
})().catch(e=>{console.error(e); process.exitCode=1});
