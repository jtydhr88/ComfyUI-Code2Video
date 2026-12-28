(() => {
  'use strict';
  const { easingFn, clamp01 } = c2v.util;
  const frac = x => x - Math.floor(x);

  c2v.registerChain('timeRemap', {
    remap(p, t, ctx) {
      const c = p.curve != null && isFinite(+p.curve) ? +p.curve
        : p.reverse ? ctx.duration * p.speed - 1 / ctx.fps - t * p.speed + p.offset : t * p.speed + p.offset;
      return p.posterize > 0 ? Math.floor(c * p.posterize + 1e-6) / p.posterize : c;
    },
    apply() {},
  });

  const ARGS = { m: 'xy', l: 'xy', t: 'xy', h: 'x', v: 'y', c: 'xyxyxy', s: 'xyxy', q: 'xyxy', a: 'xy..-xy', z: '' };
  const scalePath = (d, W, H) => {
    const out = [];
    for (const [, cmd, args] of d.matchAll(/([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)/g)) {
      const nums = (args.match(/[+-]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?/g) || []).map(Number);
      const pat = ARGS[cmd.toLowerCase()];
      const scaled = nums.map((n, i) => {
        const r = pat ? pat[i % pat.length] : '.';
        return r === 'x' ? n * W : r === 'y' ? n * H : n;
      });
      out.push(cmd + scaled.join(' '));
    }
    return out.join(' ');
  };
  const pointsPath = (pts, W, H, smooth, closed) => {
    const P = pts.map(([x, y]) => [x * W, y * H]);
    const n = P.length;
    if (!smooth || n < 3) return 'M' + P.map(p => p.join(' ')).join(' L') + (closed ? ' Z' : '');
    const at = i => (closed ? P[(i + n) % n] : P[Math.min(Math.max(i, 0), n - 1)]);
    let d = `M${P[0][0]} ${P[0][1]}`;
    for (let i = 0; i < (closed ? n : n - 1); i++) {
      const p0 = at(i - 1), p1 = at(i), p2 = at(i + 1), p3 = at(i + 2);
      d += ` C${p1[0] + (p2[0] - p0[0]) / 6} ${p1[1] + (p2[1] - p0[1]) / 6} ${p2[0] - (p3[0] - p1[0]) / 6} ${p2[1] - (p3[1] - p1[1]) / 6} ${p2[0]} ${p2[1]}`;
    }
    return d + (closed ? ' Z' : '');
  };
  const SAMPLES = 1024;
  const pathCache = new Map();
  const pathTable = (p, W, H) => {
    const key = JSON.stringify([p.path, p.points, p.smooth, p.closed, W, H]);
    let tab = pathCache.get(key);
    if (tab) return tab;
    const d = p.points && p.points.length >= 2 ? pointsPath(p.points, W, H, p.smooth, p.closed) : scalePath(p.path || '', W, H);
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    svg.style.cssText = 'position:absolute;width:0;height:0;visibility:hidden';
    const el = document.createElementNS(NS, 'path');
    el.setAttribute('d', d);
    svg.appendChild(el);
    document.body.appendChild(svg);
    const L = el.getTotalLength();
    const xs = new Float64Array(SAMPLES + 1), ys = new Float64Array(SAMPLES + 1);
    for (let i = 0; i <= SAMPLES; i++) { const q = el.getPointAtLength(L * i / SAMPLES); xs[i] = q.x; ys[i] = q.y; }
    svg.remove();
    tab = { L, xs, ys };
    pathCache.set(key, tab);
    return tab;
  };
  const along = (tab, q) => {
    const f = q * SAMPLES, i = Math.min(Math.floor(f), SAMPLES - 1), k = f - i;
    const x = tab.xs[i] + (tab.xs[i + 1] - tab.xs[i]) * k, y = tab.ys[i] + (tab.ys[i + 1] - tab.ys[i]) * k;
    const a = Math.max(i - 1, 0), b = Math.min(i + 2, SAMPLES);
    return { x, y, angle: Math.atan2(tab.ys[b] - tab.ys[a], tab.xs[b] - tab.xs[a]) * 180 / Math.PI };
  };

  c2v.registerChain('motionPath', {
    moves: true,
    slides: true,
    scales: p => !!p.auto_orient,
    apply(st, p, ctx) {
      const tab = pathTable(p, ctx.W, ctx.H);
      let q = p.progress != null ? +p.progress : easingFn(p.easing)(ctx.duration > 0 ? clamp01(ctx.t / ctx.duration) : 1);
      q = p.loop ? frac(q) : clamp01(q);
      const pt = along(tab, q);
      st.tr.x = pt.x / ctx.W;
      st.tr.y = pt.y / ctx.H;
      if (p.auto_orient) st.tr.rotation += pt.angle + (p.orient_offset || 0);
    },
  });

  const view = (p, ctx) => {
    let x = p.x, y = p.y, zoom = p.zoom, lens = p.lens == null ? 1 : p.lens;
    const k = easingFn(p.preset_easing)(ctx.duration > 0 ? clamp01(ctx.t / ctx.duration) : 0), a = p.amount;
    const cover = 1 / (1 - Math.min(Math.abs(a), 0.9));
    switch (p.preset) {
      case 'dollyZoom': { const d = Math.max(1 + a * k, 0.01); zoom *= d; lens /= d; break; }
      case 'pushIn': zoom *= 1 + a * k; break;
      case 'pullOut': zoom *= 1 + a * (1 - k); break;
      case 'panLeft': zoom *= cover; x += a * (0.5 - k); break;
      case 'panRight': zoom *= cover; x += a * (k - 0.5); break;
      case 'panUp': zoom *= cover; y += a * (0.5 - k); break;
      case 'panDown': zoom *= cover; y += a * (k - 0.5); break;
      case 'kenBurns': zoom *= 1 + a * k; x += a * 0.25 * (k - 0.5); y += a * 0.15 * (k - 0.5); break;
      default: break;
    }
    let sx = 0, sy = 0, sr = 0;
    if (p.shake || p.shake_rotation) {
      const f = c2v.util.fractal, u = ctx.t * p.shake_frequency;
      sx = p.shake * ctx.H * f(p.seed, u, 2);
      sy = p.shake * ctx.H * f(p.seed + 7919, u, 2);
      sr = p.shake_rotation * f(p.seed + 104729, u, 2);
    }
    return { panX: (x - 0.5) * ctx.W + sx, panY: (y - 0.5) * ctx.H + sy, zoom, lens, rotation: p.rotation + sr };
  };
  const project = (tr, cam, depth, W, H) => {
    const f = 1 / (1 + Math.max(depth, -0.9));
    const z = (1 + (cam.zoom - 1) * f) * cam.lens, a = -cam.rotation * Math.PI / 180, cs = Math.cos(a), sn = Math.sin(a);
    const ax = tr.x * W - W / 2 - cam.panX * f, ay = tr.y * H - H / 2 - cam.panY * f;
    tr.x = (W / 2 + z * (ax * cs - ay * sn)) / W;
    tr.y = (H / 2 + z * (ax * sn + ay * cs)) / H;
    tr.rotation -= cam.rotation;
    tr.scale = Array.isArray(tr.scale) ? tr.scale.map(s => s * z) : tr.scale * z;
  };

  c2v.util.projectCamera = project;
  c2v.registerChain('camera', {
    moves: true,
    scales: () => true,
    apply(st, p, ctx) {
      const cam = view(p, ctx);
      st.camera = { cam, parallax: !!p.parallax };
      if (!p.parallax) project(st.tr, cam, 0, ctx.W, ctx.H);
      else st.childHooks.push((cst, cctx) => project(cst.tr, cam, cst.tr.depth || 0, cctx.W, cctx.H));
    },
  });
})();
