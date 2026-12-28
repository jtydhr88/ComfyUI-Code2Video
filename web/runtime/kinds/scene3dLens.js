const SHARP = 1.25, MOST = 8192, OVERLAP = 0.02, GLASS_OVERLAP = 0.25, ROUND = 32, GRID = 256;
const FACES = [
  [1, 0, 0, 0, 1, 0, 0, 0, 1],
  [0, 0, 1, 0, 1, 0, -1, 0, 0],
  [0, 0, -1, 0, 1, 0, 1, 0, 0],
  [1, 0, 0, 0, 0, -1, 0, 1, 0],
  [1, 0, 0, 0, 0, 1, 0, -1, 0],
  [-1, 0, 0, 0, 1, 0, 0, 0, -1],
];

const VERT = 'varying vec2 vUv;\nvoid main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 ); }';
const RESAMPLE = `uniform sampler2D tColor;
		uniform sampler2D tDepth;
		uniform vec3 lens;
		uniform vec4 rect;
		uniform vec2 size;
		uniform mat3 turn;
		vec4 c2vAt( vec2 p, out vec2 t ) {
			vec2 e = ( p - size * 0.5 ) * lens.x / size.y;
			float th = length( e );
			vec3 q = vec3( e * ( th > 1e-6 ? sin( th ) / th : 1.0 ), - cos( th ) ) * turn;
			t = q.xy / max( - q.z, 1e-6 );
			vec2 at = ( t - rect.xz ) / ( rect.yw - rect.xz );
			float on = th <= 3.14159265 && - q.z >= max( abs( q.x ), abs( q.y ) ) * 0.99999 ? 1.0 : 0.0;
			return vec4( at, on, 0.0 );
		}
		float c2vDepth( vec2 p ) {
			ivec2 hi = textureSize( tDepth, 0 ) - 1, i = ivec2( floor( p - 0.5 ) );
			vec2 k = fract( p - 0.5 );
			float a = texelFetch( tDepth, clamp( i, ivec2( 0 ), hi ), 0 ).x, b = texelFetch( tDepth, clamp( i + ivec2( 1, 0 ), ivec2( 0 ), hi ), 0 ).x;
			float c = texelFetch( tDepth, clamp( i + ivec2( 0, 1 ), ivec2( 0 ), hi ), 0 ).x, d = texelFetch( tDepth, clamp( i + ivec2( 1, 1 ), ivec2( 0 ), hi ), 0 ).x;
			float lo = min( min( a, b ), min( c, d ) ), most = max( max( a, b ), max( c, d ) );
			if ( most >= 1.0 || lens.z - ( lens.z - lens.y ) * lo > ( lens.z - ( lens.z - lens.y ) * most ) * 1.05 ) return texelFetch( tDepth, min( ivec2( p ), hi ), 0 ).x;
			return mix( mix( a, b, k.x ), mix( c, d, k.x ), k.y );
		}
		void main() {
			vec2 t, u;
			vec4 m = c2vAt( gl_FragCoord.xy, t );
			if ( m.z == 0.0 || any( lessThan( m.xy, vec2( 0.0 ) ) ) || any( greaterThan( m.xy, vec2( 1.0 ) ) ) ) discard;
			#if TAPS == 4
			vec4 c = vec4( 0.0 );
			for ( int j = 0; j < 2; j ++ ) for ( int i = 0; i < 2; i ++ )
				c += textureLod( tColor, c2vAt( gl_FragCoord.xy + vec2( float( i ), float( j ) ) * 0.5 - 0.25, u ).xy, 0.0 );
			gl_FragColor = c * 0.25;
			#else
			gl_FragColor = textureLod( tColor, m.xy, 0.0 );
			#endif
			float d = c2vDepth( m.xy * vec2( textureSize( tDepth, 0 ) ) ), n = lens.y, f = lens.z;
			gl_FragDepth = 1.0;
			if ( d < 1.0 ) {
				float dist = n * f / ( f - ( f - n ) * d ) * sqrt( 1.0 + dot( t, t ) );
				gl_FragDepth = clamp( f * ( dist - n ) / ( dist * ( f - n ) ), 0.0, 0.9999999 );
			}
		}`;
