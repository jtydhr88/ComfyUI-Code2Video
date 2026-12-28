(() => {
  'use strict';
  const colorCtx = document.createElement('canvas').getContext('2d');
  const colorCache = new Map();
  const isNone = v => typeof v === 'string' && /^\s*none\s*$/i.test(v);
  const unpainted = v => (isNone(v) ? 'transparent' : v && v.stops ? { ...v, stops: v.stops.map(([p, c]) => [p, unpainted(c)]) } : v);
  const parseColor = s => {
    if (typeof s !== 'string' || !s) return null;
    if (isNone(s)) return [0, 0, 0, 0];
    if (colorCache.has(s)) return colorCache.get(s);
    let out = null;
    let m = s.match(/^#([0-9a-f]{3,8})$/i);
    if (m && [3, 4, 6, 8].includes(m[1].length)) {
      let h = m[1];
      if (h.length <= 4) h = [...h].map(c => c + c).join('');
      const n = [0, 2, 4, 6].map(i => (i < h.length ? parseInt(h.slice(i, i + 2), 16) : 255));
      out = [n[0], n[1], n[2], n[3] / 255];
    } else if (/^(rgba?|hsla?)\(|^[a-z]+$/i.test(s)) {
      colorCtx.fillStyle = '#01020304';
      colorCtx.fillStyle = s;
      const v = colorCtx.fillStyle;
      if (v !== '#01020304' || s === '#01020304') {
        if (v[0] === '#') out = parseColor(v);
        else if ((m = v.match(/^rgba?\(([^)]+)\)$/))) {
          const p = m[1].split(',').map(Number);
          out = [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
        }
      }
    }
    colorCache.set(s, out);
    return out;
  };
  const cssColor = c => `rgba(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])},${+c[3].toFixed(4)})`;
  const lerpers = [];
  const lerp = (a, b, k) => {
    if (typeof a === 'number' && typeof b === 'number') return a + (b - a) * k;
    if (Array.isArray(a) && Array.isArray(b) && a.length === b.length) return a.map((v, i) => lerp(v, b[i], k));
    if (typeof a === 'string' && typeof b === 'string') {
      const ca = parseColor(a), cb = parseColor(b);
      if (ca && cb) return cssColor(ca.map((v, i) => v + (cb[i] - v) * k));
      for (const f of lerpers) { const v = f(a, b, k); if (v !== undefined) return v; }
    }
    if (a && b && typeof a === 'object' && typeof b === 'object' && !Array.isArray(a) && !Array.isArray(b)) {
      const o = {};
      for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) o[key] = key in a && key in b ? lerp(a[key], b[key], k) : (k < 1 ? a[key] : b[key]);
      return o;
    }
    return k < 1 ? a : b;
  };
  const clamp01 = x => Math.min(1, Math.max(0, x));

  const fillCss = f => {
    if (!f) return 'transparent';
    if (typeof f === 'string') return f;
    const stops = (f.stops || []).map(([p, c]) => `${c} ${p * 100}%`).join(', ');
    if (f.type === 'radial') return `radial-gradient(${f.size === 'closest-side' ? 'closest-side' : 'circle'} at ${(f.cx ?? 0.5) * 100}% ${(f.cy ?? 0.5) * 100}%, ${stops})`;
    if (f.type === 'conic') return `conic-gradient(from ${f.angle ?? 0}deg at ${(f.cx ?? 0.5) * 100}% ${(f.cy ?? 0.5) * 100}%, ${stops})`;
    return `linear-gradient(${f.angle ?? 180}deg, ${stops})`;
  };

  Object.assign(c2v.core, { isNone, unpainted, parseColor, cssColor, lerpers, lerp, clamp01, fillCss });
})();
