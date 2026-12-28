(() => {
  'use strict';
  const kinds = { layer: {}, chain: {}, anim: {} };
  const registerLayer = (name, impl) => { kinds.layer[name] = impl; };
  const registerChain = (name, impl) => { kinds.chain[name] = impl; };
  const registerAnim = (name, impl) => { kinds.anim[name] = impl; };
  const schema = { kinds: { layer: {}, chain: {}, anim: {} }, blend_css: {}, blend_glsl: {}, hash_glsl: '' };
  const presets = { enter_exit: {}, transitions: {}, defaults: {} };
  const kindDefaults = (family, name) => {
    const k = schema.kinds[family] && schema.kinds[family][name];
    const out = {};
    if (k) for (const p of k.params) if (p.default != null) out[p.name] = p.default;
    return out;
  };

  const state = { comp: null, roots: [], W: 0, H: 0, fps: 30, frames: 0, duration: 0, solo: null, frame: -1, options: {}, warnings: [] };
  const stage = () => document.getElementById('stage');

  Object.assign(c2v.core, { kinds, registerLayer, registerChain, registerAnim, schema, presets, kindDefaults, state,
    stage });
})();
