// The WebGL pass chain (ping-pong framebuffers, per-pass access to the effect's input, uniform conventions) is
// ported from VideoFlow's WebGLEffectCompositor (https://github.com/ybouane/VideoFlow, Apache-2.0); see THIRD_PARTY.md.
(() => {
  'use strict';
  c2v.effects = {};

  const VERT = 'attribute vec2 a_position; varying vec2 v_uv;\nvoid main() { v_uv = a_position * 0.5 + 0.5; gl_Position = vec4(a_position, 0.0, 1.0); }';
  const PREAMBLE = `
float luminance(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
vec4 sampleEdge(sampler2D tex, vec2 uv, int mode) {
  if (mode == 1) { if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) return vec4(0.0); return texture2D(tex, uv); }
  else if (mode == 2) { vec2 m = mod(floor(uv), 2.0); vec2 f = fract(uv); uv = mix(f, 1.0 - f, m); return texture2D(tex, uv); }
  return texture2D(tex, clamp(uv, 0.0, 1.0));
}
float valueNoise(vec2 p) {
  vec2 i = floor(p); vec2 f = fract(p); vec2 u = f * f * (3.0 - 2.0 * f);
  float a = hash21(i), b = hash21(floor(i + vec2(1.5, 0.5))), c = hash21(floor(i + vec2(0.5, 1.5))), d = hash21(floor(i + 1.5));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}
float fbm(vec2 p) { float v = 0.0; float amp = 0.5; for (int i = 0; i < 4; i++) { v += amp * valueNoise(p); p *= 2.02; amp *= 0.5; } return v; }
mat2 rotate2d(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
vec3 srgbToLinear(vec3 c) { return pow(c, vec3(2.2)); }
vec3 linearToSrgb(vec3 c) { return pow(c, vec3(1.0 / 2.2)); }
vec4 unpremul(vec4 c) { return c.a > 0.0 ? vec4(c.rgb / c.a, c.a) : vec4(0.0); }
vec4 premul(vec4 c) { return vec4(c.rgb * c.a, c.a); }
`;
  const GLTYPE = { number: 'float', int: 'int', bool: 'bool', enum: 'int', color: 'vec4', vec2: 'vec2', vec3: 'vec3', vec4: 'vec4', image: 'sampler2D' };
  const effectFragment = (params, glsl, original) => {
    let uni = '';
    for (const [n, d] of Object.entries(params || {})) {
      if (d.type === 'curve') uni += `uniform vec2 u_${n}[8];\nuniform int u_${n}Count;\n`;
      else if (d.type === 'matrix') uni += `uniform float u_${n}[20];\n`;
      else uni += `uniform ${GLTYPE[d.type] || 'float'} u_${n};\n`;
      if (d.type === 'image') uni += `uniform vec2 u_${n}Size;\n`;
    }
    return `precision highp float;
uniform sampler2D u_texture;
${original ? 'uniform sampler2D u_originalTexture;\n' : ''}uniform sampler2D u_mask;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_frame;
${uni}varying vec2 v_uv;
${c2v.util.hashGlsl}${PREAMBLE}
${glsl}
void main() { gl_FragColor = effect(u_texture, v_uv, u_resolution); }`;
  };
  const transitionFragment = glsl => `precision highp float;
uniform sampler2D u_from;
uniform sampler2D u_to;
uniform float progress;
uniform float ratio;
uniform vec2 u_resolution;
varying vec2 v_uv;
vec4 getFromColor(vec2 uv) { return texture2D(u_from, uv); }
vec4 getToColor(vec2 uv) { return texture2D(u_to, uv); }
${c2v.util.hashGlsl}
${glsl}
void main() { gl_FragColor = transition(v_uv); }`;

  const GL = {
    canvas: null, gl: null, progs: new Map(), w: 0, h: 0, tex: {}, fbo: {},
    init() {
      if (this.gl) return this.gl;
      this.canvas = document.createElement('canvas');
      const gl = this.canvas.getContext('webgl', { premultipliedAlpha: true, alpha: true, preserveDrawingBuffer: true, antialias: false, depth: false, stencil: false });
      if (!gl) throw new Error('effects: WebGL is not available');
      this.gl = gl;
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      for (const k of ['in', 'in2', 'mask', 'a', 'b', 'save']) this.tex[k] = this.texture();
      for (const k of ['a', 'b', 'save']) {
        this.fbo[k] = gl.createFramebuffer();
        gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbo[k]);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.tex[k], 0);
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      return gl;
    },
    texture() {
      const gl = this.gl, t = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
      return t;
    },
    size(w, h) {
      const gl = this.init();
      w = Math.max(1, Math.ceil(w)); h = Math.max(1, Math.ceil(h));
      if (w !== this.w || h !== this.h) {
        this.w = w; this.h = h;
        this.canvas.width = w; this.canvas.height = h;
        for (const k of ['a', 'b', 'save']) {
          gl.bindTexture(gl.TEXTURE_2D, this.tex[k]);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        }
      }
      gl.viewport(0, 0, w, h);
      return gl;
    },
    upload(name, src) {
      const gl = this.gl;
      gl.bindTexture(gl.TEXTURE_2D, this.tex[name]);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
    },
    program(key, frag) {
      let p = this.progs.get(key);
      if (p) return p;
      const gl = this.init();
      const sh = (type, src) => {
        const s = gl.createShader(type);
        gl.shaderSource(s, src);
        gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(`effects: shader ${key} does not compile: ${gl.getShaderInfoLog(s)}`);
        return s;
      };
      const prog = gl.createProgram();
      gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT));
      gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, frag));
      gl.bindAttribLocation(prog, 0, 'a_position');
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(`effects: shader ${key} does not link: ${gl.getProgramInfoLog(prog)}`);
      const uniforms = {};
      const n = gl.getProgramParameter(prog, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < n; i++) {
        const u = gl.getActiveUniform(prog, i);
        uniforms[u.name.replace(/\[0\]$/, '')] = { type: u.type, size: u.size, loc: gl.getUniformLocation(prog, u.name) };
      }
      p = { prog, uniforms };
      this.progs.set(key, p);
      return p;
    },
    set(p, name, v) {
      const u = p.uniforms[name];
      if (!u || v == null) return;
      const gl = this.gl, T = gl;
      const a = Array.isArray(v) ? v.map(Number) : [typeof v === 'boolean' ? (v ? 1 : 0) : Number(v)];
      if (u.size > 1) {
        const k = u.type === T.FLOAT_VEC2 ? 2 : u.type === T.FLOAT_VEC3 ? 3 : u.type === T.FLOAT_VEC4 ? 4 : 1;
        const buf = new Float32Array(u.size * k);
        buf.set(a.slice(0, buf.length));
        if (k === 1) gl.uniform1fv(u.loc, buf); else gl[`uniform${k}fv`](u.loc, buf);
        return;
      }
      switch (u.type) {
        case T.FLOAT: gl.uniform1f(u.loc, a[0]); break;
        case T.INT: case T.BOOL: case T.SAMPLER_2D: gl.uniform1i(u.loc, Math.round(a[0])); break;
        case T.FLOAT_VEC2: gl.uniform2f(u.loc, a[0], a[1] ?? a[0]); break;
        case T.FLOAT_VEC3: gl.uniform3f(u.loc, a[0], a[1] ?? 0, a[2] ?? 0); break;
        case T.FLOAT_VEC4: gl.uniform4f(u.loc, a[0], a[1] ?? 0, a[2] ?? 0, a[3] ?? 1); break;
        case T.INT_VEC2: case T.BOOL_VEC2: gl.uniform2i(u.loc, Math.round(a[0]), Math.round(a[1] ?? a[0])); break;
        case T.INT_VEC3: gl.uniform3i(u.loc, Math.round(a[0]), Math.round(a[1] ?? 0), Math.round(a[2] ?? 0)); break;
        case T.INT_VEC4: gl.uniform4i(u.loc, ...[0, 1, 2, 3].map(i => Math.round(a[i] ?? 0))); break;
        default: break;
      }
    },
    draw(p, target, textures) {
      const gl = this.gl;
      gl.useProgram(p.prog);
      gl.bindFramebuffer(gl.FRAMEBUFFER, target ? this.fbo[target] : null);
      gl.viewport(0, 0, this.w, this.h);
      gl.disable(gl.BLEND);
      let unit = 0;
      for (const [name, tex] of Object.entries(textures)) {
        if (!p.uniforms[name]) continue;
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(gl.TEXTURE_2D, this.tex[tex]);
        gl.uniform1i(p.uniforms[name].loc, unit++);
      }
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.activeTexture(gl.TEXTURE0);
    },
    blit() {
      return this.program('#blit', effectFragment({}, 'vec4 effect(sampler2D tex, vec2 uv, vec2 r) { return texture2D(tex, uv); }', false));
    },
    chain(src, w, h, steps, uni) {
      this.size(w, h);
      this.upload('in', src);
      let cur = 'in';
      const free = () => (cur === 'a' ? 'b' : 'a');
      const count = steps.reduce((n, s) => n + s.passes.length, 0);
      let done = 0;
      if (!count) { this.draw(this.blit(), null, { u_texture: 'in' }); return this.canvas; }
      for (const s of steps) {
        let orig = cur;
        if (s.passes.some(p => p.original) && cur !== 'in') {
          this.draw(this.blit(), 'save', { u_texture: cur });
          orig = 'save';
        }
        if (s.mask) this.upload('mask', s.mask);
        const extra = {};
        for (const [u, img] of Object.entries(s.images || {})) {
          const key = 'img:' + img.src;
          if (!this.tex[key]) { this.tex[key] = this.texture(); this.upload(key, img); }
          extra[u] = key;
        }
        s.passes.forEach((ps, i) => {
          const p = this.program(`${s.key}#${i}`, effectFragment(s.params, ps.glsl, ps.original));
          const last = ++done === count;
          const target = last ? null : free();
          this.gl.useProgram(p.prog);
          this.set(p, 'u_resolution', [this.w, this.h]);
          this.set(p, 'u_time', (s.time || uni).time);
          this.set(p, 'u_frame', (s.time || uni).frame);
          for (const n in s.values) this.set(p, 'u_' + n, s.values[n]);
          for (const [u, img] of Object.entries(s.images || {})) this.set(p, u + 'Size', [img.naturalWidth, img.naturalHeight]);
          this.draw(p, target, { u_texture: cur, u_originalTexture: orig, u_mask: 'mask', ...extra });
          if (!last) cur = target;
        });
      }
      return this.canvas;
    },
    transition(key, glsl, from, to, w, h, progress, values) {
      this.size(w, h);
      this.upload('in', from());
      this.upload('in2', to());
      const p = this.program('tr:' + key, transitionFragment(glsl));
      this.gl.useProgram(p.prog);
      this.set(p, 'progress', progress);
      this.set(p, 'ratio', w / h);
      this.set(p, 'u_resolution', [w, h]);
      for (const n in values) this.set(p, n, values[n]);
      this.draw(p, null, { u_from: 'in', u_to: 'in2' });
      return this.canvas;
    },
  };

  Object.assign(c2v.effects, { GL });
})();
