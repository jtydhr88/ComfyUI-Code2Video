(() => {
  'use strict';
  const { addon, animatedKeys, M4, gltfInfo, fitMatrix, partState, styledLook, modelLooks, matcapTexture, styleMesh,
    outlineHull, toonFrame, color, place, shadows, coated, coat, coatOf, physical } = c2v.scene3d;

  const MODEL_LOADERS = { glb: 'gltf', gltf: 'gltf', fbx: 'fbx', obj: 'obj', stl: 'stl', ply: 'ply' };
  const loadModel = async (T, ref, url, label) => {
    const ext = ((ref.match(/\.([A-Za-z0-9]+)$/) || [])[1] || '').toLowerCase();
    const which = MODEL_LOADERS[ext];
    if (!which) throw new Error(`${label}: unsupported model file type .${ext}`);
    const mod = await addon(which);
    if (which === 'gltf') { const g = await new mod.GLTFLoader().loadAsync(url); return { root: g.scene, clips: g.animations || [], parser: g.parser }; }
    if (which === 'fbx') { const o = await new mod.FBXLoader().loadAsync(url); return { root: o, clips: o.animations || [] }; }
    if (which === 'obj') return { root: await new mod.OBJLoader().loadAsync(url), clips: [] };
    const geo = await new (which === 'stl' ? mod.STLLoader : mod.PLYLoader)().loadAsync(url);
    if (!geo.hasAttribute('normal')) geo.computeVertexNormals();
    const mat = new T.MeshStandardMaterial({ color: 0xcccccc, roughness: 0.6, vertexColors: geo.hasAttribute('color') });
    return { root: new T.Mesh(geo, mat), clips: [] };
  };

  const buildModel = async (T, o, p, ctx, label) => {
    const { root, clips, parser } = await loadModel(T, p.src, ctx.media(p.src), label);
    const inf = parser ? gltfInfo(T, parser.json) : null;
    const nodes = new Map(), prims = new Map(), base = new Map();
    if (parser) {
      root.traverse(obj => {
        const a = parser.associations.get(obj);
        if (!a || a.nodes === undefined) return;
        nodes.set(a.nodes, obj);
        base.set(a.nodes, { p: obj.position.clone(), q: obj.quaternion.clone(), s: obj.scale.clone() });
        if (obj.isMesh) { prims.set(`${a.nodes}:0`, obj); return; }
        for (const c of obj.children) {
          const b = parser.associations.get(c);
          if (c.isMesh && b && b.nodes === undefined && b.primitives !== undefined) prims.set(`${a.nodes}:${b.primitives}`, c);
        }
      });
    }
    const holder = new T.Group(), inner = new T.Group();
    inner.add(root);
    holder.add(inner);
    if (p.fit > 0) {
      const sphere = new T.Box3().setFromObject(root).getBoundingSphere(new T.Sphere());
      const s = p.fit / Math.max(2 * sphere.radius, 1e-9);
      inner.scale.setScalar(s);
      inner.position.copy(sphere.center).multiplyScalar(-s);
    }
    const mats = [], coats = coated([(o.params || {}).parts, o.chain]);
    root.traverse(m => {
      if (!m.isMesh) return;
      if (m.isSkinnedMesh) m.frustumCulled = false;
      const clone = mm => { const c = coats ? physical(T, mm) : mm.clone(); c.userData.base = { coat: coats && c.isMeshPhysicalMaterial ? coatOf(T, c) : null, color: c.color ? c.color.clone() : null, metalness: c.metalness, roughness: c.roughness, opacity: c.opacity, transparent: c.transparent }; mats.push(c); return c; };
      m.material = Array.isArray(m.material) ? m.material.map(clone) : clone(m.material);
    });
    const outlined = animatedKeys(o).has('outline_width'), styled = new Map(), meshes = [];
    root.traverse(m => { if (m.isMesh) meshes.push(m); });
    const looks = [...modelLooks(T, p, inf, outlined)].filter(([, l]) => styledLook(l.look));
    const tex = looks.some(([, l]) => l.look.matcap) ? await matcapTexture(T, ctx, p.matcap) : null;
    for (const [key, l] of looks) for (const m of key === '*' ? meshes : prims.has(key) ? [prims.get(key)] : []) {
      const old = m.material, st = styleMesh(T, m, l.look, tex);
      if (!st) continue;
      if (old !== m.material) mats[mats.indexOf(old)] = m.material;
      styled.set(key, [...(styled.get(key) || []), st]);
    }
    const solids = new Map();
    for (const [key, sts] of styled) for (const st of sts) { const k = key === '*' ? st : key.split(':')[0]; solids.set(k, [...(solids.get(k) || []), st]); }
    outlineHull(T, [...solids.values()]);
    let mixer = null;
    const actions = [p.animation, p.animation2].map(a => {
      const name = String(a || '').trim();
      if (!name) return null;
      const clip = /^\d+$/.test(name) ? clips[+name] : T.AnimationClip.findByName(clips, name);
      if (!clip) throw new Error(`${label}: no animation clip ${JSON.stringify(name)}; the file has ${clips.length ? clips.map((c, i) => `${i}: ${c.name}`).join(', ') : 'none'}`);
      mixer = mixer || new T.AnimationMixer(root);
      return mixer.clipAction(clip).setLoop(T.LoopRepeat, Infinity).play();
    });
    const fit = inf ? fitMatrix(T, inf, p.fit) : M4(T);
    let touched = new Set();
    const item = {
      holder, clips, inf, fit, parts: null,
      node: i => nodes.has(i) ? root.matrixWorld.clone().invert().multiply(nodes.get(i).matrixWorld) : null,
      update(p, tr, t, aspect, shadowSize, inh = 1) {
        place(T, holder, p, tr);
        shadows(T, root, p);
        for (const i of touched) { const b = base.get(i), n = nodes.get(i); n.position.copy(b.p); n.quaternion.copy(b.q); n.scale.copy(b.s); }
        touched = new Set();
        if (mixer) {
          const mix = p.animation2 ? Math.min(Math.max(+p.animation_mix || 0, 0), 1) : 0;
          actions.forEach((a, k) => {
            if (!a) return;
            const d = a.getClip().duration;
            let ct = k ? p.animation2_offset + t * p.animation_speed : p.animation_time >= 0 ? p.animation_time : p.animation_offset + t * p.animation_speed;
            if (d > 0) ct = p.animation_loop ? ((ct % d) + d) % d : Math.min(Math.max(ct, 0), d - 1e-5);
            a.time = ct;
            a.setEffectiveWeight(k ? mix : 1 - mix);
          });
          mixer.update(0);
        }
        const tint = p.tint ? color(T, p.tint) : null;
        const op = (p.opacity ?? 1) * (tr.opacity ?? 1) * inh;
        const ps = inf ? partState(T, inf, p.parts, +(p.explode || 0), fit) : null;
        this.parts = ps;
        for (const m of mats) {
          const b = m.userData.base;
          if (b.color) { m.color.copy(b.color); if (tint) m.color.multiply(tint); }
          if (b.metalness != null) m.metalness = Math.min(b.metalness * p.metalness, 1);
          if (b.roughness != null) m.roughness = Math.min(b.roughness * p.roughness, 1);
          m.opacity = b.opacity * op;
          const transparent = b.transparent || op < 1;
          if (m.transparent !== transparent && !m.userData.c2vFixed) { m.transparent = transparent; m.needsUpdate = true; }
          if (m.wireframe !== !!p.wireframe) m.wireframe = !!p.wireframe;
        }
        for (const m of prims.values()) m.visible = true;
        if (!ps) return this.toon(p, aspect);
        for (const [i, rel] of ps.rel) {
          const n = nodes.get(i);
          if (!n) continue;
          n.updateMatrix();
          n.matrix.clone().multiply(rel).decompose(n.position, n.quaternion, n.scale);
          touched.add(i);
        }
        for (const [k, v] of ps.mat) {
          const mesh = prims.get(k);
          if (!mesh) continue;
          if (v.vis === false) { mesh.visible = false; continue; }
          for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
            const b = m.userData.base;
            if (!b) continue;
            if (b.color) {
              m.color.copy(v.color || b.color);
              if (v.tint) m.color.multiply(v.tint); else if (tint && v.color) m.color.multiply(tint);
            }
            if (v.op != null) { m.opacity = b.opacity * op * v.op; const tr2 = b.transparent || m.opacity < 1; if (m.transparent !== tr2 && !m.userData.c2vFixed) { m.transparent = tr2; m.needsUpdate = true; } }
            if (b.coat) coat(T, m, { ...b.coat, ...v });
            if (v.emissive && m.emissive) m.emissive.copy(v.emissive);
            if (b.metalness != null && v.metalness != null) m.metalness = v.metalness;
            if (b.roughness != null && v.roughness != null) m.roughness = v.roughness;
          }
        }
        return this.toon(p, aspect);
      },
      toon(p, aspect) {
        if (!styled.size) return null;
        const lv = modelLooks(T, p, inf, outlined);
        for (const [key, sts] of styled) for (const st of sts) if (lv.has(key)) toonFrame(st, lv.get(key).vals, aspect);
        return null;
      },
    };
    return item;
  };

  Object.assign(c2v.scene3d, { buildModel });
})();
