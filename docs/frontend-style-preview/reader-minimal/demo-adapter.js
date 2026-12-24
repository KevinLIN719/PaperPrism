/* All API requests terminate here. No model endpoint or secret is shipped. */
(() => {
  const originalFetch=window.fetch.bind(window), cache=new Map();
  const catalog=()=>originalFetch('./catalog.json').then(r=>r.json());
  const reply=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
  async function load(path){
    const entries=await catalog(),item=entries.find(x=>path==='papers/'+x.id || path===x.id);
    if(!item)throw Error('仅提供目录内的公共示例论文');
    if(!cache.has(item.id))cache.set(item.id,await originalFetch('./'+item.id+'.json').then(r=>r.json()));
    return cache.get(item.id);
  }
  function personal(id){try{const data=JSON.parse(localStorage.getItem('paperprism-browser-records:'+id)||'{}');return Object.fromEntries(['notes','entries','highlights','reading_bookmark','reading_goal','reading_discipline','repro_resources'].filter(k=>k in data).map(k=>[k,data[k]]))}catch{return {}}}
  function bundle(d){const messages=d.discussion.messages;const b={sha:d.id,file:d.file,parse:d.parse,summary:d.summary,annots:d.annots,figures:[],asks:messages,notes:[],entries:[],highlights:[],ask_reviews:{}};return Object.assign(b,personal(d.id))}
  function string(value,limit,required=false){if(typeof value!=='string'||value.length>limit||(required&&!value.trim()))throw Error('记录字段无效或内容过长');return value}
  const recordId=value=>string(value,200,true);
  function snapshot(value){if(!value||typeof value!=='object'||Array.isArray(value)||new TextEncoder().encode(JSON.stringify(value)).length>65536)throw Error('来源快照无效或过大');return value}
  function validEntry(value){
    if(!value||typeof value!=='object'||!['note','formula','clip','question','review'].includes(value.kind))throw Error('笔记类型无效');
    const allowed=['id','kind','title','text','latex','page','bounds','detail','tags','resolved','ts','idx','source'];
    if(Object.keys(value).some(k=>!allowed.includes(k)))throw Error('笔记包含未知字段');
    const out={id:recordId(value.id),kind:value.kind};
    for(const [k,limit] of [['title',500],['text',20000],['latex',10000],['detail',20000]])if(k in value)out[k]=string(value[k],limit);
    for(const [k,min] of [['page',1],['idx',0]])if(k in value){if(value[k]!==null&&(!Number.isInteger(value[k])||value[k]<min||value[k]>1000000))throw Error('页码或段落编号无效');out[k]=value[k]}
    if('bounds'in value){const b=value.bounds;if(b!==null&&(!Array.isArray(b)||b.length!==4||b.some(n=>typeof n!=='number'||!Number.isFinite(n)||n<0||n>1)||b[2]<b[0]||b[3]<b[1]))throw Error('选区坐标无效');out.bounds=b}
    const tags=value.tags===undefined?[]:value.tags;if(!Array.isArray(tags)||tags.length>30)throw Error('标签过多');out.tags=[...new Set(tags.map(t=>string(t,80,true)))];
    if('resolved'in value){if(typeof value.resolved!=='boolean')throw Error('问题状态无效');out.resolved=value.resolved}
    if('ts'in value){if(typeof value.ts!=='number'||!Number.isFinite(value.ts)||value.ts<0||value.ts>1e16)throw Error('时间戳无效');out.ts=value.ts}
    if(value.source!=null)out.source=snapshot(value.source);
    return out;
  }
  function upsert(records,item){if(!records.some(r=>r.id===item.id)&&records.length>=2000)throw Error('本篇记录已达到数量上限');return records.some(r=>r.id===item.id)?records.map(r=>r.id===item.id?item:r):[...records,item]}
  function validNote(value){const n=snapshot(value);recordId(n.id);string(n.text,20000,true);if(n.idx!=null&&(!Number.isInteger(n.idx)||n.idx<0||n.idx>1000000))throw Error('段落编号无效');for(const k of ['source','anchor_source'])if(n[k]!=null){snapshot(n[k]);if('text'in n[k])string(n[k].text,60000)}if('anchor_status'in n&&!['attached','unresolved'].includes(n.anchor_status))throw Error('批注锚点状态无效');if('anchor_indices'in n&&(!Array.isArray(n.anchor_indices)||n.anchor_indices.length>10000||n.anchor_indices.some(i=>!Number.isInteger(i)||i<0||i>1000000)))throw Error('批注锚点段落无效');if('anchor_reason'in n)string(n.anchor_reason,200);return n}
  window.paperPrismDemo={load};
  window.fetch=async(input,options={})=>{
    const url=new URL(typeof input==='string'?input:input.url,location.href);
    if(!url.pathname.includes('/api/'))return originalFetch(input,options);
    let route=url.pathname.split('/api/')[1].replace(/^workspaces\/(literature|books)\//,'');
    if(route==='documents')route='papers';
    let body={};try{body=JSON.parse(options.body||'{}')}catch{return reply({error:'体验版不支持文件上传'},403)}
    try{
      if(route==='health')return reply({ok:true,demo:true,usd_cny:7.1,llm:{model:'预生成缓存',key_set:false},zhihu:{}});
      if(route==='papers'){const items=await catalog();return reply({papers:await Promise.all(items.map(async x=>{const d=await load(x.id);return {path:'papers/'+x.id,name:x.field+' · '+x.title,kb:x.kb,cached:{annots:Object.keys(d.annots||{}).length,asks:d.discussion.messages.length}}}))})}
      if(route==='open'){const d=await load(body.path);return reply({cached:true,sha:d.id,path:body.path,file:d.file,bundle:bundle(d)})}
      if(route==='discussion'){
        if(body.action!=='list')return reply({error:'Offline v2: only prerecorded public discussions are available; live AI requires the local app.'},403);
        const d=await load(body.path);return reply({sessions:[d.discussion]});
      }
      if(route==='explain'){const d=await load(body.path);return body.idx===d.idx?reply({cached:true,explanation:d.explanation}):reply({error:'此段尚无预生成讲解；实时 AI 已锁定，请查看本篇讲解示例或使用本地完整版。'},403)}
      if(route==='store'){
        const d=await load(body.path),p=personal(d.id);
        for(const k of ['reading_bookmark','reading_goal','reading_discipline','repro_resources'])if(k in body)p[k]=body[k];
        if('note'in body)p.notes=upsert(p.notes||[],validNote(body.note));
        if('edit_note'in body){const edit=body.edit_note;if(!edit||Object.keys(edit).sort().join(',')!=='id,text')throw Error('批注编辑格式无效');recordId(edit.id);string(edit.text,20000,true);if(!(p.notes||[]).some(n=>n.id===edit.id))throw Error('批注不存在');p.notes=p.notes.map(n=>n.id===edit.id?{...n,text:edit.text}:n)}
        if('del_note'in body){recordId(body.del_note);p.notes=(p.notes||[]).filter(n=>n.id!==body.del_note)}
        if('entry'in body)p.entries=upsert(p.entries||[],validEntry(body.entry));
        if('del_entry'in body){recordId(body.del_entry);p.entries=(p.entries||[]).filter(n=>n.id!==body.del_entry)}
        if('highlight'in body){
          const h=snapshot(body.highlight);recordId(h.id);string(h.text,20000);
          if(!Number.isInteger(h.page)||h.page<1||!['yellow','green','blue','pink','purple'].includes(h.color)||!Array.isArray(h.rects)||!h.rects.length||h.rects.length>200)throw Error('荧光标记参数无效');
          for(const r of h.rects)if(!['x','y','w','h'].every(k=>typeof r[k]==='number'&&Number.isFinite(r[k])&&r[k]>=0&&r[k]<=1)||r.w<=0||r.h<=0||r.x+r.w>1.001||r.y+r.h>1.001)throw Error('荧光标记坐标无效');
          p.highlights=upsert(p.highlights||[],h);
        }
        if('del_highlight'in body){recordId(body.del_highlight);p.highlights=(p.highlights||[]).filter(h=>h.id!==body.del_highlight)}
        // Preset AI examples stay available; only visitor-authored records are mutable.
        localStorage.setItem('paperprism-browser-records:'+d.id,JSON.stringify(p));
        return reply({ok:true,sha:d.id,counts:{notes:(p.notes||[]).length,entries:(p.entries||[]).length},...('parse'in body?{reading_bundle:bundle(d)}:{})});
      }
      if(route==='figure-catalogue')return reply({error:'离线版请点击预设图表区域查看图文讨论；自动目录与原生表格读取需要本地完整版。'},403);
      return reply({error:'浏览器体验版已锁定实时 AI 与联网操作，请查看预生成示例。完整版请从 github.com/KevinLIN719/PaperPrism 克隆到本地运行。'},403);
    }catch(e){return reply({error:e.message},400)}
  };
})();
