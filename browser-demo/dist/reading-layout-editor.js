function openLayoutEditor(data,apply,readFailed){
  'use strict';
  const core=ReadingLayoutCore;
  const dialog=document.createElement('dialog');
  dialog.id='layout-dialog';
  dialog.setAttribute('aria-labelledby','layout-title');
  dialog.innerHTML=`
    <header><strong id="layout-title">工作区布局</strong><button data-act="close" aria-label="关闭">×</button></header>
    <section>
      <div class="layout-presets"></div>
      <div class="layout-caption"><b>自定义排列</b><span>拖动模块调整顺序，每栏首项默认打开</span></div>
      <div class="layout-board">
        <div data-zone="left"></div>
        <div class="layout-page" aria-hidden="true"><div><b>PDF</b><i></i><i></i><i></i>
          <svg viewBox="0 0 110 42" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v36h103" stroke-width="1"/><path d="m8 32 18-11 18 5 22-15 17 5 19-12"/><path stroke-dasharray="3 3" d="m8 35 20-4 16 1 22-8 17 2 19-10"/></svg>
          <i></i><i></i></div></div>
        <div data-zone="right"></div>
      </div>
      <div data-zone="hidden"></div>
      <div class="layout-actions"><b></b><button data-act="left">移至左栏</button><button data-act="right">移至右栏</button><button data-act="up">上移</button><button data-act="down">下移</button><button data-act="hidden">隐藏</button></div>
      <p class="layout-narrow">窄窗口会合并两栏，右栏在前。恢复宽屏后自动分开。</p>
      <div class="layout-options"></div>
      <div class="layout-appearance"></div>
      <div class="layout-mascot" hidden></div>
      <div class="layout-profiles">
        <select aria-label="我的布局"></select><button data-act="delete">移除</button>
        <input placeholder="布局名称" aria-label="布局名称" maxlength="32"><button data-act="save">另存为</button>
      </div>
      <div class="layout-message" role="status"></div>
    </section>
    <footer><button data-act="reset">恢复默认</button><span></span><button data-act="close">取消</button><button data-act="apply">应用布局</button></footer>`;
  document.body.append(dialog);
  const find=selector=>dialog.querySelector(selector);
  const message=find('.layout-message'),profiles=find('.layout-profiles select'),nameField=find('.layout-profiles input');
  let draft=data.current,selected,drag=null;
  let draftMascot=globalThis.StudyOneMascot?.savedId ? globalThis.StudyOneMascot.savedId() : null;
  const updateTheme=ReadingTheme.controls(find('.layout-appearance'),value=>{
    draft.appearance=value;
    markPreset();
  });
  const mascotBox=find('.layout-mascot');
  function renderMascotPicker(){
    if(!mascotBox||!globalThis.StudyOneMascot?.list)return;
    mascotBox.hidden=false;
    mascotBox.innerHTML='<b>伴读助手形象</b><div class="mascot-choices" role="group" aria-label="选择伴读助手形象"></div><small>点击即时预览右下角伴读助手，点击「应用布局」后保存。</small>';
    const row=mascotBox.querySelector('.mascot-choices');
    const items=[...globalThis.StudyOneMascot.list(),{id:'off',name:'隐藏助手',tagline:'不显示伴读',idle:''}];
    for(const item of items){
      const btn=document.createElement('button');
      btn.type='button';btn.dataset.mascot=item.id;
      btn.setAttribute('aria-pressed',String(draftMascot===item.id));
      if(item.idle){
        const img=document.createElement('img');img.src=item.idle;img.alt='';img.width=32;img.height=32;
        btn.append(img);
      }
      const label=document.createElement('span');label.textContent=item.name;
      btn.append(label);
      btn.title=item.tagline||'';
      btn.onclick=()=>{
        draftMascot=item.id;
        globalThis.StudyOneMascot.preview(item.id);
        for(const other of row.children)other.setAttribute('aria-pressed',String(other.dataset.mascot===draftMascot));
      };
      row.append(btn);
    }
  }
  renderMascotPicker();
  function selectFirst(){selected=draft.right[0]||draft.left[0]||core.hidden(draft)[0];}
  const list=side=>side==='hidden'?core.hidden(draft):draft[side];
  const group=()=>draft.left.includes(selected)?'left':draft.right.includes(selected)?'right':'hidden';
  const action=id=>find('[data-act="'+id+'"]');
  const tile=id=>find('[data-module="'+id+'"]');
  const presetBox=find('.layout-presets');
  core.presets.forEach((p,index)=>{
    const button=document.createElement('button');
    button.dataset.preset=index;
    const preview=document.createElement('span');
    preview.setAttribute('aria-hidden','true');
    for(const side of ['left','pdf','right']){
      if(side!=='pdf'&&!p[side].length)continue;
      const column=document.createElement('i');
      if(side==='pdf')column.className='sheet';
      else for(const id of p[side])column.append(document.createElement('i'));
      preview.append(column);
    }
    button.append(preview,p.name);
    presetBox.append(button);
  });
  for(const [key,label] of Object.entries(core.extras)){
    const wrap=document.createElement('label'),input=document.createElement('input');
    input.type='checkbox';input.value=key;
    input.onchange=()=>{
      draft.off=Object.keys(core.extras).filter(k=>!find('.layout-options [value="'+k+'"]').checked);
      markPreset();
    };
    wrap.append(input,label);find('.layout-options').append(wrap);
  }
  function markPreset(){
    [...presetBox.children].forEach((button,i)=>{
      const preset=core.clean({...core.presets[i],appearance:draft.appearance});
      button.setAttribute('aria-pressed',String(JSON.stringify(preset)===JSON.stringify(draft)));
    });
    profiles.value='';
    action('delete').disabled=true;
  }
  function updateActions(){
    const side=group(),items=list(side);
    find('.layout-actions b').textContent=core.names[selected];
    for(const item of dialog.querySelectorAll('[data-module]'))item.setAttribute('aria-pressed',String(item.dataset.module===selected));
    for(const key of ['hidden','left','right'])action(key).disabled=side===key;
    action('up').disabled=side==='hidden'||items[0]===selected;
    action('down').disabled=side==='hidden'||items.at(-1)===selected;
  }
  function sizePreview(){
    const board=find('.layout-board');
    for(const [index,side] of ['left','right'].entries()){
      const value=draft.width[index];
      board.style.setProperty('--preview-'+side,(draft[side].length?value/400:.73)+'fr');
      const label=find('[data-zone="'+side+'"] small');
      if(!label||!draft[side].length)continue;
      const capped=draft.left.length&&draft.right.length&&!narrowReader.matches
        ? Math.min(value,Math.round(innerWidth*(index===0 ? .26 : .30))) : value;
      label.querySelector('output').textContent=capped<value?'实际 '+capped+' px':'';
      label.title='目标宽度。双栏时根据窗口可用空间自动缩窄';
    }
  }
  function draw(){
    for(const [side,title] of [['left','左栏'],['right','右栏'],['hidden','已隐藏']]){
      const zone=find('[data-zone="'+side+'"]'),items=list(side);
      zone.replaceChildren();
      const label=document.createElement('b');
      label.textContent=title;zone.append(label);
      if(side!=='hidden'){
        const i=side==='left'?0:1;
        const range=document.createElement('input'),size=document.createElement('small');
        range.type='range';range.min=300;range.max=520;range.step=1;
        range.value=draft.width[i];range.disabled=!items.length;
        range.setAttribute('aria-label',title+'目标宽度（像素）');
        const field=document.createElement('input');
        field.type='number';field.min=range.min;field.max=range.max;field.step=1;
        field.setAttribute('aria-label',title+'宽度（像素）');
        field.value=range.value;
        function change(value){
          if(value===draft.width[i])return;
          draft.width[i]=value;range.value=value;sizePreview();markPreset();
        }
        range.oninput=()=>{field.value=range.value;change(Number(range.value));};
        field.oninput=()=>{
          if(field.validity.valid&&Number.isFinite(field.valueAsNumber))change(field.valueAsNumber);
        };
        field.onblur=()=>{
          const value=core.widthValue(field.valueAsNumber,draft.width[i]);
          field.value=value;change(value);
        };
        field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();field.blur();}};
        if(items.length)size.append(field,' px',document.createElement('output'));
        else size.textContent='关闭';
        label.append(size);zone.append(range);
      }
      for(const id of items){
        const button=document.createElement('button');
        button.dataset.module=id;
        button.textContent=core.names[id];
        button.title='拖动、使用下方按钮或按 Alt + 方向键调整';
        button.setAttribute('aria-keyshortcuts','Alt+ArrowLeft Alt+ArrowRight Alt+ArrowUp Alt+ArrowDown');
        zone.append(button);
      }
      if(!items.length){
        const hint=document.createElement('span');
        hint.textContent=side==='hidden'?'拖到这里隐藏模块':'拖入模块';
        zone.append(hint);
      }
    }
    for(const input of dialog.querySelectorAll('.layout-options input'))input.checked=!draft.off.includes(input.value);
    markPreset();updateActions();sizePreview();updateTheme(draft.appearance);
  }
  function refreshProfiles(value=''){
    profiles.replaceChildren(new Option('我的布局',''));
    for(const entry of data.saved)profiles.add(new Option(entry.name,entry.name));
    profiles.value=value;
    action('delete').disabled=!value;
  }
  function choose(layout){
    draft=core.clean(layout);selectFirst();draw();
  }
  profiles.onchange=()=>{
    const entry=data.saved.find(e=>e.name===profiles.value);
    if(entry){choose(entry.layout);refreshProfiles(entry.name);}
    else action('delete').disabled=true;
  };
  function move(side,before){
    draft=core.move(draft,selected,side,before);
    draw();tile(selected).focus({preventScroll:true});
    tile(selected).scrollIntoView({block:'nearest'});
  }
  dialog.onclick=event=>{
    const b=event.target.closest('button');
    if(!b||drag)return;
    if(b.dataset.module){selected=b.dataset.module;updateActions();return;}
    if(b.dataset.preset!==undefined){choose({...core.presets[b.dataset.preset],appearance:draft.appearance});return;}
    const act=b.dataset.act,side=group(),items=list(side),index=items.indexOf(selected);
    if(['left','right','hidden'].includes(act))move(act);
    if(act==='up')move(side,items[index-1]);
    if(act==='down')move(side,items[index+2]);
    if(act==='reset'){
      choose(core.presets[0]);
      if(globalThis.StudyOneMascot?.preview){
        draftMascot='owl';globalThis.StudyOneMascot.preview('owl');renderMascotPicker();
      }
    }
    if(act==='close')dialog.close();
    if(act==='save'){
      const name=nameField.value.trim();
      if(!name||data.saved.some(e=>e.name===name)){
        message.textContent=name?'同名布局已存在，请换一个名称。':'请先填写布局名称。';
        nameField.focus();return;
      }
      data.saved.push({name,layout:core.clean(draft)});
      refreshProfiles(name);nameField.value='';
      message.textContent='点击「应用布局」后将保留新方案。';
    }
    if(act==='delete'){
      data.saved=data.saved.filter(e=>e.name!==profiles.value);
      refreshProfiles();message.textContent='点击「应用布局」后移除方案，取消可放弃更改。';
    }
    if(act==='apply'){
      try{
        apply({...data,current:draft});
        if(draftMascot!==null&&globalThis.StudyOneMascot?.set)globalThis.StudyOneMascot.set(draftMascot);
        dialog.close();
      }
      catch{message.textContent='布局未能保存，请检查浏览器本地存储。';}
    }
  };
  function clearDrop(){
    for(const el of dialog.querySelectorAll('.drop-target,.drop-before'))el.classList.remove('drop-target','drop-before');
  }
  dialog.onpointerdown=e=>{
    const item=e.target.closest('[data-module]');
    if(!item||drag||e.button!==0||!e.isPrimary)return;
    drag={item,x:e.clientX,y:e.clientY,id:e.pointerId};
    item.setPointerCapture(e.pointerId);
  };
  function updateDrop(x,y){
    clearDrop();
    const zone=document.elementFromPoint(x,y)?.closest('[data-zone]');
    drag.target=zone?.dataset.zone;
    drag.before=null;
    if(!zone)return;
    zone.classList.add('drop-target');
    if(drag.target==='hidden')return;
    for(const item of zone.querySelectorAll('[data-module]')){
      if(item===drag.item)continue;
      const rect=item.getBoundingClientRect();
      if(y<rect.top+rect.height/2){
        drag.before=item.dataset.module;item.classList.add('drop-before');break;
      }
    }
  }
  function scrollDrag(){
    if(!drag?.ghost||!dialog.open)return;
    const container=find('section'),rect=container.getBoundingClientRect();
    const delta=drag.cy<rect.top+34?-8:drag.cy>rect.bottom-34?8:0;
    if(delta){
      container.scrollTop+=delta;
      updateDrop(drag.cx,drag.cy);
    }
    drag.frame=requestAnimationFrame(scrollDrag);
  }
  dialog.onpointermove=e=>{
    if(!drag||e.pointerId!==drag.id)return;
    if(!drag.ghost){
      if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)return;
      selected=drag.item.dataset.module;updateActions();
      drag.ghost=document.createElement('div');drag.ghost.className='layout-ghost';
      drag.ghost.textContent=core.names[selected];dialog.append(drag.ghost);
      drag.item.classList.add('moving');
      drag.frame=requestAnimationFrame(scrollDrag);
    }
    drag.ghost.style.left=e.clientX+10+'px';
    drag.ghost.style.top=e.clientY+8+'px';
    drag.cx=e.clientX;drag.cy=e.clientY;
    updateDrop(drag.cx,drag.cy);
  };
  function endDrag(e){
    if(!drag||e.pointerId!==drag.id)return;
    if(drag.ghost&&e.type==='pointerup')updateDrop(e.clientX,e.clientY);
    cancelAnimationFrame(drag.frame);
    const {item,target,before,ghost}=drag;
    drag=null;clearDrop();ghost?.remove();item.classList.remove('moving');
    if(ghost&&target&&e.type==='pointerup')move(target,before);
  }
  dialog.onpointerup=dialog.onpointercancel=dialog.onlostpointercapture=endDrag;
  dialog.onkeydown=e=>{
    e.stopPropagation();
    if(e.target.dataset.module&&e.altKey&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)){
      e.preventDefault();
      selected=e.target.dataset.module;updateActions();
      action(e.key.slice(5).toLowerCase()).click();
    }
    if(e.key==='Enter'&&e.target===nameField){e.preventDefault();action('save').click();}
  };
  window.addEventListener('resize',sizePreview);
  dialog.onclose=()=>{
    ReadingTheme.endPreview();
    globalThis.StudyOneMascot?.endPreview?.();
    window.removeEventListener('resize',sizePreview);
    dialog.remove();
  };
  selectFirst();draw();refreshProfiles();
  message.textContent=readFailed?'无法读取原布局，已载入标准阅读。':'仅保存在此浏览器。隐藏模块不会删除阅读记录。';
  dialog.showModal();
}
