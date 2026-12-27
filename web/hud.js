// The orb. One canvas, drawn every frame, reacting to the mic and to Nasko's voice.
class Hud {
  constructor(canvas, getLevels) {
    this.c = canvas;
    this.g = canvas.getContext('2d');
    this.getLevels = getLevels || (() => ({ mic: 0, out: 0, bins: new Uint8Array(64) }));
    this.state = 'offline';
    this.t = 0;
    this.level = 0;
    this.color = [74, 112, 130];
    this.refreshPalette();
    this.spin = 0.2;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.fixed = !!canvas.width && canvas.id === 'bootOrb';
    this.smooth = new Float32Array(64);
    window.addEventListener('resize', () => this.resize());
    if (!this.fixed && window.ResizeObserver) new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
    this.resize();
    this.last = performance.now();
    requestAnimationFrame((n) => this.frame(n));
  }

  resize() {
    if (this.fixed) return;
    const r = this.c.getBoundingClientRect();
    this.w = Math.max(200, r.width);
    this.h = Math.max(200, r.height);
    this.c.width = this.w * this.dpr;
    this.c.height = this.h * this.dpr;
  }

  refreshPalette() {
    const cs = getComputedStyle(document.documentElement);
    const rgb = (n, d) => (cs.getPropertyValue(n).trim() || d).split(',').map((x) => parseInt(x, 10));
    this.pal = { ice: rgb('--ice-rgb', '126,232,255'), amber: rgb('--amber-rgb', '255,179,71'),
                 coral: rgb('--coral-rgb', '255,107,87'), dim: rgb('--dim-rgb', '111,152,168') };
  }

  setState(s) { this.state = s; }

  target() {
    const p = this.pal;
    const dimmer = p.dim.map((v) => Math.round(v * 0.65));
    switch (this.state) {
      case 'speaking': return { col: p.ice, spin: 0.5 };
      case 'thinking': return { col: p.amber, spin: 2.4 };
      case 'listening': return { col: p.ice, spin: 0.25 };
      case 'connecting': return { col: p.ice, spin: 1.4 };
      case 'error': return { col: p.coral, spin: 0.1 };
      case 'muted': return { col: p.dim, spin: 0.05 };
      case 'standby': return { col: dimmer, spin: 0.06 };
      default: return { col: dimmer, spin: 0.04 };
    }
  }

  frame(now) {
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    this.t += dt;
    const W = this.fixed ? this.c.width : this.w * this.dpr;
    const H = this.fixed ? this.c.height : this.h * this.dpr;
    const g = this.g;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);

    const L = this.getLevels();
    const want = this.state === 'speaking' ? L.out : this.state === 'listening' ? L.mic : 0;
    this.level += (Math.min(1, want * 2.2) - this.level) * Math.min(1, dt * 10);

    const tg = this.target();
    for (let i = 0; i < 3; i++) this.color[i] += (tg.col[i] - this.color[i]) * Math.min(1, dt * 4);
    // listening turns amber when your voice is actually coming in
    const heard = this.state === 'listening' ? Math.min(1, L.mic * 3) : 0;
    const col = [
      this.color[0] + (this.pal.amber[0] - this.color[0]) * heard * 0.8,
      this.color[1] + (this.pal.amber[1] - this.color[1]) * heard * 0.8,
      this.color[2] + (this.pal.amber[2] - this.color[2]) * heard * 0.8,
    ].map(Math.round);
    const rgba = (a) => `rgba(${col[0]},${col[1]},${col[2]},${a})`;
    this.spin += (tg.spin - this.spin) * Math.min(1, dt * 3);

    const cx = W / 2, cy = H / 2;
    const R = Math.min(W, H) / 2 * 0.94;
    const lv = this.level;
    const breathe = this.state === 'offline' ? 0 : Math.sin(this.t * (this.state === 'standby' ? 0.8 : 1.6)) * (this.state === 'standby' ? 0.02 : 0.012);
    g.save();
    g.translate(cx, cy);

