(() => {
  'use strict';
  const { unpainted, clamp01, kinds, schema, kindDefaults, reseed, isObj, resolveParams, layerParams, identityMod,
    state, stage, makeCtx, snaps, getSeed, setSeed } = c2v.core;

  const TR_FIELDS = () => kindDefaults('chain', 'transform');
  const applyStyle = (node, st, ctx) => {
    const { tr, mod } = st;
    const { W, H } = ctx;
    const s = node.el.style;
    const [ax, ay] = tr.anchor;
    const [sx, sy] = Array.isArray(tr.scale) ? tr.scale : [tr.scale, tr.scale];
    const promoted = s.willChange === 'transform';
    let lx = (tr.x + mod.dx) * W, ly = (tr.y + mod.dy) * H;
    if (promoted && (ax || ay)) { const box = node.content || node.el; lx -= ax * box.offsetWidth; ly -= ay * box.offsetHeight; }
    if (promoted && snaps(node)) { lx = Math.round(lx); ly = Math.round(ly); }
    s.left = lx + 'px';
    s.top = ly + 'px';
    s.transformOrigin = `${ax * 100}% ${ay * 100}%`;
    let tf = promoted ? 'translate(0px, 0px)' : `translate(${-ax * 100}%, ${-ay * 100}%)`;
    if (tr.perspective > 0) tf += ` perspective(${tr.perspective * W}px)`;
    if (tr.rotation_x) tf += ` rotateX(${tr.rotation_x}deg)`;
    if (tr.rotation_y) tf += ` rotateY(${tr.rotation_y}deg)`;
    s.transform = `${tf} rotate(${tr.rotation + mod.rotation}deg) scale(${sx * mod.scale}, ${sy * mod.scale})`;
    s.opacity = clamp01(tr.opacity * mod.opacity);
    const filters = [];
    if (mod.blur > 0) filters.push(`blur(${mod.blur * H}px)`);
    filters.push(...st.filters);
    s.filter = filters.join(' ');
    const clip = [mod.clip_top, mod.clip_right, mod.clip_bottom, mod.clip_left];
    s.clipPath = clip.some(v => v > 0) ? `inset(${clip.map(v => v * 100 + '%').join(' ')})` : '';
    s.mixBlendMode = schema.blend_css[tr.blend] || 'normal';
  };

  const resolveChain = (node, chain, t) => chain.map(e => { const k = kinds.chain[e.kind]; return { entry: e, params: resolveParams(e.params, k.sparse ? {} : kindDefaults('chain', e.kind), t, node.scope, k.raw) }; });
  const contentTime = (node, vf, resolved) => {
    const time = vf / state.fps, t = time - node.start;
    if (!node.remapped) return t;
    const c0 = makeCtx(node, Math.floor(vf + 1e-6), t, null, null, time);
    let ct = t;
    for (const r of resolved) { const k = kinds.chain[r.entry.kind]; if (k.remap) ct = k.remap(r.params, ct, c0); }
    ct = Math.max(ct, 0);
    return isFinite(node.contentEnd) ? Math.min(ct, Math.max(node.contentEnd - node.start - 0.5 / state.fps, 0)) : ct;
  };

  const shotAt = (node, vf) => {
    state.current = node;
    const names = node.impl.steady || [], held = {};
    const resolved = resolveChain(node, node.chain.filter(e => kinds.chain[e.kind].remap || e.kind === 'animate'), vf / state.fps - node.start);
    const ct = contentTime(node, vf, resolved);
    if (names.length) {
      const params = layerParams(node, ct);
      for (const n of names) {
        held[n] = params[n];
        for (const r of resolved) if (r.params.property === 'params.' + n) held[n] = r.params.value;
      }
    }
    return { held, childVf: (node.start + ct) * state.fps };
  };

  const updateNode = (node, vf, promises, parentSt, held) => {
    const frame = Math.floor(vf + 1e-6), time = vf / state.fps, t = time - node.start;
    reseed(frame, node.key);
    state.current = node;
    const resolved = resolveChain(node, node.chain, t), ct = contentTime(node, vf, resolved);
    const params = layerParams(node, ct);
    const st = { tr: Object.assign(TR_FIELDS(), node.impl.transform || {}), mod: identityMod(), params, filters: [], byId: {}, entries: [], childHooks: [] };
    for (const r of resolved) { st.entries.push(r); if (r.entry.id) st.byId[r.entry.id] = r; }
    const ctx = makeCtx(node, frame, t, params, st.mod, time);
    ctx.state = st;
    ctx.parentState = parentSt;
    for (const r of resolved) { const k = kinds.chain[r.entry.kind]; if (k.pre) r.done = k.pre(st, r.params, ctx, r); }
    for (const r of resolved) if (!r.done) kinds.chain[r.entry.kind].apply(st, r.params, ctx, r);
    for (const r of resolved) { const k = kinds.chain[r.entry.kind]; if (k.late && !r.done) k.late(st, r.params, ctx, r); }
    if (parentSt) for (const h of parentSt.childHooks) h(st, ctx, node);
    Object.assign(st.params, held);
    ctx.t = ct;
    for (const k of node.paints) st.params[k] = unpainted(st.params[k]);
    const res = node.impl.update ? node.impl.update(node.content || node.el, st.params, ctx) : null;
    if (res && typeof res.then === 'function') promises.push(res);
    for (const r of resolved) { const k = kinds.chain[r.entry.kind]; if (k.post && !r.done) k.post(st, r.params, ctx, r); }
    applyStyle(node, st, ctx);
    st.childVf = (node.start + ct) * state.fps;
    node.st = st;
    node.lastVf = vf;
    node.lastParentSt = parentSt;
    node.lastEpoch = state.epoch;
    if (!node.refDep || state.refPhase) node.finalEpoch = state.epoch;
    return st;
  };

  const hideCopies = n => { for (const c of n.copies || []) c.el.style.display = 'none'; };
  const seekNode = (n, vf, promises, parentSt, sub) => {
    const shot = sub == null ? {} : shotAt(n, vf);
    const st = updateNode(n, sub ?? vf, promises, parentSt, shot.held);
    n.ownVf = vf;
    if (n.children.length && n.remapped) seekNodes(n.children, shot.childVf ?? st.childVf, promises, false, st, sub == null ? null : st.childVf);
    else if (n.children.length) seekNodes(n.children, vf, promises, false, st, sub);
    if (n.impl.afterChildren) n.impl.afterChildren(n, st);
  };
  const seekNodes = (nodes, vf, promises, top, parentSt, sub = null) => {
    nodes.forEach((n, i) => {
      const own = sub != null && (n.blur || !state.options.layered) ? sub : null;
      const shot = n.parent && n.parent.layer.kind === 'sequence', now = own == null || shot ? vf : own;
      const on = now >= n.startF - 1e-6 && now < n.endF - 1e-6 && (!top || state.solo == null || state.solo === i);
      n.el.style.display = on ? '' : 'none';
      if (!on) { hideCopies(n); return; }
      seekNode(n, vf, promises, parentSt, own != null && shot ? Math.min(Math.max(own, n.startF), n.endF - 2e-6) : own);
      if (n.copies) seekNodes(n.copies, vf, promises, false, parentSt, sub);
    });
  };

  const blurOn = n => n.chain.some(e => e.kind === 'transform' && isObj(e.params) && e.params.motion_blur === true);
  const markBlur = (nodes, up) => {
    let any = false;
    for (const n of nodes) {
      const own = up || blurOn(n);
      n.blur = markBlur(n.children, own) || own;
      markBlur(n.copies || [], up);
      any = any || n.blur;
    }
    return any;
  };

  const refPass = promises => {
    state.refPhase = true;
    try {
      for (const n of state.refOrder) {
        if (n.finalEpoch === state.epoch || n.lastEpoch !== state.epoch) continue;
        const saved = getSeed();
        seekNode(n, n.ownVf, promises, n.lastParentSt, n.lastVf === n.ownVf ? null : n.lastVf);
        const p = n.parent;
        if (p && p.impl.afterChildren && p.st) p.impl.afterChildren(p, p.st);
        setSeed(saved);
      }
    } finally { state.refPhase = false; }
  };

  const afterSeek = [];
  const freshRaster = () => {
    const st = stage();
    st.style.display = 'none';
    st.offsetHeight;
    st.style.display = '';
  };
  const seek = async (frame, subframe, sub) => {
    frame = Math.max(0, subframe ? Number(frame) || 0 : Math.floor(frame));
    state.frame = frame;
    state.epoch = (state.epoch || 0) + 1;
    const promises = [];
    seekNodes(state.roots, frame, promises, true, null, sub == null ? null : Math.max(0, Number(sub) || 0));
    if (state.refOrder && state.refOrder.length) refPass(promises);
    if (promises.length) await Promise.all(promises);
    for (const f of afterSeek) await f(frame);
    freshRaster();
    return frame;
  };

  Object.assign(c2v.core, { markBlur, afterSeek, seek });
})();