const COPY = 'uniform sampler2D tColor;\nvoid main() { gl_FragColor = texelFetch( tColor, ivec2( gl_FragCoord.xy ), 0 ); }';
const MASK = `uniform sampler2D tColor;
		uniform float reach;
		void main() {
			vec2 size = vec2( textureSize( tColor, 0 ) );
			float c = clamp( reach * size.y - length( gl_FragCoord.xy - size * 0.5 ) + 0.5, 0.0, 1.0 );
			gl_FragColor = texelFetch( tColor, ivec2( gl_FragCoord.xy ), 0 ) * c + vec4( 0.0, 0.0, 0.0, 1.0 - c );
		}`;

export const project = (lens, v, W, H) => {
  const s = Math.hypot(v.x, v.y), k = s > 1e-12 ? Math.atan2(s, -v.z) / s * H / lens.fov : 0;
  return { x: W / 2 + v.x * k, y: H / 2 - v.y * k, dist: Math.hypot(v.x, v.y, v.z) };
};

export const lit = (lens, x, y, W, H) => Math.hypot(x - W / 2, y - H / 2) <= lens.circle / lens.fov * H;

const facesOf = (lens, W, H, spill, glass) => {
  const S = H / lens.fov, step = Math.hypot(W, H) / GRID / S, most = Math.min(Math.PI, spill ? Math.PI : lens.circle + step), over = glass ? GLASS_OVERLAP : OVERLAP;
  const box = FACES.map(() => [Infinity, -Infinity, Infinity, -Infinity]);
  for (let j = 0; j <= GRID; j++) for (let i = 0; i <= GRID; i++) {
    const x = (i / GRID - 0.5) * W / S, y = (j / GRID - 0.5) * H / S, th = Math.hypot(x, y);
    if (th > most) continue;
    const s = th > 1e-9 ? Math.sin(th) / th : 1, d = [x * s, y * s, -Math.cos(th)];
    FACES.forEach((R, k) => {
      const q = [0, 1, 2].map(c => d[0] * R[c] + d[1] * R[3 + c] + d[2] * R[6 + c]);
      if (-q[2] < Math.max(Math.abs(q[0]), Math.abs(q[1])) * (1 - 2 * step) || q[2] > -1e-6) return;
      const b = box[k], u = q[0] / -q[2], v = q[1] / -q[2];
      b[0] = Math.min(b[0], u); b[1] = Math.max(b[1], u); b[2] = Math.min(b[2], v); b[3] = Math.max(b[3], v);
    });
  }
  const lo = x => Math.max(x - 2 * step - over, -1 - over), hi = x => Math.min(x + 2 * step + over, 1 + over);
  return FACES.map((R, k) => ({ R, rect: [lo(box[k][0]), hi(box[k][1]), lo(box[k][2]), hi(box[k][3])] })).filter((_, k) => box[k][1] >= box[k][0]);
};

