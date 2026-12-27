// The rest of the main window: today's plan, quick switches, the tool browser and the Ctrl+K search.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const icon = (d) => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'line-icon'); const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', d); s.append(p); return s; };
  const ui = window.NaskoUI;
  const words = (name) => name.replace(/_/g, ' ');
  let tools = [];

  // ---------------------------------------------------------------- running a tool
  async function run(name, args = {}) {
    try {
      const r = await fetch('/api/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, args }) });
      return await r.json();
    } catch { return { error: "Can't reach Nasko." }; }
  }
  const readable = (res) => {
    const v = res.error ?? res.result ?? res;
    if (typeof v === 'string') return v;
    return Object.entries(v).map(([k, x]) => `${words(k)}:\n${Array.isArray(x) ? x.map((i) => '  ' + (typeof i === 'object' ? JSON.stringify(i) : i)).join('\n') : typeof x === 'object' && x ? JSON.stringify(x, null, 1) : '  ' + x}`).join('\n\n');
  };

  function toolWindow(t) {
    const f = window.NaskoWindows.custom(words(t.name).replace(/^./, (c) => c.toUpperCase()), null, [460, Math.min(560, 270 + t.args.length * 62)]);
    f.body.append(el('p', 'toolabout', t.about));
    if (!t.on) { f.body.append(el('p', 'toolabout warn', 'This one needs setting up first. The steps are in the README.')); }
    const form = el('form', 'toolform');
    for (const a of t.args) {
      const row = el('label', 'field'); row.append(el('span', '', words(a.name) + (a.needed ? '' : ' (optional)')));
      const input = document.createElement('input');
      input.name = a.name; input.dataset.type = a.type; input.required = a.needed && a.type !== 'BOOLEAN';
      if (a.type === 'BOOLEAN') { input.type = 'checkbox'; row.classList.add('tick'); } else { input.type = a.type === 'INTEGER' || a.type === 'NUMBER' ? 'number' : 'text'; input.step = 'any'; }
      row.append(input);
      if (a.about) row.append(el('small', '', a.about));
      form.append(row);
    }
    const out = el('pre', 'toolout'); out.hidden = true;
    const go = el('button', 'primary', t.asks ? 'Run (asks first)' : 'Run'); go.type = 'submit'; go.disabled = !t.on;
    form.append(go); f.body.append(form, out);
    form.onsubmit = async (e) => {
      e.preventDefault();
      const args = {};
      for (const i of $$('input', form)) {
        if (i.type === 'checkbox') args[i.name] = i.checked;
        else if (i.value !== '') args[i.name] = i.dataset.type === 'ARRAY' ? i.value.split(',').map((x) => x.trim()) : i.type === 'number' ? Number(i.value) : i.value;
      }
      go.disabled = true; go.textContent = 'Working...'; out.hidden = false; out.className = 'toolout'; out.textContent = '';
      const res = await run(t.name, args);
      out.textContent = readable(res); out.scrollIntoView({ block: 'nearest' }); out.classList.toggle('bad', 'error' in res);
      go.disabled = false; go.textContent = 'Run again';
    };
    $('input', form)?.focus();
  }

  // ---------------------------------------------------------------- tool browser
  const catName = (c) => (ui.abilities[c] || [c.replace(/^./, (x) => x.toUpperCase())])[0];
  function match(list, q) {
    const parts = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!parts.length) return list;
    return list.map((t) => { const n = words(t.name), all = `${n} ${t.about} ${catName(t.category)}`.toLowerCase(); return [parts.every((p) => all.includes(p)) ? parts.reduce((s, p) => s + (n.startsWith(p) ? 4 : n.includes(p) ? 3 : 1), 0) : 0, t]; })
      .filter(([s]) => s).sort((a, b) => b[0] - a[0]).map(([, t]) => t);
  }
  function drawTools() {
    const q = $('#toolSearch').value.trim(), box = $('#toolList'); box.textContent = '';
    const row = (t) => { const b = el('button', 'tool' + (t.on ? '' : ' off')); b.append(el('b', '', words(t.name)), el('span', '', t.on ? t.about.split(/[.(]/)[0] : 'Needs setup')); b.onclick = () => toolWindow(t); return b; };
    if (q) { const hits = match(tools, q); box.append(...hits.slice(0, 60).map(row)); if (!hits.length) box.append(el('p', 'empty', 'No tool like that. Ask Nasko: he may know another way, or make one.')); return; }
    const groups = new Map();
    for (const t of tools) { if (!groups.has(t.category)) groups.set(t.category, []); groups.get(t.category).push(t); }
    for (const [c, list] of [...groups].sort((a, b) => catName(a[0]).localeCompare(catName(b[0])))) {
      const d = el('details'), s = el('summary', '', catName(c)); s.append(el('em', '', String(list.length))); d.append(s, ...list.map(row)); box.append(d);
    }
  }
  $('#toolSearch').oninput = drawTools;
  const loadTools = () => fetch('/api/tools').then((r) => r.json()).then((t) => { tools = t; $('#toolSearch').placeholder = `Search ${t.length} tools`; drawTools(); }).catch(() => {});

  $$('.tabs button').forEach((b) => { b.onclick = () => {
    $$('.tabs button').forEach((x) => x.setAttribute('aria-selected', x === b));
    $$('.tabview').forEach((v) => { v.hidden = v.dataset.view !== b.dataset.tab; });
  }; });

  // ---------------------------------------------------------------- quick switches
  const on = {};
  const SWITCHES = [
    ['watching', 'Watch screen', 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z', () => ['watch_screen', { action: on.watching ? 'stop' : 'start' }]],
    ['game', 'Game mode', 'M7 8h10a5 5 0 0 1 5 5v1a3 3 0 0 1-5.4 1.8L15.5 14h-7l-1.1 1.8A3 3 0 0 1 2 14v-1a5 5 0 0 1 5-5zM7 10.5v3M5.5 12h3', () => ['game_mode', { action: on.game ? 'off' : 'on' }]],
    ['clip', 'Clip that', 'M4 6h12v12H4zM16 10l5-3v10l-5-3', () => ['clip_that', {}]],
    ['captions', 'Captions', 'M3 5h18v14H3zM7 11h4M7 15h8M14 11h3', () => ['live_captions', { action: on.captions ? 'stop' : 'start' }]],
    ['focus', 'Focus', 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2', () => ['focus_mode', { action: on.focus ? 'stop' : 'start' }]],
  ];
  for (const [key, label, path, call] of SWITCHES) {
    const b = el('button'); b.dataset.k = key; b.append(icon(path), el('span', '', label)); $('#switches').append(b);
    b.onclick = async () => {
      b.classList.add('busy');
      const res = await run(...call());
      b.classList.remove('busy');
      if (res.error) { ui.toast(res.error, 'err'); return; }
      if (key === 'game' || key === 'captions') flip(key, key === 'game' ? /(Overlay on|Clips on)/.test(res.result || '') : /are on/.test(res.result || ''));
      ui.toast(String(res.result || 'Done.'));
    };
  }
  function flip(key, state) { on[key] = state; const b = $(`#switches [data-k="${key}"]`); if (b && key !== 'clip') { b.classList.toggle('on', state); b.setAttribute('aria-pressed', state); } }

  // ---------------------------------------------------------------- today
  const nice = (m) => m.replace(/^gemini-/, '').replace(/-/g, ' ').replace(/^./, (c) => c.toUpperCase());
  async function today() {
    let d; try { d = await (await fetch('/api/today')).json(); } catch { return; }
    const h = new Date().getHours();
    $('#hello').textContent = h < 5 ? 'Tonight' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
    const plan = $('#plan'); plan.textContent = '';
    for (const e of d.events) { const li = el('li', 'event'); li.append(el('time', '', e.time || 'all day'), el('span', '', e.text)); plan.append(li); }
    for (const t of d.todos) {
      const li = el('li', 'todo'), c = document.createElement('input'), id = 'todo-' + t.id, l = el('label', '', t.text); c.type = 'checkbox'; c.id = id; l.htmlFor = id;
      c.onchange = async () => { li.classList.add('gone'); await run('complete_todo', { item: t.id }); setTimeout(today, 500); };
      li.append(c, l); if (t.due) li.append(el('time', '', t.due.slice(5))); plan.append(li);
    }
    if (!d.events.length && !d.todos.length) plan.append(el('li', 'empty', 'Nothing planned. Say "add milk to my to-do list".'));
    if (d.todo_count > d.todos.length) plan.append(el('li', 'more', `and ${d.todo_count - d.todos.length} more`));
    const box = $('#goalBox'); box.textContent = '';
    for (const g of d.goals) { const p = el('div', 'goal'), bar = el('div', 'gbar'), fill = el('i'); fill.style.width = (100 * g.done / g.of) + '%'; bar.append(fill); p.append(el('b', '', g.text), bar, el('small', '', 'Next: ' + g.next)); box.append(p); }
    if (d.habits.length) {
      const row = el('div', 'habits');
      for (const h of d.habits) { const b = el('button', h.done ? 'done' : '', h.name); b.append(el('em', '', String(h.streak))); b.title = h.done ? `${h.streak} days in a row` : 'Done today? Click.'; b.disabled = h.done; b.onclick = async () => { await run('habits', { action: 'done', name: h.name }); today(); }; row.append(b); }
      box.append(row);
    }
    if (d.level.points) box.append(el('p', 'level', `Level ${d.level.level} ${d.level.title}, ${d.level.to_next_level} points to the next` + (d.level.day_streak > 1 ? `, ${d.level.day_streak} days in a row` : '')));
    const rows = Object.entries(d.usage).sort((a, b) => b[1].calls - a[1].calls), sum = rows.reduce((s, [, r]) => s + r.calls, 0);
    $('#usageTotal').textContent = sum ? `${sum} requests` : '';
    const ul = $('#usageList'); ul.textContent = '';
    for (const [m, r] of rows.slice(0, 4)) { const li = el('li', r.limit ? 'limit' : ''); li.append(el('span', '', nice(m)), el('b', '', r.limit ? 'limit reached' : String(r.calls))); li.title = `${Math.round((r.in + r.out) / 1000)}k tokens`; ul.append(li); }
    if (!rows.length) ul.append(el('li', 'empty', 'No requests yet today.'));
    const bars = $('#usageBars'); bars.textContent = ''; const max = Math.max(1, ...Object.values(d.history));
    if (Object.keys(d.history).length > 1) for (const [day, n] of Object.entries(d.history)) { const i = el('i'); i.style.height = Math.max(6, 100 * n / max) + '%'; i.title = `${day}: ${n}`; bars.append(i); }
    flip('focus', !!d.focus.on); flip('watching', !!d.watching);
  }

  const IDEAS = [['Make a TikTok video about ', 'Make a video...'], ['Show me on my screen how to ', 'Show me how to...'], ['What did I do on the PC today?', 'My day'], ['Make a presentation about ', 'Make a presentation...'], ['Build me a small app: ', 'Build an app...'], ['Which PC games are free right now?', 'Free games'], ['Make room for my game: close what I do not need.', 'Boost my game'], ['Look at my homework through the camera and explain it.', 'Homework help'], ['Why is my PC slow?', 'PC doctor'], ["What's the weather today?", 'Weather'], ['Which of my programs have updates?', 'App updates'], ["What's on my screen right now?", 'Look at my screen'], ["What's in the news today?", 'News'],
    ['What can you do for me? Give me five ideas.', 'Surprise me'], ['How was my week?', 'My week'], ['Clean up temporary files.', 'Clean up'], ['Quiz me.', 'Quiz me']];
  for (const [text, label] of IDEAS) { const b = el('button', '', label); if (label.endsWith('...')) b.onclick = () => { const i = $('#textIn'); i.value = text; i.focus(); }; else b.dataset.say = text; b.title = text; $('#chips').append(b); }

  // ---------------------------------------------------------------- Ctrl+K
  const pal = $('#palette'), palIn = $('#palIn'), palList = $('#palList');
  let items = [], at = 0;
  function openPalette() { if (!pal.open) pal.showModal(); palIn.value = ''; fill(); palIn.focus(); }
  function fill() {
    const q = palIn.value.trim();
    const apps = Object.entries(window.NASKO_APPS).filter(([k, [t]]) => !q || t.toLowerCase().includes(q.toLowerCase()) || k.includes(q.toLowerCase())).slice(0, q ? 4 : 6)
      .map(([k, [t, d]]) => ({ kind: 'App', title: t, sub: '', path: d, go: () => window.NaskoWindows.open(k) }));
    const found = q ? match(tools, q).slice(0, 7).map((t) => ({ kind: t.on ? 'Tool' : 'Needs setup', title: words(t.name), sub: t.about.split(/[.(]/)[0], path: 'M14 6a4 4 0 0 0-5 5l-6 6 3 3 6-6a4 4 0 0 0 5-5l-3 3-3-3 3-3z', go: () => toolWindow(t) })) : [];
    const ask = q ? [{ kind: 'Ask', title: q, sub: 'Send to Nasko', path: 'M4 5h16v11H9l-5 4z', go: () => ui.say(q) }] : [];
    items = q.split(/\s+/).length > 3 ? [...ask, ...found, ...apps] : [...apps, ...found, ...ask];
    at = 0; palList.textContent = '';
    items.forEach((it, i) => { const li = el('li'); li.setAttribute('role', 'option'); const t = el('div'); t.append(el('b', '', it.title), el('span', '', it.sub)); li.append(icon(it.path), t, el('em', '', it.kind)); li.onmousemove = () => mark(i); li.onclick = () => pick(i); palList.append(li); });
    mark(0);
  }
  function mark(i) { at = i; [...palList.children].forEach((li, n) => li.setAttribute('aria-selected', n === i)); palList.children[i]?.scrollIntoView({ block: 'nearest' }); }
  function pick(i) { const it = items[i]; pal.close(); it && it.go(); }
  palIn.oninput = fill;
  palIn.onkeydown = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); mark(Math.min(items.length - 1, at + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); mark(Math.max(0, at - 1)); }
    else if (e.key === 'Enter') { e.preventDefault(); pick(at); }
  };
  pal.addEventListener('click', (e) => { if (e.target === pal) pal.close(); });
  $('#findBtn').onclick = openPalette;
  document.addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); } });

  // ---------------------------------------------------------------- live updates
  let soon = 0;
  const refreshSoon = () => { clearTimeout(soon); soon = setTimeout(today, 700); };
  window.addEventListener('nasko', ({ detail: m }) => {
    if (m.type === 'watching') flip('watching', m.on);
    if (m.type === 'focus') flip('focus', m.on);
    if (['data_changed', 'turn_end', 'chat', 'level', 'task_done'].includes(m.type)) refreshSoon();
    if (m.type === 'tool' && m.name === 'make_tool' && m.status === 'done') loadTools();
  });
  loadTools(); today(); setInterval(today, 60000);
})();
