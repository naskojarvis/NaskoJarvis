// What Nasko makes: the progress card, the live preview beside the chat, and the project gallery.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const ui = window.NaskoUI, KIND = { presentation: 'Presentation', page: 'Page', app: 'App' };
  const run = async (name, args) => { try { return await (await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, args }) })).json(); } catch { return { error: "Can't reach Nasko." }; } };
  let projects = [], open = null;

  // ---------------------------------------------------------------- progress
  const card = $('#building');
  let hide = 0;
  function progress(m) {
    clearTimeout(hide);
    card.hidden = false; card.className = 'building' + (m.done ? (m.ok ? ' good' : ' bad') : '');
    $('b', card).textContent = m.title; $('span', card).textContent = m.text;
    $('.gbar i', card).style.width = m.percent + '%';
    if (m.done) hide = setTimeout(() => { card.hidden = true; }, m.ok ? 5000 : 12000);
    if (open && m.slug === open) state(m.done ? (m.ok ? 'ok' : 'bad') : 'busy', m.text);
    if (m.done && m.slug) { load().then(() => show(m.slug)); }
  }

  // ---------------------------------------------------------------- preview
  const pane = $('#preview'), frame = $('#previewFrame');
  function state(kind, text) { const s = $('#previewState'); s.className = kind; s.textContent = text; s.title = text; }
  function show(slug, title) {
    const p = projects.find((x) => x.slug === slug) || { slug, title: title || slug };
    open = slug; pane.hidden = false; document.body.classList.add('previewing');
    $('#previewTitle').textContent = p.title;
    state(p.ok ? 'ok' : p.problems?.length ? 'bad' : '', p.ok ? 'Tested, works' : p.problems?.length ? p.problems[0] : 'Not tested');
    frame.src = `/preview/${encodeURIComponent(slug)}/${encodeURIComponent(p.file || 'index.html')}?t=${Date.now()}`;
    $('#previewOlder').disabled = !(p.versions > 1);
  }
  function close() { open = null; drop(); $('#previewSaveAs').hidden = true; pane.hidden = true; frame.src = 'about:blank'; document.body.classList.remove('previewing'); }
  let part = null;
  const drop = () => { part = null; $('#picked').hidden = true; $('#previewPick').setAttribute('aria-pressed', 'false'); $('#previewWish').placeholder = "What should change? For example: bigger photos, or it still doesn't work"; };
  $('#previewPick').onclick = (e) => { const on = e.currentTarget.getAttribute('aria-pressed') !== 'true'; drop(); e.currentTarget.setAttribute('aria-pressed', on); frame.contentWindow.postMessage({ nasko: 'pick', on }, '*'); };
  $('#picked').onclick = drop;
  addEventListener('message', (e) => {
    if (e.source === frame.contentWindow && e.data?.nasko === 'photos' && Array.isArray(e.data.files) && projects.find((x) => x.slug === open)?.title === 'Photo cleaner') {
      run('photo_cleaner', { action: 'remove', files: e.data.files.filter((f) => typeof f === 'string').slice(0, 300) }).then((r) => ui.toast(r.error || r.result, r.error ? 'err' : '')); return;
    }
    if (e.source !== frame.contentWindow || e.data?.nasko !== 'picked' || typeof e.data.selector !== 'string') return;
    drop(); part = e.data; const img = part.tag === 'img';
    $('#picked').textContent = (img ? 'This photo' : `"${String(part.text).slice(0, 26) || 'This part'}"`) + '  ×'; $('#picked').hidden = false;
    $('#previewWish').placeholder = img ? 'Which photo do you want here?' : 'What should be different here?'; $('#previewWish').focus();
  });
  $('#previewSave').onclick = () => { $('#previewSaveAs').hidden = !$('#previewSaveAs').hidden; };
  $('#previewSaveAs').onclick = async (e) => { const to = e.target.dataset.to; if (!to) return; $('#previewSaveAs').hidden = true; state('busy', 'Saving'); const r = await run('export_project', { to, path: open }); if (r.error) { ui.toast(r.error, 'err'); state('bad', r.error); } else { ui.toast('Saved and opened: ' + r.saved.split(/[\\/]/).pop()); state('ok', 'Saved next to the page'); } };
  $('#previewClose').onclick = close;
  $('#previewReload').onclick = () => { if (open) show(open); };
  $('#previewOpen').onclick = async () => { const r = await run('my_projects', { action: 'open', name: open }); if (r.error) ui.toast(r.error, 'err'); };
  $('#previewPhone').onclick = (e) => { const on = pane.classList.toggle('phone'); e.currentTarget.setAttribute('aria-pressed', on); };
  $('#previewOlder').onclick = async () => { const r = await run('my_projects', { action: 'restore', name: open, version: 2 }); if (r.error) ui.toast(r.error, 'err'); };
  $('#previewFix').onsubmit = async (e) => {
    e.preventDefault();
    const box = $('#previewWish'), wish = box.value.trim(), slug = open; if (!wish || !slug) return;
    box.value = ''; box.disabled = $('#previewFix button').disabled = true; state('busy', 'Working on it');
    const one = part; drop();
    const r = one ? await run('change_part', { path: slug, selector: one.selector, wish }) : await run('fix_page', { path: slug, problem: wish });
    box.disabled = $('#previewFix button').disabled = false;
    if (r.error) { state('bad', r.error); ui.toast(r.error, 'err'); }
  };
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && open && !$('dialog[open]')) close(); });

  // ---------------------------------------------------------------- gallery
  async function load() {
    try { projects = await (await fetch('/api/projects')).json(); } catch { return; }
    const box = $('#gallery'); box.textContent = '';
    if (!projects.length) {
      box.append(el('p', 'empty', 'Pages, presentations and small apps you ask for are kept here. Try one:'));
      for (const t of ['Make a presentation about Plovdiv with photos', 'Build me a snake game', 'Make a web page about my favourite game']) { const b = el('button', 'idea', t); b.onclick = () => ui.say(t); box.append(b); }
      return;
    }
    for (const p of projects) {
      const b = el('button', 'project'), pic = el('div', 'thumb');
      if (p.thumb) { const i = document.createElement('img'); i.src = `/preview/${encodeURIComponent(p.slug)}/thumb.jpg?t=${Math.round(p.changed)}`; i.alt = ''; i.loading = 'lazy'; pic.append(i); }
      b.append(pic, el('b', '', p.title), el('span', p.ok ? '' : 'warn', `${KIND[p.kind] || 'Page'}${p.ok ? '' : p.problems?.length ? ', needs a fix' : ', not tested'}${p.link ? ', online' : ''}`));
      b.onclick = () => show(p.slug); box.append(b);
    }
  }

  window.addEventListener('nasko', ({ detail: m }) => {
    if (m.type === 'build') progress(m);
    if (m.type === 'preview') load().then(() => show(m.slug, m.title));
    if (m.type === 'tool' && m.name === 'my_projects' && m.status === 'done') load();
  });
  $('[data-tab="projects"]').addEventListener('click', load);
  load();

  // ---------------------------------------------------------------- calm view: only him
  const calm = (on) => { document.body.classList.toggle('calm', on); ui.store.set('calm', on); window.dispatchEvent(new Event('resize')); };
  $('#calmBtn').onclick = () => calm(!document.body.classList.contains('calm'));
  $('#hud').addEventListener('dblclick', () => calm(!document.body.classList.contains('calm')));
  if (ui.store.get('calm', false)) calm(true);

  // ---------------------------------------------------------------- your own colour
  const pick = $('#accentSel');
  function accent(hex) {
    const root = document.documentElement.style;
    if (!hex) { for (const k of ['--ice', '--ice-rgb', '--ice-deep', '--on-ice']) root.removeProperty(k); return; }
    const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    root.setProperty('--ice', hex); root.setProperty('--ice-rgb', c.join(',')); root.setProperty('--ice-deep', `rgb(${c.map((v) => Math.round(v * 0.62)).join(',')})`);
    root.setProperty('--on-ice', c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114 > 140 ? '#0a0a0c' : '#ffffff');
  }
  const paint = (hex) => { accent(hex); pick.value = hex || '#e4e9f1'; ui.repaint(); };
  pick.oninput = () => { ui.store.set('accent', pick.value); paint(pick.value); };
  $('#accentReset').onclick = () => { ui.store.set('accent', ''); paint(''); };
  if (ui.store.get('accent', '')) paint(ui.store.get('accent', ''));
})();
