// Nasko Music. The server keeps the queue, this page makes the sound and shows it.
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids.filter((k) => k !== null && k !== undefined)); return e; };
  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
  try { document.documentElement.dataset.theme = JSON.parse(localStorage.getItem('nasko.theme') || '"arc"'); } catch { /* keep the normal look */ }
  let ws, S = null, now = null, yt = null, ytReady = false, tab = 'queue', kind = 'songs', found = [], home = [], inside = null, seeking = false, away = false, want = null, ending = '';
  const own = $('#own');

  const send = (m) => { if (ws?.readyState === 1) ws.send(JSON.stringify(m)); };
  const act = (action, value = 0) => send({ type: 'do', action, value });
  const say = (text) => { const m = $('#msg'); m.textContent = text; m.hidden = false; clearTimeout(say.t); say.t = setTimeout(() => { m.hidden = true; }, 3500); };
  async function api(path, body) { const r = await fetch('/api/player' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}); const d = await r.json(); if (d.error) say(d.error); return d; }

  // ---------------------------------------------------------------- YouTube's official player
  const tag = document.createElement('script'); tag.src = 'https://www.youtube.com/iframe_api'; tag.onerror = () => say("YouTube can't be reached. Is the internet on?"); document.head.append(tag);
  window.onYouTubeIframeAPIReady = () => {
    yt = new YT.Player('yt', { host: 'https://www.youtube.com', playerVars: { autoplay: 1, playsinline: 1, rel: 0, origin: location.origin }, events: {
      onReady: () => { ytReady = true; loud(); if (want) { const w = want; want = null; begin(w.track, w.position); } },
      onStateChange: (e) => { if (now?.kind !== 'youtube') return; if (e.data === 0) over(); if (e.data === 1) report(true); if (e.data === 2) report(false); },
      onError: () => { if (now?.kind === 'youtube') send({ type: 'failed', id: now.id }); } } });
  };

  // ---------------------------------------------------------------- one way to talk to both players
  const P = {
    get tube() { return now?.kind === 'youtube'; },
    time() { return this.tube ? (ytReady && yt.getCurrentTime?.()) || 0 : own.currentTime || 0; },
    length() { const n = this.tube ? (ytReady && yt.getDuration?.()) || 0 : own.duration; return Number.isFinite(n) ? n : 0; },
    playing() { return this.tube ? ytReady && [1, 3].includes(yt.getPlayerState?.()) : !own.paused; },
    go() { if (this.tube) yt?.playVideo?.(); else own.play().catch((e) => e.name === 'NotAllowedError' && say('Click the play button once, then I can play by myself.')); },
    stop() { yt?.pauseVideo?.(); own.pause(); },
    seek(t) { if (this.tube) yt?.seekTo?.(t, true); else if (this.length()) own.currentTime = t; },
  };
  function loud() { const v = (S?.volume ?? 80) * (S?.quiet ? .28 : 1); if (ytReady) yt.setVolume(v); fade(v / 100); }
  function fade(to) { clearInterval(fade.t); fade.t = setInterval(() => { const d = to - own.volume; if (Math.abs(d) < .04) { own.volume = to; clearInterval(fade.t); } else own.volume = Math.max(0, Math.min(1, own.volume + d * .35)); }, 40); }

  function begin(track, position = 0) {
    if (track.kind === 'youtube' && !ytReady) { want = { track, position }; return; }
    now = track; ending = ''; P.stop();
    const tube = track.kind === 'youtube';
    own.hidden = tube; $('#wave').hidden = true; $('#screen').classList.remove('none');
    if (tube) { own.removeAttribute('src'); own.load(); yt.loadVideoById({ videoId: track.src, startSeconds: position }); }
    else {
      own.src = track.src; own.onloadedmetadata = () => { if (position && P.length()) own.currentTime = position; const film = own.videoWidth > 0; own.hidden = !film; $('#wave').hidden = film; if (!film) wave(); };
      own.onended = over; own.onerror = () => own.getAttribute('src') && send({ type: 'failed', id: now.id }); P.go();
    }
    loud(); media();
  }
  const over = () => { if (now && ending !== now.id) { ending = now.id; send({ type: 'ended', id: now.id }); } };
  function report(playing) { if (now && !away) send({ type: 'at', id: now.id, position: P.time(), length: P.length(), playing }); }
  setInterval(() => { if (!now || away) return; const t = P.time(), n = P.length(); if (!seeking) { const s = $('#seek'); s.disabled = !n; s.value = n ? t / n * 1000 : 0; s.style.setProperty('--p', (n ? t / n * 100 : 0) + '%'); $('#t0').textContent = clock(t); $('#t1').textContent = n ? clock(n) : 'live'; } }, 400);
  setInterval(() => { if (now && !ending) report(P.playing()); }, 4000);

  // ---------------------------------------------------------------- pictures for sound without a picture
  let ctx, ears;
  function wave() {
    const c = $('#wave'), g = c.getContext('2d');
    // Radio stations rarely allow their sound to be measured, so only the user's own files move exactly with the music.
    if (now.kind === 'file') { try { if (!ctx) { ctx = new AudioContext(); const src = ctx.createMediaElementSource(own); ears = ctx.createAnalyser(); ears.fftSize = 256; src.connect(ears); ears.connect(ctx.destination); } ctx.resume(); } catch { ears = null; } }
    const data = new Uint8Array(128), id = now.id, ink = getComputedStyle(document.documentElement).getPropertyValue('--ice'), pic = new Image(); pic.src = now.picture || '';
    (function draw() {
      if (now?.id !== id || c.hidden) return; requestAnimationFrame(draw); if (document.hidden) return;
      const w = c.width = c.clientWidth, h = c.height = c.clientHeight, t = performance.now() / 1000; g.clearRect(0, 0, w, h);
      if (now.kind === 'file' && ears) ears.getByteFrequencyData(data); else for (let i = 0; i < 128; i++) data[i] = P.playing() ? 90 + 60 * Math.sin(t * 1.7 + i * .35) * Math.sin(t * .9 + i * .11) : 6;
      const r = Math.min(w, h) * .23, x = w / 2, y = h / 2; g.strokeStyle = ink; g.lineWidth = Math.max(2, r * .035); g.lineCap = 'round';
      for (let i = 0; i < 72; i++) { const a = i / 72 * Math.PI * 2 - Math.PI / 2, k = data[4 + (i < 36 ? i : 71 - i)] / 255; g.globalAlpha = .35 + k * .65; g.beginPath(); g.moveTo(x + Math.cos(a) * r * 1.13, y + Math.sin(a) * r * 1.13); g.lineTo(x + Math.cos(a) * r * (1.16 + k * .6), y + Math.sin(a) * r * (1.16 + k * .6)); g.stroke(); }
      g.globalAlpha = 1; g.save(); g.beginPath(); g.arc(x, y, r, 0, 7); g.clip(); if (pic.complete && pic.naturalWidth) g.drawImage(pic, x - r, y - r, r * 2, r * 2); else { g.fillStyle = '#1a1b22'; g.fillRect(x - r, y - r, r * 2, r * 2); g.fillStyle = ink; g.font = `600 ${r * .8}px "Chakra Petch"`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText((now.title || '?')[0].toUpperCase(), x, y); } g.restore();
    })();
  }

  // ---------------------------------------------------------------- showing it
  const button = (label, sign, fn) => { const b = el('button', '', sign); b.title = label; b.setAttribute('aria-label', label); b.onclick = (e) => { e.stopPropagation(); fn(b); }; return b; };
  function song(t, main, tools, cls = '') {
    const pic = el('i'); if (t.picture) pic.style.backgroundImage = `url("${t.picture.replace(/["\\]/g, encodeURIComponent)}")`; else pic.textContent = (t.title || '?')[0];
    const row = el('div', 'song ' + cls, pic, el('div', '', el('b', '', t.title), el('small', '', t.artist || { radio: 'Radio', file: 'My files' }[t.kind] || '')), el('div', 'more', el('span', '', t.seconds ? clock(t.seconds) : ''), ...tools));
    row.tabIndex = 0; row.setAttribute('role', 'button'); row.setAttribute('aria-label', `Play ${t.title}`); row.onclick = main; row.onkeydown = (e) => { if (e.key === 'Enter' && e.target === row) main(); }; return row;
  }
  const put = (t, how) => api('/add', { refs: [t.ref], how }).then((r) => { if (r.ok && how !== 'now') say(how === 'next' ? 'Plays next.' : 'Added to the end.'); });
  const results = (rows, box) => rows.forEach((t) => box.append(song(t, () => put(t, 'now'), [button('Play next', '↳', () => put(t, 'next')), button('Add to a playlist', '+', () => choose([t.ref]))])));
  let dragged = null;
  function paint() {
    const box = $('#pane'), top = box.scrollTop; box.textContent = ''; document.body.classList.toggle('paused', !S?.playing);
    $$('.tabs button').forEach((b) => b.setAttribute('aria-selected', b.dataset.t === tab));
    if (tab === 'queue') {
      if (!S?.queue.length) box.append(el('p', 'none', 'Nothing here yet. Songs you play show up here, and I go on with similar ones.'));
      S?.queue.forEach((t, i) => {
        if (i < S.at - 2) return;
        const on = i === S.at, row = song(t, () => (on ? act('play_pause') : act('jump', t.id)), on ? [el('div', 'bars', el('u'), el('u'), el('u'))] : [button('Remove', '×', () => act('remove', t.id))], (on ? 'on' : '') + (i < S.at ? ' past' : ''));
        row.draggable = true; row.ondragstart = () => { dragged = i; }; row.ondragover = (e) => { e.preventDefault(); row.classList.add('over'); }; row.ondragleave = () => row.classList.remove('over');
        row.ondrop = (e) => { e.preventDefault(); if (dragged === null) return; const ids = S.queue.map((x) => x.id), [m] = ids.splice(dragged, 1); ids.splice(dragged < i ? i - 1 : i, 0, m); dragged = null; send({ type: 'sort', ids }); };
        box.append(row);
      });
      box.scrollTop = top;
    } else if (tab === 'found') {
      if (!found.length) box.append(el('p', 'none', found.busy ? 'Searching...' : found.asked ? 'Nothing found. Try other words.' : kind === 'radio' ? 'Search a station, or press Radio for Bulgarian ones.' : 'Search at the top.'));
      results(found, box);
    } else if (inside) {
      const back = el('div', 'plist', button('Back', '‹ ' + inside.name, () => { inside = null; paint(); })); const go = el('button', 'go', 'Play all'); go.onclick = () => api('/add', { refs: inside.tracks.map((t) => t.ref), how: 'now' }); back.append(go); box.append(back);
      if (!inside.tracks.length) box.append(el('p', 'none', 'This playlist is empty.')); results(inside.tracks, box);
    } else {
      if (!S?.lists.length) box.append(el('p', 'none', 'No playlists yet. Press the heart on a song, use + in the search, or say "make a gym playlist".'));
      for (const l of S?.lists || []) { const o = el('button', '', l.name, el('small', '', `${l.n} song${l.n === 1 ? '' : 's'}`)); o.onclick = async () => { inside = { name: l.name, ...(await api('/list/' + encodeURIComponent(l.name))) }; paint(); }; const g = el('button', 'go', 'Play'); g.onclick = async () => { const r = await api('/list/' + encodeURIComponent(l.name)); if (r.tracks.length) api('/add', { refs: r.tracks.map((t) => t.ref), how: 'now' }); }; box.append(el('div', 'plist', o, g)); }
    }
  }
  function show() {
    const t = S.queue[S.at];
    $('#name').textContent = t?.title || ''; $('#who').textContent = S.note || t?.artist || ''; document.title = (t && S.playing ? t.title + ' · ' : '') + 'Nasko Music';
    $('#like').hidden = !t; $('#like').classList.toggle('on', !!t && S.liked.includes(t.src)); $('#glow').classList.toggle('on', !!t?.picture); if (t?.picture) $('#glow').style.backgroundImage = `url("${t.picture.replace(/["\\]/g, encodeURIComponent)}")`;
    $('#screen').classList.toggle('none', !now); $('#play path').setAttribute('d', S.playing ? 'M6 4.500h4v15H6zM14 4.500h4v15h-4z' : 'M7 4.500v15l13-7.500z');
    $('#shuffle').classList.toggle('on', S.shuffle); $('#endless').classList.toggle('on', S.endless); $('#repeat').classList.toggle('on', S.repeat !== 'off'); $('#repeat i').textContent = S.repeat === 'one' ? '1' : '';
    const v = $('#vol'); if (document.activeElement !== v) v.value = S.volume; v.style.setProperty('--p', v.value + '%'); loud(); if (tab !== 'found' && !(tab === 'lists' && inside)) paint();
  }
  function media() {
    if (!('mediaSession' in navigator) || !now) return;
    navigator.mediaSession.metadata = new MediaMetadata({ title: now.title, artist: now.artist, artwork: now.picture ? [{ src: now.picture }] : [] });
    for (const [k, a] of [['play', 'play'], ['pause', 'pause'], ['nexttrack', 'next'], ['previoustrack', 'previous']]) navigator.mediaSession.setActionHandler(k, () => act(a));
  }

  // ---------------------------------------------------------------- searching and playlists
  async function search() {
    const q = $('#q').value.trim(); if (!q && kind !== 'radio' && kind !== 'mine') return; tab = 'found'; found = []; found.busy = true; paint(); const mine = search.n = (search.n || 0) + 1;
    let r; try { r = await api(`/search?kind=${kind}&q=${encodeURIComponent(q)}`); } catch { r = { tracks: [] }; say('The search failed.'); } if (mine !== search.n) return; found = r.tracks || []; found.asked = true; paint();
  }
  $('#find').onsubmit = (e) => { e.preventDefault(); search(); };
  $$('#kinds button').forEach((b) => { b.onclick = () => { kind = b.dataset.k; $$('#kinds button').forEach((x) => x.setAttribute('aria-pressed', x === b)); search(); }; });
  $$('.tabs button').forEach((b) => { b.onclick = () => { tab = b.dataset.t; inside = null; paint(); }; });
  function choose(refs) {
    const d = $('#pick'), box = $('#pickList'); box.textContent = ''; $('#pickName').value = ''; const add = async (list) => { d.close(); const r = await api('/add', { refs, list }); if ('added' in r) say(r.added ? `Added to ${list}.` : `It's already in ${list}.`); };
    for (const l of S?.lists || []) { const b = el('button', '', l.name); b.type = 'button'; b.onclick = () => add(l.name); box.append(b); } $('#pickNew').onsubmit = (e) => { e.preventDefault(); const n = $('#pickName').value.trim(); if (n) add(n); }; $('#pickNo').onclick = () => d.close(); d.showModal();
  }
  async function starts() {
    home = (await api('/home')).favourites || []; const box = $('#starts'); box.textContent = '';
    if (home.length) { const b = el('button', '', 'My most played'); b.onclick = () => api('/add', { refs: home.map((t) => t.ref), how: 'now' }); box.append(b); }
    for (const [label, args] of [['Something new', { what: 'fresh, popular songs of this year in different styles', kind: 'mix' }], ['Calm for studying', { what: 'calm instrumental music for studying', kind: 'mix' }], ['Party', { what: 'party songs everybody knows', kind: 'mix' }], ['Bulgarian hits', { what: 'popular Bulgarian songs', kind: 'mix' }]]) {
      const b = el('button', '', label); b.onclick = async () => { say('One moment...'); const r = await (await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'play_song', args }) })).json(); if (r.error) say(r.error); }; box.append(b);
    }
  }

  // ---------------------------------------------------------------- buttons and keys
  $('#play').onclick = () => { if (now && !P.playing() && S?.playing) P.go(); else act('play_pause'); };
  for (const [id, a] of [['next', 'next'], ['prev', 'previous'], ['shuffle', 'shuffle'], ['repeat', 'repeat'], ['endless', 'endless'], ['like', 'like']]) $('#' + id).onclick = () => act(a);
  $('#vol').oninput = (e) => { S.volume = +e.target.value; e.target.style.setProperty('--p', S.volume + '%'); loud(); clearTimeout($('#vol').t); $('#vol').t = setTimeout(() => act('volume', S.volume), 250); };
  $('#seek').oninput = (e) => { seeking = true; e.target.style.setProperty('--p', e.target.value / 10 + '%'); $('#t0').textContent = clock(e.target.value / 1000 * P.length()); }; $('#seek').onchange = (e) => { P.seek(e.target.value / 1000 * P.length()); seeking = false; };
  addEventListener('keydown', (e) => {
    if (/INPUT|TEXTAREA/.test(e.target.tagName) && e.target.type !== 'range' || $('dialog[open]') || e.ctrlKey || e.altKey) return; const k = e.key.toLowerCase();
    if (k === ' ' && e.target.tagName !== 'BUTTON') { e.preventDefault(); $('#play').click(); } else if (k === '/') { e.preventDefault(); $('#q').focus(); } else if (e.target.type !== 'range' && (k === 'arrowright' || k === 'arrowleft')) P.seek(P.time() + (k === 'arrowright' ? 10 : -10)); else ({ n: () => act('next'), p: () => act('previous'), s: () => act('shuffle'), r: () => act('repeat'), l: () => act('like') })[k]?.();
  });

  // ---------------------------------------------------------------- the server
  function link() {
    ws = new WebSocket(`ws://${location.host}/player/ws`);
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === 'state') { S = m; show(); } else if (m.type === 'play') { away = false; begin(m.track, m.position); } else if (m.type === 'pause') P.stop(); else if (m.type === 'resume') P.go(); else if (m.type === 'seek') P.seek(m.to); else if (m.type === 'volume') { S.volume = m.volume; S.quiet = m.quiet; loud(); }
      else if (m.type === 'stop') { P.stop(); now = null; show(); } else if (m.type === 'say') say(m.text); else if (m.type === 'elsewhere') { away = true; P.stop(); say('The music now plays in the other window.'); }
    };
    ws.onclose = () => { P.stop(); setTimeout(link, 2000); };
  }
  link(); starts(); paint();
})();
