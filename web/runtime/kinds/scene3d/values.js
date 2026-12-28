(() => {
  'use strict';
  const U = c2v.util;

  const DEG = Math.PI / 180;
  const TR3 = new Set(['x', 'y', 'z', 'rotation', 'rotation_x', 'rotation_y', 'scale', 'opacity']);
  const GEOMETRY = ['size', 'segments', 'tube', 'text', 'font', 'weight', 'text_size', 'depth', 'bevel', 'path', 'radius', 'texture_region', 'texture_repeat', 'texture_offset'];

  const flatten = objects => {
    const out = [];
    const add = (lst, parent, path, top) => (Array.isArray(lst) ? lst : []).forEach((o, i) => {
      if (!o || typeof o !== 'object') return;
      const here = `${path}[${i}]`, k = out.length, raw = o.params || {};
      const own = o.kind === 'group' || o.kind === 'instances' ? Object.assign({}, o, { params: Object.fromEntries(Object.entries(raw).filter(([a]) => a !== 'objects' && a !== 'template')) }) : o;
      const tmpl = o.kind === 'instances' && Array.isArray(raw.template) && raw.template[0] ? raw.template[0] : { kind: 'primitive', params: {} };
      out.push({ o: own, parent, path: here, top: top == null ? i : top, template: tmpl });
      if (o.kind === 'group') add(raw.objects, k, `${here}.params.objects`, out[k].top);
    });
    add(objects, -1, 'objects', null);
    return out;
  };

  const animatedKeys = o => {
    const out = new Set(Object.entries(o.params || {}).filter(([, v]) => U.hasAnim(v)).map(([k]) => k));
    for (const e of o.chain || []) if (e.kind === 'animate') { const pr = String((e.params || {}).property); out.add((pr.startsWith('params.') ? pr.slice(7) : pr).split('.')[0]); }
    return out;
  };
  const geoKey = p => JSON.stringify([...GEOMETRY, 'shape'].map(k => p[k] === undefined ? null : p[k]));

  const M4 = T => new T.Matrix4();
  const vv = (v, d) => (Array.isArray(v) && v.length === d.length ? v.map(Number) : d.slice());

  const evalObject = (o, t, scope) => {
    const params = U.resolveParams(o.params, U.kindDefaults('object3d', o.kind), t, scope);
    const tr = {};
    for (const e of o.chain || []) {
      const ep = e.params || {};
      if (e.kind === 'transform') {
        for (const k in ep) if (TR3.has(k)) tr[k] = U.resolve(ep[k], t, scope);
      } else if (e.kind === 'animate') {
        const prop = String(ep.property), v = U.resolve(ep.value, t, scope);
        if (prop.startsWith('params.')) U.setPath(params, prop.slice(7), v);
        else if (prop.startsWith('transform.')) tr[prop.slice(10)] = v;
        else if (TR3.has(prop)) tr[prop] = v;
        else U.setPath(params, prop, v);
      }
    }
    return { params, tr };
  };

  const color = (T, css, fallback = '#ffffff') => {
    const c = U.parseColor(U.isNone(css) ? fallback : css || fallback) || [255, 255, 255, 1];
    return new T.Color().setRGB(c[0] / 255, c[1] / 255, c[2] / 255, T.SRGBColorSpace);
  };
  const vec = (v, d) => (Array.isArray(v) && v.length === 3 ? v.map(Number) : d);
  const euler = (T, x, y, z) => new T.Quaternion().setFromEuler(new T.Euler(x * DEG, y * DEG, z * DEG));

  const place = (T, obj, p, tr) => {
    const pos = vec(p.position, [0, 0, 0]);
    obj.position.set(pos[0] + (tr.x || 0), pos[1] + (tr.y || 0), pos[2] + (tr.z || 0));
    const q = new T.Quaternion();
    if (Array.isArray(p.quaternion) && p.quaternion.length === 4) q.set(...p.quaternion.map(Number)).normalize();
    const r = vec(p.rotation, [0, 0, 0]);
    q.multiply(euler(T, r[0], r[1], r[2]));
    if (tr.rotation_x || tr.rotation_y || tr.rotation) q.multiply(euler(T, tr.rotation_x || 0, tr.rotation_y || 0, tr.rotation || 0));
    obj.quaternion.copy(q);
    const s = p.scale ?? 1, sx = vec(p.scale_xyz, [1, 1, 1]);
    const ts = tr.scale == null ? [1, 1, 1] : Array.isArray(tr.scale) ? [tr.scale[0], tr.scale[1], 1] : [tr.scale, tr.scale, tr.scale];
    obj.scale.set(s * sx[0] * ts[0], s * sx[1] * ts[1], s * sx[2] * ts[2]);
    const pv = vec(p.pivot, [0, 0, 0]);
    if (pv[0] || pv[1] || pv[2]) {
      const v = new T.Vector3(...pv);
      obj.position.add(v).sub(v.clone().multiply(obj.scale).applyQuaternion(q));
    }
    obj.visible = p.visible !== false;
  };

  const shadows = (T, root, p) => root.traverse(m => { if (m.isMesh) { m.castShadow = !m.userData.c2vTwin && p.cast_shadow !== false; m.receiveShadow = p.receive_shadow !== false; for (const x of [m.material].flat()) x.shadowSide = T.DoubleSide; } });

  Object.assign(c2v.scene3d, { DEG, GEOMETRY, flatten, animatedKeys, geoKey, M4, vv, evalObject, color, vec, euler,
    place, shadows });
})();
