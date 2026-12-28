(() => {
  'use strict';
  const { easingFn, lerp, resolve } = c2v.util;

  c2v.registerAnim('keyframes', {
    sample(p, t, scope) {
      const keys = p.keys || [];
      if (!keys.length) return undefined;
      const val = k => resolve(k.value, t, scope);
      if (t <= keys[0].t) return val(keys[0]);
      for (let i = 0; i < keys.length - 1; i++) {
        const a = keys[i], b = keys[i + 1];
        if (t < b.t) {
          const span = b.t - a.t;
          return lerp(val(a), val(b), easingFn(a.easing)(span > 0 ? (t - a.t) / span : 1));
        }
      }
      return val(keys[keys.length - 1]);
    },
  });
})();
