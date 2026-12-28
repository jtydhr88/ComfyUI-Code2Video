(() => {
  'use strict';
  const { M4, color, euler } = c2v.scene3d;

  const nodeLocal = (T, n) => {
    if (n.matrix) return new T.Matrix4().fromArray(n.matrix);
    return new T.Matrix4().compose(new T.Vector3(...(n.translation || [0, 0, 0])), new T.Quaternion(...(n.rotation || [0, 0, 0, 1])), new T.Vector3(...(n.scale || [1, 1, 1])));
  };
  const boxOf = (T, m, lo, hi) => new T.Box3(new T.Vector3(...lo), new T.Vector3(...hi)).applyMatrix4(m);
  const gltfInfo = (T, d) => {
    const nodes = d.nodes || [], meshes = d.meshes || [], acc = d.accessors || [], mats = (d.materials || []).map(m => m.name || '');
    const scene = d.scenes ? d.scenes[d.scene || 0] : { nodes: nodes.map((_, i) => i) };
    const parent = new Map(), world = new Map(), order = [];
    const walk = (i, pw, p) => {
      if (world.has(i)) return;
      world.set(i, pw.clone().multiply(nodeLocal(T, nodes[i])));
      parent.set(i, p); order.push(i);
      for (const c of nodes[i].children || []) walk(c, world.get(i), i);
    };
    for (const r of scene.nodes || []) walk(r, M4(T), -1);
    const own = new Map(), prims = new Map();
    for (const i of order) {
      if (nodes[i].mesh === undefined) continue;
      const b = new T.Box3(), ps = [];
      for (const pr of meshes[nodes[i].mesh].primitives || []) {
        const a = pr.attributes && pr.attributes.POSITION !== undefined ? acc[pr.attributes.POSITION] : {};
        ps.push(pr.material);
        if (a.min && a.max) b.union(boxOf(T, world.get(i), a.min, a.max));
      }
      prims.set(i, ps);
      if (!b.isEmpty()) own.set(i, b);
    }
    const sub = new Map();
    for (const i of [...order].reverse()) {
      const b = own.has(i) ? own.get(i).clone() : new T.Box3();
      for (const c of nodes[i].children || []) if (sub.has(c)) b.union(sub.get(c));
      if (!b.isEmpty()) sub.set(i, b);
    }
    const bounds = new T.Box3();
    for (const b of own.values()) bounds.union(b);
    if (bounds.isEmpty()) bounds.set(new T.Vector3(), new T.Vector3());
    return { names: nodes.map(n => n.name || ''), meshNames: new Map([...prims.keys()].map(i => [i, meshes[nodes[i].mesh].name || ''])), mats, defs: d.materials || [], prims, parent, order,
      children: new Map(order.map(i => [i, nodes[i].children || []])), own, sub, bounds, world,
      origin: new Map(order.map(i => [i, new T.Vector3().setFromMatrixPosition(world.get(i))])) };
  };
  const glob = (pat, ...names) => { const re = new RegExp('^' + pat.replace(/[.+^${}()|[\]\\?]/g, '\\$&').replace(/\*/g, '.*') + '$'); return names.some(n => n && re.test(n)); };
  const fitMatrix = (T, inf, fit) => {
    const m = M4(T);
    if (fit > 0) {
      const c = inf.bounds.getCenter(new T.Vector3()), r = inf.bounds.min.distanceTo(inf.bounds.max) / 2, s = fit / Math.max(2 * r, 1e-9);
      m.makeScale(s, s, s).setPosition(c.multiplyScalar(-s));
    }
    return m;
  };
  const partEntries = parts => (Array.isArray(parts) ? parts : []).filter(e => e && typeof e.name === 'string' && e.name);
  const primEntries = (inf, parts) => {
    const entries = partEntries(parts), chain = new Map(), out = new Map();
    for (const i of inf.order) { const p = inf.parent.get(i); chain.set(i, (p !== -1 ? chain.get(p) : []).concat([inf.names[i]])); }
    for (const [i, ps] of inf.prims) ps.forEach((m, j) => {
      const mname = m !== undefined && m !== null && m < inf.mats.length ? inf.mats[m] : '';
      out.set(`${i}:${j}`, [m, Object.assign({}, ...entries.filter(en => glob(en.name, ...chain.get(i), inf.meshNames.get(i) || '', mname)))]);
    });
    return out;
  };
  const partState = (T, inf, parts, explode, fit) => {
    const entries = partEntries(parts);
    const out = { rel: new Map(), mat: new Map() };
    if (!entries.length && !explode) return out;
    const s = fit.elements[0] || 1, mid = inf.bounds.getCenter(new T.Vector3());
    const entry = i => Object.assign({}, ...entries.filter(e => glob(e.name, inf.names[i], inf.meshNames.get(i) || '')));
    const visit = (i, dAnc) => {
      const e = entry(i);
      const ex = explode && inf.own.has(i) ? explode * (e.explode ?? 1) : 0;
      const move = 'position' in e || 'rotation' in e || 'scale' in e;
      let d = dAnc;
      if (move || ex) {
        const c0 = inf.sub.has(i) ? inf.sub.get(i).getCenter(new T.Vector3()) : inf.origin.get(i).clone();
        const c = (e.pivot === 'origin' ? inf.origin.get(i) : c0).clone().applyMatrix4(dAnc);
        const pos = Array.isArray(e.position) && e.position.length === 3 ? e.position.map(Number) : [0, 0, 0];
        const off = new T.Vector3(...pos).divideScalar(s).add(c0.clone().sub(mid).multiplyScalar(ex));
        const r = Array.isArray(e.rotation) && e.rotation.length === 3 ? e.rotation.map(Number) : [0, 0, 0];
        const sc = e.scale ?? 1;
        const a = new T.Matrix4().makeRotationFromQuaternion(euler(T, r[0], r[1], r[2])).scale(new T.Vector3(sc, sc, sc));
        d = new T.Matrix4().makeTranslation(c.x + off.x, c.y + off.y, c.z + off.z).multiply(a).multiply(new T.Matrix4().makeTranslation(-c.x, -c.y, -c.z)).multiply(dAnc);
        const w = inf.world.get(i);
        out.rel.set(i, w.clone().invert().multiply(d).multiply(dAnc.clone().invert()).multiply(w));
      }
      for (const ch of inf.children.get(i) || []) visit(ch, d);
    };
    for (const i of inf.order) if (inf.parent.get(i) === -1) visit(i, M4(T));
    for (const [key, [, e]] of primEntries(inf, entries)) {
      const v = {};
      if (e.visible === false) v.vis = false;
      if (e.opacity != null) v.op = +e.opacity;
      for (const k of ['color', 'tint', 'emissive']) if (e[k]) v[k] = color(T, e[k]);
      if (e.sheen_color) v.sheen_color = color(T, e.sheen_color);
      for (const k of ['clearcoat', 'clearcoat_roughness', 'sheen', 'sheen_roughness', 'anisotropy', 'anisotropy_rotation']) if (e[k] != null) v[k] = +e[k];
      for (const k of ['metalness', 'roughness']) if (e[k] != null) v[k] = +e[k];
      if (Object.keys(v).length) out.mat.set(key, v);
    }
    return out;
  };
  const partBox = (T, inf, name, cur) => {
    for (const i of inf.order) {
      if (!glob(name, inf.names[i], inf.meshNames.get(i) || '') || !cur(i)) continue;
      const m = cur(i).clone().multiply(inf.world.get(i).clone().invert());
      if (inf.sub.has(i)) return inf.sub.get(i).clone().applyMatrix4(m);
      const o = new T.Vector3().setFromMatrixPosition(cur(i));
      return new T.Box3(o, o.clone());
    }
    return null;
  };

  Object.assign(c2v.scene3d, { gltfInfo, fitMatrix, primEntries, partState, partBox });
})();
