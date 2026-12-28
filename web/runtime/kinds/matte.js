(() => {
  'use strict';
  const once = (target, ev) => new Promise((res, rej) => {
    target.addEventListener(ev, res, { once: true });
    target.addEventListener('error', () => rej(new Error(`matte video ${ev} failed`)), { once: true });
  });
  const fitRect = (fit, bw, bh, w, h) => {
    if (!w || !h || fit === 'fill') return [0, 0, bw, bh];
    const k = fit === 'cover' ? Math.max(bw / w, bh / h) : fit === 'none' ? 1 : Math.min(bw / w, bh / h);
    return [(bw - w * k) / 2, (bh - h * k) / 2, w * k, h * k];
  };

  const matteFrame = async (el, mp, lp, t, media) => {
    const local = Math.max(t, 0);
    const f = mp.frames;
    if (f) {
      let idx = Math.floor(local * f.fps + 1e-6);
      if (lp.loop && f.count > 0) idx %= f.count;
      idx = Math.min(Math.max(idx, 0), f.count - 1);
      if (el._mIdx !== idx) {
        const img = new Image();
        img.src = f.url.replace('{i}', String(idx));
        await img.decode();
        el._mImg = img;
        el._mIdx = idx;
      }
      return el._mImg;
    }
    if (!el._mVid) {
      el._mVid = document.createElement('video');
      Object.assign(el._mVid, { muted: true, preload: 'auto', playsInline: true, src: media(mp.src) });
      if (el._mVid.readyState < 2) await once(el._mVid, 'loadeddata');
    }
    const v = el._mVid, span = Math.max(v.duration - lp.trim_start, 0);
    let tt = lp.trim_start + (lp.loop && span > 0 ? local % span : local) + 1e-3;
    tt = Math.min(tt, Math.max(v.duration - 1e-3, 0));
    if (Math.abs(v.currentTime - tt) > 1e-6 || v.seeking) { const done = once(v, 'seeked'); v.currentTime = tt; await done; }
    return v;
  };

  const composite = async (el, node, p, ctx) => {
    const mp = node.matteParams;
    if (!mp) return;
    const src = el._v, cv = el._mc || (el._mc = (() => {
      const c = document.createElement('canvas');
      Object.assign(c.style, { position: 'absolute', left: '0px', top: '0px', width: '100%', height: '100%', display: 'block' });
      el.appendChild(c);
      src.style.visibility = 'hidden';
      return c;
    })());
    const bw = Math.max(1, Math.round(p.width * ctx.W)), bh = Math.max(1, Math.round(p.height * ctx.H));
    if (cv.width !== bw || cv.height !== bh) { cv.width = bw; cv.height = bh; }
    const m = await matteFrame(el, mp, p, ctx.t, ctx.media);
    const nat = s => (s.tagName === 'VIDEO' ? [s.videoWidth, s.videoHeight] : [s.naturalWidth, s.naturalHeight]);
    const r = fitRect(p.fit, bw, bh, ...nat(src));
    const mk = el._mk || (el._mk = document.createElement('canvas'));
    if (mk.width !== bw || mk.height !== bh) { mk.width = bw; mk.height = bh; }
    const mx = mk.getContext('2d', { willReadFrequently: true });
    mx.clearRect(0, 0, bw, bh);
    mx.drawImage(m, r[0], r[1], r[2], r[3]);
    const id = mx.getImageData(0, 0, bw, bh), d = id.data;
    for (let i = 0; i < d.length; i += 4) {
      const l = (d[i] * 0.299 + d[i + 1] * 0.587 + d[i + 2] * 0.114) * d[i + 3] / 255;
      d[i] = d[i + 1] = d[i + 2] = 255;
      d[i + 3] = mp.invert ? 255 - l : l;
    }
    mx.putImageData(id, 0, 0);
    const x = cv.getContext('2d');
    x.globalCompositeOperation = 'source-over';
    x.clearRect(0, 0, bw, bh);
    x.drawImage(src, r[0], r[1], r[2], r[3]);
    x.globalCompositeOperation = 'destination-in';
    x.drawImage(mk, 0, 0);
    x.globalCompositeOperation = 'source-over';
  };

  c2v.registerChain('videoMatte', {
    setup(node) {
      if (node.layer.kind !== 'video') throw new Error('videoMatte works on video layers only');
      if (node.matteWrapped) return;
      node.matteWrapped = true;
      const impl = node.impl;
      node.impl = Object.assign({}, impl, {
        async update(el, p, ctx) {
          await impl.update(el, p, ctx);
          await composite(el, node, p, ctx);
        },
      });
    },
    apply(st, p, ctx) { ctx.node.matteParams = p; },
  });
})();
