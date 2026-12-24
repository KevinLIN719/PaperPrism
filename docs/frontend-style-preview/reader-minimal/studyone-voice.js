/* StudyOne Local GPU Voice Input (reuses local faster-whisper via /api/asr/*) */
(function (global) {
  'use strict';

  const MODE_KEY = 'studyone.asr.mode.v1';
  const LANG_KEY = 'studyone.asr.lang.v1';
  const TARGET_RATE = 16000;
  const MAX_SECONDS = 85;

  function getPref(key, fallback) {
    try { return global.localStorage?.getItem(key) || fallback; }
    catch { return fallback; }
  }

  function setPref(key, val) {
    try { global.localStorage?.setItem(key, val); }
    catch { /* ignore */ }
  }

  function getMode() {
    const v = getPref(MODE_KEY, 'turbo_gpu');
    return v === 'small_cpu' ? 'small_cpu' : 'turbo_gpu';
  }

  function setMode(mode) {
    setPref(MODE_KEY, mode === 'small_cpu' ? 'small_cpu' : 'turbo_gpu');
  }

  function getLanguage() {
    const v = getPref(LANG_KEY, 'auto');
    return ['auto', 'zh', 'en', 'yue'].includes(v) ? v : 'auto';
  }

  function setLanguage(lang) {
    if (['auto', 'zh', 'en', 'yue'].includes(lang)) setPref(LANG_KEY, lang);
  }

  function downsampleBuffer(samples, inputRate, outputRate) {
    if (outputRate === inputRate) return samples;
    const ratio = inputRate / outputRate;
    const newLen = Math.max(1, Math.round(samples.length / ratio));
    const result = new Float32Array(newLen);
    let offsetResult = 0;
    let offsetBuffer = 0;
    while (offsetResult < result.length) {
      const nextOffsetBuffer = Math.min(samples.length, Math.round((offsetResult + 1) * ratio));
      let accum = 0;
      let count = 0;
      for (let i = offsetBuffer; i < nextOffsetBuffer; i++) {
        accum += samples[i];
        count++;
      }
      result[offsetResult] = count ? accum / count : 0;
      offsetResult++;
      offsetBuffer = nextOffsetBuffer;
    }
    return result;
  }

  function encodePcm16Wav(floatSamples, sampleRate = TARGET_RATE) {
    const buffer = new ArrayBuffer(44 + floatSamples.length * 2);
    const view = new DataView(buffer);
    function writeStr(offset, str) {
      for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
    }
    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + floatSamples.length * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, floatSamples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < floatSamples.length; i++) {
      const s = Math.max(-1, Math.min(1, floatSamples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      offset += 2;
    }
    return new Uint8Array(buffer);
  }

  function bytesToBase64(bytes) {
    if (typeof global.btoa !== 'function') {
      return Buffer.from(bytes).toString('base64');
    }
    let binary = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return global.btoa(binary);
  }

  function insertIntoDraft(target, text) {
    if (!target || !text) return;
    const clean = String(text).trim();
    if (!clean) return;
    const cur = target.value || '';
    const start = typeof target.selectionStart === 'number' ? target.selectionStart : cur.length;
    const end = typeof target.selectionEnd === 'number' ? target.selectionEnd : cur.length;
    const before = cur.slice(0, start);
    const after = cur.slice(end);
    const sepBefore = before && !/[\s\n(（]$/.test(before) ? ' ' : '';
    const sepAfter = after && !/^[\s\n,，.。;；)）]/.test(after) ? ' ' : '';
    target.value = before + sepBefore + clean + sepAfter + after;
    const caret = before.length + sepBefore.length + clean.length;
    if (typeof target.setSelectionRange === 'function') {
      target.setSelectionRange(caret, caret);
    }
    target.focus?.();
    if (typeof global.Event === 'function' && typeof target.dispatchEvent === 'function') {
      target.dispatchEvent(new global.Event('input', { bubbles: true }));
    }
  }

  async function fetchStatus() {
    const res = await global.fetch('/api/asr/status');
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `ASR 状态查询失败 (${res.status})`);
    return data;
  }

  async function unloadWorker() {
    const res = await global.fetch('/api/asr/unload', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `释放显存失败 (${res.status})`);
    return data;
  }

  async function transcribeWavBytes(wavBytes, options = {}) {
    const mode = options.mode || getMode();
    const language = options.language || getLanguage();
    const hotwords = Array.isArray(options.hotwords) ? options.hotwords.slice(0, 24) : [];
    const res = await global.fetch('/api/asr/transcribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        wav_base64: bytesToBase64(wavBytes),
        mode,
        language,
        hotwords,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `语音转写失败 (${res.status})`);
    return data;
  }

  function createRecorder() {
    let stream = null;
    let audioCtx = null;
    let source = null;
    let processor = null;
    let chunks = [];
    let inputRate = 48000;
    let startedAt = 0;

    async function start(onLevel) {
      if (!global.navigator?.mediaDevices?.getUserMedia) {
        throw new Error('当前浏览器不支持麦克风录音（需要本机 localhost / HTTPS 环境）');
      }
      stream = await global.navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const AudioCtx = global.AudioContext || global.webkitAudioContext;
      audioCtx = new AudioCtx();
      inputRate = audioCtx.sampleRate || 48000;
      source = audioCtx.createMediaStreamSource(stream);
      processor = audioCtx.createScriptProcessor(4096, 1, 1);
      chunks = [];
      startedAt = Date.now();
      processor.onaudioprocess = evt => {
        const input = evt.inputBuffer.getChannelData(0);
        chunks.push(new Float32Array(input));
        if (typeof onLevel === 'function') {
          let sum = 0;
          for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
          const rms = Math.sqrt(sum / input.length);
          onLevel(Math.min(1, rms * 6));
        }
      };
      source.connect(processor);
      processor.connect(audioCtx.destination);
    }

    async function stop() {
      const elapsedSec = (Date.now() - startedAt) / 1000;
      try { processor?.disconnect(); } catch { /* ignore */ }
      try { source?.disconnect(); } catch { /* ignore */ }
      try { stream?.getTracks().forEach(t => t.stop()); } catch { /* ignore */ }
      try { await audioCtx?.close(); } catch { /* ignore */ }
      processor = null;
      source = null;
      stream = null;
      audioCtx = null;

      let totalLen = 0;
      for (const c of chunks) totalLen += c.length;
      if (!totalLen) throw new Error('未采集到有效音频');
      const merged = new Float32Array(totalLen);
      let off = 0;
      for (const c of chunks) {
        merged.set(c, off);
        off += c.length;
      }
      chunks = [];
      const downsampled = downsampleBuffer(merged, inputRate, TARGET_RATE);
      const wavBytes = encodePcm16Wav(downsampled, TARGET_RATE);
      return { wavBytes, elapsedSec };
    }

    return { start, stop };
  }

  function attach(options = {}) {
    const { slot, target, getHotwords, onDraftInserted, compact = false } = options;
    if (!slot || !target || slot.dataset?.voiceMounted === '1') return null;
    if (slot.dataset) slot.dataset.voiceMounted = '1';

    const doc = slot.ownerDocument || global.document;
    const wrap = doc.createElement('span');
    wrap.className = compact ? 's1-voice-wrap is-compact' : 's1-voice-wrap';

    const btn = doc.createElement('button');
    btn.type = 'button';
    btn.className = 's1-btn s1-btn-sm s1-voice-btn';
    btn.title = '语音输入 (Alt+V)';
    btn.textContent = '🎙 语音';

    const stat = doc.createElement('span');
    stat.className = 's1-voice-stat s1-muted';

    wrap.appendChild(btn);
    wrap.appendChild(stat);
    slot.appendChild(wrap);

    const recorder = createRecorder();
    let recording = false;
    let busy = false;
    let tickTimer = null;
    let startTs = 0;

    async function toggle() {
      if (busy) return;
      if (!recording) {
        try {
          stat.textContent = '请求麦克风…';
          await recorder.start(level => {
            const bars = level > 0.45 ? '▁▃▆█' : (level > 0.2 ? '▁▃▆' : '▁▃');
            const sec = Math.floor((Date.now() - startTs) / 1000);
            btn.textContent = `⏹ 停止 ${sec}s ${bars}`;
          });
          recording = true;
          startTs = Date.now();
          btn.classList.add('is-recording');
          btn.textContent = '⏹ 停止 0s';
          stat.textContent = '录音中…';
          tickTimer = global.setInterval(() => {
            const sec = Math.floor((Date.now() - startTs) / 1000);
            if (sec >= MAX_SECONDS && recording) void toggle();
          }, 500);
        } catch (err) {
          stat.textContent = '麦克风失败：' + (err.message || err);
        }
        return;
      }

      // Stop and transcribe
      recording = false;
      if (tickTimer) { global.clearInterval(tickTimer); tickTimer = null; }
      btn.classList.remove('is-recording');
      btn.disabled = true;
      busy = true;
      btn.textContent = '⏳ 识别中…';
      stat.textContent = '';
      try {
        const { wavBytes } = await recorder.stop();
        const hotwords = typeof getHotwords === 'function' ? getHotwords() : [];
        const result = await transcribeWavBytes(wavBytes, { hotwords });
        if (result.text) {
          insertIntoDraft(target, result.text);
          if (typeof onDraftInserted === 'function') onDraftInserted(result);
          const sec = (result.elapsed_ms / 1000).toFixed(2);
          stat.textContent = `已转写 (${sec}s)`;
          if (typeof global.setTimeout === 'function') {
            global.setTimeout(() => {
              if (stat.textContent === `已转写 (${sec}s)`) stat.textContent = '';
            }, 3500);
          }
        } else {
          stat.textContent = '未检测到语音';
        }
      } catch (err) {
        stat.textContent = '转写失败：' + (err.message || err);
      } finally {
        busy = false;
        btn.disabled = false;
        btn.textContent = '🎙 语音';
      }
    }

    btn.addEventListener('click', () => void toggle());
    target.addEventListener('keydown', e => {
      if (e.altKey && !e.ctrlKey && !e.metaKey && String(e.key || '').toLowerCase() === 'v') {
        e.preventDefault();
        void toggle();
      }
    });

    return { toggle, button: btn, statusEl: stat };
  }

  function readerHotwords() {
    const words = new Set();
    const titleEl = global.document?.querySelector?.('#s1-doc-title, .brand, h1, #paper-title');
    if (titleEl?.textContent) words.add(titleEl.textContent.trim().slice(0, 48));
    if (global.state?.doc?.title) words.add(String(global.state.doc.title).slice(0, 48));
    if (global.state?.path) {
      const name = String(global.state.path).split('/').pop().replace(/\.pdf$/i, '');
      if (name) words.add(name.slice(0, 40));
    }
    const chEl = global.document?.querySelector?.('.book-ch.active, .outline-item.active');
    if (chEl?.textContent) words.add(chEl.textContent.trim().slice(0, 48));
    return Array.from(words).slice(0, 16);
  }

  function mountIfPresent(doc, selector, compact = true) {
    const el = doc.querySelector(selector);
    if (!el || el.dataset?.voiceBound === '1') return;
    el.dataset.voiceBound = '1';
    const slot = doc.createElement('div');
    slot.className = 's1-voice-inline-bar';
    if (selector === '#askq' && doc.querySelector('#askrow')) {
      doc.querySelector('#askrow').prepend(slot);
    } else el.parentNode?.insertBefore(slot, el);
    attach({ slot, target: el, getHotwords: readerHotwords, compact });
  }

  function autoMountReader(doc = global.document) {
    if (!doc || typeof doc.querySelector !== 'function') return;
    const scan = () => {
      mountIfPresent(doc, '#askq', true);
      mountIfPresent(doc, '#notetext', true);
      mountIfPresent(doc, '#entry-body', true);
      mountIfPresent(doc, '#s1-chapter-recap-text', false);
    };
    scan();
    if (typeof global.MutationObserver === 'function' && doc.body) {
      const obs = new global.MutationObserver(() => scan());
      obs.observe(doc.body, { childList: true, subtree: true });
    }
  }

  global.StudyOneVoice = {
    attach,
    autoMountReader,
    fetchStatus,
    unloadWorker,
    transcribeWavBytes,
    encodePcm16Wav,
    downsampleBuffer,
    insertIntoDraft,
    getMode,
    setMode,
    getLanguage,
    setLanguage,
  };

  if (global.document && global.document.getElementById?.('askq')) {
    autoMountReader(global.document);
  } else if (global.document?.addEventListener) {
    global.document.addEventListener('DOMContentLoaded', () => {
      if (global.document.getElementById?.('askq')) autoMountReader(global.document);
    });
  }
})(globalThis);
