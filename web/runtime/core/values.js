(() => {
  'use strict';
  const { springStep, easingFn, isNone, unpainted, parseColor, cssColor, lerpers, lerp, clamp01, fillCss, kinds,
    schema, presets, kindDefaults, state } = c2v.core;

  let seed = 1;
  const rand = () => {
    seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  Math.random = rand;
  const hash = s => { let h = 2166136261; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return h | 0; };
  const reseed = (frame, key) => { seed = (Math.imul(frame + 1, 0x9E3779B1) ^ key) | 0; };

  const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
  const isParamRef = v => isObj(v) && typeof v.$param === 'string' && Object.keys(v).length === 1;
  const isAnim = v => isObj(v) && 'v' in v && typeof v.kind === 'string' && !!kinds.anim[v.kind];
  const ONE_PARAM = /^\s*\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}\s*$/;
  const TEMPLATE = /\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}/g;
  const resolve = (v, t, scope) => {
    if (typeof v === 'string') {
      if (!v.includes('{{')) return v;
      const m = v.match(ONE_PARAM);
      if (m && m[1] in scope.values) return scope.values[m[1]];
      return v.replace(TEMPLATE, (s, n) => (n in scope.values ? String(scope.values[n]) : s));
    }
    if (v == null || typeof v !== 'object') return v;
    if (Array.isArray(v)) return v.map(x => resolve(x, t, scope));
    if (isParamRef(v)) {
      if (!(v.$param in scope.values)) throw new Error(`param not declared: ${v.$param}`);
      return scope.values[v.$param];
    }
    if (isAnim(v)) return kinds.anim[v.kind].sample(v.params || {}, t, scope);
    const o = {};
    for (const k in v) o[k] = resolve(v[k], t, scope);
    return o;
  };
  const hasAnim = v => isAnim(v) || (v && typeof v === 'object' && Object.values(v).some(hasAnim));
  const resolveParams = (params, defaults, t, scope, raw) => {
    const out = Object.assign({}, defaults);
    for (const k in params || {}) out[k] = raw && raw.includes(k) ? params[k] : resolve(params[k], t, scope);
    return out;
  };
  const layerParams = (n, t) => {
    const p = resolveParams(n.layer.params, n.defaults, t, n.scope, n.impl.raw);
    if (p.font) p.font = c2v.fonts.css(p.font);
    return p;
  };
  const setPath = (obj, path, value) => {
    const parts = path.split('.');
    let o = obj;
    for (let i = 0; i < parts.length - 1; i++) {
      const k = parts[i];
      if (o[k] == null || typeof o[k] !== 'object') o[k] = /^\d+$/.test(parts[i + 1]) ? [] : {};
      else o[k] = Array.isArray(o[k]) ? o[k].slice() : Object.assign({}, o[k]);
      o = o[k];
    }
    o[parts[parts.length - 1]] = value;
  };
  const TR_AXES = { scale_x: ['scale', 0], scale_y: ['scale', 1], anchor_x: ['anchor', 0], anchor_y: ['anchor', 1] };
  const setTr = (tr, field, value) => {
    const f = field.replace(/^transform\./, ''), ax = TR_AXES[f];
    if (!ax) { tr[f] = value; return; }
    const v = tr[ax[0]], a = Array.isArray(v) ? v.slice() : [v, v];
    a[ax[1]] = value;
    tr[ax[0]] = a;
  };

  const IDENTITY = { opacity: 1, scale: 1, dx: 0, dy: 0, rotation: 0, blur: 0, reveal: 1, clip_top: 0, clip_right: 0, clip_bottom: 0, clip_left: 0 };
  const identityMod = () => Object.assign({}, IDENTITY);
  const combine = (mod, ch, v) => {
    if (ch === 'opacity' || ch === 'scale') mod[ch] *= v;
    else if (ch === 'reveal') mod[ch] = Math.min(mod[ch], v);
    else if (ch.startsWith('clip')) mod[ch] = Math.max(mod[ch], v);
    else mod[ch] += v;
  };
  const applyPreset = (mod, name, phase, p, easing) => {
    const pr = presets.enter_exit[name];
    if (!pr) throw new Error(`unknown enter/exit preset: ${name}`);
    const hidden = pr[phase] || pr.hidden || {};
    const own = typeof pr.easing === 'string' ? pr.easing : pr.easing && pr.easing[phase];
    const ez = easing && easing !== 'auto' ? easing : own || presets.defaults[phase + '_easing'];
    for (const ch in hidden) {
      const spec = isObj(hidden[ch]) ? hidden[ch] : { value: hidden[ch] };
      let q = p;
      if (spec.span) {
        const [a, b] = phase === 'exit' ? [1 - spec.span[1], 1 - spec.span[0]] : spec.span;
        q = clamp01((p - a) / Math.max(b - a, 1e-9));
      }
      const k = easingFn(spec.easing || ez)(q);
      const v = phase === 'enter' ? spec.value + (IDENTITY[ch] - spec.value) * k : IDENTITY[ch] + (spec.value - IDENTITY[ch]) * k;
      combine(mod, ch, v);
    }
  };

  const snaps = node => { const e = node.still && node.el.closest('canvas, [data-c2v-part]'); return !!e && e.tagName !== 'CANVAS'; };

  const util = { easingFn, springStep, lerp, parseColor, isNone, unpainted, cssColor, fillCss, resolve, resolveParams, snaps, setPath, setTr, applyPreset, clamp01, isAnim, hasAnim, hash, kindDefaults, get presets() { return presets; }, get blendGlsl() { return schema.blend_glsl; }, get hashGlsl() { return schema.hash_glsl; },
    get epoch() { return state.epoch; }, get current() { return state.current; }, registerLerp(fn) { lerpers.push(fn); } };

  const getSeed = () => seed;
  const setSeed = s => { seed = s; };

  Object.assign(c2v.core, { rand, hash, reseed, isObj, resolve, hasAnim, resolveParams, layerParams, identityMod,
    snaps, util, getSeed, setSeed });
})();
