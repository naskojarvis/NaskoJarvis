// Nasko's Room: what he is doing, how his games go, what he learned, how healthy he is, and his settings.
(() => {
  const $ = (s) => document.querySelector(s), pane = $('#pane');
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== '')); return e; };
  try { document.documentElement.dataset.theme = JSON.parse(localStorage.getItem('nasko.theme')) || 'arc'; } catch { document.documentElement.dataset.theme = 'arc'; }
  const get = async (p) => (await fetch('/api/room' + p)).json();
  const post = async (p, b) => { const r = await (await fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) })).json(); if (r.error) say(r.error); return r; };
  const run = (name, args = {}) => post('/api/run', { name, args });
  const say = (t) => { const m = $('#msg'); m.textContent = t; m.hidden = false; clearTimeout(say.t); say.t = setTimeout(() => { m.hidden = true; }, 5000); };
  const button = (label, fn, cls = 'second') => { const b = el('button', cls, label); b.onclick = async () => { b.disabled = true; try { await fn(b); } finally { b.disabled = false; } }; return b; };
  const when = (s) => { const d = new Date(s * 1000), t = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); return d.toDateString() === new Date().toDateString() ? t : d.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ', ' + t; };
  const names = (n) => n.replace(/_/g, ' ');
  let tab = 'now', timer = 0, turn = 0;

  // ---------------------------------------------------------------- now
  async function now() {
    const mine = ++turn; pane.textContent = ''; const title = el('h1'), sub = el('p', 'soft'), img = el('img'), cap = el('em'), none = el('div', 'none'), eye = el('div', 'eye', img, none, cap), side = el('div', 'now'), nums = el('div', 'nums'), extra = el('div'); img.alt = 'What Nasko sees in the game'; img.hidden = cap.hidden = true;
    none.append(el('p', '', 'He isn\'t playing right now. Open a game and say "play this for me", or let him play in his own browser.'), el('div', 'acts2', button('Let him practise', async () => { const r = await run('play_for_me', { own_browser: true, minutes: 10, game: 'training' }); say(r.error || r.result); }, 'main'), button('Play his newest build', async () => { const r = await run('play_for_me', { own_browser: true, minutes: 10 }); say(r.error || r.result); })));
    pane.append(title, sub, el('div', 'view', eye, side), nums, extra);
    async function step() {
      if (mine !== turn) return; let d; try { d = await get(''); } catch { title.textContent = 'Nasko is off'; timer = setTimeout(step, 3000); return; } if (mine !== turn) return; const p = d.play, c = d.coach;
      title.textContent = p.playing ? `Nasko plays ${p.game}` : c.playing ? `Nasko coaches you in ${c.game}` : d.minecraft.on ? 'Nasko is in Minecraft' : 'Nasko has time for you'; sub.textContent = p.playing ? (p.paused ? `He waits: ${p.paused}.` : `For ${p.minutes} minutes, ${p.own_browser ? 'in his own browser' : 'on your screen. F10 stops him'}.`) : d.light.on ? 'Light mode is on: he makes room for your game.' : '';
      none.hidden = p.playing; img.hidden = cap.hidden = !p.playing; none.style.display = p.playing ? 'none' : ''; if (p.playing) { const n = new Image(); n.onload = () => { img.src = n.src; }; n.src = '/api/room/eye.jpg?' + Date.now(); cap.textContent = p.saw || 'Looking around...'; }
      side.textContent = ''; if (p.playing) { const bar = el('i'); bar.style.width = p.progress + '%'; side.append(el('dl', '', el('div', '', el('dt', '', 'Goal'), el('dd', '', p.goal)), el('div', '', el('dt', '', 'His plan'), el('dd', '', p.plan)), el('div', '', el('dt', '', 'Doing'), el('dd', '', p.doing || 'thinking')), el('div', '', el('dt', '', `Progress ${p.progress}%, best ${p.best}%`), el('div', 'bar2', bar)), el('div', '', el('dt', '', 'Decisions and deaths'), el('dd', '', `${p.steps} and ${p.deaths}`))), el('div', 'acts2', button('Stop', async () => { await run('play_for_me', { action: 'stop' }); }, 'main'))); }
      else { side.append(el('h2', '', 'Last checks of his work')); side.lastChild.style.marginTop = 0; const l = el('ul', 'list'); for (const x of d.checks.last.slice(0, 7)) l.append(el('li', '', el('i', 'dot' + (x.ok ? '' : ' bad')), el('span', '', x.text))); side.append(d.checks.last.length ? l : el('p', 'soft', 'After each job he looks whether it really worked. The results show up here.')); }
      nums.textContent = ''; for (const [n, t] of [[d.checks.checked ? Math.round(d.checks.right / d.checks.checked * 100) + '%' : '–', `of ${d.checks.checked} jobs right this week`], [d.ram_mb + ' MB', 'memory he uses'], [Math.round(d.pc_ram) + '%', 'memory in use on your PC']]) nums.append(el('div', '', el('b', '', String(n)), el('span', '', t)));
      extra.textContent = ''; if (d.minecraft.on && d.minecraft.state) { const s = d.minecraft.state; extra.append(el('h2', '', `In your Minecraft world ${d.minecraft.version}`), el('p', '', `${s.busy === 'nothing' ? 'He waits for you' : 'He is busy: ' + s.busy}. Health ${s.health} of 20, food ${s.food} of 20, at ${s.position.x}, ${s.position.y}, ${s.position.z}.`), el('p', 'soft', Object.entries(s.items).map(([k, n]) => `${n} ${names(k)}`).join(', ') || 'His pockets are empty.')); }
      timer = setTimeout(step, p.playing ? 1200 : 3000);
    } step();
  }

  // ---------------------------------------------------------------- games
  function curve(tries) {
    const NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'); s.setAttribute('viewBox', '0 0 260 86'); s.setAttribute('role', 'img'); s.setAttribute('aria-label', 'Progress of each try: ' + tries.map((t) => t.best + '%').join(', ')); const mk = (t, a) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); s.append(e); return e; };
    const X = (i) => tries.length < 2 ? 130 : 8 + i * 244 / (tries.length - 1), Y = (v) => 72 - v * .62; mk('line', { x1: 4, x2: 256, y1: 72, y2: 72, stroke: 'var(--track)' }); if (tries.length > 1) mk('polyline', { points: tries.map((t, i) => `${X(i)},${Y(t.best)}`).join(' '), fill: 'none', stroke: 'var(--ice)', 'stroke-width': 2 }); tries.forEach((t, i) => { const c = mk('circle', { cx: X(i), cy: Y(t.best), r: 4, fill: 'var(--ice)' }), n = document.createElementNS(NS, 'title'); n.textContent = `${when(t.ts)}: ${t.best}%, ${t.deaths} deaths`; c.append(n); }); return s;
  }
  async function games() {
    const mine = ++turn, d = await get('/games'); if (mine !== turn) return; pane.textContent = ''; pane.append(el('h1', '', 'His games'), el('p', 'soft', 'Every dot is one try. Moves that worked are saved and used again.'));
    if (!d.games.length) pane.append(el('p', '', 'He hasn\'t played yet. Open a game and say "play this for me".'));
    for (const g of d.games) {
      const best = Math.max(0, ...g.tries.map((t) => t.best)), li = (text, small, kind, id) => el('li', '', el('span', '', text), small ? el('small', '', small) : null, button('Forget', async (b) => { await post('/api/room/forget', { kind, id, game: g.name }); b.closest('li').remove(); }, ''));
      const more = el('details', '', el('summary', '', `${g.moves.length} saved move${g.moves.length === 1 ? '' : 's'}, ${g.lessons.length} lesson${g.lessons.length === 1 ? '' : 's'}`), el('ul', 'list', g.moves.map((m) => li(`${m.name}: ${m.when}`, `worked ${m.good} of ${m.good + m.bad}`, 'move', m.id)), g.lessons.map((t) => li(t, '', 'lesson', t))));
      pane.append(el('section', 'game', el('div', '', el('h3', '', g.name), el('p', 'soft', g.about || `Played ${g.plays} times`), g.tries.length ? el('p', '', `Best: ${best}% of "${g.tries.at(-1).goal.slice(0, 70)}"`) : null), g.tries.length ? curve(g.tries) : el('p', 'soft', 'No tries yet.'), g.moves.length || g.lessons.length ? more : null));
    }
  }

  // ---------------------------------------------------------------- learned
  async function learned() {
    const mine = ++turn, d = await get('/learned'); if (mine !== turn) return; pane.textContent = ''; const li = (text, small, kind, id) => el('li', '', el('span', '', text), small ? el('small', '', small) : null, button('Forget', async (b) => { const r = await post('/api/room/forget', { kind, id }); if (r.ok) b.closest('li').remove(); }, ''));
    pane.append(el('h1', '', 'What he learned from you'), el('p', 'soft', 'When you correct him, he saves a rule for next time. Remove what isn\'t right.'), el('h2', '', 'How you want things done'), d.rules.length ? el('ul', 'list', d.rules.map((r) => li((r.when ? r.when + ': ' : '') + r.do, when(r.ts), 'rule', r.id))) : el('p', '', 'No rules yet. Try: "Next time, ask me which folder."'), el('h2', '', 'What he knows about you'), d.facts.length ? el('ul', 'list', d.facts.map((f) => li(f, '', 'fact', f))) : el('p', '', 'Nothing yet.'));
  }

  // ---------------------------------------------------------------- phone
  async function phone() {
    const mine = ++turn; async function step() {
      const d = await get('/drop'); if (mine !== turn) return; pane.textContent = ''; pane.append(el('h1', '', 'Send from your phone'));
      if (!d.on) pane.append(el('p', 'soft', 'Photos and files, without a cable or an app. Phone and PC have to be in the same Wi-Fi.'), el('div', 'acts2', button('Show the code', async () => { await run('phone_drop'); step(); }, 'main')));
      else { const q = el('div', 'qr'); q.innerHTML = d.qr; pane.append(el('p', 'soft', `Open for ${d.minutes} more minutes.`), el('div', 'drop', q, el('div', '', el('p', '', 'Scan this with your phone\'s camera and choose the photos. They land in Downloads, folder "From phone".'), el('div', 'acts2', button('Close', async () => { await run('phone_drop', { action: 'stop' }); step(); })), d.got.length ? el('h2', '', 'Arrived') : null, d.got.length ? el('ul', 'list', d.got.map((n) => el('li', '', el('i', 'dot'), el('span', '', n)))) : null))); timer = setTimeout(step, 3000); }
    } step();
  }

  // ---------------------------------------------------------------- health
  async function health() {
    const mine = ++turn, d = await get('/health'); if (mine !== turn) return; pane.textContent = ''; const t = d.test;
    pane.append(el('h1', '', d.running ? 'He is testing himself' : !t ? 'He hasn\'t tested himself yet' : t.bad.length ? `${t.bad.length} tool${t.bad.length === 1 ? ' has' : 's have'} a problem` : 'All tested tools work'), el('p', 'soft', d.running ? d.progress || 'Starting...' : t ? `Last test ${when(t.ts)}: ${t.worked} worked, ${t.skipped} are only tried by you. It runs once a week while you're away.` : 'He tries every tool for real in a scratch folder.'),
      el('div', 'acts2', d.running ? button('Stop the test', async () => { await run('test_myself', { action: 'stop' }); health(); }) : button('Test all tools now', async () => { const r = await run('test_myself', { action: 'start' }); say(r.error || r.result); health(); }, 'main')));
    if (t?.bad.length) pane.append(el('h2', '', 'Problems'), el('ul', 'list', t.bad.map((b) => el('li', '', el('i', 'dot bad'), el('span', '', b)))));
    const use = Object.entries(d.usage); pane.append(el('h2', '', 'Gemini today'), use.length ? el('ul', 'list', use.map(([m, r]) => el('li', '', el('i', 'dot' + (r.limit ? ' bad' : '')), el('span', '', m), el('small', '', `${r.calls} requests` + (r.limit ? `, limit reached at ${when(r.limit_at)}` : ''))))) : el('p', 'soft', 'No requests yet.'));
    pane.append(el('h2', '', 'Safety backup'), el('p', '', d.backup.on ? (d.backup.last ? `Last one ${when(d.backup.last)}, ${d.backup.mb} MB.` : 'The first one runs soon.') : 'It is off.'), el('h2', '', 'File changes you can undo'), d.undo.length ? el('ul', 'list', d.undo.map((u, i) => el('li', '', el('span', '', u.text[0].toUpperCase() + u.text.slice(1)), el('small', '', when(u.ts)), i ? null : button('Undo', async () => { const r = await run('undo_file_action'); say(r.error || r.result); health(); }, '')))) : el('p', 'soft', 'He changed no files lately.'));
    if (d.running) timer = setTimeout(health, 4000);
  }

  // ---------------------------------------------------------------- settings
  async function settings() {
    const mine = ++turn, d = await get('/settings'); if (mine !== turn) return; pane.textContent = ''; pane.append(el('h1', '', 'Settings'), el('p', 'soft', 'They work at once. Keys and passwords stay in your .env file.')); let group = '';
    for (const s of d.items) {
      if (s.group !== group) pane.append(el('h2', '', group = s.group)); let i; const save = async (v) => { const r = await post('/api/room/settings', { name: s.name, value: v }); if (!r.error) { s.value = r.value; if (s.kind !== 'switch') i.value = r.value; say('Saved.'); } };
      if (s.kind === 'choice') { i = el('select'); for (const v of s.extra) i.add(new Option(v, v)); i.value = s.value; i.onchange = () => save(i.value); } else { i = el('input'); i.type = { switch: 'checkbox', number: 'number', text: 'text' }[s.kind]; if (s.kind === 'switch') { i.checked = s.value; i.onchange = () => save(i.checked); } else { i.value = s.value; if (s.kind === 'number') [i.min, i.max] = s.extra; i.onchange = () => save(s.kind === 'number' ? +i.value : i.value); } }
      i.setAttribute('aria-label', s.label); pane.append(el('label', 'set', el('span', '', el('b', '', s.label), el('small', '', s.about)), i));
    }
  }

  const TABS = { now, games, learned, phone, health, settings };
  function open(t) { if (!TABS[t]) return; tab = t; clearTimeout(timer); document.querySelectorAll('nav button').forEach((b) => (b.dataset.t === t ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'))); pane.scrollTop = 0; TABS[t]().catch?.(() => say("I can't reach Nasko.")); }
  document.querySelectorAll('nav button').forEach((b) => { b.onclick = () => open(b.dataset.t); });
  addEventListener('message', (e) => { if (e.origin === location.origin && e.data?.open) open(e.data.open); });
  open(new URLSearchParams(location.search).get('tab') || 'now');
})();
