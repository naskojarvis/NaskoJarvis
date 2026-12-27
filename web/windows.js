// Jarvis's window manager: the app dock, draggable app windows and popups inside the main window.
(() => {
  const layer = document.getElementById('windows');
  const dock = document.getElementById('appDock');
  const store = {
    get: (k, d) => { try { const v = localStorage.getItem('nasko.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set: (k, v) => { try { localStorage.setItem('nasko.' + k, JSON.stringify(v)); } catch {} },
  };
  const open = new Map();
  let top = 1, cascade = 0;

  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  function focus(win) {
    win.style.zIndex = ++top;
    layer.querySelectorAll('.win').forEach((w) => w.classList.toggle('front', w === win));
  }

  function frame(title, key, size) {
    const win = el('section', 'win'); win.setAttribute('role', 'dialog'); win.setAttribute('aria-label', title);
    const bar = el('header'); bar.append(el('strong', '', title));
    const tools = el('div', 'wtools'); bar.append(tools);
    const body = el('div', 'wbody');
    const grip = el('div', 'grip');
    win.append(bar, body, grip); layer.append(win);

    const saved = key && store.get('win.' + key);
    const w = Math.min(saved?.w || size[0], innerWidth - 16), h = Math.min(saved?.h || size[1], innerHeight - 16);
    const x = saved?.x ?? (innerWidth - w) / 2 + (cascade % 5) * 28 - 56;
    const y = saved?.y ?? (innerHeight - h) / 2 + (cascade++ % 5) * 24 - 48;
    Object.assign(win.style, { width: w + 'px', height: h + 'px', left: clamp(x, 0, innerWidth - 80) + 'px', top: clamp(y, 0, innerHeight - 50) + 'px' });

    const remember = () => key && !win.classList.contains('max') &&
      store.set('win.' + key, { x: win.offsetLeft, y: win.offsetTop, w: win.offsetWidth, h: win.offsetHeight });
    const drag = (handle, apply) => handle.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button') || win.classList.contains('max')) return;
      e.preventDefault(); handle.setPointerCapture(e.pointerId); layer.classList.add('dragging-win');
      const start = { x: e.clientX, y: e.clientY, l: win.offsetLeft, t: win.offsetTop, w: win.offsetWidth, h: win.offsetHeight };
      const move = (m) => apply(start, m.clientX - start.x, m.clientY - start.y);
      const up = () => { handle.removeEventListener('pointermove', move); layer.classList.remove('dragging-win'); remember(); };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', up, { once: true });
    });
    drag(bar, (s, dx, dy) => { win.style.left = clamp(s.l + dx, 80 - s.w, innerWidth - 80) + 'px'; win.style.top = clamp(s.t + dy, 0, innerHeight - 40) + 'px'; });
    drag(grip, (s, dx, dy) => { win.style.width = clamp(s.w + dx, 300, innerWidth - s.l) + 'px'; win.style.height = clamp(s.h + dy, 200, innerHeight - s.t) + 'px'; });
    win.addEventListener('pointerdown', () => focus(win));
    focus(win);

    const button = (label, symbol, fn) => { const b = el('button', '', symbol); b.title = label; b.setAttribute('aria-label', label); b.onclick = fn; tools.append(b); return b; };
    return { win, body, bar, button };
  }

  function mark() {
    dock.querySelectorAll('button').forEach((b) => b.classList.toggle('on', open.has(b.dataset.app)));
  }

  function openApp(name, arg = '') {
    if (!window.NASKO_APPS[name]) return;
    if (name === 'player') { fetch('/api/window', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ app: 'player' }) }).then((r) => { if (!r.ok) window.open('/player'); }); return; }     // music always has its own window, so it goes on when this one is closed
    const have = open.get(name);
    if (have) { have.hidden = false; focus(have); if (arg) have.querySelector('iframe')?.contentWindow.postMessage({ open: arg }, location.origin); return; }
    const f = frame(window.NASKO_APPS[name][0], name, name === 'calculator' ? [340, 520] : ['studio', 'player', 'arcade', 'room'].includes(name) ? [Math.min(1240, innerWidth - 60), Math.min(800, innerHeight - 60)] : [760, 540]);
    const view = document.createElement('iframe');
    view.src = name === 'room' ? '/room?embed=1' + (arg ? '&tab=' + encodeURIComponent(arg) : '') : name === 'arcade' ? '/arcade?embed=1' + (arg ? '&game=' + encodeURIComponent(arg) : '') : name === 'studio' ? `/studio?embed=1${arg ? '&v=' + encodeURIComponent(arg) : ''}` : `/apps?app=${name}&embed=1`; view.title = window.NASKO_APPS[name][0]; view.allow = 'clipboard-write';
    view.addEventListener('load', () => view.contentWindow.addEventListener('pointerdown', () => focus(f.win)));
    f.body.append(view); f.body.classList.add('flush');
    const close = () => { f.win.remove(); open.delete(name); mark(); };
    f.button('Open as its own window', '↗', async () => {
      const r = await fetch('/api/window', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ app: name }) });
      if (r.ok) close(); else window.open(['studio', 'player', 'arcade', 'room'].includes(name) ? '/' + name : `/apps?app=${name}`, '_blank', 'width=1100,height=760');
    });
    f.button('Minimise', '–', () => { f.win.hidden = true; });
    f.button('Maximise', '□', () => f.win.classList.toggle('max'));
    f.button('Close', '×', close);
    open.set(name, f.win); mark();
  }

  function popup(m) {
    const f = frame(m.title, null, [440, 260]);
    f.win.classList.add('popup', m.kind || 'info');
    f.body.append(el('p', 'ptext', m.message));
    const row = el('div', 'prow');
    for (const choice of m.buttons || ['OK']) {
      const b = el('button', choice === (m.buttons || ['OK']).at(-1) ? 'primary' : 'ghost', choice);
      b.onclick = async () => {
        f.win.remove();
        fetch(`/api/popup/${m.id}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ choice }) });
      };
      row.append(b);
    }
    f.body.append(row);
    f.button('Close', '×', () => f.win.remove());
  }

  function refresh() {
    layer.querySelectorAll('iframe').forEach((v) => v.contentWindow?.postMessage('refresh', location.origin));
  }

  for (const [name, [title]] of Object.entries(window.NASKO_APPS)) {
    const b = el('button'); b.type = 'button'; b.dataset.app = name; b.title = title;
    b.append(window.naskoIcon(name), el('span', '', title));
    b.onclick = () => {
      const w = open.get(name);
      if (w && !w.hidden && w.classList.contains('front')) { w.hidden = true; return; }
      openApp(name);
    };
    dock.append(b);
  }
  window.NaskoWindows = { open: openApp, popup, refresh, custom: (title, key, size) => { const f = frame(title, key, size); f.button('Close', '×', () => f.win.remove()); return f; } };
})();
