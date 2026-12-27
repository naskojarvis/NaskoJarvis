// "Hey Nasko": wake word using the browser's built-in speech recognition (Chrome or Edge).
// Only runs while Nasko is in standby, so nothing is sent to Gemini until you wake him.
class WakeWord {
  constructor() {
    this.SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    this.supported = !!this.SR;
    this.running = false;
    this.phrases = [];
    this.onWake = null;
    this.onBlocked = null;
  }

  // Speech engines often mis-hear unusual names, so accept close spellings of "nasko".
  setPhrases(list) {
    const out = new Set();
    for (const raw of list) {
      const p = raw.trim().toLowerCase();
      if (!p) continue;
      out.add(p);
      if (p.includes('nasko')) ['nasco', 'naskho', 'nasca', 'nasgo'].forEach((v) => out.add(p.replace('nasko', v)));
    }
    this.phrases = [...out];
    this.rx = this.phrases.length
      ? new RegExp('\\b(' + this.phrases.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')\\b')
      : null;
  }

  // Wait a moment for the rest of the sentence, so "hey nasko, volume 40" arrives as one command.
  _heard(all, rest, final) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => { if (!this.running) return; this.stop(); this.onWake && this.onWake(all, rest); }, final ? 60 : rest ? 900 : 550);
  }

  start() {
    if (!this.supported || this.running || !this.rx) return;
    this.running = true;
    this._spawn();
  }

  stop() {
    this.running = false;
    clearTimeout(this.timer);
    try { this.rec && this.rec.abort(); } catch (e) {}
  }

  _spawn() {
    const r = new this.SR();
    r.continuous = true;
    r.interimResults = true;
    r.lang = navigator.language || 'en-US';
    r.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const heard = e.results[i][0].transcript.toLowerCase();
        const hit = this.rx.exec(heard);
        if (hit) this._heard(heard, heard.slice(hit.index + hit[0].length).replace(/^[\s,.!?]+/, ''), e.results[i].isFinal);
      }
    };
    r.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        this.running = false;
        this.onBlocked && this.onBlocked(e.error);
      }
    };
    r.onend = () => { if (this.running) setTimeout(() => this.running && this._spawn(), 300); };
    this.rec = r;
    try { r.start(); } catch (e) {}
  }
}
window.WakeWord = WakeWord;
