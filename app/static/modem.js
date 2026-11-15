/* Acoustic MFSK modem (browser) matching docs/design.md section 3.2.
 *
 * Transmitter (lecturer laptop):
 *   - Bands: high = 18000 Hz + s*150 Hz; low = 16000 Hz + s*150 Hz (12 symbols: 0-9, MARK=10, REPEAT=11)
 *   - Frame: MARK + 6 digits + weighted checksum ((sum (i+1)*d_i) mod 10)
 *   - REPEAT replaces any digit equal to the previously emitted tone so consecutive tones always differ
 *   - Symbol duration: 90 ms with 8 ms amplitude ramps; ~200 ms inter-frame gap
 *
 * Receiver (student phone):
 *   - Uses getUserMedia + Web Audio AnalyserNode (NEVER MediaRecorder, never records or stores audio)
 *   - Decodes BOTH high and low bands simultaneously so an automatic band switch mid-listen still works
 *   - Requires each symbol for >= 2 consecutive analysis frames above noise floor
 *   - Stops immediately on first valid checksummed frame, or times out after 25 s
 *   - Acquires Screen Wake Lock while listening
 */
window.NochachModem = (() => {
  const BANDS = {
    high: { base: 18000, step: 150 },
    low: { base: 16000, step: 150 },
  };
  const MARK = 10;
  const REPEAT = 11;
  const SYMBOL_COUNT = 12;
  const SYMBOL_S = 0.090;
  const RAMP_S = 0.008;
  const GAP_S = 0.200;
  const LISTEN_TIMEOUT_MS = 25000;
  const MIN_SNR_DB = 7.5;

  function checksum6(digits) {
    let sum = 0;
    for (let i = 0; i < 6; i++) sum += (i + 1) * digits[i];
    return sum % 10;
  }

  function encodeFrame(codeStr) {
    const clean = String(codeStr || '').trim();
    if (!/^\d{6}$/.test(clean)) throw new Error('code must be 6 digits');
    const digits = clean.split('').map(Number);
    const payload = digits.concat([checksum6(digits)]);
    const symbols = [MARK];
    let prevEmitted = MARK;
    for (const d of payload) {
      const sym = (d === prevEmitted) ? REPEAT : d;
      symbols.push(sym);
      prevEmitted = sym;
    }
    return symbols;
  }

  class AcousticTransmitter {
    constructor() {
      this.ctx = null;
      this.master = null;
      this.timer = null;
      this.nextFrameAt = 0;
      this.code = '';
      this.band = 'high';
      this.volume = 0.45;
      this.active = false;
    }

    start(code, band = 'high') {
      this.code = code || '';
      this.band = BANDS[band] ? band : 'high';
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        this.ctx = new AC();
        this.master = this.ctx.createGain();
        this.master.gain.value = this.volume;
        this.master.connect(this.ctx.destination);
      }
      if (this.ctx.state === 'suspended') {
        this.ctx.resume().catch(() => {});
      }
      this.active = true;
      if (!this.timer) {
        this.nextFrameAt = this.ctx.currentTime + 0.05;
        this.timer = setInterval(() => this._tick(), 60);
      }
      this._tick();
    }

    update(code, band) {
      if (code) this.code = code;
      if (band && BANDS[band]) this.band = band;
      if (this.active) this._tick();
    }

    setVolume(v) {
      this.volume = Math.max(0.05, Math.min(0.9, Number(v) || 0.45));
      if (this.master && this.ctx) {
        this.master.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.03);
      }
    }

    needsGesture() {
      return !!(this.ctx && this.ctx.state === 'suspended');
    }

    async resume() {
      if (this.ctx && this.ctx.state === 'suspended') {
        await this.ctx.resume();
      }
    }

    _tick() {
      if (!this.active || !this.ctx || !/^\d{6}$/.test(this.code)) return;
      if (this.ctx.state === 'suspended') return;
      const now = this.ctx.currentTime;
      if (this.nextFrameAt < now + 0.02) this.nextFrameAt = now + 0.03;
      const symbols = encodeFrame(this.code);
      const frameLen = symbols.length * SYMBOL_S + GAP_S;
      while (this.nextFrameAt < now + 0.35) {
        this._scheduleFrame(symbols, this.nextFrameAt, this.band);
        this.nextFrameAt += frameLen;
      }
    }

    _scheduleFrame(symbols, t0, bandName) {
      const { base, step } = BANDS[bandName] || BANDS.high;
      for (let i = 0; i < symbols.length; i++) {
        const ts = t0 + i * SYMBOL_S;
        const te = ts + SYMBOL_S;
        const osc = this.ctx.createOscillator();
        const gain = this.ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(base + symbols[i] * step, ts);
        gain.gain.setValueAtTime(0.0001, ts);
        gain.gain.linearRampToValueAtTime(1.0, ts + RAMP_S);
        gain.gain.setValueAtTime(1.0, te - RAMP_S);
        gain.gain.linearRampToValueAtTime(0.0001, te);
        osc.connect(gain);
        gain.connect(this.master);
        osc.start(ts);
        osc.stop(te + 0.01);
      }
    }

    stop() {
      this.active = false;
      if (this.timer) {
        clearInterval(this.timer);
        this.timer = null;
      }
      if (this.ctx) {
        try { this.ctx.close(); } catch {}
        this.ctx = null;
        this.master = null;
      }
    }
  }

  class BandDecoder {
    constructor(bandName, cfg) {
      this.band = bandName;
      this.base = cfg.base;
      this.step = cfg.step;
      this.candidateSym = null;
      this.candidateRun = 0;
      this.silenceRun = 0;
      this.lastAcceptedSym = null;
      this.collecting = false;
      this.digits = [];
      this.lastSignalDb = -120;
      this.lastFloorDb = -120;
      this.lastSnr = 0;
      this.lastSym = null;
    }

    analyze(bins, sampleRate, fftSize) {
      const maxFreq = sampleRate * 0.49;
      if (this.base + (SYMBOL_COUNT - 1) * this.step >= maxFreq) {
        this.lastSnr = 0;
        return null;
      }
      const dbValues = new Array(SYMBOL_COUNT);
      let bestSym = 0;
      let bestDb = -Infinity;
      for (let s = 0; s < SYMBOL_COUNT; s++) {
        const freq = this.base + s * this.step;
        const bin = Math.round(freq * fftSize / sampleRate);
        let peak = -Infinity;
        for (let b = Math.max(0, bin - 1); b <= Math.min(bins.length - 1, bin + 1); b++) {
          if (bins[b] > peak) peak = bins[b];
        }
        dbValues[s] = peak;
        if (peak > bestDb) {
          bestDb = peak;
          bestSym = s;
        }
      }
      const sorted = dbValues.slice().sort((a, b) => a - b);
      const floorDb = (sorted[5] + sorted[6]) / 2;
      const snr = bestDb - floorDb;
      this.lastSignalDb = bestDb;
      this.lastFloorDb = floorDb;
      this.lastSnr = snr;

      if (snr >= MIN_SNR_DB && bestDb > -98 && Number.isFinite(snr)) {
        this.silenceRun = 0;
        if (bestSym === this.candidateSym) {
          this.candidateRun += 1;
        } else {
          this.candidateSym = bestSym;
          this.candidateRun = 1;
        }
        if (this.candidateRun >= 2) {
          this.lastSym = bestSym;
          if (bestSym !== this.lastAcceptedSym) {
            this.lastAcceptedSym = bestSym;
            return this._pushSymbol(bestSym);
          }
        }
      } else {
        this.candidateSym = null;
        this.candidateRun = 0;
        this.silenceRun += 1;
        if (this.silenceRun >= 2) {
          this.lastAcceptedSym = null;
          this.lastSym = null;
        }
      }
      return null;
    }

    _pushSymbol(sym) {
      if (sym === MARK) {
        this.collecting = true;
        this.digits = [];
        return null;
      }
      if (!this.collecting) return null;
      if (sym <= 9) {
        this.digits.push(sym);
      } else if (sym === REPEAT) {
        if (this.digits.length === 0) {
          this.collecting = false;
          return null;
        }
        this.digits.push(this.digits[this.digits.length - 1]);
      }
      if (this.digits.length === 7) {
        const d = this.digits;
        this.collecting = false;
        this.digits = [];
        if (checksum6(d) === d[6]) {
          return {
            code: d.slice(0, 6).join(''),
            band: this.band,
            signalDb: Math.round(this.lastSignalDb * 10) / 10,
            snr: Math.round(this.lastSnr * 10) / 10,
          };
        }
      }
      return null;
    }
  }

  async function openMicPipeline() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const err = new Error('HTTPS required for microphone');
      err.kind = 'no_https';
      throw err;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    const ctx = new AC();
    if (ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
    } catch (e) {
      if (e.name === 'OverconstrainedError' || e.name === 'ConstraintNotSatisfiedError') {
        try {
          stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (e2) {
          try { ctx.close(); } catch {}
          throw e2;
        }
      } else {
        try { ctx.close(); } catch {}
        if (e.name === 'NotAllowedError' || e.name === 'PermissionDeniedError' || e.name === 'SecurityError') {
          const err = new Error('Microphone permission denied');
          err.kind = 'mic_blocked';
          throw err;
        } else if (e.name === 'NotFoundError' || e.name === 'DevicesNotFoundError') {
          const err = new Error('No microphone found');
          err.kind = 'no_mic';
          throw err;
        } else {
          throw e;
        }
      }
    }
    if (ctx.state === 'suspended') {
      await ctx.resume().catch(() => {});
    }
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 2048;
    analyser.smoothingTimeConstant = 0;
    source.connect(analyser);
    return { stream, ctx, source, analyser };
  }

  class AcousticReceiver {
    constructor() {
      this._stopFn = null;
    }

    stop() {
      if (this._stopFn) {
        const fn = this._stopFn;
        this._stopFn = null;
        fn();
      }
    }

    async listen({ timeoutMs = LISTEN_TIMEOUT_MS, onProgress, onSignal } = {}) {
      this.stop();
      const pipe = await openMicPipeline();
      let wakeLock = null;
      if (navigator.wakeLock && navigator.wakeLock.request) {
        try { wakeLock = await navigator.wakeLock.request('screen'); } catch {}
      }

      const decoders = [
        new BandDecoder('high', BANDS.high),
        new BandDecoder('low', BANDS.low),
      ];
      const bins = new Float32Array(pipe.analyser.frequencyBinCount);
      const started = performance.now();

      return new Promise((resolve) => {
        let finished = false;
        let pollTimer = null;
        let timeoutTimer = null;

        const cleanup = (result) => {
          if (finished) return;
          finished = true;
          this._stopFn = null;
          if (pollTimer) clearInterval(pollTimer);
          if (timeoutTimer) clearTimeout(timeoutTimer);
          try { pipe.source.disconnect(); } catch {}
          try { pipe.stream.getTracks().forEach(t => t.stop()); } catch {}
          try { pipe.ctx.close(); } catch {}
          if (wakeLock) try { wakeLock.release(); } catch {}
          resolve(result);
        };

        this._stopFn = () => cleanup({ status: 'cancelled' });

        timeoutTimer = setTimeout(() => cleanup({ status: 'timeout' }), timeoutMs);

        pollTimer = setInterval(() => {
          if (finished) return;
          pipe.analyser.getFloatFrequencyData(bins);
          const sr = pipe.ctx.sampleRate;
          const fft = pipe.analyser.fftSize;
          for (const dec of decoders) {
            const hit = dec.analyze(bins, sr, fft);
            if (hit) {
              cleanup(Object.assign({ status: 'decoded' }, hit));
              return;
            }
          }
          if (onProgress) {
            const elapsed = performance.now() - started;
            onProgress(Math.min(1, elapsed / timeoutMs), Math.max(0, Math.ceil((timeoutMs - elapsed) / 1000)));
          }
          if (onSignal) {
            onSignal({
              sampleRate: sr,
              high: { db: decoders[0].lastSignalDb, floor: decoders[0].lastFloorDb, snr: decoders[0].lastSnr, sym: decoders[0].lastSym, digits: decoders[0].digits.length },
              low: { db: decoders[1].lastSignalDb, floor: decoders[1].lastFloorDb, snr: decoders[1].lastSnr, sym: decoders[1].lastSym, digits: decoders[1].digits.length },
            });
          }
        }, 20);
      });
    }

    async monitor({ onSample } = {}) {
      this.stop();
      const pipe = await openMicPipeline();
      const decoders = [
        new BandDecoder('high', BANDS.high),
        new BandDecoder('low', BANDS.low),
      ];
      const bins = new Float32Array(pipe.analyser.frequencyBinCount);
      let active = true;
      const timer = setInterval(() => {
        if (!active) return;
        pipe.analyser.getFloatFrequencyData(bins);
        const sr = pipe.ctx.sampleRate;
        const fft = pipe.analyser.fftSize;
        const hits = [];
        for (const dec of decoders) {
          const hit = dec.analyze(bins, sr, fft);
          if (hit) hits.push(hit);
        }
        if (onSample) {
          onSample({
            sampleRate: sr,
            high: { db: decoders[0].lastSignalDb, floor: decoders[0].lastFloorDb, snr: decoders[0].lastSnr, sym: decoders[0].lastSym, digits: decoders[0].digits.slice() },
            low: { db: decoders[1].lastSignalDb, floor: decoders[1].lastFloorDb, snr: decoders[1].lastSnr, sym: decoders[1].lastSym, digits: decoders[1].digits.slice() },
            hits,
          });
        }
      }, 20);

      this._stopFn = () => {
        active = false;
        clearInterval(timer);
        try { pipe.source.disconnect(); } catch {}
        try { pipe.stream.getTracks().forEach(t => t.stop()); } catch {}
        try { pipe.ctx.close(); } catch {}
      };
    }
  }

  function decodeSymbols(symbols) {
    const dec = new BandDecoder('seam', BANDS.high);
    for (const sym of symbols || []) {
      const hit = dec._pushSymbol(sym);
      if (hit) return hit.code;
    }
    return null;
  }

  return {
    BANDS,
    MARK,
    REPEAT,
    encodeFrame,
    decodeSymbols,
    AcousticTransmitter,
    AcousticReceiver,
  };
})();
