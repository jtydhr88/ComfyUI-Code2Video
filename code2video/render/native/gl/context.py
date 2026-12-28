from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import sys
import threading
from collections import OrderedDict

import numpy as np

_lock = threading.RLock()
_ctx = None
_failed: str | None = None
MAX_PROGRAMS = 256
MAX_IMAGES = 64


class ShaderError(RuntimeError):
    def __init__(self, message: str, log: str = "", stage: str = ""):
        super().__init__(message)
        self.log = log
        self.stage = stage


def _load():
    import comfy_angle
    if sys.platform == "win32":
        d = comfy_angle.get_lib_dir()
        os.add_dll_directory(d)
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    mode = 0 if sys.platform == "win32" else ctypes.RTLD_GLOBAL
    ctypes.CDLL(str(comfy_angle.get_egl_path()), mode=mode)
    ctypes.CDLL(str(comfy_angle.get_glesv2_path()), mode=mode)
    os.environ.setdefault("PYOPENGL_PLATFORM", "egl")
    import OpenGL
    OpenGL.USE_ACCELERATE = False
    if sys.platform != "linux":
        orig = ctypes.util.find_library
        if not getattr(orig, "_c2v", False):
            def patched(name):
                if name == "EGL":
                    return comfy_angle.get_egl_path()
                if name == "GLESv2":
                    return comfy_angle.get_glesv2_path()
                return orig(name)
            patched._c2v = True
            ctypes.util.find_library = patched


def _attribs(*v):
    from OpenGL import EGL
    vals = list(v) + [EGL.EGL_NONE]
    return (EGL.EGLint * len(vals))(*vals)


def _display(EGL):
    major, minor = EGL.EGLint(), EGL.EGLint()
    tried = []
    d = EGL.eglGetDisplay(EGL.EGL_DEFAULT_DISPLAY)
    try:
        if d and EGL.eglInitialize(d, ctypes.byref(major), ctypes.byref(minor)):
            return d
        tried.append("default: eglInitialize failed")
    except Exception as e:
        tried.append(f"default: {e}")
    from OpenGL import platform as plat
    get = plat.PLATFORM.EGL.eglGetProcAddress
    get.restype = ctypes.c_void_p
    addr = get(b"eglGetPlatformDisplayEXT")
    if addr:
        fn = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p)(addr)
        for name, platform, attribs in (("surfaceless", 0x31DD, None),
                                        ("ANGLE Vulkan", 0x3202, _attribs(0x3203, 0x3450))):
            raw = fn(platform, None, attribs)
            if not raw:
                tried.append(f"{name}: no display")
                continue
            d = ctypes.cast(raw, EGL.EGLDisplay)
            try:
                if EGL.eglInitialize(d, ctypes.byref(major), ctypes.byref(minor)):
                    return d
                tried.append(f"{name}: eglInitialize failed")
            except Exception as e:
                tried.append(f"{name}: {e}")
    raise RuntimeError("no EGL display for the GL effects (" + "; ".join(tried) + ")")


VERT = ("attribute vec2 a_position; varying vec2 v_uv;\n"
        "void main() { v_uv = a_position * 0.5 + 0.5; gl_Position = vec4(a_position, 0.0, 1.0); }")
FLIP = ("precision highp float;\nuniform sampler2D u_texture;\nvarying vec2 v_uv;\n"
        "void main() { gl_FragColor = texture2D(u_texture, vec2(v_uv.x, 1.0 - v_uv.y)); }")


