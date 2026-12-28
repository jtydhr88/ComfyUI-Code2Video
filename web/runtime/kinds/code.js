(() => {
  'use strict';
  const RUNTIME = new URL('..', document.currentScript.src).href;
  const FRAME = RUNTIME + 'kinds/code-frame.html';
  const START = 30000, TIMEOUT = 10000;
  const frames = new Set();
  let three = null;

  window.addEventListener('message', ev => {
    const m = ev.data;
    if (!m || m.c2vCode !== true) return;
    for (const f of frames) if (f.iframe.contentWindow === ev.source) f.onMessage(m);
  });

  const threeSources = () => three || (three = Promise.all(['three.core.js', 'three.module.js'].map(n =>
    fetch(RUNTIME + 'vendor/three/' + n).then(r => { if (!r.ok) throw new Error(`three.js ${n}: HTTP ${r.status}`); return r.text(); })))
    .then(([core, module]) => ({ core, module })));

  const asset = async (ref, url) => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`asset ${ref}: HTTP ${r.status}`);
    const buffer = await r.arrayBuffer();
    return { name: ref.split(/[/:]/).pop(), type: r.headers.get('Content-Type') || 'application/octet-stream', buffer };
  };

  const size = (p, ctx) => [Math.max(1, Math.round(p.width * ctx.W)), Math.max(1, Math.round(p.height * ctx.H))];

  c2v.registerLayer('code', {
    create(el, p, ctx) {
      const label = `code layer ${ctx.node.path}`;
      const iframe = document.createElement('iframe');
      iframe.setAttribute('sandbox', 'allow-scripts');
      iframe.setAttribute('scrolling', 'no');
      iframe.style.cssText = 'position:absolute;left:0;top:0;border:0;width:100%;height:100%;opacity:0;pointer-events:none';
      const canvas = document.createElement('canvas');
      canvas.style.cssText = 'display:block;width:100%;height:100%';
      const f = { label, iframe, waiting: new Map(), n: 0 };
      f.hello = new Promise(res => { f.onHello = res; });
      f.onMessage = m => {
        if (m.cmd === 'hello') f.onHello();
        else if (m.cmd === 'log') console.error(`${label}: ${m.text}`);
        else {
          const key = m.cmd === 'ready' || (m.cmd === 'error' && m.id == null) ? 'init' : m.id;
          const w = f.waiting.get(key);
          if (!w) return;
          f.waiting.delete(key);
          if (m.cmd === 'error') w.rej(new Error(`${label}: ${m.text}`)); else w.res(m.bitmap);
        }
      };
      f.call = (msg, key) => new Promise((res, rej) => {
        const timer = setTimeout(() => { f.waiting.delete(key); rej(new Error(`${label}: no answer to ${msg.cmd} in ${TIMEOUT / 1000}s`)); }, TIMEOUT);
        f.waiting.set(key, { res: v => { clearTimeout(timer); res(v); }, rej: e => { clearTimeout(timer); rej(e); } });
        iframe.contentWindow.postMessage(Object.assign({ c2vCode: true }, msg), '*', msg.transfer || []);
      });
      f.canvas = canvas;
      el._code = f;
      el.appendChild(canvas);
      el.appendChild(iframe);
      frames.add(f);
      iframe.src = FRAME;
    },
    async load(el, p, ctx) {
      const f = el._code;
      try {
        await Promise.race([f.hello, new Promise((_, rej) => setTimeout(() => rej(new Error(`${f.label}: sandbox frame did not start`)), START))]);
        const assets = await Promise.all((p.assets || []).map(r => asset(r, ctx.media(r))));
        const [w, h] = size(p, ctx);
        await f.call({ cmd: 'init', code: p.code, fonts: await c2v.fonts.forCode(p.code), three: p.three ? await threeSources() : null, assets, width: w, height: h,
          fps: ctx.fps, duration: ctx.duration }, 'init');
      } catch (e) {
        console.error(e.message);
        throw e;
      }
    },
    update(el, p, ctx) {
      const [w, h] = size(p, ctx);
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const f = el._code;
      const id = ++f.n;
      return f.call({ cmd: 'render', id, t: Math.max(ctx.t, 0), frame: ctx.frame, key: ctx.node.key, params: p.params || {},
        width: w, height: h, fps: ctx.fps, duration: ctx.duration }, id).then(bitmap => {
        if (f.canvas.width !== bitmap.width || f.canvas.height !== bitmap.height) { f.canvas.width = bitmap.width; f.canvas.height = bitmap.height; }
        (f.bmr || (f.bmr = f.canvas.getContext('bitmaprenderer'))).transferFromImageBitmap(bitmap);
      }, e => { console.error(e.message); throw e; });
    },
  });
})();
