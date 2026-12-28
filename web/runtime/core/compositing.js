(() => {
  'use strict';
  const { kinds, schema, presets, isObj, hasAnim } = c2v.core;

  const RASTER = ['scale', 'scale_x', 'scale_y', 'rotation', 'rotation_x', 'rotation_y', 'perspective'];
  const scalingPreset = n => { const p = (presets.enter_exit || {})[n]; return !!p && ['enter', 'exit', 'hidden'].some(k => isObj(p[k]) && ('scale' in p[k] || 'rotation' in p[k])); };
  const scaleAnimated = chain => chain.some(e => {
    const p = e.params || {}, k = kinds.chain[e.kind] || {};
    return (e.kind === 'transform' && RASTER.some(f => hasAnim(p[f]))) ||
      (e.kind === 'animate' && typeof p.property === 'string' && RASTER.includes(p.property.replace(/^transform\./, ''))) ||
      ((e.kind === 'enter' || e.kind === 'exit') && scalingPreset(p.preset)) || !!(k.scales && k.scales(p));
  });
  const gradientFill = layer => ((schema.kinds.layer[layer.kind] || {}).params || [])
    .some(p => p.type === 'fill' && isObj((layer.params || {})[p.name]));
  const ownParamsAnimated = (layer, impl) => Object.entries(layer.params || {}).some(([k, v]) => !(impl.raw || []).includes(k) && hasAnim(v));
  const wantsLayer = (layer, chain, impl) => gradientFill(layer) || ownParamsAnimated(layer, impl) ||
    (typeof impl.composite === 'function' ? impl.composite(layer) : !!impl.composite) ||
    chain.some(e => (e.kind === 'transform' && hasAnim(e.params)) || e.kind === 'enter' || e.kind === 'exit' ||
      (kinds.chain[e.kind] || {}).moves || e.kind === 'animate');
  const PLACE = ['x', 'y', 'anchor', 'anchor_x', 'anchor_y'];
  const slidingPreset = n => { const p = (presets.enter_exit || {})[n]; return !!p && ['enter', 'exit', 'hidden'].some(k => isObj(p[k]) && ('dx' in p[k] || 'dy' in p[k])); };
  const placeAnimated = chain => chain.some(e => {
    const p = e.params || {};
    return (e.kind === 'transform' && PLACE.some(f => hasAnim(p[f]))) || !!(kinds.chain[e.kind] || {}).slides ||
      (e.kind === 'animate' && typeof p.property === 'string' && (p.property[0] === '@' || PLACE.includes(p.property.replace(/^transform\./, '')))) ||
      ((e.kind === 'enter' || e.kind === 'exit') && slidingPreset(p.preset));
  });
  const compositing = node => {
    node.still = !placeAnimated(node.chain);
    const up = node.el.parentElement;
    const keep = node.chain.some(e => { const k = kinds.chain[e.kind] || {}; return !!(k.keepsLayer && k.keepsLayer(e.params || {})); });
    if (scaleAnimated(node.chain) || (up && up.closest('[data-c2v-scaled]'))) {
      node.el.dataset.c2vScaled = '';
      if (keep) node.el.style.willChange = 'transform';
    } else if (keep || wantsLayer(node.layer, node.chain, node.impl)) node.el.style.willChange = 'transform';
  };

  Object.assign(c2v.core, { compositing });
})();