    // core glow
    const core = R * (0.36 + lv * 0.1 + breathe);
    const grad = g.createRadialGradient(0, 0, 0, 0, 0, core * 1.9);
    grad.addColorStop(0, rgba(0.55 + lv * 0.3));
    grad.addColorStop(0.45, rgba(0.16 + lv * 0.12));
    grad.addColorStop(1, rgba(0));
    g.fillStyle = grad;
    g.beginPath(); g.arc(0, 0, core * 1.9, 0, Math.PI * 2); g.fill();
    g.strokeStyle = rgba(0.9); g.lineWidth = 1.5 * this.dpr;
    g.beginPath(); g.arc(0, 0, core * 0.62, 0, Math.PI * 2); g.stroke();

    // radial frequency bars
    const N = 64, inner = R * 0.5;
    g.lineCap = 'round';
    g.lineWidth = Math.max(2, R * 0.012);
    for (let i = 0; i < N; i++) {
      const v = (L.bins[i] || 0) / 255;
      this.smooth[i] += (v - this.smooth[i]) * Math.min(1, dt * 14);
      const a = (i / N) * Math.PI * 2 - Math.PI / 2;
      const len = R * (0.015 + this.smooth[i] * 0.2);
      g.strokeStyle = rgba(0.25 + this.smooth[i] * 0.75);
      g.beginPath();
      g.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
      g.lineTo(Math.cos(a) * (inner + len), Math.sin(a) * (inner + len));
      g.stroke();
    }

    // thin guide ring
    g.lineWidth = 1 * this.dpr;
    g.strokeStyle = rgba(0.28);
    g.beginPath(); g.arc(0, 0, R * 0.62, 0, Math.PI * 2); g.stroke();

    // rotating arc segments
    const rot = this.t * this.spin;
    const arcs = this.state === 'thinking' ? 7 : 3;
    g.lineWidth = Math.max(3, R * 0.022);
    g.lineCap = 'butt';
    for (let k = 0; k < arcs; k++) {
      const start = rot * (k % 2 ? -1 : 1) + (k * Math.PI * 2) / arcs;
      const span = this.state === 'thinking' ? 0.34 : 1.15 - k * 0.2;
      g.strokeStyle = rgba(0.85 - k * 0.1);
      g.beginPath(); g.arc(0, 0, R * 0.72, start, start + span); g.stroke();
    }

    // counter-rotating dashed ring
    g.lineWidth = 2 * this.dpr;
    g.setLineDash([R * 0.03, R * 0.045]);
    g.lineDashOffset = -this.t * R * 0.05 * (this.spin + 0.3);
    g.strokeStyle = rgba(0.5);
    g.beginPath(); g.arc(0, 0, R * 0.79, 0, Math.PI * 2); g.stroke();
    g.setLineDash([]);

    // tick ring
    const ticks = 120;
    g.save();
    g.rotate(-rot * 0.35);
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2;
      const long = i % 5 === 0;
      g.strokeStyle = rgba(long ? 0.7 : 0.3);
      g.lineWidth = (long ? 2 : 1) * this.dpr;
      g.beginPath();
      g.moveTo(Math.cos(a) * R * 0.88, Math.sin(a) * R * 0.88);
      g.lineTo(Math.cos(a) * R * (long ? 0.96 : 0.93), Math.sin(a) * R * (long ? 0.96 : 0.93));
      g.stroke();
    }
    g.restore();

    // an orbiting dot
    const oa = this.t * (0.4 + this.spin);
    g.fillStyle = rgba(1);
    g.beginPath(); g.arc(Math.cos(oa) * R * 0.99, Math.sin(oa) * R * 0.99, Math.max(2.5, R * 0.014), 0, Math.PI * 2); g.fill();

    g.restore();
    requestAnimationFrame((n) => this.frame(n));
  }
}
window.Hud = Hud;
