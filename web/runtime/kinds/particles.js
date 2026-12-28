(() => {
  'use strict';
  const U = c2v.util;
  const TAU = Math.PI * 2, RAD = Math.PI / 180;
  const SPRITE = { dot: 0, square: 1, glow: 2, streak: 3, image: 4 };

  const vnoise = (seed, x, y) => {
    const h = (i, j) => U.hash01(seed, (Math.imul(i, 73856093) ^ Math.imul(j, 19349663)) | 0);
    const ix = Math.floor(x), iy = Math.floor(y), fx = x - ix, fy = y - iy;
    const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
    const a = h(ix, iy), b = h(ix + 1, iy), c = h(ix, iy + 1), d = h(ix + 1, iy + 1);
    return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy;
  };
  const fbm = (seed, x, y) => (vnoise(seed, x, y) * 0.6 + vnoise(seed + 31, x * 2.03, y * 2.03) * 0.3 + vnoise(seed + 77, x * 4.1, y * 4.1) * 0.1) * 2 - 1;
  U.fbm = fbm;

  const VERT = `#version 300 es
layout(location=0) in vec2 a_corner;
layout(location=1) in vec4 a_box;     // centre x, y, width, height (px)
layout(location=2) in vec4 a_color;   // rgba, not premultiplied
layout(location=3) in vec3 a_misc;    // rotation (rad), softness, sprite kind
uniform vec2 u_res;
out vec2 v_uv;
out vec4 v_color;
out vec3 v_misc;
out vec2 v_size;
void main() {
  float c = cos(a_misc.x), s = sin(a_misc.x);
  vec2 p = a_corner * a_box.zw;
  p = vec2(p.x * c - p.y * s, p.x * s + p.y * c) + a_box.xy;
  gl_Position = vec4(p.x / u_res.x * 2.0 - 1.0, 1.0 - p.y / u_res.y * 2.0, 0.0, 1.0);
  v_uv = a_corner;
  v_color = a_color;
  v_misc = a_misc;
  v_size = abs(a_box.zw);
}`;
  const FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
in vec4 v_color;
in vec3 v_misc;
in vec2 v_size;
uniform sampler2D u_tex;
out vec4 o;
void main() {
  float kind = v_misc.z, soft = v_misc.y, a = 1.0;
  if (kind < 0.5) {            // dot: anti-aliased disc, softness widens the edge inwards
    float r = length(v_uv) * 2.0;
    float aa = 2.0 / max(min(v_size.x, v_size.y), 1.0);
    a = 1.0 - smoothstep(1.0 - aa - soft, 1.0, r);
  } else if (kind < 1.5) {     // square
    vec2 d = (0.5 - abs(v_uv)) * v_size;
    a = clamp(min(d.x, d.y) + 0.5, 0.0, 1.0);
  } else if (kind < 2.5) {     // glow: a disc whose falloff runs from the rim (soft 0) to the centre (soft 1)
    float r = length(v_uv) * 2.0;
    float inner = 1.0 - max(soft, 0.05);
    a = 1.0 - smoothstep(inner, 1.0, r);
    a = a * a * (3.0 - 2.0 * a);
  } else if (kind < 3.5) {     // streak: head at +x, tail fades out, round across
    float across = 1.0 - smoothstep(0.25, 0.5, abs(v_uv.y));
    float along = clamp(v_uv.x + 0.5, 0.0, 1.0);
    a = across * along * along;
  } else {
    vec4 t = texture(u_tex, v_uv + 0.5);
    o = vec4(t.rgb * t.a * v_color.rgb, t.a) * v_color.a;
    return;
  }
  a *= v_color.a;
  o = vec4(v_color.rgb * a, a);
}`;

  const compile = (gl, type, src) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error('particles: ' + gl.getShaderInfoLog(s));
    return s;
  };
  const setupGL = cv => {
    const gl = cv.getContext('webgl2', { premultipliedAlpha: true, alpha: true, preserveDrawingBuffer: true, antialias: false, depth: false, stencil: false });
    if (!gl) throw new Error('particles: WebGL2 is not available');
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error('particles: ' + gl.getProgramInfoLog(prog));
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-0.5, -0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    const inst = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, inst);
    const STRIDE = 11 * 4;
    [[1, 4, 0], [2, 4, 16], [3, 3, 32]].forEach(([loc, n, off]) => {
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, n, gl.FLOAT, false, STRIDE, off);
      gl.vertexAttribDivisor(loc, 1);
    });
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([255, 255, 255, 255]));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return { gl, prog, vao, inst, tex, uRes: gl.getUniformLocation(prog, 'u_res'), data: new Float32Array(0) };
  };

  const loadImage = async url => { const img = new Image(); img.src = url; await img.decode(); return img; };
  const opaquePoints = img => {
    const n = 256, k = Math.min(1, n / Math.max(img.naturalWidth, img.naturalHeight));
    const w = Math.max(1, Math.round(img.naturalWidth * k)), h = Math.max(1, Math.round(img.naturalHeight * k));
    const cv = document.createElement('canvas');
    cv.width = w; cv.height = h;
    const x = cv.getContext('2d', { willReadFrequently: true });
    x.drawImage(img, 0, 0, w, h);
    const d = x.getImageData(0, 0, w, h).data, pts = [];
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) if (d[(j * w + i) * 4 + 3] > 127) pts.push((i + 0.5) / w, (j + 0.5) / h);
    return pts;
  };

  const effective = (p, ctx) => {
    const pr = p.preset && p.preset !== 'none' ? ((U.presets.particles || {})[p.preset] || {}).params : null;
    if (!pr) return p;
    const own = Object.keys((ctx.node.layer && ctx.node.layer.params) || {});
    for (const e of ctx.node.chain || []) if (e.kind === 'animate' && e.params && String(e.params.property).startsWith('params.')) own.push(e.params.property.slice(7));
    const out = Object.assign({}, p, pr);
    for (const k of own) out[k] = p[k];
    return out;
  };

  const colorList = cs => (Array.isArray(cs) && cs.length ? cs : ['#ffffff']).map(c => U.parseColor(c) || [255, 255, 255, 1]);

  const rateSource = node => {
    let v = node.layer.params && node.layer.params.rate;
    for (const e of node.chain) if (e.kind === 'animate' && e.params && e.params.property === 'params.rate') v = e.params.value;
    return U.hasAnim(v) ? v : null;
  };
  const rateTable = (el, src, p, ctx) => {
    const s0 = p.emit_start - p.prewarm, dt = 1 / (ctx.fps * 4), n = Math.ceil((ctx.duration - s0) / dt) + 2;
    const key = JSON.stringify([src, s0, n, ctx.fps]);
    if (el._rate && el._rate.key === key) return el._rate;
    const rate = b => Math.max(0, +U.resolve(src, b, ctx.scope) || 0);
    const cum = new Float64Array(n);
    let prev = rate(s0);
    for (let i = 1; i < n; i++) { const r = rate(s0 + i * dt); cum[i] = cum[i - 1] + (prev + r) / 2 * dt; prev = r; }
    return (el._rate = { key, s0, dt, cum });
  };
  const countAt = (tab, t) => {
    const f = (t - tab.s0) / tab.dt, i = Math.floor(f);
    if (i < 0) return 0;
    if (i >= tab.cum.length - 1) return tab.cum[tab.cum.length - 1];
    return tab.cum[i] + (tab.cum[i + 1] - tab.cum[i]) * (f - i);
  };
  const timeOf = (tab, c) => {
    let lo = 0, hi = tab.cum.length - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tab.cum[m] < c) lo = m; else hi = m; }
    const a = tab.cum[lo], b = tab.cum[hi];
    return tab.s0 + (lo + (b > a ? (c - a) / (b - a) : 0)) * tab.dt;
  };
  const outlinePoints = (el, p, ctx) => {
    const node = ctx.scope.ids && ctx.scope.ids[p.emitter_layer];
    const o = node && node.finalEpoch === U.epoch && (node.content || node.el)._c2vOutline;
    if (!o || !o.subs.length || !o.svg.isConnected) return [];
    const P = c2v.paths, L = P.length(o.subs), m = o.svg.getScreenCTM();
    if (!(L > 0) || !m) return [];
    const R = el.getBoundingClientRect(), kx = ctx.W / (R.width || 1), ky = ctx.H / (R.height || 1), N = 600, out = [];
    for (let i = 0; i < N; i++) {
      const q = P.at(o.subs, (i + 0.5) / N * L), c = new DOMPoint(q.x, q.y).matrixTransform(m);
      out.push((c.x - R.left) * kx, (c.y - R.top) * ky);
    }
    return out;
  };

  const simulate = (p, ctx, src) => {
    const img = src;
    const W = ctx.W, H = ctx.H, t = ctx.t;
    const seed = (p.seed | 0) * 7919;
    const r = (n, id) => U.hash01(seed + n, id);
    const life = Math.max(p.lifetime, 0.01), lmax = life * (1 + p.lifetime_var);
    const end = p.emit_end < 0 ? ctx.duration : p.emit_end;
    const births = [];
    if (src && src.rate) {
      const tab = src.rate;
      const i0 = Math.max(1, Math.ceil(countAt(tab, t - lmax) - 1e-9)), i1 = Math.floor(countAt(tab, Math.min(t, end)) + 1e-9);
      for (let i = i0; i <= i1; i++) births.push(i, timeOf(tab, i));
    } else if (p.rate > 0) {
      const s0 = p.emit_start - p.prewarm;
      const i0 = Math.max(0, Math.ceil((t - lmax - s0) * p.rate - 1e-9));
      const i1 = Math.floor((Math.min(t, end) - s0) * p.rate + 1e-9);
      for (let i = i0; i <= i1; i++) births.push(i, s0 + i / p.rate);
    }
    (Array.isArray(p.bursts) ? p.bursts : []).forEach((b, k) => {
      const [tb, n] = Array.isArray(b) ? b : [b.t, b.count];
      if (!(t >= tb && t < tb + lmax)) return;
      for (let j = 0; j < n; j++) births.push(1e7 * (k + 1) + j, tb);
    });
    const cols = colorList(p.colors), nc = cols.length;
    const at = (v, b) => (typeof v === 'number' ? v : +U.resolve(v, b, ctx.scope));
    const ew = p.emitter_width * W, eh = p.emitter_height * H;
    const ea = p.emitter_angle * RAD, ec = Math.cos(ea), es = Math.sin(ea);
    const g = [(p.gravity || [0, 0])[0] * H, (p.gravity || [0, 0])[1] * H], k = p.drag;
    const kind = SPRITE[p.sprite] ?? 0;
    const turb = p.turbulence * H, tsc = 1 / Math.max(p.turbulence_scale * H, 1e-6);
    const out = [];
    for (let q = 0; q < births.length; q += 2) {
      const id = births[q], b = births[q + 1];
      const L = life * (1 + p.lifetime_var * (2 * r(1, id) - 1));
      const a = t - b;
      if (a < 0 || a >= L) continue;
      const f = a / L;
      let ox = 0, oy = 0;
      const u = r(2, id), v = r(3, id);
      switch (p.emitter) {
        case 'line': ox = (u - 0.5) * ew; break;
        case 'box': ox = (u - 0.5) * ew; oy = (v - 0.5) * eh; break;
        case 'circle': case 'ring': {
          const rr = p.emitter === 'ring' ? 1 : Math.sqrt(v), th = u * TAU;
          ox = Math.cos(th) * ew / 2 * rr; oy = Math.sin(th) * eh / 2 * rr; break;
        }
        case 'image': if (img && img.pts && img.pts.length) {
          const m = Math.min(Math.floor(u * img.pts.length / 2), img.pts.length / 2 - 1) * 2;
          const bw = ew || W, bh = eh || H;
          ox = (img.pts[m] - 0.5) * bw + (v - 0.5) * bw / 256; oy = (img.pts[m + 1] - 0.5) * bh + (r(4, id) - 0.5) * bh / 256;
        } break;
        default: break;
      }
      const cx = at(p.x, b) * W, cy = at(p.y, b) * H;
      let px0 = cx + ox * ec - oy * es, py0 = cy + ox * es + oy * ec;
      if (p.emitter === 'layer') {
        const o = src && src.outline;
        if (!o || !o.length) continue;
        const m = Math.min(Math.floor(u * o.length / 2), o.length / 2 - 1) * 2;
        px0 = o[m]; py0 = o[m + 1];
      }
      let dir = p.direction * RAD;
      if (p.radial) { const dx = px0 - cx, dy = py0 - cy; if (dx * dx + dy * dy > 1e-6) dir = Math.atan2(dy, dx); }
      dir += (r(5, id) - 0.5) * p.spread * RAD;
      const sp = p.speed * H * (1 + p.speed_var * (2 * r(6, id) - 1));
      const vx0 = Math.cos(dir) * sp, vy0 = Math.sin(dir) * sp;
      let x, y, vx, vy;
      if (Math.abs(k) < 1e-6) {
        x = px0 + vx0 * a + 0.5 * g[0] * a * a; y = py0 + vy0 * a + 0.5 * g[1] * a * a;
        vx = vx0 + g[0] * a; vy = vy0 + g[1] * a;
      } else {
        const e = Math.exp(-k * a), m = (1 - e) / k;
        x = px0 + (vx0 - g[0] / k) * m + g[0] / k * a; y = py0 + (vy0 - g[1] / k) * m + g[1] / k * a;
        vx = vx0 * e + g[0] / k * (1 - e); vy = vy0 * e + g[1] / k * (1 - e);
      }
      if (turb > 0) {
        const ramp = 1 - Math.exp(-3 * a), z = t * p.turbulence_speed;
        const nx = fbm(seed + 101, x * tsc + z, y * tsc), ny = fbm(seed + 202, x * tsc, y * tsc + z);
        x += turb * ramp * nx;
        y += turb * ramp * ny;
      }
      const sv = 1 + p.size_var * (2 * r(7, id) - 1);
      const s0 = p.size * sv, s1 = (p.size_end < 0 ? p.size : p.size_end) * sv;
      const size = (s0 + (s1 - s0) * f) * H;
      const o1 = p.opacity_end < 0 ? p.opacity : p.opacity_end;
      const fade = Math.min(p.fade_in > 0 ? f / p.fade_in : 1, p.fade_out > 0 ? (1 - f) / p.fade_out : 1, 1);
      const tw = p.twinkle > 0 ? 1 - p.twinkle * (0.5 - 0.5 * Math.cos((p.twinkle_speed * a + r(13, id)) * TAU)) : 1;
      const alpha = (p.opacity + (o1 - p.opacity) * f) * Math.max(fade, 0) * p.opacity_scale * tw;
      if (alpha <= 0 || size <= 0) continue;
      let col;
      if (p.color_mode === 'life' && nc > 1) {
        const pos = f * (nc - 1), i = Math.min(Math.floor(pos), nc - 2), w = pos - i;
        col = cols[i].map((c, j) => c + (cols[i + 1][j] - c) * w);
      } else col = cols[Math.min(Math.floor(r(8, id) * nc), nc - 1)];
      let rot = (p.rotation + p.rotation_var * (2 * r(9, id) - 1) + (p.spin + p.spin_var * (2 * r(10, id) - 1)) * a) * RAD;
      let w = size * (kind === 1 || kind === 4 ? Math.sqrt(p.aspect) : 1), h = size / (kind === 1 || kind === 4 ? Math.sqrt(p.aspect) : 1);
      if (p.flip > 0) h *= Math.cos((p.flip * a + r(11, id)) * TAU);
      if (kind === 3) {
        const vv = Math.hypot(vx, vy);
        rot = Math.atan2(vy, vx);
        w = Math.max(size, vv * p.streak_length); h = size;
        x -= Math.cos(rot) * (w / 2 - size / 2); y -= Math.sin(rot) * (w / 2 - size / 2);
      }
      const soft = Math.min(1, Math.max(0, p.softness + p.softness_var * (2 * r(12, id) - 1)));
      out.push(x, y, w, h, col[0] / 255, col[1] / 255, col[2] / 255, alpha * (col[3] ?? 1), rot, soft, kind);
    }
    const n = out.length / 11, max = Math.max(1, p.max_particles | 0);
    return n > max ? out.slice((n - max) * 11) : out;
  };

  c2v.util.particlesAt = (p, ctx) => simulate(effective(p, ctx), ctx, null);

  c2v.registerLayer('particles', {
    raw: ['x', 'y'],
    refs: layer => ((layer.params || {}).emitter === 'layer' && (layer.params || {}).emitter_layer ? [layer.params.emitter_layer] : []),
    create(el, p, ctx) {
      el._cv = document.createElement('canvas');
      el._cv.style.display = 'block';
      el.appendChild(el._cv);
    },
    async load(el, p0, ctx) {
      const p = effective(p0, ctx);
      if (p.emitter === 'image' && p.emitter_image) el._emit = { pts: opaquePoints(await loadImage(ctx.media(p.emitter_image))) };
      if (p.sprite === 'image' && p.sprite_image) el._sprite = await loadImage(ctx.media(p.sprite_image));
    },
    update(el, p0, ctx) {
      const p = effective(p0, ctx);
      const W = ctx.W, H = ctx.H, cv = el._cv;
      el.style.width = W + 'px';
      el.style.height = H + 'px';
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; cv.style.width = W + 'px'; cv.style.height = H + 'px'; }
      if (!el._gl) {
        el._gl = setupGL(cv);
        if (el._sprite) {
          const { gl, tex } = el._gl;
          gl.bindTexture(gl.TEXTURE_2D, tex);
          gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, el._sprite);
        }
      }
      const rs = rateSource(ctx.node);
      const src = { pts: el._emit ? el._emit.pts : null, outline: p.emitter === 'layer' ? outlinePoints(el, p, ctx) : null,
        rate: rs ? rateTable(el, rs, p, ctx) : null };
      const parts = simulate(p, ctx, src);
      const g = el._gl, gl = g.gl, n = parts.length / 11;
      if (g.data.length < parts.length) g.data = new Float32Array(Math.max(parts.length, g.data.length * 2));
      g.data.set(parts);
      gl.viewport(0, 0, W, H);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      if (!n) return;
      gl.useProgram(g.prog);
      gl.uniform2f(g.uRes, W, H);
      gl.bindVertexArray(g.vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, g.inst);
      gl.bufferData(gl.ARRAY_BUFFER, g.data.subarray(0, parts.length), gl.DYNAMIC_DRAW);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, g.tex);
      gl.enable(gl.BLEND);
      if (p.blend === 'add') gl.blendFunc(gl.ONE, gl.ONE);
      else gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n);
    },
  });
})();
