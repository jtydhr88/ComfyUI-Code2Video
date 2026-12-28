(() => {
  'use strict';
  const { kinds, schema, presets, kindDefaults, rand, hash, isObj, resolveParams, layerParams, identityMod, state,
    compositing, util } = c2v.core;

  const num = v => (typeof v === 'number' && isFinite(v) ? v : null);

  const transitionsOf = layer => {
    const trs = (layer.params && layer.params.transitions) || [];
    const n = Math.max((layer.children || []).length - 1, 0);
    const out = [];
    for (let i = 0; i < n; i++) {
      const t = isObj(trs[i]) ? trs[i] : {};
      out.push((t.preset || 'cut') !== 'cut' ? Math.max(num(t.duration) || 0, 0) : 0);
    }
    return out;
  };
  const sequenceStarts = layer => {
    const kids = layer.children || [], ov = transitionsOf(layer), out = [];
    let t = 0;
    kids.forEach((c, i) => { out.push(t); t += (intrinsic(c) || 0) - (ov[i] || 0); });
    return out;
  };
  const intrinsic = layer => {
    const d = num(layer.duration);
    if (d != null) return Math.max(d, 0);
    const p = layer.params || {}, kids = layer.children || [];
    if (layer.kind === 'precomp' && isObj(p.composition)) return num((p.composition.canvas || {}).duration);
    if (layer.kind === 'sequence' && kids.length) { const s = sequenceStarts(layer); return s[s.length - 1] + (intrinsic(kids[kids.length - 1]) || 0); }
    if (layer.kind === 'group' && kids.length) {
      const ends = kids.map(c => { const di = intrinsic(c); return di == null ? null : (num(c.start) || 0) + di; });
      return ends.every(e => e != null) ? Math.max(...ends) : null;
    }
    return null;
  };

  const checkLayer = (layer, path) => {
    if (!isObj(layer)) throw new Error(`layer ${path} is not an object`);
    const impl = kinds.layer[layer.kind];
    const decl = schema.kinds.layer[layer.kind];
    if (!impl) throw new Error(`unknown layer kind: ${layer.kind}`);
    if (decl) {
      const names = new Set(decl.params.map(p => p.name));
      for (const k in layer.params || {}) if (!names.has(k)) state.warnings.push(`${path}: unknown param ${k} for ${layer.kind}`);
    }
    for (const e of layer.chain || []) {
      if (!kinds.chain[e.kind]) throw new Error(`unknown chain kind: ${e.kind}`);
    }
    return impl;
  };

  const contentEnd = (node, s, e) => {
    const fps = state.fps, ctx = { duration: e - s, fps };
    const remaps = node.chain.filter(c => kinds.chain[c.kind].remap);
    const params = (c, t) => resolveParams(c.params, kindDefaults('chain', c.kind), t, node.scope, kinds.chain[c.kind].raw);
    const at = t => remaps.reduce((ct, c) => kinds.chain[c.kind].remap(params(c, t), ct, ctx), t);
    let end = e - s, steady = true;
    for (const p of remaps.map(c => params(c, 0))) {
      if (p.curve == null && p.speed > 0) end = end * p.speed + (p.reverse ? Math.max(p.offset, 0) : p.offset);
      else steady = false;
    }
    if (!steady) {
      const times = [];
      for (let f = Math.round(s * fps); f < Math.round(e * fps); f++) times.push(f / fps - s);
      if (times.some(t => at(t) > end + 1e-6)) end = [...times, e - s].reduce((m, t) => Math.max(m, at(t) + e - s - t), 0);
    }
    return s + Math.max(end, 0);
  };

  const buildLayers = (layers, parentEl, scope, pStart, pEnd, prefix, seq, at = 0) => {
    if (!scope.root) scope.root = parentEl;
    const starts = seq ? sequenceStarts(seq) : null;
    const seams = seq ? ((seq.params && seq.params.transitions) || []) : null;
    return (layers || []).map((layer, i) => {
      const path = prefix + (at + i);
      const impl = checkLayer(layer, path);
      const s = pStart + (starts ? starts[i] : num(layer.start) || 0);
      const d = intrinsic(layer);
      const e = Math.max(s, d != null ? Math.min(pEnd, s + d) : pEnd);
      const el = document.createElement('div');
      el.className = 'c2v-layer';
      el.dataset.path = path;
      el.dataset.kind = layer.kind;
      parentEl.appendChild(el);
      const extra = [];
      if (seams) {
        const tin = i > 0 && isObj(seams[i - 1]) ? seams[i - 1] : null, tout = isObj(seams[i]) && i < layers.length - 1 ? seams[i] : null;
        const tr = n => presets.transitions[n] || (() => { throw new Error(`unknown transition: ${n}`); })();
        if (tin && tr(tin.preset).in) extra.push({ v: 1, kind: 'enter', params: { preset: tr(tin.preset).in, duration: tin.duration || 0, easing: tin.easing || 'auto' } });
        if (tout && tr(tout.preset).out) extra.push({ v: 1, kind: 'exit', params: { preset: tr(tout.preset).out, duration: tout.duration || 0, easing: tout.easing || 'auto' } });
      }
      const chain = [...(layer.chain || []), ...extra];
      const remapped = chain.some(c => kinds.chain[c.kind] && kinds.chain[c.kind].remap);
      const own = remapped ? intrinsic(Object.assign({}, layer, { duration: null })) : null;
      const node = {
        layer, impl, el, path, key: hash(path), scope, start: s, end: e, pStart, remapped,
        contentEnd: remapped ? (own != null ? s + own : Infinity) : e,
        startF: Math.round(s * state.fps), endF: Math.round(e * state.fps), children: [],
        chain, defaults: kindDefaults('layer', layer.kind),
        paints: ((schema.kinds.layer[layer.kind] || {}).params || []).filter(p => p.type === 'color' || p.type === 'fill').map(p => p.name),
      };
      if (layer.id != null && scope.ids && !(layer.id in scope.ids)) scope.ids[layer.id] = node;
      compositing(node);
      const p0 = layerParams(node, 0);
      if (impl.create) impl.create(el, p0, makeCtx(node, 0, 0, p0));
      if (layer.children && layer.kind !== 'precomp') {
        if (remapped && own == null && layer.children.length) node.contentEnd = contentEnd(node, s, e);
        node.children = buildLayers(layer.children, node.childEl || el, node.childScope || scope, s, node.contentEnd, path + '/', layer.kind === 'sequence' ? layer : null);
      }
      for (const c of node.chain) { const k = kinds.chain[c.kind]; if (k.setup) k.setup(node, c, makeCtx(node, 0, 0, p0)); }
      return node;
    });
  };

  const media = src => {
    const m = state.options.media || {};
    if (src in m) return m[src];
    if (/^(https?:|blob:|data:|\/|\.\/)/.test(src)) return src;
    throw new Error(`no URL for media ${src}; pass it in options.media`);
  };

  const makeCtx = (node, frame, t, params, mod, time) => ({
    W: node.scope.W, H: node.scope.H, fps: state.fps, frame, time: time ?? frame / state.fps, t,
    duration: node.end - node.start, node, scope: node.scope, mod: mod || identityMod(), params,
    media, videoFrames: src => { const vf = state.options.videoFrames || {}; return vf[node.path] || vf[node.path.replace(/~[a-z]\d+\.0/g, '')] || vf[src] || null; },
    random: rand, util,
    buildLayers, contentEnd, makeScope,
  });

  const makeScope = (W, H, values) => ({ W, H, values, fps: state.fps, ids: {}, root: null });

  const refIdsOf = (v, out) => {
    if (Array.isArray(v)) v.forEach(x => refIdsOf(x, out));
    else if (isObj(v)) {
      if (v.kind === 'ref' && 'v' in v && v.params && typeof v.params.layer === 'string') out.add(v.params.layer);
      for (const k in v) if (k !== 'composition' && k !== 'source') refIdsOf(v[k], out);
    }
    return out;
  };
  const planRefs = roots => {
    const all = [];
    const walk = (nodes, parent) => nodes.forEach(n => {
      n.parent = parent;
      n.refIds = refIdsOf([n.layer.params, n.chain.map(e => e.params)], new Set());
      for (const id of n.impl.refs ? n.impl.refs(n.layer) : []) n.refIds.add(id);
      n.refDep = n.refIds.size > 0 || !!(parent && parent.refDep);
      all.push(n);
      walk(n.children, n);
      walk(n.copies || [], parent);
    });
    walk(roots, null);
    const owner = n => { for (let m = n; m; m = m.parent) if (m.refIds.size) return m; return null; };
    const order = [], mark = new Map();
    const visit = n => {
      if (mark.get(n) === 2) return;
      if (mark.get(n) === 1) throw new Error(`layer refs form a cycle at layers[${n.path}]`);
      mark.set(n, 1);
      for (const id of n.refIds) {
        const t = n.scope.ids[id];
        if (!t) throw new Error(`layers[${n.path}]: ref to unknown layer id ${id}`);
        const o = owner(t);
        if (o === n) throw new Error(`layers[${n.path}]: a layer cannot ref itself or a layer inside it (${id})`);
        if (o) visit(o);
      }
      mark.set(n, 2);
      order.push(n);
    };
    all.filter(n => n.refIds.size).forEach(visit);
    return order;
  };

  Object.assign(c2v.core, { buildLayers, makeCtx, makeScope, planRefs });
})();
