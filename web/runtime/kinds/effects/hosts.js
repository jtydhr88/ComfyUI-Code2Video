(() => {
  'use strict';
  const { CAT, source, splitPasses, GL, valueOf } = c2v.effects;

  let hosts = [];
  let epoch = 0;
  const depth = el => { let d = 0; for (let e = el.parentElement; e; e = e.parentElement) if (e._c2vHost) d++; return d; };
  const rendered = el => el.isConnected && el.getClientRects().length > 0;
  const paint = (canvas, draw) => new Promise((resolve, reject) => {
    let timer = 0;
    const done = () => {
      clearTimeout(timer);
      if (!canvas.onpaint) return;
      canvas.onpaint = null;
      try { draw(); resolve(); } catch (e) { reject(e); }
    };
    timer = setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(done)), 3000);
    canvas.onpaint = done;
    canvas.requestPaint();
  });
  const register = h => { hosts.push(h); return h; };
  c2v.afterSeek(async () => {
    hosts = hosts.filter(h => h.root.isConnected);
    const now = epoch++;
    const jobs = [];
    for (const h of hosts) {
      const job = h.job(now);
      if (job) jobs.push(job);
    }
    if (!jobs.length) return;
    for (const j of jobs) j.depth = depth(j.canvas);
    const levels = [...new Set(jobs.map(j => j.depth))].sort((a, b) => b - a);
    for (const j of jobs.sort((a, b) => b.depth - a.depth)) if (j.prepare) await j.prepare();
    for (const d of levels) {
      const level = jobs.filter(j => j.depth === d);
      await Promise.all(level.filter(j => rendered(j.canvas)).map(j => paint(j.canvas, j.draw)));
    }
  });

  const CTX2D = {};
  const context2d = cv => cv.getContext('2d', CTX2D);
  const makeCanvas = () => {
    const cv = document.createElement('canvas');
    cv.setAttribute('layoutsubtree', '');
    cv.setAttribute('content', 'drawable');
    cv.style.position = 'absolute';
    cv.style.left = '0px';
    cv.style.top = '0px';
    cv.style.willChange = 'transform';
    cv._c2vHost = true;
    return cv;
  };
  const drawable = () => {
    const d = document.createElement('div');
    d.setAttribute('drawable', '');
    d.style.filter = 'opacity(1)';
    d.style.position = 'absolute';
    d.style.left = '0px';
    d.style.top = '0px';
    return d;
  };
  const sizeCanvas = (cv, w, h) => {
    w = Math.max(1, Math.ceil(w)); h = Math.max(1, Math.ceil(h));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    cv.style.width = w + 'px';
    cv.style.height = h + 'px';
    return [w, h];
  };
  const begin = node => {
    if (node.fxEpoch !== epoch) {
      node.fxEpoch = epoch;
      node.fxSteps = [];
      node.fxPre = [];
      node.fxCss = [];
      node.fxTime = null;
    }
  };

  c2v.fx = { GL, register, context2d, makeCanvas, drawable, sizeCanvas, source, splitPasses, catalogue: CAT, valueOf, get epoch() { return epoch; } };

  Object.assign(c2v.effects, { register, context2d, makeCanvas, drawable, sizeCanvas, begin });
})();
