(() => {
  'use strict';
  const U = c2v.util;
  const { DEG, addon, three, lensModule, lensU, flatten, evalObject, color, buildModel, buildPrimitive, buildGroup,
    buildInstances, buildEmitter, emitted, cover, buildCamera, buildLights, defaultRig, BOKEH_MAIN, AIR_FRAG, AO_RAW,
    AO_APPLY, SPARK_VERT, SPARK_FRAG, SPARK_MIX, BRIGHT, DOWN, BLUR, MIX, bloomPlan, airOf, anchorPoints } = c2v.scene3d;

  const live = new Set();
  let s3Lens = null;
  const KINDS = new Set(['model', 'primitive', 'camera', 'lights', 'group', 'instances', 'emitter']);
  const sprites = (T, item, t, cam, W, H, scale, fog) => {
    const p = item.params, em = emitted(T, p, t), rows = [];
    if (!em.pos.length || !(item.op > 0)) return rows;
    const M = item.holder.matrixWorld, view = cam.camera.matrixWorldInverse, c = cam.camera;
    const sc = Math.cbrt(Math.abs(M.determinant()));
    em.pos.forEach((x, i) => {
      const v = new T.Vector3(...x).applyMatrix4(M).applyMatrix4(view), at = cam.lens && s3Lens.project(cam.lens, v, W, H), dist = at ? at.dist : -v.z;
      const ppu = at ? H / cam.lens.fov / Math.max(dist, 1e-9) : c.isOrthographicCamera ? H / (2 * c.top) : H / (2 * Math.tan(c.fov * DEG / 2)) / Math.max(dist, 1e-9);
      const cx = at ? at.x : W / 2 + v.x * ppu, cy = at ? at.y : H / 2 - v.y * ppu, rw = em.diam[i] / 2 * sc, rad = Math.max(rw * ppu, p.min_size * H / 2);
      const coc = cam.dof ? 0.4 * W * Math.abs(Math.min(Math.max((cam.dof.focus - dist) * cam.dof.aperture, -cam.dof.maxblur), cam.dof.maxblur)) : 0;
      const reff = Math.max(Math.sqrt(rad * rad + coc * coc), 0.75 * scale);
      let k = item.op * (rad / reff) ** 2 * cover(1 - p.softness) / cover(1 - 2 * scale / Math.max(2 * reff, scale) - p.softness);
      if (fog) k *= 1 - Math.min(Math.max((dist - fog.near) / Math.max(fog.far - fog.near, 1e-5), 0), 1);
      const col = em.col[i].map(q => q * k);
      if (!(dist > c.near && dist < c.far && cx + reff > 0 && cx - reff < W && cy + reff > 0 && cy - reff < H && Math.max(...col) > 0)) return;
      rows.push([cx, cy, reff, dist, rw, p.softness, 2 * scale / Math.max(2 * reff, scale), 0, col[0], col[1], col[2], 0]);
    });
    return rows;
  };

  const TONE = { none: 'NoToneMapping', linear: 'LinearToneMapping', reinhard: 'ReinhardToneMapping', cineon: 'CineonToneMapping', aces: 'ACESFilmicToneMapping', agx: 'AgXToneMapping', neutral: 'NeutralToneMapping' };
  const SHADOW = { basic: 'BasicShadowMap', pcf: 'PCFShadowMap', vsm: 'VSMShadowMap' };

  const sweep = () => {
    for (const s of live) {
      if (s.el.isConnected) continue;
      live.delete(s);
      if (s.composer) s.composer.dispose();
      s.renderer.dispose();
      s.renderer.forceContextLoss();
    }
  };

  const pixelSize = (p, ctx) => [Math.max(1, Math.round(p.width * ctx.W)), Math.max(1, Math.round(p.height * ctx.H))];
  const hidden = o => { for (let x = o; x; x = x.parent) if (!x.visible) return true; return false; };

  c2v.registerLayer('scene3d', {
    raw: ['objects', 'typefaces'],
    steady: ['camera'],
    create(el) {
      el._canvas = document.createElement('canvas');
      el._canvas.style.cssText = 'display:block;width:100%;height:100%';
      el.appendChild(el._canvas);
    },
    async load(el, p, ctx) {
      const label = `3d scene layer ${ctx.node.path}`;
      try {
        sweep();
        const T = await three();
        const renderer = new T.WebGLRenderer({ canvas: el._canvas, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: !!p.antialias, powerPreference: 'high-performance' });
        const setClear = renderer.setClearColor.bind(renderer);
        renderer.setClearColor = (c, a) => (c === 0xffffff && a === 0.5 ? setClear(0x000000, 0) : setClear(c, a));
        renderer.setPixelRatio(p.supersample);
        renderer.outputColorSpace = T.SRGBColorSpace;
        renderer.toneMapping = T[TONE[p.tone_mapping]] ?? T.NoToneMapping;
        renderer.shadowMap.enabled = p.shadows !== 'off';
        if (SHADOW[p.shadows]) renderer.shadowMap.type = T[SHADOW[p.shadows]];
        const scene = new T.Scene();
        const s = { el, renderer, scene, T, items: [], cameras: [], lights: [], composer: null, label, antialias: !!p.antialias };
        live.add(s);
        const flat = flatten(p.objects);
        if (flat.some(f => f.o.kind === 'camera' && (f.o.params || {}).projection === 'fisheye')) s3Lens = await lensModule();
        for (const f of flat) {
          const o = f.o;
          const ol = `${label} ${f.path} (${o && o.kind})`;
          if (!KINDS.has(o.kind)) throw new Error(`${ol}: unknown 3D object kind`);
          if (f.parent >= 0 && (o.kind === 'camera' || o.kind === 'lights')) throw new Error(`${ol}: cameras and lights belong in the scene, not in a 3D group`);
          const p0 = evalObject(o, 0, ctx.scope).params;
          let item;
          if (o.kind === 'model') item = await buildModel(T, o, p0, ctx, ol);
          else if (o.kind === 'primitive') item = await buildPrimitive(T, o, p0, ctx, p, ol, `${ctx.node.path}#${f.path}`);
          else if (o.kind === 'instances') item = await buildInstances(T, f, p0, ctx, p, ol, ctx.scope);
          else if (o.kind === 'group') item = buildGroup(T);
          else if (o.kind === 'emitter') item = buildEmitter(T);
          else if (o.kind === 'camera') { item = buildCamera(T, o, p0); s.cameras.push(item); }
          else { item = await buildLights(T, o, p0, ctx, scene); s.lights.push(item); item.prepareEnv(renderer); }
          item.obj = o;
          item.flat = f;
          if (item.holder) (f.parent >= 0 ? s.items[f.parent].holder : scene).add(item.holder);
          s.items.push(item);
        }
        if (!s.lights.length) scene.add(defaultRig(T));
        if (!s.cameras.length) { const c = buildCamera(T, null, null); c.obj = { v: 1, kind: 'camera', params: {} }; s.cameras.push(c); s.items.push(c); }
        el._s = s;
      } catch (e) {
        const err = new Error(e.message.startsWith(label) ? e.message : `${label}: ${e.message}`);
        console.error(err.message);
        throw err;
      }
    },
    update(el, p, ctx) {
      const s = el._s, { T, renderer, scene } = s;
      const [w, h] = pixelSize(p, ctx);
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const size = renderer.getSize(new T.Vector2());
      if (size.x !== w || size.y !== h) renderer.setSize(w, h, false);
      const t = Math.max(ctx.t, 0), aspect = w / h;
      s.t = t;
      const pending = [];
      for (const item of s.items) {
        const { params, tr } = evalObject(item.obj, t, ctx.scope);
        item.params = params;
        const par = item.flat && item.flat.parent >= 0 ? s.items[item.flat.parent] : null;
        for (const k of ['cast_shadow', 'receive_shadow']) if (par && par.params[k] === false) params[k] = false;
        const r = item.update(params, tr, t, aspect, p.shadow_map_size, par ? par.acc : 1);
        if (item.acc === undefined) item.acc = 1;
        if (r && r.then) pending.push(r);
      }
      const cam = s.cameras[Math.min(Math.max(Math.round(p.camera) || 0, 0), s.cameras.length - 1)];
      s.cam = cam;
      const cards = s.items.filter(it => it.mesh && it.mesh.material.transparent && it.mesh.material.depthWrite && it.mesh.material.opacity >= 1 && it.holder.visible).map(it => it.mesh);
      s.cards = cards;
      for (const item of s.items) if (item.sort) item.sort(cam.camera, cards);
      s.clear = p.background ? color(T, p.background) : null;
      renderer.setClearColor(s.clear || 0x000000, p.background ? (U.parseColor(p.background) || [0, 0, 0, 1])[3] : 0);
      renderer.toneMappingExposure = p.exposure;
      const air = airOf(T, s, p);
      const ao = p.ambient_occlusion > 0 && p.ao_radius > 0 ? { strength: Math.min(p.ambient_occlusion, 1), radius: p.ao_radius } : null;
      const bloom = p.bloom > 0 && p.bloom_radius > 0 ? { strength: p.bloom, threshold: p.bloom_threshold, radius: p.bloom_radius } : null;
      const glow = bloom || s.items.some(it => it.emitter);
      const draw = () => (cam.lens || cam.dof || air || ao || glow ? this.drawPost(s, cam, air, ao, bloom) : renderer.render(scene, cam.camera));
      if (pending.length) return Promise.all(pending).then(draw);
      return draw() || null;
    },
    anchor(el, name) {
      const s = el._s;
      if (!s || !s.cam) return null;
      const T = s.T, cam = s.cam.camera;
      scene3dWorld(s);
      const a = anchorPoints(T, s, name);
      if (!a || !a.pts.length) return null;
      const rect = el._canvas.getBoundingClientRect();
      const view = cam.matrixWorldInverse;
      const lens = s.cam.lens, seen = v => s3Lens.project(lens, v.clone().applyMatrix4(view), rect.width, rect.height);
      const front = lens ? a.pts : a.pts.filter(v => v.clone().applyMatrix4(view).z < 0);
      if (!front.length) return null;
      const xy = front.map(v => { if (lens) { const q = seen(v); return [rect.left + q.x, rect.top + q.y]; } const q = v.clone().project(cam); return [rect.left + (q.x + 1) / 2 * rect.width, rect.top + (1 - q.y) / 2 * rect.height]; });
      const xs = xy.map(q => q[0]), ys = xy.map(q => q[1]);
      const r = new DOMRect(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
      const c = a.pts.reduce((m, v) => m.add(v), new T.Vector3()).divideScalar(a.pts.length);
      const q = c.clone().project(cam), vz = -c.clone().applyMatrix4(view).z;
      if (lens) { const p = seen(c); q.set(p.x / rect.width * 2 - 1, 1 - p.y / rect.height * 2, 0); }
      let vis = (lens ? s3Lens.lit(lens, (q.x + 1) / 2 * rect.width, (1 - q.y) / 2 * rect.height, rect.width, rect.height) : vz > 0) && Math.abs(q.x) <= 1 && Math.abs(q.y) <= 1 ? 1 : 0;
      if (vis) {
        const rc = new T.Raycaster();
        rc.setFromCamera(new T.Vector2(q.x, q.y), cam);
        if (lens) rc.ray.direction.copy(c).sub(rc.ray.origin).normalize();
        const hit = rc.intersectObjects(s.scene.children, true).find(hh => hh.object.isMesh && !hidden(hh.object) && hh.object.material && hh.object.material.depthWrite !== false && !hh.object.material.isShadowMaterial);
        if (hit) {
          const top = s.items.find(it => it.flat && it.flat.parent === -1 && it.flat.top === s.items[a.i].flat.top);
          let own = false;
          for (let x = hit.object; x; x = x.parent) if (top && x === top.holder) own = true;
          const dist = c.distanceTo(rc.ray.origin);
          if (!(own && !a.at) && hit.distance < dist * (1 - 1e-3) - 1e-3) vis = 0;
        }
      }
      r.visible = vis;
      return r;
    },
    distance(el, name) {
      const s = el._s;
      if (!s || !s.cam) return null;
      scene3dWorld(s);
      const a = anchorPoints(s.T, s, name);
      if (!a || !a.pts.length) return null;
      const c = a.pts.reduce((m, v) => m.add(v), new s.T.Vector3()).divideScalar(a.pts.length);
      return c.distanceTo(new s.T.Vector3().setFromMatrixPosition(s.cam.camera.matrixWorld));
    },
    drawPost(s, cam, air, ao, bloom) {
      return (s.postReady || (s.postReady = Promise.all(['composer', 'renderPass', 'bokeh', 'output', 'pass'].map(addon)).then(([c, r, b, o, ps]) => {
        const { T, renderer, scene } = s;
        const target = new T.WebGLRenderTarget(1, 1, { type: T.HalfFloatType, samples: s.antialias ? 4 : 0 });
        target.depthTexture = new T.DepthTexture(1, 1);
        const composer = new c.EffectComposer(renderer, target);
        composer.renderTarget2.depthTexture = new T.DepthTexture(1, 1);
        const rp = new r.RenderPass(scene, cam.camera);
        const beauty = rp.render.bind(rp);
        rp.render = (...a) => {
          const bg = scene.background;
          if (!bg && s.clear && !(s.cam.lens && s.lensDraw.encoded)) scene.background = s.clear;
          if (s.cam.lens) s.depth = lens.draw(renderer, scene, s.cam.camera, s.cam.lens, a[2], s.lensDraw);
          else { beauty(...a); s.depth = a[2].depthTexture; }
          scene.background = bg;
        };
        const lens = s3Lens && s3Lens.create(T, ps, s.antialias, lensU(T));
        const airMat = new T.ShaderMaterial({ uniforms: { lens: { value: new T.Vector3() }, tColor: { value: null }, tDepth: { value: null }, invProj: { value: new T.Matrix4() }, cam: { value: new T.Matrix4() },
          fog: { value: new T.Vector4() }, fogRange: { value: new T.Vector4() }, vpos: { value: [0, 1, 2, 3].map(() => new T.Vector4()) }, vdir: { value: [0, 1, 2, 3].map(() => new T.Vector4()) },
          vcol: { value: [0, 1, 2, 3].map(() => new T.Vector4()) }, vrange: { value: [0, 1, 2, 3].map(() => new T.Vector4()) }, n: { value: 0 } },
        vertexShader: 'varying vec2 vUv;\nvoid main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 ); }', fragmentShader: AIR_FRAG,
        blending: T.NoBlending, depthTest: false, depthWrite: false });
        const quad = new ps.FullScreenQuad(airMat);
        const airPass = new ps.Pass();
        airPass.render = (rr, writeBuffer, readBuffer) => {
          airMat.uniforms.tColor.value = readBuffer.texture;
          airMat.uniforms.tDepth.value = s.depth;
          rr.setRenderTarget(writeBuffer);
          quad.render(rr);
        };
        const vert = 'varying vec2 vUv;\nvoid main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 ); }';
        const aoU = { lens: airMat.uniforms.lens, tDepth: { value: null }, invProj: { value: new T.Matrix4() }, radius: { value: 0 }, strength: { value: 0 }, pscale: { value: 0 }, maxpx: { value: 0 } };
        const aoMat = (frag, extra, defines) => new T.ShaderMaterial({ uniforms: { ...aoU, ...extra }, defines, vertexShader: vert, fragmentShader: frag,
          blending: T.NoBlending, depthTest: false, depthWrite: false });
        const aoRaw = aoMat(AO_RAW, {}, { PERSP: 1 }), aoApply = aoMat(AO_APPLY, { tColor: { value: null }, tAo: { value: null } });
        const aoTarget = new T.WebGLRenderTarget(1, 1, { type: T.HalfFloatType, format: T.RedFormat });
        const rawQuad = new ps.FullScreenQuad(aoRaw), applyQuad = new ps.FullScreenQuad(aoApply);
        const aoPass = new ps.Pass();
        aoPass.setSize = (w, h) => aoTarget.setSize(w, h);
        aoPass.render = (rr, writeBuffer, readBuffer) => {
          aoU.tDepth.value = s.depth;
          rr.setRenderTarget(aoTarget);
          rawQuad.render(rr);
          aoApply.uniforms.tColor.value = readBuffer.texture;
          aoApply.uniforms.tAo.value = aoTarget.texture;
          rr.setRenderTarget(writeBuffer);
          applyQuad.render(rr);
        };
        const bokeh = new b.BokehPass(scene, cam.camera, {});
        bokeh._renderTargetDepth.texture.type = T.FloatType;
        bokeh.materialBokeh.fragmentShader = bokeh.materialBokeh.fragmentShader.replace(/void main\(\) \{[\s\S]*\}\s*$/, BOKEH_MAIN);
        bokeh.materialBokeh.needsUpdate = true;
        const bokehDepth = bokeh.uniforms.tDepth.value, nothing = new T.Scene(), defocus = bokeh.render.bind(bokeh);
        bokeh.render = (...a) => {
          bokeh.scene = s.cam.lens ? nothing : scene;
          bokeh.uniforms.tDepth.value = s.cam.lens ? s.depth : bokehDepth;
          defocus(...a);
        };
        const out = new o.OutputPass();
        out.material.fragmentShader = out.material.fragmentShader
          .replace('gl_FragColor = texture2D( tDiffuse, vUv );', 'gl_FragColor = texture2D( tDiffuse, vUv );\n\tif ( gl_FragColor.a > 0.0 ) gl_FragColor.rgb /= gl_FragColor.a;')
          .replace(/\}\s*$/, '\tgl_FragColor.rgb *= gl_FragColor.a;\n}');
        const quadMat = (frag, uniforms, blending = T.NoBlending) => new T.ShaderMaterial({ uniforms, vertexShader: vert, fragmentShader: frag, blending, depthTest: false, depthWrite: false });
        const half = (w, h) => new T.WebGLRenderTarget(w, h, { type: T.HalfFloatType, depthBuffer: false });
        const sparkGeo = new T.InstancedBufferGeometry();
        sparkGeo.setIndex([0, 1, 2, 2, 1, 3]);
        sparkGeo.setAttribute('corner', new T.BufferAttribute(new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), 2));
        const sparkMat = new T.RawShaderMaterial({ glslVersion: T.GLSL3, vertexShader: SPARK_VERT, fragmentShader: SPARK_FRAG,
          uniforms: { size: { value: new T.Vector2() }, tDepth: { value: null }, cam: { value: new T.Vector4() } },
          side: T.DoubleSide, transparent: true, depthTest: false, depthWrite: false, blending: T.CustomBlending,
          blendEquation: T.AddEquation, blendSrc: T.OneFactor, blendDst: T.OneFactor,
          blendEquationAlpha: T.AddEquation, blendSrcAlpha: T.OneMinusDstAlphaFactor, blendDstAlpha: T.OneFactor });
        const sparkMesh = new T.Mesh(sparkGeo, sparkMat);
        sparkMesh.frustumCulled = false;
        const sparkScene = new T.Scene(), sparkCam = new T.Camera();
        sparkScene.add(sparkMesh);
        const sparkTarget = half(1, 1);
        const sparkMix = new ps.FullScreenQuad(quadMat(SPARK_MIX, { tColor: { value: null }, tSparks: { value: sparkTarget.texture } }));
        const sparkPass = new ps.Pass();
        sparkPass.setSize = (w, h) => sparkTarget.setSize(w, h);
        let room = 0;
        sparkPass.render = (rr, writeBuffer, readBuffer) => {
          const rows = s.sparks, n = rows.length;
          if (n > room) {
            room = Math.max(n, room * 2, 1024);
            sparkGeo.dispose();
            for (const name of ['a0', 'a1', 'a2']) sparkGeo.setAttribute(name, new T.InstancedBufferAttribute(new Float32Array(room * 4), 4).setUsage(T.DynamicDrawUsage));
          }
          [0, 1, 2].forEach(j => {
            const at = sparkGeo.getAttribute(`a${j}`);
            rows.forEach((r, i) => at.array.set(r.slice(j * 4, j * 4 + 4), i * 4));
            at.addUpdateRange(0, n * 4);
            at.needsUpdate = true;
          });
          sparkGeo.instanceCount = n;
          sparkMat.uniforms.tDepth.value = s.depth;
          sparkMat.uniforms.size.value.set(sparkTarget.width, sparkTarget.height);
          const c = s.cam.camera;
          sparkMat.uniforms.cam.value.set(c.near, c.far, c.isPerspectiveCamera ? 1 : 0, 0);
          const clear = rr.getClearColor(new T.Color()), alpha = rr.getClearAlpha();
          rr.setRenderTarget(sparkTarget);
          rr.setClearColor(0x000000, 0);
          rr.clear(true, false, false);
          rr.render(sparkScene, sparkCam);
          rr.setClearColor(clear, alpha);
          sparkMix.material.uniforms.tColor.value = readBuffer.texture;
          rr.setRenderTarget(writeBuffer);
          sparkMix.render(rr);
        };
        const bloomRT = {};
        const rt = (name, w, h) => { const r = bloomRT[name] || (bloomRT[name] = half(w, h)); if (r.width !== w || r.height !== h) r.setSize(w, h); return r; };
        const bright = new ps.FullScreenQuad(quadMat(BRIGHT, { tColor: { value: null }, tDepth: { value: null }, threshold: { value: 1 }, bg: { value: new T.Vector3() } }));
        const down = new ps.FullScreenQuad(quadMat(DOWN, { tSrc: { value: null } }));
        const blur = new ps.FullScreenQuad(quadMat(BLUR, { tSrc: { value: null }, dir: { value: new T.Vector2() }, sigma: { value: 1 }, taps: { value: 1 } }));
        const mix = new ps.FullScreenQuad(quadMat(MIX, { tColor: { value: null }, tB: { value: [] }, sc: { value: [1, 1, 1, 1, 1] }, strength: { value: 0 } }));
        const bloomPass = new ps.Pass();
        bloomPass.render = (rr, writeBuffer, readBuffer) => {
          const b = s.bloomCfg, W = readBuffer.width, H = readBuffer.height, { sizes, scales } = bloomPlan(W, H, b.radius);
          const bu = bright.material.uniforms;
          bu.tColor.value = readBuffer.texture; bu.tDepth.value = s.depth; bu.threshold.value = b.threshold;
          bu.bg.value.set(...(s.clear ? [s.clear.r, s.clear.g, s.clear.b] : [0, 0, 0]));
          const pyr = [rt('p0', ...sizes[0])];
          rr.setRenderTarget(pyr[0]); bright.render(rr);
          for (let l = 1; l < sizes.length; l++) {
            pyr.push(rt(`p${l}`, ...sizes[l]));
            down.material.uniforms.tSrc.value = pyr[l - 1].texture;
            rr.setRenderTarget(pyr[l]); down.render(rr);
          }
          const outs = scales.map(([lv, sig, taps], j) => {
            const tmp = rt(`t${j}`, ...sizes[lv]), out = rt(`b${j}`, ...sizes[lv]), u = blur.material.uniforms;
            u.sigma.value = sig; u.taps.value = taps;
            u.tSrc.value = pyr[lv].texture; u.dir.value.set(1, 0); rr.setRenderTarget(tmp); blur.render(rr);
            u.tSrc.value = tmp.texture; u.dir.value.set(0, 1); rr.setRenderTarget(out); blur.render(rr);
            return out.texture;
          });
          const mu = mix.material.uniforms;
          mu.tColor.value = readBuffer.texture; mu.tB.value = outs; mu.sc.value = scales.map(([lv]) => 2 ** (lv + 1)); mu.strength.value = b.strength;
          rr.setRenderTarget(writeBuffer); mix.render(rr);
        };
        composer.addPass(rp); composer.addPass(aoPass); composer.addPass(airPass); composer.addPass(bokeh); composer.addPass(sparkPass); composer.addPass(bloomPass); composer.addPass(out);
        if (lens) { composer.addPass(lens.mask); s.lens = lens; }
        s.output = out;
        s.composer = composer; s.rp = rp; s.bokeh = bokeh; s.airPass = airPass; s.airMat = airMat; s.aoPass = aoPass; s.aoRaw = aoRaw; s.aoU = aoU; s.T = T;
        s.sparkPass = sparkPass; s.bloomPass = bloomPass;
      }))).then(() => {
        const { composer, rp, bokeh, renderer, airPass, airMat, aoPass, aoRaw, aoU, T, sparkPass, bloomPass } = s;
        const size = renderer.getDrawingBufferSize(new T.Vector2());
        if (!s.cSize || s.cSize.x !== size.x || s.cSize.y !== size.y) { composer.setPixelRatio(1); composer.setSize(size.x, size.y); s.cSize = size; }
        rp.camera = cam.camera; bokeh.camera = cam.camera;
        bokeh.enabled = !!cam.dof;
        airPass.enabled = !!air;
        aoPass.enabled = !!ao;
        s.scene.updateMatrixWorld(true);
        airMat.uniforms.lens.value.set(...(cam.lens ? [cam.lens.fov, cam.camera.near, cam.camera.far] : [0, 0, 0]));
        const packing = cam.lens ? 0 : 1;
        if (bokeh.materialBokeh.defines.DEPTH_PACKING !== packing) { bokeh.materialBokeh.defines.DEPTH_PACKING = packing; bokeh.materialBokeh.needsUpdate = true; }
        s.sparks = s.items.filter(it => it.emitter && !hidden(it.holder)).flatMap(it => sprites(T, it, s.t, cam, size.x, size.y, renderer.getPixelRatio(), air && air.fog));
        if (s.lens) s.lens.mask.enabled = !!cam.lens;
        if (cam.lens) {
          s.lens.setReach(cam.lens);
          let glass = false;
          s.scene.traverseVisible(m => { if (m.isMesh && [m.material].flat().some(x => x.transmission > 0)) glass = true; });
          s.lensDraw = { encoded: !(cam.dof || air || ao || bloom || s.sparks.length), spill: !!(cam.dof || ao || bloom), glass, sort: c => { for (const it of s.items) if (it.sort) it.sort(c, s.cards); } };
        }
        s.output.enabled = !cam.lens || !s.lensDraw.encoded;
        sparkPass.enabled = s.sparks.length > 0;
        bloomPass.enabled = !!bloom;
        s.bloomCfg = bloom;
        if (ao) {
          const c = cam.camera, persp = c.isPerspectiveCamera ? 1 : 0;
          if (aoRaw.defines.PERSP !== persp) { aoRaw.defines.PERSP = persp; aoRaw.needsUpdate = true; }
          aoU.invProj.value.copy(c.projectionMatrixInverse);
          aoU.radius.value = ao.radius; aoU.strength.value = ao.strength;
          aoU.pscale.value = cam.lens ? size.y / cam.lens.fov : 0.5 * size.y * c.projectionMatrix.elements[5]; aoU.maxpx.value = 0.1 * size.y;
        }
        if (cam.dof) {
          const persp = cam.camera.isPerspectiveCamera ? 1 : 0;
          if (bokeh.materialBokeh.defines.PERSPECTIVE_CAMERA !== persp) { bokeh.materialBokeh.defines.PERSPECTIVE_CAMERA = persp; bokeh.materialBokeh.needsUpdate = true; }
          bokeh.uniforms.focus.value = cam.dof.focus;
          bokeh.uniforms.aperture.value = cam.dof.aperture;
          bokeh.uniforms.maxblur.value = cam.dof.maxblur;
        }
        if (air) {
          const u = airMat.uniforms;
          u.invProj.value.copy(cam.camera.projectionMatrixInverse);
          u.cam.value.copy(cam.camera.matrixWorld);
          u.fog.value.set(...(air.fog ? [air.fog.color.r, air.fog.color.g, air.fog.color.b, 1] : [0, 0, 0, 0]));
          u.fogRange.value.set(air.fog ? air.fog.near : 0, air.fog ? air.fog.far : 0, 0, 0);
          u.n.value = air.vols.length;
          air.vols.forEach((v, i) => {
            u.vpos.value[i].set(v.pos.x, v.pos.y, v.pos.z, v.density);
            u.vdir.value[i].set(v.d.x, v.d.y, v.d.z, v.cosOuter);
            u.vcol.value[i].set(v.col.r, v.col.g, v.col.b, v.cosInner);
            u.vrange.value[i].set(v.reach, v.cutoff, v.radius, 0);
          });
        }
        composer.render();
      });
    },
  });
  const scene3dWorld = s => s.scene.updateMatrixWorld(true);
})();
