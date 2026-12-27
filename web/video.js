// The Video Studio: scenes on a line, a true preview, and everything saved right away.
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids.filter((k) => k !== null && k !== undefined)); return e; };
  let V = null, sel = 0, at = 0, playing = false, opts = {}, list = [], saving = null, afterRender = null, uploadTo = null;
  const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  const NAMES = { zoom_in: 'Slowly closer', zoom_out: 'Slowly back', left: 'To the left', right: 'To the right', up: 'Upwards', down: 'Downwards', still: 'Still', fade: 'Fade', cut: 'Hard cut', slide: 'Slide', zoom: 'Zoom', bold: 'Big and bold', boxed: 'In a box', clean: 'Simple', none: 'None', cinema: 'Cinema', warm: 'Warm', cold: 'Cold', bw: 'Black and white', vivid: 'Strong colours', vertical: 'TikTok', wide: 'YouTube', square: 'Square', top: 'Top', middle: 'Middle', bottom: 'Bottom', fill: 'Fill the picture', whole: 'Show all of it' };
  const nice = (k) => NAMES[k] || k.replace(/^./, (c) => c.toUpperCase());

  try { const t = JSON.parse(localStorage.getItem('nasko.theme')); document.documentElement.dataset.theme = t || 'arc'; } catch { document.documentElement.dataset.theme = 'arc'; }
  if (new URLSearchParams(location.search).has('embed') && innerWidth < 1150) document.body.classList.add('noshelf');

  function toast(text, bad) { const t = el('div', 'toast' + (bad ? ' err' : ''), text); $('#toasts').append(t); setTimeout(() => t.remove(), bad ? 8000 : 4000); }
  async function api(path, method = 'GET', body) {
    const r = await fetch('/api/video' + path, body === undefined ? { method } : { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const d = r.status === 204 ? {} : await r.json().catch(() => ({}));
    if (!r.ok || d.error) { const m = d.error || `That didn't work (${r.status}).`; toast(m, true); throw new Error(m); }
    return d;
  }
  const tool = async (name, args) => (await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, args }) })).json();
  const url = (file, small) => `/api/video/${V.slug}/file/${file.split('/').map(encodeURIComponent).join('/')}${small ? '?small=1' : ''}`;

  // ---------------------------------------------------------------- the list on the left
  async function shelf() {
    const d = await api(''); opts = d; list = d.videos;
    const box = $('#videos'); box.textContent = '';
    for (const v of list) {
      const pic = el('i'); pic.style.backgroundImage = `url("/api/video/${v.slug}/thumb?t=${Math.round(v.changed)}")`;
      const b = el('button', 'vid' + (V?.slug === v.slug ? ' on' : ''), pic, el('div', '', el('b', '', v.title), el('span', '', v.done ? `${clock(v.done.seconds)}, finished` : `${v.scenes} scenes, not made yet`)));
      b.onclick = () => { open(v.slug); document.body.classList.remove('shelf'); }; box.append(b);
    }
    if (!$('#formats').children.length) for (const f of d.formats) { const b = el('button', '', nice(f)); b.dataset.f = f; b.onclick = () => V && set({ format: f }); $('#formats').append(b); }
  }

  // ---------------------------------------------------------------- opening, saving
  async function open(slug) { take(await api('/' + slug)); sel = 0; at = Math.min(.9, V.total / 2); paint(); still(); shelf(); }
  function take(v) { V = v; sel = Math.max(0, Math.min(sel, V.scenes.length - 1)); }
  function set(changes) { Object.assign(V, changes); save(); }
  const scene = (changes, wait) => { Object.assign(V.scenes[sel], changes); save(wait); };
  function save(wait = 0) {
    stopMovie(); clearTimeout(saving); state('Saving');
    saving = setTimeout(async () => {
      saving = null;
      const keep = document.activeElement?.closest('#side') ? null : 1;
      try { const v = await api('/' + V.slug, 'PUT', V); if (saving) return; take(v); state('Saved'); $('#undo').disabled = !V.can_undo; $('#export').disabled = $('#play').disabled = !V.scenes.length; $$('#formats button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.f === V.format)); $('#screen').classList.toggle('wide', V.format === 'wide'); line(); bar(); if (keep) side(); still(); } catch { state('Not saved', 'bad'); }
    }, wait);
  }
  const state = (t, kind = '') => { $('#state').textContent = t; $('#state').className = kind; };

  // ---------------------------------------------------------------- picture and player
  let want = null, busy = false;
  async function still() {
    if (!V || !V.scenes.length) { $('#still').hidden = true; $('#blankNote').hidden = !!V?.scenes.length; return; }
    want = at; if (busy) return; busy = true;
    while (want !== null) { const t = want; want = null; const i = new Image(); i.src = `/api/video/${V.slug}/frame?t=${t.toFixed(2)}&v=${V.changed}`; try { await i.decode(); $('#still').src = i.src; $('#still').hidden = playing; } catch {} }
    busy = false; $('#blankNote').hidden = true;
  }
  const movie = $('#movie');
  function stopMovie() { playing = false; movie.pause(); movie.hidden = true; if (V?.scenes.length) $('#still').hidden = false; icon(); }
  const icon = () => { $('#play path').setAttribute('d', playing ? 'M7 5h4v14H7zM13 5h4v14h-4z' : 'M8 5v14l11-7z'); $('#play').setAttribute('aria-label', playing ? 'Pause' : 'Play'); };
  async function play() {
    if (!V?.scenes.length) return;
    if (playing) { at = movie.currentTime; stopMovie(); still(); return; }
    if (saving) { setTimeout(play, 300); return; }
    if (!V.preview) { afterRender = play; await api(`/${V.slug}/render`, 'POST', { preview: true }); working('Making a quick preview', 2); return; }
    const src = `/api/video/${V.slug}/file/preview.mp4?v=${V.changed}`;
    if (movie.getAttribute('src') !== src) { movie.src = src; await new Promise((r) => { movie.onloadedmetadata = r; movie.onerror = r; }); }
    movie.currentTime = at >= movie.duration - .3 ? 0 : at; movie.hidden = false; $('#still').hidden = true; playing = true; icon();
    try { await movie.play(); } catch { stopMovie(); }
  }
  movie.ontimeupdate = () => { if (playing) { at = movie.currentTime; bar(); follow(); } };
  movie.onended = () => { at = 0; stopMovie(); bar(); still(); };
  addEventListener('beforeunload', (e) => { if (saving) e.preventDefault(); });
  function bar() { const total = V?.total || 0; $('#time').textContent = `${clock(at)} / ${clock(total)}`; $('#seek').value = total ? 1000 * at / total : 0; }
  function follow() { const i = V.scenes.findLastIndex((s) => s.at <= at + .01); if (i >= 0 && i !== sel) { sel = i; $$('.shot').forEach((b, k) => b.classList.toggle('on', k === sel)); if (!document.activeElement?.closest('#side')) side(); } }
  $('#seek').oninput = (e) => { if (!V) return; at = V.total * e.target.value / 1000; if (playing) movie.currentTime = at; else still(); bar(); follow(); };
  $('#play').onclick = play;

  // ---------------------------------------------------------------- scenes on the line
  let dragged = null;
  function line() {
    const box = $('#line'); box.textContent = ''; if (!V) return;
    V.scenes.forEach((s, i) => {
      const b = el('button', 'shot' + (i === sel ? ' on' : ''), el('em', '', s.length.toFixed(1) + 's'), el('span', '', s.text || s.title || nice(s.kind)));
      b.style.width = Math.max(70, Math.min(260, s.length * 26)) + 'px'; b.draggable = true; b.setAttribute('aria-label', `Scene ${i + 1}`);
      if (s.kind === 'photo') b.style.backgroundImage = `url("${url(s.file, true)}")`; else if (s.kind === 'clip') b.style.backgroundImage = `url("/api/video/${V.slug}/frame?t=${(s.at + s.length / 2).toFixed(2)}&v=${V.changed}")`;
      b.onclick = () => { sel = i; at = s.at + Math.min(.9, s.length / 2); stopMovie(); line(); side(); bar(); still(); };
      b.ondragstart = () => { dragged = i; }; b.ondragover = (e) => { if (dragged !== null) { e.preventDefault(); b.classList.add('over'); } }; b.ondragleave = () => b.classList.remove('over');
      b.ondrop = (e) => { if (dragged === null) return; e.preventDefault(); e.stopPropagation(); const [m] = V.scenes.splice(dragged, 1); V.scenes.splice(dragged < i ? i - 1 : i, 0, m); sel = V.scenes.indexOf(m); dragged = null; save(); };
      b.ondragend = () => { dragged = null; }; box.append(b);
    });
    const add = el('button', 'shot add', '+'); add.title = 'Add a scene'; add.setAttribute('aria-label', 'Add a scene');
    add.onclick = () => { V.scenes.splice(sel + 1, 0, { id: '', kind: 'title', title: 'New scene', text: '', at: 0, length: 2.4 }); sel = Math.min(sel + 1, V.scenes.length - 1); save(); setTimeout(side, 500); }; box.append(add);
  }

  // ---------------------------------------------------------------- the right side
  const field = (label, input, hint) => el('label', 'f', el('span', '', el('b', '', label)), input, hint ? el('small', '', hint) : null);
  function select(values, value, change) { const s = el('select'); for (const v of values) s.add(new Option(v === '' ? 'Same as video' : nice(v), v)); s.value = value; s.onchange = () => change(s.value); return s; }
  function text(value, change, rows, wait = 900) { const t = el(rows ? 'textarea' : 'input'); if (rows) t.rows = rows; else t.type = 'text'; t.value = value || ''; t.oninput = () => change(t.value, wait); return t; }
  function range(value, min, max, step, change, show) { const r = el('input'), out = el('small', '', show(value)); Object.assign(r, { type: 'range', min, max, step, value }); r.oninput = () => { out.textContent = show(+r.value); }; r.onchange = () => change(+r.value); return el('div', '', r, out); }
  const tick = (label, on, change) => { const i = el('input'); i.type = 'checkbox'; i.checked = on; i.onchange = () => change(i.checked); return el('label', 'tick', i, label); };
  const btn = (label, fn, cls = 'ghost') => { const b = el('button', cls, label); b.type = 'button'; b.onclick = fn; return b; };

  function side() {
    const box = $('#scene'); box.textContent = ''; const s = V?.scenes[sel];
    if (!s) box.append(el('p', 'empty', V ? 'Drop photos, clips or music on the picture, or press + to add a scene.' : 'Open a video first.'));
    else {
      box.append(field(s.spoken ? 'Heard in the clip' : 'What is said', s.spoken ? el('small', '', s.spoken.map((w) => w[0]).join(' ')) : text(s.text, (v, w) => scene({ text: v }, w), 5), s.spoken ? '' : 'Captions follow the voice. Empty means nobody speaks here.'));
      box.append(field('Big text', text(s.title, (v, w) => scene({ title: v }, w))));
      box.append(el('div', 'f', el('span', '', el('b', '', 'Picture')), el('div', 'media', btn('Find a photo', () => findPhoto()), btn('Mine', () => pickFile('scene')))));
      if (s.kind === 'photo') box.append(el('div', 'pair', field('Movement', select(opts.moves, s.move, (v) => scene({ move: v }))), field('Size', select(['fill', 'whole'], s.fit, (v) => scene({ fit: v })))));
      if (s.kind === 'clip') box.append(field('Start in the clip', range(s.start, 0, Math.max(60, Math.ceil(s.start + 30)), .1, (v) => scene({ start: v }), (v) => v.toFixed(1) + ' s')), el('div', 'pair', field('Size', select(['fill', 'whole'], s.fit, (v) => scene({ fit: v }))), field('Speed', range(s.speed, .25, 3, .25, (v) => scene({ speed: v }), (v) => v + 'x'))), field('Sound of the clip', range(s.volume, 0, 2, .05, (v) => scene({ volume: v }), (v) => Math.round(v * 100) + '%')));
      box.append(field('At least this long', range(s.seconds, 0, 30, .1, (v) => scene({ seconds: v }), (v) => (v ? v.toFixed(1) + ' s' : 'As long as the voice needs'))));
      box.append(el('div', 'pair', field('Colours', select(['', ...opts.looks], s.look, (v) => scene({ look: v }))), field('How it starts', select(['', ...opts.cuts], s.cut, (v) => scene({ cut: v })))));
      box.append(el('div', 'tools', btn('Copy', () => { V.scenes.splice(sel + 1, 0, { ...s, id: '' }); sel++; save(); }), btn('Earlier', () => { if (sel) { const [m] = V.scenes.splice(sel, 1); V.scenes.splice(--sel, 0, m); save(); } }), btn('Later', () => { if (sel < V.scenes.length - 1) { const [m] = V.scenes.splice(sel, 1); V.scenes.splice(++sel, 0, m); save(); } }), btn('Remove', () => { V.scenes.splice(sel, 1); save(); setTimeout(side, 400); })));
    }
    const f = $('#film'); f.textContent = ''; if (!V) return;
    const moods = el('div', 'moods');
    for (const m of opts.music) { const row = el('div', V.music === m && !V.song ? 'on' : '', btn(nice(m), () => set({ music: m, song: '' }), '')); if (m !== 'none') { const p = btn('▶', () => sample(m), ''); p.setAttribute('aria-label', 'Listen to ' + m); row.append(p); } moods.append(row); }
    f.append(el('div', 'f', el('span', '', el('b', '', "Music, made by Nasko")), moods, el('small', '', V.song ? 'Now playing: ' + V.song.split('/').pop() : 'Every piece is new and free to use.')), el('div', 'media', btn('Compose another', () => set({ music_seed: Math.floor(Math.random() * 9999) + 1, song: '' })), btn('My own song', () => pickFile('song'))),
      field('Loudness of the music', range(V.music_volume, 0, 1, .05, (v) => set({ music_volume: v }), (v) => Math.round(v * 100) + '%')),
      tick('A voice reads the text', V.voice_on, (v) => set({ voice_on: v })), field('Voice', select(opts.voices, V.voice, (v) => set({ voice: v }))), field('How he speaks', text(V.voice_style, (v, w) => { V.voice_style = v; save(w); }, 0, 1400), 'For example: excited, calm, like a sports reporter'),
      el('div', 'pair', field('Captions', select(opts.captions, V.captions, (v) => set({ captions: v }))), field('Place', select(['top', 'middle', 'bottom'], V.caption_place, (v) => set({ caption_place: v })))),
      el('div', 'pair', field('Colours', select(opts.looks, V.look, (v) => set({ look: v }))), field('Between scenes', select(opts.cuts, V.cut, (v) => set({ cut: v })))));
    const c = el('input'); c.type = 'color'; c.value = V.accent; c.onchange = () => set({ accent: c.value }); f.append(field('Colour of the spoken word', c));
    if (V.credits?.length) f.append(el('div', 'f', el('span', '', el('b', '', 'Photos by')), el('ul', 'credits', ...V.credits.map((x) => el('li', '', `${x.title}, ${x.author}, ${x.license}`))), btn('Copy for the description', () => navigator.clipboard.writeText(V.credits.map((x) => `${x.title}, ${x.author}, ${x.license}, ${x.source}`).join('\n')).then(() => toast('Copied.')))));
    f.append(el('div', 'tools', btn('Open folder', () => tool('video_studio', { action: 'folder', name: V.slug })), btn('Delete video', remove)));
  }
  const player = new Audio(); let sampling = '';
  function sample(m) { if (sampling === m && !player.paused) { player.pause(); return; } sampling = m; player.src = `/api/video/sample/${m}?seed=${V.music_seed}`; player.play().catch(() => {}); }
  $$('#side .tabs button').forEach((b) => { b.onclick = () => { $$('#side .tabs button').forEach((x) => x.setAttribute('aria-selected', x === b)); $('#scene').hidden = b.dataset.t !== 'scene'; $('#film').hidden = b.dataset.t !== 'film'; }; });
  function remove() { const d = $('#sure'); $('p', d).textContent = `"${V.title}" goes to the recycle bin.`; d.showModal(); $$('button', d).forEach((b) => { b.onclick = async () => { d.close(); if (b.value === 'yes') { const r = await tool('video_studio', { action: 'delete', name: V.slug }); if (r.error) toast(r.error, true); else { V = null; paint(); shelf(); } } }; }); }

  function paint() {
    const has = !!V; $('#title').disabled = !has; $('#title').value = V?.title || ''; document.title = (V ? V.title + ' · ' : '') + 'Nasko Video Studio';
    $$('#formats button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.f === V?.format)); $('#screen').classList.toggle('wide', V?.format === 'wide');
    $('#undo').disabled = !V?.can_undo; $('#export').disabled = $('#play').disabled = !V?.scenes.length; $('#play2').hidden = !V?.done; $('#blankNote').hidden = !!V?.scenes.length;
    if (!V?.scenes.length) $('#still').hidden = true;
    $$('.vid').forEach((b, i) => b.classList.toggle('on', list[i]?.slug === V?.slug));
    stopMovie(); line(); side(); bar(); if (V?.warning && V.scenes.some((s) => s.text) && V.voice_on && !/isn't made/.test(V.warning)) state(V.warning, 'bad'); else if (V?.done) state(V.done.at >= V.changed ? 'Video is up to date' : 'Changed since the last video', V.done.at >= V.changed ? 'good' : ''); else state('');
  }

  // ---------------------------------------------------------------- photos, files
  function findPhoto() { const d = $('#photoDlg'); $('#photoQ').value = V.scenes[sel]?.wish || ''; $('#photoGrid').textContent = ''; d.showModal(); if ($('#photoQ').value) $('#photoForm').requestSubmit(); }
  $('#photoForm').onsubmit = async (e) => {
    e.preventDefault(); const q = $('#photoQ').value.trim(), g = $('#photoGrid'); if (!q) return; g.textContent = ''; g.append(el('p', '', 'Looking for free photos...'));
    let r; try { r = await api(`/${V.slug}/photos?q=${encodeURIComponent(q)}`); } catch { g.textContent = ''; return; }
    g.textContent = ''; if (!r.photos.length) g.append(el('p', '', 'Nothing found. Try the English name, or fewer words.'));
    for (const p of r.photos) { const b = el('button', '', el('span', '', p.title)); b.type = 'button'; b.style.backgroundImage = `url("${p.small.replace(/"/g, '%22')}")`; b.title = `${p.author}, ${p.license}`; b.onclick = async () => { b.disabled = true; try { const got = await api(`/${V.slug}/photo`, 'POST', { key: p.key }); $('#photoDlg').close(); scene({ kind: 'photo', file: got.file, wish: q }); } catch { b.disabled = false; } }; g.append(b); }
  };
  $('#photoNo').onclick = () => $('#photoDlg').close(); $('#photoOwn').onclick = () => { $('#photoDlg').close(); pickFile('scene'); };
  function pickFile(where) { uploadTo = where; $('#file').multiple = where === 'new'; $('#file').accept = where === 'song' ? 'audio/*' : 'image/*,video/*' + (where === 'new' ? ',audio/*' : ''); $('#file').value = ''; $('#file').click(); }
  $('#file').onchange = (e) => upload([...e.target.files], uploadTo);
  async function upload(files, where) {
    if (!V) take(await api('', 'POST', { title: 'My video' }));
    for (const f of files) {
      state(`Copying ${f.name}`); const r = await fetch(`/api/video/${V.slug}/upload?filename=${encodeURIComponent(f.name)}`, { method: 'POST', body: f }), d = await r.json().catch(() => ({ error: "That didn't work." }));
      if (d.error) { toast(d.error, true); continue; }
      if (d.kind === 'song') Object.assign(V, { song: d.file, song_start: 0 });
      else if (where === 'scene' && V.scenes[sel]) Object.assign(V.scenes[sel], { kind: d.kind, file: d.file, start: 0, ...(d.kind === 'clip' && !V.scenes[sel].text ? { seconds: Math.min(d.seconds, 60) } : {}) });
      else V.scenes.push({ id: '', kind: d.kind, file: d.file, text: '', title: '', at: 0, length: 3, seconds: d.kind === 'clip' ? Math.min(d.seconds, 60) : 0, move: opts.moves[V.scenes.length % 4] });
    }
    save(); setTimeout(() => { paint(); still(); shelf(); }, 700);
  }
  ['dragenter', 'dragover'].forEach((t) => addEventListener(t, (e) => { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); document.body.classList.add('drop'); } }));
  ['dragleave', 'drop'].forEach((t) => addEventListener(t, (e) => { if (t === 'drop' || !e.relatedTarget) document.body.classList.remove('drop'); }));
  addEventListener('drop', (e) => { if (e.dataTransfer?.files.length) { e.preventDefault(); upload([...e.dataTransfer.files], 'new'); } });

  // ---------------------------------------------------------------- making it
  function working(text, percent, title) { const w = $('#work'); w.hidden = false; $('b', w).textContent = title || 'Working'; $('span', w).textContent = text; $('.gbar i', w).style.width = percent + '%'; }
  $('#work button').onclick = () => V && api(`/${V.slug}/stop`, 'POST', {});
  $('#export').onclick = async () => { if (saving) { setTimeout($('#export').onclick, 300); return; } afterRender = null; await api(`/${V.slug}/render`, 'POST', {}); working('Getting ready', 1, 'Making the video'); };
  $('#play2').onclick = async () => { const r = await tool('video_studio', { action: 'play', name: V.slug }); if (r.error) toast(r.error, true); };
  $('#undo').onclick = async () => { if (V) { take(await api(`/${V.slug}/undo`, 'POST', {})); paint(); still(); } };
  $('#title').onchange = (e) => set({ title: e.target.value || 'Video' });
  $('#menu').onclick = () => { if (innerWidth > 1100) document.body.classList.toggle('noshelf'); else document.body.classList.toggle('shelf'); };
  $('#idea').onsubmit = async (e) => {
    e.preventDefault(); const t = $('#ideaText').value.trim(); if (!t) return; const b = $('#idea button'); b.disabled = true; b.textContent = 'Nasko is working'; working('Writing the script', 3, 'A new video');
    const r = await tool('make_video', { request: t, seconds: +$('#ideaLen').value, format: $('#ideaFmt').value }); b.disabled = false; b.textContent = 'Create it'; $('#work').hidden = true;
    if (r.error) { toast(r.error, true); return; } $('#ideaText').value = ''; await open(r.video); if (r.tell_the_user) toast(r.tell_the_user, true);
  };
  $('#blank').onclick = async () => { take(await api('', 'POST', { title: 'New video' })); paint(); shelf(); };
  $('#montage').onclick = async () => { working('Looking through your clips', 3, 'Montage'); const r = await tool('auto_montage', {}); $('#work').hidden = true; if (r.error) toast(r.error, true); else open(r.video); };
  $('#ask').onsubmit = async (e) => { e.preventDefault(); const w = $('#wish').value.trim(); if (!w || !V) return; $('#wish').value = ''; working('Thinking about it', 4, 'Changing it'); const r = await tool('edit_video', { change: w, name: V.slug }); $('#work').hidden = true; if (r.error) toast(r.error, true); else if (r.not_possible) toast('Not possible: ' + r.not_possible.join('; '), true); await open(V.slug); };
  addEventListener('keydown', (e) => { const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && document.activeElement.type !== 'range'; if (typing || $('dialog[open]')) return; if (e.code === 'Space') { e.preventDefault(); play(); } if ((e.ctrlKey || e.metaKey) && e.key === 'z') { e.preventDefault(); $('#undo').click(); } });

  // news about the work: from the main window when we sit inside it, else asked for
  setInterval(async () => {
    if ($('#work').hidden || !V) return; let j; try { j = (await (await fetch('/api/video/' + V.slug)).json()); } catch { return; }
    if (j.job?.on) working(j.job.kind === 'preview' ? 'Making a quick preview' : 'Drawing the pictures', j.job.percent || 3, j.job.kind === 'preview' ? 'Preview' : 'Making the video');
    else if (j.job?.kind && !$('#idea button').disabled) { $('#work').hidden = true; if (j.job.error) { toast(j.job.error, true); afterRender = null; } take(j); paint(); const f = afterRender; afterRender = null; if (f && V.preview) f(); else { still(); shelf(); if (!j.job.error && j.job.kind === 'export') toast('Your video is ready.'); } }
  }, 900);
  addEventListener('message', (e) => { if (e.origin === location.origin && e.data?.open) open(e.data.open); });

  shelf().then(() => { const v = new URLSearchParams(location.search).get('v') || list[0]?.slug; if (v) open(v); else paint(); });
})();
