/* Layout data contains only module identifiers and UI preferences. */
(function(global){
  'use strict';
  const names={sum:'概览',route:'路线',para:'本段',figure:'图表',ask:'讨论',notes:'笔记'};
  const extras={terms:'术语表',zhihu:'知乎拓展',kanshan:'伴读助手',box:'框选按钮',rerun:'重算按钮',translate:'即时翻译'};
  const ids=Object.keys(names);
  const presets=[
    {name:'标准阅读',left:[],right:ids,off:[],width:[330,460]},
    {name:'文献速览',left:[],right:['sum','route','notes'],off:['box','rerun','kanshan'],width:[330,380]},
    {name:'精读批注',left:['notes','route'],right:['para','ask','figure','sum'],off:['rerun'],width:[330,400]},
    {name:'实验复现',left:['route','sum'],right:['figure','notes','ask','para'],off:['zhihu','kanshan'],width:[340,420]}
  ];
  const key='paperprism.reader.layout.v1';
  const themes={white:['经典白','#ffffff'],gray:['柔和灰','#f2f3f5'],warm:['暖白纸','#f5f0e6'],
    sage:['豆沙绿','#e3ede5'],dark:['深色黑','#191a1c'],system:['跟随系统'],custom:['自定义']};
  function appearance(value){
    const color=(v,fallback)=>typeof v==='string'&&/^#[0-9a-f]{6}$/i.test(v)?v:fallback;
    return {
      theme:typeof value?.theme==='string'&&Object.hasOwn(themes,value.theme)?value.theme:'gray',
      custom:color(value?.custom,'#ede7dd'),accent:color(value?.accent,''),
      tint:value?.tint===true
    };
  }
  function widthValue(value,fallback){
    return Number.isFinite(value)?Math.min(520,Math.max(300,Math.round(value))):fallback;
  }
  function clean(input){
    const valid=Array.isArray(input?.left)&&Array.isArray(input?.right);
    const source=valid?input:presets[0];
    const used=new Set();
    function collect(group){
      return source[group].filter(id=>{
        if(!ids.includes(id)||used.has(id))return false;
        used.add(id);return true;
      });
    }
    const left=collect('left'),right=collect('right');
    if(!used.size && (source.left.length || source.right.length))return clean(presets[0]);
    const width=presets[0].width.map((fallback,i)=>{
      const w=source.width?.[i];
      return widthValue(w,fallback);
    });
    return {left,right,width,appearance:appearance(source.appearance),
      off:Object.keys(extras).filter(k=>Array.isArray(source.off)&&source.off.includes(k))};
  }
  function hidden(layout){
    return ids.filter(id=>!layout.left.includes(id)&&!layout.right.includes(id));
  }
  function move(layout,id,to,before=null){
    const next=clean(layout);
    if(!ids.includes(id)||!['left','right','hidden'].includes(to)||before===id)return next;
    for(const group of ['left','right'])next[group]=next[group].filter(x=>x!==id);
    if(to!=='hidden'){
      const list=next[to],index=list.indexOf(before);
      list.splice(index<0?list.length:index,0,id);
    }
    return next;
  }
  function groups(layout,narrow,temporary){
    let left=[...layout.left],right=[...layout.right];
    if(narrow){right=right.concat(left);left=[];}
    const primary=left.length&&!right.length?'left':'right';
    if(hidden(layout).includes(temporary))(primary==='left'?left:right).push(temporary);
    return {left,right,primary,dual:!!(left.length&&right.length)};
  }
  // A folded view can change tabs on either side. Keep the other side intact.
  function expand(layout,temporary,previous={},selected){
    const columns=groups(layout,false,temporary);
    const result={};
    for(const side of ['left','right']){
      const list=columns[side];
      result[side]=[selected,previous?.[side],list[0]].find(id=>list.includes(id));
    }
    return result;
  }
  function decode(raw){
    const data=JSON.parse(raw||'{}');
    const saved=[];
    for(const entry of Array.isArray(data?.saved)?data.saved:[]){
      if(typeof entry?.name!=='string')continue;
      const name=entry.name.trim().slice(0,32);
      if(name && !saved.some(e=>e.name===name))saved.push({name,layout:clean(entry.layout)});
    }
    return {current:clean(data?.current),saved};
  }
  const api={key,names,extras,presets,clean,hidden,move,groups,expand,decode,themes,appearance,widthValue};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else global.ReadingLayoutCore=api;
})(globalThis);
