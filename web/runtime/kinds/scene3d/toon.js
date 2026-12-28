(() => {
  'use strict';
  const { lensU, primEntries, color } = c2v.scene3d;

  const TOON_COLORS = ['shade_color', 'rim_color', 'outline_color'];
  const TOON_NUMBERS = ['shade_threshold', 'shade_softness', 'rim_width', 'rim_strength', 'rim_alpha', 'matcap_strength', 'outline_width', 'alpha_cutoff'];
  const lin3 = (T, css) => color(T, css).toArray();
  const fromFile = d => {
    const ext = (d && d.extensions) || {};
    if (ext.KHR_materials_unlit) return ['unlit', {}];
    const e = ext.VRMC_materials_mtoon;
    if (!e || typeof e !== 'object') return ['pbr', {}];
    const base = ((d.pbrMetallicRoughness || {}).baseColorFactor || [1, 1, 1, 1]).slice(0, 3);
    const shade = (e.shadeColorFactor || [0, 0, 0]).slice(0, 3), rim = (e.parametricRimColorFactor || [0, 0, 0]).slice(0, 3).map(Number);
    const power = Math.max(+(e.parametricRimFresnelPowerFactor ?? 5), 1e-3), clamp = (x, a, b) => Math.min(Math.max(x, a), b);
    const out = { shade_color: shade.map((s, k) => clamp(s / Math.max(base[k], 1e-4), 0, 1)), shade_threshold: -(+(e.shadingShiftFactor ?? 0)),
      shade_softness: Math.max(1 - (+(e.shadingToonyFactor ?? 0.9)), 1e-3), rim_color: rim, rim_strength: rim.some(x => x) ? 1 : 0,
      rim_width: clamp(2 * (1 - 0.5 ** (1 / power)) + (+(e.parametricRimLiftFactor ?? 0)), 0, 1) };
    const mode = e.outlineWidthMode || 'none', w = +(e.outlineWidthFactor ?? 0);
    if ((mode === 'screenCoordinates' || mode === 'worldCoordinates') && w > 0) {
      out.outline_width = mode === 'screenCoordinates' ? w : -w;
      out.outline_color = (e.outlineColorFactor || [0, 0, 0]).slice(0, 3).map(Number);
    }
    return ['toon', out];
  };
  const toonValues = (T, p) => Object.fromEntries([...TOON_COLORS.map(k => [k, lin3(T, p[k])]), ...TOON_NUMBERS.map(k => [k, +(p[k] || 0)])]);
  const entryValues = (T, e) => Object.fromEntries([...TOON_COLORS.filter(k => e[k]).map(k => [k, lin3(T, e[k])]), ...TOON_NUMBERS.filter(k => e[k] != null).map(k => [k, +e[k]])]);
  const toonLook = (mode, blend, v, matcap, outline) => ({
    look: { mode: { toon: 4, unlit: 6 }[mode] || 0, blend: !blend || blend === 'auto' ? '' : blend, cut: Math.min(Math.max(v.alpha_cutoff, 0.004), 1),
      outline: !!(outline || v.outline_width), matcap: !!matcap && mode === 'toon' },
    vals: { tn: [...v.shade_color, v.shade_threshold], tr: [...v.rim_color.map(c => c * v.rim_strength), v.rim_width], tx: [v.shade_softness, v.rim_alpha, v.matcap_strength, 0],
      ol: [...v.outline_color, v.outline_width] },
  });
  const styledLook = lk => !!(lk.mode || lk.blend || lk.outline);
  const modelLooks = (T, p, inf, outline) => {
    const shading = p.shading || 'file', base = toonValues(T, p), out = new Map();
    if (!inf) { out.set('*', toonLook(shading === 'file' ? 'pbr' : shading, p.blend, base, p.matcap, outline)); return out; }
    for (const [key, [m, e]] of primEntries(inf, p.parts)) {
      const [fmode, fv] = m !== undefined && m !== null && m < inf.defs.length ? fromFile(inf.defs[m]) : ['pbr', {}];
      const v = { ...base, ...(shading === 'file' || shading === 'toon' ? fv : {}), ...entryValues(T, e) };
      out.set(key, toonLook(e.shading || (shading === 'file' ? fmode : shading), e.blend || p.blend, v, p.matcap, outline));
    }
    return out;
  };
  const primitiveLook = (T, p, outline) => {
    const r = toonLook(p.material === 'toon' ? 'toon' : 'pbr', p.blend, toonValues(T, p), p.matcap, outline);
    if (p.material === 'basic' && styledLook(r.look)) r.look.mode = 6;
    return r;
  };
  const matcapTexture = async (T, ctx, ref) => {
    if (!ref) return null;
    const tex = await new T.TextureLoader().loadAsync(ctx.media(ref));
    tex.colorSpace = T.SRGBColorSpace; tex.generateMipmaps = false; tex.minFilter = T.LinearFilter;
    return tex;
  };
  const TOON_PARS = `
float c2vSh = 1.0;
uniform mat3 c2vTurn;
uniform vec4 c2vTn;
uniform vec4 c2vTr;
uniform vec4 c2vTx;
#ifdef C2V_MATCAP
uniform sampler2D c2vMatcap;
#endif
void c2vToonDirect( const in IncidentLight directLight, const in vec3 n, const in vec3 albedo, inout ReflectedLight reflectedLight ) {
	float s = max( c2vTx.x, 1e-4 );
	float t = smoothstep( c2vTn.w - s, c2vTn.w + s, dot( n, directLight.direction ) ) * c2vSh;
	reflectedLight.directDiffuse += directLight.color * BRDF_Lambert( albedo * mix( c2vTn.rgb, vec3( 1.0 ), t ) );
}`;
  const TOON_OUT = `float c2vF = 1.0 - abs( dot( geometryNormal, geometryViewDir ) );
	vec3 c2vC = totalDiffuse + totalEmissiveRadiance + c2vTr.rgb * smoothstep( 1.0 - c2vTr.w, 1.0, c2vF );
	#ifdef C2V_MATCAP
	vec3 c2vVd = c2vTurn * geometryViewDir, c2vVn = c2vTurn * geometryNormal;
	vec3 c2vX = normalize( vec3( c2vVd.z, 0.0, - c2vVd.x ) );
	vec3 c2vY = cross( c2vVd, c2vX );
	c2vC += texture2D( c2vMatcap, vec2( dot( c2vX, c2vVn ), dot( c2vY, c2vVn ) ) * 0.495 + 0.5 ).rgb * c2vTx.z;
	#endif
	float c2vA = diffuseColor.a + ( 1.0 - diffuseColor.a ) * c2vTx.y * c2vF;`;
  const OUTLINE_PARS = `uniform vec4 c2vOl;
uniform float c2vAspect;
uniform vec2 c2vLens;
uniform mat3 c2vTurn;
vec2 c2vLensImg( vec3 v ) {
	float s = length( v.xy );
	return v.xy * atan( s, - v.z ) / max( s, 1e-9 );
}
vec3 c2vLensPush( vec3 v, vec3 n, float len, float width ) {
	float r = length( v );
	vec2 e = c2vLensImg( v ), g = c2vLensImg( v + n * r * 1e-3 ) - e;
	if ( dot( g, g ) < 1e-14 ) return v;
	vec2 q = e + normalize( g ) * width * max( len * length( n - v * dot( n, v ) / ( r * r ) ), 1.0 );
	float th = length( q );
	return vec3( q * sin( th ) / max( th, 1e-9 ), - cos( th ) ) * r;
}
`;
  const OUTLINE_VERT = `#include <project_vertex>
	if ( c2vOl.w > 0.0 && c2vLens.x > 0.0 ) {
		vec3 c2vLp = c2vLensPush( c2vTurn * mvPosition.xyz, normalize( c2vTurn * normalMatrix * objectNormal ), length( normal ), c2vOl.w * c2vLens.x );
		gl_Position = projectionMatrix * vec4( c2vLp * c2vTurn, 1.0 );
	} else if ( c2vOl.w > 0.0 ) {
		vec3 c2vVn = normalize( normalMatrix * objectNormal );
		vec2 c2vPx = ( projectionMatrix * vec4( c2vVn, 0.0 ) ).xy * vec2( c2vAspect, 1.0 );
		if ( dot( c2vPx, c2vPx ) > 1e-12 ) gl_Position.xy += normalize( c2vPx ) * vec2( 1.0 / c2vAspect, 1.0 ) * 2.0 * c2vOl.w * max( length( normal ) * length( c2vVn.xy ), 1.0 ) * gl_Position.w;
	}`;
  const toonShader = (T, look, pass, u) => sh => {
    Object.assign(sh.uniforms, u);
    let f = sh.fragmentShader;
    const k = look.blend === 'premultiplied';
    const defs = (look.matcap && pass === 'main' ? '#define C2V_MATCAP\n' : '') + 'uniform float c2vCut;\nuniform vec4 c2vOl;\n';
    f = defs + f;
    if (pass === 'outline') {
      sh.vertexShader = OUTLINE_PARS + sh.vertexShader
        .replace('#include <skinning_vertex>', '#include <skinning_vertex>\n\tif ( c2vOl.w < 0.0 ) transformed -= normalize( objectNormal ) * length( normal ) * c2vOl.w;')
        .replace('#include <project_vertex>', OUTLINE_VERT);
      sh.fragmentShader = f.replace('#include <opaque_fragment>', `if ( ( dot( cross( dFdx( vViewPosition ), dFdy( vViewPosition ) ), isOrthographic ? vec3( 0.0, 0.0, 1.0 ) : vViewPosition ) > 0.0 ) == gl_FrontFacing ) discard;
	gl_FragColor = vec4( c2vOl.rgb, 1.0 );`);
      return;
    }
    if (pass === 'fringe') f = f.replace('#include <alphatest_fragment>', 'if ( diffuseColor.a >= c2vCut ) discard;');
    const pm = x => (k ? `totalDiffuse + ( ${x} - totalDiffuse ) * diffuseColor.a / max( opacity, 1e-6 )` : x);
    let out = `gl_FragColor = vec4( ${pm('outgoingLight')}, diffuseColor.a );`;
    if (look.mode === 4) {
      f = f.replace('#include <lights_physical_pars_fragment>', '#include <lights_physical_pars_fragment>' + TOON_PARS)
        .replace('#include <lights_fragment_begin>', T.ShaderChunk.lights_fragment_begin
          .replaceAll('directLight.color *= ( directLight.visible && receiveShadow ) ?', 'c2vSh = ( directLight.visible && receiveShadow ) ?')
          .replaceAll('RE_Direct( directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );',
            'c2vToonDirect( directLight, geometryNormal, diffuseColor.rgb, reflectedLight );\n\t\tc2vSh = 1.0;'))
        .replace('#include <lights_fragment_end>', 'reflectedLight.indirectDiffuse += ( irradiance + iblIrradiance ) * BRDF_Lambert( diffuseColor.rgb );');
      out = `${TOON_OUT}\n\tgl_FragColor = vec4( ${pm('c2vC')}, c2vA );`;
    } else if (look.mode === 6) out = 'gl_FragColor = diffuseColor;';
    if (k) f = f.replace('#include <premultiplied_alpha_fragment>', 'gl_FragColor.rgb *= opacity;');
    sh.fragmentShader = f.replace('#include <opaque_fragment>', `${out}\n\t#ifdef OPAQUE\n\tgl_FragColor.a = 1.0;\n\t#endif`);
  };
  const toonUniforms = (T, look, tex) => ({ c2vTn: { value: new T.Vector4() }, c2vTr: { value: new T.Vector4() }, c2vTx: { value: new T.Vector4() }, c2vOl: { value: new T.Vector4() },
    c2vCut: { value: look.cut }, c2vAspect: { value: 1 }, c2vMatcap: { value: tex }, ...lensU(T) });
  const patchMaterial = (T, mat, look, pass, u) => {
    mat.onBeforeCompile = toonShader(T, look, pass, u);
    mat.customProgramCacheKey = () => `c2v-toon-${look.mode}-${look.blend}-${look.matcap}-${pass}`;
    mat.needsUpdate = true;
  };
  const blendInto = (T, mat, premul, solid) => {
    mat.blending = T.CustomBlending; mat.blendEquation = T.AddEquation;
    mat.blendSrc = premul ? T.OneFactor : T.SrcAlphaFactor; mat.blendDst = T.OneMinusSrcAlphaFactor;
    mat.blendSrcAlpha = T.OneFactor; mat.blendDstAlpha = T.OneMinusSrcAlphaFactor;
    mat.transparent = !solid; mat.depthWrite = solid;
  };
  const twinMesh = (T, m, mat) => {
    const t = m.isSkinnedMesh ? new T.SkinnedMesh(m.geometry, mat) : new T.Mesh(m.geometry, mat);
    if (m.isSkinnedMesh) { t.bind(m.skeleton, m.bindMatrix); t.bindMode = m.bindMode; t.frustumCulled = false; }
    if (m.morphTargetInfluences) { t.morphTargetInfluences = m.morphTargetInfluences; t.morphTargetDictionary = m.morphTargetDictionary; }
    t.userData.c2vTwin = true;
    m.add(t);
    return t;
  };
  const styleMesh = (T, m, look, tex) => {
    let mat = m.material;
    if (Array.isArray(mat) || mat.isMeshPhongMaterial || mat.isShadowMaterial) return null;
    if (mat.isMeshBasicMaterial && look.mode !== 6) {
      const s = new T.MeshStandardMaterial({ color: mat.color, map: mat.map, side: mat.side, transparent: mat.transparent, opacity: mat.opacity, alphaTest: mat.alphaTest,
        depthWrite: mat.depthWrite, vertexColors: mat.vertexColors, metalness: 1, roughness: 1 });
      s.userData = mat.userData;
      m.material = mat = s;
    }
    const u = toonUniforms(T, look, tex), st = { u, mesh: m, mat, twins: [], outline: null, fringe: null };
    if (look.mode || look.blend) patchMaterial(T, mat, look, 'main', u);
    if (look.blend) {
      const fr = mat.clone();
      blendInto(T, mat, look.blend === 'premultiplied', true);
      mat.alphaTest = look.cut;
      mat.userData.c2vFixed = true;
      blendInto(T, fr, look.blend === 'premultiplied', false);
      fr.alphaTest = 0;
      patchMaterial(T, fr, look, 'fringe', u);
      st.fringe = fr;
      st.twins.push(twinMesh(T, m, fr));
    }
    if (look.outline) {
      const ol = new T.MeshStandardMaterial({ map: mat.map, side: T.DoubleSide, alphaTest: look.blend ? look.cut : mat.alphaTest });
      patchMaterial(T, ol, look, 'outline', u);
      st.outline = twinMesh(T, m, ol);
      st.twins.push(st.outline);
    }
    return st;
  };
  const MITER = 4;
  const outlineHull = (T, solids, copies = 1) => {
    const rows = solids.flatMap((sts, part) => sts.filter(st => st && st.outline).map(st => ({ st, part })));
    if (!rows.length) return;
    const box = new T.Box3(), v = new T.Vector3(), n = new T.Vector3();
    for (const r of rows) {
      const m = r.st.mesh, { position: P, normal: N } = m.geometry.attributes, index = m.geometry.index, count = P.count / copies;
      if (!m.isSkinnedMesh) m.updateWorldMatrix(true, false);
      const world = m.isSkinnedMesh ? new T.Matrix4() : m.matrixWorld, nm = new T.Matrix3().getNormalMatrix(world);
      r.back = new T.Matrix3().setFromMatrix4(world).transpose();
      r.pos = Array.from({ length: P.count }, (_, i) => new T.Vector3().fromBufferAttribute(P, i).applyMatrix4(world));
      r.nrm = Array.from({ length: P.count }, (_, i) => new T.Vector3().fromBufferAttribute(N, i).applyMatrix3(nm).normalize());
      r.own = r.pos.map((_, i) => `${r.part} ${Math.floor(i / count)}`);
      r.idx = Array.from({ length: index ? index.count : P.count }, (_, i) => (index ? index.getX(i) : i));
      for (const p of r.pos) box.expandByPoint(p);
    }
    const k = 1e6 / Math.max(...box.getSize(v).toArray(), 1e-12);
    for (const r of rows) r.key = r.pos.map(p => v.subVectors(p, box.min).multiplyScalar(k).round().toArray().join());
    const weld = part => {
      const seen = new Map();
      for (const r of rows) r.at = r.key.map((key, i) => { const id = `${key} ${part(r, i)}`; if (!seen.has(id)) seen.set(id, seen.size); return seen.get(id); });
      return seen.size;
    };
    const corners = fn => { for (const r of rows) for (let f = 0; f < r.idx.length; f += 3) for (let j = 0; j < 3; j++) fn(r, r.idx[f + j], r.idx[f + (j + 1) % 3], r.idx[f + (j + 2) % 3]); };
    const size = weld((r, i) => r.own[i]), edges = new Map(), rim = new Set();
    corners((r, i, j) => { const a = r.at[i], b = r.at[j], e = Math.min(a, b) * size + Math.max(a, b); edges.set(e, (edges.get(e) || 0) + 1); });
    for (const [e, uses] of edges) if (uses === 1) rim.add(Math.floor(e / size)).add(e % size);
    for (const r of rows) r.open = r.at.map(a => rim.has(a));
    const total = new Float64Array(weld((r, i) => (r.open[i] ? '' : r.own[i]))), acc = Array.from(total, () => new T.Vector3());
    corners((r, i, j, l) => {
      const p = r.pos[i], cos = v.subVectors(r.pos[j], p).normalize().dot(n.subVectors(r.pos[l], p).normalize());
      const angle = Math.acos(Math.min(Math.max(cos, -1), 1));
      total[r.at[i]] += angle;
      acc[r.at[i]].addScaledVector(r.nrm[i], angle);
    });
    for (const r of rows) {
      const geo = r.st.mesh.geometry, out = new Float32Array(r.pos.length * 3), hull = new T.BufferGeometry();
      r.at.forEach((g, i) => {
        const len = acc[g].length(), on = len > 1e-3 * total[g];
        v.copy(on ? acc[g] : r.nrm[i]).applyMatrix3(r.back).setLength(on ? Math.min(total[g] / len, MITER) : 1).toArray(out, i * 3);
      });
      const faces = [];
      for (let f = 0; f < r.idx.length; f += 3) {
        const tri = r.idx.slice(f, f + 3), [a, b, c] = tri.map(i => r.pos[i]);
        if (v.subVectors(b, a).cross(n.subVectors(c, a)).length() > 1e-4 * Math.max(a.distanceToSquared(b), b.distanceToSquared(c), c.distanceToSquared(a))) faces.push(...tri);
      }
      hull.setIndex(faces.length ? faces : r.idx);
      for (const [name, attr] of Object.entries(geo.attributes)) hull.setAttribute(name, attr);
      hull.setAttribute('normal', new T.BufferAttribute(out, 3));
      hull.morphAttributes = geo.morphAttributes; hull.morphTargetsRelative = geo.morphTargetsRelative;
      r.st.outline.geometry = hull;
    }
  };
  const regeometry = (T, st, geo, copies) => {
    if (!st) return;
    if (st.outline) st.outline.geometry.dispose();
    for (const t of st.twins) t.geometry = geo;
    outlineHull(T, [[st]], copies);
  };
  const toonFrame = (st, v, aspect) => {
    const u = st.u;
    u.c2vTn.value.fromArray(v.tn); u.c2vTr.value.fromArray(v.tr); u.c2vTx.value.fromArray(v.tx); u.c2vOl.value.fromArray(v.ol);
    u.c2vAspect.value = aspect;
    if (st.outline) st.outline.visible = v.ol[3] !== 0;
    if (st.fringe) {
      const a = st.mat, b = st.fringe;
      if (a.color) b.color.copy(a.color);
      if (a.emissive) b.emissive.copy(a.emissive);
      b.opacity = a.opacity; b.wireframe = a.wireframe;
      if (a.metalness !== undefined) { b.metalness = a.metalness; b.roughness = a.roughness; }
      if (a.map !== b.map) { b.map = a.map; b.needsUpdate = true; }
    }
    for (const t of st.twins) t.receiveShadow = st.mesh.receiveShadow;
  };

  Object.assign(c2v.scene3d, { styledLook, modelLooks, primitiveLook, matcapTexture, styleMesh, outlineHull,
    regeometry, toonFrame });
})();