class Context:
    def __init__(self):
        _load()
        from OpenGL import EGL
        from OpenGL import GLES3 as gl
        self.gl = gl
        self.EGL = EGL
        d = _display(EGL)
        if not EGL.eglBindAPI(EGL.EGL_OPENGL_ES_API):
            raise RuntimeError("eglBindAPI(EGL_OPENGL_ES_API) failed")
        cfg, n = EGL.EGLConfig(), EGL.EGLint()
        ok = EGL.eglChooseConfig(d, _attribs(EGL.EGL_RENDERABLE_TYPE, EGL.EGL_OPENGL_ES3_BIT, EGL.EGL_SURFACE_TYPE,
                                             EGL.EGL_PBUFFER_BIT, EGL.EGL_RED_SIZE, 8, EGL.EGL_GREEN_SIZE, 8,
                                             EGL.EGL_BLUE_SIZE, 8, EGL.EGL_ALPHA_SIZE, 8), ctypes.byref(cfg), 1,
                                 ctypes.byref(n))
        if not ok or n.value == 0:
            raise RuntimeError("eglChooseConfig found no OpenGL ES 3 config")
        self.surface = EGL.eglCreatePbufferSurface(d, cfg, _attribs(EGL.EGL_WIDTH, 16, EGL.EGL_HEIGHT, 16))
        self.context = EGL.eglCreateContext(d, cfg, EGL.EGL_NO_CONTEXT, _attribs(EGL.EGL_CONTEXT_CLIENT_VERSION, 3))
        if not self.surface or not self.context:
            raise RuntimeError("could not create the EGL pbuffer / OpenGL ES 3 context")
        self.display = d
        self.current()
        self.renderer = ctypes.cast(gl.glGetString(gl.GL_RENDERER), ctypes.c_char_p).value.decode()
        self.progs: OrderedDict[str, tuple] = OrderedDict()
        self.vao = gl.glGenVertexArrays(1)
        gl.glBindVertexArray(self.vao)
        self.quad = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.quad)
        q = np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, q.nbytes, q, gl.GL_STATIC_DRAW)
        gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)
        gl.glPixelStorei(gl.GL_PACK_ALIGNMENT, 1)
        self.tex: dict[str, int] = {}
        self.tsize: dict[str, tuple[int, int]] = {}
        self.half: dict[str, bool] = {}
        self.fbo: dict[str, int] = {}
        self.images: OrderedDict[str, str] = OrderedDict()
        self.w = self.h = 0

    def current(self):
        self.EGL.eglMakeCurrent(self.display, self.surface, self.surface, self.context)

    def texture(self, name: str) -> int:
        t = self.tex.get(name)
        if t is None:
            gl = self.gl
            t = self.tex[name] = int(gl.glGenTextures(1))
            gl.glBindTexture(gl.GL_TEXTURE_2D, t)
            for p, v in ((gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR), (gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR),
                         (gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE), (gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)):
                gl.glTexParameteri(gl.GL_TEXTURE_2D, p, v)
            gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA, 1, 1, 0, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, None)
            self.tsize[name] = (1, 1)
        return t

    def fill(self, name: str, w: int, h: int, half: bool, data=None) -> None:
        gl = self.gl
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.texture(name))
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA16F if half else gl.GL_RGBA, w, h, 0, gl.GL_RGBA,
                        gl.GL_HALF_FLOAT if half else gl.GL_UNSIGNED_BYTE, data)
        self.tsize[name], self.half[name] = (w, h), half

    def target(self, name: str, w: int, h: int, half: bool = False) -> None:
        gl = self.gl
        t = self.texture(name)
        if self.tsize.get(name) != (w, h) or self.half.get(name, False) != half:
            self.fill(name, w, h, half)
        if name not in self.fbo:
            self.fbo[name] = int(gl.glGenFramebuffers(1))
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.fbo[name])
            gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D, t, 0)

    def size(self, w: int, h: int, half: bool = False):
        self.w, self.h = w, h
        for k in ("a", "b", "save"):
            self.target(k, w, h, half)
        self.gl.glViewport(0, 0, w, h)

    def upload(self, name: str, rgba: np.ndarray):
        a = np.ascontiguousarray(rgba[::-1])
        self.fill(name, a.shape[1], a.shape[0], a.dtype != np.uint8, a)

    def _flip(self, src: str, dst: str) -> None:
        w, h = self.tsize[src]
        self.target(dst, w, h, self.half[src])
        p = self.program("#flip", FLIP)
        self.draw(p, dst, {"u_texture": src})

    def put(self, name: str, rgba: np.ndarray) -> None:
        a = np.ascontiguousarray(rgba)
        self.fill("raw", a.shape[1], a.shape[0], a.dtype != np.uint8, a)
        self._flip("raw", name)

    def take(self, target: str) -> np.ndarray:
        self._flip(target, "flipped")
        a = self.pixels("flipped")
        self.gl.glFlush()
        return a

    def pixels(self, target: str) -> np.ndarray:
        gl, (w, h), half = self.gl, self.tsize[target], self.half[target]
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.fbo[target])
        a = np.empty((h, w, 4), np.float32 if half else np.uint8)
        gl.glReadPixels(0, 0, w, h, gl.GL_RGBA, gl.GL_FLOAT if half else gl.GL_UNSIGNED_BYTE, a)
        return a.astype(np.float16) if half else a

    def image(self, key: str, load) -> str:
        name = "img:" + key
        if name in self.images:
            self.images.move_to_end(name)
            return name
        self.upload(name, load())
        self.images[name] = name
        while len(self.images) > MAX_IMAGES:
            old, _ = self.images.popitem(last=False)
            self.gl.glDeleteTextures(1, [self.tex.pop(old)])
            self.tsize.pop(old, None)
        return name

    def compile(self, key: str, frag: str, vert: str) -> int:
        gl = self.gl

        def sh(kind, src, stage):
            s = gl.glCreateShader(kind)
            gl.glShaderSource(s, src)
            gl.glCompileShader(s)
            if not gl.glGetShaderiv(s, gl.GL_COMPILE_STATUS):
                log = gl.glGetShaderInfoLog(s)
                log = log.decode(errors="replace") if isinstance(log, bytes) else str(log)
                gl.glDeleteShader(s)
                raise ShaderError(f"shader {key} does not compile: {log}", log, stage)
            return s
        vs = sh(gl.GL_VERTEX_SHADER, vert, "vertex")
        fs = sh(gl.GL_FRAGMENT_SHADER, frag, "fragment")
        prog = gl.glCreateProgram()
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        gl.glBindAttribLocation(prog, 0, "a_position")
        gl.glProgramParameteri(prog, gl.GL_PROGRAM_BINARY_RETRIEVABLE_HINT, 1)
        gl.glLinkProgram(prog)
        gl.glDeleteShader(vs)
        gl.glDeleteShader(fs)
        if not gl.glGetProgramiv(prog, gl.GL_LINK_STATUS):
            log = gl.glGetProgramInfoLog(prog)
            log = log.decode(errors="replace") if isinstance(log, bytes) else str(log)
            raise ShaderError(f"shader {key} does not link: {log}", log, "link")
        return prog

    def binary(self, prog: int) -> tuple[int, bytes]:
        gl = self.gl
        size = int(gl.glGetProgramiv(prog, gl.GL_PROGRAM_BINARY_LENGTH))
        if not size:
            return 0, b""
        data, length, form = (ctypes.c_ubyte * size)(), gl.GLsizei(), gl.GLenum()
        gl.glGetProgramBinary(prog, size, ctypes.byref(length), ctypes.byref(form), data)
        return form.value, bytes(data[:length.value])

    def _own(self, key: str, frag: str, vert: str, label: str, src: str) -> int:
        from ...shaders import compiled
        made = compiled(label, src, vert, frag)
        self.current()
        if made.get("error"):
            raise ShaderError(f"shader {key} does not {'link' if made['stage'] == 'link' else 'compile'}: {made['log']}", made["log"], made["stage"])
        gl = self.gl
        if made["binary"]:
            prog = gl.glCreateProgram()
            gl.glProgramBinary(prog, made["format"], made["binary"], len(made["binary"]))
            if gl.glGetProgramiv(prog, gl.GL_LINK_STATUS):
                return prog
            gl.glDeleteProgram(prog)
        return self.compile(key, frag, vert)

    def program(self, key: str, frag: str, vert: str = VERT, own: tuple[str, str] | None = None):
        ck = (key, hash(frag), hash(vert))
        p = self.progs.get(ck)
        if p is not None:
            self.progs.move_to_end(ck)
            return p
        gl = self.gl
        prog = self._own(key, frag, vert, *own) if own else self.compile(key, frag, vert)
        uniforms = {}
        for i in range(gl.glGetProgramiv(prog, gl.GL_ACTIVE_UNIFORMS)):
            name, size, typ = gl.glGetActiveUniform(prog, i)
            name = name.decode() if isinstance(name, bytes) else name
            uniforms[name.removesuffix("[0]")] = (typ, size, gl.glGetUniformLocation(prog, name))
        p = self.progs[ck] = (prog, uniforms)
        while len(self.progs) > MAX_PROGRAMS:
            _, (old, _) = self.progs.popitem(last=False)
            gl.glDeleteProgram(old)
        return p

    def set(self, prog, name, v):
        u = prog[1].get(name)
        if u is None or v is None:
            return
        gl = self.gl
        typ, size, loc = u
        if isinstance(v, bool):
            v = 1.0 if v else 0.0
        a = [float(x) for x in v] if isinstance(v, (list, tuple)) else [float(v)]
        if size > 1:
            k = {gl.GL_FLOAT_VEC2: 2, gl.GL_FLOAT_VEC3: 3, gl.GL_FLOAT_VEC4: 4}.get(typ, 1)
            buf = np.zeros(size * k, np.float32)
            buf[:min(len(a), buf.size)] = a[:buf.size]
            if typ in (gl.GL_INT, gl.GL_BOOL):
                gl.glUniform1iv(loc, size, np.rint(buf).astype(np.int32))
            else:
                [gl.glUniform1fv, gl.glUniform2fv, gl.glUniform3fv, gl.glUniform4fv][k - 1](loc, size, buf)
            return

        def g(i, d=0.0):
            return a[i] if i < len(a) else d
        if typ == gl.GL_FLOAT:
            gl.glUniform1f(loc, a[0])
        elif typ in (gl.GL_INT, gl.GL_BOOL, gl.GL_SAMPLER_2D):
            gl.glUniform1i(loc, round(a[0]))
        elif typ == gl.GL_FLOAT_VEC2:
            gl.glUniform2f(loc, a[0], g(1, a[0]))
        elif typ == gl.GL_FLOAT_VEC3:
            gl.glUniform3f(loc, a[0], g(1), g(2))
        elif typ == gl.GL_FLOAT_VEC4:
            gl.glUniform4f(loc, a[0], g(1), g(2), g(3, 1.0))
        elif typ in (gl.GL_INT_VEC2, gl.GL_BOOL_VEC2):
            gl.glUniform2i(loc, round(a[0]), round(g(1, a[0])))
        elif typ in (gl.GL_INT_VEC3, gl.GL_BOOL_VEC3):
            gl.glUniform3i(loc, round(a[0]), round(g(1)), round(g(2)))
        elif typ in (gl.GL_INT_VEC4, gl.GL_BOOL_VEC4):
            gl.glUniform4i(loc, *(round(g(i)) for i in range(4)))

    def draw(self, prog, target: str, textures: dict[str, str], triangle: bool = False):
        gl = self.gl
        gl.glUseProgram(prog[0])
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.fbo[target])
        w, h = self.tsize[target]
        gl.glViewport(0, 0, w, h)
        gl.glDisable(gl.GL_BLEND)
        unit = 0
        for name, tex in textures.items():
            if name not in prog[1] or tex is None:
                continue
            gl.glActiveTexture(gl.GL_TEXTURE0 + unit)
            gl.glBindTexture(gl.GL_TEXTURE_2D, self.texture(tex))
            gl.glUniform1i(prog[1][name][2], unit)
            unit += 1
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.quad)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, gl.GL_FLOAT, False, 0, None)
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        if triangle:
            gl.glDrawArrays(gl.GL_TRIANGLES, 0, 3)
        else:
            gl.glDrawArrays(gl.GL_TRIANGLE_STRIP, 0, 4)
        gl.glActiveTexture(gl.GL_TEXTURE0)

    def read(self, target: str) -> np.ndarray:
        return self.pixels(target)[::-1]


def context() -> Context:
    global _ctx, _failed
    with _lock:
        if _ctx is None:
            if _failed:
                raise RuntimeError(_failed)
            try:
                _ctx = Context()
            except Exception as e:
                _failed = f"no OpenGL ES context for GL effects: {type(e).__name__}: {e}"
                raise RuntimeError(_failed) from e
        _ctx.current()
        return _ctx


def compile_error(e: ShaderError, user_src: str, offset: int, label: str) -> str:
    lines = user_src.split("\n")
    out = []
    for raw in filter(None, (e.log or str(e)).split("\n")):
        m = re.match(r"^\s*ERROR:\s*\d+:(\d+):\s*(.*)$", raw)
        if not m:
            out.append(raw.strip())
            continue
        n = int(m.group(1)) - offset
        text = f"\n    {n} | {lines[n - 1].strip()}" if 1 <= n <= len(lines) else ""
        out.append(f"line {n}: {m.group(2)}{text}")
    return f"{label}: GLSL compile error\n  " + "\n  ".join(out)
