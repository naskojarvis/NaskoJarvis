// Jarvis's own apps. One page: /apps?app=calendar. Everything from outside is shown as text, never as HTML.
(() => {
  const params = new URLSearchParams(location.search);
  const name = window.NASKO_APPS[params.get('app')] ? params.get('app') : 'calendar';
  const root = document.getElementById('app');
  const embedded = params.has('embed');
  document.body.classList.toggle('embed', embedded);
  // Chrome reuses the size of the last Nasko window for a new one, so each window puts itself right.
  if (matchMedia('(display-mode: standalone), (display-mode: minimal-ui)').matches || !window.menubar?.visible) { try { if (!embedded && screen.availWidth > 1000) resizeTo(name === 'calculator' ? 420 : 920, 680); } catch {} }
  document.title = `NaskoJarvis · ${window.NASKO_APPS[name][0]}`;

  const theme = () => { try { document.documentElement.dataset.theme = JSON.parse(localStorage.getItem('nasko.theme')) || 'arc'; } catch {} };
  theme(); addEventListener('storage', theme);

  // ---------------------------------------------------------------- helpers
  function h(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === 'class') e.className = v;
      else if (k.startsWith('on')) e[k] = v;
      else if (k in e && k !== 'list') e[k] = v;
      else e.setAttribute(k, v);
    }
    e.append(...kids.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
    return e;
  }
  const pad = (n) => String(n).padStart(2, '0');
  const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const when = (ts) => new Date(ts * 1000).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const empty = (text) => h('p', { class: 'empty' }, text);
  const btn = (text, onclick, cls = 'ghost') => h('button', { type: 'button', class: cls, onclick }, text);
  const input = (attrs) => h('input', { autocomplete: 'off', ...attrs });

  let noticeTimer;
  function notice(text, bad) {
    const n = document.getElementById('notice');
    n.textContent = text; n.className = bad ? 'bad' : ''; n.hidden = false;
    clearTimeout(noticeTimer); noticeTimer = setTimeout(() => { n.hidden = true; }, bad ? 8000 : 4000);
  }

  async function api(path, body, method) {
    const r = await fetch('/api/apps/' + path, body === undefined && !method ? {} :
      { method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok || data.error) { notice(data.error || `That didn't work (${r.status}).`, true); throw new Error(data.error || r.status); }
    return data;
  }

  function sure(text) {
    const d = document.getElementById('ask');
    d.querySelector('p').textContent = text;
    d.showModal();
    return new Promise((done) => {
      d.querySelectorAll('button').forEach((b) => { b.onclick = () => d.close(b.value); });
      d.onclose = () => done(d.returnValue === 'yes');
      d.returnValue = 'no';
    });
  }

  function form(fields, submit, label = 'Add') {
    return h('form', { class: 'row-form', onsubmit: async (e) => {
      e.preventDefault();
      const values = Object.fromEntries(new FormData(e.target));
      try { await submit(values); e.target.reset(); await draw(); } catch {}
    } }, fields, h('button', { type: 'submit', class: 'primary' }, label));
  }

  const header = (title, ...tools) => h('div', { class: 'head' }, h('h2', {}, title), h('div', { class: 'tools' }, tools));
  const item = (main, ...tools) => h('li', {}, h('div', { class: 'main' }, main), h('div', { class: 'tools' }, tools));

  // ---------------------------------------------------------------- apps
  const state = {};
  const APPS = {
    async calendar() {
      const today = ymd(new Date());
      state.day ||= today; state.month ||= state.day.slice(0, 7);
      const [y, m] = state.month.split('-').map(Number);
      const first = new Date(y, m - 1, 1), start = new Date(y, m - 1, 1 - ((first.getDay() + 6) % 7));
      const days = Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
      const data = await api(`calendar?start=${ymd(days[0])}&end=${ymd(new Date(start.getFullYear(), start.getMonth(), start.getDate() + 42))}`);
      const on = (day) => data.events.filter((e) => e.start.slice(0, 10) <= day && (e.end.slice(0, 10) > day || (e.end.slice(0, 10) === day && (e.end.slice(11) !== '00:00' || e.start.slice(0, 10) === day))));
      const shift = (n) => () => { const d = new Date(y, m - 1 + n, 1); state.month = ymd(d).slice(0, 7); state.day = ymd(d); state.edit = null; draw(); };
      const chosen = on(state.day);
      const editing = data.events.find((e) => e.id === state.edit);

      const fields = (e) => [
        input({ name: 'title', placeholder: 'What', required: true, defaultValue: e?.title || '' }),
        input({ name: 'date', type: 'date', required: true, defaultValue: e ? e.start.slice(0, 10) : state.day }),
        input({ name: 'time', type: 'time', required: true, defaultValue: e ? e.start.slice(11) : '10:00' }),
        input({ name: 'minutes', type: 'number', min: 5, step: 5, title: 'Minutes', class: 'short',
                defaultValue: e ? Math.round((new Date(e.end.replace(' ', 'T')) - new Date(e.start.replace(' ', 'T'))) / 60000) : 60 }),
        input({ name: 'location', placeholder: 'Where (optional)', defaultValue: e?.location || '' }),
      ];
      const body = (v) => ({ title: v.title, start: `${v.date} ${v.time}`, minutes: v.minutes, location: v.location });

      return [
        header(first.toLocaleDateString([], { month: 'long', year: 'numeric' }),
          btn('‹', shift(-1)), btn('Today', () => { state.day = today; state.month = today.slice(0, 7); draw(); }), btn('›', shift(1))),
        h('small', {}, data.backend === 'google' ? 'Google Calendar' : 'Kept on this PC'),
        h('div', { class: 'month' },
          ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => h('b', {}, d)),
          days.map((d) => {
            const key = ymd(d), list = on(key);
            return h('button', { type: 'button', class: ['day', d.getMonth() !== m - 1 && 'other', key === today && 'today', key === state.day && 'picked'].filter(Boolean).join(' '),
              onclick: () => { state.day = key; state.month = key.slice(0, 7); state.edit = null; draw(); } },
              h('span', {}, String(d.getDate())), list.slice(0, 2).map((e) => h('em', {}, e.title)), list.length > 2 ? h('i', {}, `+${list.length - 2}`) : null);
          })),
        h('h3', {}, new Date(state.day + 'T12:00').toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' })),
        chosen.length ? h('ul', { class: 'list' }, chosen.map((e) => item(
          [h('strong', {}, e.title), h('small', {}, e.all_day ? 'All day' : `${e.start.slice(11)} to ${e.end.slice(11)}${e.location ? ' · ' + e.location : ''}`)],
          btn('Edit', () => { state.edit = e.id; draw(); }),
          btn('Delete', async () => { if (await sure(`Delete "${e.title}"?`)) { await api('calendar/' + encodeURIComponent(e.id), {}, 'DELETE'); draw(); } }, 'ghost bad')))) : empty('Nothing that day.'),
        editing
          ? [h('h3', {}, 'Change event'), form(fields(editing), async (v) => { await api('calendar/' + encodeURIComponent(editing.id), body(v), 'PATCH'); state.edit = null; state.day = v.date; state.month = v.date.slice(0, 7); }, 'Save')]
          : [h('h3', {}, 'New event'), form(fields(), async (v) => { await api('calendar', body(v)); state.day = v.date; state.month = v.date.slice(0, 7); }, 'Add')],
      ];
    },

    async todo() {
      const { todos } = await api('todos');
      const shown = todos.filter((t) => state.showDone || !t.done).sort((a, b) => a.done - b.done || (a.due || '9').localeCompare(b.due || '9'));
      return [
        header('To-do', btn(state.showDone ? 'Hide done' : 'Show done', () => { state.showDone = !state.showDone; draw(); })),
        form([input({ name: 'text', placeholder: 'What needs doing', required: true, class: 'wide' }), input({ name: 'due', type: 'date', title: 'Due date' })], (v) => api('todos', v)),
        shown.length ? h('ul', { class: 'list' }, shown.map((t) => h('li', { class: t.done ? 'done' : '' },
          input({ type: 'checkbox', checked: t.done, 'aria-label': 'Done: ' + t.text, onchange: async (e) => { await api('todos/' + t.id, { done: e.target.checked }, 'PATCH'); draw(); } }),
          h('div', { class: 'main' }, h('strong', {}, t.text), t.due ? h('small', { class: !t.done && t.due < ymd(new Date()) ? 'late' : '' }, 'Due ' + t.due) : null),
          h('div', { class: 'tools' }, btn('Delete', async () => { await api('todos/' + t.id, {}, 'DELETE'); draw(); }, 'ghost bad'))))) : empty('Nothing to do.'),
      ];
    },

    async notes() {
      const { notes } = await api('notes');
      return [
        header('Notes'),
        form(h('textarea', { name: 'text', placeholder: 'Write a note', required: true, rows: 3 }), (v) => api('notes', v), 'Save note'),
        notes.length ? h('div', { class: 'cards' }, notes.map((n) => {
          const text = h('textarea', { defaultValue: n.text, rows: 4, 'aria-label': 'Note',
            onchange: async () => { await api('notes/' + n.id, { text: text.value }, 'PATCH'); notice('Saved.'); } });
          return h('article', {}, text, h('footer', {}, h('small', {}, when(n.ts)),
            btn('Delete', async () => { if (await sure('Delete this note?')) { await api('notes/' + n.id, {}, 'DELETE'); draw(); } }, 'ghost bad')));
        })) : empty('No notes yet.'),
      ];
    },

    async automations() {
      const d = await api('automations');
      const remove = (kind, id) => btn('Stop', async () => { await api(`automations/${kind}/${encodeURIComponent(id)}`, {}, 'DELETE'); draw(); }, 'ghost bad');
      const list = (rows, none) => rows.length ? h('ul', { class: 'list' }, rows) : empty(none);
      const hints = { email: 'Gmail search, e.g. from:ivan', webpage: 'Page address', price: 'Product page address', file: 'Folder or file path', battery: 'Percent, e.g. 20', process: 'Program name' };
      const target = input({ name: 'target', placeholder: hints.email, required: true, class: 'wide' });
      return [
        header('Scheduled tasks'),
        list(d.schedules.map((j) => item([h('strong', {}, j.goal), h('small', {}, `${when(j.at)} · ${j.repeat}`)], remove('schedule', j.id))), 'Nothing scheduled.'),
        form([input({ name: 'goal', placeholder: 'What should Nasko do?', required: true, class: 'wide' }), input({ name: 'when', type: 'datetime-local', required: true }),
          h('select', { name: 'repeat', 'aria-label': 'Repeat' }, ['once', 'daily', 'weekdays', 'weekly', 'hourly'].map((r) => h('option', { value: r }, r)))],
          (v) => api('automations/schedule', { ...v, when: v.when.replace('T', ' ') }), 'Schedule'),
        header('Watching for'),
        list(d.watches.map((w) => item([h('strong', {}, `${w.kind}: ${w.target}`), w.value ? h('small', {}, w.value) : null], remove('watch', w.id))), 'Not watching anything.'),
        form([h('select', { name: 'watch', 'aria-label': 'Kind', onchange: (e) => { target.placeholder = hints[e.target.value]; } }, d.watch_kinds.map((k) => h('option', { value: k }, k))),
          target, input({ name: 'value', placeholder: 'Words or price (optional)' })], (v) => api('automations/watch', v), 'Watch'),
        header('Reminders'),
        list(d.reminders.map((r) => item([h('strong', {}, r.text), h('small', {}, when(r.at))], remove('reminder', r.id))), 'No reminders.'),
        form([input({ name: 'text', placeholder: 'Remind me to...', required: true, class: 'wide' }), input({ name: 'when', type: 'datetime-local', required: true })],
          (v) => api('automations/reminder', v)),
        header('Timers'),
        list(d.timers.map((t) => item([h('strong', {}, t.label), h('small', {}, `${Math.max(0, Math.ceil((t.ends_at - Date.now() / 1000) / 60))} min left`)], remove('timer', t.id))), 'No timers.'),
        form([input({ name: 'label', placeholder: 'Label' }), input({ name: 'minutes', type: 'number', min: 1, placeholder: 'Minutes', required: true, class: 'short' })], (v) => api('automations/timer', v), 'Start'),
      ];
    },

    async files() {
      state.path ||= '~';
      const d = await api(`files?path=${encodeURIComponent(state.path)}&q=${encodeURIComponent(state.q || '')}`);
      const go = (path) => () => { state.path = path; state.q = ''; draw(); };
      return [
        header('Files', btn('Up', go(d.parent)), btn('Home', go('~')), ['Desktop', 'Documents', 'Downloads', 'Pictures'].map((n) => btn(n, go(n.toLowerCase())))),
        h('small', { class: 'path' }, d.path),
        form(input({ name: 'q', placeholder: 'Search by name in this folder', defaultValue: state.q || '', class: 'wide' }), async (v) => { state.q = v.q; }, 'Search'),
        d.items.length ? h('ul', { class: 'list' }, d.items.map((f) => item(
          h('button', { type: 'button', class: 'link' + (f.dir ? ' dir' : ''), onclick: async () => {
            if (f.dir) return go(f.path)();
            if (f.runnable && !(await sure(`${f.name} runs code. Open it?`))) return;
            notice((await api('files/open', { path: f.path, sure: f.runnable })).message);
          } }, h('strong', {}, (f.dir ? '▸ ' : '') + f.name), h('small', {}, [f.size, new Date(f.modified * 1000).toLocaleDateString()].filter(Boolean).join(' · '))),
          f.dir ? btn('Open in PC', async () => api('files/open', { path: f.path })) : null,
          btn('Delete', async () => { if (await sure(`Move "${f.name}" to the recycle bin?`)) { notice((await api('files/delete', { path: f.path })).message); draw(); } }, 'ghost bad'))))
          : empty('Nothing here.'),
      ];
    },

    async mail() {
      if (state.compose) {
        return [header('New email', btn('Back', () => { state.compose = null; draw(); })),
          form([input({ name: 'to', placeholder: 'To', required: true, class: 'wide', defaultValue: state.compose.to }),
            input({ name: 'subject', placeholder: 'Subject', class: 'wide', defaultValue: state.compose.subject }),
            h('textarea', { name: 'body', rows: 10, placeholder: 'Message', required: true })],
            async (v) => { if (!(await sure(`Send this email to ${v.to}?`))) throw new Error('cancelled'); notice((await api('mail/send', v)).message); state.compose = null; }, 'Send')];
      }
      if (state.open) {
        const m = await api('mail/' + state.open);
        return [header(m.subject || '(no subject)', btn('Back', () => { state.open = null; draw(); }),
          btn('Reply', () => { state.compose = { to: (m.from.match(/<([^>]+)>/) || [0, m.from])[1], subject: /^re:/i.test(m.subject) ? m.subject : 'Re: ' + m.subject }; draw(); }),
          m.attachments?.length ? btn('Save attachments', async () => notice((await api('mail/save', { id: state.open })).message)) : null),
          h('small', {}, `From ${m.from} · ${m.date}`), m.attachments?.length ? h('small', {}, 'Attached: ' + m.attachments.join(', ')) : null,
          h('pre', {}, m.body || '')];
      }
      const bar = [header('Mail', btn('Write', () => { state.compose = { to: '', subject: '' }; draw(); }, 'primary')),
        form(input({ name: 'q', placeholder: 'Search, e.g. from:ivan', defaultValue: state.q || '', class: 'wide' }), async (v) => { state.q = v.q; }, 'Search')];
      try {
        const { emails } = await api('mail?q=' + encodeURIComponent(state.q || ''));
        return [...bar, emails.length ? h('ul', { class: 'list' }, emails.map((e) => item(
          h('button', { type: 'button', class: 'link', onclick: () => { state.open = e.id; draw(); } },
            h('strong', { class: e.unread ? 'unread' : '' }, e.subject || '(no subject)'), h('small', {}, `${e.from} · ${e.date}`))))) : empty('No emails.')];
      } catch (err) { return [...bar, empty(String(err.message))]; }
    },

    async clipboard() {
      const d = await api('clipboard');
      return [header('Clipboard history', btn('Clear', async () => { await api('clipboard', {}, 'DELETE'); draw(); })),
        h('small', {}, d.enabled ? 'Kept in memory only. It empties when Nasko closes.' : 'Turned off (CLIPBOARD_HISTORY=false).'),
        d.items.length ? h('ul', { class: 'list' }, d.items.map((c) => item(h('span', { class: 'clip' }, c.text.slice(0, 400)),
          btn('Copy', async () => { await api('clipboard', { text: c.text }); notice('Copied.'); })))) : empty('Nothing copied yet.')];
    },

    async system() {
      const d = await api('system'), i = d.info;
      const meter = (label, pct, extra) => h('div', { class: 'meter' + (pct >= 85 ? ' hot' : '') }, h('label', {}, label), h('b', {}, extra),
        h('div', { class: 'track' }, h('div', { style: `width:${Math.min(100, pct)}%` })));
      return [header('System'),
        meter('Processor', i.cpu_percent, `${Math.round(i.cpu_percent)}%`), meter('Memory', i.ram_percent, `${i.ram_used_gb} of ${i.ram_total_gb} GB`),
        meter('Disk', i.disk_percent, `${i.disk_free_gb} GB free`),
        d.volume === null ? null : h('label', { class: 'slider' }, 'Volume', input({ type: 'range', min: 0, max: 100, value: d.volume, onchange: (e) => api('system/volume', { level: +e.target.value }) })),
        h('h3', {}, 'Using the most memory'),
        h('ul', { class: 'list' }, d.processes.map((p) => item([h('strong', {}, p.name), h('small', {}, `${p.mb} MB · ${p.count} process${p.count > 1 ? 'es' : ''}`)],
          btn('End', async () => { if (await sure(`End ${p.name}? Unsaved work in it is lost.`)) { notice((await api('system/kill', { name: p.name })).message); draw(); } }, 'ghost bad'))))];
    },

    async launcher() {
      state.apps ||= (await api('launcher')).apps;
      const grid = h('div', { class: 'tiles' });
      const fill = () => {
        const q = (state.q || '').toLowerCase();
        const hits = state.apps.filter((a) => a.toLowerCase().includes(q)).slice(0, 200);
        grid.replaceChildren(...(hits.length ? hits.map((a) => btn(a, async () => { await api('launcher', { name: a }); notice(`Opening ${a}.`); }, 'tile')) : [empty('No programs found.')]));
      };
      fill();
      return [header('Programs on this PC'), input({ placeholder: 'Search', value: state.q || '', class: 'wide', oninput: (e) => { state.q = e.target.value; fill(); } }), grid];
    },

    async calculator() {
      state.history ||= [];
      const screen = input({ class: 'screen', value: state.expr || '', placeholder: '0', 'aria-label': 'Sum', oninput: (e) => { state.expr = e.target.value; },
        onkeydown: (e) => { if (e.key === 'Enter') solve(); } });
      async function solve() {
        if (!screen.value) return;
        const { result } = await api('calculator', { expression: screen.value });
        state.history.unshift(result);
        const answer = result.includes(' = ') ? result.split(' = ').pop() : '';
        state.expr = answer || screen.value; draw();
      }
      const press = (k) => () => {
        if (k === 'C') screen.value = ''; else if (k === '⌫') screen.value = screen.value.slice(0, -1);
        else if (k === '=') return solve(); else screen.value += k;
        state.expr = screen.value;
      };
      return [header('Calculator'), screen,
        h('div', { class: 'keys' }, ['C', '(', ')', '⌫', '7', '8', '9', '/', '4', '5', '6', '*', '1', '2', '3', '-', '0', '.', '=', '+'].map((k) => btn(k, press(k), k === '=' ? 'primary' : 'ghost'))),
        h('ul', { class: 'list' }, state.history.slice(0, 8).map((r) => item(h('span', {}, r))))];
    },

    async weather() {
      const bar = [header('Weather'), form(input({ name: 'city', placeholder: 'City', defaultValue: state.city || '', class: 'wide' }), async (v) => { state.city = v.city; }, 'Show')];
      try {
        const d = await api('weather?city=' + encodeURIComponent(state.city || ''));
        if (d.need_city) return [...bar, empty('Type a city, or set DEFAULT_CITY in .env.')];
        return [...bar, h('div', { class: 'now' }, h('b', {}, `${Math.round(d.now.temp_c)}°`), h('div', {}, h('strong', {}, d.place),
          h('small', {}, `${d.now.sky} · feels like ${Math.round(d.now.feels_like_c)}° · wind ${Math.round(d.now.wind_kmh)} km/h`))),
          h('div', { class: 'cards' }, d.forecast.map((f) => h('article', {}, h('strong', {}, new Date(f.date + 'T12:00').toLocaleDateString([], { weekday: 'long' })),
            h('div', {}, `${Math.round(f.high_c)}° / ${Math.round(f.low_c)}°`), h('small', {}, `${f.sky} · ${f.rain_chance ?? 0}% rain`))))];
      } catch (err) { return [...bar, empty(String(err.message))]; }
    },

    async contacts() {
      const { contacts } = await api('contacts');
      const rows = Object.entries(contacts).sort();
      return [header('Contacts'),
        form([input({ name: 'name', placeholder: 'Name', required: true }), input({ name: 'phone', placeholder: '+359...', required: true })], (v) => api('contacts', v), 'Save'),
        rows.length ? h('ul', { class: 'list' }, rows.map(([n, p]) => item([h('strong', { class: 'cap' }, n), h('small', {}, '+' + p)]))) : empty('No contacts yet.')];
    },

    async school() {
      const { table, work, tests } = await api('school'), days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'], today = (new Date().getDay() + 6) % 7, now = ymd(new Date());
      const open = work.filter((w) => !w.done || state.showDone);
      return [header('School', btn(state.showDone ? 'Hide done' : 'Show done', () => { state.showDone = !state.showDone; draw(); })),
        form([input({ name: 'subject', placeholder: 'Subject', required: true }), input({ name: 'what', placeholder: 'What to do or learn', class: 'wide' }), h('select', { name: 'kind', 'aria-label': 'Kind' }, h('option', { value: 'homework' }, 'Homework'), h('option', { value: 'test' }, 'Test')), input({ name: 'due', type: 'date', required: true, title: 'For which day' })], (v) => api('school', v)),
        open.length ? h('ul', { class: 'list' }, open.map((w) => h('li', { class: w.done ? 'done' : '' }, input({ type: 'checkbox', checked: w.done, 'aria-label': 'Done: ' + w.subject, onchange: async (e) => { await api('school/' + w.id, { done: e.target.checked }, 'PATCH'); draw(); } }),
          h('div', { class: 'main' }, h('strong', {}, `${w.subject}${w.what ? ': ' + w.what : ''}`), h('small', { class: !w.done && w.due < now ? 'late' : '' }, `${w.kind === 'test' ? 'Test' : 'Homework'} for ${new Date(w.due + 'T12:00').toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'short' })}`)), h('div', { class: 'tools' }, btn('Delete', async () => { await api('school/' + w.id, {}, 'DELETE'); draw(); }, 'ghost bad'))))) : empty('No homework. Say "I have maths homework for Friday".'),
        h('h3', {}, 'Timetable'),
        table.length ? h('div', { class: 'week' }, days.map((d, i) => { const l = table.filter((x) => x.day === i).sort((a, b) => a.start.localeCompare(b.start)); return l.length ? h('div', { class: i === today ? 'today' : '' }, h('strong', {}, d), l.map((x) => h('p', { title: 'Click to remove', onclick: async () => { if (await sure(`Remove ${x.subject} on ${d}?`)) { await api('school/' + x.id, {}, 'DELETE'); draw(); } } }, h('small', {}, x.start), ' ' + x.subject))) : null; })) : empty('Take a photo of your timetable and tell Nasko to read it, or add lessons here.'),
        form([h('select', { name: 'day', 'aria-label': 'Day' }, days.map((d) => h('option', { value: d }, d))), input({ name: 'start', type: 'time', required: true }), input({ name: 'subject', placeholder: 'Subject', required: true, class: 'wide' })], (v) => api('school', { ...v, lesson: true }), 'Add lesson'),
        tests.length ? [h('h3', {}, 'Practice tests'), h('ul', { class: 'list' }, tests.slice().reverse().map((t) => item(h('strong', {}, t.title), t.grade ? h('b', {}, String(t.grade)) : h('small', {}, 'not graded'))))] : null];
    },

    async chess() {
      const show = (d) => { state.chess = d; state.from = null; draw(); };
      const d = state.chess || (await api('chess')); state.chess = d;
      const levels = h('select', { 'aria-label': 'Level' }, [['1', 'Easy'], ['2', 'Normal'], ['3', 'Strong']].map(([v, t]) => h('option', { value: v, selected: +v === (d.level || 2) }, t)));
      const fresh = btn(d.fen ? 'New game' : 'Play', async () => show(await api('chess', { new: true, level: +levels.value })), 'primary');
      if (!d.fen) return [header('Chess', levels, fresh), empty('You have white. Click a piece, then where it should go. Or play by voice: "knight to f3".')];
      const pieces = { K: '♚', Q: '♛', R: '♜', B: '♝', N: '♞', P: '♟' }, cells = [], from = state.from, goals = d.moves.filter((m) => m.startsWith(from)).map((m) => m.slice(2, 4));
      const put = async (move) => { state.from = null; root.classList.add('thinking'); try { show(await api('chess', { move })); } catch { draw(); } root.classList.remove('thinking'); };
      d.fen.split('/').forEach((row, r) => { let f = 0; for (const ch of row) for (let k = 0; k < (/\d/.test(ch) ? +ch : 1); k++) {
        const sq = 'abcdefgh'[f] + (8 - r), has = !/\d/.test(ch), mine = has && ch === ch.toUpperCase();
        cells.push(h('button', { type: 'button', class: `sq ${(r + f) % 2 ? 'dark' : 'light'}${sq === from ? ' from' : ''}${goals.includes(sq) ? ' goal' : ''}${d.last && [d.last.slice(0, 2), d.last.slice(2, 4)].includes(sq) ? ' last' : ''}`, 'aria-label': sq + (has ? ' ' + ch : ''),
          onclick: () => { if (goals.includes(sq)) put(from + sq); else { state.from = mine && !d.over ? sq : null; draw(); } } }, has ? h('span', { class: mine ? 'w' : 'b' }, pieces[ch.toUpperCase()]) : null)); f++; } });
      return [header('Chess', levels, btn('Take back', async () => show(await api('chess', { undo: true }))), fresh), h('p', { class: 'turn', role: 'status' }, d.status), h('div', { class: 'board' }, cells)];
    },

    async recorder() {
      const d = await api('recorder');
      const toggle = async () => {
        if (!d.recording && !(await sure('Record your microphone and the PC sound? Tell the others first.'))) return;
        notice(d.recording ? 'Writing up the notes, this can take a minute...' : 'Starting...');
        notice((await api('recorder', { action: d.recording ? 'stop' : 'start' })).message); draw();
      };
      return [header('Recorder'),
        h('div', { class: 'rec' + (d.recording ? ' on' : '') }, btn(d.recording ? 'Stop recording' : 'Start recording', toggle, 'primary'),
          h('b', {}, d.recording ? `${pad(Math.floor(d.seconds / 60))}:${pad(d.seconds % 60)}` : '')),
        d.note ? h('small', {}, d.note) : null,
        h('h3', {}, 'Saved meetings'),
        d.files.length ? h('ul', { class: 'list' }, d.files.map((f) => item(h('strong', {}, f.name), btn('Open', () => api('files/open', { path: f.path }))))) : empty('No recordings yet.')];
    },
  };

  // ---------------------------------------------------------------- drawing and refreshing
  let drawing = false, again = false, dirty = false;
  async function draw() {
    if (drawing) { again = true; return; }
    drawing = true;
    try {
      const parts = (await APPS[name]()).flat(3).filter(Boolean);
      const y = root.scrollTop;
      root.replaceChildren(...parts); root.scrollTop = y; dirty = false;
    } catch (e) {
      root.replaceChildren(h('p', { class: 'empty' }, `Couldn't load: ${e.message}`), btn('Try again', draw));
    }
    drawing = false;
    if (again) { again = false; draw(); }
  }
  root.addEventListener('input', () => { dirty = true; });
  const busy = () => dirty || document.getElementById('ask').open || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  const quiet = () => { if (!busy() && !document.hidden) draw(); };
  addEventListener('message', (e) => { if (e.origin === location.origin && e.data === 'refresh') { state.chess = null; quiet(); } });
  const every = { calendar: 30000, todo: 8000, notes: 15000, automations: 6000, clipboard: 3000, system: 4000, recorder: 2000, files: 20000 }[name];
  if (every) setInterval(quiet, every);
  draw();
})();
