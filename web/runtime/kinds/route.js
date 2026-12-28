(() => {
  'use strict';
  const U = c2v.util;
  const NS = 'http://www.w3.org/2000/svg';
  const fx = n => +(+n).toFixed(2);
  const merc = lat => { lat = Math.max(Math.min(lat, 85.05113), -85.05113) * Math.PI / 180; return Math.log(Math.tan(Math.PI / 4 + lat / 2)); };
  const project = (lon, lat, b, proj) => {
    const [w, s, e, n] = b;
    const x = (lon - w) / (e - w);
    const y = proj === 'mercator' ? (merc(n) - merc(lat)) / (merc(n) - merc(s)) : (n - lat) / (n - s);
    return [x, y];
  };
  const lonlat = q => (Array.isArray(q) ? [q[0], q[1], q[2]] : [q.lon, q.lat, q.label]);
  const sampled = (pts, smooth) => {
    if (!smooth || pts.length < 3) return pts.map(q => q.slice());
    const out = [], n = 20;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(i + 2, pts.length - 1)];
      for (let k = 0; k < n; k++) {
        const t = k / n, t2 = t * t, t3 = t2 * t;
        out.push([0, 1].map(j => 0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3)));
      }
    }
    out.push(pts[pts.length - 1].slice());
    return out;
  };
  const PLANE = 'M0.5,0 L0.1,-0.07 L-0.05,-0.45 L-0.17,-0.45 L-0.07,-0.07 L-0.32,-0.06 L-0.42,-0.2 L-0.5,-0.2 L-0.45,0 L-0.5,0.2 L-0.42,0.2 L-0.32,0.06 L-0.07,0.07 L-0.17,0.45 L-0.05,0.45 L0.1,0.07 Z';
  const ARROW = 'M0.5,0 L-0.4,-0.38 L-0.2,0 L-0.4,0.38 Z';

  const mapRect = (fit, bw, bh, iw, ih) => {
    if (!iw || !ih || fit === 'fill') return [0, 0, bw, bh];
    let k = fit === 'cover' ? Math.max(bw / iw, bh / ih) : fit === 'contain' ? Math.min(bw / iw, bh / ih) : 1;
    const w = iw * k, h = ih * k;
    return [(bw - w) / 2, (bh - h) / 2, w, h];
  };

  c2v.registerLayer('route', {
    composite: true,
    create(el, p) {
      if (p.map) {
        el._img = new Image();
        Object.assign(el._img.style, { position: 'absolute', left: '0px', top: '0px', width: '100%', height: '100%', display: 'block' });
        el._img.draggable = false;
        el.appendChild(el._img);
      }
      el._svg = document.createElementNS(NS, 'svg');
      Object.assign(el._svg.style, { position: 'absolute', left: '0px', top: '0px', overflow: 'visible' });
      el.appendChild(el._svg);
      el._labels = document.createElement('div');
      Object.assign(el._labels.style, { position: 'absolute', left: '0px', top: '0px' });
      el.appendChild(el._labels);
    },
    async load(el, p, ctx) {
      if (el._img) { el._img.src = ctx.media(p.map); await el._img.decode(); }
    },
    update(el, p, ctx) {
      const bw = p.width * ctx.W, bh = p.height * ctx.H, H = ctx.H;
      el.style.width = bw + 'px';
      el.style.height = bh + 'px';
      if (el._img) el._img.style.objectFit = p.fit;
      const iw = el._img ? el._img.naturalWidth : 0, ih = el._img ? el._img.naturalHeight : 0;
      const [rx, ry, rw, rh] = mapRect(p.fit, bw, bh, iw, ih);
      const px = (lon, lat) => { const [x, y] = project(lon, lat, p.bounds, p.projection); return [rx + x * rw, ry + y * rh]; };
      const pts = (p.points || []).map(lonlat).map(([lon, lat]) => px(lon, lat));
      const line = sampled(pts, p.smooth);
      const cum = [0];
      for (let i = 1; i < line.length; i++) cum.push(cum[i - 1] + Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]));
      const total = cum[cum.length - 1] || 1;
      const P = typeof p.progress === 'number' ? U.clamp01(p.progress)
        : p.draw_duration > 0 ? U.easingFn(p.easing)(U.clamp01((ctx.t - p.draw_start) / p.draw_duration)) : (ctx.t >= p.draw_start ? 1 : 0);
      const L = P * total;
      const drawn = [line[0]];
      let head = line[0], ang = 0;
      for (let i = 1; i < line.length; i++) {
        const a = line[i - 1], b = line[i];
        ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
        if (cum[i] <= L) { drawn.push(b); head = b; continue; }
        const f = (L - cum[i - 1]) / Math.max(cum[i] - cum[i - 1], 1e-9);
        head = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
        drawn.push(head);
        break;
      }
      const d = q => q.map((v, i) => `${i ? 'L' : 'M'}${fx(v[0])},${fx(v[1])}`).join('');
      const lw = p.line_width * H;
      const dash = p.dash > 0 ? `stroke-dasharray="${fx(p.dash * H)} ${fx(p.dash * H * 0.8)}"` : '';
      let html = '';
      if (p.ghost_color) html += `<path d="${d(line)}" fill="none" stroke="${p.ghost_color}" stroke-width="${fx(lw)}" stroke-linecap="round" stroke-linejoin="round" ${dash}/>`;
      if (L > 0) {
        if (p.glow > 0) html += `<path d="${d(drawn)}" fill="none" stroke="${p.line_color}" stroke-width="${fx(lw * 2)}" stroke-linecap="round" stroke-linejoin="round" style="filter: blur(${fx(p.glow * H)}px)" opacity="0.8"/>`;
        html += `<path d="${d(drawn)}" fill="none" stroke="${p.line_color}" stroke-width="${fx(lw)}" stroke-linecap="round" stroke-linejoin="round" ${dash}/>`;
      }
      let labels = '';
      for (const s of p.stops || []) {
        const [lon, lat, label] = lonlat(s);
        const q = px(lon, lat);
        let best = 0, bd = Infinity;
        line.forEach((v, i) => { const dd = Math.hypot(v[0] - q[0], v[1] - q[1]); if (dd < bd) { bd = dd; best = i; } });
        const k = U.easingFn('easeOutBack')(U.clamp01((L - cum[best]) / (0.04 * total) + (L >= total - 1e-6 ? 1 : 0)));
        if (k <= 0) continue;
        const r = p.stop_size * H * k;
        html += `<g transform="translate(${fx(q[0])},${fx(q[1])})"><path d="M0,0 C${fx(-r * 0.4)},${fx(-r * 1.1)} ${fx(-r)},${fx(-r * 1.5)} ${fx(-r)},${fx(-r * 2)} A${fx(r)},${fx(r)} 0 1 1 ${fx(r)},${fx(-r * 2)} C${fx(r)},${fx(-r * 1.5)} ${fx(r * 0.4)},${fx(-r * 1.1)} 0,0Z" fill="${p.stop_color}"/><circle cx="0" cy="${fx(-r * 2)}" r="${fx(r * 0.4)}" fill="#ffffff"/></g>`;
        if (label) labels += `<div style="position:absolute;left:${fx(q[0] + p.stop_size * H * 1.3)}px;top:${fx(q[1] - p.stop_size * H * 2.6)}px;white-space:pre;font-family:${esc(p.font)};font-size:${fx(p.font_size * H)}px;font-weight:600;color:${p.label_color};opacity:${fx(U.clamp01(k))};text-shadow:0 1px 3px rgba(0,0,0,0.6)">${esc(label)}</div>`;
      }
      if (p.marker !== 'none' && L > 0) {
        const m = p.marker_size * H, rot = p.orient ? ang * 180 / Math.PI : 0;
        const shape = p.marker === 'dot' ? `<circle r="0.32" fill="${p.marker_color}" stroke="rgba(0,0,0,0.35)" stroke-width="0.06"/>`
          : `<path d="${p.marker === 'plane' ? PLANE : ARROW}" fill="${p.marker_color}" stroke="rgba(0,0,0,0.35)" stroke-width="0.04"/>`;
        html += `<g transform="translate(${fx(head[0])},${fx(head[1])}) rotate(${fx(rot)}) scale(${fx(m)})">${shape}</g>`;
      }
      const svg = el._svg;
      svg.setAttribute('width', bw);
      svg.setAttribute('height', bh);
      if (svg._html !== html) { svg._html = html; svg.innerHTML = html; }
      if (el._labels._html !== labels) { el._labels._html = labels; el._labels.innerHTML = labels; }
      el._state = { head, angle: ang, drawn: L, total };
    },
  });
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
})();
