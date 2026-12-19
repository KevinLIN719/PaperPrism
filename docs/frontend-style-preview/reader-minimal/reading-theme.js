/* Preview changes only the reader's display. The layout owner persists on Apply. */
globalThis.ReadingTheme=(()=>{
  const core=ReadingLayoutCore,root=document.documentElement;
  const system=matchMedia('(prefers-color-scheme: dark)');
  let current=core.appearance(),preview=null;
  function luminance(hex){
    const [r,g,b]=hex.slice(1).match(/../g).map(h=>{
      const v=parseInt(h,16)/255;
      return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;
    });
    return .2126*r+.7152*g+.0722*b;
  }
  function contrast(a,b){
    const x=luminance(a)+.05,y=luminance(b)+.05;
    return Math.max(x,y)/Math.min(x,y);
  }
  function mix(a,b,step){
    const rgb=color=>color.slice(1).match(/../g).map(h=>parseInt(h,16));
    const end=rgb(b);
    return '#'+rgb(a).map((v,i)=>Math.round(v+(end[i]-v)*step).toString(16).padStart(2,'0')).join('');
  }
  function readable(color,base,fallback){
    for(let i=0;i<=20;i++){
      const result=mix(color,fallback,i/20);
      if(contrast(result,base)>=4.5)return result;
    }
    return fallback;
  }
  function palette(value){
    const mode=value.theme==='system'?(system.matches?'dark':'white'):value.theme;
    const paper=core.themes[mode][1]||value.custom;
    const dark=luminance(paper)<.179;
    const edge=dark?'#ffffff':'#000000';
    const ink=readable(dark?'#efefef':'#171717',paper,edge);
    const accent=readable(value.accent||ink,paper,edge);
    // Near mid-gray, even a small change in the background can erase contrast.
    function surface(amount){
      const result=mix(paper,ink,amount);
      return contrast(ink,result)>=4.5?result:paper;
    }
    const soft=surface(.07);
    return {mode,dark,colors:{paper,ink,accent,'on-accent':paper,
      bg:mix(paper,'#000000',dark ? .29 : .06),line:mix(paper,ink,.23),
      muted:readable(mix(paper,ink,.68),soft,edge),
      'button-ink':ink,'button-soft':soft,
      'button-hover':surface(.14),'button-primary':accent}};
  }
  function render(){
    const value=preview||current;
    const {mode,dark,colors}=palette(value);
    const styled=mode!=='white'||!!value.accent;
    for(const [key,color] of Object.entries(colors)){
      if(styled)root.style.setProperty('--'+key,color);
      else root.style.removeProperty('--'+key);
    }
    root.toggleAttribute('data-reader-theme',styled);
    root.toggleAttribute('data-reader-dark',dark);
    root.toggleAttribute('data-reader-tint',value.tint&&mode!=='white');
  }
  system.addEventListener('change',render);
  function controls(container,change){
    container.innerHTML=`
      <b>外观与主题</b>
      <div class="theme-choices" role="group" aria-label="阅读主题"></div>
      <div class="theme-settings">
        <label hidden>底色 <input type="color" data-color="custom"></label>
        <label>强调色 <input type="color" data-color="accent"></label>
        <button type="button" class="theme-auto">自动</button>
        <label><input type="checkbox"> PDF 纸张跟随主题</label>
      </div>
      <small>默认保留 PDF 原色。跟随主题会改变图表观感，深色模式会反转明暗。</small>`;
    const custom=container.querySelector('[data-color=custom]');
    const accent=container.querySelector('[data-color=accent]');
    const auto=container.querySelector('.theme-auto');
    const tint=container.querySelector('input[type=checkbox]');
    const choices=container.querySelector('.theme-choices');
    function update(value){
      preview=core.appearance(value);
      custom.parentElement.hidden=preview.theme!=='custom';
      custom.value=preview.custom;
      accent.value=preview.accent||palette(preview).colors.ink;
      auto.setAttribute('aria-pressed',String(!preview.accent));
      tint.checked=preview.tint;
      for(const button of choices.children){
        button.setAttribute('aria-pressed',String(button.dataset.theme===preview.theme));
        if(button.dataset.theme==='custom')button.style.setProperty('--swatch',preview.custom);
      }
      render();
    }
    function set(patch){update({...preview,...patch});change(preview);}
    for(const [theme,[title,color]] of Object.entries(core.themes)){
      const button=document.createElement('button');
      button.type='button';button.dataset.theme=theme;button.textContent=title;
      if(color)button.style.setProperty('--swatch',color);
      button.onclick=()=>set({theme});
      choices.append(button);
    }
    custom.oninput=()=>set({custom:custom.value});
    accent.oninput=()=>set({accent:accent.value});
    auto.onclick=()=>set({accent:''});
    tint.onchange=()=>set({tint:tint.checked});
    return update;
  }
  return {controls,palette,contrast,apply(value){current=core.appearance(value);render();},
    endPreview(){preview=null;render();}};
})();
