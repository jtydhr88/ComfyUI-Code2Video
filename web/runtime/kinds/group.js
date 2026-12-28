(() => {
  'use strict';
  const { resolve, isAnim } = c2v.util;

  const SPLITS = { split2: [2, 1], split2v: [1, 2], split3: [3, 1], split4: [2, 2] };
  const explicitAxes = c => {
    if (c._axes) return c._axes;
    const ax = { x: false, y: false };
    for (const e of c.chain) {
      const p = e.params || {};
      if (e.kind === 'motionPath') ax.x = ax.y = true;
      if (e.kind === 'transform') { if (p.x != null) ax.x = true; if (p.y != null) ax.y = true; }
      if (e.kind === 'animate' && typeof p.property === 'string') {
        const f = p.property.replace(/^transform\./, '');
        if (f === 'x' || f === 'y') ax[f] = true;
      }
    }
    return (c._axes = ax);
  };
  const BOXED = new Set(['image', 'video', 'shape', 'chart', 'shader', 'code', 'lottie']);
  const gridOf = (p, n) => {
    let [cols, rows] = SPLITS[p.layout] || [p.columns, p.rows];
    if (!cols && !rows) cols = Math.ceil(Math.sqrt(n));
    if (!cols) cols = Math.ceil(n / rows);
    if (!rows) rows = Math.ceil(n / cols);
    return [Math.max(cols, 1), Math.max(rows, 1)];
  };
  const areaOf = (p, W, H) => {
    const a = Array.isArray(p.area) && p.area.length === 4 ? p.area : [0, 0, 1, 1];
    return [a[0] * W, a[1] * H, a[2] * W, a[3] * H];
  };
  const along = (align, room, size) => (align === 'start' ? 0 : align === 'end' ? room - size : (room - size) / 2);

  const plan = (node, p, W, H, vf) => {
    const kids = node.children;
    const on = kids.map(c => vf >= c.startF - 1e-6 && vf < c.endF - 1e-6);
    const grid = p.layout === 'grid' || p.layout in SPLITS;
    const items = kids.map((c, i) => ({ c, i })).filter(({ i }) => on[i] || (grid && !p.reflow));
    const out = { grid, items, cells: new Map() };
    const [ax, ay, aw, ah] = areaOf(p, W, H), gap = p.gap * H;
    if (grid) {
      const [cols, rows] = gridOf(p, items.length);
      const cw = (aw - gap * (cols - 1)) / cols, ch = (ah - gap * (rows - 1)) / rows;
      items.forEach(({ c }, k) => out.cells.set(c, [ax + (k % cols) * (cw + gap), ay + Math.floor(k / cols) * (ch + gap), cw, ch]));
    }
    out.area = [ax, ay, aw, ah];
    return out;
  };

  const layout = {
    update(el, p, ctx) {
      el.style.width = ctx.W + 'px';
      el.style.height = ctx.H + 'px';
      if (p.layout === 'none' || !ctx.node.children.length) { ctx.node.layoutPlan = null; return; }
      const vf = (ctx.node.start + ctx.t) * ctx.fps;
      const pl = ctx.node.layoutPlan = plan(ctx.node, p, ctx.W, ctx.H, vf);
      pl.params = p;
      if (pl.grid && (p.fill || p.layout in SPLITS)) {
        ctx.state.childHooks.unshift((cst, cctx, n) => {
          const cell = pl.cells.get(n);
          if (!cell) return;
          n._layoutScale = 1;
          if (BOXED.has(n.layer.kind)) { cst.params.width = cell[2] / cctx.W; cst.params.height = cell[3] / cctx.H; }
          else if (n.layer.kind === 'group' || n.layer.kind === 'precomp') {
            const k = Math.min(cell[2] / cctx.W, cell[3] / cctx.H);
            n._layoutScale = k;
            cst.tr.scale = Array.isArray(cst.tr.scale) ? cst.tr.scale.map(s => s * k) : cst.tr.scale * k;
          }
        });
      }
    },
    afterChildren(node, gst) {
      placeChildren(node, gst);
      if (gst && !(node.parent && node.parent.layer.kind === 'sequence') && [gst.mod.clip_top, gst.mod.clip_right, gst.mod.clip_bottom, gst.mod.clip_left].some(v => v > 0)) clipToContent(node, gst.mod);
    },
  };
  const contentBounds = node => {
    let out = null;
    for (const c of node.children) {
      if (c.el.style.display === 'none' || c.lastEpoch !== c2v.util.epoch) continue;
      const cs = getComputedStyle(c.el), px = k => parseFloat(cs[k]) || 0;
      const b = c.layer.kind === 'group' ? contentBounds(c) : [0, 0, px('width'), px('height')];
      if (!b) continue;
      const [ox, oy] = cs.transformOrigin.split(' ').map(parseFloat);
      const m = new DOMMatrix().translate(px('left') + ox, px('top') + oy)
        .multiply(new DOMMatrix(cs.transform === 'none' ? undefined : cs.transform)).translate(-ox, -oy);
      for (const [x, y] of [[b[0], b[1]], [b[2], b[1]], [b[0], b[3]], [b[2], b[3]]]) {
        const q = m.transformPoint(new DOMPoint(x, y));
        const px = q.x / q.w, py = q.y / q.w;
        out = out ? [Math.min(out[0], px), Math.min(out[1], py), Math.max(out[2], px), Math.max(out[3], py)] : [px, py, px, py];
      }
    }
    return out;
  };
  const clipToContent = (node, mod) => {
    const [L, T, R, B] = contentBounds(node) || [0, 0, 0, 0], w = node.el.offsetWidth, h = node.el.offsetHeight;
    const x0 = mod.clip_left > 0 ? L + mod.clip_left * (R - L) : 0, y0 = mod.clip_top > 0 ? T + mod.clip_top * (B - T) : 0;
    const x1 = mod.clip_right > 0 ? R - mod.clip_right * (R - L) : w, y1 = mod.clip_bottom > 0 ? B - mod.clip_bottom * (B - T) : h;
    node.el.style.clipPath = `inset(${y0}px ${w - x1}px ${h - y1}px ${x0}px)`;
  };
  const placeChildren = (node, gst) => {
    const pl = node.layoutPlan;
    if (!pl) return;
    const p = pl.params, W = node.scope.W, H = node.scope.H, gap = p.gap * H;
    const cam = gst && gst.camera && gst.camera.parallax ? gst.camera.cam : null;
    const sized = pl.items.filter(({ c }) => c.st && c.lastEpoch === c2v.util.epoch).map(({ c }) => {
      const e = c.content || c.el, k = c._layoutScale || 1;
      const full = c.layer.kind === 'group';
      return { c, w: (full ? W : e.offsetWidth) * k, h: (full ? H : e.offsetHeight) * k };
    });
    const place = (it, left, top) => {
      const { c, w, h } = it, st = c.st, ax = explicitAxes(c), [anx, any] = st.tr.anchor;
      let L = left + anx * w, T = top + any * h;
      if (cam) {
        const q = { x: L / W, y: T / H, rotation: 0, scale: 1 };
        c2v.util.projectCamera(q, cam, st.tr.depth || 0, W, H);
        L = q.x * W; T = q.y * H;
      }
      const pro = c.el.style.willChange === 'transform', at = v => (pro && c2v.util.snaps(c) ? Math.round(v) : v) + 'px';
      if (!ax.x) c.el.style.left = at(L + st.mod.dx * W - (pro ? anx * (c.content || c.el).offsetWidth : 0));
      if (!ax.y) c.el.style.top = at(T + st.mod.dy * H - (pro ? any * (c.content || c.el).offsetHeight : 0));
    };
    const [x0, y0, aw, ah] = pl.area;
    if (pl.grid) {
      for (const it of sized) {
        const cell = pl.cells.get(it.c);
        if (cell) place(it, cell[0] + along(p.align, cell[2], it.w), cell[1] + along(p.align, cell[3], it.h));
      }
      return;
    }
    const row = p.layout === 'row', n = sized.length;
    if (!n) return;
    const main = it => (row ? it.w : it.h), room = row ? aw : ah;
    const total = sized.reduce((s, it) => s + main(it), 0);
    let g = gap, pos = 0;
    const free = room - total - gap * (n - 1);
    if (p.justify === 'center') pos = free / 2;
    else if (p.justify === 'end') pos = free;
    else if (p.justify === 'spaceBetween') g = n > 1 ? (room - total) / (n - 1) : 0;
    else if (p.justify === 'spaceAround') { g = (room - total) / n; pos = g / 2; }
    else if (p.justify === 'spaceEvenly') { g = (room - total) / (n + 1); pos = g; }
    for (const it of sized) {
      if (row) place(it, x0 + pos, y0 + along(p.align, ah, it.h));
      else place(it, x0 + along(p.align, aw, it.w), y0 + pos);
      pos += main(it) + g;
    }
  };
  c2v.registerLayer('group', layout);

  const fitScale = (fit, w, h, W, H) => {
    if (fit === 'none') return [1, 1];
    if (fit === 'fill') return [W / w, H / h];
    const k = fit === 'cover' ? Math.max(W / w, H / h) : Math.min(W / w, H / h);
    return [k, k];
  };

  c2v.registerLayer('precomp', {
    raw: ['composition', 'values'],
    create(el, p, ctx) {
      const comp = p.composition;
      if (!comp || !comp.canvas) throw new Error('precomp without composition');
      const { width: w, height: h } = comp.canvas;
      const inner = document.createElement('div');
      inner.className = 'c2v-precomp';
      Object.assign(inner.style, { position: 'absolute', left: '0', top: '0', width: w + 'px', height: h + 'px', transformOrigin: '0 0', overflow: 'hidden' });
      el.appendChild(inner);
      el.style.overflow = 'hidden';
      const values = {};
      for (const [k, d] of Object.entries(comp.params || {})) if (d && typeof d === 'object') values[k] = d.default;
      const given = resolve(p.values || {}, 0, ctx.scope);
      for (const k in given) if (!isAnim(given[k])) values[k] = given[k];
      const [kx, ky] = fitScale(p.fit, w, h, ctx.W, ctx.H);
      inner.style.transform = `scale(${kx}, ${ky})`;
      el.style.width = w * kx + 'px';
      el.style.height = h * ky + 'px';
      const n = ctx.node;
      n.children = ctx.buildLayers(comp.layers, inner, ctx.makeScope(w, h, values), n.start, n.contentEnd, n.path + '/', null);
    },
  });
})();
