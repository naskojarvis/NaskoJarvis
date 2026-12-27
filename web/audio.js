// Audio engine: microphone in (16 kHz PCM16), Nasko's voice out (24 kHz PCM16), plus analysers for the HUD.
class AudioEngine {
  constructor() {
    this.ctx = null;
    this.micStream = null;
    this.muted = false;
    this.onChunk = null;       // (ArrayBuffer) => void
    this.onDrain = null;       // called when Nasko finishes speaking
    this.sources = new Set();
    this.nextTime = 0;
    this.bins = new Uint8Array(64);
  }

  async init() {
    this.ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
    await this.ctx.resume();
    await this.ctx.audioWorklet.addModule('/static/worklet.js');

    this.outGain = this.ctx.createGain();
    this.outAnalyser = this.ctx.createAnalyser();
    this.outAnalyser.fftSize = 256;
    this.outAnalyser.smoothingTimeConstant = 0.7;
    this.outGain.connect(this.outAnalyser);
    this.outAnalyser.connect(this.ctx.destination);

    this.inAnalyser = this.ctx.createAnalyser();
    this.inAnalyser.fftSize = 256;
    this.inAnalyser.smoothingTimeConstant = 0.7;
  }

  // deviceId: a specific microphone ('' = system default). gain: software boost for quiet mics (1 = none).
  async startMic(deviceId = '', gain = 1) {
    // Echo cancellation keeps Nasko from hearing his own voice through your speakers. Noise suppression is
    // left on; auto-gain is OFF on purpose, because it pumps the level up and down and makes speech mushy.
    // We level the signal ourselves below instead.
    const audio = {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: false,
      voiceIsolation: true,   // newer Chrome/Edge: AI voice isolation. Ignored where unsupported.
    };
    if (deviceId) audio.deviceId = { exact: deviceId };
    this.stopMic();
    try {
      this.micStream = await navigator.mediaDevices.getUserMedia({ audio });
    } catch (e) {
      if (deviceId && e.name === 'OverconstrainedError') this.micStream = await navigator.mediaDevices.getUserMedia({ audio: { ...audio, deviceId: undefined } });
      else throw e;
    }
    this.src = this.ctx.createMediaStreamSource(this.micStream);

    // mic -> high-pass (rumble, desk thumps) -> gain -> gentle compressor (evens out quiet vs loud) -> encoder
    this.hp = this.ctx.createBiquadFilter();
    this.hp.type = 'highpass'; this.hp.frequency.value = 90; this.hp.Q.value = 0.7;
    this.micGain = this.ctx.createGain();
    this.micGain.gain.value = gain;
    this.comp = this.ctx.createDynamicsCompressor();
    this.comp.threshold.value = -30; this.comp.knee.value = 24; this.comp.ratio.value = 3;
    this.comp.attack.value = 0.005; this.comp.release.value = 0.25;

    this.worklet = new AudioWorkletNode(this.ctx, 'mic-processor');
    this.worklet.port.onmessage = (e) => {
      if (!this.muted && this.onChunk) this.onChunk(e.data);
    };
    this.src.connect(this.hp); this.hp.connect(this.micGain);
    this.micGain.connect(this.comp); this.comp.connect(this.worklet);
    this.micGain.connect(this.inAnalyser);
  }

  setMicGain(g) { if (this.micGain) this.micGain.gain.value = g; }

  async listMics() {
    try {
      const devs = await navigator.mediaDevices.enumerateDevices();
      return devs.filter((d) => d.kind === 'audioinput' && d.deviceId !== 'communications');
    } catch (e) { return []; }
  }

  stopMic() {
    if (this.micStream) this.micStream.getTracks().forEach((t) => t.stop());
    for (const n of [this.worklet, this.comp, this.micGain, this.hp, this.src]) { try { n && n.disconnect(); } catch (e) {} }
    this.worklet = this.comp = this.micGain = this.hp = this.src = null;
    this.micStream = null;
  }

  setMuted(m) { this.muted = m; }

  // short two-note "I'm listening" chime
  chime(up = true) {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    [up ? 660 : 880, up ? 990 : 520].forEach((f, i) => {
      const o = this.ctx.createOscillator(), g = this.ctx.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t + i * 0.11);
      g.gain.exponentialRampToValueAtTime(0.12, t + i * 0.11 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.11 + 0.18);
      o.connect(g); g.connect(this.ctx.destination);
      o.start(t + i * 0.11); o.stop(t + i * 0.11 + 0.2);
    });
  }

  // Nasko's voice: raw little-endian PCM16 at 24 kHz.
  play(arrayBuffer) {
    if (!this.ctx) return;
    const pcm = new Int16Array(arrayBuffer);
    if (!pcm.length) return;
    const buf = this.ctx.createBuffer(1, pcm.length, 24000);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.outGain);
    const now = this.ctx.currentTime;
    if (this.nextTime < now + 0.03) this.nextTime = now + 0.06;  // tiny jitter buffer
    src.start(this.nextTime);
    this.nextTime += buf.duration;
    this.sources.add(src);
    src.onended = () => {
      this.sources.delete(src);
      if (this.sources.size === 0 && this.onDrain) this.onDrain();
    };
  }

  // The user interrupted: cut Nasko off immediately.
  flush() {
    for (const s of this.sources) { s.onended = null; try { s.stop(); } catch (e) {} }
    this.sources.clear();
    this.nextTime = 0;
  }

  get speaking() { return this.sources.size > 0; }

  // 0..1 loudness and 64 frequency bins for the HUD
  levels() {
    const read = (an) => {
      const d = new Uint8Array(an.frequencyBinCount);
      an.getByteFrequencyData(d);
      return d;
    };
    if (!this.ctx || !this.inAnalyser || !this.outAnalyser) return { mic: 0, out: 0, bins: this.bins };
    const inD = read(this.inAnalyser), outD = read(this.outAnalyser);
    const avg = (d) => { let s = 0; for (let i = 0; i < 40; i++) s += d[i]; return s / 40 / 255; };
    const active = this.speaking ? outD : inD;
    for (let i = 0; i < 64; i++) this.bins[i] = active[Math.min(active.length - 1, Math.floor(i * 0.9) + 1)];
    return { mic: this.muted ? 0 : avg(inD), out: avg(outD), bins: this.bins };
  }
}
window.AudioEngine = AudioEngine;