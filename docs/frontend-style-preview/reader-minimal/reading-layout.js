/* Move the original panes, including their listeners and unsaved inputs. */
globalThis.readerLayout=(()=>{
  'use strict';
  const core=ReadingLayoutCore, body=document.body;
  const panel=$('#panel'), tabs=$('#tabs'), more=$('#layout-more');
  const buttons=new Map([...tabs.querySelectorAll('[data-tab]')].map(b=>[b.dataset.tab,b]));
  const secondary=document.createElement('div');
  secondary.id='layout-secondary';
  secondary.innerHTML='<div id="layout-secondary-tabs"></div>';
  panel.append(secondary);
  const storageKey=globalThis.StudyOneWorkspace ? globalThis.StudyOneWorkspace.storageKey('layout','v1') : core.key;
  let data,readFailed=false;
  try{data=core.decode(localStorage.getItem(storageKey) ?? (storageKey!==core.key ? localStorage.getItem(core.key) : null));}
  catch{data=core.decode(null);readFailed=true;}
  let temporary=null,active={},groups,wide;
  ReadingTheme.apply(data.current.appearance);
  const visible=id=>data.current.left.includes(id)||data.current.right.includes(id)||temporary===id;
  function paint(refresh){
    for(const [id,button] of buttons){
      const selected=active.left===id||active.right===id;
      button.classList.toggle('on',selected);
      button.setAttribute('aria-pressed',String(selected));
      document.getElementById(PANE_OF[id]).classList.toggle('on',selected);
      if(selected && (!refresh||refresh===id)){
        if(id==='notes')renderNotebook();
        if(id==='ask')updateAskScope();
      }
    }
  }
  function mount(preferred={}){
    const layout=data.current;
    groups=core.groups(layout,narrowReader.matches,temporary);
    const leftOnly=groups.primary==='left';
    body.classList.toggle('workspace-left',leftOnly);
    body.classList.toggle('workspace-dual',groups.dual);
    body.classList.toggle('workspace-empty',!groups[groups.primary].length);
    for(const key of Object.keys(core.extras))body.classList.toggle('layout-no-'+key,layout.off.includes(key));
    if(layout.off.includes('box')&&$('#figure-toggle').getAttribute('aria-pressed')==='true')setFigureMode(false);
    body.style.setProperty('--rail-left',layout.width[0]+'px');
    body.style.setProperty('--rail-right',layout.width[1]+'px');
    active={};
    for(const side of ['left','right']){
      const useSecondary=groups.dual&&side==='left';
      const list=groups[side];
      active[side]=list.includes(preferred[side])?preferred[side]:list[0];
      for(const id of list){
        const button=buttons.get(id);
        button.hidden=false;
        (useSecondary?secondary.firstChild:tabs).append(button);
        const pane=document.getElementById(PANE_OF[id]);
        const target=useSecondary?secondary:panel;
        const anchor=useSecondary?null:(panel.querySelector('#s1-translate-dock, #kanshan-dock, #layout-secondary')||secondary);
        if(pane.parentNode!==target)target.insertBefore(pane,anchor);
      }
    }
    const trDock=panel.querySelector('#s1-translate-dock');
    const kDock=panel.querySelector('#kanshan-dock');
    if(trDock&&trDock.parentNode===panel)panel.insertBefore(trDock,secondary);
    if(kDock&&kDock.parentNode===panel)panel.insertBefore(kDock,secondary);
    for(const [id,button] of buttons)button.hidden=!visible(id);
    const hidden=core.hidden(layout);
    more.hidden=!hidden.length;
    more.replaceChildren(new Option(temporary?'收起临时模块':'更多模块',''));
    for(const id of hidden)more.add(new Option(core.names[id],id));
    more.value=temporary||'';
    paint();
    positionSidebarToggle();
    scheduleBookmarkPageUpdate();
  }
  function show(id){
    if(!buttons.has(id))return;
    if(!visible(id)){
      temporary=id;
      mount(active);
      if(panel.hidden)setSidebarCollapsed(false);
    }
    const side=groups.left.includes(id)?'left':'right';
    active[side]=id;
    if(narrowReader.matches)wide=core.expand(data.current,temporary,wide,id);
    paint(id);
  }
  more.onchange=()=>{
    if(more.value)show(more.value);
    else{temporary=null;mount(active);}
  };
  function resetTabs(){
    temporary=null;wide=null;mount();
  }
  narrowReader.addEventListener('change',()=>{
    if(narrowReader.matches){
      wide=active;
      mount({right:active.right||active.left});
    }else{
      mount(core.expand(data.current,temporary,wide,active.right));
    }
  });
  function restore(snapshot){
    temporary=core.hidden(data.current).includes(snapshot.temporary)?snapshot.temporary:null;
    const expanded=core.expand(data.current,temporary,snapshot.wide||snapshot,snapshot.right);
    if(narrowReader.matches){
      wide=expanded;
      mount({right:snapshot.right||snapshot.left});
    }else mount(expanded);
  }
  function apply(next){
    const normalized=core.decode(JSON.stringify(next));
    const restoreCenter=preserveReaderCenter();
    localStorage.setItem(storageKey,JSON.stringify(normalized));
    data=normalized;
    ReadingTheme.apply(data.current.appearance);
    readFailed=false;
    resetTabs();
    if(!narrowReader.matches&&panel.hidden)setSidebarCollapsed(false);
    restoreCenter();
  }
  $('#layout-open').onclick=()=>openLayoutEditor(core.decode(JSON.stringify(data)),apply,readFailed);
  mount();
  return {show,visible,resetTabs,restore,snapshot:()=>({...active,temporary,wide:narrowReader.matches?wide:null}),
    zhihuEnabled:()=>!data.current.off.includes('zhihu')};
})();
