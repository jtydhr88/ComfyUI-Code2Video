(() => {
  'use strict';
  const { parseColor } = c2v.util;
  const RUNTIME = new URL('..', document.currentScript.src).href;
  const MAX_TEXTURES = 16;
  const VERT = `#version 300 es
out vec2 v_texCoord;
void main() {
  vec2 verts[3] = vec2[](vec2(-1, -1), vec2(3, -1), vec2(-1, 3));
  v_texCoord = verts[gl_VertexID] * 0.5 + 0.5;
  gl_Position = vec4(verts[gl_VertexID], 0, 1);
}`;
  const presetCache = new Map();

  const wrap = src => {
    const s = src.replace(/^\uFEFF/, '');
    if (/^\s*#version/.test(s)) return { code: s, offset: 0 };
    let head = '#version 300 es\nprecision highp float;\nprecision highp int;\n';
    let tail = '';
    if (/\bmainImage\s*\(/.test(s) && !/\bvoid\s+main\s*\(/.test(s)) {
      head += 'uniform vec3 iResolution;\nuniform float iTime;\nuniform float iTimeDelta;\nuniform int iFrame;\n' +
        'uniform vec4 iMouse;\n' + [...Array(MAX_TEXTURES).keys()].map(i => `uniform sampler2D iChannel${i};\n`).join('') +
        'in vec2 v_texCoord;\nout vec4 fragColor0;\n';
      tail = '\nvoid main() { vec4 c = vec4(0.0, 0.0, 0.0, 1.0); mainImage(c, gl_FragCoord.xy); fragColor0 = c; }\n';
    }
    return { code: head + s + tail, offset: head.split('\n').length - 1 };
  };

  const compileError = (gl, sh, src, offset, label) => {
    const log = gl.getShaderInfoLog(sh) || 'unknown error';
    const lines = src.split('\n');
    const msgs = log.split('\n').filter(Boolean).map(l => {
      const m = l.match(/^\s*ERROR:\s*\d+:(\d+):\s*(.*)$/);
      if (!m) return l.trim();
      const n = +m[1] - offset;
      const text = lines[n - 1] !== undefined ? `\n    ${n} | ${lines[n - 1].trim()}` : '';
      return `line ${n}: ${m[2]}${text}`;
    });
    return new Error(`${label}: GLSL compile error\n  ${msgs.join('\n  ')}`);
  };

  const defaultsFrom = src => {
    const out = {};
    const re = /uniform\s+\w+\s+(\w+)\s*;[ \t]*\/\/\s*default\s*:?\s*(.+)$/gm;
    let m;
    while ((m = re.exec(src))) {
      const raw = m[2].trim();
      try { out[m[1]] = JSON.parse(raw); } catch (e) { out[m[1]] = raw; }
    }
    return out;
  };

  const vec = (v, n) => {
    if (typeof v === 'string') {
      const c = parseColor(v);
      if (!c) return null;
      return [c[0] / 255, c[1] / 255, c[2] / 255, c[3]].slice(0, n);
    }
    if (typeof v === 'boolean') v = v ? 1 : 0;
    if (typeof v === 'number') return Array(n).fill(v);
    if (Array.isArray(v)) return [...Array(n).keys()].map(i => (typeof v[i] === 'number' ? v[i] : i === 3 ? 1 : 0));
    return null;
  };

  const setter = (gl, type, loc) => {
    const G = gl;
    const f = {
      [G.FLOAT]: v => gl.uniform1f(loc, vec(v, 1)[0]), [G.FLOAT_VEC2]: v => gl.uniform2fv(loc, vec(v, 2)),
      [G.FLOAT_VEC3]: v => gl.uniform3fv(loc, vec(v, 3)), [G.FLOAT_VEC4]: v => gl.uniform4fv(loc, vec(v, 4)),
      [G.INT]: v => gl.uniform1i(loc, Math.round(vec(v, 1)[0])), [G.BOOL]: v => gl.uniform1i(loc, vec(v, 1)[0] ? 1 : 0),
      [G.INT_VEC2]: v => gl.uniform2iv(loc, vec(v, 2).map(Math.round)), [G.INT_VEC3]: v => gl.uniform3iv(loc, vec(v, 3).map(Math.round)),
      [G.INT_VEC4]: v => gl.uniform4iv(loc, vec(v, 4).map(Math.round)),
    }[type];
    return f ? v => { if (vec(v, 1)) f(v); } : null;
  };

  const build = (el, src, label) => {
    const canvas = el._canvas;
    const gl = canvas.getContext('webgl2', { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false, alpha: true });
    if (!gl) throw new Error(`${label}: WebGL2 is not available`);
    const { code, offset } = wrap(src);
    const shader = (type, text, off) => {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, text);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw compileError(gl, sh, src, off, label);
      return sh;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERT, 0));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, code, offset));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(`${label}: GLSL link error: ${gl.getProgramInfoLog(prog)}`);
    gl.useProgram(prog);
    const uniforms = {};
    const samplers = [];
    const count = gl.getProgramParameter(prog, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < count; i++) {
      const info = gl.getActiveUniform(prog, i);
      const name = info.name.replace(/\[0\]$/, '');
      const loc = gl.getUniformLocation(prog, name);
      if (info.type === gl.SAMPLER_2D) {
        const m = name.match(/^(?:u_image|iChannel)(\d+)$/);
        if (m) { gl.uniform1i(loc, +m[1]); samplers.push(+m[1]); }
      } else {
        const set = setter(gl, info.type, loc);
        if (set) uniforms[name] = set;
      }
    }
    gl.bindVertexArray(gl.createVertexArray());
    el._gl = { gl, prog, uniforms, samplers, defaults: defaultsFrom(src) };
  };

  const loadTexture = async (gl, unit, url) => {
    const img = new Image();
    img.src = url;
    await img.decode();
    const tex = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  };

  c2v.registerLayer('shader', {
    create(el) {
      el._canvas = document.createElement('canvas');
      el._canvas.style.cssText = 'display:block;width:100%;height:100%';
      el.appendChild(el._canvas);
    },
    async load(el, p, ctx) {
      const label = `shader layer ${ctx.node.path}`;
      let src = p.code;
      if (!src || !src.trim()) {
        if (!presetCache.has(p.preset)) {
          presetCache.set(p.preset, fetch(`${RUNTIME}shaders/${encodeURIComponent(p.preset)}.frag`).then(r => {
            if (!r.ok) throw new Error(`${label}: unknown preset ${p.preset}`);
            return r.text();
          }));
        }
        src = await presetCache.get(p.preset);
      }
      try {
        build(el, src, label);
        const { gl } = el._gl;
        await Promise.all((p.images || []).map((ref, i) => loadTexture(gl, i, ctx.media(ref))));
      } catch (e) {
        console.error(e.message);
        throw e;
      }
    },
    update(el, p, ctx) {
      const w = Math.max(1, Math.round(p.width * ctx.W)), h = Math.max(1, Math.round(p.height * ctx.H));
      el.style.width = w + 'px';
      el.style.height = h + 'px';
      const c = el._canvas;
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
      const { gl, prog, uniforms, defaults } = el._gl;
      gl.viewport(0, 0, w, h);
      gl.useProgram(prog);
      const t = Math.max(ctx.t, 0), frame = Math.round(t * ctx.fps);
      const builtins = {
        u_resolution: [w, h], u_time: t, u_frame: frame, u_fps: ctx.fps, u_duration: ctx.duration,
        iResolution: [w, h, 1], iTime: t, iTimeDelta: 1 / ctx.fps, iFrame: frame, iMouse: [0, 0, 0, 0],
      };
      const given = {};
      for (const [k, v] of Object.entries(p.uniforms || {})) given[k.startsWith('u_') ? k : 'u_' + k] = v;
      for (const name in uniforms) {
        const v = name in given ? given[name] : name in builtins ? builtins[name] : defaults[name];
        if (v !== undefined) uniforms[name](v);
      }
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
  });
})();
