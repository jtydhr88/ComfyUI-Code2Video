(() => {
  'use strict';
  const U = c2v.util;
  const { DEG, color, vec, place } = c2v.scene3d;

  const buildEmitter = T => {
    const holder = new T.Group();
    return { holder, emitter: true, op: 1, update(p, tr, t, aspect, shadowSize, inh = 1) { place(T, holder, p, tr); this.op = inh * (p.opacity ?? 1) * (tr.opacity ?? 1); } };
  };

  const TAU = Math.PI * 2;
  const emitted = (T, p, t0) => {
    const out = { pos: [], diam: [], col: [] }, t = t0 + p.time_offset;
    const rate = Math.max(+p.rate, 0), life = Math.max(+p.lifetime, 0.01), lv = +p.lifetime_var, s0 = -p.prewarm;
    if (rate <= 0) return out;
    const i0 = Math.max(0, Math.ceil((t - life * (1 + lv) - s0) * rate - 1e-9)), i1 = Math.floor((t - s0) * rate + 1e-9);
    const seed = (p.seed | 0) * 7919;
    const ext = vec(p.extent, [1, 1, 1]), v = vec(p.velocity, [0, 1, 0]), g = vec(p.gravity, [0, 0, 0]);
    const sp = Math.hypot(v[0], v[1], v[2]), d = sp > 0 ? v.map(x => x / sp) : [0, 1, 0];
    const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    let e1 = cross(d, Math.abs(d[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0]);
    const n1 = Math.hypot(e1[0], e1[1], e1[2]);
    e1 = e1.map(x => x / n1);
    const e2 = cross(d, e1);
    const c0 = color(T, p.color), c1 = p.color_end ? color(T, p.color_end) : c0;
    const size = +p.size, end = p.size_end < 0 ? size : +p.size_end, dr = +p.drag, turb = +p.turbulence;
    const tsc = 1 / Math.max(+p.turbulence_scale, 1e-6), z = t * p.turbulence_speed;
    for (let k = i0; k <= i1; k++) {
      const age = t - (s0 + k / rate), L = life * (1 + lv * (2 * U.hash01(seed + 1, k) - 1));
      if (!(age >= 0 && age < L)) continue;
      const r = n => U.hash01(seed + n, k);
      let pos = [0, 0, 0];
      if (p.shape === 'box') pos = [(r(2) - 0.5) * ext[0], (r(3) - 0.5) * ext[1], (r(4) - 0.5) * ext[2]];
      else if (p.shape === 'sphere') {
        const y = 2 * r(2) - 1, th = r(3) * TAU, rr = Math.cbrt(r(4)), q = Math.sqrt(Math.max(1 - y * y, 0));
        pos = [q * Math.cos(th) * rr * ext[0] / 2, y * rr * ext[1] / 2, q * Math.sin(th) * rr * ext[2] / 2];
      } else if (p.shape === 'disc') {
        const th = r(2) * TAU, rr = Math.sqrt(r(3));
        pos = [Math.cos(th) * rr * ext[0] / 2, 0, Math.sin(th) * rr * ext[2] / 2];
      }
      const ca = 1 - r(5) * (1 - Math.cos(p.spread * DEG / 2)), sa = Math.sqrt(Math.max(1 - ca * ca, 0)), ph = r(6) * TAU;
      const s = sp * (1 + p.speed_var * (2 * r(7) - 1));
      const v0 = [0, 1, 2].map(i => (d[i] * ca + (Math.cos(ph) * e1[i] + Math.sin(ph) * e2[i]) * sa) * s);
      let x;
      if (Math.abs(dr) < 1e-6) x = [0, 1, 2].map(i => pos[i] + v0[i] * age + 0.5 * g[i] * age * age);
      else { const m = (1 - Math.exp(-dr * age)) / dr; x = [0, 1, 2].map(i => pos[i] + (v0[i] - g[i] / dr) * m + g[i] / dr * age); }
      if (turb > 0) {
        const ramp = turb * (1 - Math.exp(-3 * age)), px = x[0] * tsc, py = x[1] * tsc, pz = x[2] * tsc;
        x = [x[0] + U.fbm(seed + 101, py + z, pz) * ramp, x[1] + U.fbm(seed + 202, pz + z, px) * ramp, x[2] + U.fbm(seed + 303, px + z, py) * ramp];
      }
      const f = age / L;
      let fade = Math.max(Math.min(p.fade_in > 0 ? f / p.fade_in : 1, p.fade_out > 0 ? (1 - f) / p.fade_out : 1, 1), 0);
      if (p.flicker > 0) fade *= 1 - p.flicker * (0.5 + 0.25 * Math.sin(TAU * (p.flicker_speed * age + r(9))) + 0.25 * Math.sin(TAU * (p.flicker_speed * 1.618 * age + r(10))));
      const e = p.intensity * fade;
      out.pos.push(x);
      out.diam.push((size + (end - size) * f) * (1 + p.size_var * (2 * r(8) - 1)));
      out.col.push([(c0.r + (c1.r - c0.r) * f) * e, (c0.g + (c1.g - c0.g) * f) * e, (c0.b + (c1.b - c0.b) * f) * e]);
    }
    return out;
  };

  const cover = e0 => {
    const w = 1 - e0, F = x => e0 * (x - x ** 3 + x ** 4 / 2) + w * (x * x / 2 - 3 * x ** 4 / 4 + 2 * x ** 5 / 5);
    return Math.max(e0, 0) ** 2 + 2 * w * (F(1) - F(Math.max(-e0 / Math.max(w, 1e-9), 0)));
  };

  Object.assign(c2v.scene3d, { buildEmitter, emitted, cover });
})();
