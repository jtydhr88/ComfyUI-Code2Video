(() => {
  'use strict';
  const { easingFn, clamp01 } = c2v.util;
  const { formatNumber, measure } = c2v.numbers;

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const fx = n => +n.toFixed(2);
  const niceStep = range => {
    const raw = range / 5, k = 10 ** Math.floor(Math.log10(raw || 1)), r = raw / k;
    return k * (r <= 1 ? 1 : r <= 2 ? 2 : r <= 2.5 ? 2.5 : r <= 5 ? 5 : 10);
  };
  const scaleOf = (vals, p) => {
    const finite = vals.filter(v => typeof v === 'number' && isFinite(v));
    const dmin = finite.length ? Math.min(...finite) : 0, dmax = finite.length ? Math.max(...finite) : 1;
    let lo = typeof p.min === 'number' ? p.min : Math.min(0, dmin);
    let hi = typeof p.max === 'number' ? p.max : Math.max(dmax, lo + 1e-9);
    const step = niceStep(hi - lo || 1);
    if (typeof p.min !== 'number' && lo < 0) lo = Math.floor(lo / step) * step;
    if (typeof p.max !== 'number') hi = Math.ceil(hi / step - 1e-9) * step || step;
    const ticks = [];
    for (let v = lo; v <= hi + step * 1e-6; v += step) ticks.push(+v.toFixed(10));
    return { lo, hi, ticks };
  };
  const color = (p, s, i) => (s && s.color) || (Array.isArray(p.colors) && p.colors.length ? p.colors[i % p.colors.length] : '#888');
  const stagger = (P, i, n, mode) => {
    if (mode !== 'draw' || n <= 1) return P;
    const span = Math.max(0.35, 1 / n);
    return clamp01((P - (i / (n - 1)) * (1 - span)) / span);
  };
  const roundTop = (x, y, w, h, r) => {
    if (h <= 0 || w <= 0) return '';
    r = Math.min(r, w / 2, h);
    return `M${fx(x)},${fx(y + h)}V${fx(y + r)}Q${fx(x)},${fx(y)} ${fx(x + r)},${fx(y)}H${fx(x + w - r)}Q${fx(x + w)},${fx(y)} ${fx(x + w)},${fx(y + r)}V${fx(y + h)}Z`;
  };
  const roundRight = (x, y, w, h, r) => {
    if (h <= 0 || w <= 0) return '';
    r = Math.min(r, h / 2, w);
    return `M${fx(x)},${fx(y)}H${fx(x + w - r)}Q${fx(x + w)},${fx(y)} ${fx(x + w)},${fx(y + r)}V${fx(y + h - r)}Q${fx(x + w)},${fx(y + h)} ${fx(x + w - r)},${fx(y + h)}H${fx(x)}Z`;
  };
  const arc = (cx, cy, r0, r1, a0, a1) => {
    if (a1 - a0 <= 1e-6) return '';
    if (a1 - a0 >= Math.PI * 2 - 1e-6) a1 = a0 + Math.PI * 2 - 1e-4;
    const pt = (r, a) => `${fx(cx + r * Math.cos(a))},${fx(cy + r * Math.sin(a))}`;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    if (r0 <= 0) return `M${fx(cx)},${fx(cy)}L${pt(r1, a0)}A${fx(r1)},${fx(r1)} 0 ${large} 1 ${pt(r1, a1)}Z`;
    return `M${pt(r1, a0)}A${fx(r1)},${fx(r1)} 0 ${large} 1 ${pt(r1, a1)}L${pt(r0, a1)}A${fx(r0)},${fx(r0)} 0 ${large} 0 ${pt(r0, a0)}Z`;
  };

  const legendRow = (items, x, y, fs, font, p) => {
    let out = '', cx = x;
    for (const [name, c] of items) {
      out += `<rect x="${fx(cx)}" y="${fx(y - fs * 0.75)}" width="${fx(fs * 0.8)}" height="${fx(fs * 0.8)}" rx="${fx(fs * 0.15)}" fill="${esc(c)}"/>`;
      out += `<text x="${fx(cx + fs * 1.1)}" y="${fx(y)}">${esc(name)}</text>`;
      cx += fs * 1.1 + measure(name, font) + fs * 1.2;
    }
    return out;
  };

  const hlStyle = (p, i, j, c) => {
    const H = p._hl;
    if (!H || H.k <= 0) return [c, 1];
    if (H.i === i && H.j === j) return [p.highlight_color ? c2v.util.lerp(c, p.highlight_color, H.k) : c, 1];
    return [c, fx(1 - (1 - p.dim_others) * H.k)];
  };
  const hlTip = (p, i, j, x, y, v, label, series, dir) => {
    p._anchors[`tip${j}_${i}`] = { x, y, v, label, series, dir };
  };
  const anchorMarks = p => Object.entries(p._anchors)
    .map(([n, a]) => `<circle cx="${fx(a.x)}" cy="${fx(a.y)}" r="0.01" fill="none" data-c2v-anchor="${n}"/>`).join('');
  const tooltip = (p, fs, font) => {
    const T = p._tip;
    if (!T || !p.tooltip) return '';
    const text = p.tooltip.replace(/\{label\}/g, T.label ?? '').replace(/\{value\}/g, formatNumber(T.v, p)).replace(/\{series\}/g, T.series ?? '');
    const pad = fs * 0.45, tw = measure(text, font) + 2 * pad, th = fs * 1.5, ah = fs * 0.45;
    const k = c2v.util.easingFn('easeOutBack')(p._hl.k);
    let box, tail;
    if (T.dir === 'right') {
      box = [T.x + ah, T.y - th / 2];
      tail = `M${fx(T.x)},${fx(T.y)}L${fx(T.x + ah + 1)},${fx(T.y - ah * 0.8)}V${fx(T.y + ah * 0.8)}Z`;
    } else {
      box = [T.x - tw / 2, T.y - ah - th];
      tail = `M${fx(T.x)},${fx(T.y)}L${fx(T.x - ah * 0.8)},${fx(T.y - ah - 1)}H${fx(T.x + ah * 0.8)}Z`;
    }
    const fill = typeof p.tooltip_fill === 'string' ? p.tooltip_fill : '#ffffff';
    return `<g class="c2v-tooltip" data-c2v-anchor="tooltip" transform="translate(${fx(T.x)},${fx(T.y)}) scale(${fx(k)}) translate(${fx(-T.x)},${fx(-T.y)})">` +
      `<path d="${tail}" fill="${esc(fill)}"/><rect x="${fx(box[0])}" y="${fx(box[1])}" width="${fx(tw)}" height="${fx(th)}" rx="${fx(fs * 0.3)}" fill="${esc(fill)}"/>` +
      `<text x="${fx(box[0] + tw / 2)}" y="${fx(box[1] + th / 2 + fs * 0.35)}" text-anchor="middle" fill="${esc(p.tooltip_color)}" font-weight="600">${esc(text)}</text></g>`;
  };

  const cartesian = (p, d, w, h, fs, font, P, labelOf, uid) => {
    const series = d.series, labels = d.labels || [], n = labels.length, m = series.length;
    const horizontal = p.chart === 'hbar';
    const all = series.flatMap(s => s.values);
    const { lo, hi, ticks } = scaleOf(all, p);
    const tickText = ticks.map(v => formatNumber(v, p));
    let out = '';
    const legendH = p.legend ? fs * 1.8 : 0;
    const valueH = p.values ? fs * 1.4 : fs * 0.6;
    let x0, x1, y0, y1;
    if (horizontal) {
      const labW = p.labels ? Math.max(0, ...labels.map(l => measure(l, font))) + fs * 0.6 : fs * 0.3;
      const valW = p.values ? Math.max(0, ...all.map(v => measure(formatNumber(v, p), font))) + fs * 0.6 : fs * 0.5;
      x0 = labW; x1 = w - valW; y0 = legendH + fs * 0.3; y1 = h - (p.axis ? fs * 1.8 : fs * 0.3);
    } else {
      const tickW = p.axis ? Math.max(0, ...tickText.map(s => measure(s, font))) + fs * 0.6 : fs * 0.3;
      x0 = tickW; x1 = w - fs * 0.5; y0 = legendH + valueH; y1 = h - (p.labels ? fs * 1.8 : fs * 0.3);
    }
    const span = hi - lo || 1;
    const vy = v => y1 - ((v - lo) / span) * (y1 - y0);
    const vx = v => x0 + ((v - lo) / span) * (x1 - x0);
    if (p.legend) out += legendRow(series.map((s, j) => [s.name || `series ${j + 1}`, color(p, s, j)]), x0, fs, fs, font, p);
    ticks.forEach((v, i) => {
      if (horizontal) {
        const x = vx(v);
        if (p.grid_color) out += `<line x1="${fx(x)}" y1="${fx(y0)}" x2="${fx(x)}" y2="${fx(y1)}" stroke="${esc(p.grid_color)}" stroke-width="1"/>`;
        if (p.axis) out += `<text x="${fx(x)}" y="${fx(y1 + fs * 1.3)}" text-anchor="middle">${esc(tickText[i])}</text>`;
      } else {
        const y = vy(v);
        if (p.grid_color) out += `<line x1="${fx(x0)}" y1="${fx(y)}" x2="${fx(x1)}" y2="${fx(y)}" stroke="${esc(p.grid_color)}" stroke-width="1"/>`;
        if (p.axis) out += `<text x="${fx(x0 - fs * 0.4)}" y="${fx(y + fs * 0.35)}" text-anchor="end">${esc(tickText[i])}</text>`;
      }
    });
    const zero = Math.min(Math.max(0, lo), hi);
    if (p.axis) {
      out += horizontal
        ? `<line x1="${fx(vx(zero))}" y1="${fx(y0)}" x2="${fx(vx(zero))}" y2="${fx(y1)}" stroke="${esc(p.axis_color)}" stroke-width="${fx(Math.max(1, fs * 0.06))}"/>`
        : `<line x1="${fx(x0)}" y1="${fx(vy(zero))}" x2="${fx(x1)}" y2="${fx(vy(zero))}" stroke="${esc(p.axis_color)}" stroke-width="${fx(Math.max(1, fs * 0.06))}"/>`;
    }
    const slot = ((horizontal ? y1 - y0 : x1 - x0) / Math.max(n, 1));
    if (p.chart === 'bar' || p.chart === 'hbar') {
      const group = slot * (1 - p.bar_gap), bw = group / Math.max(m, 1), r = p.bar_radius * h / (p.height || 1);
      series.forEach((s, j) => {
        const c = color(p, s, j);
        s.values.forEach((v, i) => {
          if (typeof v !== 'number') return;
          const e = stagger(P, i * m + j, n * m, p.entrance);
          const shown = zero + (v - zero) * e;
          const [fill, op] = hlStyle(p, i, j, c);
          if (horizontal) {
            const y = y0 + i * slot + slot * p.bar_gap / 2 + j * bw;
            const xa = vx(Math.min(zero, shown)), xb = vx(Math.max(zero, shown));
            out += `<path d="${roundRight(xa, y, xb - xa, bw * 0.96, r)}" fill="${esc(fill)}" opacity="${op}" data-c2v-anchor="bar${j}_${i}"/>`;
            if (p.values && e > 0) out += `<text x="${fx(xb + fs * 0.3)}" y="${fx(y + bw * 0.48 + fs * 0.35)}" opacity="${fx(Math.min(1, e * 2) * op)}">${esc(labelOf(v, e))}</text>`;
            hlTip(p, i, j, xb, y + bw * 0.48, v, labels[i], s.name, 'right');
          } else {
            const x = x0 + i * slot + slot * p.bar_gap / 2 + j * bw;
            const ya = vy(Math.max(zero, shown)), yb = vy(Math.min(zero, shown));
            out += `<path d="${roundTop(x, ya, bw * 0.96, yb - ya, r)}" fill="${esc(fill)}" opacity="${op}" data-c2v-anchor="bar${j}_${i}"/>`;
            if (p.values && e > 0) out += `<text x="${fx(x + bw * 0.48)}" y="${fx(ya - fs * 0.35)}" text-anchor="middle" opacity="${fx(Math.min(1, e * 2) * op)}">${esc(labelOf(v, e))}</text>`;
            hlTip(p, i, j, x + bw * 0.48, ya, v, labels[i], s.name, 'up');
          }
        });
      });
      if (p.labels) labels.forEach((l, i) => {
        out += horizontal
          ? `<text x="${fx(x0 - fs * 0.4)}" y="${fx(y0 + (i + 0.5) * slot + fs * 0.35)}" text-anchor="end">${esc(l)}</text>`
          : `<text x="${fx(x0 + (i + 0.5) * slot)}" y="${fx(y1 + fs * 1.3)}" text-anchor="middle">${esc(l)}</text>`;
      });
      return out;
    }
    const px = i => x0 + (i + 0.5) * slot;
    const reveal = p.entrance === 'draw' ? P : 1, rise = p.entrance === 'draw' ? 1 : P;
    const clipW = (x1 - x0) * reveal;
    const id = uid;
    out += `<clipPath id="${id}"><rect x="${fx(x0 - fs)}" y="0" width="${fx(clipW + fs * (reveal >= 1 ? 2 : 1))}" height="${fx(h)}"/></clipPath>`;
    series.forEach((s, j) => {
      const c = color(p, s, j);
      const pts = s.values.map((v, i) => (typeof v === 'number' ? [px(i), vy(zero + (v - zero) * rise), v, i] : null)).filter(Boolean);
      if (!pts.length) return;
      const line = pts.map((q, k) => `${k ? 'L' : 'M'}${fx(q[0])},${fx(q[1])}`).join('');
      let g = '';
      if (p.chart === 'area') g += `<path d="${line}L${fx(pts[pts.length - 1][0])},${fx(vy(zero))}L${fx(pts[0][0])},${fx(vy(zero))}Z" fill="${esc(c)}" fill-opacity="0.3"/>`;
      g += `<path d="${line}" fill="none" stroke="${esc(c)}" stroke-width="${fx(p.line_width * h / (p.height || 1))}" stroke-linejoin="round" stroke-linecap="round"/>`;
      for (const [x, y, v, i] of pts) {
        out += `<circle cx="${fx(x)}" cy="${fx(y)}" r="0.01" fill="none" data-c2v-anchor="point${j}_${i}"/>`;
        if (x - x0 > clipW + 1e-6 && reveal < 1) continue;
        const on = p._hl && p._hl.k > 0 && p._hl.i === i && p._hl.j === j;
        const rr = p.line_width * h / (p.height || 1) * 1.6 * (on ? 1 + p._hl.k : 1);
        if (p.dots || on) g += `<circle cx="${fx(x)}" cy="${fx(y)}" r="${fx(rr)}" fill="${esc(on ? hlStyle(p, i, j, c)[0] : c)}"/>`;
        hlTip(p, i, j, x, y - rr, v, labels[i], s.name, 'up');
        if (p.values) g += `<text x="${fx(x)}" y="${fx(y - fs * 0.6)}" text-anchor="middle" opacity="${fx(Math.min(1, P * 2))}">${esc(labelOf(v, rise))}</text>`;
      }
      out += `<g clip-path="url(#${id})">${g}</g>`;
    });
    if (p.labels) labels.forEach((l, i) => { out += `<text x="${fx(px(i))}" y="${fx(y1 + fs * 1.3)}" text-anchor="middle">${esc(l)}</text>`; });
    return out;
  };

  const pie = (p, d, w, h, fs, font, P, labelOf) => {
    const s = d.series[0] || { values: [] }, labels = d.labels || [];
    const vals = s.values.map(v => (typeof v === 'number' && v > 0 ? v : 0));
    const total = vals.reduce((a, b) => a + b, 0) || 1;
    const legendH = p.legend ? fs * 1.8 * Math.ceil(labels.length / 4) : 0;
    const R = Math.max(1, Math.min(w, h - legendH) / 2 - (p.labels ? fs * 0.4 : 0));
    const cx = w / 2, cy = legendH + (h - legendH) / 2;
    const r0 = p.chart === 'donut' ? R * p.inner_radius : 0;
    let out = '', acc = 0;
    const n = vals.length;
    vals.forEach((v, i) => {
      const a0 = -Math.PI / 2 + (acc / total) * Math.PI * 2;
      acc += v;
      const a1 = -Math.PI / 2 + (acc / total) * Math.PI * 2;
      let b0 = a0, b1 = a1, scale = 1;
      if (p.entrance === 'draw') { scale = stagger(P, i, n, 'draw'); }
      else { const sweep = -Math.PI / 2 + P * Math.PI * 2; b1 = Math.min(a1, sweep); }
      if (b1 <= b0 || scale <= 0) return;
      const c = color(p, null, i), [fill, op] = hlStyle(p, i, 0, c);
      out += `<path d="${arc(cx, cy, r0 * scale, R * scale, b0, b1)}" fill="${esc(fill)}" opacity="${op}" stroke="rgba(0,0,0,0.25)" stroke-width="1"/>`;
      const midA = (b0 + b1) / 2;
      hlTip(p, i, 0, cx + R * scale * Math.cos(midA), cy + R * scale * Math.sin(midA), v, labels[i], s.name, 'up');
      if ((p.labels || p.values) && (b1 - b0) > 0.12) {
        const mid = (b0 + b1) / 2, rr = r0 > 0 ? (r0 + R) / 2 : R * 0.62;
        const lx = cx + rr * Math.cos(mid) * scale, ly = cy + rr * Math.sin(mid) * scale;
        const lines = [];
        if (p.labels) lines.push(labels[i]);
        if (p.values) lines.push(labelOf(v, p.entrance === 'count' ? P : 1));
        lines.forEach((t, k) => {
          out += `<text x="${fx(lx)}" y="${fx(ly + (k - (lines.length - 1) / 2) * fs * 1.15 + fs * 0.35)}" text-anchor="middle" font-weight="${k === 0 && p.labels ? 700 : 400}">${esc(t)}</text>`;
        });
      }
    });
    if (p.legend) {
      for (let row = 0; row * 4 < labels.length; row++) {
        out += legendRow(labels.slice(row * 4, row * 4 + 4).map((l, k) => [l, color(p, null, row * 4 + k)]), fs * 0.3, fs * (1 + row * 1.8), fs, font, p);
      }
    }
    return out;
  };

  const race = (p, d, w, h, fs, font, P, labelOf, t) => {
    const labels = d.labels || [], series = d.series, n = labels.length;
    if (!n) return '';
    const pos = Math.min(Math.max(t / p.period, 0), n - 1);
    const valueAt = (s, q) => {
      const i = Math.min(Math.floor(q), n - 1), f = q - i;
      const a = s.values[i] ?? 0, b = s.values[Math.min(i + 1, n - 1)] ?? a;
      return a + (b - a) * f;
    };
    const K = 4;
    const q0 = Math.floor(pos * K) / K, q1 = Math.min(q0 + 1 / K, n - 1), f = q1 > q0 ? (pos - q0) / (q1 - q0) : 0;
    const rankAt = q => {
      const order = series.map((s, j) => [valueAt(s, q), j]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
      const r = new Array(series.length);
      order.forEach(([, j], k) => { r[j] = k; });
      return r;
    };
    const ra = rankAt(q0), rb = rankAt(q1), k = f * f * (3 - 2 * f);
    const top = Math.min(p.top_n, series.length);
    const vals = series.map(s => valueAt(s, pos));
    const lo = typeof p.min === 'number' ? p.min : 0, hi = typeof p.max === 'number' ? p.max : Math.max(lo + 1e-9, ...vals), range = hi - lo || 1;
    const labW = p.labels ? Math.max(0, ...series.map(s => measure(s.name || '', font))) + fs * 0.6 : fs * 0.3;
    const valW = p.values ? measure(formatNumber(Math.max(hi, ...vals), p), font) + fs * 0.8 : fs * 0.5;
    const head = p.period_position === 'top' ? fs * 3.4 : 0;
    const x0 = labW, x1 = w - valW, y0 = fs * 0.3 + head + (p.axis ? fs * 1.6 : 0), y1 = h - fs * 0.3;
    let out = '';
    if (p.axis) {
      const step = niceStep(range), tf = Number.isInteger(step) && Number.isInteger(lo) ? { ...p, decimals: 0 } : p;
      for (let q = 0; q * step <= range * (1 + 1e-9); q++) {
        const x = x0 + (x1 - x0) * q * step / range;
        if (p.grid_color) out += `<line x1="${fx(x)}" y1="${fx(y0 - fs * 0.3)}" x2="${fx(x)}" y2="${fx(y1)}" stroke="${esc(p.grid_color)}" stroke-width="1"/>`;
        out += `<text x="${fx(x)}" y="${fx(y0 - fs * 0.6)}" text-anchor="middle" opacity="0.7">${esc(formatNumber(lo + q * step, tf))}</text>`;
      }
    }
    const slot = (y1 - y0) / top, bh = slot * (1 - p.bar_gap);
    const H = p._hl;
    series.forEach((s, j) => {
      const rank = ra[j] + (rb[j] - ra[j]) * k;
      if (rank >= top) return;
      const y = y0 + rank * slot + slot * p.bar_gap / 2;
      const len = (x1 - x0) * Math.max(vals[j] - lo, 0) / range * P;
      const fade = clamp01(top - rank);
      let c = color(p, s, j);
      if (H && H.k > 0 && p.highlight_color) c = c2v.util.lerp(c, p.highlight_color, +(clamp01(1 - Math.abs(rank - H.i)) * H.k).toFixed(3));
      out += `<g opacity="${fx(fade)}"><path d="${roundRight(x0, y, len, bh, p.bar_radius * h / (p.height || 1))}" fill="${esc(c)}"/>`;
      if (p.labels) out += `<text x="${fx(x0 - fs * 0.4)}" y="${fx(y + bh / 2 + fs * 0.35)}" text-anchor="end">${esc(s.name || '')}</text>`;
      if (p.values) out += `<text x="${fx(x0 + len + fs * 0.3)}" y="${fx(y + bh / 2 + fs * 0.35)}">${esc(labelOf(vals[j], 1))}</text>`;
      out += '</g>';
    });
    const period = labels[Math.min(n - 1, Math.floor(pos + 1e-9))];
    if (p.period_position === 'top') out += `<text x="${fx(w)}" y="${fx(fs * 2.8)}" text-anchor="end" font-size="${fx(fs * 3)}" font-weight="800">${esc(period)}</text>`;
    else if (p.period_position === 'bottom') out += `<text x="${fx(x1 - fs * 0.2)}" y="${fx(y1 - fs * 0.4)}" text-anchor="end" font-size="${fx(fs * 3)}" font-weight="800" opacity="0.35">${esc(period)}</text>`;
    return out;
  };

  const stacked = (p, d, w, h, fs, font, P, labelOf) => {
    const labels = d.labels || [], series = d.series, n = labels.length;
    const totals = labels.map((_, i) => series.reduce((a, s) => a + Math.max(0, +s.values[i] || 0), 0));
    const { lo, hi, ticks } = scaleOf([0, ...totals], p);
    const tickW = p.axis ? Math.max(0, ...ticks.map(v => measure(formatNumber(v, p), font))) + fs * 0.6 : fs * 0.3;
    const legendH = p.legend ? fs * 1.8 : 0;
    const x0 = tickW, x1 = w - fs * 0.5, y0 = legendH + (p.values ? fs * 1.4 : fs * 0.6), y1 = h - (p.labels ? fs * 1.8 : fs * 0.3);
    const vy = v => y1 - ((v - lo) / (hi - lo || 1)) * (y1 - y0);
    let out = p.legend ? legendRow(series.map((s, j) => [s.name || `series ${j + 1}`, color(p, s, j)]), x0, fs, fs, font, p) : '';
    ticks.forEach(v => {
      if (p.grid_color) out += `<line x1="${fx(x0)}" y1="${fx(vy(v))}" x2="${fx(x1)}" y2="${fx(vy(v))}" stroke="${esc(p.grid_color)}" stroke-width="1"/>`;
      if (p.axis) out += `<text x="${fx(x0 - fs * 0.4)}" y="${fx(vy(v) + fs * 0.35)}" text-anchor="end">${esc(formatNumber(v, p))}</text>`;
    });
    const slot = (x1 - x0) / Math.max(n, 1), bw = slot * (1 - p.bar_gap), r = p.bar_radius * h / (p.height || 1);
    labels.forEach((l, i) => {
      const e = stagger(P, i, n, p.entrance), x = x0 + i * slot + slot * p.bar_gap / 2;
      let acc = 0;
      series.forEach((s, j) => {
        const v = Math.max(0, +s.values[i] || 0) * e;
        if (v <= 0) return;
        const [fill, op] = hlStyle(p, i, j, color(p, s, j));
        const ya = vy(acc + v), yb = vy(acc);
        out += j === series.length - 1 || series.slice(j + 1).every(q => !(+q.values[i] > 0))
          ? `<path d="${roundTop(x, ya, bw, yb - ya, r)}" fill="${esc(fill)}" opacity="${op}"/>`
          : `<rect x="${fx(x)}" y="${fx(ya)}" width="${fx(bw)}" height="${fx(yb - ya)}" fill="${esc(fill)}" opacity="${op}"/>`;
        hlTip(p, i, j, x + bw / 2, ya, +s.values[i], l, s.name, 'up');
        acc += v;
      });
      if (p.values && e > 0) out += `<text x="${fx(x + bw / 2)}" y="${fx(vy(acc) - fs * 0.35)}" text-anchor="middle" opacity="${fx(Math.min(1, e * 2))}">${esc(labelOf(totals[i], e))}</text>`;
      if (p.labels) out += `<text x="${fx(x + bw / 2)}" y="${fx(y1 + fs * 1.3)}" text-anchor="middle">${esc(l)}</text>`;
    });
    if (p.axis) out += `<line x1="${fx(x0)}" y1="${fx(vy(0))}" x2="${fx(x1)}" y2="${fx(vy(0))}" stroke="${esc(p.axis_color)}" stroke-width="${fx(Math.max(1, fs * 0.06))}"/>`;
    return out;
  };

  const segments = (p, d, w, h, fs, font, P, labelOf) => {
    const labels = d.labels || [], s = d.series[0] || { values: [] }, n = labels.length;
    const vals = s.values.map(v => (typeof v === 'number' ? v : 0));
    const max = typeof p.max === 'number' ? p.max : Math.max(1e-9, ...vals);
    const labW = p.labels ? Math.max(0, ...labels.map(l => measure(l, font))) + fs * 0.8 : 0;
    const valW = p.values ? Math.max(...vals.map(v => measure(formatNumber(v, p), font)), measure(formatNumber(max, p), font)) + fs * 0.8 : 0;
    const rowH = h / Math.max(n, 1), cellsW = Math.max(1, w - labW - valW), N = Math.max(1, p.cells | 0);
    const cw = cellsW / N, gap = cw * p.cell_gap, chh = Math.min(rowH * 0.6, fs * 1.3);
    let out = '';
    labels.forEach((l, i) => {
      const e = stagger(P, i, n, p.entrance), cy = (i + 0.5) * rowH;
      const shown = vals[i] * e, lit = Math.round(Math.max(0, Math.min(1, shown / max)) * N);
      const c = color(p, s.color ? s : null, i), [fill, op] = hlStyle(p, i, 0, c);
      const ro = fx(Math.min(1, e * 3) * op);
      if (p.labels) out += `<text x="0" y="${fx(cy + fs * 0.35)}" opacity="${ro}">${esc(l)}</text>`;
      for (let k = 0; k < N; k++) {
        out += `<rect class="c2v-cell${k < lit ? ' lit' : ''}" x="${fx(labW + k * cw + gap / 2)}" y="${fx(cy - chh / 2)}" width="${fx(cw - gap)}" height="${fx(chh)}" rx="${fx(Math.min(p.bar_radius * h / (p.height || 1), (cw - gap) / 2))}" fill="${esc(k < lit ? fill : p.cell_color)}" opacity="${ro}"/>`;
      }
      if (p.values) out += `<text x="${fx(w)}" y="${fx(cy + fs * 0.35)}" text-anchor="end" opacity="${ro}">${esc(formatNumber(shown, p))}</text>`;
      hlTip(p, i, 0, labW + lit * cw, cy - chh / 2, vals[i], l, s.name, 'up');
    });
    return out;
  };

  const gauge = (p, d, w, h, fs, font, P, labelOf) => {
    const s = d.series[0] || { values: [] }, v = +(s.values[0] ?? 0) || 0;
    const max = typeof p.max === 'number' ? p.max : 100, min = typeof p.min === 'number' ? p.min : 0;
    const R = Math.min(w, h) / 2 * 0.96, th = R * (1 - p.inner_radius), rm = R - th / 2, cx = w / 2, cy = h / 2;
    const a0 = (p.start_angle - 90) * Math.PI / 180, sweep = p.sweep * Math.PI / 180;
    const frac = clamp01((v - min) / (max - min || 1)) * P;
    const pt = a => `${fx(cx + rm * Math.cos(a))},${fx(cy + rm * Math.sin(a))}`;
    const arcD = (b0, b1) => {
      if (b1 - b0 >= Math.PI * 2 - 1e-6) b1 = b0 + Math.PI * 2 - 1e-4;
      return `M${pt(b0)}A${fx(rm)},${fx(rm)} 0 ${b1 - b0 > Math.PI ? 1 : 0} 1 ${pt(b1)}`;
    };
    const c = color(p, s, 0);
    let out = `<path d="${arcD(a0, a0 + sweep)}" fill="none" stroke="${esc(p.track_color)}" stroke-width="${fx(th)}" stroke-linecap="round"/>`;
    if (frac > 0) out += `<path d="${arcD(a0, a0 + sweep * frac)}" fill="none" stroke="${esc(c)}" stroke-width="${fx(th)}" stroke-linecap="round"/>`;
    if (p.values) out += `<text x="${fx(cx)}" y="${fx(cy + fs * 0.9)}" text-anchor="middle" font-size="${fx(fs * 2.4)}" font-weight="700">${esc(labelOf(v, P))}</text>`;
    if (p.labels && (d.labels || [])[0]) out += `<text x="${fx(cx)}" y="${fx(cy + fs * 2.2)}" text-anchor="middle" opacity="0.75">${esc(d.labels[0])}</text>`;
    return out;
  };

  const radar = (p, d, w, h, fs, font, P, labelOf) => {
    const labels = d.labels || [], n = labels.length, series = d.series;
    if (n < 3) return '';
    const all = series.flatMap(s => s.values.filter(v => typeof v === 'number'));
    const max = typeof p.max === 'number' ? p.max : scaleOf(all, p).hi;
    const R = Math.max(1, Math.min(w, h) / 2 - fs * 0.6), cx = w / 2, cy = h / 2;
    const at = (i, r) => [cx + r * Math.sin(i / n * Math.PI * 2), cy - r * Math.cos(i / n * Math.PI * 2)];
    let out = '';
    for (let ring = 1; ring <= 4; ring++) {
      out += `<path d="${labels.map((_, i) => `${i ? 'L' : 'M'}${at(i, R * ring / 4).map(fx).join(',')}`).join('')}Z" fill="none" stroke="${esc(p.track_color)}" stroke-width="1"/>`;
    }
    labels.forEach((l, i) => {
      const [x, y] = at(i, R);
      out += `<line x1="${fx(cx)}" y1="${fx(cy)}" x2="${fx(x)}" y2="${fx(y)}" stroke="${esc(p.track_color)}" stroke-width="1"/>`;
      if (p.labels) {
        const [lx, ly] = at(i, R + fs * 0.8), sx = Math.sin(i / n * Math.PI * 2);
        out += `<text x="${fx(lx)}" y="${fx(ly + fs * 0.35)}" text-anchor="${Math.abs(sx) < 0.2 ? 'middle' : sx > 0 ? 'start' : 'end'}">${esc(l)}</text>`;
      }
    });
    series.forEach((s, j) => {
      const e = stagger(P, j, series.length, p.entrance), c = color(p, s, j), [fill, op] = hlStyle(p, -1, j, c);
      const pts = labels.map((_, i) => at(i, R * clamp01((+s.values[i] || 0) / (max || 1)) * e));
      out += `<path d="${pts.map((q, i) => `${i ? 'L' : 'M'}${fx(q[0])},${fx(q[1])}`).join('')}Z" fill="${esc(fill)}" fill-opacity="0.25" stroke="${esc(fill)}" stroke-width="${fx(p.line_width * h / (p.height || 1))}" stroke-linejoin="round" opacity="${op}"/>`;
      pts.forEach((q, i) => {
        if (p.dots) out += `<circle cx="${fx(q[0])}" cy="${fx(q[1])}" r="${fx(p.line_width * h / (p.height || 1) * 1.6)}" fill="${esc(hlStyle(p, i, j, c)[0])}"/>`;
        hlTip(p, i, j, q[0], q[1], s.values[i], labels[i], s.name, 'up');
      });
    });
    return out;
  };

  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

  const mixData = (a, b, k) => {
    if (k >= 1) return b;
    const la = a.labels || [], lb = b.labels || [], sa = a.series || [], sb = b.series || [];
    const n = Math.max(la.length, lb.length);
    const pick = k < 0.5 ? (x, y) => (x != null ? x : y) : (x, y) => (y != null ? y : x);
    const labels = Array.from({ length: n }, (_, i) => pick(la[i], lb[i]));
    const series = Array.from({ length: Math.max(sa.length, sb.length) }, (_, j) => {
      const x = sa[j], y = sb[j], vx = (x && x.values) || [], vy = (y && y.values) || [];
      const values = Array.from({ length: n }, (_, i) => {
        const u = vx[i], v = vy[i];
        if (!isNum(u) && !isNum(v)) return null;
        const a0 = isNum(u) ? u : 0, b0 = isNum(v) ? v : 0;
        return a0 + (b0 - a0) * k;
      });
      return { ...(pick(x, y) || {}), values };
    });
    return { labels, series };
  };

  const morph = (p, d, t) => {
    if (!Array.isArray(p.steps)) return d;
    for (const s of p.steps) {
      if (!s || !isNum(s.at) || !s.data || typeof s.data !== 'object' || t < s.at) break;
      const du = s.duration === undefined ? 1 : s.duration;
      const k = isNum(du) && du > 0 ? easingFn(s.easing || 'easeInOutCubic')(clamp01((t - s.at) / du)) : 1;
      d = mixData(d, s.data, k);
    }
    return d;
  };

  c2v.registerLayer('chart', {
    composite: true,
    create(el) {
      el._svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      el._svg.style.display = 'block';
      el._svg.style.overflow = 'visible';
      el.appendChild(el._svg);
    },
    update(el, p, ctx) {
      const w = Math.max(1, p.width * ctx.W), h = Math.max(1, p.height * ctx.H), fs = p.font_size * ctx.H;
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const svg = el._svg;
      svg.setAttribute('width', w);
      svg.setAttribute('height', h);
      svg.setAttribute('viewBox', `0 0 ${fx(w)} ${fx(h)}`);
      const font = `${fs}px ${p.font}`;
      const P = typeof p.progress === 'number' ? clamp01(p.progress)
        : p.entrance === 'none' || !(p.entrance_duration > 0) ? 1 : easingFn(p.easing)(clamp01(ctx.t / p.entrance_duration));
      const labelOf = (v, e) => formatNumber(p.entrance === 'count' ? v * e : v, p);
      const d = morph(p, p.data || { labels: [], series: [] }, ctx.t);
      p._hl = p.highlight >= 0 ? { i: p.highlight, j: p.highlight_series, k: easingFn('easeOutCubic')(clamp01((ctx.t - p.highlight_at) / 0.3)) } : null;
      p._anchors = {};
      const KIND = { pie, donut: pie, race: null, stacked, segments, gauge, radar };
      let body = p.chart === 'race' ? race(p, d, w, h, fs, font, P, labelOf, Math.max(ctx.t, 0))
        : KIND[p.chart] ? KIND[p.chart](p, d, w, h, fs, font, P, labelOf)
          : cartesian(p, d, w, h, fs, font, P, labelOf, 'c2v-clip-' + (ctx.node.path || '').replace(/[^\w-]/g, '_'));
      p._tip = p._hl && p._hl.k > 0 ? p._anchors[`tip${p._hl.j}_${p._hl.i}`] || null : null;
      body += anchorMarks(p) + tooltip(p, fs, font);
      const html = `<g font-family="${esc(p.font)}" font-size="${fx(fs)}" fill="${esc(p.text_color)}" style="font-variant-numeric: tabular-nums">${body}</g>`;
      const m = p.chart === 'radar' || p.highlight >= 0 ? Math.ceil(fs * 6) : 0;
      if (svg._m !== m || m) {
        svg._m = m;
        svg.style.margin = m ? `${-m}px 0 0 ${-m}px` : '';
        svg.setAttribute('width', w + 2 * m);
        svg.setAttribute('height', h + 2 * m);
        svg.setAttribute('viewBox', `${-m} ${-m} ${fx(w + 2 * m)} ${fx(h + 2 * m)}`);
      }
      if (svg._html !== html) { svg._html = html; svg.innerHTML = html; }
    },
  });
})();
