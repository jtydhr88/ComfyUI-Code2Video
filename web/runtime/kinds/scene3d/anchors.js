(() => {
  'use strict';
  const { partBox, instanceLayout, vec, place } = c2v.scene3d;

  const boxPoints = (T, s, b) => {
    const n = s.cam.lens ? 5 : 2, at = [...Array(n).keys()].map(k => k / (n - 1)), d = b.getSize(new T.Vector3());
    return at.flatMap(x => at.flatMap(y => at.map(z => new T.Vector3(b.min.x + d.x * x, b.min.y + d.y * y, b.min.z + d.z * z))));
  };
  const pointsOf = (T, s, i) => {
    const it = s.items[i], kind = it.obj.kind;
    it.holder && it.holder.updateMatrixWorld(true);
    const W = it.holder ? it.holder.matrixWorld : null;
    const corners = b => boxPoints(T, s, b);
    if (kind === 'group') return s.items.flatMap((c, j) => (c.flat && c.flat.parent === i ? pointsOf(T, s, j) : []));
    if (kind === 'model') return it.inf ? corners(it.inf.bounds).map(v => v.applyMatrix4(it.fit).applyMatrix4(W)) : [];
    if (kind === 'instances') {
      const b = (it.base.computeBoundingBox(), it.base.boundingBox);
      const tm = new T.Object3D();
      place(T, tm, it.tmplParams, {});
      tm.updateMatrix();
      const p = it.params, lay = instanceLayout(T, p, p.wave_amplitude || p.spin ? s.t : 0, tm.matrix);
      return lay.mats.flatMap(m => corners(b).map(v => v.applyMatrix4(m).applyMatrix4(W)));
    }
    if (kind === 'primitive') { it.mesh.geometry.computeBoundingBox(); return corners(it.mesh.geometry.boundingBox).map(v => v.applyMatrix4(W)); }
    if (kind === 'emitter') {
      const p = it.params, k = { point: [0, 0, 0], disc: [1, 0, 1] }[p.shape] || [1, 1, 1];
      const e = new T.Vector3(...vec(p.extent, [1, 1, 1]).map((x, j) => x / 2 * k[j]));
      return corners(new T.Box3(e.clone().negate(), e)).map(v => v.applyMatrix4(W));
    }
    return [];
  };
  const anchorPoints = (T, s, name) => {
    const [base, at] = name.split('@');
    const [obj, part] = [base.split('/')[0], base.split('/').slice(1).join('/')];
    const i = s.items.findIndex(it => it.params && it.params.name === obj);
    if (i < 0) return null;
    const it = s.items[i];
    if (at !== undefined) return { i, at: true, pts: [new T.Vector3(...at.replace(/;/g, ',').split(',').map(Number).slice(0, 3)).applyMatrix4(it.holder.matrixWorld)] };
    if (part) {
      const b = it.inf ? partBox(T, it.inf, part, it.node) : null;
      if (!b) return null;
      return { i, pts: boxPoints(T, s, b).map(v => v.applyMatrix4(it.fit).applyMatrix4(it.holder.matrixWorld)) };
    }
    return { i, pts: pointsOf(T, s, i) };
  };

  Object.assign(c2v.scene3d, { anchorPoints });
})();
