/* Draw the original PDF crop locally. A preview is never treated as parsed cells. */
function tableCropPlan(bounds,rotation,width,height){
  if(!Array.isArray(bounds)||bounds.length!==4||!bounds.every(v=>Number.isFinite(v)&&v>=0&&v<=1)
      ||!Number.isFinite(width)||!Number.isFinite(height)||width<=0||height<=0)return null;
  const [l,t,r,b]=bounds;
  if(r<=l||b<=t)return null;
  const x=l*width,y=t*height,w=(r-l)*width,h=(b-t)*height;
  const sideways=rotation===90||rotation===270;
  const cw=sideways?h:w,ch=sideways?w:h;
  const scale=Math.min(4,2400/cw,2300/ch,Math.sqrt(3200000/(w*h)));
  if(!Number.isFinite(scale)||scale<=0||cw*scale<2||ch*scale<2)return null;
  const transforms={
    0:[1,0,0,1,-x,-y],90:[0,-1,1,0,-y,x+w],
    180:[-1,0,0,-1,x+w,y+h],270:[0,1,-1,0,y+h,-x]
  };
  if(![0,90,180,270].includes(rotation))return null;
  const transform=transforms[rotation].map((n,i)=>i<4?n:n*scale);
  return {width:Math.ceil(cw*scale),height:Math.ceil(ch*scale),scale,transform};
}
function tableGuideBands(targets){
  if(!Array.isArray(targets)||!targets.length||targets.some((t,i)=>!t?.label||
      !Number.isFinite(t.position)||t.position<=0||t.position>=1||
      (i>0&&targets[i-1].position>=t.position)))return null;
  return targets.map(({position},i)=>{
    const before=position-(targets[i-1]?.position??0);
    const after=(targets[i+1]?.position??1)-position;
    return Math.min(.065,before*.86,after*.86);
  });
}
function tableGuideControls(area,targets){
  const bands=tableGuideBands(targets);
  if(!bands)return null;
  const controls=document.createElement('section'),select=document.createElement('select');
  controls.className='table-guides';
  select.setAttribute('aria-label','定位原表行');
  select.add(new Option('定位原表行', ''));
  targets.forEach((t,i)=>select.add(new Option(t.label,String(i))));
  const previous=document.createElement('button'),next=document.createElement('button');
  previous.textContent='上一行';next.textContent='下一行';
  function update(){
    const index=select.selectedIndex-1;
    previous.disabled=index<=0;
    next.disabled=index===targets.length-1;
    const guide=area.querySelector('.table-guide');
    if(!guide)return;
    guide.hidden=index<0;
    if(index<0)return;
    guide.style.top=targets[index].position*100+'%';
    guide.style.height=bands[index]*100+'%';
    area.scrollTop=guide.offsetTop-area.clientHeight/2;
  }
  select.onchange=update;
  previous.onclick=()=>{select.selectedIndex--;update();};
  next.onclick=()=>{select.selectedIndex++;update();};
  controls.append(select,previous,next);
  controls.hidden=true;
  return {controls,update};
}
function addTableOriginal(parent,segment,sourceButton,dialog,isCurrent,expand){
  const doc=state.doc;
  const bounds=segment.original_bounds||segment.bounds;
  if(!doc||!bounds)return;
  const details=document.createElement('details'),summary=document.createElement('summary');
  details.className='table-original';
  summary.textContent='第 '+segment.page+' 页 · 对照原表（候选范围）';
  const area=document.createElement('div'),hint=document.createElement('span');
  const zoom=document.createElement('button');
  zoom.textContent='放大';zoom.hidden=true;
  const guides=tableGuideControls(area,segment.preview_targets);
  zoom.onclick=()=>{
    zoom.textContent=area.classList.toggle('enlarged')?'适应窗口':'放大';
    guides?.update();
  };
  details.append(summary,sourceButton('定位原表',{page:segment.page,bounds}),zoom,hint,area);
  if(guides)area.before(guides.controls);
  parent.append(details);
  let revision=0,task;
  function discard(){
    revision++;
    task?.cancel();task=null;
    area.replaceChildren();zoom.hidden=true;
    if(guides)guides.controls.hidden=true;
  }
  dialog.addEventListener('close',discard,{once:true});
  details.ontoggle=async()=>{
    discard();
    if(!details.open)return;
    const token=revision;
    const valid=()=>token===revision&&details.open&&dialog.open&&isCurrent()&&state.doc===doc;
    hint.textContent='正在读取原页…';
    try{
      const page=await doc.getPage(segment.page);
      if(!valid())return;
      const base=page.getViewport({scale:1});
      const plan=tableCropPlan(bounds,segment.rotation||0,base.width,base.height);
      if(!plan)throw new Error('Invalid crop');
      const canvas=document.createElement('canvas');
      canvas.width=plan.width;canvas.height=plan.height;
      canvas.setAttribute('aria-label','第 '+segment.page+' 页原表候选截图');
      task=page.render({canvasContext:canvas.getContext('2d'),viewport:page.getViewport({scale:plan.scale}),transform:plan.transform});
      await task.promise;
      if(!valid())return;
      task=null;
      const frame=document.createElement('div');
      frame.className='table-crop';
      frame.append(canvas);
      area.replaceChildren(frame);
      hint.textContent='请核对表头、单位及边缘。';zoom.hidden=false;
      if(guides){
        const guide=document.createElement('div');
        guide.className='table-guide';guide.setAttribute('aria-hidden','true');
        frame.append(guide);guides.controls.hidden=false;guides.update();
        hint.textContent='按原表位置辅助对照，公式请以原页为准。';
      }
    }catch{
      if(valid())hint.textContent='预览不可用，请定位到原页核对。';
    }
  };
  details.open=expand;
}
if(typeof module!=='undefined'&&module.exports)module.exports={tableCropPlan,tableGuideBands};
