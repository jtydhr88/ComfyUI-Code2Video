(() => {
  'use strict';
  const { RUNTIME, DEG, addon, fetchJson, vv, vec } = c2v.scene3d;

  const roundedOutline = (w, h, r, n) => {
    const pts = [], nrm = [];
    for (const [cx, cy, a0] of [[w / 2 - r, h / 2 - r, 0], [-w / 2 + r, h / 2 - r, 90], [-w / 2 + r, -h / 2 + r, 180], [w / 2 - r, -h / 2 + r, 270]])
      for (let k = 0; k <= n; k++) { const a = (a0 + 90 * k / n) * DEG; pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); nrm.push([Math.cos(a), Math.sin(a)]); }
    return { pts, nrm };
  };
  const bufferGeo = (T, pos, nrm, uv, idx) => {
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.Float32BufferAttribute(pos.flat(), 3));
    g.setAttribute('normal', new T.Float32BufferAttribute(nrm.flat(), 3));
    g.setAttribute('uv', new T.Float32BufferAttribute(uv.flat(), 2));
    g.setIndex(idx.flat());
    return g;
  };
  const roundedPlaneParts = (w, h, r, n, z = 0, back = false) => {
    const { pts } = roundedOutline(w, h, r, n), m = pts.length;
    const xy = [[0, 0], ...pts];
    const uv = xy.map(([x, y]) => [back ? 1 - (x / w + 0.5) : x / w + 0.5, y / h + 0.5]);
    const idx = pts.map((_, k) => (back ? [0, 1 + (k + 1) % m, 1 + k] : [0, 1 + k, 1 + (k + 1) % m]));
    return { pos: xy.map(([x, y]) => [x, y, z]), nrm: xy.map(() => [0, 0, back ? -1 : 1]), uv, idx };
  };
  const roundedPlane = (T, w, h, r, n) => { const a = roundedPlaneParts(w, h, r, n); return bufferGeo(T, a.pos, a.nrm, a.uv, a.idx); };
  const roundedBox = (T, w, h, d, r, n) => {
    const f = roundedPlaneParts(w, h, r, n, d / 2), b = roundedPlaneParts(w, h, r, n, -d / 2, true);
    const { pts, nrm } = roundedOutline(w, h, r, n), m = pts.length;
    const ring = [...pts, pts[0]], rn = [...nrm, nrm[0]];
    const seg = [0];
    for (let k = 1; k < ring.length; k++) seg.push(seg[k - 1] + Math.hypot(ring[k][0] - ring[k - 1][0], ring[k][1] - ring[k - 1][1]));
    const u = seg.map(x => x / seg[seg.length - 1]);
    const side = { pos: [...ring.map(([x, y]) => [x, y, d / 2]), ...ring.map(([x, y]) => [x, y, -d / 2])], nrm: [...rn, ...rn].map(([x, y]) => [x, y, 0]),
      uv: [...u.map(x => [x, 1]), ...u.map(x => [x, 0])], idx: [] };
    for (let k = 0; k < m; k++) { const a = k, bb = k + 1, c = m + 1 + k + 1, e = m + 1 + k; side.idx.push([a, e, c], [a, c, bb]); }
    const all = { pos: [], nrm: [], uv: [], idx: [] };
    let off = 0;
    for (const g of [f, b, side]) { all.pos.push(...g.pos); all.nrm.push(...g.nrm); all.uv.push(...g.uv); all.idx.push(...g.idx.map(t => t.map(x => x + off))); off += g.pos.length; }
    return bufferGeo(T, all.pos, all.nrm, all.uv, all.idx);
  };

  const typefaceUrl = (ctx, layerParams, p) => {
    const key = `${p.font}:${p.weight}`;
    const ref = (layerParams.typefaces || {})[key];
    if (ref) return ctx.media(ref);
    return `${RUNTIME}fonts/typeface/${p.font.toLowerCase().replace(/ /g, '-')}-${p.weight}.json`;
  };

  const geometry = async (T, p, ctx, layerParams, label) => {
    const [sx, sy, sz] = vec(p.size, [1, 1, 1]);
    const seg = Math.max(3, p.segments | 0);
    const radius = Math.min(+(p.radius || 0), sx / 2, sy / 2);
    const center = g => { g.computeBoundingBox(); const c = g.boundingBox.getCenter(new T.Vector3()); return g.translate(-c.x, -c.y, -c.z); };
    const extrude = { depth: p.depth, curveSegments: Math.max(4, seg >> 2), bevelEnabled: p.bevel > 0, bevelThickness: p.bevel, bevelSize: p.bevel * 0.5, bevelSegments: 3 };
    switch (p.shape) {
      case 'box': return radius > 0 ? roundedBox(T, sx, sy, sz, radius, Math.max(2, seg >> 2)) : new T.BoxGeometry(sx, sy, sz);
      case 'plane': return radius > 0 ? roundedPlane(T, sx, sy, radius, Math.max(2, seg >> 2)) : new T.PlaneGeometry(sx, sy);
      case 'sphere': return new T.SphereGeometry(0.5, seg, Math.max(2, seg >> 1)).scale(sx, sy, sz);
      case 'cylinder': return new T.CylinderGeometry(0.5, 0.5, 1, seg).scale(sx, sy, sz);
      case 'cone': return new T.ConeGeometry(0.5, 1, seg).scale(sx, sy, sz);
      case 'torus': return new T.TorusGeometry(Math.max(sx / 2 - p.tube, 1e-3), p.tube, Math.max(3, seg >> 2), seg);
      case 'text': {
        const [{ Font }, { TextGeometry }] = await Promise.all([addon('font'), addon('text')]);
        const url = typefaceUrl(ctx, layerParams, p);
        let data;
        try { data = await fetchJson(url); } catch (e) { throw new Error(`${label}: no glyphs for ${p.font} ${p.weight} (${e.message}); the Python render makes them, a preview has ${p.font} 400 and Inter 700`); }
        const font = new Font(data);
        const text = String(p.text);
        const missing = [...new Set(Array.from(text))].filter(ch => ch !== '\n' && ch !== '\r' && !data.glyphs[ch]);
        if (missing.length) console.error(`${label}: ${p.font} ${p.weight} has no glyph for ${missing.join(' ')}`);
        return center(new TextGeometry(text.replace(/\r\n?/g, '\n'), Object.assign({ font, size: p.text_size }, extrude)));
      }
      case 'svg': {
        const { SVGLoader } = await addon('svg');
        const esc = s => String(s).replace(/[<&"]/g, c => ({ '<': '&lt;', '&': '&amp;', '"': '&quot;' }[c]));
        const data = new SVGLoader().parse(`<svg xmlns="http://www.w3.org/2000/svg"><g transform="scale(1,-1)"><path d="${esc(p.path)}"/></g></svg>`);
        const shapes = data.paths.flatMap(pa => SVGLoader.createShapes(pa));
        if (!shapes.length) throw new Error(`${label}: the SVG path draws nothing`);
        const g = center(new T.ExtrudeGeometry(shapes, extrude));
        const size = g.boundingBox.getSize(new T.Vector3());
        const k = Math.min(sx / Math.max(size.x, 1e-9), sy / Math.max(size.y, 1e-9));
        return g.scale(k, k, 1);
      }
      default: throw new Error(`${label}: unknown shape ${p.shape}`);
    }
  };

  const mapped = (geo, p) => {
    const uv = geo.attributes.uv;
    if (!uv) return geo;
    const r = p.texture_region, rep = vv(p.texture_repeat, [1, 1]), off = vv(p.texture_offset, [0, 0]);
    const region = Array.isArray(r) && r.length === 4, tile = rep[0] !== 1 || rep[1] !== 1 || off[0] !== 0 || off[1] !== 0;
    for (let i = 0; i < uv.count; i++) {
      let u = uv.getX(i), v = uv.getY(i);
      if (region) { u = r[0] + u * (r[2] - r[0]); v = 1 - (r[1] + (1 - v) * (r[3] - r[1])); }
      if (tile) { u = u * rep[0] + off[0]; v = v * rep[1] + off[1]; }
      uv.setXY(i, u, v);
    }
    uv.needsUpdate = true;
    return geo;
  };

  Object.assign(c2v.scene3d, { geometry, mapped });
})();
