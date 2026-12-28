(out, hostMeasure, gc, compat, NAMES) => {
  'use strict';
  const G = globalThis, fin = Number.isFinite, MAX_WORDS = 1 << 22;
  let needed = null;
  const chromeOnly = what => { const e = new Error(`@browser ${what}`); needed ??= e; throw e; };

  let B = new Float32Array(1 << 16), n = 0, cur = null, now = 0, seed = 1;
  let V = new Uint8Array(1 << 14), P = new Float32Array(1 << 16), nv = 0, np = 0, sv = 0, sp = 0, open = false;
  let strs = [], strIx = new Map(), freed = [], made = 0, born = 0, logs = [];
  const full = () => { throw new RangeError('too many drawing commands in one frame'); };
  const room = k => {
    if (n + k <= B.length) return;
    if (n + k > MAX_WORDS) full();
    const b = new Float32Array(Math.max(B.length * 2, n + k)); b.set(B); B = b;
  };
  const roomP = () => {
    if (nv + 8 > V.length) { const v = new Uint8Array(V.length * 2); v.set(V); V = v; }
    if (np + 16 > P.length) { if (np * 2 > MAX_WORDS) full(); const p = new Float32Array(P.length * 2); p.set(P); P = p; }
  };
  const seg = () => { B[n++] = 52; B[n++] = nv - sv; B[n++] = (np - sp) / 2; sv = nv; sp = np; };
  const put = (o, ...a) => { room(a.length + 8); if (nv > sv) seg(); B[n++] = o; for (const v of a) B[n++] = v; };
  const put1 = (o, a) => { room(8); if (nv > sv) seg(); B[n++] = o; B[n++] = a; };
  const S = s => { let i = strIx.get(s); if (i === undefined) { i = strs.length; strs.push(s); strIx.set(s, i); } return i; };
  const use = c => { room(8); if (nv > sv) seg(); if (cur) cur.open = open; open = !!c.open; B[n++] = 1; B[n++] = c.canvas.sid; cur = c; };
  const registry = new FinalizationRegistry(id => freed.push(id));
  const track = o => { registry.register(o, o.sid); born++; };

  const local = compat(G, chromeOnly, { now: () => now });
  G.performance = { now: () => now, timeOrigin: 0 };
  Math.random = () => {
    seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };

  const colors = new Map();
  const colorOf = v => {
    let c = colors.get(v);
    if (c === undefined) {
      const [ok, r, g, b, a] = hostMeasure('\x01color', v), two = +a.toFixed(2), hex = x => x.toString(16).padStart(2, '0');
      c = !ok ? null : a === 1 ? `#${hex(r)}${hex(g)}${hex(b)}` : `rgba(${r}, ${g}, ${b}, ${Math.round(two * 255) === Math.round(a * 255) ? two : +a.toFixed(3)})`;
      if (colors.size > 1000) colors.clear();
      colors.set(v, c);
    }
    return c;
  };

  const defaults = () => ({ fillStyle: '#000000', strokeStyle: '#000000', fg: null, sg: null, fv: null, sv: null, globalAlpha: 1,
    globalCompositeOperation: 'source-over', lineWidth: 1, lineCap: 'butt', lineJoin: 'miter', miterLimit: 10, dash: [], lineDashOffset: 0,
    shadowBlur: 0, shadowColor: 'rgba(0, 0, 0, 0)', shadowOffsetX: 0, shadowOffsetY: 0, font: '10px sans-serif', textAlign: 'start',
    textBaseline: 'alphabetic', filter: 'none', imageSmoothingEnabled: true, letterSpacing: '0px', direction: 'ltr', fontKerning: 'auto', fontStretch: 'normal', fontVariantCaps: 'normal',
    textRendering: 'auto', wordSpacing: '0px', imageSmoothingQuality: 'low', m: [1, 0, 0, 1, 0, 0] });

  const mul = (m, a, b, c, d, e, f) => [m[0] * a + m[2] * b, m[1] * a + m[3] * b, m[0] * c + m[2] * d, m[1] * c + m[3] * d,
    m[0] * e + m[2] * f + m[4], m[1] * e + m[3] * f + m[5]];
  const six = m => [m.a, m.b, m.c, m.d, m.e, m.f];
  class DOMMatrix {
    constructor(v) {
      if (v !== undefined && !(Array.isArray(v) && v.length === 6)) chromeOnly('DOMMatrix from anything but six numbers');
      [this.a, this.b, this.c, this.d, this.e, this.f] = v || [1, 0, 0, 1, 0, 0];
    }
    transformPoint(p = {}) { const { x = 0, y = 0 } = p; return { x: this.a * x + this.c * y + this.e, y: this.b * x + this.d * y + this.f, z: p.z || 0, w: p.w === undefined ? 1 : p.w }; }
    multiply(m) { return new DOMMatrix(mul(six(this), ...six(m))); }
    translate(x = 0, y = 0) { return new DOMMatrix(mul(six(this), 1, 0, 0, 1, x, y)); }
    scale(x = 1, y = x) { return new DOMMatrix(mul(six(this), x, 0, 0, y, 0, 0)); }
    rotate(deg = 0) { const r = deg * Math.PI / 180, c = Math.cos(r), s = Math.sin(r); return new DOMMatrix(mul(six(this), c, s, -s, c, 0, 0)); }
    inverse() {
      const { a, b, c, d, e, f } = this, k = a * d - b * c;
      return new DOMMatrix([d / k, -b / k, -c / k, a / k, (c * f - d * e) / k, (b * e - a * f) / k]);
    }
  }
  class CanvasGradient {
    constructor(kind, a) { this.kind = kind; this.a = a; this.stops = []; this.v = 0; }
    addColorStop(o, c) {
      if (!(o >= 0 && o <= 1)) throw new RangeError('addColorStop: the offset must be between 0 and 1');
      if (!colorOf(String(c))) throw new SyntaxError(`addColorStop: '${c}' is not a colour`);
      this.stops.push([+o, String(c)]); this.v++;
    }
    emit(o) {
      put(o, this.kind, this.a.length, this.stops.length, ...this.a);
      for (const s of this.stops) { room(8); B[n++] = s[0]; B[n++] = S(s[1]); }
    }
  }
  class CanvasPattern {
    constructor(src, rep) { this.sid = made++; this.m = [1, 0, 0, 1, 0, 0]; this.v = 0; track(this); put(53, this.sid, src.sid, S(rep || 'repeat')); }
    setTransform(m) { this.m = six(m || new DOMMatrix()); this.v++; }
    emit(o) { put(o + 23, this.sid, ...this.m); }
  }

  const radii = r => {
    let v = (r === undefined ? [0] : Array.isArray(r) ? r : [r]).map(x => (typeof x === 'object' ? x.x : +x));
    v = v.length === 1 ? [v[0], v[0], v[0], v[0]] : v.length === 2 ? [v[0], v[1], v[0], v[1]] : v.length === 3 ? [v[0], v[1], v[2], v[1]] : v.slice(0, 4);
    if (v.some(x => x < 0)) throw new RangeError('roundRect: a radius is negative');
    return v;
  };

  const PATH = {
    moveTo(x, y) { if (!fin(x - y)) return; if (cur !== this) use(this); roomP(); V[nv++] = 0; P[np++] = x; P[np++] = y; open = true; },
    lineTo(x, y) { if (!fin(x - y)) return; if (cur !== this) use(this); roomP(); V[nv++] = open ? 1 : 0; P[np++] = x; P[np++] = y; open = true; },
    quadraticCurveTo(a, b, x, y) {
      if (!fin(a - b - x - y)) return;
      if (cur !== this) use(this);
      if (!open) this.moveTo(a, b);
      roomP(); V[nv++] = 2; P[np++] = a; P[np++] = b; P[np++] = x; P[np++] = y;
    },
    bezierCurveTo(a, b, c, d, x, y) {
      if (!fin(a - b - c - d - x - y)) return;
      if (cur !== this) use(this);
      if (!open) this.moveTo(a, b);
      roomP(); V[nv++] = 4; P[np++] = a; P[np++] = b; P[np++] = c; P[np++] = d; P[np++] = x; P[np++] = y;
    },
    arc(x, y, r, a0, a1, ccw) {
      if (!fin(x - y - r - a0 - a1)) return;
      if (r < 0) throw new RangeError('arc: the radius is negative');
      if (cur !== this) use(this);
      put(11, x, y, r, a0, a1, ccw ? 1 : 0); open = true;
    },
    arcTo(a, b, c, d, r) {
      if (!fin(a - b - c - d - r)) return;
      if (r < 0) throw new RangeError('arcTo: the radius is negative');
      if (cur !== this) use(this);
      if (!open) this.moveTo(a, b);
      put(12, a, b, c, d, r);
    },
    ellipse(x, y, rx, ry, rot, a0, a1, ccw) {
      if (!fin(x - y - rx - ry - rot - a0 - a1)) return;
      if (rx < 0 || ry < 0) throw new RangeError('ellipse: a radius is negative');
      if (cur !== this) use(this);
      put(13, x, y, rx, ry, rot, a0, a1, ccw ? 1 : 0); open = true;
    },
    rect(x, y, w, h) { if (!fin(x - y - w - h)) return; if (cur !== this) use(this); put(14, x, y, w, h); open = true; },
    roundRect(x, y, w, h, r) { if (!fin(x - y - w - h)) return; if (cur !== this) use(this); put(15, x, y, w, h, ...radii(r)); open = true; },
    closePath() { if (cur !== this) use(this); if (!open) return; roomP(); V[nv++] = 5; },
    svgPath(d) { if (cur !== this) use(this); put1(54, S(d)); open = true; },
    subPath(c, m) { const was = open; put1(46, 1); open = false; for (const [k, a] of c) this[k](...a); put(55, ...m); open = was || c.length > 0; },
  };
  class Path2D {
    constructor(src) { this.c = typeof src === 'string' ? [['svgPath', [src]]] : src ? src.c.slice() : []; }
    addPath(p, m) { if (m) this.c.push(['subPath', [p.c.slice(), six(m)]]); else for (const c of p.c.slice()) this.c.push(c); }
  }
  for (const k of Object.keys(PATH)) Path2D.prototype[k] = function (...a) { this.c.push([k, a]); };

  const TextMetrics = {};
  const metrics = new Map();
  const measure = (font, text) => {
    const k = font + '\n' + text;
    let m = metrics.get(k);
    if (!m) { if (metrics.size > 4000) metrics.clear(); metrics.set(k, m = hostMeasure(font, text)); }
    return m;
  };

  class CanvasRenderingContext2D {
    constructor(canvas) { this.canvas = canvas; this.s = defaults(); this.stack = []; }
    save() { if (cur !== this) use(this); put(2); this.stack.push(this.s); this.s = Object.assign({}, this.s); }
    restore() { if (!this.stack.length) return; if (cur !== this) use(this); put(3); this.s = this.stack.pop(); }
    reset() { if (cur !== this) use(this); put(47); this.s = defaults(); this.stack = []; open = false; }
    transform(a, b, c, d, e, f) {
      if (!fin(a - b - c - d - e - f)) return;
      if (cur !== this) use(this);
      put(4, a, b, c, d, e, f); this.s.m = mul(this.s.m, a, b, c, d, e, f);
    }
    translate(x, y) { this.transform(1, 0, 0, 1, +x, +y); }
    scale(x, y) { this.transform(+x, 0, 0, +y, 0, 0); }
    rotate(a) { const c = Math.cos(a), s = Math.sin(a); this.transform(c, s, -s, c, 0, 0); }
    setTransform(a, b, c, d, e, f) {
      if (a === undefined) { a = d = 1; b = c = e = f = 0; } else if (typeof a === 'object') ({ a, b, c, d, e, f } = a);
      if (!fin(a - b - c - d - e - f)) return;
      if (cur !== this) use(this);
      put(5, a, b, c, d, e, f); this.s.m = [+a, +b, +c, +d, +e, +f];
    }
    resetTransform() { this.setTransform(1, 0, 0, 1, 0, 0); }
    getTransform() { return new DOMMatrix(this.s.m); }
    beginPath() { if (cur !== this) use(this); put(6); open = false; }
    fill(a, b) { this.painted(17, a, b); }
    stroke(a) { this.painted(18, a); }
    clip(a, b) { this.painted(19, a, b); }
    painted(o, a, b) {
      if (cur !== this) use(this);
      const p = a instanceof Path2D ? a : null, was = open;
      if (p) { put1(46, 1); open = false; for (const [k, v] of p.c) this[k](...v); }
      if (o !== 19) this.source(o === 18);
      put1(o, (p ? b : a) === 'evenodd' ? 1 : 0);
      if (p) { put1(46, 0); open = was; }
    }
    source(stroke) {
      const s = this.s, g = stroke ? s.sg : s.fg, v = stroke ? 'sv' : 'fv';
      if (g && (s[v] === null || s[v][0] !== g || s[v][1] !== g.v)) { g.emit(stroke ? 26 : 25); s[v] = [g, g.v]; }
    }
    box(o, stroke, x, y, w, h) { if (!fin(x - y - w - h)) return; if (cur !== this) use(this); if (o !== 22) this.source(stroke); put(o, x, y, w, h); }
    fillRect(x, y, w, h) { this.box(20, false, x, y, w, h); }
    strokeRect(x, y, w, h) { this.box(21, true, x, y, w, h); }
    clearRect(x, y, w, h) { this.box(22, false, x, y, w, h); }
    fillText(t, x, y, mw) { this.text(0, t, x, y, mw); }
    strokeText(t, x, y, mw) { this.text(1, t, x, y, mw); }
    text(stroke, t, x, y, mw) {
      if (!fin(x - y)) return;
      if (cur !== this) use(this);
      this.source(!!stroke);
      put(39, stroke, S(String(t).replace(/[\t\n\v\f\r]/g, ' ')), x, y, mw === undefined ? -1 : mw);
    }
    measureText(t) {
      const s = this.s, [w, asc, desc, size, l, top, r, bottom, em] = measure(s.font + '|' + s.letterSpacing, String(t));
      const dx = { center: w / 2, right: w, end: w }[s.textAlign] || 0;
      const dy = { top: em, hanging: asc * 0.8, middle: em - size / 2, bottom: em - size, ideographic: -desc }[s.textBaseline] || 0;
      return { __proto__: TextMetrics, width: w, fontBoundingBoxAscent: asc - dy, fontBoundingBoxDescent: desc + dy, actualBoundingBoxLeft: dx - l,
        actualBoundingBoxRight: r - dx, actualBoundingBoxAscent: -top - dy, actualBoundingBoxDescent: bottom + dy };
    }
    setLineDash(d) {
      d = Array.from(d, Number);
      if (d.some(v => !fin(v) || v < 0)) return;
      if (cur !== this) use(this);
      if (d.length & 1) d = d.concat(d);
      this.s.dash = d; put(33, d.length, ...d);
    }
    getLineDash() { return this.s.dash.slice(); }
    createLinearGradient(a, b, c, d) { return new CanvasGradient(0, [a, b, c, d]); }
    createRadialGradient(a, b, r0, c, d, r1) { return new CanvasGradient(1, [a, b, r0, c, d, r1]); }
    createConicGradient(a, x, y) { return new CanvasGradient(2, [a, x, y]); }
    createPattern(c, rep) { return new CanvasPattern(picture(c, 'createPattern'), rep); }
    drawImage(img, ...a) {
      const i = picture(img, 'drawImage'), w = i.width, h = i.height;
      const r = a.length === 2 ? [0, 0, w, h, a[0], a[1], w, h] : a.length === 4 ? [0, 0, w, h, ...a] : a;
      if (!fin(r.reduce((x, y) => x - y, 0))) return;
      if (cur !== this) use(this);
      put(44, i.sid, ...r);
    }
  }
  Object.assign(CanvasRenderingContext2D.prototype, PATH);

  const paints = new Set(['fillStyle', 'strokeStyle', 'shadowColor']);
  const prop = (name, fn) => Object.defineProperty(CanvasRenderingContext2D.prototype, name, {
    get() { const v = this.s[name]; return paints.has(name) && typeof v === 'string' ? colorOf(v) || chromeOnly(`reading back ${name}`) : v; }, set(v) { if (cur !== this) use(this); fn(this.s, v); }, configurable: true });
  const num = (name, o, ok) => prop(name, (s, v) => { v = +v; if (!fin(v) || !ok(v) || s[name] === v) return; s[name] = v; put1(o, v); });
  const word = (name, o, ok) => prop(name, (s, v) => { v = String(v); if (s[name] === v || (ok && !ok(v))) return; s[name] = v; put1(o, S(v)); });
  const style = (name, g, seen, o) => prop(name, (s, v) => {
    if (v instanceof CanvasGradient || v instanceof CanvasPattern) { s[name] = v; s[g] = v; return; }
    v = String(v);
    if (s[name] === v) return;
    s[name] = v; s[g] = null; s[seen] = null; put1(o, S(v));
  });
  const positive = v => v > 0, any = () => true;
  style('fillStyle', 'fg', 'fv', 23); style('strokeStyle', 'sg', 'sv', 24);
  num('globalAlpha', 27, v => v >= 0 && v <= 1); num('lineWidth', 29, positive); num('miterLimit', 32, positive);
  num('lineDashOffset', 34, any); num('shadowBlur', 35, v => v >= 0); num('shadowOffsetX', 37, any); num('shadowOffsetY', 38, any);
  word('globalCompositeOperation', 28); word('lineCap', 30); word('lineJoin', 31); word('shadowColor', 36);
  const SIZE = /[\d.](px|pt|em|rem)(\s*\/\s*\S+)?\s+\S/, OTHER = /[\d.](%|ex|ch|v[wh]|vmin|vmax|mm|cm|in|pc|q)[\s/]|(^|\s)(x{0,2}-?(small|large)|medium|smaller|larger|calc\()|(^|\s)(small-caps|(ultra-|extra-|semi-)?(condensed|expanded))\s/i;
  word('font', 40, v => (OTHER.test(v) ? chromeOnly(`the font "${v.slice(0, 60)}"`) : SIZE.test(v))); word('textAlign', 41); word('textBaseline', 42); word('filter', 43); word('letterSpacing', 51, v => /^-?[\d.]+px$/.test(v) || chromeOnly(`letterSpacing ${v}`));
  const fixed = (name, ...ok) => prop(name, (s, v) => { v = String(v); if (!ok.includes(v)) chromeOnly(`${name} ${v}`); s[name] = v; });
  fixed('direction', 'ltr', 'inherit'); fixed('fontKerning', 'auto', 'normal'); fixed('fontStretch', 'normal'); fixed('fontVariantCaps', 'normal'); fixed('wordSpacing', '0px');
  fixed('textRendering', 'auto', 'optimizeSpeed', 'optimizeLegibility', 'geometricPrecision'); fixed('imageSmoothingQuality', 'low', 'medium', 'high');
  prop('imageSmoothingEnabled', (s, v) => { s.imageSmoothingEnabled = !!v; put1(50, v ? 1 : 0); });

  class HTMLCanvasElement {
    constructor(w = 300, h = 150) { this.sid = made++; this.w = w; this.h = h; this.ctx = null; this.style = {}; track(this); }
    get width() { return this.w; } set width(v) { this.w = Math.max(0, Math.floor(+v) || 0); this.resize(); }
    get height() { return this.h; } set height(v) { this.h = Math.max(0, Math.floor(+v) || 0); this.resize(); }
    get clientWidth() { return this.w; } get clientHeight() { return this.h; }
    resize() {
      if (!this.ctx) return;
      put(45, this.sid, this.w, this.h); this.ctx.s = defaults(); this.ctx.stack = [];
      if (cur === this.ctx) open = false; else this.ctx.open = false;
    }
    getContext(k) {
      if (k !== '2d') chromeOnly(`a ${k} canvas`);
      if (!this.ctx) { this.ctx = new CanvasRenderingContext2D(this); this.resize(); }
      return this.ctx;
    }
    getBoundingClientRect() { return { x: 0, y: 0, left: 0, top: 0, width: this.w, height: this.h, right: this.w, bottom: this.h }; }
    transferToImageBitmap() { return copy(this); }
    addEventListener() {}
    close() {}
  }
  const copy = i => { const c = new HTMLCanvasElement(i.width, i.height); c.getContext('2d').drawImage(i, 0, 0); return c; };
  class Asset {
    constructor(a, i) { Object.assign(this, a); this.sid = -1 - i; this.url = `asset:${i}`; }
    close() {}
  }
  class HTMLImageElement {
    constructor() { this.a = null; this.on = []; this.style = {}; }
    get src() { return this.url || ''; }
    set src(u) {
      this.url = String(u);
      this.a = G.assets.find(a => a && a.url === this.url) || null;
      if (!this.a) throw new Error(`Image: ${this.url.slice(0, 80)} is not one of assets[]`);
      Promise.resolve().then(() => { if (this.onload) this.onload({ target: this }); for (const f of this.on) f({ target: this }); });
    }
    get complete() { return true; }
    get width() { return this.a ? this.a.width : 0; } get height() { return this.a ? this.a.height : 0; }
    get naturalWidth() { return this.width; } get naturalHeight() { return this.height; }
    addEventListener(k, f) { if (k === 'load') this.on.push(f); }
    decode() { return Promise.resolve(); }
  }
  const picture = (i, what) => {
    if (i instanceof HTMLImageElement) i = i.a;
    if (!(i instanceof HTMLCanvasElement || i instanceof Asset)) throw new TypeError(`${what}: expected a canvas, an image or an entry of assets[]`);
    return i;
  };

  const stage = new HTMLCanvasElement();
  Object.assign(G, { HTMLCanvasElement, HTMLImageElement, Image: HTMLImageElement, CanvasRenderingContext2D, Path2D, DOMMatrix, CanvasGradient, CanvasPattern,
    OffscreenCanvas: HTMLCanvasElement, createImageBitmap: async i => copy(picture(i, 'createImageBitmap')), devicePixelRatio: 1, assets: [],
    window: G, self: G, addEventListener() {} });
  const warn = (...a) => { if (logs.length < 20) logs.push(a.map(String).join(' ').slice(0, 500)); }, quiet = () => {};
  G.console = { log: quiet, info: quiet, debug: quiet, warn, error: warn };
  G.document = {
    getElementById: id => (id === 'stage' ? stage : null),
    querySelector: q => (q === '#stage' || q === 'canvas' ? stage : null),
    createElement: k => {
      k = String(k).toLowerCase();
      return k === 'canvas' ? new HTMLCanvasElement() : k === 'img' ? new HTMLImageElement() : chromeOnly(`document.createElement('${k}')`);
    },
    fonts: { ready: Promise.resolve(), load: () => Promise.resolve([]), check: () => true }, addEventListener() {},
  };

  const stub = (o, names, label, set) => {
    for (const k of names) if (!(k in o)) Object.defineProperty(o, k, { configurable: true, get() { return chromeOnly(label + k); },
      set: set || function (value) { Object.defineProperty(this, k, { value, writable: true, configurable: true, enumerable: true }); } });
  };
  stub(CanvasRenderingContext2D.prototype, NAMES.context.filter(k => k !== 'canvas'), 'ctx.', () => chromeOnly('a canvas setting'));
  stub(HTMLCanvasElement.prototype, NAMES.canvas, 'canvas.'); stub(HTMLImageElement.prototype, NAMES.image, 'image.');
  stub(DOMMatrix.prototype, NAMES.matrix, 'DOMMatrix.'); stub(TextMetrics, NAMES.metrics, 'TextMetrics.');
  stub(G.document, NAMES.document, 'document.');
  for (const [k, [statics, proto]] of Object.entries(NAMES.builtins)) { stub(G[k], statics, `${k}.`); if (proto.length) stub(G[k].prototype, proto, `${k}.prototype.`); }
  stub(G, NAMES.window, '');

  let L = null, api = null, state = null;
  const watch = r => {
    const s = state = { done: true };
    if (r && typeof r.then === 'function') { s.done = false; r.then(() => { s.done = true; }, e => { s.done = true; s.failed = [e]; }); }
  };
  const setup = text => {
    L = JSON.parse(text); local.locale = L.locale;
    G.assets = L.assets.map((a, i) => a && new Asset(a, i));
    G.layer = { width: L.width, height: L.height, fps: L.fps, duration: L.duration };
    G.innerWidth = stage.w = L.width; G.innerHeight = stage.h = L.height;
    stage.getContext('2d');
  };
  const ready = () => {
    api = G.composition && typeof G.composition.renderAt === 'function' ? G.composition : typeof G.renderAt === 'function' ? G : null;
    if (!api) throw new Error('the code defines no renderAt(t, params)');
    watch(typeof api.ready === 'function' ? api.ready() : null);
  };
  const frame = text => {
    const [t, i, key, w, h, params] = JSON.parse(text);
    if (born > 16) { born = 0; gc(); }
    now = t * 1000; seed = (Math.imul(i + 1, 0x9E3779B1) ^ key) | 0;
    G.layer = { width: w, height: h, fps: L.fps, duration: L.duration, frame: i };
    stage.w = w; stage.h = h; stage.resize();
    watch(api.renderAt(t, params));
  };
  const finish = () => {
    if (!state.done) throw new Error('renderAt or ready waits for something that never happens (there are no timers and no network here)');
    if (needed) throw needed;
    if (state.failed) throw state.failed[0];
    if (nv > sv) { room(8); seg(); }
    if (cur) cur.open = open;
    out(0, B.buffer, n * 4); out(1, JSON.stringify([strs, freed, logs])); out(2, V.buffer, nv); out(3, P.buffer, np * 4);
    n = nv = np = sv = sp = 0; cur = null; open = false; strs = []; strIx = new Map(); freed = []; logs = [];
  };
  return [setup, ready, frame, finish, () => { if (needed) throw needed; }];
}
