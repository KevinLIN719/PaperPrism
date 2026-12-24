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
      idle: './assets/mascots/owl/idle.png',
      reading: './assets/mascots/owl/reading.png',
      idleHint: '拖到段落，或选段后点我讲解',
      readingHint: '讲解已展开，可继续拖到下一段',
      readyHint: '本段讲解已就绪，拖到下一段继续',
    },
    {
      id: 'ori',
      name: '折纸灵狐',
      shortName: '折纸狐',
      tagline: '折纸几何',
      idle: './assets/mascots/ori/idle.png',
      reading: './assets/mascots/ori/reading.png',
      idleHint: '拖到段落，或选段后点我拆解要点',
      readingHint: '分层讲解已展开，拖到下一段继续',
      readyHint: '本段已整理好，拖到下一段继续',
    },
    {
      id: 'bot',
      name: '书灯小机器人',
      shortName: '小书灯',
      tagline: '极简工业',
      idle: './assets/mascots/bot/idle.png',
      reading: './assets/mascots/bot/reading.png',
      idleHint: '拖到段落，或选段后点我展开解读',
      readingHint: '分段解读已展开，拖到下一段继续',
      readyHint: '本段解读已就绪，拖到下一段继续',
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
