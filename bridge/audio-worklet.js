// audio-worklet.js - plays the firmware's samples with the least possible delay.
// The worker writes into the ring (SharedArrayBuffer), here it is read; where memory cannot be shared, the pieces come as messages and
// the ring is written here. The reserve adjusts itself: the lowest point it
// falls to is watched and kept at `margin`, changing the speed very slightly (0.4% at most, it is not heard).
// If the reserve runs out (a gap) it fades, waits a moment and from then on keeps a slightly higher margin; if it does
// not happen for 20 seconds, the margin falls again. If instead the reserve is too large (the page had stopped a moment) it jumps
// at once to the present, with a crossfade of one block between the old point and the new. From 44.1 kHz to the card's rate it is a 16-point
// sinc, with the same fractional reading that the speed needs.
"use strict";
const TAPS = 16, PHASES = 256, HALF = TAPS / 2;
const RATE_IN = 44100, ms = v => v * RATE_IN / 1000;

class Rx3Audio extends AudioWorkletProcessor {
  constructor(o) {
    super();
    const { sab, frames } = o.processorOptions;
    const memory = sab || new ArrayBuffer(64 + frames * 4);
    this.head = new Int32Array(memory, 0, 16); this.ring = new Int16Array(memory, 64, frames * 2); this.mask = frames - 1; this.tell = !sab;
    this.port.onmessage = e => { e.data.onmessage = m => this.take(new Int16Array(m.data)); };
    this.step = RATE_IN / sampleRate; this.speed = 0;
    const cut = Math.min(1, 1 / this.step) * .96;
    this.fir = new Float32Array((PHASES + 1) * TAPS);
    for (let p = 0; p <= PHASES; p++) {
      let sum = 0;
      for (let k = 0; k < TAPS; k++) { const x = k - HALF + 1 - p / PHASES, a = Math.PI * x * cut, win = Math.abs(x) >= HALF ? 0 : .42 + .5 * Math.cos(Math.PI * x / HALF) + .08 * Math.cos(2 * Math.PI * x / HALF);
        sum += this.fir[p * TAPS + k] = (x === 0 ? 1 : Math.sin(a) / a) * win; }
      for (let k = 0; k < TAPS; k++) this.fir[p * TAPS + k] /= sum;
    }
    this.pos = Atomics.load(this.head, 0); this.frac = 0; this.on = false; this.gain = 0;
    this.margin = ms(3); this.low = 1e9; this.winLeft = 0; this.calm = 0; this.gaps = 0; this.lastL = this.lastR = 0;
    this.before = this.margin; this.waited = 0; this.age = 0; this.jump = 0;
  }
  process(_, [out]) {
    const L = out[0], R = out[1] || out[0], n = L.length, head = this.head, ring = this.ring, mask = this.mask, fir = this.fir;
    const need = n * this.step * 1.01 + TAPS;
    let fill = (Atomics.load(head, 0) - this.pos) | 0; this.age += n;
    if (fill > ms(250) || fill < 0) { this.pos = (this.pos + fill - Math.ceil(need + this.margin)) | 0; fill = Math.ceil(need + this.margin); this.gain = 0; this.low = 1e9; }   // fallen behind: jump to the present
    if (!this.on) {
      this.waited += n;
      if (fill < need + this.margin) { this.tail(L, R, n); Atomics.store(head, 3, fill); return true; }
      if (fill > need + this.margin + ms(4)) this.pos = (this.pos + fill - Math.ceil(need + this.margin)) | 0;
      if (this.waited > sampleRate * .15) this.margin = this.before;            // it was not a gap: the firmware has started again
      this.on = true; this.gain = 0; this.low = 1e9; this.winLeft = ms(250); this.speed = 0;
    } else if (fill < need) {
      this.on = false; this.gaps++; this.calm = 0; this.waited = 0; this.before = this.margin; this.margin = Math.min(ms(60), this.margin + ms(this.age < 4 * sampleRate ? .5 : 3));   // gaps while the page is opening do not count
      Atomics.store(head, 2, this.gaps);
      this.tail(L, R, n); return true;
    }
    this.low = Math.min(this.low, fill - need);
    const jump = this.jump; this.jump = 0;
    const inc = this.step * (1 + this.speed); let pos = this.pos, frac = this.frac, g = this.gain;
    for (let i = 0; i < n; i++) {
      const ph = frac * PHASES, p0 = ph | 0, m = ph - p0, a = p0 * TAPS; let l = 0, r = 0;
      for (let k = 0; k < TAPS; k++) { const c = fir[a + k] + (fir[a + k + TAPS] - fir[a + k]) * m, j = ((pos + k) & mask) << 1; l += ring[j] * c; r += ring[j + 1] * c; }
      if (jump) { let l2 = 0, r2 = 0; const t = (i + 1) / n;
        for (let k = 0; k < TAPS; k++) { const c = fir[a + k] + (fir[a + k + TAPS] - fir[a + k]) * m, j = ((pos + jump + k) & mask) << 1; l2 += ring[j] * c; r2 += ring[j + 1] * c; }
        l += (l2 - l) * t; r += (r2 - r) * t; }
      if (g < 1) g = Math.min(1, g + 1 / 256);
      L[i] = l * g / 32768; R[i] = r * g / 32768;
      frac += inc; const w = frac | 0; pos += w; frac -= w;
    }
    this.pos = (pos + jump) | 0; this.frac = frac; this.gain = g; this.lastL = L[n - 1]; this.lastR = R[n - 1];
    this.winLeft -= n * this.step;
    if (this.winLeft <= 0) {
      if (this.tell) this.port.postMessage(head);
      if (this.low - this.margin > ms(12)) this.jump = Math.floor(this.low - this.margin);
      this.winLeft = ms(250); this.speed = Math.max(-.004, Math.min(.004, (this.low - this.margin) / RATE_IN)); this.low = 1e9;
      this.calm += .25; if (this.calm > 20) { this.calm = 15; this.margin = Math.max(ms(2), this.margin - ms(.5)); }
    }
    Atomics.store(head, 3, fill); Atomics.store(head, 4, this.margin);
    return true;
  }
  take(d) {
    const ring = this.ring, at = (this.head[0] & this.mask) * 2, first = Math.min(d.length, ring.length - at);
    ring.set(d.subarray(0, first), at); if (first < d.length) ring.set(d.subarray(first), 0);
    this.head[0] = (this.head[0] + d.length / 2) | 0;
  }
  tail(L, R, n) { for (let i = 0; i < n; i++) { this.lastL *= .97; this.lastR *= .97; L[i] = this.lastL; R[i] = this.lastR; } }
}
registerProcessor("rx3-audio", Rx3Audio);
