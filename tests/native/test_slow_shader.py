import threading
import time

import numpy as np
import pytest

from code2video.agent.client import Stopped
from code2video.media import MediaResolver, reading
from code2video.render import shaders
from code2video.render.native import thread
from code2video.render.renderer import render_frames
from code2video.schema.build import composition, entry, layer

pytestmark = pytest.mark.native_only
DEEP = """#version 300 es
precision highp float;
uniform float u_time; uniform vec2 u_resolution; in vec2 v_texCoord; out vec4 fragColor0;
float hash(vec3 p){ p = fract(p*0.31+0.1); p *= 17.0; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
float noise(vec3 x){ vec3 i = floor(x), f = fract(x);
  return mix(mix(hash(i), hash(i+vec3(1,0,0)), f.x), mix(hash(i+vec3(0,1,0)), hash(i+vec3(1,1,0)), f.x), f.y); }
float rock(vec3 p){ float d = 1.0; for(int i=0;i<13;i++){ d = min(d, length(p - vec3(float(i),noise(p*float(i)),0.0)) - 0.1*noise(p*3.0)); } return d; }
float march(vec3 ro, vec3 rd){ float t = 0.0; for(int i=0;i<140;i++){ float h = rock(ro+rd*t); if(h<0.001) break; t += h; } return t; }
vec3 pixel(vec2 uv){ vec3 rd = normalize(vec3(uv,-1.0)); float t = march(vec3(uv, SEED+u_time), rd); vec3 n = vec3(0.0);
  for(int i=0;i<4;i++){ n += vec3(float(i&1))*march(rd*t, n+rd); } return n + rock(rd*t); }
void main(){ vec3 c = vec3(0.0); CALLS fragColor0 = vec4(c, 1.0); }"""


def deep(seed: float, calls: int = 60) -> dict:
    code = DEEP.replace("SEED", f"{seed:.6f}").replace("CALLS", "".join(f"c += pixel(v_texCoord+{k}.0);" for k in range(calls)))
    return composition([layer("shader", {"code": code})], width=64, height=36, duration=1.0)


def draw(comp: dict, backend: str = "native"):
    return render_frames(comp, [0.5], backend=backend, resolver=MediaResolver(allow_files=False)).images[0]


def test_a_shader_that_does_not_compile_in_time_is_stopped_and_says_what_is_costly(monkeypatch):
    monkeypatch.setattr(shaders, "SECONDS", 1.5)
    begun = time.monotonic()
    with pytest.raises(ValueError) as e:
        draw(deep(time.time() % 100))
    assert time.monotonic() - begun < 30 and not shaders.HOST.worker.alive()
    assert "layers[0] shader" in str(e.value) and "after 1.5 s" in str(e.value) and " of hash" in str(e.value) and "140" in str(e.value)


@pytest.mark.parametrize("backend", ["native", "chrome"])
def test_other_work_goes_on_while_a_shader_compiles_and_cancelling_ends_it(backend):
    stop, told, got = threading.Event(), [], []

    def beat(text):
        told.append(text)
        if stop.is_set():
            raise Stopped("cancelled")

    def work():
        reading.set(beat)
        try:
            draw(deep(time.time() % 100), backend)
        except BaseException as e:
            got.append(e)
    t = threading.Thread(target=work)
    t.start()
    while not any("compiling the GLSL of layers[0] shader" in x for x in told):
        assert t.is_alive() and not got
        time.sleep(0.05)
    begun = time.monotonic()
    assert thread.call(lambda: 7) == 7 and time.monotonic() - begun < 1
    assert draw(composition([layer("background", {"fill": "#ff0000"})], width=64, height=36, duration=1.0))[0, 0, 0] == 255
    assert t.is_alive()
    stop.set()
    begun = time.monotonic()
    t.join(10)
    assert not t.is_alive() and time.monotonic() - begun < 5 and isinstance(got[0], Stopped)
    assert not shaders.HOST.worker.alive()


def test_a_page_that_does_not_answer_can_be_cancelled_and_says_why(monkeypatch):
    from code2video.render import page
    monkeypatch.setattr("code2video.render.native.missing", lambda: ["skia-python"])
    plain = page.Page.load
    monkeypatch.setattr(page.Page, "load", lambda self, comp, options=None, timeout=3: plain(self, comp, options, 3))
    begun = time.monotonic()
    with pytest.raises(page.PageError, match=r"no answer for 3 s and was stopped\. layers\[0\] shader\. With every call written out"):
        draw(deep(time.time() % 100), "chrome")
    assert time.monotonic() - begun < 40


def test_copies_are_counted_through_every_call():
    src = "float a(){return 1.0;} float b(){ return a()+a(); } /* a() */ void main(){ if (true) { b(); } b(); a(); // a()\n }"
    assert shaders.copies(src) == {"a": 5, "b": 2}
    assert shaders.costly("void main(){}") == ""


def test_own_glsl_draws_the_same_from_the_process_that_compiled_it():
    wave = "#version 300 es\n// c\nprecision highp float; out vec4 o;\nvoid main(){ o = vec4(gl_FragCoord.xy / vec2(64.0, 36.0), 0.0, 1.0); }"
    img = draw(composition([layer("shader", {"code": wave})], width=64, height=36, duration=1.0))
    assert np.abs(img[18, :, 0].astype(int) - (np.arange(64) + 0.5) / 64 * 255).max() <= 1
    fx = entry("effect", {"name": "custom", "shader": {"glsl": "vec4 effect(sampler2D tex, vec2 uv, vec2 r) { return texture2D(tex, uv).grba; }", "params": {}}})
    img = draw(composition([layer("background", {"fill": "#ff0000"}, chain=[fx])], width=64, height=36, duration=1.0))
    assert tuple(img[5, 5, :3]) == (0, 255, 0)
    with pytest.raises(ValueError, match="line 3"):
        draw(composition([layer("shader", {"code": "#version 300 es\nprecision highp float; out vec4 o;\nvoid main(){ o = nope; }"})], width=64, height=36, duration=1.0))
