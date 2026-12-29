(() => {
  'use strict';
  const U = c2v.util;
  const { DEG, vec } = c2v.scene3d;

  const KEY_FIELDS = ['position', 'target', 'up', 'roll', 'fov', 'near', 'far', 'ortho_height', 'image_circle'];
  const between = (keys, t) => {
    let i = 0;
    while (i < keys.length - 1 && keys[i + 1].t <= t) i++;
    const j = Math.min(i + 1, keys.length - 1), a = keys[i], b = keys[j];
    return [i, j, j === i || t <= a.t ? 0 : U.easingFn(a.easing || 'linear')(U.clamp01((t - a.t) / Math.max(b.t - a.t, 1e-9)))];
  };
  const camState = (T, p, t) => {
    const s = {};
    for (const f of KEY_FIELDS) s[f] = p[f];
    s.quaternion = p.quaternion;
    const keys = Array.isArray(p.keys) ? p.keys.filter(k => k && typeof k.t === 'number') : [];
    if (!keys.length) return s;
    const [i, j, k] = between(keys, t), a = keys[i], b = keys[j];
    for (const f of KEY_FIELDS) {
      if (a[f] != null && b[f] != null) s[f] = U.lerp(a[f], b[f], k);
      else if (a[f] != null) s[f] = a[f];
    }
    if ('quaternion' in a || 'quaternion' in b) {
      const qa = a.quaternion, qb = b.quaternion;
      if (qa && qb) { const q = new T.Quaternion(...qa).normalize().slerp(new T.Quaternion(...qb).normalize(), k); s.quaternion = [q.x, q.y, q.z, q.w]; }
      else s.quaternion = null;
    }
    return s;
  };

  const buildCamera = (T, o, p) => {
    const persp = new T.PerspectiveCamera(50, 1, 0.1, 1000), ortho = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 1000);
    return {
      camera: persp, dof: null, lens: null,
      update(p, tr, t, aspect) {
        const s = camState(T, p, t);
        const cam = p.projection === 'orthographic' ? ortho : persp;
        const pos = vec(s.position, [0, 0, 5]), tgt = vec(s.target, [0, 0, 0]);
        cam.position.set(pos[0] + (tr.x || 0), pos[1] + (tr.y || 0), pos[2] + (tr.z || 0));
        if (Array.isArray(s.quaternion) && s.quaternion.length === 4) cam.quaternion.set(...s.quaternion.map(Number)).normalize();
        else { cam.up.set(...vec(s.up, [0, 1, 0])); cam.lookAt(tgt[0], tgt[1], tgt[2]); }
        const roll = (s.roll || 0) + (tr.rotation || 0);
        if (tr.rotation_y) cam.rotateY(tr.rotation_y * DEG);
        if (tr.rotation_x) cam.rotateX(tr.rotation_x * DEG);
        if (roll) cam.rotateZ(roll * DEG);
        cam.near = s.near; cam.far = s.far;
        const dist = cam.position.distanceTo(new T.Vector3(...tgt));
        this.lens = p.projection === 'fisheye' ? { fov: s.fov * DEG, circle: Math.min(s.image_circle || s.fov, 360) * DEG / 2 } : null;
        if (cam.isPerspectiveCamera) { cam.fov = this.lens ? 90 : s.fov; cam.aspect = aspect; }
        else {
          const hh = s.ortho_height > 0 ? s.ortho_height / 2 : dist * Math.tan(s.fov * DEG / 2);
          cam.left = -hh * aspect; cam.right = hh * aspect; cam.top = hh; cam.bottom = -hh;
        }
        cam.updateProjectionMatrix();
        cam.updateMatrixWorld();
        this.camera = cam;
        this.dof = p.dof ? { focus: p.focus > 0 ? p.focus : dist, aperture: p.aperture, maxblur: p.max_blur } : null;
      },
    };
  };

  Object.assign(c2v.scene3d, { between, buildCamera });
})();
