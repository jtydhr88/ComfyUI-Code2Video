(() => {
  'use strict';
  const U = c2v.util;
  const FX = c2v.fx;
  const glOf = name => { const t = U.presets.transitions[name]; return t && t.glsl ? t : null; };

  c2v.registerLayer('sequence', {
    create(el, p, ctx) {
      el.style.width = ctx.W + 'px';
      el.style.height = ctx.H + 'px';
      const seams = (p.transitions || []).map(s => (s && typeof s === 'object' ? s : {}));
      if (!seams.some(s => glOf(s.preset))) return;
      const node = ctx.node, W = ctx.W, H = ctx.H;
      const cv = FX.makeCanvas();
      FX.sizeCanvas(cv, W, H);
      el.appendChild(cv);
      const wraps = [];
      node.childEl = {
        appendChild(child) {
          const w = FX.drawable();
          w.style.width = W + 'px';
          w.style.height = H + 'px';
          w.appendChild(child);
          cv.appendChild(w);
          wraps.push(w);
        },
      };
      const x = FX.context2d(cv);
      const ready = Promise.all(seams.filter(s => glOf(s.preset)).map(s => FX.source(glOf(s.preset).glsl)
        .then(text => { s.source = text; })));
      FX.register({
        root: cv,
        job(now) {
          if (node.seqEpoch !== now) return null;
          const time = node.seqTime;
          return {
            canvas: cv,
            prepare: () => ready,
            draw() {
              const kids = node.children;
              const on = kids.map(k => k.el.style.display !== 'none');
              x.clearRect(0, 0, W, H);
              for (let i = 0; i < kids.length - 1; i++) {
                const s = seams[i], tr = s && glOf(s.preset), next = kids[i + 1];
                if (!tr || !on[i] || !on[i + 1]) continue;
                const d = Math.max(Number(s.duration) || 0, 1e-6);
                const ez = s.easing && s.easing !== 'auto' ? s.easing : 'linear';
                const progress = U.easingFn(ez)(U.clamp01((time - next.start) / d));
                const values = {};
                for (const [n, decl] of Object.entries(tr.params || {})) values[n] = FX.valueOf(decl, (s.params || {})[n], H);
                const grab = w => () => { x.clearRect(0, 0, W, H); x.drawElementImage(w, 0, 0); return cv; };
                const out = FX.GL.transition(s.preset, s.source, grab(wraps[i]), grab(wraps[i + 1]), W, H, progress, values);
                x.clearRect(0, 0, W, H);
                x.drawImage(out, 0, 0);
                for (let j = i + 2; j < kids.length; j++) if (on[j]) x.drawElementImage(wraps[j], 0, 0);
                return;
              }
              kids.forEach((k, i) => { if (on[i]) x.drawElementImage(wraps[i], 0, 0); });
            },
          };
        },
      });
      node.seqGL = true;
    },
    update(el, p, ctx) {
      el.style.width = ctx.W + 'px';
      el.style.height = ctx.H + 'px';
      const node = ctx.node;
      if (node.seqGL) { node.seqEpoch = FX.epoch; node.seqTime = ctx.time; }
    },
  });
})();
