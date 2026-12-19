/* Local KaTeX only. Model text never becomes HTML or executable TeX. */
(function(global){
  'use strict';
  function readingTexSource(tex){
    const value=String(tex||'').trim();
    // Unwrap just one standalone formula, never adjacent expressions.
    for(const [open,close] of [['$$','$$'],['\\[','\\]'],['\\(','\\)'],['$','$']]){
      if(!value.startsWith(open)||!value.endsWith(close))continue;
      const inner=value.slice(open.length,-close.length);
      if(inner.trim() && !inner.includes(open) && !inner.includes(close))return inner.trim();
      break;
    }
    return value;
  }
  global.readingTexSource=readingTexSource;
  function renderReadingMath(element,tex,display=true){
    const value=readingTexSource(tex);
    element.replaceChildren();
    element.style.overflowX='auto';
    element.setAttribute('aria-label',value||'公式为空');
    const fallback=message=>{
      const code=document.createElement(display?'pre':'code');code.textContent=value||'未能可靠转写';
      code.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere';element.replaceChildren(code);
      element.dataset.mathError=message;return false;
    };
    if(!value)return fallback('empty');
    if(value.length>8000 || /\\(?:input|include|write\d*|read|openout|openin|catcode|def|gdef|edef|newcommand|renewcommand|usepackage|documentclass|href|url|html\w*|special|csname)\b|\x00/i.test(value))return fallback('unsupported');
    if(!global.katex)return fallback('renderer-unavailable');
    try{
      global.katex.render(value,element,{displayMode:display,throwOnError:true,trust:false,strict:'error',maxExpand:100,maxSize:20,output:'htmlAndMathml'});
      delete element.dataset.mathError;return true;
    }catch{return fallback('invalid');}
  }
  function renderInlineMath(root){
    // Explicit delimiters only; monetary amounts and ordinary prose stay untouched.
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    const nodes=[];let node;
    while((node=walker.nextNode())){
      if(node.parentElement.closest('pre,code,textarea,script,style,.katex,[data-reading-math]'))continue;
      if(/\\\([\s\S]+?\\\)|\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|(?<![\\$])\$(?![\d\s$])[^$\n]+?\$(?!\d)/.test(node.nodeValue))nodes.push(node);
    }
    for(const textNode of nodes){
      const text=textNode.nodeValue,pattern=/\\\(([\s\S]+?)\\\)|\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|(?<![\\$])\$(?![\d\s$])([^$\n]+?)(?<!\s)\$(?!\d)/g;
      const fragment=document.createDocumentFragment();let start=0,match;
      while((match=pattern.exec(text))){
        fragment.appendChild(document.createTextNode(text.slice(start,match.index)));
        const inline=match[1]!==undefined||match[4]!==undefined;
        const math=document.createElement(inline?'span':'div');math.dataset.readingMath='true';
        renderReadingMath(math,match[1]??match[2]??match[3]??match[4],!inline);fragment.appendChild(math);start=pattern.lastIndex;
      }
      fragment.appendChild(document.createTextNode(text.slice(start)));textNode.replaceWith(fragment);
    }
  }
  global.renderReadingMath=renderReadingMath;global.renderInlineMath=renderInlineMath;
})(globalThis);
