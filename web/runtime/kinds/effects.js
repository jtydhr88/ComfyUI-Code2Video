(() => {
  'use strict';
  const U = c2v.util;
  const { source, splitPasses, GL, register, context2d, makeCanvas, drawable, sizeCanvas, defOf, valuesOf, padOf,
    cssOf, MASK_GLSL, MASK_PARAMS, maskCanvas, plan, begin, layerHost, matteHost, matteIndex,
    buildMatte } = c2v.effects;

  const setup = (node, entry, ctx) => {
    const pl = plan(node);
    if (pl.glAdjust && entry.kind === 'mask' && (entry.params || {}).mode === 'layer') {
      const mw = drawable();
      mw.style.width = ctx.W + 'px';
      mw.style.height = ctx.H + 'px';
      node.children.push(...buildMatte(node, entry, ctx, mw));
      (node.adjMattes || (node.adjMattes = new Map())).set(entry, mw);
      return;
    }
    if (pl.where.get(entry) === 'matte') { matteHost(node, entry, ctx); return; }
    if (pl.host && !node.fxHost) node.fxHost = layerHost(node);
  };

  c2v.registerChain('effect', {
    setup,
    keepsLayer: p => { try { return !!(defOf(p) || {}).svg; } catch (e) { return false; } },
    apply(st, p, ctx, r) {
      const node = ctx.node, def = defOf(p), where = plan(node).where.get(r.entry);
      begin(node);
      node.fxTime = { time: ctx.time, frame: ctx.frame };
      if (where === 'post') { st.filters.push(cssOf(def, p, ctx.H, r.entry)); return; }
      if (where === 'adjust-css') { node.fxCss.push(cssOf(def, p, ctx.H, r.entry)); return; }
      if (where === 'pre') { const c = new String(cssOf(def, p, ctx.H, r.entry)); c.pad = padOf(def, p, ctx.H); node.fxPre.push(c); return; }
      if (def.inline == null && !def.file) throw new Error(`effect ${p.name} has no WebGL version`);
      let held = null;
      if (p.hold > 0) {
        const lf = Math.round(ctx.t * ctx.fps), back = lf - Math.floor(lf / p.hold) * p.hold, f = ctx.frame - back;
        held = { time: f / ctx.fps, frame: f };
        const raw = r.entry.params || {};
        const again = U.resolveParams(Object.fromEntries(Object.entries(raw).filter(([, v]) => U.hasAnim(v))), {}, ctx.t - back / ctx.fps, ctx.scope);
        p = Object.assign({}, p, again);
      }
      const step = { time: held, key: p.name === 'custom' ? 'custom:' + U.hash(def.inline) : p.name, params: def.params,
        values: valuesOf(def, p, ctx.H), pad: padOf(def, p, ctx.H) };
      const text = def.inline != null ? Promise.resolve(def.inline) : source(def.file);
      const pics = Object.entries(def.params || {}).filter(([, d]) => d.type === 'image').map(([n, d]) => {
        const url = p[n] ?? d.default;
        if (!url) throw new Error(`effect ${p.name}: image param ${n} has no picture`);
        const cache = node.fxImages || (node.fxImages = {});
        if (!cache[url]) { const img = new Image(); img.src = ctx.media(url); cache[url] = { img, ready: img.decode() }; }
        return [n, cache[url]];
      });
      step.images = Object.fromEntries(pics.map(([n, c]) => ['u_' + n, c.img]));
      step.ready = Promise.all([text.then(t => { step.passes = splitPasses(t); }), ...pics.map(([, c]) => c.ready)]);
      node.fxSteps.push(step);
    },
  });

  c2v.registerChain('lensFilm', {
    load(node) {
      c2v.core.state.warnings.push(`${node.path}: Lens and Film is drawn by the native renderer; Chrome shows the layer without it`);
    },
  });

  c2v.registerChain('mask', {
    setup,
    apply(st, p, ctx, r) {
      const node = ctx.node;
      begin(node);
      if (p.mode === 'layer' && node.adjMattes) {
        node.fxTime = { time: ctx.time, frame: ctx.frame };
        node.fxSteps.push({ key: '#mask', params: MASK_PARAMS, passes: [{ glsl: MASK_GLSL }], matteOf: node.adjMattes.get(r.entry),
          pad: 0, values: { mode: p.matte === 'luma' ? 1 : 0, invert: !!p.invert } });
        return;
      }
      if (p.mode === 'layer') {
        node.matteEpoch = c2v.fx.epoch;
        (node.matteParams || (node.matteParams = new Map())).set(r.entry, p);
        const matte = node.path + '/m' + matteIndex(node, r.entry);
        for (const h of (ctx.parentState && ctx.parentState.childHooks) || []) {
          st.childHooks.push((cst, cctx, n) => { if (n.path === matte) h(cst, cctx, n); });
        }
        return;
      }
      node.fxTime = { time: ctx.time, frame: ctx.frame };
      const m = { p };
      if (p.mode === 'image') {
        const cache = node.fxImages || (node.fxImages = {});
        if (!cache[p.src]) { const img = new Image(); img.src = ctx.media(p.src); cache[p.src] = { img, ready: img.decode() }; }
        m.img = cache[p.src].img;
      }
      const step = { key: '#mask', params: MASK_PARAMS, passes: [{ glsl: MASK_GLSL }], maskOf: m, pad: 0,
        values: { mode: p.matte === 'luma' ? 1 : 0, invert: !!p.invert } };
      if (m.img) step.ready = node.fxImages[p.src].ready;
      node.fxSteps.push(step);
    },
  });

  c2v.registerLayer('adjustment', {
    create(el) { el.style.width = '0px'; el.style.height = '0px'; },
    load(el, p, ctx) {
      const node = ctx.node, pl = plan(node), parent = node.el.parentNode;
      const below = [];
      for (const c of parent.children) { if (c === node.el) break; below.push(c); }
      const W = ctx.W, H = ctx.H;
      if (!pl.glAdjust) {
        const wrap = document.createElement('div');
        wrap.className = 'c2v-adjust';
        Object.assign(wrap.style, { position: 'absolute', left: '0px', top: '0px', width: W + 'px', height: H + 'px' });
        parent.insertBefore(wrap, node.el);
        below.forEach(c => wrap.appendChild(c));
        register({ root: wrap, job(now) { wrap.style.filter = node.fxEpoch === now ? node.fxCss.join(' ') : ''; return null; } });
        return;
      }
      const cv = makeCanvas(), inner = drawable(), up = node.parent;
      const part = node.startF > (up ? up.startF : 0) || node.endF < (up ? up.endF : c2v.state.frames);
      if (part) below.forEach(c => { c.dataset.c2vPart = ''; });
      sizeCanvas(cv, W, H);
      inner.style.width = W + 'px';
      inner.style.height = H + 'px';
      parent.insertBefore(cv, node.el);
      cv.appendChild(inner);
      below.forEach(c => inner.appendChild(c));
      for (const mw of (node.adjMattes || new Map()).values()) cv.appendChild(mw);
      const masked = node.chain.some(e => e.kind === 'mask');
      const x = context2d(cv);
      let inside = true;
      register({
        root: cv,
        job(now) {
          const on = node.fxEpoch === now, steps = node.fxSteps;
          if (on !== inside) {
            inside = on;
            cv.style.visibility = on ? '' : 'hidden';
            for (const c of below) on ? inner.moveBefore(c, null) : cv.parentNode.moveBefore(c, cv);
          }
          if (!on) return null;
          return {
            canvas: cv,
            async prepare() {
              for (const s of steps) {
                if (s.ready) await s.ready;
                if (s.maskOf) s.mask = maskCanvas(s.maskOf, W, H, 0, H);
              }
            },
            draw() {
              for (const s of steps) {
                if (!s.matteOf) continue;
                x.clearRect(0, 0, W, H);
                x.drawElementImage(s.matteOf, 0, 0);
                s.mask = s.mask || document.createElement('canvas');
                sizeCanvas(s.mask, W, H);
                const mx = context2d(s.mask);
                mx.clearRect(0, 0, W, H);
                mx.drawImage(cv, 0, 0);
              }
              x.clearRect(0, 0, W, H);
              x.drawElementImage(inner, 0, 0);
              if (!steps.length) return;
              const out = GL.chain(cv, W, H, steps, node.fxTime);
              if (!masked) x.clearRect(0, 0, W, H);
              x.drawImage(out, 0, 0);
            },
          };
        },
      });
    },
  });
})();
