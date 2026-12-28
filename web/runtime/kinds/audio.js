(() => {
  'use strict';
  const { clamp01 } = c2v.util;

  c2v.registerAnim('audio', {
    sample(p, t) {
      const vals = p.values || [];
      if (!vals.length) return 0;
      const rate = p.rate ?? 100, start = p.start ?? 0;
      const i = Math.floor((t + (p.layer_start ?? 0) - start) * rate + 0.5);
      if ((i < 0 || i >= vals.length) && p.rest != null) return p.rest;
      return vals[Math.min(Math.max(i, 0), vals.length - 1)];
    },
  });

  const toList = v => (Array.isArray(v) ? v : v == null ? [] : [v]).map(x => clamp01(+x || 0));

  const resample = (a, n) => {
    if (!n || n === a.length || !a.length) return a.slice();
    const out = new Array(n), L = a.length;
    for (let k = 0; k < n; k++) {
      const x0 = (k * L) / n, x1 = ((k + 1) * L) / n;
      if (x1 - x0 >= 1) {
        let s = 0, c = 0;
        for (let i = Math.floor(x0); i < Math.min(Math.ceil(x1), L); i++) { s += a[i]; c++; }
        out[k] = c ? s / c : 0;
      } else {
        const x = Math.min(Math.max((x0 + x1) / 2 - 0.5, 0), L - 1), i = Math.min(Math.floor(x), L - 2);
        out[k] = L < 2 ? a[0] : a[i] + (a[i + 1] - a[i]) * (x - i);
      }
    }
    return out;
  };

  const smooth = (a, s) => (s > 0 && a.length > 2 ? a.map((v, i) => (1 - s) * v + s * ((a[i - 1] ?? v) + (a[i + 1] ?? v)) / 2) : a);

  const paint = (ctx, f, w, h) => {
    if (!f || typeof f === 'string') return f || 'transparent';
    let g;
    if (f.type === 'radial') {
      const cx = (f.cx ?? 0.5) * w, cy = (f.cy ?? 0.5) * h;
      const r = Math.max(...[[0, 0], [w, 0], [0, h], [w, h]].map(([x, y]) => Math.hypot(x - cx, y - cy)));
      g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
    } else {
      const a = ((f.angle ?? 180) * Math.PI) / 180, dx = Math.sin(a), dy = -Math.cos(a);
      const L = (Math.abs(w * dx) + Math.abs(h * dy)) / 2;
      g = ctx.createLinearGradient(w / 2 - dx * L, h / 2 - dy * L, w / 2 + dx * L, h / 2 + dy * L);
    }
    for (const [pos, c] of f.stops || []) g.addColorStop(clamp01(pos), c);
    return g;
  };

  const rect = (ctx, x, y, bw, bh, round) => {
    if (bw <= 0 || bh <= 0) return;
    if (round) ctx.roundRect(x, y, bw, bh, Math.min(bw, bh) / 2);
    else ctx.rect(x, y, bw, bh);
  };

  const draw = (ctx, v, p, w, h, H, style, marks) => {
    const n = v.length;
    if (!n) return;
    const lo = p.min_height;
    const lvl = x => lo + (1 - lo) * x;
    if (style === 'line') {
      ctx.lineWidth = Math.max(p.line_width * H, 1);
      ctx.lineJoin = 'round';
      ctx.lineCap = p.rounded ? 'round' : 'butt';
      ctx.beginPath();
      v.forEach((x, k) => {
        const px = n > 1 ? (k / (n - 1)) * w : w / 2, py = h - lvl(x) * (h - ctx.lineWidth) - ctx.lineWidth / 2;
        if (k) ctx.lineTo(px, py); else ctx.moveTo(px, py);
      });
      ctx.stroke();
      return;
    }
    if (style === 'loop') {
      const R = Math.min(w, h) / 2, r0 = p.inner_radius * R, len = R - r0, cx = w / 2, cy = h / 2;
      const lw = Math.max(p.line_width * H, 1), u = [...v, ...[...v].reverse()];
      const pts = u.map((x, k) => {
        const a = -Math.PI / 2 + ((k + 0.5) * Math.PI) / n, r = r0 + lvl(x) * (len - lw / 2);
        return [cx + Math.cos(a) * r, cy + Math.sin(a) * r];
      });
      const mids = pts.map((a, k) => { const b = pts[(k + 1) % pts.length]; return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; });
      ctx.lineWidth = lw;
      ctx.lineJoin = 'round';
      ctx.strokeStyle = ctx.fillStyle;
      ctx.beginPath();
      ctx.moveTo(...mids[mids.length - 1]);
      pts.forEach((pt, k) => ctx.quadraticCurveTo(pt[0], pt[1], mids[k][0], mids[k][1]));
      ctx.closePath();
      ctx.stroke();
      return;
    }
    if (style === 'circle') {
      const R = Math.min(w, h) / 2, r0 = p.inner_radius * R, len = R - r0, cx = w / 2, cy = h / 2;
      const bw = Math.max(((2 * Math.PI * Math.max(r0, 1)) / n) * (1 - p.gap), 1);
      ctx.beginPath();
      v.forEach((x, k) => {
        const a = -Math.PI / 2 + (k * 2 * Math.PI) / n;
        ctx.save(); ctx.translate(cx, cy); ctx.rotate(a);
        rect(ctx, r0, -bw / 2, Math.max(lvl(x) * len, bw), bw, p.rounded);
        ctx.restore();
      });
      ctx.fill();
      if (marks) {
        ctx.save();
        ctx.fillStyle = p.peak_color;
        ctx.beginPath();
        marks.forEach((x, k) => {
          const a = -Math.PI / 2 + (k * 2 * Math.PI) / n, rr = r0 + lvl(x) * len + bw;
          ctx.moveTo(cx + Math.cos(a) * rr + bw / 2, cy + Math.sin(a) * rr);
          ctx.arc(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr, bw / 2, 0, 2 * Math.PI);
        });
        ctx.fill();
        ctx.restore();
      }
      return;
    }
    const slot = w / n, bw = slot * (1 - p.gap), mid = h / 2, mk = Math.max(2, h * 0.015);
    ctx.beginPath();
    v.forEach((x, k) => {
      const bx = k * slot + (slot - bw) / 2;
      if (style === 'mirror') { const bh = lvl(x) * h; rect(ctx, bx, mid - bh / 2, bw, bh, p.rounded); }
      else { const bh = lvl(x) * (h - (marks ? 2 * mk : 0)); rect(ctx, bx, h - bh, bw, bh, p.rounded); }
    });
    ctx.fill();
    if (marks) {
      ctx.save();
      ctx.fillStyle = p.peak_color;
      ctx.beginPath();
      marks.forEach((x, k) => {
        const bx = k * slot + (slot - bw) / 2;
        if (style === 'mirror') { const bh = lvl(x) * h; ctx.rect(bx, mid - bh / 2 - mk, bw, mk); ctx.rect(bx, mid + bh / 2, bw, mk); }
        else { const y = h - lvl(x) * (h - 2 * mk) - 2 * mk; ctx.rect(bx, y, bw, mk); }
      });
      ctx.fill();
      ctx.restore();
    }
  };

  c2v.registerLayer('spectrum', {
    create(el) {
      el._cv = document.createElement('canvas');
      el._cv.style.display = 'block';
      el.appendChild(el._cv);
    },
    update(el, p, ctx) {
      const w = Math.max(Math.round(p.width * ctx.W), 1), h = Math.max(Math.round(p.height * ctx.H), 1);
      const cv = el._cv;
      if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const g = cv.getContext('2d');
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.clearRect(0, 0, w, h);
      const fill = paint(g, p.fill, w, h);
      g.fillStyle = fill;
      g.strokeStyle = fill;
      if (p.mode === 'waveform') {
        const cols = toList(p.waveform);
        const v = smooth(resample(cols, p.bands || cols.length), p.smoothing);
        const prog = p.wave_duration > 0 ? clamp01((ctx.t + p.layer_start - p.wave_start) / p.wave_duration) : 0;
        g.fillStyle = g.strokeStyle = p.dim_color;
        draw(g, v, p, w, h, ctx.H, p.style, null);
        g.save();
        g.beginPath();
        if (p.style === 'circle') { g.moveTo(w / 2, h / 2); g.arc(w / 2, h / 2, Math.hypot(w, h), -Math.PI / 2, -Math.PI / 2 + prog * 2 * Math.PI); g.closePath(); }
        else g.rect(0, 0, prog * w, h);
        g.clip();
        g.fillStyle = g.strokeStyle = fill;
        draw(g, v, p, w, h, ctx.H, p.style, null);
        g.restore();
        if (p.playhead_color && p.style !== 'circle') {
          g.fillStyle = p.playhead_color;
          g.fillRect(Math.min(Math.round(prog * w), w - 2), 0, 2, h);
        }
        return;
      }
      const v = smooth(resample(toList(p.levels), p.bands), p.smoothing);
      const marks = p.peaks != null && p.style !== 'line' ? smooth(resample(toList(p.peaks), p.bands), p.smoothing).map((m, k) => Math.max(m, v[k] || 0)) : null;
      draw(g, v, p, w, h, ctx.H, p.style, marks);
    },
  });
})();
