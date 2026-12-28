(() => {
  'use strict';
  const RUNTIME = new URL('..', document.currentScript.src).href;
  const PAR = { contain: 'xMidYMid meet', cover: 'xMidYMid slice', fill: 'none', none: 'xMidYMid meet' };
  let lib = null;
  const library = () => lib || (lib = new Promise((res, rej) => {
    const s = document.createElement('script');
    s.src = RUNTIME + 'vendor/lottie/lottie_light.min.js';
    s.onload = () => (window.lottie ? res(window.lottie) : rej(new Error('lottie-web did not load')));
    s.onerror = () => rej(new Error('failed to load lottie-web'));
    document.head.appendChild(s);
  }));
  const dataCache = new Map();

  c2v.registerLayer('lottie', {
    create(el) {
      el._box = document.createElement('div');
      el._box.style.cssText = 'width:100%;height:100%';
      el.appendChild(el._box);
    },
    async load(el, p, ctx) {
      const lottie = await library();
      const url = ctx.media(p.src);
      if (!dataCache.has(url)) {
        dataCache.set(url, fetch(url).then(r => {
          if (!r.ok) throw new Error(`lottie ${p.src}: HTTP ${r.status}`);
          return r.json();
        }));
      }
      const data = await dataCache.get(url);
      if (!data || typeof data.fr !== 'number' || typeof data.op !== 'number') throw new Error(`lottie ${p.src}: not a Lottie animation (no fr / op)`);
      el._data = { fr: data.fr, ip: data.ip || 0, op: data.op };
      const own = JSON.parse(JSON.stringify(data));
      for (const f of (own.fonts && own.fonts.list) || []) {
        await c2v.fonts.load(f.fFamily);
        f.fFamily = c2v.fonts.css(`"${f.fFamily}"`);
      }
      const anim = lottie.loadAnimation({
        container: el._box, renderer: 'svg', loop: false, autoplay: false,
        animationData: own,
        rendererSettings: { preserveAspectRatio: PAR[p.fit] || PAR.contain, progressiveLoad: false },
      });
      anim.setSubframe(true);
      if (!anim.isLoaded) {
        await new Promise((res, rej) => {
          anim.addEventListener('DOMLoaded', res);
          anim.addEventListener('data_failed', () => rej(new Error(`lottie ${p.src}: failed to load`)));
        });
      }
      el._anim = anim;
    },
    update(el, p, ctx) {
      el.style.width = p.width * ctx.W + 'px';
      el.style.height = p.height * ctx.H + 'px';
      const { fr, ip, op } = el._data;
      let f;
      if (typeof p.frame === 'number') f = p.frame;
      else {
        const a = Math.max(p.segment_start, ip), b = p.segment_end > 0 ? Math.min(p.segment_end, op) : op;
        const len = Math.max(b - a, 1e-6);
        let local = Math.max(ctx.t, 0) * p.speed * fr;
        local = p.loop ? local % len : Math.min(local, Math.max(len - 1, 0));
        f = a + local;
      }
      f = Math.min(Math.max(f, ip), op - 1e-3);
      if (el._f !== f) { el._f = f; el._anim.goToAndStop(f - ip, true); }
    },
  });
})();
