/* StudyOne selectable companion mascot manager (Owl / Ori / Mono-Bot) */
(function (global) {
  'use strict';

  const STORAGE_KEY = 'studyone.mascot.v1';
  const CATALOG = [
    {
      id: 'owl',
      name: '棱镜猫头鹰',
      shortName: '猫头鹰',
      tagline: '学者纸艺',
      idle: '/assets/mascots/owl/idle.png',
      reading: '/assets/mascots/owl/reading.png',
      idleHint: '读到哪里卡住了？\n把我拖到那一段，一起对照原文。\n也可以先选段，再点我。',
      readingHint: '就从这一段开始！\n讲解已展开，我们逐句核对原文。\n换一段时，再把我拖过去。',
      readyHint: '这一段的讲解准备好了。\n对照原文看看，哪里还想深究？',
    },
    {
      id: 'ori',
      name: '折纸灵狐',
      shortName: '折纸狐',
      tagline: '折纸几何',
      idle: '/assets/mascots/ori/idle.png',
      reading: '/assets/mascots/ori/reading.png',
      idleHint: '折一页，一起精读。\n把我拖到任意段落，马上拆解要点。\n也可以先点段落，再点我。',
      readingHint: '已折到这一段！\n分层讲解展开了，对着原文看吧。',
      readyHint: '这一段已经整理好啦。\n需要看下一段时，直接把我拖过去。',
    },
    {
      id: 'bot',
      name: '书灯小机器人',
      shortName: '小书灯',
      tagline: '极简工业',
      idle: '/assets/mascots/bot/idle.png',
      reading: '/assets/mascots/bot/reading.png',
      idleHint: '需要照亮哪一段？\n把我拖过去，马上展开分段解读。\n也可以先选中段落，再点我。',
      readingHint: '聚光灯已打在这一段！\n结合原文逐条核对吧。',
      readyHint: '本段解读已就绪。\n拖到下一段继续点亮。',
    },
  ];
  const BY_ID = Object.fromEntries(CATALOG.map(item => [item.id, item]));
  let previewId = null;

  function normalize(id) {
    return id === 'off' || BY_ID[id] ? id : 'owl';
  }

  function savedId() {
    try {
      const saved = global.localStorage?.getItem(STORAGE_KEY);
      if (saved === 'off' || (saved && BY_ID[saved])) return saved;
    } catch { /* ignore */ }
    return 'owl';
  }

  function currentId() {
    return previewId ?? savedId();
  }

  function current() {
    const id = currentId();
    return BY_ID[id] || CATALOG[0];
  }

  function isHidden() {
    return currentId() === 'off';
  }

  function asset(kind = 'idle', idOverride = null) {
    const item = (idOverride && BY_ID[idOverride]) || current();
    return item[kind] || item.idle;
  }

  function notify() {
    const id = currentId();
    if (typeof global.CustomEvent === 'function' && global.document?.dispatchEvent) {
      global.document.dispatchEvent(new global.CustomEvent('studyone:mascot-change', {
        detail: { id, mascot: BY_ID[id] || null, hidden: id === 'off' },
      }));
    }
  }

  function preview(id) {
    previewId = normalize(id);
    notify();
    return previewId;
  }

  function endPreview() {
    if (previewId === null) return;
    previewId = null;
    notify();
  }

  function set(id) {
    const next = normalize(id);
    previewId = null;
    try { global.localStorage?.setItem(STORAGE_KEY, next); }
    catch { /* ignore */ }
    notify();
    return next;
  }

  global.StudyOneMascot = {
    STORAGE_KEY,
    CATALOG,
    list: () => CATALOG.slice(),
    savedId,
    currentId,
    current,
    isHidden,
    asset,
    preview,
    endPreview,
    set,
  };
})(globalThis);
