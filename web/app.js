// NaskoJarvis UI: standby + wake word, websocket, audio, conversation, actions, camera, themes, phone access.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const store = {
    get: (k, d) => { try { const v = localStorage.getItem('nasko.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set: (k, v) => { try { localStorage.setItem('nasko.' + k, JSON.stringify(v)); } catch {} },
  };

  const audio = new AudioEngine();
  const wake = new WakeWord();
  const hud = new Hud($('#hud'), () => audio.levels());
  const bootHud = new Hud($('#bootOrb'), () => ({ mic: 0, out: 0, bins: new Uint8Array(64).map((_, i) => 40 + 30 * Math.sin(i / 3 + performance.now() / 700)) }));
  bootHud.setState('listening');

  let ws = null, info = null, audioReady = false, awake = false, muted = false, state = 'offline';
  let lastRole = null, liveBubble = {}, lastActivity = Date.now(), pendingSleep = false, pttHeld = false;
  const touch = () => { lastActivity = Date.now(); };

  const STATE_TEXT = {
    offline: ['Offline', 'Nasko is asleep'], connecting: ['Connecting', 'Connecting to Gemini...'],
    listening: ['Listening', 'Listening'], thinking: ['Working', 'On it...'], speaking: ['Speaking', ''],
    error: ['Problem', 'Something went wrong'], muted: ['Muted', 'Microphone is muted. Press M to unmute.'],
    standby: ['Standby', ''],
  };

  function standbyHint() {
    const w = (store.get('wakeWords', null) || info?.wake_words || ['hey nasko'])[0];
    const hk = info?.hotkey ? ` or hold ${info.hotkey}` : '';
    return wake.supported && store.get('wakeOn', true) ? `Say "${w}"${hk}` : `Press the power button${hk}`;
  }

  function setState(s) {
    if (muted && awake && s === 'listening') s = 'muted';
    if (s !== state) send({ type: 'ui_state', state: s });      // the desktop character follows this
    state = s;
    document.body.dataset.state = s;
    hud.setState(s);
    const [pill, line] = STATE_TEXT[s] || [s, ''];
    $('#stateText').textContent = pill;
    $('#stateLine').textContent = s === 'standby' ? standbyHint() : (line || $('#stateLine').textContent);
  }

  function toast(text, kind = '', sticky = false) {
    const el = document.createElement('div');
    el.className = 'toast ' + kind + (sticky ? ' sticky' : '');
    el.textContent = text;
    $('#toasts').append(el);
    if (sticky) el.addEventListener('click', () => el.remove()); else setTimeout(() => el.remove(), 5000);
  }
  const send = (obj) => ws && ws.readyState === 1 && ws.send(JSON.stringify(obj));

  // ------------------------------------------------------------ conversation
  function addMsg(role, text, live = false) {
    const log = $('#log');
    $('.empty', log)?.remove();
    const el = document.createElement('div');
    el.className = 'msg ' + role + (live ? ' live' : '');
    const body = document.createElement('span'); body.textContent = text;
    if (role === 'nasko' && !log.lastElementChild?.classList.contains('nasko')) {
      const face = document.createElement('img'); face.src = '/api/avatar.png'; face.alt = 'Nasko'; face.className = 'who'; el.append(face);
    }
    el.append(body);
    if (role === 'nasko') el.append(actions(body));
    log.append(el); log.scrollTop = log.scrollHeight;
    return body;
  }
  // copy, and "say it again": plays the same recording once more, or reads the text if there is none
  const ICON = { again: 'M4 9v6h4l5 4V5L8 9zM16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11', copy: 'M9 9h11v11H9zM5 15H4V4h11v1' };
  function actions(body) {
    const box = document.createElement('div'); box.className = 'acts';
    for (const [key, label] of [['again', 'Say it again'], ['copy', 'Copy']]) {
      const b = document.createElement('button'); b.title = label; b.setAttribute('aria-label', label);
      b.innerHTML = `<svg viewBox="0 0 24 24" class="line-icon"><path d="${ICON[key]}"/></svg>`;
      b.onclick = () => (key === 'copy' ? navigator.clipboard.writeText(body.textContent).then(() => toast('Copied.')) : again(body));
      box.append(b);
    }
    return box;
  }
  function again(body) {
    if (audio.speaking) audio.flush();
    if (body.sound?.length && audio.ctx) { body.sound.forEach((s) => audio.play(s)); return; }
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(body.textContent.slice(0, 900)); u.lang = /[а-я]/i.test(body.textContent) ? 'bg-BG' : 'en-GB'; speechSynthesis.speak(u);
  }
  let heard = [];                     // the sound of the answer that is coming in
  function keepSound(buf) { heard.push(buf); if (heard.length > 1500) heard.shift(); }
  function linkify(body) {
    if (!/https?:\/\//.test(body.textContent)) return;
    const parts = body.textContent.split(/(https?:\/\/[^\s<>"')]+)/); body.textContent = '';
    for (const p of parts) { if (/^https?:/.test(p)) { const a = document.createElement('a'); a.href = p; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = p; body.append(a); } else body.append(p); }
  }
  function onTranscript(role, text) {
    touch();
    if (role !== lastRole) { liveBubble = {}; lastRole = role; }
    if (!liveBubble.body) liveBubble = { body: addMsg(role, '', true), text: '' };
    liveBubble.text += text;
    liveBubble.body.textContent = liveBubble.text.trimStart();
    if (store.get('captions', true)) $('#caption').textContent = role === 'nasko' ? liveBubble.text.trim().slice(-160) : '';
    $('#log').scrollTop = $('#log').scrollHeight;
  }
  function endTurn() {
    if (liveBubble.body && lastRole === 'nasko') { linkify(liveBubble.body); liveBubble.body.sound = heard; }
    heard = [];
    $$('.msg.live').forEach((m) => m.classList.remove('live'));
    liveBubble = {}; lastRole = null;
    setTimeout(() => { if (!audio.speaking) $('#caption').textContent = ''; }, 2500);
  }

  // ----------------------------------------------------------------- actions
  const TOOL_LABEL = (name, a = {}) => {
    const pick = a.name || a.query || a.topic || a.city || a.url || a.path || a.text || a.command || a.description || a.goal ||
      a.keys || a.key || a.action || a.label || a.question || '';
    return pick ? `${name.replace(/_/g, ' ')}: ${String(pick).slice(0, 60)}` : name.replace(/_/g, ' ');
  };
  function onTool(m) {
    touch();
    const feed = $('#toolFeed');
    $('.empty', feed)?.remove();
    let li = document.getElementById('tool-' + m.id);
    if (!li) {
      li = document.createElement('li'); li.id = 'tool-' + m.id; li.className = 'running';
      li.innerHTML = '<span class="dot"></span><div><div class="name"></div><div class="res"></div></div>';
      $('.name', li).textContent = TOOL_LABEL(m.name, m.args);
      feed.prepend(li);
      const line = document.createElement('div'); line.className = 'did'; line.dataset.tool = m.id; line.textContent = TOOL_LABEL(m.name, m.args);
      $('.empty', $('#log'))?.remove(); $('#log').append(line); $('#log').scrollTop = $('#log').scrollHeight;
      while (feed.children.length > 30) feed.lastChild.remove();
    }
    if (m.status !== 'running') {
      li.className = m.status; $('.res', li).textContent = m.result || '';
      const line = $(`.did[data-tool="${CSS.escape(String(m.id))}"]`); if (line) { line.classList.add(m.status); line.title = m.result || ''; }
    }
    $('#busyDot').hidden = !$('li.running', feed);
  }

  // ------------------------------------------------------------ system stats
  const cpuHist = new Array(60).fill(0);
  function meter(k, val, extra) {
    const m = $(`.ring[data-k="${k}"]`);
    if (!m || val == null) return;
    m.hidden = false;
    $('b', m).textContent = Math.round(val) + '%';
    m.title = extra || '';
    m.classList.toggle('charging', !!extra);
    $('.on', m).style.strokeDashoffset = 113.1 * (1 - Math.min(100, val) / 100);
    m.classList.toggle('hot', k === 'battery' ? val < 25 : val >= 75);
    m.classList.toggle('crit', k === 'battery' ? val < 10 : val >= 92);
  }
  const rate = (b) => b > 1048576 ? (b / 1048576).toFixed(1) + ' MB/s' : Math.round(b / 1024) + ' KB/s';
  function onStats(s) {
    meter('cpu', s.cpu); meter('ram', s.ram); meter('disk', s.disk);
    if (s.battery != null) meter('battery', s.battery, s.charging ? ' charging' : '');
    $('#netDown').textContent = rate(s.down); $('#netUp').textContent = rate(s.up);
    cpuHist.push(s.cpu); cpuHist.shift(); drawSpark();
  }
  function drawSpark() {
    const c = $('#spark'), g = c.getContext('2d'), w = c.width, h = c.height;
    const rgb = getComputedStyle(document.documentElement).getPropertyValue('--ice-rgb').trim() || '126,232,255';
    g.clearRect(0, 0, w, h);
    g.strokeStyle = `rgb(${rgb})`; g.lineWidth = 1.6; g.beginPath();
    cpuHist.forEach((v, i) => { const x = (i / (cpuHist.length - 1)) * w, y = h - 3 - (v / 100) * (h - 6); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke(); g.lineTo(w, h); g.lineTo(0, h); g.closePath();
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, `rgba(${rgb},.25)`); grad.addColorStop(1, `rgba(${rgb},0)`);
    g.fillStyle = grad; g.fill();
  }

  // ------------------------------------------------------------------ timers
  let timers = [];
  function renderTimers() {
    const ul = $('#timers');
    $('#timerPanel').hidden = !timers.length;
    if (!timers.length) { ul.innerHTML = ''; return; }
    ul.innerHTML = '';
    const now = Date.now() / 1000;
    for (const t of timers) {
      const left = Math.max(0, Math.round(t.ends_at - now));
      const li = document.createElement('li');
      const name = document.createElement('span'); name.textContent = t.label;
      const clock = document.createElement('span'); clock.className = 'left';
      clock.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
      li.append(name, clock); ul.append(li);
    }
  }
  setInterval(() => timers.length && renderTimers(), 1000);

  // ----------------------------------------------------------------- confirm
  const dlg = $('#confirm');
  let confirmId = null, confirmTimer = null;
  function askConfirm(m) {
    touch(); confirmId = m.id;
    $('#confirmText').textContent = m.text;
    dlg.classList.toggle('long', m.text.length > 600);
    const bar = $('#confirmBar');
    bar.style.transition = 'none'; bar.style.transform = 'scaleX(1)';
    requestAnimationFrame(() => { bar.style.transition = `transform ${m.timeout || 45}s linear`; bar.style.transform = 'scaleX(0)'; });
    if (!dlg.open) dlg.showModal();
    clearTimeout(confirmTimer);
    confirmTimer = setTimeout(() => closeConfirm(false, true), (m.timeout || 45) * 1000);
  }
  function closeConfirm(ok, silent) {
    clearTimeout(confirmTimer);
    if (dlg.open) dlg.close();
    if (!silent && confirmId) send({ type: 'confirm_reply', id: confirmId, ok });
    confirmId = null;
  }
  $('#allowBtn').onclick = () => closeConfirm(true);
  $('#denyBtn').onclick = () => closeConfirm(false);
  dlg.addEventListener('cancel', (e) => { e.preventDefault(); closeConfirm(false); });

  // ------------------------------------------------------------------ camera
  async function captureCamera(id) {
    let image = '';
    const v = $('#camPreview');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 } });
      v.srcObject = stream; v.classList.add('show'); await v.play();
      await new Promise((r) => setTimeout(r, 800));  // let exposure settle
      const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight;
      c.getContext('2d').drawImage(v, 0, 0);
      image = c.toDataURL('image/jpeg', 0.85);
      stream.getTracks().forEach((t) => t.stop());
    } catch (e) { toast('Camera unavailable: ' + (e.message || e.name), 'err'); }
    v.classList.remove('show'); v.srcObject = null;
    send({ type: 'camera_frame', id, image });
  }

  // --------------------------------------------------------------- websocket
  function connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws?v=13.0.0`);
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => { if (!audioReady) return; if (awake) send({ type: 'start', voice: store.get('voice', info?.voice) }); else enterStandby(true); };
    ws.onmessage = (e) => {
      if (e.data instanceof ArrayBuffer) { touch(); keepSound(e.data); audio.play(e.data); if (state !== 'speaking') setState('speaking'); return; }
      const m = JSON.parse(e.data);
      window.dispatchEvent(new CustomEvent('nasko', { detail: m }));
      switch (m.type) {
        case 'chat': linkify(addMsg('nasko', m.text)); break;
        case 'chat_busy': $('#typing').hidden = !m.on; break;
        case 'instant_result': onInstant(m); break;
        case 'status':
          if (!audioReady) break;
          if (m.state === 'standby') { if (!awake) enterStandby(true); }
          else if (!(m.state === 'listening' && audio.speaking)) setState(m.state);
          break;
        case 'transcript': onTranscript(m.role, m.text); break;
        case 'turn_end': endTurn(); break;
        case 'interrupted': audio.flush(); heard = []; break;
        case 'tool': onTool(m); break;
        case 'stats': onStats(m); break;
        case 'timers': timers = m.timers; renderTimers(); break;
        case 'popup': window.NaskoWindows.popup(m); break;
        case 'open_arcade': window.NaskoWindows.open('arcade', m.game); break;
        case 'open_studio': window.NaskoWindows.open('studio', m.slug); break;
        case 'open_app_window': window.NaskoWindows.open(m.app, m.arg || ''); break;
        case 'data_changed': window.NaskoWindows.refresh(); break;
        case 'recording': $('#recPill').hidden = !m.on; break;
        case 'light': toast(m.on ? 'Light mode: I make room for your game.' : 'Light mode is off again.'); break;
        case 'music': $('#musicPill').hidden = !m.on; $('#musicName').textContent = m.title; $('#musicName').title = `${m.title} ${m.artist}`; $('#musicPill path[d^="M6 4"], #musicPill path[d^="M7 4"]')?.setAttribute('d', m.playing ? 'M6 4.500h4v15H6zM14 4.500h4v15h-4z' : 'M7 4.500v15l13-7.500z'); break;
        case 'watching': $('#watchPill').hidden = !m.on; break;
        case 'level': toast(m.text); break;
        case 'nudge': addMsg('nasko', m.text); break;
        case 'toast': toast(m.text, m.kind || '', !!m.sticky); break;
        case 'task_done': toast(`${m.ok ? 'Done' : 'Failed'}: ${m.goal}`, m.ok ? '' : 'err', !m.ok); break;
        case 'confirm': askConfirm(m); break;
        case 'confirm_close': if (m.id === confirmId) closeConfirm(false, true); break;
        case 'buddy_toggle': if (!audioReady) firstWake(); else if (awake) stopSession(); else startSession(); break;
        case 'wake_request': if (audioReady && !awake) startSession(); break;
        case 'standby': pendingSleep = true; setTimeout(() => pendingSleep && stopSession(), 7000); break;
        case 'theme': applyTheme(m.name); break;
        case 'ptt': onPtt(m.state); break;
        case 'camera_request': captureCamera(m.id); break;
        case 'file_dropped': toast(`Nasko got ${m.name}`); break;
        case 'error': setState('error'); $('#stateLine').textContent = m.text; toast(m.text, 'err', true); break;
      }
    };
    ws.onclose = (e) => { if (e.code === 4000) { setTimeout(() => location.reload(), 3000); return; } if (audioReady && !awake) setState('offline'); setTimeout(connect, 2000); };
  }
  audio.onChunk = (buf) => { if (awake && ws && ws.readyState === 1) ws.send(buf); };
  audio.onDrain = () => {
    if (pendingSleep) { stopSession(); return; }
    if (state === 'speaking') setState('listening');
  };

  // ----------------------------------------------------- standby / wake / sleep
  function enterStandby(armWake) {
    awake = false; pendingSleep = false;
    audio.flush();
    setState('standby');
    if (armWake && store.get('wakeOn', true) && wake.supported) { applyWakeWords(); wake.start(); }
  }

  function startSession() {
    if (!audioReady || awake) return;
    wake.stop();
    awake = true; touch();
    setMuted(false, true);
    audio.chime(true);
    setState('connecting');
    send({ type: 'start', voice: store.get('voice', info?.voice) });
  }

  function stopSession() {
    if (!awake && !pendingSleep) return;
    pendingSleep = false;
    send({ type: 'stop' });
    audio.chime(false);
    enterStandby(true);
  }

  // "Hey Nasko, volume 40" in one breath: try it as an instant command first, else wake him and pass the words on.
  let carry = '';
  wake.onWake = (heard, rest) => {
    if (awake) return;
    if (rest && rest.length > 2 && ws && ws.readyState === 1) { carry = rest; send({ type: 'instant', text: rest }); return; }
    startSession();
  };
  function onInstant(m) {
    if (m.ok === null || m.ok === undefined) {
      const words = carry; carry = '';
      if (awake) return;
      startSession();
      const wait = setInterval(() => { if (state === 'listening') { clearInterval(wait); say(words); } }, 200);
      setTimeout(() => clearInterval(wait), 15000);
      return;
    }
    addMsg('user', m.said); addMsg('nasko', m.text); lastRole = null;
    try { const u = new SpeechSynthesisUtterance(m.ok ? m.text.slice(0, 160) : "That didn't work."); u.lang = /[а-я]/i.test(m.text) ? 'bg-BG' : 'en-GB'; u.rate = 1.08; u.onend = () => !awake && enterStandby(true); speechSynthesis.speak(u); } catch { /* no voice installed */ }
    setTimeout(() => !awake && !speechSynthesis.speaking && enterStandby(true), 2500);
  }
  wake.onBlocked = () => toast('The browser blocked the wake word. Use the power button or the hotkey instead.', 'err');
  function applyWakeWords() { wake.setPhrases(store.get('wakeWords', null) || info?.wake_words || ['hey nasko']); }

  async function firstWake() {
    $('#wakeBtn').disabled = true;
    try { await audio.init(); await audio.startMic(store.get('micId', ''), store.get('micGain', 1)); await fillMics(); }
    catch (err) {
      const msg = err.name === 'NotAllowedError' ? 'Microphone blocked. Allow it in your browser and try again.' : 'Could not start audio: ' + err.message;
      $('#bootMsg').textContent = msg; $('#bootMsg').classList.add('err'); $('#wakeBtn').disabled = false; return;
    }
    audioReady = true;
    $('#boot').classList.add('gone');
    if (!ws || ws.readyState > 1) connect();
    const wait = setInterval(() => { if (ws && ws.readyState === 1) { clearInterval(wait); startSession(); } }, 100);
  }
  $('#wakeBtn').onclick = firstWake;
  // Chrome reuses the size of the last Nasko window for a new one, so each window puts itself right.
  if (matchMedia('(display-mode: standalone), (display-mode: minimal-ui)').matches || !window.menubar?.visible) { try { if (outerWidth < 900 && screen.availWidth > 1000) resizeTo(Math.min(1360, screen.availWidth - 40), Math.min(860, screen.availHeight - 40)); } catch {} }
  connect();      // so the desktop buddy can reach this window before the first wake-up
  if (new URLSearchParams(location.search).has('wake')) firstWake();
  $('#buddyBtn').onclick = async () => { const r = await fetch('/api/buddy', { method: 'POST' }); toast(r.ok ? 'Little Nasko is on your desktop.' : 'Not possible from here.', r.ok ? '' : 'err'); };
  $('#sleepToggle').onclick = () => (awake ? stopSession() : startSession());
  $('#sleepBtn').onclick = () => {
    stopSession(); wake.stop(); audio.stopMic(); audioReady = false;
    if (ws) ws.close();
    $('#settings').hidden = true; $('#wakeBtn').disabled = false; $('#boot').classList.remove('gone');
    $('#bootMsg').textContent = 'Nasko is asleep and the mic is off.'; setState('offline');
  };

  // ------------------------------------------------------------- mute / hotkey
  function setMuted(m, quiet) {
    muted = m; audio.setMuted(m);
    $('#muteBtn').setAttribute('aria-pressed', m);
    if (m && !quiet) send({ type: 'mute', muted: true });
    if (awake) setState(m ? 'muted' : (audio.speaking ? 'speaking' : 'listening'));
  }
  $('#muteBtn').onclick = () => setMuted(!muted);

  function onPtt(s) {
    if (!audioReady) return;
    if (s === 'down') {
      pttHeld = true;
      if (!awake) startSession();
      setMuted(false, true); touch();
    } else {
      pttHeld = false;
      if (store.get('ptt', false) && awake) setMuted(true);
    }
  }

  // --------------------------------------------------------------- text input
  function say(text) {
    text = text.trim(); if (!text) return;
    if (!ws || ws.readyState !== 1) { toast("I'm not connected to Nasko right now.", 'err'); return; }
    addMsg('user', text); lastRole = null; liveBubble = {}; touch();
    send({ type: 'text', text });       // awake: he answers out loud. Asleep: he answers in writing.
  }
  $('#textForm').addEventListener('submit', (e) => { e.preventDefault(); const i = $('#textIn'); say(i.value); i.value = ''; });
  $('#chips').addEventListener('click', (e) => { const b = e.target.closest('button[data-say]'); if (b) say(b.dataset.say); });
  document.addEventListener('keydown', (e) => {
    const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName);
    if (e.key === 'Escape') $('#settings').hidden = true;
    if ($('#palette').open) return;
    if (!typing && awake && (e.key === 'm' || e.key === 'M' || e.code === 'Space')) { e.preventDefault(); setMuted(!muted); }
  });

  // ---------------------------------------------------------- idle -> standby
  setInterval(() => {
    if (!awake || muted) return;
    if (audio.levels().mic > 0.12) touch();
  }, 400);
  setInterval(() => {
    const mins = store.get('idleMin', info?.idle_sleep_min ?? 5);
    if (awake && mins > 0 && !audio.speaking && !dlg.open && !pttHeld && Date.now() - lastActivity > mins * 60000) {
      toast('Going to standby.'); stopSession();
    }
  }, 10000);

  // ------------------------------------------------------------ file drag/drop
  ['dragenter', 'dragover'].forEach((t) => window.addEventListener(t, (e) => { e.preventDefault(); document.body.classList.add('dragging'); }));
  ['dragleave', 'drop'].forEach((t) => window.addEventListener(t, (e) => { e.preventDefault(); if (t === 'drop' || e.target === document.documentElement) document.body.classList.remove('dragging'); }));
  window.addEventListener('drop', async (e) => {
    for (const f of e.dataTransfer.files) {
      const r = await fetch('/api/upload?name=' + encodeURIComponent(f.name), { method: 'POST', body: f });
      toast(r.ok ? `Sent ${f.name} to Nasko` : `Couldn't upload ${f.name}`, r.ok ? '' : 'err');
    }
  });

  // ----------------------------------------------------------------- settings
  function applyTheme(name) {
    document.documentElement.dataset.theme = name;
    store.set('theme', name);
    $('#themeSel').value = name;
    hud.refreshPalette(); bootHud.refreshPalette(); drawSpark();
  }
  document.querySelectorAll('#musicPill button').forEach((b) => { b.onclick = () => fetch('/api/player/do', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: b.dataset.a }) }); });
  $('#watchPill').onclick = () => send({ type: 'watch_stop' });
  $('#miniBtn').onclick = async () => { const r = await fetch('/api/mini', { method: 'POST' }); toast(r.ok ? 'Floating window opened.' : 'Could not open it here.', r.ok ? '' : 'err'); };
  $('#settingsBtn').onclick = () => { $('#settings').hidden = false; };
  $('#closeSettings').onclick = () => { $('#settings').hidden = true; };
  $('#settings').addEventListener('click', (e) => { if (e.target.id === 'settings') $('#settings').hidden = true; });
  $('#optCaptions').checked = store.get('captions', true);
  $('#optCaptions').onchange = (e) => { store.set('captions', e.target.checked); if (!e.target.checked) $('#caption').textContent = ''; };

  async function fillMics() {
    const sel = $('#micSel'), cur = store.get('micId', '');
    sel.innerHTML = ''; sel.add(new Option('System default', ''));
    (await audio.listMics()).forEach((d, i) => sel.add(new Option(d.label || `Microphone ${i + 1}`, d.deviceId)));
    sel.value = [...sel.options].some((o) => o.value === cur) ? cur : '';
  }
  $('#micSel').onchange = async (e) => {
    store.set('micId', e.target.value);
    try { await audio.startMic(e.target.value, store.get('micGain', 1)); toast('Microphone switched.'); }
    catch (err) { toast('Could not use that microphone: ' + (err.message || err.name), 'err'); }
  };
  $('#micGain').value = store.get('micGain', 1); $('#micGainVal').textContent = Number($('#micGain').value).toFixed(1) + 'x';
  $('#micGain').oninput = (e) => { const g = parseFloat(e.target.value); store.set('micGain', g); audio.setMicGain(g); $('#micGainVal').textContent = g.toFixed(1) + 'x'; };
  navigator.mediaDevices && (navigator.mediaDevices.ondevicechange = () => audioReady && fillMics());

  $('#optPtt').checked = store.get('ptt', false);
  $('#optPtt').onchange = (e) => { store.set('ptt', e.target.checked); if (e.target.checked && awake) setMuted(true); };
  $('#optWake').checked = store.get('wakeOn', true);
  $('#optWake').onchange = (e) => { store.set('wakeOn', e.target.checked); if (!awake && audioReady) { e.target.checked ? (applyWakeWords(), wake.start()) : wake.stop(); setState('standby'); } };
  $('#wakeWords').onchange = (e) => { store.set('wakeWords', e.target.value.split(',').map((s) => s.trim()).filter(Boolean)); applyWakeWords(); };
  $('#idleMin').onchange = (e) => store.set('idleMin', Math.max(0, parseInt(e.target.value || '0', 10)));
  $('#voiceSel').onchange = (e) => { store.set('voice', e.target.value); toast('Voice saved. It applies next time Nasko wakes up.'); };
  $('#themeSel').onchange = (e) => applyTheme(e.target.value);
  $('#optAutostart').onchange = async (e) => {
    const r = await fetch('/api/autostart', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: e.target.checked }) });
    toast(r.ok ? (e.target.checked ? 'Nasko will start with your computer.' : 'Autostart off.') : 'Could not change autostart.', r.ok ? '' : 'err');
  };

  // -------------------------------------------------------------- clock / boot
  const tick = () => { $('#clock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); };
  tick(); setInterval(tick, 10000);

  const ABILITIES = {
    system: ['Apps and system', 'apps, volume, power'], input: ['Keyboard and mouse', 'type, click, shortcuts'],
    files: ['Files', 'browse, read, write, search'], web: ['The web', 'search, news, weather, YouTube'],
    vision: ['Screen and camera', 'read the screen, click, webcam'], utility: ['Everyday', 'time, maths, timers'],
    memory: ['Memory', 'facts and notes'], documents: ['Documents', 'ask PDFs, summarise, clipboard'],
    gaming: ['Gaming buddy', 'clip that, stats overlay, Minecraft'], growth: ['Study, goals and levels', 'flashcards, goals, weekly recap'],
    apps: ['Install and update apps', 'safely, through Windows'], safety: ['Safety', 'scam check, leaked passwords'], discord: ['Discord', 'your own server (needs setup)'],
    learning: ['Learned from you', 'watch how I do this'], 'my own tools': ['My own tools', 'learn to do something new'],
    routines: ['Routines', 'work mode, briefing, multi-step jobs'], app: ['Nasko itself', 'themes, standby, floating window'],
    companion: ['Companion', 'personality, focus, nudges, buddy'], media: ['Pictures and video', 'edit, record, GIFs, subtitles'], info: ['Quick facts', 'routes, clocks, units, sky'],
    code: ['Coding', 'open in editor, run projects'], calendar: ['Calendar', 'see, add, move, free time'], todo: ['To-do', 'list, tick off'], automation: ['Automations', 'schedules and watchers'], meetings: ['Meetings', 'record and summarise'],
    music: ['Spotify', 'needs setup'], home: ['Smart home', 'needs setup'], google: ['Calendar', 'needs setup'],
    messaging: ['Messaging', 'WhatsApp, Telegram'], network: ['VPN', 'needs setup'],
    email: ['Gmail', 'send, read, reply (needs setup)'], pc: ['PC control', 'run code, download, web APIs'], brain: ['Background jobs', 'bigger multi-step work'],
    calendar: ['Calendar', 'see, add, move, free time'], todo: ['To-do', 'tick things off'],
    automation: ['Automations', 'schedules and watchers'], meetings: ['Meetings', 'record and summarise'], making: ['Making pages and apps', 'presentations, apps, photos, repairs'], video: ['Video Studio', 'videos, montages, captions, music, voices'], school: ['School', 'planner, tests, essays, mind maps, languages'],
  };

  fetch('/api/info').then((r) => r.json()).then((d) => {
    info = d;
    $('#bootMsg').textContent = d.has_key ? `Ready when you are, ${d.user}.` : 'No API key yet. Add GEMINI_API_KEY to the .env file, then restart.';
    if (!d.has_key) $('#bootMsg').classList.add('err');
    const sel = $('#voiceSel'); d.voices.forEach((v) => sel.add(new Option(v, v))); sel.value = store.get('voice', d.voice);
    applyTheme(store.get('theme', d.theme || 'arc'));
    $('#wakeWords').value = (store.get('wakeWords', null) || d.wake_words).join(', ');
    $('#idleMin').value = store.get('idleMin', d.idle_sleep_min);
    $('#hotkeyName').textContent = d.hotkey;
    $('#optAutostart').checked = d.autostart; $('#autostartRow').hidden = !d.is_local;
    $('#about').textContent = `NaskoJarvis ${d.version} on ${d.os}. ${d.tools} tools active. Voice and tasks: ${d.model}.`;
    if (d.remote.enabled && d.remote.qr) {
      $('#phoneBox').hidden = false; $('#qr').innerHTML = d.remote.qr; $('#pin').textContent = d.remote.pin; $('#phoneUrl').textContent = d.remote.url;
    } else if (d.is_local) $('#phoneOff').hidden = false;
    if (!wake.supported) $('#wakeNote').textContent = 'Wake word needs Chrome or Edge. Use the power button or the hotkey instead.';
  }).catch(() => { $('#bootMsg').textContent = "Can't reach the Nasko server. Is main.py running?"; $('#bootMsg').classList.add('err'); });

  window.NaskoUI = { say, toast, send, abilities: ABILITIES, store, repaint: () => { hud.refreshPalette(); bootHud.refreshPalette(); drawSpark(); }, session: () => (awake ? stopSession() : audioReady ? startSession() : firstWake()) };
  drawSpark();
  setState('offline');
})();