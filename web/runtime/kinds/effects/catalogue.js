(() => {
  'use strict';
  const U = c2v.util;

  const BASE = new URL('../..', document.currentScript.src).href;
  const CAT = { effects: {} };
  c2v.waitFor(fetch(BASE + 'effects.json').then(r => {
    if (!r.ok) throw new Error(`effects.json: HTTP ${r.status}`);
    return r.json();
  }).then(j => Object.assign(CAT, j)));

  const sources = {};
  const source = file => sources[file] || (sources[file] = fetch(BASE + 'fx/' + file).then(r => {
    if (!r.ok) throw new Error(`fx/${file}: HTTP ${r.status}`);
    return r.text();
  }));
  const splitPasses = text => {
    const out = [];
    let cur = { original: false, lines: [] };
    for (const line of text.split(/\r?\n/)) {
      const m = line.match(/^\s*\/\/\s*@pass\b(.*)$/);
      if (m) {
        if (cur.lines.some(l => l.trim() && !l.trim().startsWith('//'))) out.push(cur);
        cur = { original: /original/.test(m[1]), lines: [] };
      } else cur.lines.push(line);
    }
    out.push(cur);
    return out.map(p => ({ original: p.original, glsl: p.lines.join('\n') }));
  };

  const custom = p => {
    const s = p.shader;
    if (!s || typeof s.glsl !== 'string') throw new Error('effect custom: shader.glsl is missing');
    return { tier: 2, params: s.params || {}, inline: s.glsl, pad: s.pad || {} };
  };
  const defOf = p => (p.name === 'custom' ? custom(p) : CAT.effects[p.name]) || (() => { throw new Error(`unknown effect: ${p.name}`); })();
  const isGL = def => !def.css && !def.svg;
  const valueOf = (d, v, H) => {
    if (v == null) v = d.default;
    if (d.type === 'enum') { const i = (d.options || []).indexOf(v); return i < 0 ? 0 : i; }
    if (d.type === 'color') { const c = U.parseColor(v || '#00000000') || [0, 0, 0, 0]; return [c[0] / 255, c[1] / 255, c[2] / 255, c[3]]; }
    if (d.type === 'bool') return !!v;
    if (d.unit === 'h') v = Array.isArray(v) ? v.map(x => x * H) : v * H;
    if (d.flip_y) v = Array.isArray(v) ? [v[0], 1 - v[1]] : 1 - v;
    return v;
  };
  const valuesOf = (def, p, H) => {
    const out = {};
    for (const [n, d] of Object.entries(def.params || {})) {
      if (d.type === 'image') continue;
      if (d.type === 'curve') {
        const pts = (p[n] ?? d.default).slice(0, 8);
        out[n] = [...pts, ...Array(8 - pts.length).fill(pts[pts.length - 1])].flat();
        out[n + 'Count'] = pts.length;
      } else out[n] = valueOf(d, p[n], H);
    }
    return out;
  };
  const padOf = (def, p, H) => {
    let px = 0;
    for (const [k, f] of Object.entries(def.pad || {})) {
      if (k === 'h') px += f * H;
      else if (k === 'px') px += f;
      else { const d = (def.params || {})[k]; const v = Math.abs(Number(p[k] ?? (d && d.default)) || 0); px += f * v * (d && d.unit === 'h' ? H : 1); }
    }
    return px;
  };
  const cssOf = (def, p, H, entry) => {
    if (def.svg) return svgFilter(def, p, H, entry);
    return def.css.replace(/\{(\w+)\}/g, (m, n) => {
      const d = def.params[n];
      let v = d.type === 'color' ? U.unpainted(p[n] ?? d.default) : p[n] ?? d.default;
      if (d.unit === 'h') v *= H;
      return typeof v === 'number' ? String(+v.toFixed(5)) : String(v);
    });
  };

  let svgDefs = null, svgIds = 0;
  const filters = new WeakMap();
  const NS = 'http://www.w3.org/2000/svg';
  const svgEl = (tag, attrs, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  };
  const svgFilter = (def, p, H, entry) => {
    if (!svgDefs || !svgDefs.isConnected) {
      const svg = svgEl('svg', { width: 0, height: 0, 'aria-hidden': 'true' });
      svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
      document.body.appendChild(svg);
      svgDefs = svgEl('defs', {}, svg);
    }
    let f = filters.get(entry);
    if (!f || !f.el.isConnected) {
      const id = 'c2v-fx' + ++svgIds;
      const el = svgEl('filter', { id, x: '-20%', y: '-20%', width: '140%', height: '140%', 'color-interpolation-filters': 'sRGB' }, svgDefs);
      f = { id, el, parts: {} };
      if (def.svg === 'colorMatrix') f.parts.m = svgEl('feColorMatrix', { type: 'matrix' }, el);
      else {
        f.parts.t = svgEl('feTurbulence', { result: 'n' }, el);
        f.parts.d = svgEl('feDisplacementMap', { in: 'SourceGraphic', in2: 'n', xChannelSelector: 'R', yChannelSelector: 'G' }, el);
      }
      filters.set(entry, f);
    }
    const v = n => p[n] ?? def.params[n].default;
    if (def.svg === 'colorMatrix') f.parts.m.setAttribute('values', (v('matrix') || []).join(' '));
    else {
      const fr = v('frequency') / H;
      f.parts.t.setAttribute('type', v('noise'));
      f.parts.t.setAttribute('baseFrequency', `${fr} ${fr}`);
      f.parts.t.setAttribute('numOctaves', v('octaves'));
      f.parts.t.setAttribute('seed', v('seed'));
      f.parts.d.setAttribute('scale', v('amount') * H);
    }
    return `url(#${f.id})`;
  };

  Object.assign(c2v.effects, { CAT, source, splitPasses, defOf, isGL, valueOf, valuesOf, padOf, cssOf });
})();
