(() => {
  'use strict';
  const { EASE, unpainted, kinds, registerLayer, registerChain, registerAnim, schema, presets, isObj, resolve,
    layerParams, state, stage, buildLayers, makeCtx, makeScope, planRefs, markBlur, afterSeek, seek, util } = c2v.core;

  const VERSION = 1;
  const BASE = new URL('.', document.currentScript ? document.currentScript.src : location.href).href;

  const paramDefaults = comp => {
    const out = {};
    for (const [k, d] of Object.entries(comp.params || {})) if (isObj(d)) out[k] = d.default;
    return out;
  };

  const load = async (comp, opts = {}) => {
    await ready;
    if (!isObj(comp) || comp.kind !== 'composition') throw new Error('not a composition');
    if (comp.v !== VERSION) throw new Error(`unsupported composition version ${comp.v}`);
    if (window.c2v.fonts) await window.c2v.fonts.preload(comp, opts.media);
    const c = comp.canvas;
    state.comp = comp;
    state.options = opts;
    state.warnings = [];
    state.W = c.width; state.H = c.height; state.fps = c.fps;
    state.duration = c.duration;
    state.frames = Math.round(c.duration * c.fps);
    state.solo = null;
    const st = stage();
    st.innerHTML = '';
    st.style.width = c.width + 'px';
    st.style.height = c.height + 'px';
    const scope = makeScope(c.width, c.height, Object.assign(paramDefaults(comp), opts.values || {}));
    const bg = resolve(c.background, 0, scope);
    document.documentElement.style.background = opts.transparent ? '' : '#000';
    st.style.background = opts.transparent ? 'transparent' : unpainted(bg) || '#000';
    state.roots = buildLayers(comp.layers, st, scope, 0, c.duration, '', null);
    state.refOrder = planRefs(state.roots);
    markBlur(state.roots, false);
    const loads = [];
    const walk = nodes => nodes.forEach(n => {
      if (n.impl.load) {
        const p = layerParams(n, 0);
        loads.push(n.impl.load(n.content || n.el, p, makeCtx(n, 0, 0, p)));
      }
      for (const e of n.chain) { const k = kinds.chain[e.kind]; if (k.load) k.load(n, e, makeCtx(n, 0, 0, null)); }
      walk(n.children);
      walk(n.copies || []);
    });
    walk(state.roots);
    await Promise.all(loads);
    state.frame = -1;
    if (document.fonts) await document.fonts.ready;
    return { frames: state.frames, width: state.W, height: state.H, fps: state.fps, duration: state.duration,
      layers: state.roots.length, warnings: state.warnings.slice() };
  };

  const allOf = nodes => nodes.flatMap(n => [n, ...allOf(n.children)]);
  const read = asked => {
    state.current = null;
    return asked.map(([path, value, t]) => resolve(value, t, (path ? allOf(state.roots).find(n => n.path === path).children : state.roots)[0].scope));
  };

  const loadScript = src => new Promise((res, rej) => {
    const s = document.createElement('script');
    s.src = src;
    s.onload = res;
    s.onerror = () => rej(new Error(`failed to load ${src}`));
    document.head.appendChild(s);
  });

  const waits = [];
  const ready = (async () => {
    const [sc, pr] = await Promise.all(['schema.json', 'presets.json'].map(f => fetch(BASE + f).then(r => {
      if (!r.ok) throw new Error(`${f}: HTTP ${r.status}`);
      return r.json();
    })));
    Object.assign(schema, sc);
    Object.assign(presets, pr);
    for (const s of sc.scripts) await loadScript(BASE + s);
    await Promise.all(waits);
    const missing = (sc.easings || []).filter(e => !EASE[e]);
    if (missing.length) throw new Error(`easings without implementation: ${missing.join(', ')}`);
  })();

  window.c2v = {
    version: VERSION, ready, load, seek, read, util,
    registerLayer, registerChain, registerAnim,
    waitFor(p) { waits.push(p); },
    afterSeek(fn) { afterSeek.push(fn); },
    solo(i) { state.solo = i; },
    get state() { return { frame: state.frame, frames: state.frames, width: state.W, height: state.H, fps: state.fps, duration: state.duration }; },
  };

  ready.catch(e => console.error('code2video runtime failed to start:', e));
})();
