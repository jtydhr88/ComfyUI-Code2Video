(() => {
  'use strict';
  const U = c2v.util;

  const NUM = /[+-]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?/y;
  const tokens = d => {
    const out = [];
    let i = 0;
    while (i < d.length) {
      const ch = d[i];
      if (/[\s,]/.test(ch)) { i++; continue; }
      if (/[MmLlHhVvCcSsQqTtAaZz]/.test(ch)) { out.push(ch); i++; continue; }
      NUM.lastIndex = i;
      const m = NUM.exec(d);
      if (!m) throw new Error(`bad SVG path data near "${d.slice(i, i + 12)}"`);
      out.push(m[0]);
      i = NUM.lastIndex;
    }
    return out;
  };
  const ARGC = { m: 2, l: 2, h: 1, v: 1, c: 6, s: 4, q: 4, t: 2, a: 7, z: 0 };
  const line = (x0, y0, x1, y1) => [x0, y0, x0 + (x1 - x0) / 3, y0 + (y1 - y0) / 3, x0 + (x1 - x0) * 2 / 3, y0 + (y1 - y0) * 2 / 3, x1, y1];

  const arcCubics = (x0, y0, rx, ry, phi, large, sweep, x, y) => {
    if (rx === 0 || ry === 0) return [line(x0, y0, x, y)];
    rx = Math.abs(rx); ry = Math.abs(ry);
    const cp = Math.cos(phi), sp = Math.sin(phi);
    const dx = (x0 - x) / 2, dy = (y0 - y) / 2;
    const x1 = cp * dx + sp * dy, y1 = -sp * dx + cp * dy;
    const lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry);
    if (lam > 1) { rx *= Math.sqrt(lam); ry *= Math.sqrt(lam); }
    const num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1;
    let f = Math.sqrt(Math.max(0, num / (rx * rx * y1 * y1 + ry * ry * x1 * x1)));
    if (large === sweep) f = -f;
    const cxp = f * rx * y1 / ry, cyp = -f * ry * x1 / rx;
    const cx = cp * cxp - sp * cyp + (x0 + x) / 2, cy = sp * cxp + cp * cyp + (y0 + y) / 2;
    const ang = (ux, uy, vx, vy) => Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
    const t1 = ang(1, 0, (x1 - cxp) / rx, (y1 - cyp) / ry);
    let dt = ang((x1 - cxp) / rx, (y1 - cyp) / ry, (-x1 - cxp) / rx, (-y1 - cyp) / ry);
    if (!sweep && dt > 0) dt -= 2 * Math.PI;
    if (sweep && dt < 0) dt += 2 * Math.PI;
    const n = Math.max(1, Math.ceil(Math.abs(dt) / (Math.PI / 2) - 1e-9)), step = dt / n;
    const k = (4 / 3) * Math.tan(step / 4);
    const pt = (a, r) => [cx + cp * rx * Math.cos(a) - sp * ry * Math.sin(a), cy + sp * rx * Math.cos(a) + cp * ry * Math.sin(a)];
    const dpt = a => [-cp * rx * Math.sin(a) - sp * ry * Math.cos(a), -sp * rx * Math.sin(a) + cp * ry * Math.cos(a)];
    const out = [];
    let a = t1, [px, py] = [x0, y0];
    for (let i = 0; i < n; i++) {
      const b = a + step, [ex, ey] = i === n - 1 ? [x, y] : pt(b), da = dpt(a), db = dpt(b);
      out.push([px, py, px + k * da[0], py + k * da[1], ex - k * db[0], ey - k * db[1], ex, ey]);
      a = b; px = ex; py = ey;
    }
    return out;
  };

  const parseCache = new Map();
  const parse = d => {
    if (typeof d !== 'string') return [];
    let hit = parseCache.get(d);
    if (hit) return hit;
    const tk = tokens(d);
    const subs = [];
    let cur = null, x = 0, y = 0, sx = 0, sy = 0, cmd = null, lc = null, lq = null, i = 0;
    const start = (nx, ny) => { cur = { segs: [], closed: false }; subs.push(cur); x = sx = nx; y = sy = ny; };
    const add = s => { if (!cur) start(x, y); cur.segs.push(s); x = s[6]; y = s[7]; };
    while (i < tk.length) {
      if (/[A-Za-z]/.test(tk[i])) cmd = tk[i++];
      else if (!cmd) throw new Error('SVG path data must start with M');
      const c = cmd.toLowerCase(), rel = cmd !== cmd.toUpperCase();
      if (c === 'z') {
        if (cur) {
          if (Math.hypot(x - sx, y - sy) > 1e-9) cur.segs.push(line(x, y, sx, sy));
          cur.closed = true;
        }
        x = sx; y = sy; cur = null; lc = lq = null;
        continue;
      }
      const a = tk.slice(i, i + ARGC[c]).map(Number);
      if (a.length < ARGC[c] || a.some(v => !isFinite(v))) throw new Error(`SVG path data: ${cmd} needs ${ARGC[c]} numbers`);
      i += ARGC[c];
      const ox = rel ? x : 0, oy = rel ? y : 0;
      let nc = null, nq = null;
      if (c === 'm') { start(a[0] + ox, a[1] + oy); cmd = rel ? 'l' : 'L'; }
      else if (c === 'l') add(line(x, y, a[0] + ox, a[1] + oy));
      else if (c === 'h') add(line(x, y, a[0] + (rel ? x : 0), y));
      else if (c === 'v') add(line(x, y, x, a[0] + (rel ? y : 0)));
      else if (c === 'c') { add([x, y, a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy, a[4] + ox, a[5] + oy]); nc = [cur.segs.at(-1)[4], cur.segs.at(-1)[5]]; }
      else if (c === 's') {
        const r1 = lc ? [2 * x - lc[0], 2 * y - lc[1]] : [x, y];
        add([x, y, r1[0], r1[1], a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy]);
        nc = [a[0] + ox, a[1] + oy];
      } else if (c === 'q' || c === 't') {
        const q = c === 'q' ? [a[0] + ox, a[1] + oy] : (lq ? [2 * x - lq[0], 2 * y - lq[1]] : [x, y]);
        const ex = (c === 'q' ? a[2] : a[0]) + ox, ey = (c === 'q' ? a[3] : a[1]) + oy;
        add([x, y, x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y), ex + 2 / 3 * (q[0] - ex), ey + 2 / 3 * (q[1] - ey), ex, ey]);
        nq = q;
      } else if (c === 'a') {
        for (const s of arcCubics(x, y, a[0], a[1], a[2] * Math.PI / 180, !!a[3], !!a[4], a[5] + ox, a[6] + oy)) add(s);
      }
      lc = nc; lq = nq;
    }
    hit = subs.filter(s => s.segs.length);
    if (parseCache.size > 500) parseCache.clear();
    parseCache.set(d, hit);
    return hit;
  };

  const fmt = v => +v.toFixed(3);
  const toD = subs => subs.map(s => {
    if (!s.segs.length) return '';
    let d = `M${fmt(s.segs[0][0])} ${fmt(s.segs[0][1])}`;
    for (const g of s.segs) d += `C${fmt(g[2])} ${fmt(g[3])} ${fmt(g[4])} ${fmt(g[5])} ${fmt(g[6])} ${fmt(g[7])}`;
    return d + (s.closed ? 'Z' : '');
  }).join('');
  const mapPts = (subs, f) => subs.map(s => ({ closed: s.closed, segs: s.segs.map(g => {
    const o = [];
    for (let i = 0; i < 8; i += 2) { const [a, b] = f(g[i], g[i + 1]); o.push(a, b); }
    return o;
  }) }));

  const N = 48;
  const bez = (g, t) => {
    const u = 1 - t, a = u * u * u, b = 3 * u * u * t, c = 3 * u * t * t, e = t * t * t;
    return [a * g[0] + b * g[2] + c * g[4] + e * g[6], a * g[1] + b * g[3] + c * g[5] + e * g[7]];
  };
  const tangent = (g, t) => {
    const u = 1 - t;
    let dx = 3 * u * u * (g[2] - g[0]) + 6 * u * t * (g[4] - g[2]) + 3 * t * t * (g[6] - g[4]);
    let dy = 3 * u * u * (g[3] - g[1]) + 6 * u * t * (g[5] - g[3]) + 3 * t * t * (g[7] - g[5]);
    if (Math.abs(dx) + Math.abs(dy) < 1e-12) { dx = g[6] - g[0]; dy = g[7] - g[1]; }
    return Math.atan2(dy, dx);
  };
  const segTable = g => {
    if (g._t) return g._t;
    const t = new Float64Array(N + 1);
    let [px, py] = [g[0], g[1]];
    for (let i = 1; i <= N; i++) { const [x, y] = bez(g, i / N); t[i] = t[i - 1] + Math.hypot(x - px, y - py); px = x; py = y; }
    Object.defineProperty(g, '_t', { value: t });
    return t;
  };
  const segLen = g => segTable(g)[N];
  const tAt = (g, s) => {
    const tb = segTable(g), L = tb[N];
    if (s <= 0 || L <= 0) return 0;
    if (s >= L) return 1;
    let lo = 0, hi = N;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tb[m] < s) lo = m; else hi = m; }
    return (lo + (s - tb[lo]) / Math.max(tb[hi] - tb[lo], 1e-12)) / N;
  };
  const subLen = s => s.segs.reduce((a, g) => a + segLen(g), 0);
  const length = subs => subs.reduce((a, s) => a + subLen(s), 0);

  const splitAt = (g, t) => {
    const l = (a, b) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    const p0 = [g[0], g[1]], p1 = [g[2], g[3]], p2 = [g[4], g[5]], p3 = [g[6], g[7]];
    const a = l(p0, p1), b = l(p1, p2), c = l(p2, p3), d = l(a, b), e = l(b, c), f = l(d, e);
    return [[...p0, ...a, ...d, ...f], [...f, ...e, ...c, ...p3]];
  };
  const part = (g, t0, t1) => {
    if (t0 <= 0 && t1 >= 1) return g;
    let h = t1 < 1 ? splitAt(g, t1)[0] : g;
    if (t0 > 0) h = splitAt(h, t0 / t1)[1];
    return h;
  };
  const cut = (s, a, b) => {
    const out = [];
    let acc = 0;
    for (const g of s.segs) {
      const L = segLen(g), lo = acc, hi = acc + L;
      acc = hi;
      if (hi <= a || lo >= b || L <= 0) continue;
      out.push(part(g, a > lo ? tAt(g, a - lo) : 0, b < hi ? tAt(g, b - lo) : 1));
    }
    return out;
  };

  const intervals = (start, end, offset) => {
    let s = Math.min(start, end), e = Math.max(start, end);
    if (e - s >= 1 - 1e-9) return 'all';
    if (e - s <= 1e-9) return [];
    s += offset; e += offset;
    const k = Math.floor(s);
    s -= k; e -= k;
    return e <= 1 ? [[s, e]] : [[s, 1], [0, e - 1]];
  };
  const trimSub = (s, iv, L) => {
    if (iv === 'all') return [s];
    if (!iv.length) return [];
    if (iv.length === 2 && s.closed) return [{ closed: false, segs: [...cut(s, iv[0][0] * L, L), ...cut(s, 0, iv[1][1] * L)] }];
    return iv.map(([a, b]) => ({ closed: false, segs: cut(s, a * L, b * L) })).filter(x => x.segs.length);
  };
  const trim = (subs, start, end, offset, mode) => {
    const iv = intervals(start, end, offset);
    if (iv === 'all') return subs;
    if (mode === 'simultaneous') return subs.flatMap(s => trimSub(s, iv, subLen(s)));
    const total = length(subs), out = [];
    let acc = 0;
    for (const s of subs) {
      const L = subLen(s), lo = acc / total, hi = (acc + L) / total;
      acc += L;
      if (L <= 0 || total <= 0) continue;
      const local = [];
      for (const [a, b] of iv) {
        const x = Math.max(a, lo), y = Math.min(b, hi);
        if (y > x + 1e-12) local.push([(x - lo) / (hi - lo), (y - lo) / (hi - lo)]);
      }
      if (local.length === 1 && local[0][0] <= 1e-9 && local[0][1] >= 1 - 1e-9) out.push(s);
      else if (local.length === 2 && local[0][0] > local[1][0]) out.push(...trimSub(s, [local[0], local[1]], L));
      else out.push(...local.map(([a, b]) => ({ closed: false, segs: cut(s, a * L, b * L) })).filter(x => x.segs.length));
    }
    return out;
  };

  const at = (subs, len) => {
    let acc = 0, last = null;
    for (const s of subs) for (const g of s.segs) {
      const L = segLen(g);
      if (len <= acc + L) { const t = tAt(g, len - acc); const [x, y] = bez(g, t); return { x, y, angle: tangent(g, t) * 180 / Math.PI }; }
      acc += L;
      last = g;
    }
    if (!last) return { x: 0, y: 0, angle: 0 };
    return { x: last[6], y: last[7], angle: tangent(last, 1) * 180 / Math.PI };
  };

  const split2 = segs => {
    let bi = 0, bl = -1;
    segs.forEach((g, i) => { const l = segLen(g); if (l > bl) { bl = l; bi = i; } });
    const [a, b] = splitAt(segs[bi], 0.5);
    return [...segs.slice(0, bi), a, b, ...segs.slice(bi + 1)];
  };
  const dot = (x, y) => ({ closed: false, segs: [[x, y, x, y, x, y, x, y]] });
  const pairCache = new Map();
  const morphPair = (a, b) => {
    const key = a + '\u0000' + b;
    let hit = pairCache.get(key);
    if (hit) return hit;
    const A = parse(a).map(s => ({ ...s, segs: s.segs.slice() })), B = parse(b).map(s => ({ ...s, segs: s.segs.slice() }));
    if (!A.length || !B.length) return null;
    const pad = (X, n) => { while (X.length < n) { const g = X[X.length - 1].segs.at(-1); X.push(dot(g[6], g[7])); } };
    pad(A, B.length); pad(B, A.length);
    const out = A.map((sa, i) => {
      let ga = sa.segs, gb = B[i].segs;
      while (ga.length < gb.length) ga = split2(ga);
      while (gb.length < ga.length) gb = split2(gb);
      if (sa.closed && B[i].closed && gb.length > 1) {
        let best = 0, bd = Infinity;
        for (let r = 0; r < gb.length; r++) {
          let d = 0;
          for (let j = 0; j < ga.length; j++) { const p = ga[j], q = gb[(j + r) % gb.length]; d += (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2; }
          if (d < bd) { bd = d; best = r; }
        }
        gb = gb.map((_, j) => gb[(j + best) % gb.length]);
      }
      return { ga, gb, closed: sa.closed && B[i].closed };
    });
    if (pairCache.size > 200) pairCache.clear();
    pairCache.set(key, out);
    return out;
  };
  const morph = (a, b, k) => {
    const pairs = morphPair(a, b);
    if (!pairs) return k < 1 ? a : b;
    return toD(pairs.map(p => ({ closed: p.closed, segs: p.ga.map((g, j) => g.map((v, n) => v + (p.gb[j][n] - v) * k)) })));
  };
  const PATHLIKE = /^\s*[Mm]\s*[-+.\d]/;
  U.registerLerp((a, b, k) => (PATHLIKE.test(a) && PATHLIKE.test(b) ? (k <= 0 ? a : k >= 1 ? b : morph(a, b, k)) : undefined));

  const K = 0.5522847498;
  const ellipseD = (cx, cy, rx, ry) => `M${cx} ${cy - ry}C${cx + K * rx} ${cy - ry} ${cx + rx} ${cy - K * ry} ${cx + rx} ${cy}` +
    `C${cx + rx} ${cy + K * ry} ${cx + K * rx} ${cy + ry} ${cx} ${cy + ry}C${cx - K * rx} ${cy + ry} ${cx - rx} ${cy + K * ry} ${cx - rx} ${cy}` +
    `C${cx - rx} ${cy - K * ry} ${cx - K * rx} ${cy - ry} ${cx} ${cy - ry}Z`;
  const rectD = (x, y, w, h, r) => {
    if (r <= 0) return `M${x} ${y}H${x + w}V${y + h}H${x}Z`;
    return `M${x + r} ${y}H${x + w - r}A${r} ${r} 0 0 1 ${x + w} ${y + r}V${y + h - r}A${r} ${r} 0 0 1 ${x + w - r} ${y + h}` +
      `H${x + r}A${r} ${r} 0 0 1 ${x} ${y + h - r}V${y + r}A${r} ${r} 0 0 1 ${x + r} ${y}Z`;
  };
  const polyD = pts => 'M' + pts.map(p => p.join(' ')).join('L') + 'Z';

  c2v.paths = { parse, toD, mapPts, length, subLen, trim, intervals, at, morph, ellipseD, rectD, polyD, cut };

  const MEASURES = { left: 'x', right: 'x', centerX: 'x', x: 'x', width: 'x', top: 'y', bottom: 'y', centerY: 'y', y: 'y', height: 'y', point: 'xy', visible: 'v', distance: 'd' };
  const boxPts = r => [[r.left, r.top], [r.right, r.top], [r.left, r.bottom], [r.right, r.bottom]];
  const LAYERED = e => e && (e.id === 'stage' || (e.classList && (e.classList.contains('c2v-layer') || e.classList.contains('c2v-precomp'))));
  const pointsOf = (node, anchor) => {
    const el = node.content || node.el;
    if (anchor) {
      if (node.layer.kind === 'group') {
        for (const c of [...node.children].reverse()) { const b = c.finalEpoch === U.epoch && pointsOf(c, anchor); if (b) return b; }
        return null;
      }
      if (node.impl.anchor) { const r = node.impl.anchor(el, anchor, node); if (r) { const b = boxPts(r); b.visible = r.visible ?? 1; return b; } }
      const tag = el.querySelector(`[data-c2v-anchor="${CSS.escape(anchor)}"]`);
      return tag ? boxPts(tag.getBoundingClientRect()) : null;
    }
    const f = el === node.el && LAYERED(el.parentNode) ? frameOf(el.parentNode) : null;
    if (!f) return boxPts(el.getBoundingClientRect());
    const cs = getComputedStyle(el), m = new DOMMatrix(cs.transform === 'none' ? undefined : cs.transform);
    const [ox, oy] = cs.transformOrigin.split(' ').map(parseFloat);
    const L = el.offsetLeft, T = el.offsetTop, w = el.offsetWidth, h = el.offsetHeight;
    return [[0, 0], [w, 0], [0, h], [w, h]].map(([x, y]) => { const q = m.transformPoint(new DOMPoint(x - ox, y - oy)); return f.toClient(L + ox + q.x, T + oy + q.y); });
  };
  const PK = 1000;
  const frameOf = el => {
    let pr = el._c2vProbes;
    if (!pr || pr[0].parentNode !== el) {
      pr = el._c2vProbes = [[0, 0], [PK, 0], [0, PK]].map(([x, y]) => {
        const p = document.createElement('div');
        p.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:0;height:0;visibility:hidden;pointer-events:none`;
        el.appendChild(p);
        return p;
      });
    }
    const [o, a, b] = pr.map(p => p.getBoundingClientRect());
    const ux = (a.left - o.left) / PK, uy = (a.top - o.top) / PK, vx = (b.left - o.left) / PK, vy = (b.top - o.top) / PK;
    const det = ux * vy - uy * vx;
    if (!(Math.abs(det) > 1e-12)) return null;
    return {
      toClient: (x, y) => [o.left + x * ux + y * vx, o.top + x * uy + y * vy],
      toLocal: (x, y) => { const dx = x - o.left, dy = y - o.top; return [(dx * vy - dy * vx) / det, (ux * dy - uy * dx) / det]; },
    };
  };
  const measure = (node, anchor, scope, consumer) => {
    const pts = pointsOf(node, anchor);
    if (!pts) return null;
    const host = consumer && consumer.el && consumer.el.isConnected ? consumer.el.parentNode : null;
    const f = LAYERED(host) ? frameOf(host) : null;
    let map;
    if (f) { const W = consumer.scope.W, H = consumer.scope.H; map = (x, y) => { const q = f.toLocal(x, y); return [q[0] / W, q[1] / H]; }; }
    else {
      const R = (scope.root || document.getElementById('stage')).getBoundingClientRect();
      const fx = R.width > 0 ? 1 / R.width : 0, fy = R.height > 0 ? 1 / R.height : 0;
      map = (x, y) => [(x - R.left) * fx, (y - R.top) * fy];
    }
    const c = pts.map(([x, y]) => map(x, y));
    const left = Math.min(...c.map(q => q[0])), top = Math.min(...c.map(q => q[1]));
    const w = Math.max(...c.map(q => q[0])) - left, h = Math.max(...c.map(q => q[1])) - top;
    return { left, right: left + w, centerX: left + w / 2, x: left + w / 2, width: w, top, bottom: top + h, centerY: top + h / 2, y: top + h / 2, height: h,
      point: [left + w / 2, top + h / 2] };
  };
  const distance = (node, anchor) => {
    if (node.layer.kind !== 'group') return node.impl.distance ? node.impl.distance(node.content || node.el, anchor) : null;
    for (const c of [...node.children].reverse()) { const far = c.finalEpoch === U.epoch ? distance(c, anchor) : null; if (far != null) return far; }
    return null;
  };
  c2v.registerAnim('ref', {
    sample(params, t, scope) {
      const p = Object.assign(U.kindDefaults('anim', 'ref'), params);
      const node = scope.ids && scope.ids[p.layer];
      const pt = p.measure === 'point', dflt = pt ? [p.default, p.default] : p.default;
      if (!node || node.finalEpoch !== U.epoch) return dflt;
      if (p.measure === 'visible') { const pts = p.anchor ? pointsOf(node, p.anchor) : [[0, 0]]; return (pts ? pts.visible ?? 1 : 0) * p.scale + p.offset; }
      if (p.measure === 'distance') { const far = distance(node, p.anchor); return far == null ? dflt : far * p.scale + p.offset; }
      const m = measure(node, p.anchor, scope, U.current);
      if (!m || !(p.measure in MEASURES)) return dflt;
      return pt ? m.point.map(v => v * p.scale + p.offset) : m[p.measure] * p.scale + p.offset;
    },
  });
  c2v.measureLayer = measure;
})();
