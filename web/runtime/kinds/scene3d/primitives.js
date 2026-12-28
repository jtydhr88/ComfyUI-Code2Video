(() => {
  'use strict';
  const { GEOMETRY, animatedKeys, geoKey, styledLook, primitiveLook, matcapTexture, styleMesh, outlineHull,
    regeometry, toonFrame, place, shadows, geometry, mapped, material, setMaterial } = c2v.scene3d;

  const buildPrimitive = async (T, o, p, ctx, layerParams, label, key) => {
    let geo = mapped(await geometry(T, p, ctx, layerParams, label), p);
    const { mat, video, glass } = await material(T, p, ctx, key, [o.params, o.chain]);
    const mesh = new T.Mesh(geo, mat);
    const holder = new T.Group();
    holder.add(mesh);
    const dynamic = [...animatedKeys(o)].some(k => GEOMETRY.includes(k));
    const outlined = animatedKeys(o).has('outline_width'), look = primitiveLook(T, p, outlined).look;
    const st = styledLook(look) ? styleMesh(T, mesh, look, look.matcap ? await matcapTexture(T, ctx, p.matcap) : null) : null;
    if (st) outlineHull(T, [[st]]);
    let gk = geoKey(p);
    return {
      holder, mesh,
      update(p, tr, t, aspect, shadowSize, inh = 1) {
        place(T, holder, p, tr);
        shadows(T, mesh, p);
        setMaterial(T, mesh.material, glass, p, (p.opacity ?? 1) * (tr.opacity ?? 1) * inh, false);
        if (st) toonFrame(st, primitiveLook(T, p, outlined).vals, aspect);
        const pending = [];
        if (dynamic && geoKey(p) !== gk) {
          const k = geoKey(p);
          pending.push(geometry(T, p, ctx, layerParams, label).then(g => {
            mesh.geometry.dispose(); mesh.geometry = mapped(g, p); gk = k;
            regeometry(T, st, mesh.geometry);
          }));
        }
        if (video) pending.push(video.show(t, p));
        return pending.length ? Promise.all(pending) : null;
      },
    };
  };

  const buildGroup = T => {
    const holder = new T.Group();
    return { holder, acc: 1, update(p, tr, t, aspect, shadowSize, inh = 1) { place(T, holder, p, tr); this.acc = inh * (p.opacity ?? 1) * (tr.opacity ?? 1); } };
  };

  Object.assign(c2v.scene3d, { buildPrimitive, buildGroup });
})();