export const create = (T, pass, antialias, uniforms) => {
  const quad = (frag, u, extra = {}) => new pass.FullScreenQuad(new T.ShaderMaterial({ uniforms: u, vertexShader: VERT, fragmentShader: frag, blending: T.NoBlending, depthTest: false, depthWrite: false, ...extra }));
  const target = (w, h, samples) => {
    const t = new T.WebGLRenderTarget(w, h, { type: T.HalfFloatType, samples, magFilter: T.LinearFilter, minFilter: T.LinearFilter });
    t.depthTexture = new T.DepthTexture(w, h, T.FloatType);
    return t;
  };
  const u = { tColor: { value: null }, tDepth: { value: null }, lens: { value: new T.Vector3() }, rect: { value: new T.Vector4() }, size: { value: new T.Vector2() }, turn: { value: new T.Matrix3() } };
  const resample = quad(RESAMPLE, u, { defines: { TAPS: antialias ? 4 : 1 }, depthTest: true, depthWrite: true, depthFunc: T.AlwaysDepth });
  const copy = quad(COPY, { tColor: { value: null } });
  const maskU = { tColor: { value: null }, reach: { value: 1 } }, maskQuad = quad(MASK, maskU);
  const flat = target(1, 1, 0), camera = new T.PerspectiveCamera();
  camera.matrixAutoUpdate = camera.matrixWorldAutoUpdate = false;
  let made = new Map();
  const mask = new pass.Pass();
  mask.render = (rr, writeBuffer, readBuffer) => {
    maskU.tColor.value = readBuffer.texture;
    rr.setRenderTarget(mask.renderToScreen ? null : writeBuffer);
    maskQuad.render(rr);
  };
  return {
    mask,
    setReach(lens) { maskU.reach.value = lens.circle / lens.fov; },
    draw(rr, scene, main, lens, into, { spill, glass, encoded, sort }) {
      const W = into.width, H = into.height, faces = facesOf(lens, W, H, spill, glass);
      const S = Math.min(H / lens.fov * SHARP, MOST / Math.max(...faces.map(f => Math.max(f.rect[1] - f.rect[0], f.rect[3] - f.rect[2]))));
      const px = x => Math.max(Math.ceil(x * S / ROUND), 1) * ROUND;
      const old = made, auto = rr.shadowMap.autoUpdate, clear = rr.autoClear;
      made = new Map();
      if (flat.width !== W || flat.height !== H) flat.setSize(W, H);
      for (const f of faces) {
        f.size = [px(f.rect[1] - f.rect[0]), px(f.rect[3] - f.rect[2])];
        const key = f.size.join();
        if (!made.has(key)) { made.set(key, old.get(key) || target(...f.size, antialias ? 4 : 0)); old.delete(key); }
      }
      for (const t of old.values()) t.dispose();
      u.lens.value.set(lens.fov, main.near, main.far); u.size.value.set(W, H);
      faces.forEach((f, i) => {
        const t = made.get(f.size.join()), [l, r, b, tp] = f.rect.map(x => x * main.near), R = f.R;
        const turn = new T.Matrix4().set(R[0], R[1], R[2], 0, R[3], R[4], R[5], 0, R[6], R[7], R[8], 0, 0, 0, 0, 1);
        camera.near = main.near; camera.far = main.far;
        camera.projectionMatrix.makePerspective(l, r, tp, b, main.near, main.far);
        camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
        camera.matrixWorld.multiplyMatrices(main.matrixWorld, turn);
        camera.matrixWorldInverse.copy(camera.matrixWorld).invert();
        camera.matrix.copy(camera.matrixWorld);
        uniforms.c2vLens.value.set(lens.fov, W * SHARP * (antialias ? 2 : 1));
        uniforms.c2vTurn.value.setFromMatrix4(turn);
        sort(camera);
        rr.autoClear = true;
        t.isXRRenderTarget = encoded;
        t.texture.colorSpace = encoded ? T.SRGBColorSpace : T.NoColorSpace;
        rr.setRenderTarget(t);
        rr.render(scene, camera);
        rr.shadowMap.autoUpdate = false;
        u.tColor.value = t.texture; u.tDepth.value = t.depthTexture; u.rect.value.fromArray(f.rect); u.turn.value.setFromMatrix4(turn);
        rr.autoClear = i === 0;
        rr.setRenderTarget(flat);
        resample.render(rr);
      });
      rr.shadowMap.autoUpdate = auto; rr.autoClear = clear;
      uniforms.c2vLens.value.set(0, 0); uniforms.c2vTurn.value.identity();
      copy.material.uniforms.tColor.value = flat.texture;
      rr.setRenderTarget(into);
      copy.render(rr);
      return flat.depthTexture;
    },
  };
};
