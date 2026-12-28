(() => {
  'use strict';
  const U = c2v.util;
  const COPYING = new Set(['repeater', 'echo']);
  const defaults = kind => U.kindDefaults('chain', kind);

  const outer = node => node.outer || node.el;

  const buildCopies = (node, entry, ctx, specs) => {
    const p = Object.assign(defaults(entry.kind), entry.params || {});
    const upto = node.chain.indexOf(entry);
    const gone = new Set(node.chain.slice(0, upto).filter(e => COPYING.has(e.kind) && e.id).map(e => '@' + e.id));
    const chain = node.chain.filter((e, i) => !(COPYING.has(e.kind) && i <= upto) &&
      !(e.kind === 'animate' && gone.has(e.params.property.split('.')[0])));
    const parent = outer(node).parentNode;
    let below = outer(node), above = below;
    const out = [];
    for (const s of specs) {
      const layer = Object.assign({}, node.layer, { start: node.start - node.pStart, duration: node.end - node.start,
        chain: [...chain, { v: 1, kind: '_copy', id: entry.id,
          params: Object.assign(defaults(entry.kind), entry.params, { _op: entry.kind, _index: s.index, _count: s.count }) }] });
      delete layer.id;
      const [copy] = ctx.buildLayers([layer], parent, node.scope, node.pStart + s.delay, node.end + s.delay, `${node.path}~${entry.kind[0]}${s.index}.`, null);
      copy.endF = Math.min(copy.endF, node.endF);
      if ((p.stack || 'below') === 'below') { parent.insertBefore(outer(copy), below); below = outer(copy); }
      else { parent.insertBefore(outer(copy), above.nextSibling); above = outer(copy); }
      out.push(copy);
    }
    node.copies = [...(node.copies || []), ...out];
  };

  const repeat = (st, p, i, n, ctx) => {
    const tr = st.tr, W = ctx.W, H = ctx.H;
    if (p.mode === 'radial') {
      const a = (p.angle || 360 / n) * i, r = a * Math.PI / 180, [cx, cy] = p.center;
      const dx = (tr.x - cx) * W, dy = (tr.y - cy) * H;
      tr.x = cx + (dx * Math.cos(r) - dy * Math.sin(r)) / W;
      tr.y = cy + (dx * Math.sin(r) + dy * Math.cos(r)) / H;
      if (p.orient) tr.rotation += a;
    } else if (p.mode === 'grid') {
      const cols = Math.max(1, p.columns);
      tr.x += (i % cols) * p.x;
      tr.y += Math.floor(i / cols) * p.y;
    } else {
      tr.x += i * p.x;
      tr.y += i * p.y;
    }
    tr.rotation += i * p.rotation;
    const k = Math.pow(p.scale, i);
    tr.scale = Array.isArray(tr.scale) ? tr.scale.map(s => s * k) : tr.scale * k;
    tr.opacity *= n > 1 ? p.start_opacity + (p.end_opacity - p.start_opacity) * i / (n - 1) : p.start_opacity;
    for (const v of p.vary || []) {
      const f = n > 1 ? i / (n - 1) : 0;
      const q = v.mode === 'pingpong' ? 1 - Math.abs(2 * f - 1) : v.mode === 'random' ? c2v.util.hash01(v.seed || 0, i) : f;
      const val = U.lerp(v.from, v.to, q), prop = v.property;
      if (prop.startsWith('params.')) U.setPath(st.params, prop.slice(7), val);
      else U.setTr(st.tr, prop, val);
    }
  };

  c2v.registerChain('repeater', {
    slides: true,
    setup(node, entry, ctx) {
      const p = Object.assign(defaults('repeater'), entry.params || {});
      const n = Math.max(1, Math.round(p.copies));
      const specs = [];
      for (let i = 1; i < n; i++) specs.push({ index: i, count: n, delay: i * p.delay });
      buildCopies(node, entry, ctx, specs);
    },
    apply() {},
    late(st, p, ctx) { repeat(st, p, 0, Math.max(1, Math.round(p.copies)), ctx); },
  });

  c2v.registerChain('echo', {
    slides: true,
    setup(node, entry, ctx) {
      const p = Object.assign(defaults('echo'), entry.params || {});
      const specs = [];
      for (let k = 1; k <= Math.round(p.count); k++) specs.push({ index: k, count: p.count, delay: -k * p.time });
      buildCopies(node, entry, ctx, specs);
    },
    apply() {},
  });

  c2v.registerChain('_copy', {
    slides: true,
    apply() {},
    late(st, p, ctx) {
      if (p._op === 'repeater') repeat(st, p, p._index, p._count, ctx);
      else {
        st.tr.opacity *= p.intensity * Math.pow(p.decay, p._index);
        if (p.blend && p.blend !== 'normal') st.tr.blend = p.blend;
      }
    },
  });
})();
