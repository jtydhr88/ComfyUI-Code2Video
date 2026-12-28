(() => {
  'use strict';
  const { resolve, springStep, kindDefaults } = c2v.util;

  const hash01 = (seed, i) => {
    let h = Math.imul((seed | 0) ^ 0x9e3779b9, 0x85ebca6b) ^ Math.imul((i | 0) + 0x7f4a7c15, 0xc2b2ae35);
    h ^= h >>> 15; h = Math.imul(h, 0x2c1b3c6d);
    h ^= h >>> 12; h = Math.imul(h, 0x297a2d39);
    h ^= h >>> 15;
    return (h >>> 0) / 4294967296;
  };
  const noise = (seed, x) => {
    const i = Math.floor(x), f = x - i;
    const g0 = hash01(seed, i) * 2 - 1, g1 = hash01(seed, i + 1) * 2 - 1;
    const u = f * f * f * (f * (f * 6 - 15) + 10);
    return 2 * (g0 * f + (g1 * (f - 1) - g0 * f) * u);
  };
  const fractal = (seed, x, octaves) => {
    let sum = 0, amp = 1, norm = 0, fr = 1;
    for (let o = 0; o < octaves; o++) { sum += amp * noise(seed + o * 1013, x * fr); norm += amp; amp *= 0.5; fr *= 2; }
    return sum / norm;
  };
  c2v.util.hash01 = hash01;
  c2v.util.fractal = fractal;

  const frac = x => x - Math.floor(x);
  const WAVES = {
    sine: x => Math.sin(2 * Math.PI * x),
    triangle: x => 4 * Math.abs(frac(x + 0.75) - 0.5) - 1,
    square: x => (frac(x) < 0.5 ? 1 : -1),
    saw: x => 2 * frac(x + 0.5) - 1,
  };
  const params = (name, p, t, scope, raw) => {
    const out = kindDefaults('anim', name);
    for (const k in p) out[k] = raw && raw.includes(k) ? p[k] : resolve(p[k], t, scope);
    return out;
  };

  c2v.registerAnim('oscillator', {
    sample(p0, t, scope) {
      const p = params('oscillator', p0, t, scope);
      const x = t * p.frequency + p.phase;
      let w;
      if (p.wave === 'noise') w = noise(p.seed, x);
      else if (p.wave === 'wiggle') w = fractal(p.seed, x, Math.max(1, Math.round(p.octaves)));
      else w = (WAVES[p.wave] || WAVES.sine)(x);
      return p.offset + p.amplitude * w;
    },
  });

  c2v.registerAnim('spring', {
    sample(p0, t, scope) {
      const p = params('spring', p0, t, scope, ['targets']);
      if (t < p.start) return p.from;
      const k = p.stiffness, c = p.damping;
      let x = p.from, v = p.velocity, target = p.to, t0 = p.start;
      for (const [tt, val] of p.targets || []) {
        if (tt > t) break;
        const at = Math.max(tt, p.start);
        [x, v] = springStep(x, v, target, k, c, 1, at - t0);
        t0 = at;
        target = val;
      }
      return springStep(x, v, target, k, c, 1, t - t0)[0];
    },
  });

  const zip = (a, b, f) => {
    if (Array.isArray(a) || Array.isArray(b)) {
      const n = Math.max(Array.isArray(a) ? a.length : 0, Array.isArray(b) ? b.length : 0);
      return Array.from({ length: n }, (_, i) => zip(Array.isArray(a) ? a[i] : a, Array.isArray(b) ? b[i] : b, f));
    }
    return f(+a, +b);
  };
  const map = (a, f) => (Array.isArray(a) ? a.map(x => map(x, f)) : f(+a));

  c2v.registerAnim('math', {
    sample(p0, t, scope) {
      const p = params('math', p0, t, scope, ['a', 'b']);
      const a = tt => resolve(p.a, tt, scope), b = () => resolve(p.b, t, scope);
      switch (p.op) {
        case 'add': return zip(a(t), b(), (x, y) => x + y);
        case 'subtract': return zip(a(t), b(), (x, y) => x - y);
        case 'multiply': return zip(a(t), b(), (x, y) => x * y);
        case 'remap': return map(a(t), x => p.out_min + (x - p.in_min) / (p.in_max - p.in_min) * (p.out_max - p.out_min));
        case 'clamp': return map(a(t), x => Math.min(p.max, Math.max(p.min, x)));
        case 'delay': return a(t - p.delay);
        case 'loop': return a(t < p.loop_start ? t : p.loop_start + frac((t - p.loop_start) / p.period) * p.period);
        default: throw new Error(`math: unknown op ${p.op}`);
      }
    },
  });
})();
