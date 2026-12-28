(() => {
  'use strict';
  const U = c2v.util;
  const { lensU, vv, color } = c2v.scene3d;

  const videoTexture = async (T, ctx, key, ref) => {
    const frames = ctx.videoFrames(key);
    const tex = new T.Texture();
    tex.colorSpace = T.SRGBColorSpace;
    const v = { tex, frames, idx: -1 };
    if (!frames) {
      const el = document.createElement('video');
      el.muted = true; el.preload = 'auto'; el.playsInline = true; el.src = ctx.media(ref);
      if (el.readyState < 2) await new Promise((res, rej) => { el.onloadeddata = res; el.onerror = () => rej(new Error(`video ${ref} failed to load`)); });
      v.el = el; tex.image = el;
    }
    v.show = async (t, p) => {
      const local = Math.max(t, 0) * p.video_speed;
      if (frames) {
        let idx = Math.floor(local * frames.fps + 1e-6);
        if (p.video_loop && frames.count > 0) idx %= frames.count;
        idx = Math.min(Math.max(idx, 0), frames.count - 1);
        if (idx === v.idx) return;
        v.idx = idx;
        const img = new Image();
        img.src = frames.url.replace('{i}', String(idx));
        await img.decode();
        tex.image = img;
        tex.needsUpdate = true;
        return;
      }
      const el = v.el, span = Math.max(el.duration - p.video_trim_start, 0);
      let vt = p.video_trim_start + (p.video_loop && span > 0 ? local % span : local) + 1e-3;
      vt = Math.min(vt, Math.max(el.duration - 1e-3, 0));
      if (Math.abs(el.currentTime - vt) > 1e-6 || el.seeking) {
        const done = new Promise(res => { el.onseeked = res; });
        el.currentTime = vt;
        await done;
      }
      tex.needsUpdate = true;
    };
    return v;
  };
  const repeats = p => { const rep = vv(p.texture_repeat, [1, 1]), off = vv(p.texture_offset, [0, 0]); return rep[0] !== 1 || rep[1] !== 1 || off[0] !== 0 || off[1] !== 0; };

  const GLASS_OUT = `float c2vT = clamp( c2vGlass, 0.0, 1.0 );
	vec3 c2vSpec = totalSpecular;
	vec3 c2vRest = outgoingLight - c2vSpec;
	float c2vA = clamp( 1.0 - c2vT + max( c2vSpec.r, max( c2vSpec.g, c2vSpec.b ) ), 0.0, 1.0 );
	gl_FragColor = vec4( ( c2vRest * ( 1.0 - c2vT ) + c2vSpec ) * diffuseColor.a, c2vA * diffuseColor.a );`;

  const coated = v => /clearcoat|sheen|anisotropy/.test(JSON.stringify(v || null));
  const coat = (T, mat, v) => {
    mat.clearcoat = v.clearcoat; mat.clearcoatRoughness = v.clearcoat_roughness;
    mat.sheen = v.sheen; mat.sheenRoughness = v.sheen_roughness; mat.sheenColor.copy(v.sheen_color);
    mat.anisotropy = v.anisotropy; mat.anisotropyRotation = v.anisotropy_rotation * Math.PI / 180;
  };
  const coatOf = (T, mat) => ({ clearcoat: mat.clearcoat, clearcoat_roughness: mat.clearcoatRoughness, sheen: mat.sheen, sheen_roughness: mat.sheenRoughness,
    sheen_color: mat.sheen ? mat.sheenColor.clone() : new T.Color(1, 1, 1), anisotropy: mat.anisotropy, anisotropy_rotation: mat.anisotropyRotation * 180 / Math.PI });
  const physical = (T, mat) => {
    if (mat.isMeshPhysicalMaterial || !mat.isMeshStandardMaterial) return mat.clone();
    const m = T.MeshStandardMaterial.prototype.copy.call(new T.MeshPhysicalMaterial(), mat);
    m.defines = { STANDARD: '', PHYSICAL: '' };
    return m;
  };

  const material = async (T, p, ctx, key, given) => {
    const opts = { side: p.side === 'double' ? T.DoubleSide : T.FrontSide, flatShading: !!p.flat_shading };
    let mat;
    const glass = p.material !== 'shadow' && p.material !== 'basic' && (+(p.transmission || 0) > 0 || U.hasAnim(p.transmission));
    const thick = glass && (+(p.thickness || 0) > 0 || U.hasAnim(p.thickness));
    if (p.material === 'shadow') mat = new T.ShadowMaterial({ color: 0x000000, side: opts.side });
    else if (thick || p.material !== 'basic' && coated(given)) mat = new T.MeshPhysicalMaterial(opts);
    else mat = p.material === 'basic' ? new T.MeshBasicMaterial(opts) : new T.MeshStandardMaterial(opts);
    mat.userData.thick = thick;
    if (thick) {
      mat.onBeforeCompile = sh => {
        sh.uniforms.c2vLens = lensU(T).c2vLens;
        sh.fragmentShader = 'uniform vec2 c2vLens;\n' + sh.fragmentShader.replace('#include <transmission_pars_fragment>',
          T.ShaderChunk.transmission_pars_fragment.replace('log2( transmissionSamplerSize.x )', 'log2( c2vLens.y > 0.0 ? c2vLens.y : transmissionSamplerSize.x )'));
      };
    }
    if (glass && !thick) {
      mat.userData.glass = { value: 0 };
      mat.onBeforeCompile = sh => {
        sh.uniforms.c2vGlass = mat.userData.glass;
        sh.fragmentShader = 'uniform float c2vGlass;\n' + sh.fragmentShader.replace('#include <opaque_fragment>', GLASS_OUT);
      };
      mat.customProgramCacheKey = () => 'c2v-glass';
      mat.transparent = true; mat.depthWrite = false;
      mat.blending = T.CustomBlending; mat.blendEquation = T.AddEquation;
      mat.blendSrc = T.OneFactor; mat.blendDst = T.OneMinusSrcAlphaFactor; mat.blendSrcAlpha = T.OneFactor; mat.blendDstAlpha = T.OneMinusSrcAlphaFactor;
    }
    const wrap = repeats(p) ? T.RepeatWrapping : T.ClampToEdgeWrapping;
    const load = async (ref, srgb) => { const tex = await new T.TextureLoader().loadAsync(ctx.media(ref)); if (srgb) tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8; tex.wrapS = tex.wrapT = wrap; return tex; };
    let video = null;
    if (p.material !== 'shadow') {
      if (p.video) { video = await videoTexture(T, ctx, key, p.video); video.tex.wrapS = video.tex.wrapT = wrap; mat.map = video.tex; }
      else if (p.texture) mat.map = await load(p.texture, true);
    }
    if (mat.isMeshStandardMaterial) {
      if (p.roughness_map) mat.roughnessMap = await load(p.roughness_map, false);
      if (p.metalness_map) mat.metalnessMap = await load(p.metalness_map, false);
      if (p.normal_map) mat.normalMap = await load(p.normal_map, false);
    }
    return { mat, video, glass };
  };
  const setMaterial = (T, mat, glass, p, op, alwaysBlend) => {
    if (mat.isShadowMaterial) { mat.opacity = op; return; }
    mat.color.copy(color(T, p.color));
    if (mat.isMeshStandardMaterial) {
      mat.metalness = p.metalness; mat.roughness = p.roughness;
      mat.emissive.copy(color(T, p.emissive, '#000000')); mat.emissiveIntensity = p.emissive_intensity;
      if (mat.normalMap) mat.normalScale.set(p.normal_scale ?? 1, p.normal_scale ?? 1);
    }
    if (mat.isMeshPhysicalMaterial) coat(T, mat, { ...p, sheen_color: color(T, p.sheen_color) });
    if (mat.userData.thick) { mat.transmission = +(p.transmission || 0); mat.ior = p.ior ?? 1.5; mat.thickness = +(p.thickness || 0); }
    else if (glass) mat.userData.glass.value = +(p.transmission || 0);
    mat.opacity = op;
    const transparent = (glass && !mat.userData.thick) || op < 1 || !!mat.map || alwaysBlend;
    if (mat.transparent !== transparent && !mat.userData.c2vFixed) { mat.transparent = transparent; mat.needsUpdate = true; }
    mat.wireframe = !!p.wireframe;
  };

  Object.assign(c2v.scene3d, { material, setMaterial, coated, coat, coatOf, physical });
})();
