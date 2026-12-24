// rt-worker.js - schermo e audio del firmware, fuori dal thread della pagina: cosi' un ridisegno della console non li
// rallenta. Due copie di questo worker: una per lo schermo, una per l'audio. Il formato dei messaggi e' in rx3rt.c.
"use strict";
const W = 1280, H = 800;
const wsUrl = path => `ws://${self.location.host}${path}`;

// Tiene aperto un WebSocket: se cade riprova da solo, finche' non lo si chiude.
function keepOpen(path, onData, onState) {
  let ws = null, closed = false, wait = 250;
  (function open() {
    ws = new WebSocket(wsUrl(path)); ws.binaryType = "arraybuffer";
    ws.onopen = () => { wait = 250; onState(true); };
    ws.onmessage = e => onData(e.data, ws);
    ws.onclose = () => { onState(false); if (!closed) { setTimeout(open, wait); wait = Math.min(2000, wait * 2); } };
  })();
  return () => { closed = true; ws.close(); };
}

// ---------------------------------------------------------------- schermo
let resize = null, setWaves = null;
// Rimpicciolire bene: nella console lo schermo e' ~2,4 volte piu' piccolo del vero. Il drawImage del browser legge solo una
// parte dei pixel, e le righe sottili che scorrono si accendono e si spengono. Qui ogni pixel e' la media esatta di tutti quelli
// che copre, fatta sulla luce (c*c) e non sul numero, cosi' le righe non perdono luminosita'. Ingrandito si usa la curva di
// Mitchell, morbida ma nitida. Dove le onde scorrono (zone, dalla pagina) in orizzontale si usa una campana un po' piu' larga:
// con la media esatta una tacca di un pixel e' ora tutta su un pixel del monitor, ora meta' e meta' su due, 15 volte al secondo,
// e si vede tremolare. Misurato seguendo le tacche: la loro luce cambiava del 24% in piccolo e del 20% ingrandita, ora 13 e 3.
const WAVES = [186, 46, 1084, 494], STILL = [0, 0, 0, 0];
const VERT = `#version 300 es
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1., 0., 1.); }`;
const FRAG = `#version 300 es
precision highp float; precision highp int;
uniform sampler2D src; uniform vec2 size, ratio; uniform vec4 zone; out vec4 o;
const ivec2 last = ivec2(${W - 1}, ${H - 1});
float mitchell(float x) { x = abs(x); return x < 1. ? (7. * x * x * x - 12. * x * x + 16. / 3.) / 6. : x < 2. ? (-7. / 3. * x * x * x + 12. * x * x - 20. * x + 32. / 3.) / 6. : 0.; }
float cover(int i, float lo, float hi) { return max(0., min(float(i + 1), hi) - max(float(i), lo)); }
vec3 at(int x, int y) { return texelFetch(src, clamp(ivec2(x, y), ivec2(0), last), 0).rgb; }
void main() {
  vec2 p = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) * ratio; vec3 sum = vec3(0.); float area = 0.;
  bool down = ratio.x > .999, wave = p.x > zone.x && p.y > zone.y && p.x < zone.z && p.y < zone.w;
  if (!wave && down && ratio.x < 1.001) { o = vec4(at(int(p.x), int(p.y)), 1.); return; }
  float s = .6 * max(ratio.x, 1.); vec2 half_ = .5 * ratio, r = vec2(wave ? 2.7 * s : down ? half_.x : 2., down ? half_.y : 2.);
  ivec2 a = ivec2(floor(p - r)), b = ivec2(ceil(p + r));
  for (int y = a.y; y < b.y; y++) {
    float wy = down ? cover(y, p.y - half_.y, p.y + half_.y) : mitchell(float(y) + .5 - p.y); if (wy == 0.) continue;
    for (int x = a.x; x < b.x; x++) { float d = float(x) + .5 - p.x, w = wy * (wave ? exp(-d * d / (2. * s * s)) : down ? cover(x, p.x - half_.x, p.x + half_.x) : mitchell(d));
      vec3 c = at(x, y); sum += w * (down || wave ? c * c : c); area += w; }
  }
  sum = max(sum / area, 0.); o = vec4(down || wave ? sqrt(sum) : sum, 1.);
}`;
// Disegna con la scheda video; put() carica un rettangolo cambiato, show() ridisegna. null se WebGL non c'e'.
function gpuView(canvas, bytes) {
  // Niente "desynchronized": con quello Edge da' alla tela un piano a parte della scheda video, scalato da lei e mostrato mentre
  // lo si disegna; sulle NVIDIA con due monitor quei piani sfarfallano. Senza, al massimo un giro del monitor in piu' (4 ms a 240 Hz).
  const gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false });
  if (!gl) return null;
  let u = null, zone = STILL;
  const put = (x, y, w, h) => { if (!u) return; gl.pixelStorei(gl.UNPACK_SKIP_PIXELS, x); gl.pixelStorei(gl.UNPACK_SKIP_ROWS, y);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, bytes); };
  const show = () => { if (!u) return; const w = canvas.width, h = canvas.height;
    gl.viewport(0, 0, w, h); gl.uniform2f(u.size, w, h); gl.uniform2f(u.ratio, W / w, H / h); gl.uniform4f(u.zone, ...zone); gl.drawArrays(gl.TRIANGLES, 0, 3); };
  const init = () => {
    const prog = gl.createProgram();
    for (const [kind, code] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]]) {
      const sh = gl.createShader(kind); gl.shaderSource(sh, code); gl.compileShader(sh); gl.attachShader(prog, sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(sh));
    }
    gl.linkProgram(prog); gl.useProgram(prog);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture()); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, W, H);
    for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST);
    gl.pixelStorei(gl.UNPACK_ROW_LENGTH, W);
    u = { size: gl.getUniformLocation(prog, "size"), ratio: gl.getUniformLocation(prog, "ratio"), zone: gl.getUniformLocation(prog, "zone") };
    put(0, 0, W, H); show();
  };
  // la scheda video puo' azzerarsi (driver aggiornato, PC sospeso): si ricomincia da capo
  canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); u = null; });
  canvas.addEventListener("webglcontextrestored", init);
  init(); return { put, show, waves: on => { zone = on ? WAVES : STILL; show(); } };
}
// Senza WebGL: rimpicciolisce il browser, come viene.
function plainView(canvas, img) {
  const back = new OffscreenCanvas(W, H), ctx = back.getContext("2d", { alpha: false }), view = canvas.getContext("2d", { alpha: false });
  return { put: (x, y, w, h) => ctx.putImageData(img, 0, 0, x, y, w, h), show: () => {
    view.imageSmoothingEnabled = canvas.width !== W; view.imageSmoothingQuality = "high"; view.drawImage(back, 0, 0, canvas.width, canvas.height); } };
}
function screen(canvas) {
  const img = new ImageData(W, H), px = new Uint32Array(img.data.buffer);
  const { put, show, waves } = gpuView(canvas, new Uint8Array(img.data.buffer)) || plainView(canvas, img);
  setWaves = on => waves?.(on);
  resize = (w, h) => { if (w > 0 && h > 0 && (w !== canvas.width || h !== canvas.height)) { canvas.width = w; canvas.height = h; show(); } };
  let frames = 0, bytes = 0, lost = 0, lost0 = 0, t0 = performance.now();
  const ack = new Uint8Array(1);
  keepOpen("/ws/screen", (buf, ws) => {
    const u = new Uint32Array(buf), rows = u[1];
    let i = 2, by0 = -1, by1 = -1, bx0 = 0, bx1 = 0;
    const flush = () => { if (by0 >= 0) put(bx0, by0, bx1 - bx0, by1 - by0 + 1); };
    for (let r = 0; r < rows; r++) {
      const y = u[i] & 0xffff, x0 = u[i++] >>> 16, n = u[i] & 0xffff, up = u[i++] >>> 16;
      let p = y * W + x0; const end = p + n, off = up ? W : 0;
      while (p < end) {
        const c = u[i++]; let same = c >>> 16, diff = c & 0xffff;
        if (off) while (same--) { px[p] = px[p - off]; p++; } else p += same;
        while (diff--) { px[p] = px[p - off] ^ u[i++]; p++; }
      }
      // righe vicine: un rettangolo solo
      if (by0 >= 0 && y <= by1 + 4) { by1 = y; if (x0 < bx0) bx0 = x0; if (x0 + n > bx1) bx1 = x0 + n; }
      else { flush(); by0 = by1 = y; bx0 = x0; bx1 = x0 + n; }
    }
    flush();
    if (rows) show();
    ws.send(ack);
    if (rows) frames++;
    bytes += buf.byteLength; lost = u[0];
  }, on => { if (on) { px.fill(0); lost = lost0 = 0; } postMessage({ screen: on }); });       // il bridge riparte da un fotogramma nero
  setInterval(() => { const t = performance.now();
    postMessage({ drawn: frames * 1000 / (t - t0), lost: (lost - lost0) * 1000 / (t - t0), kbs: bytes / (t - t0) }); frames = bytes = 0; lost0 = lost; t0 = t; }, 1000);
}

// ---------------------------------------------------------------- audio: dal WebSocket all'anello letto dall'AudioWorklet
let stopAudio = null;
function audio({ sab, frames, src }) {
  if (stopAudio) stopAudio();
  const head = new Int32Array(sab, 0, 16), ring = new Int16Array(sab, 64, frames * 2);
  let w = Atomics.load(head, 0);
  stopAudio = keepOpen(`/ws/audio?src=${src}`, buf => {
    const d = new Int16Array(buf), at = (w & (frames - 1)) * 2, first = Math.min(d.length, ring.length - at);
    ring.set(d.subarray(0, first), at); if (first < d.length) ring.set(d.subarray(first), 0);
    w = (w + d.length / 2) | 0; Atomics.store(head, 0, w);
  }, on => postMessage({ audio: on }));
}

onmessage = e => { const m = e.data; if (m.canvas) screen(m.canvas); else if (m.size) resize?.(...m.size); else if ("waves" in m) setWaves?.(m.waves); else if (m.sab) audio(m); else if (m.stop && stopAudio) { stopAudio(); stopAudio = null; } };
