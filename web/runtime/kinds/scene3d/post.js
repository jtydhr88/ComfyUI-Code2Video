(() => {
  'use strict';
  const U = c2v.util;
  const { color } = c2v.scene3d;

  const BOKEH_MAIN = `float c2vBlur( float vz ) { return clamp( ( focus + vz ) * aperture, -maxblur, maxblur ); }
		void main() {
			float z0 = getViewZ( getDepth( vUv ) );
			float b0 = abs( c2vBlur( z0 ) );
			float r0 = 0.4 * b0 * float( textureSize( tColor, 0 ).x );
			int count = int( clamp( ceil( 3.14159265 * r0 * r0 / 4.0 ), 32.0, 128.0 ) );
			float phi = fract( 52.9829189 * fract( dot( floor( gl_FragCoord.xy ), vec2( 0.06711056, 0.00583715 ) ) ) ) * 6.2831853;
			vec4 col = texture2D( tColor, vUv );
			float wsum = 1.0;
			for ( int i = 1; i < count; i ++ ) {
				float r = sqrt( ( float( i ) + 0.5 ) / float( count ) );
				float th = float( i ) * 2.39996323 + phi;
				vec2 q = vUv + vec2( cos( th ), sin( th ) ) * vec2( 1.0, aspect ) * 0.4 * b0 * r;
				float zi = getViewZ( getDepth( q ) );
				float w = zi <= z0 + 1e-4 ? 1.0 : clamp( abs( c2vBlur( zi ) ) / max( b0 * r, 1e-6 ), 0.0, 1.0 );
				col += texture2D( tColor, q ) * w; wsum += w;
			}
			gl_FragColor = col / wsum;
		}`;

  const AIR_STEPS = 48;
  const LENS_VIEW = `uniform vec3 lens;
		vec3 c2vLensView( vec2 p, vec2 size, float d ) {
			vec2 e = ( p - size * 0.5 ) * lens.x / size.y;
			float th = length( e );
			return vec3( e * ( th > 1e-6 ? sin( th ) / th : 1.0 ), - cos( th ) ) * ( lens.y * lens.z / ( lens.z - ( lens.z - lens.y ) * d ) );
		}`;
  const AIR_FRAG = `${LENS_VIEW}
		uniform sampler2D tColor;
		uniform sampler2D tDepth;
		uniform mat4 invProj;
		uniform mat4 cam;
		uniform vec4 fog;
		uniform vec4 fogRange;
		uniform vec4 vpos[4];
		uniform vec4 vdir[4];
		uniform vec4 vcol[4];
		uniform vec4 vrange[4];
		uniform int n;
		varying vec2 vUv;
		float c2vAtten( float d, float cutoff ) {
			float f = 1.0 / max( d * d, 0.01 );
			if ( cutoff > 0.0 ) { float q = clamp( 1.0 - pow( d / cutoff, 4.0 ), 0.0, 1.0 ); f *= q * q; }
			return f;
		}
		void main() {
			vec4 c = texture2D( tColor, vUv );
			float d = texture2D( tDepth, vUv ).x;
			vec4 vh = invProj * vec4( vUv * 2.0 - 1.0, min( d, 1.0 ) * 2.0 - 1.0, 1.0 );
			vec3 vp = lens.x > 0.0 ? c2vLensView( gl_FragCoord.xy, vec2( textureSize( tDepth, 0 ) ), min( d, 1.0 ) ) : vh.xyz / vh.w;
			if ( d < 1.0 && fog.a > 0.0 ) {
				float f = clamp( ( ( lens.x > 0.0 ? length( vp ) : -vp.z ) - fogRange.x ) / max( fogRange.y - fogRange.x, 1e-5 ), 0.0, 1.0 );
				c = vec4( c.rgb * ( 1.0 - f ) + fog.rgb * f * c.a, c.a );
			}
			vec3 eye = ( cam * vec4( 0.0, 0.0, 0.0, 1.0 ) ).xyz;
			vec3 ray = ( cam * vec4( vp, 1.0 ) ).xyz - eye;
			float tmax = length( ray );
			vec3 rd = ray / max( tmax, 1e-6 );
			vec3 acc = vec3( 0.0 );
			for ( int i = 0; i < 4; i++ ) {
				if ( i >= n ) break;
				vec3 centre = vpos[ i ].xyz + vdir[ i ].xyz * vrange[ i ].x * 0.5;
				vec3 oc = eye - centre;
				float b = dot( oc, rd );
				float disc = b * b - ( dot( oc, oc ) - vrange[ i ].z * vrange[ i ].z );
				if ( disc <= 0.0 ) continue;
				float s = sqrt( disc );
				float t0 = max( -b - s, 0.0 ), t1 = min( -b + s, tmax );
				if ( t1 <= t0 ) continue;
				float dt = ( t1 - t0 ) / ${AIR_STEPS}.0;
				vec3 sum = vec3( 0.0 );
				for ( int k = 0; k < ${AIR_STEPS}; k++ ) {
					vec3 x = eye + rd * ( t0 + ( float( k ) + 0.5 ) * dt );
					vec3 v = x - vpos[ i ].xyz;
					float dist = length( v );
					float ca = dot( v / max( dist, 1e-6 ), vdir[ i ].xyz );
					sum += vcol[ i ].rgb * smoothstep( vdir[ i ].w, vcol[ i ].w, ca ) * c2vAtten( dist, vrange[ i ].y );
				}
				acc += sum * dt * vpos[ i ].w;
			}
			float m = max( acc.r, max( acc.g, acc.b ) );
			gl_FragColor = vec4( c.rgb + acc, clamp( c.a + ( 1.0 - c.a ) * m, 0.0, 1.0 ) );
		}`;

  const AO_VIEW = `${LENS_VIEW}
		uniform sampler2D tDepth;
		uniform mat4 invProj;
		uniform float radius;
		uniform float strength;
		uniform float pscale;
		uniform float maxpx;
		vec4 c2vView( ivec2 p, vec2 size ) {
			ivec2 q = clamp( p, ivec2( 0 ), ivec2( size ) - 1 );
			float d = texelFetch( tDepth, q, 0 ).x;
			vec4 vh = invProj * vec4( ( vec2( q ) + 0.5 ) / size * 2.0 - 1.0, min( d, 1.0 ) * 2.0 - 1.0, 1.0 );
			return vec4( lens.x > 0.0 ? c2vLensView( vec2( q ) + 0.5, size, min( d, 1.0 ) ) : vh.xyz / vh.w, d < 1.0 ? 1.0 : 0.0 );
		}
		float c2vZ( vec3 p ) { return lens.x > 0.0 ? length( p ) : -p.z; }`;
  const AO_RAW = `${AO_VIEW}
		void main() {
			vec2 size = vec2( textureSize( tDepth, 0 ) );
			ivec2 p = ivec2( gl_FragCoord.xy );
			vec4 c = c2vView( p, size );
			gl_FragColor = vec4( 0.0 );
			if ( c.w == 0.0 ) return;
			vec3 P = c.xyz;
			vec3 l = c2vView( p - ivec2( 1, 0 ), size ).xyz, r = c2vView( p + ivec2( 1, 0 ), size ).xyz;
			vec3 u = c2vView( p + ivec2( 0, 1 ), size ).xyz, b = c2vView( p - ivec2( 0, 1 ), size ).xyz;
			vec3 dx = ( abs( l.z - P.z ) < abs( r.z - P.z ) && l != P ) || r == P ? P - l : r - P;
			vec3 dy = ( abs( b.z - P.z ) < abs( u.z - P.z ) && b != P ) || u == P ? P - b : u - P;
			vec3 cr = cross( dx, dy );
			if ( dot( cr, cr ) <= 0.0 ) return;
			vec3 n = normalize( cr );
			#if PERSP
			vec3 toward = -P;
			float rpx = radius * pscale / max( c2vZ( P ), 1e-6 );
			#else
			vec3 toward = vec3( 0.0, 0.0, 1.0 );
			float rpx = radius * pscale;
			#endif
			if ( dot( n, toward ) < 0.0 ) n = -n;
			float rad = min( rpx, maxpx );
			if ( rad < 1.0 ) return;
			float phi = fract( 52.9829189 * fract( dot( gl_FragCoord.xy, vec2( 0.06711056, 0.00583715 ) ) ) ) * 6.2831853;
			float occ = 0.0;
			for ( int i = 0; i < 16; i++ ) {
				float a = sqrt( ( float( i ) + 0.5 ) / 16.0 ), th = float( i ) * 2.39996323 + phi;
				vec4 q = c2vView( p + ivec2( round( vec2( cos( th ), sin( th ) ) * a * rad ) ), size );
				if ( q.w == 0.0 ) continue;
				vec3 v = q.xyz - P;
				float vv = dot( v, v );
				occ += max( dot( v, n ) * inversesqrt( vv + 1e-12 ) - 0.05, 0.0 ) * max( 1.0 - vv / ( radius * radius ), 0.0 );
			}
			gl_FragColor = vec4( clamp( occ / 8.0, 0.0, 1.0 ), 0.0, 0.0, 1.0 );
		}`;
  const AO_APPLY = `${AO_VIEW}
		uniform sampler2D tColor;
		uniform sampler2D tAo;
		void main() {
			vec2 size = vec2( textureSize( tDepth, 0 ) );
			ivec2 p = ivec2( gl_FragCoord.xy );
			vec4 c = texelFetch( tColor, p, 0 );
			vec4 v0 = c2vView( p, size );
			gl_FragColor = c;
			if ( v0.w == 0.0 ) return;
			float s = 0.0, w = 0.0;
			for ( int dy = -2; dy <= 2; dy++ ) for ( int dx = -2; dx <= 2; dx++ ) {
				ivec2 q = p + ivec2( dx, dy );
				vec4 vq = c2vView( q, size );
				float k = vq.w > 0.0 && abs( c2vZ( vq.xyz ) - c2vZ( v0.xyz ) ) <= 0.02 * abs( c2vZ( v0.xyz ) ) + 0.1 * radius ? 1.0 : 0.0;
				s += texelFetch( tAo, clamp( q, ivec2( 0 ), ivec2( size ) - 1 ), 0 ).x * k;
				w += k;
			}
			float o = s / max( w, 1.0 ) * strength;
			gl_FragColor = vec4( c.rgb * ( 1.0 - o ), c.a + ( 1.0 - c.a ) * o );
		}`;

  const SPARK_VERT = `in vec2 corner;
		in vec4 a0;
		in vec4 a1;
		in vec4 a2;
		uniform vec2 size;
		out vec2 vOff;
		flat out vec4 vA;
		flat out vec4 vB;
		flat out vec3 vC;
		void main() {
			vec2 off = corner * ( a0.z + 1.0 );
			vec2 px = a0.xy + off;
			gl_Position = vec4( px.x / size.x * 2.0 - 1.0, 1.0 - px.y / size.y * 2.0, 0.0, 1.0 );
			vOff = off; vA = a0; vB = a1; vC = a2.rgb;
		}`;
  const SPARK_FRAG = `precision highp float;
		uniform sampler2D tDepth;
		uniform vec4 cam;
		in vec2 vOff;
		flat in vec4 vA;
		flat in vec4 vB;
		flat in vec3 vC;
		out vec4 fragColor;
		void main() {
			float k = 1.0 - smoothstep( 1.0 - vB.z - vB.y, 1.0, length( vOff ) / vA.z );
			float d = texelFetch( tDepth, ivec2( gl_FragCoord.xy ), 0 ).x;
			float fade = 1.0;
			if ( d < 1.0 ) {
				float n = cam.x, f = cam.y;
				float z = cam.z > 0.5 ? n * f / ( f - ( f - n ) * d ) : n + d * ( f - n );
				fade = clamp( ( z - vA.w ) / max( vB.x, 1e-6 ), 0.0, 1.0 );
			}
			vec3 rgb = vC * ( k * fade );
			fragColor = vec4( rgb, min( max( rgb.r, max( rgb.g, rgb.b ) ), 1.0 ) );
		}`;
  const SPARK_MIX = `uniform sampler2D tColor;
		uniform sampler2D tSparks;
		void main() {
			ivec2 p = ivec2( gl_FragCoord.xy );
			vec4 c = texelFetch( tColor, p, 0 ), q = texelFetch( tSparks, p, 0 );
			gl_FragColor = vec4( c.rgb + q.rgb, c.a + ( 1.0 - c.a ) * q.a );
		}`;
  const BRIGHT = `uniform sampler2D tColor;
		uniform sampler2D tDepth;
		uniform float threshold;
		uniform vec3 bg;
		vec3 c2vBright( vec3 c ) {
			float lum = dot( c, vec3( 0.2126, 0.7152, 0.0722 ) );
			return c * ( smoothstep( threshold - 0.1, threshold + 0.1, lum ) * max( lum - threshold, 0.0 ) / max( lum, 1e-4 ) );
		}
		void main() {
			ivec2 p = ivec2( gl_FragCoord.xy ) * 2, hi = textureSize( tColor, 0 ) - 1;
			vec3 s = vec3( 0.0 );
			for ( int j = 0; j < 2; j++ ) for ( int i = 0; i < 2; i++ ) {
				ivec2 q = min( p + ivec2( i, j ), hi );
				vec3 c = texelFetch( tColor, q, 0 ).rgb;
				if ( texelFetch( tDepth, q, 0 ).x >= 1.0 ) c = max( c - bg, 0.0 );
				s += c2vBright( c );
			}
			gl_FragColor = vec4( s * 0.25, 1.0 );
		}`;
  const DOWN = `uniform sampler2D tSrc;
		void main() {
			ivec2 p = ivec2( gl_FragCoord.xy ) * 2, hi = textureSize( tSrc, 0 ) - 1;
			gl_FragColor = ( texelFetch( tSrc, min( p, hi ), 0 ) + texelFetch( tSrc, min( p + ivec2( 1, 0 ), hi ), 0 ) +
				texelFetch( tSrc, min( p + ivec2( 0, 1 ), hi ), 0 ) + texelFetch( tSrc, min( p + ivec2( 1, 1 ), hi ), 0 ) ) * 0.25;
		}`;
  const BLUR = `uniform sampler2D tSrc;
		uniform vec2 dir;
		uniform float sigma;
		uniform int taps;
		void main() {
			ivec2 p = ivec2( gl_FragCoord.xy ), hi = textureSize( tSrc, 0 ) - 1, d = ivec2( dir );
			vec4 s = vec4( 0.0 );
			float w = 0.0;
			for ( int i = -taps; i <= taps; i++ ) {
				float k = exp( -0.5 * float( i * i ) / ( sigma * sigma ) );
				s += texelFetch( tSrc, clamp( p + d * i, ivec2( 0 ), hi ), 0 ) * k;
				w += k;
			}
			gl_FragColor = s / w;
		}`;
  const MIX = `uniform sampler2D tColor;
		uniform sampler2D tB[5];
		uniform float sc[5];
		uniform float strength;
		vec3 c2vUp( sampler2D t, vec2 p, float s ) {
			vec2 q = p / s - 0.5, i = floor( q ), f = q - i;
			ivec2 hi = textureSize( t, 0 ) - 1, a = ivec2( i );
			vec3 t00 = texelFetch( t, clamp( a, ivec2( 0 ), hi ), 0 ).rgb, t10 = texelFetch( t, clamp( a + ivec2( 1, 0 ), ivec2( 0 ), hi ), 0 ).rgb;
			vec3 t01 = texelFetch( t, clamp( a + ivec2( 0, 1 ), ivec2( 0 ), hi ), 0 ).rgb, t11 = texelFetch( t, clamp( a + ivec2( 1, 1 ), ivec2( 0 ), hi ), 0 ).rgb;
			return mix( mix( t00, t10, f.x ), mix( t01, t11, f.x ), f.y );
		}
		void main() {
			vec2 p = gl_FragCoord.xy;
			vec4 c = texelFetch( tColor, ivec2( p ), 0 );
			vec3 b = ( c2vUp( tB[ 0 ], p, sc[ 0 ] ) + c2vUp( tB[ 1 ], p, sc[ 1 ] ) + c2vUp( tB[ 2 ], p, sc[ 2 ] ) + c2vUp( tB[ 3 ], p, sc[ 3 ] ) +
				c2vUp( tB[ 4 ], p, sc[ 4 ] ) ) * ( strength / 5.0 );
			float m = min( max( b.r, max( b.g, b.b ) ), 1.0 );
			gl_FragColor = vec4( c.rgb + b, c.a + ( 1.0 - c.a ) * m );
		}`;
  const bloomPlan = (W, H, radius) => {
    const want = [0, 1, 2, 3, 4].map(j => { const sp = radius * 2 ** (j - 4) * H; return [Math.min(Math.max(Math.floor(Math.log2(Math.max(sp, 1e-9))) - 2, 0), 9), sp]; });
    const sizes = [[Math.max(Math.floor(W / 2), 1), Math.max(Math.floor(H / 2), 1)]];
    while (sizes.length <= Math.max(...want.map(w => w[0])) && Math.min(...sizes[sizes.length - 1]) > 2) {
      const l = sizes[sizes.length - 1];
      sizes.push([Math.max(Math.floor(l[0] / 2), 1), Math.max(Math.floor(l[1] / 2), 1)]);
    }
    return { sizes, scales: want.map(([lv, sp]) => { lv = Math.min(lv, sizes.length - 1); const sig = Math.max(sp / 2 ** (lv + 1), 1e-3); return [lv, sig, Math.min(Math.ceil(3 * sig), 32)]; }) };
  };

  const airOf = (T, s, p) => {
    const vols = s.lights.flatMap(l => l.vols || []).slice(0, 4);
    const fog = p.fog && (U.parseColor(p.fog) || [1]).at(-1) > 0;
    if (!fog && !vols.length) return null;
    return { fog: fog ? { color: color(T, p.fog), near: p.fog_near, far: p.fog_far } : null, vols };
  };

  Object.assign(c2v.scene3d, { BOKEH_MAIN, AIR_FRAG, AO_RAW, AO_APPLY, SPARK_VERT, SPARK_FRAG, SPARK_MIX, BRIGHT,
    DOWN, BLUR, MIX, bloomPlan, airOf });
})();
