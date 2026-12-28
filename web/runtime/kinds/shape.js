(() => {
  'use strict';
  const { fillCss } = c2v.util;
  const NS = 'http://www.w3.org/2000/svg';
  let ids = 0;

  const make = (tag, attrs, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  };

  const gradient = (f, w, h, id) => {
    let g;
    if (f.type === 'radial') {
      const cx = (f.cx ?? 0.5) * w, cy = (f.cy ?? 0.5) * h;
      if (f.size === 'closest-side') {
        const rx = Math.max(Math.min(cx, w - cx), 1e-6), ry = Math.max(Math.min(cy, h - cy), 1e-6);
        g = make('radialGradient', { id, gradientUnits: 'userSpaceOnUse', cx, cy, r: rx,
          gradientTransform: `translate(${cx} ${cy}) scale(1 ${ry / rx}) translate(${-cx} ${-cy})` });
      } else {
        const r = Math.max(...[[0, 0], [w, 0], [0, h], [w, h]].map(([x, y]) => Math.hypot(x - cx, y - cy)));
        g = make('radialGradient', { id, gradientUnits: 'userSpaceOnUse', cx, cy, r });
      }
    } else {
      const a = ((f.angle ?? 180) * Math.PI) / 180, dx = Math.sin(a), dy = -Math.cos(a);
      const L = (Math.abs(w * dx) + Math.abs(h * dy)) / 2;
      g = make('linearGradient', { id, gradientUnits: 'userSpaceOnUse', x1: w / 2 - dx * L, y1: h / 2 - dy * L, x2: w / 2 + dx * L, y2: h / 2 + dy * L });
    }
    const stops = f.stops || [], cs = stops.map(([, c]) => c2v.util.parseColor(c) || [0, 0, 0, 0]);
    stops.forEach(([pos, color], i) => {
      if (cs[i][3] === 0) {
        const j = [...Array(i).keys()].reverse().concat([...Array(stops.length).keys()].slice(i + 1)).find(k => cs[k][3] > 0);
        if (j !== undefined) color = `rgba(${cs[j][0]},${cs[j][1]},${cs[j][2]},0)`;
      }
      g.appendChild(make('stop', { offset: pos, 'stop-color': color }));
    });
    return g;
  };

  const ring = (n, w, h, sw, inner) => {
    const out = [];
    const rx = (w - sw) / 2, ry = (h - sw) / 2;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
      const k = inner != null && i % 2 ? inner : 1;
      out.push([w / 2 + rx * k * Math.cos(a), h / 2 + ry * k * Math.sin(a)]);
    }
    return out;
  };

  const measureCache = new Map();
  const measureText = (p, H) => {
    const fs = p.font_size * H;
    const key = JSON.stringify([p.text, p.font, fs, p.weight, p.letter_spacing]);
    let m = measureCache.get(key);
    if (m) return m;
    const box = document.createElement('div');
    Object.assign(box.style, { position: 'absolute', left: '0', top: '0', visibility: 'hidden', whiteSpace: 'pre', lineHeight: '1.2',
      fontFamily: p.font, fontSize: fs + 'px', fontWeight: p.weight, letterSpacing: p.letter_spacing + 'em' });
    const lines = String(p.text ?? '').split(/\r\n?|\n/);
    const nodes = lines.map((t, i) => {
      const line = document.createElement('div');
      line.textContent = t || '\u200b';
      const mark = document.createElement('span');
      Object.assign(mark.style, { display: 'inline-block', width: '0', height: '0', verticalAlign: 'baseline' });
      line.appendChild(mark);
      box.appendChild(line);
      return { line, mark, text: t };
    });
    document.body.appendChild(box);
    const B = box.getBoundingClientRect();
    const glyphs = [];
    const seg = new Intl.Segmenter(undefined, { granularity: 'grapheme' });
    for (const { line, mark, text } of nodes) {
      const base = mark.getBoundingClientRect().top - B.top;
      const tn = line.firstChild, r = document.createRange();
      for (const g of seg.segment(text)) {
        if (/^\s+$/.test(g.segment)) continue;
        r.setStart(tn, g.index); r.setEnd(tn, g.index + g.segment.length);
        const rc = r.getClientRects()[0];
        if (rc) glyphs.push({ ch: g.segment, x: rc.left - B.left, y: base });
      }
    }
    m = { w: box.offsetWidth, h: box.offsetHeight, fs, glyphs };
    box.remove();
    if (measureCache.size > 200) measureCache.clear();
    measureCache.set(key, m);
    return m;
  };
  const warned = new Set();
  const textSubs = (p, H, ctx) => {
    const m = measureText(p, H), P = c2v.paths, chars = (p.glyphs && p.glyphs.chars) || {};
    const subs = [];
    for (const g of m.glyphs) {
      const d = chars[g.ch];
      if (d == null) {
        if (!warned.has(g.ch)) { warned.add(g.ch); console.warn(`shape text layers[${ctx.node.path}]: no outline for ${JSON.stringify(g.ch)} (outlines are prepared by the Python render path for bundled fonts)`); }
        continue;
      }
      subs.push(...P.mapPts(P.parse(d), (x, y) => [g.x + x * m.fs, g.y + y * m.fs]));
    }
    return { subs, w: m.w, h: m.h };
  };

  const mathRuns = (p, H) => {
    const m = (p.glyphs && p.glyphs.math) || { w: 0, h: 0, parts: [] }, P = c2v.paths, fs = p.font_size * H;
    const want = new Set(String(p.part || '').split(',').map(x => x.trim()).filter(Boolean));
    const runs = m.parts.filter(q => !want.size || want.has(q.class || 'rest'))
      .map(q => [q.color, P.mapPts(P.parse(q.d), (x, y) => [x * fs, y * fs])]);
    return { runs, subs: runs.flatMap(r => r[1]), w: m.w * fs, h: m.h * fs };
  };
  const trimRuns = (P, runs, t0, t1, off, mode) => {
    if (mode === 'simultaneous') return runs.map(([c, s]) => [c, P.trim(s, t0, t1, off, mode)]);
    const iv = P.intervals(t0, t1, off);
    if (iv === 'all') return runs;
    const lens = runs.map(r => P.length(r[1])), total = lens.reduce((a, b) => a + b, 0);
    let acc = 0;
    return runs.map(([c, s], i) => {
      const lo = total ? acc / total : 0, hi = total ? (acc + lens[i]) / total : 0, shown = [];
      acc += lens[i];
      for (const [a, b] of iv) {
        const x = Math.max(a, lo), y = Math.min(b, hi);
        if (y > x + 1e-12) shown.push(...P.trim(s, (x - lo) / (hi - lo), (y - lo) / (hi - lo), 0, mode));
      }
      return [c, shown];
    });
  };

  const geometry = (p, w, h, sw, H, ctx) => {
    const P = c2v.paths;
    if (p.shape === 'ellipse') return P.parse(P.ellipseD(w / 2, h / 2, Math.max((w - sw) / 2, 0), Math.max((h - sw) / 2, 0)));
    if (p.shape === 'polygon') return P.parse(P.polyD(ring(p.sides, w, h, sw)));
    if (p.shape === 'star') return P.parse(P.polyD(ring(p.points * 2, w, h, sw, p.inner_radius)));
    if (p.shape === 'line') return P.parse(`M0 ${h / 2}H${w}`);
    if (p.shape === 'path') return P.mapPts(P.parse(p.path || ''), (x, y) => [x * w, y * h]);
    const r = Math.max(Math.min(p.radius * H, (w - sw) / 2, (h - sw) / 2), 0);
    return P.parse(P.rectD(sw / 2, sw / 2, Math.max(w - sw, 0), Math.max(h - sw, 0), r));
  };

  const tapered = p => p.taper_start !== 1 || p.taper_end !== 1 || (Array.isArray(p.taper_profile) && p.taper_profile.length > 0);
  const ribbon = (P, subs, sw, p) => {
    const stops = [[0, p.taper_start], ...(Array.isArray(p.taper_profile) ? p.taper_profile : []), [1, p.taper_end]].sort((a, b) => a[0] - b[0]);
    const k = f => {
      for (let i = 1; i < stops.length; i++) {
        const [a, va] = stops[i - 1], [b, vb] = stops[i];
        if (f <= b) return b > a ? va + (vb - va) * (f - a) / (b - a) : vb;
      }
      return stops[stops.length - 1][1];
    };
    const total = P.length(subs), out = [];
    let acc = 0;
    for (const s of subs) {
      const L = P.subLen(s), n = Math.max(2, Math.ceil(L / 2)), left = [], right = [];
      for (let j = 0; j <= n; j++) {
        const q = P.at([s], L * j / n), a = q.angle * Math.PI / 180, r = Math.max(k(total > 0 ? (acc + L * j / n) / total : 0), 0) * sw / 2;
        left.push([q.x - Math.sin(a) * r, q.y + Math.cos(a) * r, a, r]);
        right.push([q.x + Math.sin(a) * r, q.y - Math.cos(a) * r]);
      }
      acc += L;
      const cap = (c, t0) => {
        if (p.line_cap !== 'round') return [];
        const [x0, y0, a, r] = c, cx = x0 + Math.sin(a) * r, cy = y0 - Math.cos(a) * r, pts = [];
        for (let i = 1; i < 12; i++) { const t = a + t0 - Math.PI * i / 12; pts.push([cx + Math.cos(t) * r, cy + Math.sin(t) * r]); }
        return pts;
      };
      const pts = [...left.map(v => [v[0], v[1]]), ...cap(left[n], Math.PI / 2), ...right.reverse(), ...cap(left[0], -Math.PI / 2)];
      out.push('M' + pts.map(([x, y]) => `${x} ${y}`).join('L') + 'Z');
    }
    return out.join('');
  };

  const STYLES = {
    pencil: [2, 0.55, 0.65, 0.6, 0.15, 0.06, 1.2, [0.01, 0.03, 0.0002, 0.0007]],
    crayon: [3, 0.5, 0.55, 0.5, 0.03, 0.03, 0.8, [0.002, 0.006, 0.0004, 0.0015]],
    chalk: [3, 0.45, 0.75, 0.3, 0.004, 0, 0.7, [0.001, 0.005, 0.0008, 0.0025]],
  };
  const rand = (seed, a, b, c) => {
    let t = (Math.imul(seed, 73856093) ^ Math.imul(a, 19349663) ^ Math.imul(b, 83492791) ^ Math.imul(c, 2654435761 | 0)) >>> 0;
    t = (t + 0x6D2B79F5) >>> 0;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const noise = (seed, a, b, x) => {
    const i = Math.floor(x), f = x - i, v0 = rand(seed, a, b, i), v1 = rand(seed, a, b, i + 1);
    return (v0 + (v1 - v0) * f * f * (3 - 2 * f)) * 2 - 1;
  };
  const poly = pts => 'M' + pts.map(([x, y]) => `${x} ${y}`).join('L');
  const sketchPasses = (P, subs, style, sw, H, seed) => {
    const [n, , , amp, wave, over, sk] = STYLES[style], out = [];
    for (let k = 0; k < n; k++) {
      const shift = (rand(seed, 1, k, 0) - 0.5) * sw * sk;
      const pas = [];
      subs.forEach((s, j) => {
        const L = P.subLen(s);
        if (L <= 0) return;
        const span = s.closed ? L * (1 + over) : L, m = Math.max(2, Math.ceil(span / Math.max(2, sw))), pts = [];
        for (let i = 0; i <= m; i++) {
          const d = span * i / m, q = P.at([s], d > L ? d - L : d), a = q.angle * Math.PI / 180;
          const o = shift + noise(seed, 2 + k, j, d / (wave * H)) * amp * sw;
          pts.push([q.x - Math.sin(a) * o, q.y + Math.cos(a) * o]);
        }
        pas.push(...P.parse(poly(pts)));
      });
      out.push(pas);
    }
    return out;
  };
  const bez = (g, t) => {
    const u = 1 - t;
    return [u * u * u * g[0] + 3 * u * u * t * g[2] + 3 * u * t * t * g[4] + t * t * t * g[6],
      u * u * u * g[1] + 3 * u * u * t * g[3] + 3 * u * t * t * g[5] + t * t * t * g[7]];
  };
  const hatchLines = (P, subs, angle, gap, seed, sets) => {
    const rings = subs.filter(s => s.segs.length).map(s => [[s.segs[0][0], s.segs[0][1]],
      ...s.segs.flatMap(g => [1, 2, 3, 4, 5, 6, 7, 8].map(i => bez(g, i / 8)))]);
    const pts = rings.flat(), out = [];
    if (!pts.length || gap <= 0) return out;
    for (let k = 0; k < sets; k++) {
      const a = (angle + 90 * k) * Math.PI / 180, dx = Math.cos(a), dy = Math.sin(a), nx = -Math.sin(a), ny = Math.cos(a);
      const ns = pts.map(([x, y]) => x * nx + y * ny);
      const lo = Math.min(...ns), hi = Math.max(...ns);
      for (let i = 0; lo + (i + 0.5) * gap < hi; i++) {
        const c = lo + (i + 0.5) * gap, us = [];
        for (const r of rings) {
          r.forEach(([px, py], e) => {
            const [qx, qy] = r[(e + 1) % r.length], sp = px * nx + py * ny - c, sq = qx * nx + qy * ny - c;
            if ((sp < 0) !== (sq < 0)) {
              const f = sp / (sp - sq);
              us.push((px + (qx - px) * f) * dx + (py + (qy - py) * f) * dy);
            }
          });
        }
        us.sort((x, y) => x - y);
        for (let j = 0; j + 1 < us.length; j += 2) {
          const u0 = us[j] + (rand(seed, 10 + k, i, 4 * j) - 0.5) * gap * 0.6;
          const u1 = us[j + 1] + (rand(seed, 10 + k, i, 4 * j + 1) - 0.5) * gap * 0.6;
          const c0 = c + (rand(seed, 10 + k, i, 4 * j + 2) - 0.5) * gap * 0.2;
          const c1 = c + (rand(seed, 10 + k, i, 4 * j + 3) - 0.5) * gap * 0.2;
          if (u1 > u0) out.push(...P.parse(poly([[u0 * dx + c0 * nx, u0 * dy + c0 * ny], [u1 * dx + c1 * nx, u1 * dy + c1 * ny]])));
        }
      }
    }
    return out;
  };
  const sketchDash = (style, H, seed, k) => {
    const [d0, d1, g0, g1] = STYLES[style][7], iv = [];
    for (let i = 0; i < 16; i++) iv.push((d0 + (d1 - d0) * rand(seed, 30 + k, i, 0)) * H, (g0 + (g1 - g0) * rand(seed, 30 + k, i, 1)) * H);
    return [iv.join(' '), rand(seed, 30 + k, 99, 0) * iv.reduce((x, y) => x + y, 0)];
  };
  const sketchSeed = (p, t) => (p.seed | 0) + (p.boil > 0 ? Math.floor(t * p.boil + 1e-6) : 0);

  const native = (p, w, h, sw, H) => {
    const pts = a => a.map(q => q.join(',')).join(' ');
    if (p.shape === 'ellipse') return ['ellipse', { cx: w / 2, cy: h / 2, rx: Math.max((w - sw) / 2, 0), ry: Math.max((h - sw) / 2, 0) }];
    if (p.shape === 'polygon') return ['polygon', { points: pts(ring(p.sides, w, h, sw)) }];
    if (p.shape === 'star') return ['polygon', { points: pts(ring(p.points * 2, w, h, sw, p.inner_radius)) }];
    if (p.shape === 'line') return ['line', { x1: 0, y1: h / 2, x2: w, y2: h / 2 }];
    if (p.shape === 'rect') {
      const r = Math.min(p.radius * H, (w - sw) / 2, (h - sw) / 2);
      return ['rect', { x: sw / 2, y: sw / 2, width: Math.max(w - sw, 0), height: Math.max(h - sw, 0), rx: Math.max(r, 0) }];
    }
    return null;
  };

  const paint = (el, f, w, h, role, d, strokeAttrs) => {
    if (!f) return 'none';
    if (typeof f === 'string') return f;
    const id = `${el._gid}-${role}`;
    if (f.type !== 'conic') { el._defs.appendChild(gradient(f, w, h, id)); return `url(#${id})`; }
    const mask = make('mask', { id, maskUnits: 'userSpaceOnUse', x: -w, y: -h, width: 3 * w, height: 3 * h }, el._defs);
    make('path', { d, fill: role === 'fill' ? '#fff' : 'none', stroke: role === 'fill' ? 'none' : '#fff', ...strokeAttrs }, mask);
    const fo = make('foreignObject', { x: -w, y: -h, width: 3 * w, height: 3 * h, mask: `url(#${id})` });
    const div = document.createElement('div');
    div.style.cssText = `width:100%;height:100%;background:${fillCss({ ...f, cx: ((f.cx ?? 0.5) * w + w) / (3 * w), cy: ((f.cy ?? 0.5) * h + h) / (3 * h) })}`;
    fo.appendChild(div);
    el._extra[role] = fo;
    return 'none';
  };

  c2v.registerLayer('shape', {
    composite: layer => (layer.params || {}).boil > 0,
    create(el) {
      el._svg = make('svg', {});
      el._svg.style.display = 'block';
      el._svg.style.overflow = 'visible';
      el._defs = make('defs', {}, el._svg);
      el._gid = 'c2v-g' + ++ids;
      el._path = make('path', {}, el._svg);
      el._head = make('circle', { r: 0, fill: 'none', 'data-c2v-anchor': 'head' });
      el._tail = make('circle', { r: 0, fill: 'none', 'data-c2v-anchor': 'tail' });
      el.appendChild(el._svg);
    },
    update(el, p, ctx) {
      const P = c2v.paths, sw = p.stroke_width * ctx.H;
      let w = Math.max(p.width * ctx.W, 0), h = Math.max(p.height * ctx.H, 0), subs, runs = null;
      if (p.shape === 'text') ({ subs, w, h } = textSubs(p, ctx.H, ctx));
      else if (p.shape === 'math') ({ runs, subs, w, h } = mathRuns(p, ctx.H));
      else subs = geometry(p, w, h, sw, ctx.H, ctx);
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const svg = el._svg;
      svg.setAttribute('width', w);
      svg.setAttribute('height', h);
      svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
      const reveal = Math.max(0, Math.min(1, ctx.mod.reveal));
      const t0 = p.trim_start, t1 = t0 + (p.trim_end - t0) * reveal;
      const shown = P.trim(subs, t0, t1, p.trim_offset || 0, p.trim_mode);
      const d = P.toD(shown);
      el._c2vOutline = { subs: shown, svg };
      const dash = Array.isArray(p.dash) && p.dash.length && p.dash.some(v => v > 0) ? p.dash.map(v => Math.max(v, 0) * ctx.H) : null;
      const strokeAttrs = { 'stroke-width': sw > 0 ? sw : 0, 'stroke-linecap': p.line_cap, 'stroke-linejoin': p.line_join,
        'stroke-miterlimit': 10, 'stroke-dasharray': dash ? dash.join(' ') : 'none', 'stroke-dashoffset': dash ? (p.dash_offset || 0) * ctx.H : 0 };
      el._defs.replaceChildren();
      for (const k in el._extra || {}) el._extra[k].remove();
      el._extra = {};
      const style = p.stroke_style || 'solid', fills = p.fill_style || 'solid', seed = sketchSeed(p, ctx.t);
      const sketch = style !== 'solid' ? sketchPasses(P, subs, style, sw, ctx.H, seed).map(x => P.trim(x, t0, t1, p.trim_offset || 0, p.trim_mode)) : null;
      const hatch = fills !== 'solid' ? P.trim(hatchLines(P, subs, p.hatch_angle, p.hatch_gap * ctx.H, seed, fills === 'crosshatch' ? 2 : 1), t0, t1, 0, 'sequential') : null;
      const taper = sw > 0 && p.shape !== 'text' && !sketch && tapered(p);
      const nat = shown === subs && !dash && !taper ? native(p, w, h, sw, ctx.H) : null;
      const tag = nat ? nat[0] : 'path';
      if (el._path.tagName !== tag) {
        const e = make(tag, {});
        el._path.replaceWith(e);
        el._path = e;
      }
      const path = el._path;
      for (const [k, v] of Object.entries(nat ? nat[1] : { d: taper ? ribbon(P, shown, sw, p) : d })) path.setAttribute(k, v);
      const outer = p.shape === 'text' && sw > 0 && !sketch;
      if (outer) {
        strokeAttrs['stroke-width'] = 2 * sw;
        const m = make('mask', { id: `${el._gid}-out`, maskUnits: 'userSpaceOnUse', x: -w, y: -h, width: 3 * w, height: 3 * h }, el._defs);
        make('rect', { x: -w, y: -h, width: 3 * w, height: 3 * h, fill: '#fff' }, m);
        make('path', { d: P.toD(subs), fill: '#000' }, m);
        if (!el._fill) el._fill = make('path', {});
        if (el._fill.parentNode !== svg) svg.insertBefore(el._fill, path);
        el._fill.setAttribute('d', d);
        el._fill.setAttribute('fill', paint(el, p.fill, w, h, 'fill', d, {}));
        path.setAttribute('fill', 'none');
        path.setAttribute('mask', `url(#${el._gid}-out)`);
      } else if (taper) {
        if (!el._fill) el._fill = make('path', {});
        if (el._fill.parentNode !== svg) svg.insertBefore(el._fill, path);
        el._fill.setAttribute('d', d);
        el._fill.setAttribute('fill', p.shape === 'line' ? 'none' : paint(el, p.fill, w, h, 'fill', d, {}));
        path.removeAttribute('mask');
        path.setAttribute('fill', paint(el, p.stroke_color, w, h, 'stroke', path.getAttribute('d'), {}));
      } else {
        if (el._fill) { el._fill.remove(); el._fill = null; }
        path.removeAttribute('mask');
        path.setAttribute('fill', p.shape === 'line' ? 'none' : paint(el, p.fill, w, h, 'fill', d, {}));
      }
      for (const e of el._runs || []) e.remove();
      const whole = p.shape === 'math' && shown !== subs ? new Set(subs) : null;
      const filled = r => whole ? r.filter(x => whole.has(x)) : r;
      el._runs = runs && (runs.length > 1 || runs[0][0] || whole) ? trimRuns(P, runs, t0, t1, p.trim_offset || 0, p.trim_mode).map(([c, r], i) => {
        const e = make('path', { d: P.toD(filled(r)) });
        e.setAttribute('fill', paint(el, c || p.fill, w, h, 'fill' + i, e.getAttribute('d'), {}));
        svg.insertBefore(e, path);
        return e;
      }) : null;
      if (el._runs || hatch) path.setAttribute('fill', 'none');
      for (const e of el._sketch || []) e.remove();
      el._sketch = [];
      if (hatch && p.fill) {
        const [da, dof] = style !== 'solid' ? sketchDash(style, ctx.H, seed, 9) : ['none', 0];
        const e = make('path', { d: P.toD(hatch), fill: 'none', 'stroke-width': p.hatch_width * ctx.H, 'stroke-linecap': 'round',
          'stroke-dasharray': da, 'stroke-dashoffset': dof, 'stroke-opacity': style !== 'solid' ? STYLES[style][2] : 1 });
        e.setAttribute('stroke', paint(el, p.fill, w, h, 'hatch', e.getAttribute('d'), {}));
        svg.insertBefore(e, path);
        el._sketch.push(e);
      }
      if (sketch && sw > 0 && p.stroke_color) {
        let after = path;
        sketch.forEach((x, i) => {
          const [da, dof] = sketchDash(style, ctx.H, seed, i);
          const e = make('path', { d: P.toD(x), fill: 'none', 'stroke-width': sw * STYLES[style][1], 'stroke-linecap': 'butt',
            'stroke-linejoin': 'round', 'stroke-dasharray': da, 'stroke-dashoffset': dof, 'stroke-opacity': STYLES[style][2] });
          e.setAttribute('stroke', paint(el, p.stroke_color, w, h, 'sketch' + i, e.getAttribute('d'), {}));
          svg.insertBefore(e, after.nextSibling);
          after = e;
          el._sketch.push(e);
        });
      }
      path.setAttribute('stroke', sw > 0 && !taper && !sketch ? paint(el, p.stroke_color, w, h, 'stroke', d, strokeAttrs) : 'none');
      for (const k in strokeAttrs) path.setAttribute(k, strokeAttrs[k]);
      if (el._extra.fill) svg.insertBefore(el._extra.fill, el._fill || path);
      if (el._extra.stroke) svg.insertBefore(el._extra.stroke, path.nextSibling);
      const total = P.length(subs);
      const lo = Math.min(t0, t1), hi = Math.max(t0, t1), off = p.trim_offset || 0;
      const pos = f => { const q = f + off; let r = q - Math.floor(q); if (r < 1e-9 && q > 1e-9) r = 1; return r * total; };
      const head = P.at(subs, pos(hi)), tail = P.at(subs, pos(lo));
      el._head.setAttribute('cx', head.x); el._head.setAttribute('cy', head.y);
      el._tail.setAttribute('cx', tail.x); el._tail.setAttribute('cy', tail.y);
      el._head.dataset.angle = head.angle;
      if (!el._head.isConnected) { svg.appendChild(el._head); svg.appendChild(el._tail); }
    },
    anchor(el, name) {
      if (name === 'head' || name === 'tail') {
        const c = name === 'head' ? el._head : el._tail;
        c.setAttribute('r', 0.01);
        const r = c.getBoundingClientRect();
        c.setAttribute('r', 0);
        return new DOMRect(r.left + r.width / 2, r.top + r.height / 2, 0, 0);
      }
      return null;
    },
  });

  c2v.registerLayer('background', {
    update(el, p, ctx) {
      el.style.width = ctx.W + 'px';
      el.style.height = ctx.H + 'px';
      el.style.background = fillCss(p.fill);
    },
  });
})();
