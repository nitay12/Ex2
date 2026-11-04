// Acoustic MFSK modem shared by the lecturer (transmit) and student (receive) pages.
//
// Frame: MARK, then 6 code digits, then 1 checksum digit. Each symbol is a pure
// tone at base + symbol * spacing (digits 0-9, MARK = 10), separated by short
// silences so repeated digits stay distinguishable.

const Modem = (() => {
  const MARK = 10;
  const DIGITS = 6;
  const TIMING = { mark: 0.2, tone: 0.12, gap: 0.08, pause: 0.4, ramp: 0.006 };

  // Receiver tuning.
  const FFT_SIZE = 1024;
  const TICK_MS = 10;
  const MIN_SNR_DB = 12;   // best tone above the noise floor
  const MIN_SEP_DB = 8;    // best tone above the runner-up tone
  const MODE_WINDOW = 5;   // ticks smoothed per decision
  const MIN_RUN = 4;       // ticks a symbol must last to count
  const FRAME_TIMEOUT_MS = 3000;

  const freq = (cfg, sym) => cfg.base + sym * cfg.spacing;
  const checksum = (digits) => digits.reduce((sum, d, i) => sum + (i + 1) * d, 0) % 10;

  function frameSymbols(code) {
    const digits = [...code].map(Number);
    return [MARK, ...digits, checksum(digits)];
  }

  class Transmitter {
    constructor(cfg, getCode) {
      this.cfg = cfg;
      this.getCode = getCode;
      this.volume = 0.8;
    }

    async start() {
      this.ctx = new AudioContext();
      await this.ctx.resume();
      this.osc = this.ctx.createOscillator();
      this.gain = this.ctx.createGain();
      this.gain.gain.value = 0;
      this.osc.connect(this.gain).connect(this.ctx.destination);
      this.osc.start();
      this.next = this.ctx.currentTime + 0.1;
      this.timer = setInterval(() => this.pump(), 100);
    }

    // Keep ~1.5 s of frames scheduled ahead of the audio clock.
    pump() {
      while (this.next < this.ctx.currentTime + 1.5) {
        const code = this.getCode();
        if (!code) {
          this.next = this.ctx.currentTime + 0.2;
          return;
        }
        this.next = this.scheduleFrame(code, Math.max(this.next, this.ctx.currentTime + 0.05));
      }
    }

    scheduleFrame(code, t) {
      const g = this.gain.gain;
      const f = this.osc.frequency;
      frameSymbols(code).forEach((sym, i) => {
        const dur = i === 0 ? TIMING.mark : TIMING.tone;
        f.setValueAtTime(freq(this.cfg, sym), t);
        g.setValueAtTime(0, t);
        g.linearRampToValueAtTime(this.volume, t + TIMING.ramp);
        g.setValueAtTime(this.volume, t + dur - TIMING.ramp);
        g.linearRampToValueAtTime(0, t + dur);
        t += dur + TIMING.gap;
      });
      return t + TIMING.pause;
    }

    stop() {
      clearInterval(this.timer);
      this.ctx?.close();
      this.ctx = null;
    }
  }

  class Receiver {
    // callbacks: onCode(code), onSymbol(sym), onBadFrame(symbols), onTick(detection)
    constructor(cfg, callbacks) {
      this.cfg = cfg;
      this.cb = callbacks;
    }

    async start() {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
      this.ctx = new AudioContext();
      await this.ctx.resume();
      const source = this.ctx.createMediaStreamSource(this.stream);
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = FFT_SIZE;
      this.analyser.smoothingTimeConstant = 0;
      // Some browsers only pull audio through nodes that reach the destination.
      const mute = this.ctx.createGain();
      mute.gain.value = 0;
      source.connect(this.analyser).connect(mute).connect(this.ctx.destination);

      this.spectrum = new Float32Array(this.analyser.frequencyBinCount);
      this.binHz = this.ctx.sampleRate / FFT_SIZE;
      this.history = [];
      this.run = { sym: null, len: 0 };
      this.frame = null;
      this.timer = setInterval(() => this.tick(), TICK_MS);
    }

    stop() {
      clearInterval(this.timer);
      this.stream?.getTracks().forEach((t) => t.stop());
      this.ctx?.close();
      this.ctx = null;
    }

    level(f) {
      const b = Math.round(f / this.binHz);
      return Math.max(this.spectrum[b - 1], this.spectrum[b], this.spectrum[b + 1]);
    }

    detect() {
      this.analyser.getFloatFrequencyData(this.spectrum);
      const levels = [];
      for (let k = 0; k <= MARK; k++) levels.push(this.level(freq(this.cfg, k)));

      // Noise floor: median of the bins just below the band.
      const lo = Math.max(1, Math.round((this.cfg.base - 1200) / this.binHz));
      const hi = Math.round((this.cfg.base - 300) / this.binHz);
      const below = Array.from(this.spectrum.slice(lo, hi)).sort((a, b) => a - b);
      const noise = below[Math.floor(below.length / 2)];

      const order = levels.map((_, k) => k).sort((a, b) => levels[b] - levels[a]);
      const [best, second] = order;
      const ok = levels[best] - noise > MIN_SNR_DB && levels[best] - levels[second] > MIN_SEP_DB;
      return { sym: ok ? best : null, levels, noise };
    }

    tick() {
      const d = this.detect();
      this.history.push(d.sym);
      if (this.history.length > MODE_WINDOW) this.history.shift();
      const sym = mode(this.history);

      if (sym === this.run.sym) {
        this.run.len++;
      } else {
        this.endRun();
        this.run = { sym, len: 1 };
      }
      this.cb.onTick?.({ ...d, smoothed: sym });
    }

    endRun() {
      const { sym, len } = this.run;
      if (sym === null || len < MIN_RUN) return;
      this.cb.onSymbol?.(sym);

      if (sym === MARK) {
        this.frame = { symbols: [], started: performance.now() };
        return;
      }
      if (!this.frame) return;
      if (performance.now() - this.frame.started > FRAME_TIMEOUT_MS) {
        this.frame = null;
        return;
      }
      this.frame.symbols.push(sym);
      if (this.frame.symbols.length === DIGITS + 1) {
        const symbols = this.frame.symbols;
        this.frame = null;
        const digits = symbols.slice(0, DIGITS);
        if (checksum(digits) === symbols[DIGITS]) this.cb.onCode?.(digits.join(""));
        else this.cb.onBadFrame?.(symbols);
      }
    }
  }

  function mode(values) {
    const counts = new Map();
    let best = null;
    let bestCount = 0;
    for (const v of values) {
      const c = (counts.get(v) || 0) + 1;
      counts.set(v, c);
      if (c > bestCount) [best, bestCount] = [v, c];
    }
    return best;
  }

  const FRAME_SECONDS = TIMING.mark + TIMING.gap + (DIGITS + 1) * (TIMING.tone + TIMING.gap) + TIMING.pause;

  return { Transmitter, Receiver, MARK, FRAME_SECONDS, frameSymbols, checksum };
})();
