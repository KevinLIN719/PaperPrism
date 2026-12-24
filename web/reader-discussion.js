/* Minimal document-local conversation UI. */
(() => {
  const pane = document.querySelector('#askbox');
  if (!pane) return;
  const bar = document.createElement('div');
  bar.className = 'discussion-tools';
  bar.innerHTML = '<button type="button" data-history>会话 ▾</button><button type="button" data-new>新讨论</button><div data-list hidden></div>';
  pane.querySelector('.body').prepend(bar);
  const history = document.querySelector('#askhist');
  const input = document.querySelector('#askq');
  const send = document.querySelector('#askgo');
  send.textContent = '发送';
  const stop = document.createElement('button'); stop.textContent = '停止'; stop.hidden = true;
  send.after(stop);
  const status = document.querySelector('#askhint');
  let attachments = [];
  const previews = document.createElement('div'); previews.id = 'discussion-attachments'; input.before(previews);
  const upload = document.createElement('input'); upload.type = 'file'; upload.accept = 'image/png,image/jpeg,image/webp'; upload.hidden = true;
  const addImage = document.createElement('button'); addImage.textContent = '图片'; addImage.type = 'button'; send.before(addImage, upload);
  addImage.onclick = () => upload.click();
  function showImages(parent, images, removable = false) {
    for (const [index, image] of images.entries()) {
      const box = document.createElement('figure');
      const img = document.createElement('img'); img.src = image.url; img.alt = image.label || '讨论图片'; box.append(img);
      if (image.page && image.bounds) { img.title='点击返回原图'; img.onclick=()=>locateFigureRecord(image); }
      if (removable) text('button', '移除', box).onclick = () => { attachments.splice(index, 1); renderAttachments(); };
      parent.append(box);
    }
  }
  function renderAttachments() { previews.replaceChildren(); showImages(previews, attachments, true); }
  async function attachFile(file) {
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 1_400_000) throw new Error('请选择小于 1.4 MB 的 PNG/JPEG/WebP 静态图片');
    if (attachments.length >= 2) throw new Error('每条消息最多两张图片');
    const expected = state.path;
    const url = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = reject; reader.readAsDataURL(file); });
    if (expected !== state.path) return;
    if (attachments.length >= 2) throw new Error('每条消息最多两张图片');
    attachments.push({url, label:file.name || '粘贴图片'}); renderAttachments();
  }
  upload.onchange = async () => { try { if (upload.files[0]) await attachFile(upload.files[0]); } catch(e) { status.textContent=e.message; } finally { upload.value=''; } };
  input.addEventListener('paste', async e => {
    const files = [...(e.clipboardData?.files || [])]; if (!files.length) return;
    e.preventDefault(); try { for (const file of files) await attachFile(file); } catch(error) { status.textContent=error.message; }
  });
  let path = '', sid = null, items = [], busy = false, generation = 0, loadVersion = 0, runningPath = '', runningSid = null;
  const api = async data => {
    const response = await fetch('/api/discussion', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({path: state.path, ...data})});
    if (!response.ok) throw new Error((await response.json()).error || '请求失败');
    return response;
  };
  const text = (tag, value, parent) => { const el = document.createElement(tag); el.textContent = value; parent.append(el); return el; };
  function message(parent, role, content) {
    const block = document.createElement('section'); block.className = 'discussion-bubble discussion-' + role;
    text('small', role === 'user' ? '你' : 'AI', block);
    const body = text('div', content, block); body.className = 'discussion-content';
    parent.append(block); return body;
  }
  function render() {
    history.replaceChildren();
    const session = items.find(x => x.id === sid);
    bar.querySelector('[data-history]').textContent = (session?.title || '新讨论') + ' ▾';
    for (const record of session?.messages || []) {
      const card = document.createElement('article'); card.className = 'discussion-message';
      card.dataset.askId = record.id;
      const user = message(card, 'user', record.q); showImages(user, record.images || []);
      const answer = message(card, 'assistant', '');
      renderAskAnswer(answer, record);
      const review = text('button', record.uses_image ? '核对原文文字' : '核对原文', answer);
      const reviewPath = state.path;
      review.onclick = async () => {
        review.disabled = true;
        try {
          const response = await fetch('/api/ask-check', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({path: reviewPath, ask_id: record.id})});
          const result = await response.json(); if (!response.ok) throw new Error(result.error);
          if (reviewPath !== state.path) return;
          text('p', (result.review.items || []).map(i => `${i.status}：${i.claim}`).join('\n'), answer);
          review.textContent = '已完成核对';
        } catch (e) { status.textContent = e.message; review.disabled = false; }
      };
      history.append(card);
    }
    const list = bar.querySelector('[data-list]'); list.replaceChildren();
    for (const session of items.filter(x => !x.deleted)) {
      const row = document.createElement('div');
      const choose = text('button', session.title, row); choose.disabled = busy;
      choose.onclick = () => { if (busy) return; sid = session.id; remember(); list.hidden = true; render(); };
      for (const [label, action] of [['改名', 'rename'], ['删除', 'delete']]) {
        const button = text('button', label, row); button.disabled = busy;
        button.onclick = async () => {
          const title = action === 'rename' ? prompt('讨论名称', session.title) : null;
          if (action === 'rename' && title === null) return;
          if (action === 'delete' && !confirm('删除这个讨论？')) return;
          try { await api({action, session_id: session.id, title}); if (action === 'delete' && sid === session.id) sid = null; await load(); }
          catch(e) { status.textContent = e.message; }
        };
      }
      list.append(row);
    }
  }
  function remember() { try { localStorage.setItem('discussion:' + location.pathname + ':' + state.path, sid || ''); } catch (_) {} }
  async function load(openId = null) {
    const expected = state.path;
    const requestVersion = ++loadVersion;
    try {
      const data = await (await api({action: 'list'})).json();
      if (expected !== state.path || requestVersion !== loadVersion) return;
      items = data.sessions.filter(x => !x.deleted);
      const target = openId && items.find(s => s.messages.some(r => r.id === openId));
      if (target && !busy) { sid = target.id; remember(); }
      if (sid && !items.some(x => x.id === sid)) sid = null;
      state.asks = items.flatMap(s => s.messages.map(r => ({...r, discussion_id:s.id, discussion_title:s.title})));
      if (!busy) {
        render();
        if (openId) [...history.querySelectorAll('.discussion-message')].find(el => el.dataset.askId === openId)?.scrollIntoView({block:'nearest'});
      }
    } catch (e) { status.textContent = e.message; }
  }
  bar.querySelector('[data-history]').onclick = () => { const el = bar.querySelector('[data-list]'); el.hidden = !el.hidden; };
  bar.querySelector('[data-new]').onclick = () => { if (busy) return; sid = null; remember(); render(); input.focus(); };
  stop.onclick = async () => { if (sid) { try { await api({action: 'stop', path: runningPath, session_id: runningSid}); status.textContent = '正在停止…'; } catch(e) { status.textContent = e.message; } } };
  async function submit() {
    const question = input.value.trim() || (attachments.length ? '请解读这张图，说明图中信息、结论与不确定性。' : ''); if (!question || busy) return;
    try { if (!sid) sid = crypto.randomUUID().replaceAll('-', ''); }
    catch (_) { status.textContent = '无法创建讨论，请使用本机地址 localhost 打开'; return; }
    remember();
    runningPath = state.path; runningSid = sid;
    const submittedImages = attachments; const submittedDraft = input.value;
    input.value = ''; input.dispatchEvent(new Event('input', {bubbles:true}));
    attachments = []; renderAttachments();
    busy = true; send.disabled = true; stop.hidden = false;
    const expected = state.path, version = ++generation;
    const card = document.createElement('article'); card.className = 'discussion-message';
    const user = message(card, 'user', question); showImages(user, submittedImages); const output = message(card, 'assistant', ''); history.append(card);
    status.textContent = '等待模型名额';
    let streamReader;
    try {
      const response = await api({action: 'send', session_id: sid, question, images: submittedImages, idx: state.sel >= 0 ? state.sel : null});
      const reader = response.body.getReader(), decoder = new TextDecoder(); streamReader = reader; let buffer = '', doneRecord = false;
      while (true) {
        const chunk = await reader.read(); buffer += decoder.decode(chunk.value || new Uint8Array(), {stream: !chunk.done});
        let newline;
        while ((newline = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, newline); buffer = buffer.slice(newline + 1); if (!line.trim()) continue;
          const event = JSON.parse(line);
          if (expected !== state.path || version !== generation) continue;
          if (event.session_id) { sid = event.session_id; remember(); }
          if (event.status) status.textContent = event.status;
          if (event.delta) { output.textContent += event.delta; status.textContent = '正在回答 · 未核对原文'; }
          if (event.error) throw new Error(event.error);
          if (event.record) { doneRecord = true; status.textContent = '回答完成 · 可按需核对原文'; }
        }
        if (chunk.done) break;
      }
      if (!doneRecord && expected === state.path) throw new Error('连接中断，请重新打开会话确认保存状态');
      if (expected === state.path) { busy = false; await load(); }
    } catch(e) {
      if (expected === state.path) status.textContent = e.message;
      if (expected === state.path && !input.value && !attachments.length) { input.value = submittedDraft; input.dispatchEvent(new Event('input', {bubbles:true})); attachments = submittedImages; renderAttachments(); }
      if (streamReader) await streamReader.cancel().catch(() => {});
    }
    finally { busy = false; send.disabled = false; stop.hidden = true; runningPath = ''; runningSid = null; }
  }
  send.addEventListener('click', e => { e.stopImmediatePropagation(); submit(); }, true);
  input.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.stopImmediatePropagation(); e.preventDefault(); submit(); } }, true);
  globalThis.discussFigureRegion = async function(region, label = '图表区域') {
    if (busy) { status.textContent = '请等待当前回答完成或停止后再选择图表'; return; }
    const expected = state.path, doc = state.doc, expectedSid = sid;
    if (typeof setSidebarCollapsed === 'function') setSidebarCollapsed(false);
    showTab('ask'); status.textContent = '正在提取图表图片…';
    try {
      if (!doc || !Array.isArray(region.bounds) || region.bounds.length !== 4) throw new Error('图表范围无效');
      const page = await doc.getPage(Number(region.page));
      const base = page.getViewport({scale:1});
      const viewport = page.getViewport({scale:Math.min(2, 2048/base.width, 2048/base.height)});
      const canvas = document.createElement('canvas'); canvas.width=Math.ceil(viewport.width); canvas.height=Math.ceil(viewport.height);
      await page.render({canvasContext:canvas.getContext('2d'),viewport}).promise;
      if (expected !== state.path || doc !== state.doc || expectedSid !== sid || busy) return;
      const b = region.bounds.map(n=>Math.max(0,Math.min(1,Number(n))));
      if (!b.every(Number.isFinite) || b[2]<=b[0] || b[3]<=b[1]) throw new Error('图表范围无效');
      const crop = document.createElement('canvas');
      crop.width=Math.max(1,Math.ceil((b[2]-b[0])*canvas.width)); crop.height=Math.max(1,Math.ceil((b[3]-b[1])*canvas.height));
      crop.getContext('2d').drawImage(canvas,b[0]*canvas.width,b[1]*canvas.height,crop.width,crop.height,0,0,crop.width,crop.height);
      const url=crop.toDataURL('image/png');
      if (url.length>2_000_000) throw new Error('图像过大，请框选更小的区域');
      if (attachments.length>=2) throw new Error('请先发送或移除已有图片');
      attachments.push({url,label:`第 ${region.page} 页 · ${label}`,page:Number(region.page),bounds:b}); renderAttachments();
      if (typeof setSidebarCollapsed === 'function') setSidebarCollapsed(false);
      showTab('ask'); await submit();
    } catch(e) { status.textContent=e.message; }
  };
  // Existing document loading renders the legacy history; replace it only after loading settles.
  const original = renderAsks;
  renderAsks = function(openId = null) { if (!state.path) return original(); if (path !== state.path) { path = state.path; attachments=[]; renderAttachments(); sid = null; try { sid = localStorage.getItem('discussion:' + location.pathname + ':' + state.path) || null; } catch (_) {} } return load(openId); };
  updateAskScope = function() {
    const root = document.querySelector('#ask-scope'), p = state.paras[state.sel];
    root.replaceChildren();
    if (!p) return;
    text('span', `关联原文：第 ${p.page} 页 · 第 ${state.sel} 段`, root);
    text('button', '×', root).onclick = () => { clearParagraphSelection(); updateAskScope(); };
    text('button', '查看本段', root).onclick = () => showTab('para');
  };
  const style = document.createElement('style');
  style.textContent = '#panel #askbox.on{display:flex;overflow:hidden}#askbox>.body{display:flex;flex-direction:column;width:100%;height:100%;min-height:0;box-sizing:border-box}#askhist{order:1;flex:1;min-height:0;overflow:auto}#ask-scope{order:2}#askq{order:3;flex-shrink:0;background:var(--paper);color:var(--ink)}#askrow{order:4;flex-shrink:0}.discussion-tools{display:flex;gap:8px;flex-wrap:wrap;position:relative}.discussion-tools [data-list]{flex-basis:100%;max-height:240px;overflow:auto}.discussion-tools [data-list]>div{display:flex;gap:5px}.discussion-tools [data-list]>div>button:first-child{flex:1;text-align:left}.discussion-message{padding:16px 0;border-bottom:1px solid var(--line,#ddd)}.discussion-message>strong{display:block;margin-bottom:12px}.discussion-message p{white-space:pre-wrap}';
  document.head.append(style);
  style.textContent += `
    #askbox .discussion-tools{flex-shrink:0;align-items:center;padding-bottom:10px;border-bottom:1px solid var(--line)}
    #askbox .discussion-tools>[data-history]{min-width:0;flex:1;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #askbox .discussion-message{display:flex;flex-direction:column;gap:14px;border:0;padding:14px 0}
    #askbox .discussion-bubble{min-width:0;max-width:calc(100% - 28px);box-sizing:border-box;overflow-wrap:anywhere;color:var(--ink)}
    #askbox .discussion-user{align-self:flex-end;margin-left:28px;padding:10px 12px;border-radius:12px;background:var(--bg)}
    #askbox .discussion-assistant{align-self:flex-start;margin-right:28px;width:calc(100% - 28px)}
    #askbox .discussion-bubble>small{display:block;color:var(--muted);font-size:11px;margin-bottom:6px}
    #askbox .discussion-content{white-space:pre-wrap;line-height:1.7}
    #askbox .discussion-content pre{max-width:100%;overflow:auto;white-space:pre}
    #askbox #ask-scope{display:flex;align-items:center;gap:6px;flex-wrap:wrap;flex-shrink:0;padding:6px 0}
    #askbox #ask-scope:empty{display:none}
    #askbox #askq{box-sizing:border-box;min-height:76px;resize:vertical;border-color:var(--line);background:var(--paper);color:var(--ink)}
    #askbox #askrow{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding-top:6px}
    #askbox #askrow .s1-voice-inline-bar{order:0;margin:0;flex:0 1 auto}
    #askbox #askgo{order:2;margin-left:auto}
    #askbox #askrow>button:not(#askgo){order:3}
    #askbox #askhint{order:4;flex-basis:100%;font-size:12px;color:var(--muted)}
    #askbox #askhint:empty{display:none}
    #discussion-attachments{order:2;display:flex;flex-wrap:wrap;gap:8px;flex-shrink:0}
    #askbox figure{margin:6px 0;max-width:100%}
    #askbox figure img{max-width:100%;max-height:180px;object-fit:contain;display:block}
    #discussion-attachments figure{max-width:130px}
    #askbox #askrow>input[type=file]{display:none}
  `;
})();
