(() => {
  'use strict';
  const { GL, register, context2d, makeCanvas, drawable, sizeCanvas, defOf, isGL } = c2v.effects;

  const MASK_GLSL = `vec4 effect(sampler2D tex, vec2 uv, vec2 res) {
  vec4 m = texture2D(u_mask, uv);
  float a = u_mode == 1 ? luminance(m.a > 0.0 ? m.rgb / m.a : vec3(0.0)) * m.a : m.a;
  if (u_invert) a = 1.0 - a;
  return texture2D(tex, uv) * a;
}`;
  const MASK_PARAMS = { mode: { type: 'enum', options: ['alpha', 'luma'] }, invert: { type: 'bool' } };
  const shapePath = (p, w, h, H) => {
    const path = new Path2D();
    const cx = p.x * w, cy = p.y * h, bw = p.width * w, bh = p.height * h;
    const local = new Path2D();
    if (p.shape === 'ellipse') local.ellipse(0, 0, Math.max(bw / 2, 0), Math.max(bh / 2, 0), 0, 0, Math.PI * 2);
    else if (p.shape === 'path') {
      local.addPath(new Path2D(p.path || ''), new DOMMatrix().translateSelf(-bw / 2, -bh / 2).scaleSelf(bw, bh));
    } else {
      const r = p.shape === 'roundedRect' ? Math.min(p.radius * H, bw / 2, bh / 2) : 0;
      if (r > 0 && local.roundRect) local.roundRect(-bw / 2, -bh / 2, bw, bh, r);
      else local.rect(-bw / 2, -bh / 2, bw, bh);
    }
    path.addPath(local, new DOMMatrix().translateSelf(cx, cy).rotateSelf(p.rotation || 0));
    return path;
  };
  const maskCanvas = (m, w, h, pad, H) => {
    const cv = m.cv || (m.cv = document.createElement('canvas'));
    sizeCanvas(cv, w + 2 * pad, h + 2 * pad);
    const x = context2d(cv);
    x.setTransform(1, 0, 0, 1, 0, 0);
    x.clearRect(0, 0, cv.width, cv.height);
    x.filter = m.p.feather > 0 ? `blur(${m.p.feather * H}px)` : 'none';
    x.translate(pad, pad);
    if (m.p.mode === 'image') {
      if (m.img && m.img.complete) x.drawImage(m.img, 0, 0, w, h);
    } else {
      x.fillStyle = '#fff';
      x.fill(shapePath(m.p, w, h, H));
    }
    return cv;
  };

  const FX_KINDS = ['effect', 'mask'];
  const plan = node => {
    if (node.fxPlan) return node.fxPlan;
    const items = node.chain.filter(e => FX_KINDS.includes(e.kind));
    const adjust = node.layer.kind === 'adjustment';
    const gl = items.map(e => e.kind === 'mask' ? adjust || (e.params || {}).mode !== 'layer' : isGL(defOf(e.params || {})));
    const first = gl.indexOf(true), last = gl.lastIndexOf(true);
    const where = new Map();
    items.forEach((e, i) => {
      if (e.kind === 'mask' && (e.params || {}).mode === 'layer' && !adjust) where.set(e, 'matte');
      else if (first < 0) where.set(e, adjust ? 'adjust-css' : 'post');
      else if (i < first && !adjust) where.set(e, 'pre');
      else if (i > last && !adjust) where.set(e, 'post');
      else where.set(e, 'gl');
    });
    node.fxPlan = { where, host: first >= 0 && !adjust, glAdjust: first >= 0 && adjust };
    return node.fxPlan;
  };

  const layerHost = node => {
    const content = node.el;
    const host = document.createElement('div');
    host.className = 'c2v-layer c2v-fx';
    host.dataset.path = content.dataset.path;
    host.dataset.kind = content.dataset.kind;
    content.parentNode.insertBefore(host, content);
    host.style.willChange = content.style.willChange;
    content.style.willChange = '';
    const cv = makeCanvas();
    const pre = drawable();
    pre.appendChild(content);
    cv.appendChild(pre);
    host.appendChild(cv);
    node.content = content;
    node.el = host;
    const x = context2d(cv);
    let size = [1, 1], pad0 = 0, frac = [0, 0];
    return register({
      root: host,
      job(now) {
        if (node.fxEpoch !== now) return null;
        const H = node.scope.H, steps = node.fxSteps;
        return {
          canvas: cv,
          async prepare() {
            content.style.filter = node.fxPre.join(' ');
            const w = content.offsetWidth, h = content.offsetHeight;
            const prePad = Math.ceil(node.fxPre.reduce((s, c) => s + c.pad, 0));
            const pad = Math.ceil(steps.reduce((s, st) => s + st.pad, 0)) + prePad;
            host.style.width = w + 'px';
            host.style.height = h + 'px';
            size = sizeCanvas(cv, w + 2 * pad, h + 2 * pad);
            cv.style.left = cv.style.top = -pad + 'px';
            pre.style.width = w + 2 * prePad + 'px';
            pre.style.height = h + 2 * prePad + 'px';
            content.style.left = content.style.top = prePad + 'px';
            pad0 = pad - prePad;
            host.style.translate = '';
            const m = new DOMMatrix(getComputedStyle(host).transform);
            frac = [0, 0];
            if (m.is2D && Math.abs(m.a - 1) < 1e-9 && Math.abs(m.d - 1) < 1e-9 && !m.b && !m.c) {
              const r = host.getBoundingClientRect();
              frac = [r.left - Math.floor(r.left + 1e-6), r.top - Math.floor(r.top + 1e-6)];
              host.style.translate = `${-frac[0]}px ${-frac[1]}px`;
            }
            for (const s of steps) {
              if (s.ready) await s.ready;
              if (s.maskOf) s.mask = maskCanvas(s.maskOf, w, h, pad, H);
            }
          },
          draw() {
            x.clearRect(0, 0, size[0], size[1]);
            x.drawElementImage(pre, pad0 + frac[0], pad0 + frac[1]);
            if (!steps.length) return;
            const out = GL.chain(cv, size[0], size[1], steps, node.fxTime);
            x.clearRect(0, 0, size[0], size[1]);
            x.drawImage(out, 0, 0);
          },
        };
      },
    });
  };

  const matteIndex = (node, entry) => node.chain.filter(e => e.kind === 'mask' && (e.params || {}).mode === 'layer').indexOf(entry);

  const buildMatte = (node, entry, ctx, el) => ctx.buildLayers([entry.params.source], el, node.scope, node.pStart,
    node.remapped ? ctx.contentEnd(node, node.start, node.end) : node.end, node.path + '/m', null, matteIndex(node, entry));

  const matteHost = (node, entry, ctx) => {
    const target = node.el;
    const cv = makeCanvas();
    target.parentNode.insertBefore(cv, target);
    node.outer = node.outer || cv;
    const lw = drawable(), mw = drawable();
    lw.appendChild(target);
    cv.appendChild(lw);
    cv.appendChild(mw);
    node.children.push(...buildMatte(node, entry, ctx, mw));
    const x = context2d(cv);
    const W = node.scope.W, H = node.scope.H;
    sizeCanvas(cv, W, H);
    lw.style.width = mw.style.width = W + 'px';
    lw.style.height = mw.style.height = H + 'px';
    const probe = document.createElement('canvas');
    return register({
      root: cv,
      job(now) {
        const on = node.matteEpoch === now;
        cv.style.display = on ? '' : 'none';
        if (!on) return null;
        const p = node.matteParams.get(entry);
        return {
          canvas: cv,
          draw() {
            sizeCanvas(probe, W, H);
            const px = context2d(probe);
            x.clearRect(0, 0, W, H);
            x.drawElementImage(mw, 0, 0);
            px.clearRect(0, 0, W, H);
            px.drawImage(cv, 0, 0);
            x.clearRect(0, 0, W, H);
            x.drawElementImage(lw, 0, 0);
            const out = GL.chain(cv, W, H, [{ key: '#mask', params: MASK_PARAMS, passes: [{ glsl: MASK_GLSL }], mask: probe,
              values: { mode: p.matte === 'luma' ? 1 : 0, invert: !!p.invert } }], { time: 0, frame: 0 });
            x.clearRect(0, 0, W, H);
            x.drawImage(out, 0, 0);
          },
        };
      },
    });
  };

  Object.assign(c2v.effects, { MASK_GLSL, MASK_PARAMS, maskCanvas, plan, layerHost, matteHost, matteIndex, buildMatte });
})();
