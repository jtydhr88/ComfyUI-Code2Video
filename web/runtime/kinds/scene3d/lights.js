(() => {
  'use strict';
  const { DEG, addon, color, place } = c2v.scene3d;
  const MIX = 'uniform sampler2D a, b; uniform float k; varying vec2 vUv; void main() { gl_FragColor = vec4(mix(texture2D(a, vUv).rgb, texture2D(b, vUv).rgb, k), 1.0); }';
  const FLAT = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';

  const loadEnv = async (T, src, ctx) => {
    const hdr = /\.hdr$/i.test(src);
    const tex = await (hdr ? new (await addon('hdr')).HDRLoader() : new T.TextureLoader()).loadAsync(ctx.media(src));
    tex.mapping = T.EquirectangularReflectionMapping;
    if (!hdr) tex.colorSpace = T.SRGBColorSpace;
    return tex;
  };

  const changingEnv = async (T, keys, ctx) => {
    const maps = await Promise.all(keys.map(k => loadEnv(T, k.src, ctx)));
    const { FullScreenQuad } = await addon('pass');
    const most = side => Math.max(...maps.map(m => m.image[side]));
    const both = new T.WebGLRenderTarget(most('width'), most('height'), { type: T.HalfFloatType, depthBuffer: false });
    both.texture.mapping = T.EquirectangularReflectionMapping;
    const cube = new T.WebGLCubeRenderTarget(both.height, { type: T.HalfFloatType });
    const quad = new FullScreenQuad(new T.ShaderMaterial({ uniforms: { a: { value: null }, b: { value: null }, k: { value: 0 } }, vertexShader: FLAT, fragmentShader: MIX, depthTest: false, depthWrite: false }));
    let shown = null, lit = null;
    return (renderer, t, background) => {
      const [i, j, k] = c2v.scene3d.between(keys, t);
      const name = [i, j, k].join();
      if (name !== shown) {
        const u = quad.material.uniforms, was = renderer.getRenderTarget(), g = new T.PMREMGenerator(renderer);
        [u.a.value, u.b.value, u.k.value] = [maps[i], maps[j], Math.min(Math.max(k, 0), 1)];
        renderer.setRenderTarget(both);
        quad.render(renderer);
        renderer.setRenderTarget(was);
        if (lit) lit.dispose();
        lit = g.fromEquirectangular(both.texture);
        g.dispose();
        if (background) cube.fromEquirectangularTexture(renderer, both.texture);
        shown = name;
      }
      return [lit.texture, cube.texture];
    };
  };

  const buildLights = async (T, o, p, ctx, scene) => {
    const holder = new T.Group();
    const lights = [];
    const make = L => {
      const type = L.type || 'directional';
      let l;
      if (type === 'ambient') l = new T.AmbientLight();
      else if (type === 'hemisphere') l = new T.HemisphereLight();
      else if (type === 'directional') l = new T.DirectionalLight();
      else if (type === 'point') l = new T.PointLight();
      else if (type === 'spot') l = new T.SpotLight();
      else if (type === 'rectArea') l = new T.RectAreaLight();
      else throw new Error(`unknown light type ${type}`);
      holder.add(l);
      if (l.target) holder.add(l.target);
      if (l.shadow) l.shadow.bias = -1e-5;
      return l;
    };
    if ((p.lights || []).some(L => L && L.type === 'rectArea')) (await addon('rect')).RectAreaLightUniformsLib.init();
    for (const L of p.lights || []) lights.push(make(L));
    const env = p.environment ? (p.environment.ground_color ? new T.HemisphereLight() : new T.AmbientLight()) : null;
    if (env) holder.add(env);
    let envTex = null, envMap = null, drawer = null;
    const changing = (p.env_maps || []).length ? await changingEnv(T, p.env_maps, ctx) : null;
    if (!changing && p.env_map) envTex = await loadEnv(T, p.env_map, ctx);
    const studio = !changing && !p.env_map && p.env_preset === 'studio' ? new (await addon('room')).RoomEnvironment() : null;
    return {
      holder,
      prepareEnv(renderer) {
        drawer = renderer;
        if (envMap || !envTex && !studio) return;
        const g = new T.PMREMGenerator(renderer);
        envMap = (envTex ? g.fromEquirectangular(envTex) : g.fromScene(studio)).texture;
        g.dispose();
        if (studio && p.env_background) {
          const cube = new T.WebGLCubeRenderTarget(512, { type: T.HalfFloatType });
          const tone = renderer.toneMapping;
          renderer.toneMapping = T.NoToneMapping;
          new T.CubeCamera(0.1, 100, cube).update(renderer, studio);
          renderer.toneMapping = tone;
          envTex = cube.texture;
        }
      },
      update(p, tr, t, aspect, shadowSize) {
        place(T, holder, p, tr);
        (p.lights || []).forEach((L, i) => {
          const l = lights[i];
          if (!l || !L) return;
          l.color.copy(color(T, L.color));
          l.intensity = L.intensity ?? 1;
          if (l.groundColor) l.groundColor.copy(color(T, L.ground_color, '#444444'));
          const xyz = (v, d) => Array.isArray(v) && v.length === 3 ? v.map(x => +x || 0) : v && typeof v === 'object' ? [v.x ?? 0, v.y ?? 0, v.z ?? 0] : d;
          const pos = xyz(L.position, l.isHemisphereLight ? [0, 1, 0] : [0, 1.8, 1.8]), tgt = xyz(L.target, [0, 0, 0]);
          l.position.set(...pos);
          if (l.target) l.target.position.set(...tgt);
          if (l.isRectAreaLight) { l.width = L.width ?? 1; l.height = L.height ?? 1; l.lookAt(...tgt); }
          if (l.isPointLight || l.isSpotLight) { l.distance = L.range || 0; l.decay = 2; }
          if (l.isSpotLight) {
            const outer = Math.min(Math.max(L.outer_cone_angle ?? 45, 1), 90), inner = Math.min(Math.max(L.inner_cone_angle ?? 30, 0), outer);
            l.angle = outer * DEG; l.penumbra = 1 - inner / outer;
          }
          if (l.shadow) {
            l.castShadow = L.cast_shadow !== false;
            if (l.shadow.mapSize.x !== shadowSize) { l.shadow.mapSize.set(shadowSize, shadowSize); if (l.shadow.map) { l.shadow.map.dispose(); l.shadow.map = null; } }
            const half = l.isDirectionalLight ? (L.shadow_area ?? 10) / 2 : Math.hypot(pos[0] - tgt[0], pos[1] - tgt[1], pos[2] - tgt[2]) * (l.isSpotLight ? Math.tan(Math.min(l.angle, 1.5)) : 1);
            l.shadow.normalBias = 6 * half / shadowSize;
            if (l.isDirectionalLight) {
              const a = L.shadow_area ?? 10, sc = l.shadow.camera;
              sc.left = -a / 2; sc.right = a / 2; sc.top = a / 2; sc.bottom = -a / 2; sc.near = 0.05; sc.far = 200; sc.updateProjectionMatrix();
              l.shadow.bias = -1e-5 * Math.min(a / 10, 1);
            }
          }
        });
        holder.updateMatrixWorld(true);
        this.vols = (p.lights || []).map((L, i) => [L, lights[i]]).filter(([L, l]) => l && l.isSpotLight && +(L.volume || 0) > 0).map(([L, l]) => {
          const pos = l.getWorldPosition(new T.Vector3()), d = l.target.getWorldPosition(new T.Vector3()).sub(pos).normalize();
          const reach = l.distance > 0 ? l.distance : 25;
          return { pos, d, cosOuter: Math.cos(l.angle), cosInner: Math.cos(l.angle * (1 - l.penumbra)), col: l.color.clone().multiplyScalar(l.intensity),
            density: +L.volume, reach, cutoff: l.distance, radius: Math.hypot(reach / 2, reach * Math.tan(Math.min(l.angle, 1.5))) };
        });
        if (env) {
          const E = p.environment || {};
          env.color.copy(color(T, E.color));
          if (env.groundColor) env.groundColor.copy(color(T, E.ground_color, '#444444'));
          env.intensity = E.intensity ?? 1;
        }
        if (changing) [envMap, envTex] = changing(drawer, t, p.env_background);
        if (envMap) {
          scene.environment = envMap;
          scene.environmentIntensity = p.env_intensity;
          scene.environmentRotation.set(0, p.env_rotation * DEG, 0);
          if (p.env_background) { scene.background = envTex; scene.backgroundRotation.set(0, p.env_rotation * DEG, 0); }
        }
      },
    };
  };

  const defaultRig = T => {
    const g = new T.Group();
    g.add(new T.HemisphereLight(0xffffff, 0x444444, 1.5));
    const d = new T.DirectionalLight(0xffffff, 2.5);
    d.position.set(3, 5, 4);
    g.add(d, d.target);
    return g;
  };

  Object.assign(c2v.scene3d, { buildLights, defaultRig });
})();
