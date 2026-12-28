(() => {
  'use strict';
  const FIT = { contain: 'contain', cover: 'cover', fill: 'fill', none: 'none' };

  const box = (el, inner, p, ctx) => {
    el.style.width = p.width * ctx.W + 'px';
    el.style.height = p.height * ctx.H + 'px';
    el.style.overflow = 'hidden';
    el.style.borderRadius = (p.radius || 0) * ctx.H + 'px';
    inner.style.objectFit = FIT[p.fit] || 'contain';
  };

  const fill = e => {
    e.style.display = 'block';
    e.style.width = '100%';
    e.style.height = '100%';
    e.draggable = false;
    return e;
  };

  c2v.registerLayer('image', {
    create(el) { el._img = fill(new Image()); el.appendChild(el._img); },
    async load(el, p, ctx) {
      el._img.src = ctx.media(p.src);
      await el._img.decode();
    },
    update(el, p, ctx) { box(el, el._img, p, ctx); },
  });

  const once = (target, ev) => new Promise((res, rej) => {
    const ok = () => { target.removeEventListener('error', bad); res(); };
    const bad = () => { target.removeEventListener(ev, ok); rej(new Error(`video ${ev} failed: ${target.error && target.error.message}`)); };
    target.addEventListener(ev, ok, { once: true });
    target.addEventListener('error', bad, { once: true });
  });

  c2v.registerLayer('video', {
    create(el, p, ctx) {
      el._frames = ctx.videoFrames(p.src);
      el._v = fill(el._frames ? new Image() : document.createElement('video'));
      if (!el._frames) { el._v.muted = true; el._v.preload = 'auto'; el._v.playsInline = true; }
      el.appendChild(el._v);
    },
    async load(el, p, ctx) {
      if (el._frames) return;
      el._v.src = ctx.media(p.src);
      if (el._v.readyState < 2) await once(el._v, 'loadeddata');
    },
    async update(el, p, ctx) {
      box(el, el._v, p, ctx);
      const local = Math.max(ctx.t, 0);
      const f = el._frames;
      if (f) {
        let idx = Math.floor(local * f.fps + 1e-6);
        if (p.loop && f.count > 0) idx %= f.count;
        idx = Math.min(Math.max(idx, 0), f.count - 1);
        if (el._idx !== idx) {
          el._idx = idx;
          el._v.src = f.url.replace('{i}', String(idx));
          await el._v.decode();
        }
        return;
      }
      const v = el._v;
      const span = Math.max(v.duration - p.trim_start, 0);
      let t = p.trim_start + (p.loop && span > 0 ? local % span : local) + 1e-3;
      t = Math.min(t, Math.max(v.duration - 1e-3, 0));
      if (Math.abs(v.currentTime - t) > 1e-6 || v.seeking) {
        const done = once(v, 'seeked');
        v.currentTime = t;
        await done;
      }
    },
  });
})();
