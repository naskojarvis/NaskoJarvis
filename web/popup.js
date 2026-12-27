(async () => {
  // Chrome reuses the size of the last Nasko window for a new one, so each window puts itself right.
  if (matchMedia('(display-mode: standalone), (display-mode: minimal-ui)').matches || !window.menubar?.visible) { try { resizeTo(480, 340); } catch {} }
  try { document.documentElement.dataset.theme = JSON.parse(localStorage.getItem('nasko.theme')) || 'arc'; } catch {}
  const id = new URLSearchParams(location.search).get('id') || '';
  const data = await (await fetch('/api/popup/' + encodeURIComponent(id))).json();
  const title = document.getElementById('title'), message = document.getElementById('message'), row = document.getElementById('buttons');
  if (data.error) { title.textContent = data.error; return; }
  title.textContent = data.title; message.textContent = data.message;
  document.title = 'NaskoJarvis · ' + data.title;
  document.body.classList.add(data.kind);
  data.buttons.forEach((choice, i) => {
    const b = document.createElement('button');
    b.textContent = choice; b.className = i === data.buttons.length - 1 ? 'primary' : 'ghost';
    b.onclick = async () => {
      await fetch('/api/popup/' + encodeURIComponent(id), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ choice }) });
      window.close();
      row.textContent = 'You can close this window.';
    };
    row.append(b);
  });
  row.firstChild?.focus();   // Enter picks the cautious choice
})();
