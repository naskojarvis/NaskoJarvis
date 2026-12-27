// Games in Nasko's own window. He really plays: next to you in Sky Duo, against you in the others. What he learns about you is kept on this PC.
(() => {
  const $ = (s) => document.querySelector(s), c = $('#c'), g = c.getContext('2d');
  try { document.documentElement.dataset.theme = JSON.parse(localStorage.getItem('nasko.theme')) || 'arc'; } catch { document.documentElement.dataset.theme = 'arc'; }
  const css = getComputedStyle(document.documentElement), ICE = css.getPropertyValue('--ice').trim() || '#e4e9f1', AMBER = '#ffb65c', CORAL = '#ff6f63', DIM = '#59606f', OK = '#5fe0a2';
  const rnd = (a, b) => a + Math.random() * (b - a), clamp = (v, a, b) => Math.max(a, Math.min(b, v)), pick = (l) => l[Math.floor(Math.random() * l.length)];
  let mem = {}, run = null, keys = new Set(), paused = false, W = 960, H = 540;
  const say = (t) => { if (t) $('#talk').textContent = 'Nasko: ' + t; };
  const score = (t) => { $('#score').textContent = t; };

  async function save(name, result, learned) {          // result: win, loss, draw or a number of points
    const m = mem[name] = { wins: 0, losses: 0, draws: 0, best: 0, plays: 0, level: 1, ...mem[name], ...learned }; m.plays++;
    if (result === 'win') m.wins++; else if (result === 'loss') m.losses++; else if (result === 'draw') m.draws++; else m.best = Math.max(m.best, result);
    try { await fetch('/api/arcade', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game: name, data: m, result }) }); } catch { /* it still counts until the window closes */ }
  }
  function finish(title, text) { run.done = true; $('#over h3').textContent = title; $('#over p').textContent = text; $('#over').hidden = false; $('#again').focus(); }

  // ================================================================ Sky Duo: together against the swarm
  function duo() {
    W = 960; H = 540; const L = { side: 0, miss: {}, close: 0, ...(mem.duo?.learned || {}) };
    const me = { x: 330, y: 440, hp: 5, cool: 0, hurt: 0 }, he = { x: 630, y: 440, hp: 5, cool: 0, hurt: 0, bot: true }; let shots = [], foes = [], bits = [], gifts = [], stars = Array.from({ length: 90 }, () => [rnd(0, W), rnd(0, H), rnd(.3, 1.6)]);
    let wave = 0, points = 0, his = 0, pauseTill = 0, talkAt = 0, seen = 0, left = 0; const T = { t: 0 };
    const tell = (l) => { if (T.t > talkAt) { talkAt = T.t + 5; say(pick(l)); } };
    const boom = (x, y, col, n = 14) => { for (let i = 0; i < n; i++) bits.push({ x, y, vx: rnd(-160, 160), vy: rnd(-160, 160), t: rnd(.3, .8), col }); };
    function next() {
      wave++; const n = 5 + wave * 2; for (let i = 0; i < n; i++) { const kind = wave > 2 && i % 5 === 0 ? 'tank' : wave > 1 && i % 3 === 0 ? 'dart' : 'drone'; foes.push({ kind, x: rnd(60, W - 60), y: -30 - i * 42, hp: { drone: 1, dart: 1, tank: 5 }[kind], s: Math.random() * 6, vx: 0 }); }
      if (wave % 4 === 0) foes.push({ kind: 'boss', x: W / 2, y: -90, hp: 40 + wave * 8, max: 40 + wave * 8, s: 0, vx: 0 }); say(wave === 1 ? 'I take the ' + (L.side > 0 ? 'left' : 'right') + ' side. Cover me.' : wave % 4 === 0 ? 'Big one! Both of us on it.' : pick(['Next wave.', 'More of them. Stay close.', `Wave ${wave}. We can do this.`]));
    }
    const fire = (p) => { if (p.cool > 0 || p.hp <= 0) return; p.cool = p.boost > T.t ? .09 : .19; shots.push({ x: p.x, y: p.y - 18, vy: -620, by: p }); };
    function hit(p) { if (p.hurt > 0 || p.hp <= 0) return; p.hp--; p.hurt = 1.2; boom(p.x, p.y, CORAL); if (p.hp <= 0) { boom(p.x, p.y, AMBER, 40); p.down = T.t; say(p.bot ? 'I\'m down! Fly over me to bring me back.' : 'Hold on, I\'m coming to get you.'); } else if (p.bot) tell(['Ouch.', 'That one got me.']); else tell(['Careful!', 'Come to my side.']); }
    function bot(dt) {
      if (he.hp <= 0) return; const live = foes.filter((f) => f.y > -20); let tx = L.side > 0 ? W * .28 : W * .72, ty = 440;
      if (me.hp <= 0) { tx = me.x; ty = me.y; }
      else if (live.length) {        // first what gets past the user, then what the user tends to miss, then what is near his side
        const t = live.map((f) => [f, f.y * 1.4 + (L.miss[f.kind] || 0) * 25 - Math.abs(f.x - he.x) * .5 + Math.abs(f.x - me.x) * .45]).sort((a, b) => b[1] - a[1])[0][0]; tx = t.x + t.vx * .25; }
      if (gifts.length && me.hp >= he.hp && me.hp > 0) { const q = gifts[0]; if (Math.abs(q.x - he.x) < 260) { tx = q.x; ty = Math.min(q.y, 500); } }
      for (const s of shots) if (s.vy > 0 && Math.abs(s.x - he.x) < 34 && he.y - s.y < 150 && he.y > s.y) tx = he.x + (he.x >= s.x ? 90 : -90);
      for (const f of live) if (Math.hypot(f.x - he.x, f.y - he.y) < 85) tx = he.x + (he.x >= f.x ? 120 : -120);
      if (me.hp > 0 && Math.abs(he.x - me.x) < 60) tx += he.x >= me.x ? 60 : -60;
      he.x += clamp(tx - he.x, -330 * dt, 330 * dt); he.y += clamp(ty - he.y, -240 * dt, 240 * dt); if (live.some((f) => Math.abs(f.x - he.x) < 36)) fire(he);
    }
    function step(dt) {
      T.t += dt; if (!foes.length && !pauseTill) { pauseTill = T.t + (wave ? 2 : .6); } if (pauseTill && T.t > pauseTill) { pauseTill = 0; next(); }
      if (me.hp > 0) { const s = 360 * dt; me.x += ((keys.has('arrowright') || keys.has('d')) - (keys.has('arrowleft') || keys.has('a'))) * s; me.y += ((keys.has('arrowdown') || keys.has('s')) - (keys.has('arrowup') || keys.has('w'))) * s; if (keys.has(' ')) fire(me); seen += dt; if (me.x < W / 2) left += dt; }
      bot(dt); for (const p of [me, he]) { p.x = clamp(p.x, 24, W - 24); p.y = clamp(p.y, 200, H - 24); p.cool -= dt; p.hurt -= dt; }
      for (const [a, b] of [[me, he], [he, me]]) if (a.hp > 0 && b.hp <= 0 && T.t - b.down > 1.2 && Math.hypot(a.x - b.x, a.y - b.y) < 46) { b.hp = 2; b.hurt = 2; say(b.bot ? 'Thanks! Back in.' : 'Got you. Let\'s go.'); }
      for (const f of foes) {
        f.s += dt; const goal = foes.length && f.kind !== 'boss' ? [me, he].filter((p) => p.hp > 0).sort((a, b) => Math.abs(a.x - f.x) - Math.abs(b.x - f.x))[0] : null;
        if (f.kind === 'drone') { f.vx = Math.sin(f.s * 1.6) * 90; f.y += (62 + wave * 4) * dt; } else if (f.kind === 'dart') { f.vx = goal && f.y > 40 ? clamp((goal.x - f.x) * 1.5, -150, 150) : 0; f.y += (120 + wave * 5) * dt; } else if (f.kind === 'tank') { f.vx = 0; f.y += 36 * dt; } else { f.vx = Math.sin(f.s * .7) * 170; f.y = Math.min(100, f.y + 60 * dt); }
        f.x = clamp(f.x + f.vx * dt, 26, W - 26); f.gun = (f.gun ?? rnd(1, 3)) - dt; if (f.gun < 0 && f.y > 0 && f.kind !== 'dart') { f.gun = f.kind === 'boss' ? .55 : rnd(1.8, 3.8); for (const d of f.kind === 'boss' ? [-90, 0, 90] : [0]) shots.push({ x: f.x, y: f.y + 16, vy: 230 + wave * 8, vx: d }); }
        for (const p of [me, he]) if (p.hp > 0 && Math.hypot(p.x - f.x, p.y - f.y) < (f.kind === 'boss' ? 60 : 30)) { hit(p); if (f.kind !== 'boss') f.hp = 0; }
        if (f.y > H + 20) { f.gone = true; if (Math.abs(f.x - me.x) < Math.abs(f.x - he.x)) L.miss[f.kind] = Math.min(8, (L.miss[f.kind] || 0) + 1); points = Math.max(0, points - 5); }
      }
      for (const s of shots) {
        s.y += s.vy * dt; s.x += (s.vx || 0) * dt; if (s.vy < 0) { for (const f of foes) if (!s.gone && f.hp > 0 && Math.hypot(s.x - f.x, s.y - f.y) < (f.kind === 'boss' ? 52 : f.kind === 'tank' ? 26 : 20)) { s.gone = true; f.hp--; if (f.hp <= 0) { const n = { drone: 10, dart: 15, tank: 40, boss: 300 }[f.kind]; points += n; if (s.by === he) his += n; boom(f.x, f.y, f.kind === 'tank' ? AMBER : ICE, f.kind === 'boss' ? 90 : 14); if (s.by === me && Math.random() < .2) tell(['Nice shot!', 'Good one.', 'You\'re on fire.']); if (Math.random() < .09 || f.kind === 'boss') gifts.push({ x: f.x, y: f.y, kind: Math.random() < .5 ? 'life' : 'fast' }); } } }
        else for (const p of [me, he]) if (p.hp > 0 && Math.hypot(s.x - p.x, s.y - p.y) < 17) { s.gone = true; hit(p); }
      }
      for (const q of gifts) { q.y += 95 * dt; for (const p of [me, he]) if (p.hp > 0 && Math.hypot(p.x - q.x, p.y - q.y) < 34) { q.gone = true; if (q.kind === 'life') p.hp = Math.min(5, p.hp + 1); else p.boost = T.t + 6; if (!p.bot) tell(['That one is yours.', 'Take it!']); } }
      for (const b of bits) { b.t -= dt; b.x += b.vx * dt; b.y += b.vy * dt; } for (const s of stars) { s[1] += s[2] * 40 * dt; if (s[1] > H) { s[1] = 0; s[0] = rnd(0, W); } }
      foes = foes.filter((f) => f.hp > 0 && !f.gone); shots = shots.filter((s) => !s.gone && s.y > -20 && s.y < H + 20); gifts = gifts.filter((q) => !q.gone && q.y < H + 20); bits = bits.filter((b) => b.t > 0);
      score(`Wave ${wave}   ${points}`);
      if (me.hp <= 0 && he.hp <= 0) { if (seen > 10) L.side = clamp((L.side || 0) * .5 + (left / seen > .5 ? -.5 : .5), -1, 1); const old = mem.duo?.best || 0; save('duo', points, { learned: L }); finish(points > old ? `New record: ${points}` : `${points} points`, `We reached wave ${wave}. I got ${his}, you got ${Math.max(0, points - his)}.` + (L.miss.dart > 3 ? ' The fast ones get past you, so next time I take those first.' : '')); }
    }
    function ship(p, col) {
      if (p.hp <= 0) { g.strokeStyle = col; g.globalAlpha = .4 + .3 * Math.sin(T.t * 6); g.beginPath(); g.arc(p.x, p.y, 24, 0, 7); g.stroke(); g.globalAlpha = 1; return; } if (p.hurt > 0 && Math.floor(T.t * 14) % 2) return; g.save(); g.translate(p.x, p.y);
      g.fillStyle = AMBER; g.beginPath(); g.moveTo(-5, 12); g.lineTo(0, 20 + Math.random() * 9); g.lineTo(5, 12); g.fill(); g.fillStyle = col; g.beginPath(); g.moveTo(0, -21); g.lineTo(6, -3); g.lineTo(20, 11); g.lineTo(6, 9); g.lineTo(0, 14); g.lineTo(-6, 9); g.lineTo(-20, 11); g.lineTo(-6, -3); g.fill(); g.fillStyle = '#07080c'; g.fillRect(-2.5, -7, 5, 8); g.restore();
      for (let i = 0; i < 5; i++) { g.fillStyle = i < p.hp ? col : '#262833'; g.fillRect(p.x - 17 + i * 7, p.y + 28, 5, 3); }
    }
    function draw() {
      g.fillStyle = '#07080c'; g.fillRect(0, 0, W, H); for (const s of stars) { g.fillStyle = `rgba(200,210,230,${s[2] * .3})`; g.fillRect(s[0], s[1], s[2], s[2] * 2); }
      for (const f of foes) { g.save(); g.translate(f.x, f.y); g.fillStyle = f.kind === 'tank' ? '#a8752e' : f.kind === 'dart' ? CORAL : f.kind === 'boss' ? '#8d3b4a' : '#7d8596'; g.beginPath(); if (f.kind === 'dart') { g.moveTo(0, 18); g.lineTo(11, -13); g.lineTo(0, -6); g.lineTo(-11, -13); } else if (f.kind === 'tank') { for (let i = 0; i < 6; i++) g.lineTo(Math.cos(i * Math.PI / 3) * 25, Math.sin(i * Math.PI / 3) * 25); } else if (f.kind === 'boss') { g.moveTo(0, 52); g.lineTo(62, 4); g.lineTo(40, -34); g.lineTo(-40, -34); g.lineTo(-62, 4); } else { g.moveTo(0, 15); g.lineTo(18, 0); g.lineTo(9, -12); g.lineTo(-9, -12); g.lineTo(-18, 0); } g.fill(); g.fillStyle = '#07080c'; g.beginPath(); g.arc(0, 0, f.kind === 'boss' ? 13 : 5, 0, 7); g.fill(); g.fillStyle = CORAL; g.beginPath(); g.arc(0, 0, f.kind === 'boss' ? 6 : 2.4, 0, 7); g.fill(); g.restore(); if (f.kind === 'boss') { g.fillStyle = '#262833'; g.fillRect(W / 2 - 160, 14, 320, 6); g.fillStyle = CORAL; g.fillRect(W / 2 - 160, 14, 320 * f.hp / f.max, 6); } }
      for (const s of shots) { g.fillStyle = s.vy > 0 ? CORAL : s.by === he ? AMBER : ICE; g.fillRect(s.x - 2, s.y - 8, 4, 14); }
      for (const q of gifts) { g.fillStyle = q.kind === 'life' ? OK : AMBER; g.beginPath(); g.arc(q.x, q.y, 13, 0, 7); g.fill(); g.fillStyle = '#07080c'; g.font = '700 15px "Chakra Petch", "Segoe UI", sans-serif'; g.textAlign = 'center'; g.fillText(q.kind === 'life' ? '+' : '»', q.x, q.y + 5); }
      for (const b of bits) { g.globalAlpha = Math.min(1, b.t * 2); g.fillStyle = b.col; g.fillRect(b.x, b.y, 3, 3); } g.globalAlpha = 1; ship(he, AMBER); ship(me, ICE);
    }
    return { step, draw, help: 'Arrows or WASD to fly, Space to shoot. Fly over Nasko to bring him back.' };
  }

  // ================================================================ Pong: he gets better as you do
  function pong() {
    W = 960; H = 540; let level = clamp(mem.pong?.level || 1, .4, 3), a = 0, b = 0, my = H / 2, hy = H / 2, aim = 0; const ball = {}; const zone = { ...(mem.pong?.zone || { 0: 1, 1: 1, 2: 1 }) };
    const serve = (d) => { Object.assign(ball, { x: W / 2, y: rnd(120, H - 120), vx: d * 330, vy: rnd(-160, 160), wait: .8 }); }; serve(1); say(`Level ${level.toFixed(1)}. First to 7.`);
    const guess = () => { const s = zone[0] + zone[1] + zone[2]; let r = Math.random() * s; for (const z of [0, 1, 2]) { r -= zone[z]; if (r < 0) return (z + .5) * H / 3; } return H / 2; };          // where you usually send it
    function step(dt) {
      my = clamp(my + ((keys.has('arrowdown') || keys.has('s')) - (keys.has('arrowup') || keys.has('w'))) * 470 * dt, 50, H - 50); if (run.mouse) my = clamp(run.mouse.y, 50, H - 50);
      if (ball.vx > 0) { const t = (W - 40 - ball.x) / ball.vx; let y = ball.y + ball.vy * t; y = Math.abs(((y % (2 * H)) + 2 * H) % (2 * H)); if (y > H) y = 2 * H - y; aim = y + (Math.sin(ball.seed || 0) * 95) / level; } else aim = aim * .97 + guess() * .03;
      hy = clamp(hy + clamp(aim - hy, -1, 1) * Math.min(Math.abs(aim - hy) / dt, 190 + 130 * level) * dt, 50, H - 50);
      if (ball.wait > 0) { ball.wait -= dt; return; } ball.x += ball.vx * dt; ball.y += ball.vy * dt; if (ball.y < 9 && ball.vy < 0 || ball.y > H - 9 && ball.vy > 0) ball.vy *= -1;
      for (const [x, y, d] of [[30, my, 1], [W - 30, hy, -1]]) if (Math.abs(ball.x - x) < 14 && Math.abs(ball.y - y) < 58 && ball.vx * d < 0) { ball.vx = d * Math.min(860, Math.abs(ball.vx) * 1.06); ball.vy = (ball.y - y) * 6.5; ball.seed = Math.random() * 6; if (d === 1) { const t = (W - 40 - ball.x) / ball.vx; let yy = Math.abs(((ball.y + ball.vy * t) % (2 * H) + 2 * H) % (2 * H)); if (yy > H) yy = 2 * H - yy; const z = clamp(Math.floor(yy / H * 3), 0, 2); for (const k in zone) zone[k] = Math.max(1, zone[k] * .97); zone[z]++; } }
      if (ball.x < -20) { b++; level = Math.max(.4, level - .06); serve(1); say(pick(['Mine!', 'I saw that coming.', 'Too slow.'])); } if (ball.x > W + 20) { a++; level = Math.min(3, level + .1); serve(-1); say(pick(['Good one.', 'How did you do that?', 'I\'ll remember that angle.'])); } score(`You ${a} : ${b} Nasko`);
      if (a === 7 || b === 7) { save('pong', a === 7 ? 'win' : 'loss', { level, zone }); const best = ['high', 'to the middle', 'low'][Object.values(zone).indexOf(Math.max(...Object.values(zone)))]; finish(a === 7 ? 'You win' : 'Nasko wins', `${a} to ${b}. I noticed you like to play ${best}.`); }
    }
    function draw() { g.fillStyle = '#07080c'; g.fillRect(0, 0, W, H); g.fillStyle = '#1c1e27'; for (let y = 10; y < H; y += 30) g.fillRect(W / 2 - 2, y, 4, 16); g.fillStyle = ICE; g.fillRect(22, my - 50, 12, 100); g.fillStyle = AMBER; g.fillRect(W - 34, hy - 50, 12, 100); g.fillStyle = '#fff'; g.beginPath(); g.arc(ball.x, ball.y, 9, 0, 7); g.fill(); }
    return { step, draw, help: 'Arrows, W and S, or the mouse.' };
  }

  // ================================================================ four in a row: he never loses the same way twice
  function four() {
    W = 760; H = 660; const C = 7, R = 6, B = Array.from({ length: C }, () => []); let turn = 1, hover = 3, drop = null, line = null, moves = ''; const bad = new Set(mem.four?.bad || []), depth = 4 + Math.min(3, Math.floor((mem.four?.losses_of_nasko || 0) / 2));
    const at = (c2, r) => B[c2]?.[r]; const wins = () => { for (let x = 0; x < C; x++) for (let y = 0; y < R; y++) { const v = at(x, y); if (v) for (const [dx, dy] of [[1, 0], [0, 1], [1, 1], [1, -1]]) { let n = 1; while (at(x + dx * n, y + dy * n) === v) n++; if (n >= 4) return { v, cells: [0, 1, 2, 3].map((i) => [x + dx * i, y + dy * i]) }; } } return null; };
    const worth = () => { let s = 0; for (let x = 0; x < C; x++) for (let y = 0; y < R; y++) for (const [dx, dy] of [[1, 0], [0, 1], [1, 1], [1, -1]]) { if (x + dx * 3 >= C || y + dy * 3 >= R || y + dy * 3 < 0) continue; let m = 0, h = 0; for (let i = 0; i < 4; i++) { const v = at(x + dx * i, y + dy * i); if (v === 1) m++; else if (v === 2) h++; } if (!m) s += [0, 1, 6, 30][h] || 0; if (!h) s -= [0, 1, 6, 34][m] || 0; } return s + B[3].filter((v) => v === 2).length * 3; };
    const order = [3, 2, 4, 1, 5, 0, 6];
    function best(d, lo, hi, who) { const w = wins(); if (w) return [w.v === 2 ? 1e5 + d : -1e5 - d]; const free = order.filter((x) => B[x].length < R); if (!free.length) return [0]; if (!d) return [worth()]; let top = null, col = free[0]; for (const x of free) { B[x].push(who); const v = best(d - 1, lo, hi, 3 - who)[0]; B[x].pop(); if (top === null || (who === 2 ? v > top : v < top)) { top = v; col = x; } if (who === 2) lo = Math.max(lo, v); else hi = Math.min(hi, v); if (lo >= hi) break; } return [top, col]; }
    function think() { let v, x; const banned = order.filter((k) => B[k].length < R && bad.has(moves + k)); [v, x] = best(depth, -1e9, 1e9, 2); if (banned.includes(x) && v < 9e4) { const other = order.find((k) => B[k].length < R && !banned.includes(k) && (() => { B[k].push(2); const s = best(depth - 1, -1e9, 1e9, 1)[0]; B[k].pop(); return s > -9e4; })()); if (other !== undefined) { x = other; say('I lost that way before. Not again.'); } } else if (v > 9e4) say(pick(['I see something...', 'This looks good for me.'])); else if (v < -9e4) say('Hm. You have me.'); play(x, 2); }
    function play(x, who) { if (B[x].length >= R || drop || line) return; drop = { x, r: B[x].length, y: -40, who, v: 0 }; }
    function land() { B[drop.x].push(drop.who); moves += drop.x; const who = drop.who; drop = null; const w = wins(); if (w) { line = w.cells; let learned = {}; if (w.v === 1) { learned = { bad: [...bad, moves.slice(0, -1), moves.slice(0, -3)].filter((s) => s.length > 1).slice(-400), losses_of_nasko: (mem.four?.losses_of_nasko || 0) + 1 }; } save('four', w.v === 1 ? 'win' : 'loss', learned); setTimeout(() => finish(w.v === 1 ? 'You win' : 'Nasko wins', w.v === 1 ? 'I wrote down how you did that.' : 'Want to try again?'), 900); } else if (B.every((k) => k.length === R)) { save('four', 'draw', {}); finish('A draw', 'Nobody found a gap.'); } else { turn = 3 - who; if (turn === 2) setTimeout(() => run && !run.done && think(), 350); } }
    const s = 92, ox = (W - C * s) / 2, oy = 84;
    function step(dt) { if (drop) { drop.v += 3200 * dt; drop.y += drop.v * dt; const end = oy + (R - 1 - drop.r) * s + s / 2; if (drop.y >= end) land(); } if (run.mouse) hover = clamp(Math.floor((run.mouse.x - ox) / s), 0, C - 1); score(`Won ${mem.four?.wins || 0}, lost ${mem.four?.losses || 0}`); }
    function disc(x, y, who, ring) { g.fillStyle = who === 1 ? ICE : AMBER; g.beginPath(); g.arc(x, y, 37, 0, 7); g.fill(); if (ring) { g.strokeStyle = OK; g.lineWidth = 6; g.stroke(); } }
    function draw() { g.fillStyle = '#07080c'; g.fillRect(0, 0, W, H); if (turn === 1 && !drop && !line) { g.globalAlpha = .55; disc(ox + hover * s + s / 2, 42, 1); g.globalAlpha = 1; } if (drop) disc(ox + drop.x * s + s / 2, drop.y, drop.who); g.fillStyle = '#1b1d27'; g.beginPath(); g.rect(ox - 8, oy - 4, C * s + 16, R * s + 12); for (let x = 0; x < C; x++) for (let y = 0; y < R; y++) { g.moveTo(ox + x * s + s / 2 + 38, oy + y * s + s / 2); g.arc(ox + x * s + s / 2, oy + y * s + s / 2, 38, 0, Math.PI * 2, true); } g.fill('evenodd'); B.forEach((k, x) => k.forEach((v, r) => disc(ox + x * s + s / 2, oy + (R - 1 - r) * s + s / 2, v, line?.some(([a, b]) => a === x && b === r)))); }
    return { step, draw, help: 'Click a column, or arrows and Space. You begin.', key: (k) => { if (k === 'arrowleft') { run.mouse = null; hover = Math.max(0, hover - 1); } if (k === 'arrowright') { run.mouse = null; hover = Math.min(6, hover + 1); } if ((k === ' ' || k === 'enter') && turn === 1) play(hover, 1); }, click: (x) => { if (turn === 1 && !drop) play(clamp(Math.floor((x - ox) / s), 0, 6), 1); } };
  }

  // ================================================================ rock paper scissors: he learns your habits
  function rps() {
    W = 860; H = 480; const N = ['Rock', 'Paper', 'Scissors'], habit = { ...(mem.rps?.habit || {}) }; let past = '', a = 0, b = 0, show = null, wait = 0, read = 0, rounds = 0;
    const guess = () => { for (const n of [3, 2, 1]) { const h = habit[past.slice(-2 * n)]; if (past.length >= 2 * n && h && h[0] + h[1] + h[2] >= 2) { const m = h.indexOf(Math.max(...h)); if (h[m] / (h[0] + h[1] + h[2]) > .4) return [m, true]; } } return [Math.floor(Math.random() * 3), false]; };
    function play(me) { if (wait > 0 || run.done) return; const [m, knew] = guess(), he = (m + 1) % 3, d = (me - he + 3) % 3; for (const n of [1, 2, 3]) if (past.length >= 2 * n) { const k = past.slice(-2 * n); habit[k] = habit[k] || [0, 0, 0]; habit[k][me]++; } past += `${me}${he}`; rounds++; if (d === 1) a++; else if (d === 2) b++; if (knew && m === me) read++; show = { me, he, d }; wait = .9; say(d === 0 ? 'Same thought.' : d === 1 ? pick(['Yours.', 'You surprised me.']) : knew ? 'I knew you\'d do that.' : 'Lucky me.'); score(`You ${a} : ${b} Nasko`); if (a === 10 || b === 10) { const big = Object.fromEntries(Object.entries(habit).slice(-300)); save('rps', a > b ? 'win' : 'loss', { habit: big }); setTimeout(() => finish(a > b ? 'You win' : 'Nasko wins', `I guessed your move ${read} of ${rounds} times.`), 900); } }
    const box = (i) => [W / 2 - 330 + i * 230, 320, 200, 110];
    function icon(i, x, y, s, col) { g.save(); g.translate(x, y); g.scale(s, s); g.fillStyle = g.strokeStyle = col; g.lineWidth = 7; g.lineCap = 'round'; g.beginPath(); if (i === 0) { g.moveTo(-26, 14); g.lineTo(-20, -14); g.lineTo(2, -24); g.lineTo(24, -10); g.lineTo(28, 14); g.lineTo(6, 24); g.closePath(); g.fill(); } else if (i === 1) { g.rect(-20, -26, 40, 52); g.fill(); } else { g.moveTo(-14, -24); g.lineTo(13, 12); g.moveTo(14, -24); g.lineTo(-13, 12); g.stroke(); for (const d of [-1, 1]) { g.beginPath(); g.arc(d * 17, 19, 8, 0, 7); g.stroke(); } } g.restore(); }
    function step(dt) { wait -= dt; }
    function draw() { g.fillStyle = '#07080c'; g.fillRect(0, 0, W, H); g.textAlign = 'center'; g.font = '600 20px "Chakra Petch", "Segoe UI", sans-serif'; for (const [x, who, v, col] of [[W / 2 - 170, 'You', show?.me, ICE], [W / 2 + 170, 'Nasko', show?.he, AMBER]]) { g.fillStyle = '#12141b'; g.beginPath(); g.arc(x, 150, 92, 0, 7); g.fill(); if (show && (show.d === 1 && who === 'You' || show.d === 2 && who === 'Nasko')) { g.strokeStyle = OK; g.lineWidth = 5; g.stroke(); } if (v !== undefined) icon(v, x, 150, 1.7, col); g.fillStyle = DIM; g.fillText(who, x, 282); } for (let i = 0; i < 3; i++) { const [x, y, w, h] = box(i), on = run?.mouse && run.mouse.x > x && run.mouse.x < x + w && run.mouse.y > y && run.mouse.y < y + h; g.fillStyle = on ? '#2a2d39' : '#1b1d27'; g.beginPath(); g.roundRect(x, y, w, h, 16); g.fill(); icon(i, x + 46, y + 55, .8, ICE); g.fillStyle = ICE; g.fillText(`${i + 1}  ${N[i]}`, x + 126, y + 62); } }
    return { step, draw, help: 'Keys 1, 2, 3 or click. First to 10.', key: (k) => { if ('123'.includes(k)) play(+k - 1); }, click: (x, y) => { for (let i = 0; i < 3; i++) { const [a1, b1, w, h] = box(i); if (x > a1 && x < a1 + w && y > b1 && y < b1 + h) play(i); } } };
  }

  // ================================================================ around the games
  const GAMES = { duo: ['Sky Duo', 'Fly together. He covers your weak side, and you save each other.', duo], pong: ['Pong', 'Gets harder when you win. He learns where you aim.', pong], four: ['Four in a row', 'He remembers how you beat him.', four], rps: ['Rock, paper, scissors', 'Can he read your mind? Try to be random.', rps], chess: ['Chess', 'Three levels, with hints.', null] };
  function open(name) {
    if (!GAMES[name]) return; if (name === 'chess') { if (parent !== window) parent.NaskoWindows?.open('chess'); else location.href = '/apps?app=chess'; return; }
    $('#menu').hidden = true; $('#game').hidden = false; $('#over').hidden = true; $('#title').textContent = GAMES[name][0]; score(''); $('#talk').textContent = ''; keys.clear(); paused = false; $('#pause').textContent = 'Pause';
    run = { name, mouse: null, done: false }; Object.assign(run, GAMES[name][2]()); $('#help').textContent = run.help; const d = Math.min(2, devicePixelRatio || 1); c.width = W * d; c.height = H * d; c.style.aspectRatio = `${W} / ${H}`; g.setTransform(d, 0, 0, d, 0, 0); c.tabIndex = 0; c.focus();
  }
  function menu() { run = null; $('#game').hidden = true; $('#menu').hidden = false; cards(); }
  function cards() {
    const box = $('#games'); box.textContent = ''; for (const [k, [title, text]] of Object.entries(GAMES)) { const m = mem[k], b = document.createElement('button'); b.className = 'card'; const cv = document.createElement('canvas'), t = document.createElement('b'), s = document.createElement('span'), n = document.createElement('small'); t.textContent = title; s.textContent = text; n.textContent = !m?.plays ? '' : k === 'duo' ? `Best: ${m.best}, played ${m.plays} times` : `You ${m.wins} : ${m.losses} Nasko`; b.append(cv, t, s, n); b.onclick = () => open(k); box.append(b); cover(cv, k); }
    const all = Object.values(mem).reduce((n, m) => n + (m.plays || 0), 0); if (all) $('#mood').textContent = `${all} games together so far. He remembers how you play.`;
  }
  function cover(cv, k) {       // small still pictures of each game
    cv.width = 480; cv.height = 240; const x = cv.getContext('2d'), dot = (a, b, r, col) => { x.fillStyle = col; x.beginPath(); x.arc(a, b, r, 0, 7); x.fill(); }, ship = (a, b, col) => { x.fillStyle = col; x.beginPath(); x.moveTo(a, b - 26); x.lineTo(a + 8, b - 3); x.lineTo(a + 26, b + 14); x.lineTo(a, b + 10); x.lineTo(a - 26, b + 14); x.lineTo(a - 8, b - 3); x.fill(); };
    if (k === 'duo') { for (let i = 0; i < 60; i++) { x.fillStyle = 'rgba(200,210,230,.35)'; x.fillRect((i * 83) % 480, (i * 47) % 240, 2, 3); } ship(180, 190, ICE); ship(300, 176, AMBER); for (const [a, b] of [[120, 60], [200, 40], [290, 66], [370, 44]]) { x.fillStyle = '#7d8596'; x.beginPath(); x.moveTo(a, b + 16); x.lineTo(a + 20, b); x.lineTo(a, b - 13); x.lineTo(a - 20, b); x.fill(); dot(a, b, 3, CORAL); } x.fillStyle = ICE; x.fillRect(178, 110, 4, 20); x.fillStyle = AMBER; x.fillRect(298, 100, 4, 20); }
    if (k === 'pong') { x.fillStyle = ICE; x.fillRect(36, 70, 12, 90); x.fillStyle = AMBER; x.fillRect(432, 96, 12, 90); dot(290, 104, 10, '#fff'); x.fillStyle = '#1c1e27'; for (let y = 8; y < 240; y += 28) x.fillRect(238, y, 4, 14); }
    if (k === 'four') for (let i = 0; i < 7; i++) for (let j = 0; j < 4; j++) dot(78 + i * 54, 36 + j * 54, 21, [[3, 3, 1], [2, 3, 2], [4, 3, 1], [3, 2, 2], [4, 2, 1], [5, 3, 2], [2, 2, 1], [3, 1, 1]].find((p) => p[0] === i && p[1] === j)?.[2] === 1 ? ICE : [[2, 3], [3, 2], [5, 3]].some((p) => p[0] === i && p[1] === j) ? AMBER : '#1b1d27');
    if (k === 'rps') { x.lineWidth = 9; x.lineCap = 'round'; x.fillStyle = ICE; x.beginPath(); x.moveTo(70, 150); x.lineTo(80, 96); x.lineTo(122, 78); x.lineTo(162, 104); x.lineTo(168, 150); x.lineTo(126, 168); x.fill(); x.fillStyle = AMBER; x.fillRect(208, 74, 68, 94); x.strokeStyle = ICE; x.beginPath(); x.moveTo(334, 76); x.lineTo(384, 142); x.moveTo(386, 76); x.lineTo(336, 142); x.stroke(); for (const a of [328, 392]) { x.beginPath(); x.arc(a, 156, 14, 0, 7); x.stroke(); } }
    if (k === 'chess') { for (let i = 0; i < 12; i++) for (let j = 0; j < 6; j++) { x.fillStyle = (i + j) % 2 ? '#1b1d27' : '#2b2e3a'; x.fillRect(i * 40, j * 40, 40, 40); } const pawn = (a, b, col) => { dot(a, b - 26, 13, col); x.fillStyle = col; x.beginPath(); x.moveTo(a - 9, b - 16); x.lineTo(a + 9, b - 16); x.lineTo(a + 17, b + 14); x.lineTo(a - 17, b + 14); x.fill(); }; pawn(180, 176, ICE); pawn(300, 96, AMBER); pawn(220, 136, ICE); }
  }
  let last = 0; (function loop(t) { requestAnimationFrame(loop); const dt = Math.min(.04, (t - last) / 1000 || 0); last = t; if (!run) return; if (!paused && !run.done) run.step(dt); run?.draw?.(); })(0);
  const spot = (e) => { const r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width * W, y: (e.clientY - r.top) / r.height * H }; };
  c.addEventListener('pointermove', (e) => { if (run) run.mouse = spot(e); }); c.addEventListener('pointerdown', (e) => { if (run && !run.done && !paused) { const p = spot(e); run.click?.(p.x, p.y); } });
  const hold = () => { if (!run || run.done) return; paused = !paused; $('#pause').textContent = paused ? 'Go on' : 'Pause'; };
  addEventListener('keydown', (e) => { if (!run) return; const k = e.key.toLowerCase(); if (['arrowup', 'arrowdown', 'arrowleft', 'arrowright', ' '].includes(k) && e.target.tagName !== 'BUTTON') e.preventDefault(); if (k === 'escape') { menu(); return; } if (k === 'p') { hold(); return; } if (k.startsWith('arrow') || 'ws'.includes(k)) run.mouse = run.name === 'pong' ? null : run.mouse; if (!e.repeat) run.key?.(k); keys.add(k); });
  addEventListener('keyup', (e) => keys.delete(e.key.toLowerCase())); addEventListener('blur', () => { keys.clear(); if (run && !run.done && !paused && run.name !== 'four' && run.name !== 'rps') hold(); });
  $('#back').onclick = menu; $('#pause').onclick = () => { hold(); c.focus(); }; $('#again').onclick = () => open(run.name);
  addEventListener('message', (e) => { if (e.origin === location.origin && e.data?.open) open(e.data.open); });
  fetch('/api/arcade').then((r) => r.json()).then((d) => { mem = d; }).catch(() => {}).finally(() => { cards(); const q = new URLSearchParams(location.search).get('game'); if (q) open(q); });
})();
