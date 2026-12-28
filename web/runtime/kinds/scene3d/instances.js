(() => {
  'use strict';
  const { DEG, animatedKeys, styledLook, primitiveLook, matcapTexture, styleMesh, regeometry, toonFrame, vv,
    evalObject, color, euler, place, shadows, geometry, mapped, material, setMaterial } = c2v.scene3d;

  const DRAWS = 11, GROW = 0.15;
  const mulberry32 = (seed, n) => {
    const out = new Float64Array(n);
    let a = seed >>> 0;
    for (let i = 0; i < n; i++) {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1) >>> 0;
      t = (t ^ ((t + (Math.imul(t ^ (t >>> 7), t | 61) >>> 0)) >>> 0)) >>> 0;
      out[i] = ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }
    return out;
  };
  const instanceCount = p => {
    if ((p.layout || 'grid') === 'grid') { const g = vv(p.grid, [10, 10, 1]); return Math.max(g[0] | 0, 0) * Math.max(g[1] | 0, 0) * Math.max(g[2] | 0, 0); }
    if (p.layout === 'list') return (p.list || []).filter(e => e && typeof e === 'object').length;
    return Math.max(p.count ?? 100, 0) | 0;
  };
  const instanceLayout = (T, p, t, tmpl) => {
    const n = instanceCount(p), lay = p.layout || 'grid', r = mulberry32(p.seed ?? 1, n * DRAWS);
    const R = (i, k) => r[i * DRAWS + k];
    const items = lay === 'list' ? (p.list || []).filter(e => e && typeof e === 'object') : [];
    const jit = +(p.jitter || 0), pos = [], rot = [], scl = [];
    const g = vv(p.grid, [10, 10, 1]).map(x => Math.max(x | 0, 1)), sp = vv(p.spacing, [1, 1, 1]), size = vv(p.size, [10, 10, 10]);
    for (let i = 0; i < n; i++) {
      let q = [0, 0, 0], e = [0, 0, 0], s = [1, 1, 1];
      if (lay === 'grid') {
        const ix = i % g[0], iy = Math.floor(i / g[0]) % g[1], iz = Math.floor(i / (g[0] * g[1]));
        q = [(ix - (g[0] - 1) / 2) * sp[0], ((g[1] - 1) / 2 - iy) * sp[1], ((g[2] - 1) / 2 - iz) * sp[2]];
        for (let k = 0; k < 3; k++) q[k] += (R(i, k) - 0.5) * jit * sp[k];
      } else if (lay === 'random') q = [0, 1, 2].map(k => (R(i, k) - 0.5) * size[k]);
      else if (lay === 'ring') {
        const a = 2 * Math.PI * i / Math.max(n, 1), rad = size[0] / 2 * (1 + (R(i, 0) - 0.5) * jit);
        q = [Math.cos(a) * rad, (R(i, 1) - 0.5) * jit * size[1], Math.sin(a) * rad];
        e[1] = 90 - a / DEG;
      } else {
        const it = items[i];
        q = vv(it.position, [0, 0, 0]); e = vv(it.rotation, [0, 0, 0]);
        s = Array.isArray(it.scale) ? vv(it.scale, [1, 1, 1]) : [+(it.scale ?? 1), +(it.scale ?? 1), +(it.scale ?? 1)];
      }
      pos.push(q); rot.push(e); scl.push(s);
    }
    const [lo, hi] = vv(p.scale_range, [1, 1]), turn = vv(p.turn, [0, 0, 0]);
    const amp = +(p.wave_amplitude || 0), wk = 2 * Math.PI / Math.max(+(p.wave_length || 4), 1e-3), ww = wk * +(p.wave_speed ?? 1);
    const reveal = p.reveal == null ? 1 : +p.reveal, order = p.reveal_order || 'index', spin = +(p.spin || 0);
    let mean = [0, 0, 0];
    for (let i = 0; i < n; i++) {
      const k = lo + (hi - lo) * R(i, 3);
      scl[i] = scl[i].map(x => x * k);
      for (let a = 0; a < 3; a++) rot[i][a] += (R(i, 4 + a) * 2 - 1) * turn[a];
      if (amp) pos[i][1] += amp * Math.sin(wk * pos[i][0] - ww * t) * Math.cos(0.8 * wk * pos[i][2] + 0.6 * ww * t);
      for (let a = 0; a < 3; a++) mean[a] += pos[i][a] / Math.max(n, 1);
    }
    if (reveal < 1) {
      const dist = pos.map(q => Math.hypot(q[0] - mean[0], q[1] - mean[1], q[2] - mean[2])), dmax = Math.max(...dist, 1e-9);
      for (let i = 0; i < n; i++) {
        const rank = order === 'random' ? R(i, 8) : order === 'center' ? dist[i] / Math.max(dmax, 1e-9) : i / Math.max(n, 1);
        const gg = Math.min(Math.max((reveal - rank * (1 - GROW)) / GROW, 0), 1), f = gg * gg * (3 - 2 * gg);
        scl[i] = scl[i].map(x => x * f);
      }
    }
    const mats = [];
    for (let i = 0; i < n; i++) {
      const q = euler(T, rot[i][0], rot[i][1], rot[i][2]);
      if (spin) {
        const th = R(i, 7) * 2 * Math.PI, z = R(i, 9) * 2 - 1, sq = Math.sqrt(1 - z * z);
        q.multiply(new T.Quaternion().setFromAxisAngle(new T.Vector3(sq * Math.cos(th), sq * Math.sin(th), z), spin * t * DEG));
      }
      mats.push(new T.Matrix4().compose(new T.Vector3(...pos[i]), q, new T.Vector3(...scl[i])).multiply(tmpl));
    }
    const palette = (p.colors || []).filter(c => typeof c === 'string');
    let cols = null;
    if (palette.length || items.some(e => e.color)) {
      const lin = palette.map(c => color(T, c));
      cols = mats.map((_, i) => (i < items.length && items[i].color ? color(T, items[i].color) : lin.length ? lin[Math.min(Math.floor(R(i, 10) * lin.length), lin.length - 1)] : new T.Color(1, 1, 1)));
    }
    let regions = null;
    const tiles = p.tiles;
    if ((Array.isArray(tiles) && tiles.length === 2) || items.some(e => e.region)) {
      regions = mats.map((_, i) => {
        if (Array.isArray(tiles) && tiles.length === 2) { const cx = Math.max(tiles[0] | 0, 1), cy = Math.max(tiles[1] | 0, 1), c = i % cx, rr = Math.floor(i / cx) % cy; return [c / cx, rr / cy, (c + 1) / cx, (rr + 1) / cy]; }
        return [0, 0, 1, 1];
      });
      items.forEach((e, i) => { if (Array.isArray(e.region) && e.region.length === 4) regions[i] = e.region.map(Number); });
    }
    return { mats, cols, regions };
  };
  const mergeInstances = (T, base, lay) => {
    const P = base.attributes.position, N = base.attributes.normal, UV = base.attributes.uv, idx = base.index ? base.index.array : null;
    const v = P.count, n = lay.mats.length, nv = Math.max(n * v, 3);
    const pos = new Float32Array(nv * 3), nrm = new Float32Array(nv * 3), uv = new Float32Array(nv * 2), col = new Float32Array(nv * 3).fill(1);
    const fi = idx ? idx.length : v, index = [];
    const p = new T.Vector3(), nm = new T.Matrix3();
    lay.mats.forEach((m, i) => {
      nm.getNormalMatrix(m);
      const flip = m.determinant() < 0, reg = lay.regions && lay.regions[i], c = lay.cols && lay.cols[i];
      for (let k = 0; k < v; k++) {
        p.fromBufferAttribute(P, k).applyMatrix4(m); pos.set([p.x, p.y, p.z], (i * v + k) * 3);
        p.fromBufferAttribute(N, k).applyMatrix3(nm).normalize(); nrm.set([p.x, p.y, p.z], (i * v + k) * 3);
        let u = UV.getX(k), w = UV.getY(k);
        if (reg) { u = reg[0] + u * (reg[2] - reg[0]); w = 1 - (reg[1] + (1 - w) * (reg[3] - reg[1])); }
        uv.set([u, w], (i * v + k) * 2);
        if (c) col.set([c.r, c.g, c.b], (i * v + k) * 3);
      }
      for (let f = 0; f < fi; f += 3) {
        const a = idx ? idx[f] : f, b = idx ? idx[f + 1] : f + 1, cc = idx ? idx[f + 2] : f + 2, o = i * v;
        if (flip) index.push(o + cc, o + b, o + a); else index.push(o + a, o + b, o + cc);
      }
    });
    if (!n) index.push(0, 1, 2);
    const g = new T.BufferGeometry();
    g.setAttribute('position', new T.BufferAttribute(pos, 3)); g.setAttribute('normal', new T.BufferAttribute(nrm, 3));
    g.setAttribute('uv', new T.BufferAttribute(uv, 2)); g.setAttribute('color', new T.BufferAttribute(col, 3));
    g.setIndex(index);
    g.userData = { at: lay.mats.map(m => new T.Vector3().setFromMatrixPosition(m)), index };
    return g;
  };

  const buildInstances = async (T, f, p, ctx, layerParams, label, scope) => {
    const tp = evalObject(f.template, 0, scope).params;
    const base = mapped(await geometry(T, tp, ctx, layerParams, label), tp);
    const { mat, video, glass } = await material(T, tp, ctx, `${ctx.node.path}#${f.path}.params.template[0]`, [f.template.params, f.template.chain]);
    mat.vertexColors = true;
    const mesh = new T.Mesh(new T.BufferGeometry(), mat);
    const holder = new T.Group();
    holder.add(mesh);
    const outlined = animatedKeys(f.template).has('outline_width'), look = primitiveLook(T, tp, outlined).look;
    const st = styledLook(look) ? styleMesh(T, mesh, look, look.matcap ? await matcapTexture(T, ctx, tp.matcap) : null) : null;
    let key = null;
    const item = {
      holder, mesh, base, tmplParams: tp,
      update(p, tr, t, aspect, shadowSize, inh = 1) {
        place(T, holder, p, tr);
        shadows(T, mesh, p);
        const q = evalObject(f.template, t, scope).params;
        this.tmplParams = q;
        setMaterial(T, mat, glass, q, (p.opacity ?? 1) * (tr.opacity ?? 1) * inh * (q.opacity ?? 1), false);
        if (st) toonFrame(st, primitiveLook(T, q, outlined).vals, aspect);
        const tm = new T.Object3D();
        place(T, tm, q, {});
        tm.updateMatrix();
        const k = JSON.stringify([p, p.wave_amplitude || p.spin ? t : 0, tm.matrix.elements]);
        if (k !== key) {
          key = k;
          mesh.geometry.dispose();
          const lay = instanceLayout(T, p, p.wave_amplitude || p.spin ? t : 0, tm.matrix);
          mesh.geometry = mergeInstances(T, base, lay);
          regeometry(T, st, mesh.geometry, Math.max(lay.mats.length, 1));
        }
        return video ? video.show(t, q) : null;
      },
      sort(camera, cards) {
        if (glass || mat.isShadowMaterial || mat.userData.c2vFixed || !mat.transparent) return;
        mesh.updateWorldMatrix(true, false);
        if (camera.matrixWorldAutoUpdate) camera.updateWorldMatrix(true, false);
        const g = mesh.geometry, { at, index } = g.userData, view = new T.Matrix4().multiplyMatrices(camera.matrixWorldInverse, mesh.matrixWorld);
        const zOf = v => v.clone().applyMatrix4(view).z, z = at.map(zOf), k = index.length / at.length, out = g.index;
        at.map((_, i) => i).sort((a, b) => z[a] - z[b]).forEach((i, n) => { for (let j = 0; j < k; j++) out.array[n * k + j] = index[i * k + j]; });
        out.needsUpdate = true;
        g.computeBoundingSphere();
        if (mat.opacity >= 1) return;
        const v = new T.Vector3(), P = g.attributes.position;
        let near = -Infinity, best = null;
        for (let i = 0; i < P.count; i++) near = Math.max(near, zOf(v.fromBufferAttribute(P, i)));
        for (const c of cards) {
          c.updateWorldMatrix(true, false);
          if (!c.geometry.boundingSphere) c.geometry.computeBoundingSphere();
          const q = c.geometry.boundingSphere.center.clone().applyMatrix4(c.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
          if (q.z < near && q.z >= (best || g.boundingSphere.center.clone().applyMatrix4(view)).z) best = q;
        }
        if (best) g.boundingSphere.set(best.setZ(best.z + 1e-4).applyMatrix4(view.invert()), Infinity);
      },
    };
    return item;
  };

  Object.assign(c2v.scene3d, { instanceLayout, buildInstances });
})();
