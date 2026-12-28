(() => {
  'use strict';
  window.c2v = { core: {} };

  const bezier = (x1, y1, x2, y2) => {
    const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    const fx = t => ((ax * t + bx) * t + cx) * t;
    const dx = t => (3 * ax * t + 2 * bx) * t + cx;
    return x => {
      let t = x;
      for (let i = 0; i < 8; i++) {
        const e = fx(t) - x, d = dx(t);
        if (Math.abs(e) < 1e-7 || Math.abs(d) < 1e-7) break;
        t -= e / d;
      }
      if (Math.abs(fx(t) - x) > 1e-5) {
        let lo = 0, hi = 1;
        for (let i = 0; i < 40; i++) { t = (lo + hi) / 2; if (fx(t) < x) lo = t; else hi = t; }
      }
      t = Math.min(1, Math.max(0, t));
      return ((ay * t + by) * t + cy) * t;
    };
  };
  const bounceOut = t => {
    const n = 7.5625, d = 2.75;
    if (t < 1 / d) return n * t * t;
    if (t < 2 / d) return n * (t -= 1.5 / d) * t + 0.75;
    if (t < 2.5 / d) return n * (t -= 2.25 / d) * t + 0.9375;
    return n * (t -= 2.625 / d) * t + 0.984375;
  };
  const EASE = {
    linear: t => t, hold: () => 0, step: () => 0,
    ease: bezier(0.25, 0.1, 0.25, 1), easeIn: bezier(0.42, 0, 1, 1), easeOut: bezier(0, 0, 0.58, 1),
    easeInOut: bezier(0.42, 0, 0.58, 1),
  };
  const PENNER = {
    Sine: t => 1 - Math.cos(t * Math.PI / 2), Quad: t => t * t, Cubic: t => t ** 3, Quart: t => t ** 4,
    Quint: t => t ** 5, Expo: t => (t === 0 ? 0 : 2 ** (10 * t - 10)), Circ: t => 1 - Math.sqrt(1 - t * t),
    Back: t => 2.70158 * t ** 3 - 1.70158 * t * t,
    Elastic: t => (t === 0 || t === 1 ? t : -(2 ** (10 * t - 10)) * Math.sin((t * 10 - 10.75) * (2 * Math.PI / 3))),
    Bounce: t => 1 - bounceOut(1 - t),
  };
  for (const [n, f] of Object.entries(PENNER)) {
    EASE['easeIn' + n] = f;
    EASE['easeOut' + n] = t => 1 - f(1 - t);
    EASE['easeInOut' + n] = t => (t < 0.5 ? f(2 * t) / 2 : 1 - f(2 - 2 * t) / 2);
  }
  const springStep = (x0, v0, target, k, c, m, dt) => {
    const y0 = x0 - target;
    if (dt <= 0) return [x0, v0];
    if (k <= 0) {
      if (c <= 0) return [x0 + v0 * dt, v0];
      const e = Math.exp(-c / m * dt);
      return [x0 + v0 * m / c * (1 - e), v0 * e];
    }
    const w0 = Math.sqrt(k / m), z = c / (2 * Math.sqrt(k * m));
    if (Math.abs(z - 1) < 1e-6) {
      const e = Math.exp(-w0 * dt), b = v0 + w0 * y0;
      return [target + e * (y0 + b * dt), e * (v0 - w0 * b * dt)];
    }
    if (z < 1) {
      const a = z * w0, wd = w0 * Math.sqrt(1 - z * z), e = Math.exp(-a * dt), cs = Math.cos(wd * dt), sn = Math.sin(wd * dt);
      return [target + e * (y0 * cs + (v0 + a * y0) / wd * sn), e * (v0 * cs - (a * v0 + w0 * w0 * y0) / wd * sn)];
    }
    const r = w0 * Math.sqrt(z * z - 1), r1 = -w0 * z + r, r2 = -w0 * z - r;
    const c2 = (v0 - r1 * y0) / (r2 - r1), c1 = y0 - c2, e1 = Math.exp(r1 * dt), e2 = Math.exp(r2 * dt);
    return [target + c1 * e1 + c2 * e2, r1 * c1 * e1 + r2 * c2 * e2];
  };
  const springSettle = (k, c, m) => {
    const dt = 1 / 240;
    let last = 0;
    for (let t = dt; t < 30; t += dt) {
      const [x, v] = springStep(0, 0, 1, k, c, m, t);
      if (Math.abs(1 - x) > 1e-3 || Math.abs(v) > 1e-2) last = t;
      else if (t - last > 0.5) break;
    }
    return Math.max(last + dt, dt);
  };
  const FORM_STEPS = /^steps\(\s*(\d+)\s*(?:,\s*(start|end)\s*)?\)$/;
  const FORM_SPRING = /^spring\(([^)]*)\)$/;
  const parametric = e => {
    let m = e.match(FORM_STEPS);
    if (m) {
      const n = Math.max(1, +m[1]), start = m[2] === 'start';
      return x => (x >= 1 ? 1 : Math.min(1, (start ? Math.ceil(x * n) : Math.floor(x * n)) / n));
    }
    if ((m = e.match(FORM_SPRING))) {
      const [k, c, mass = 1] = m[1].split(',').map(Number);
      const T = springSettle(k, c, mass);
      return x => (x >= 1 ? 1 : x <= 0 ? 0 : springStep(0, 0, 1, k, c, mass, x * T)[0]);
    }
    return null;
  };
  const lutFn = a => x => {
    const n = a.length - 1, p = Math.min(Math.max(x, 0), 1) * n, i = Math.min(Math.floor(p), n - 1);
    return a[i] + (a[i + 1] - a[i]) * (p - i);
  };
  const easeCache = new Map();
  const easingFn = e => {
    if (e == null) return EASE.linear;
    if (typeof e === 'string' && EASE[e]) return EASE[e];
    const key = JSON.stringify(e);
    let f = easeCache.get(key);
    if (!f) {
      f = typeof e === 'string' ? parametric(e) || EASE.linear : Array.isArray(e) ? bezier(...e) : e.lut ? lutFn(e.lut) : EASE.linear;
      easeCache.set(key, f);
    }
    return f;
  };

  Object.assign(c2v.core, { EASE, springStep, easingFn });
})();
