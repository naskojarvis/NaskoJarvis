// The floating overlay: a compact, always-on-top client. Reuses audio.js / hud.js / wake.js.
(() => {
  const $ = (s) => document.querySelector(s);
  const store = {
    get: (k, d) => { try { const v = localStorage.getItem('nasko.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  };
  try { document.documentElement.dataset.theme = store.get('theme', 'arc'); } catch {}

  const audio = new AudioEngine();
  const wake = new WakeWord();
  const hud = new Hud($('#mHud'), () => audio.levels());
  const boot = new Hud($('#mBootOrb'), () => ({ mic: 0, out: 0, bins: new Uint8Array(64).map((_, i) => 40 + 30 * Math.sin(i / 3 + performance.now() / 700)) }));
  boot.setState('listening');

  let ws = null, info = null, ready = false, awake = false, muted = false, state = 'offline';
  const send = (o) => ws && ws.readyState === 1 && ws.send(JSON.stringify(o));
  const LABEL = { offline: 'Asleep', connecting: 'Connecting', listening: 'Listening', thinking: 'Working', speaking: 'Speaking', error: 'Problem', muted: 'Muted', standby: 'Standby' };

  function setState(s) {
    if (muted && awake && s === 'listening') s = 'muted';
    if (s !== state) send({ type: 'ui_state', state: s });
    state = s; document.body.dataset.state = s; hud.setState(s);
    $('#mState').textContent = LABEL[s] || s;
  }
  function toast(t, kind = '') {
    const e = document.createElement('div'); e.className = 'toast ' + kind; e.textContent = t;
    $('#mToasts').append(e); setTimeout(() => e.remove(), 5000);
  }

  let cap = { role: null, text: '' };
  function onTranscript(role, text) {
    if (role !== cap.role) cap = { role, text: '' };
    cap.text += text;
    if (role === 'nasko') $('#mCap').textContent = cap.text.trim().slice(-140);
  }

  function connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws?v=13.0.0`);
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => { if (awake) send({ type: 'start', voice: store.get('voice', info && info.voice) }); };
    ws.onmessage = (e) => {
      if (e.data instanceof ArrayBuffer) { audio.play(e.data); if (state !== 'speaking') setState('speaking'); return; }
      const m = JSON.parse(e.data);
      switch (m.type) {
        case 'status': if (!(m.state === 'listening' && audio.speaking)) setState(m.state); break;
        case 'transcript': onTranscript(m.role, m.text); break;
        case 'turn_end': cap = { role: null, text: '' }; break;
        case 'interrupted': audio.flush(); break;
        case 'toast': toast(m.text, m.kind || ''); break;
        case 'task_done': toast(`${m.ok ? 'Done' : 'Failed'}: ${m.goal}`, m.ok ? '' : 'err'); break;
        case 'reminder': toast('Reminder: ' + m.text); break;
        case 'timer_done': toast('Timer: ' + m.label); break;
        case 'buddy_toggle': if (!ready) firstWake(); else if (awake) $('#mSleep').click(); else startSession(); break;
        case 'error': setState('error'); toast(m.text, 'err'); break;
      }
    };
    ws.onclose = () => { if (ready) setTimeout(connect, 2000); };
  }
  audio.onChunk = (buf) => { if (awake && ws && ws.readyState === 1) ws.send(buf); };
  audio.onDrain = () => { if (state === 'speaking') setState('listening'); };

  function startSession() {
    if (!ready || awake) return;
    wake.stop(); awake = true; setMuted(false, true); audio.chime(true); setState('connecting');
    send({ type: 'start', voice: store.get('voice', info && info.voice) });
  }
  function setMuted(m, quiet) {
    muted = m; audio.setMuted(m); $('#mMute').setAttribute('aria-pressed', m);
    if (m && !quiet) send({ type: 'mute', muted: true });
    if (awake) setState(m ? 'muted' : (audio.speaking ? 'speaking' : 'listening'));
  }
  function say(t) {
    t = t.trim(); if (!t) return;
    if (!awake) { startSession(); setTimeout(() => say(t), 1500); return; }
    send({ type: 'text', text: t });
  }

  async function firstWake() {
    $('#mWake').disabled = true;
    try { await audio.init(); await audio.startMic(store.get('micId', ''), store.get('micGain', 1)); }
    catch (err) { toast('Mic blocked: ' + (err.message || err.name), 'err'); $('#mWake').disabled = false; return; }
    ready = true; $('#mBoot').hidden = true; $('#mStage').hidden = false; $('#mFoot').hidden = false;
    connect();
    const wait = setInterval(() => { if (ws && ws.readyState === 1) { clearInterval(wait); startSession(); } }, 100);
  }

  $('#mWake').onclick = firstWake;
  $('#mMute').onclick = () => setMuted(!muted);
  $('#mSleep').onclick = () => { send({ type: 'stop' }); awake = false; audio.chime(false); setState('standby'); };
  $('#mExpand').onclick = () => window.open('/', '_blank');
  $('#mForm').addEventListener('submit', (e) => { e.preventDefault(); say($('#mIn').value); $('#mIn').value = ''; });
  document.addEventListener('keydown', (e) => {
    const typing = /INPUT/.test(document.activeElement.tagName);
    if (!typing && awake && (e.key === 'm' || e.key === 'M')) setMuted(!muted);
  });

  fetch('/api/info').then((r) => r.json()).then((d) => { info = d; }).catch(() => {});
  setState('offline');
})();
