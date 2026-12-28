(() => {
  'use strict';
  const { setPath, setTr, applyPreset, clamp01 } = c2v.util;

  const blendGlsl = b => `float B(float i, float l) { ${b} }
vec4 transition(vec2 uv) {
  vec4 d = getFromColor(uv), s = getToColor(uv);
  vec3 i = d.a > 0.0 ? d.rgb / d.a : vec3(0.0), l = s.a > 0.0 ? s.rgb / s.a : vec3(0.0);
  vec3 m = clamp(vec3(B(i.r, l.r), B(i.g, l.g), B(i.b, l.b)), 0.0, 1.0);
  return vec4(s.rgb * (1.0 - d.a) + d.rgb * (1.0 - s.a) + s.a * d.a * m, s.a + d.a * (1.0 - s.a));
}`;
  const blendHost = (node, mode, ctx) => {
    const FX = c2v.fx, { W, H } = ctx, parent = node.el.parentNode;
    const below = [];
    for (const c of parent.children) { if (c === node.el) break; below.push(c); }
    const cv = FX.makeCanvas(), under = FX.drawable(), over = FX.drawable();
    FX.sizeCanvas(cv, W, H);
    for (const d of [under, over]) { d.style.width = W + 'px'; d.style.height = H + 'px'; cv.appendChild(d); }
    if (parent.id === 'stage') { under.style.background = parent.style.background; parent.style.background = 'none'; }
    parent.insertBefore(cv, node.el);
    under.append(...below);
    over.appendChild(node.el);
    const x = FX.context2d(cv);
    const grab = d => () => { x.clearRect(0, 0, W, H); x.drawElementImage(d, 0, 0); return cv; };
    FX.register({ root: cv, job: () => ({ canvas: cv, draw() {
      if (node.el.style.display === 'none') { grab(under)(); return; }
      const out = FX.GL.transition('blend:' + mode, blendGlsl(c2v.util.blendGlsl[mode]), grab(under), grab(over), W, H, 0, {});
      x.clearRect(0, 0, W, H);
      x.drawImage(out, 0, 0);
    } }) });
  };

  c2v.registerChain('transform', {
    sparse: true,
    load(node, entry, ctx) {
      const mode = c2v.util.resolve(entry.params && entry.params.blend, 0, ctx.scope);
      const last = node.chain.filter(e => e.kind === 'transform' && e.params && e.params.blend != null).pop();
      if (entry === last && c2v.util.blendGlsl[mode]) blendHost(node, mode, ctx);
    },
    apply(st, p) {
      for (const k in p) if (p[k] != null) st.tr[k] = p[k];
    },
  });

  c2v.registerChain('animate', {
    sparse: true,
    pre(st, p) {
      const path = p.property;
      if (path[0] !== '@') return false;
      const dot = path.indexOf('.');
      const target = st.byId[path.slice(1, dot)];
      if (!target) throw new Error(`animate: no chain entry with id ${path.slice(1, dot)}`);
      setPath(target.params, path.slice(dot + 1), p.value);
      return true;
    },
    apply(st, p) {
      const path = p.property;
      if (path.startsWith('params.')) setPath(st.params, path.slice(7), p.value);
      else setTr(st.tr, path, p.value);
    },
  });

  c2v.registerChain('enter', {
    apply(st, p, ctx) {
      const d = p.duration || 0, t = ctx.t - (p.delay || 0);
      applyPreset(st.mod, p.preset, 'enter', d > 0 ? clamp01(t / d) : (t >= 0 ? 1 : 0), p.easing);
    },
  });

  c2v.registerChain('exit', {
    apply(st, p, ctx) {
      const d = p.duration || 0, t = ctx.t - (ctx.duration - d);
      applyPreset(st.mod, p.preset, 'exit', d > 0 ? clamp01(t / d) : 0, p.easing);
    },
  });
})();
