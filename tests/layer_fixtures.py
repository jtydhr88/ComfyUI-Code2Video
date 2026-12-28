from __future__ import annotations

import json
from pathlib import Path


def lottie_box(frames: int = 60, fps: int = 30, size: int = 200) -> dict:
    lin = {"i": {"x": [1], "y": [1]}, "o": {"x": [0], "y": [0]}}
    return {
        "v": "5.7.0", "fr": fps, "ip": 0, "op": frames, "w": size, "h": size, "nm": "box", "ddd": 0, "assets": [],
        "layers": [{
            "ddd": 0, "ind": 1, "ty": 4, "nm": "box", "sr": 1, "ao": 0, "ip": 0, "op": frames, "st": 0, "bm": 0,
            "ks": {"o": {"a": 0, "k": 100},
                   "r": {"a": 1, "k": [{"t": 0, "s": [0], **lin}, {"t": frames, "s": [360]}]},
                   "p": {"a": 1, "k": [{"t": 0, "s": [50, size / 2, 0], "i": {"x": 1, "y": 1}, "o": {"x": 0, "y": 0}},
                                       {"t": frames, "s": [150, size / 2, 0]}]},
                   "a": {"a": 0, "k": [0, 0, 0]}, "s": {"a": 0, "k": [100, 100, 100]}},
            "shapes": [{"ty": "gr", "nm": "g", "it": [
                {"ty": "rc", "nm": "r", "d": 1, "s": {"a": 0, "k": [60, 60]}, "p": {"a": 0, "k": [0, 0]},
                 "r": {"a": 0, "k": 0}},
                {"ty": "fl", "nm": "f", "c": {"a": 0, "k": [1, 0.1, 0.1, 1]}, "o": {"a": 0, "k": 100}, "r": 1},
                {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
                 "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}, "sk": {"a": 0, "k": 0}, "sa": {"a": 0, "k": 0}}]}],
        }],
    }


def write_lottie(path: Path, **kw) -> Path:
    path.write_text(json.dumps(lottie_box(**kw)), encoding="utf-8")
    return path


SRT = """1
00:00:00,200 --> 00:00:01,400
Charts that count

2
00:00:01,600 --> 00:00:03,000
and captions that follow the voice
"""

VTT_KARAOKE = """WEBVTT

00:00:00.000 --> 00:00:02.000
Hello <00:00:00.500>brave <00:00:01.000>new <00:00:01.500>world
"""

WHISPERX = {"segments": [{"start": 0.0, "end": 1.2, "text": " Hello there",
                          "words": [{"word": "Hello", "start": 0.0, "end": 0.5, "score": 0.9},
                                    {"word": "there", "start": 0.6, "end": 1.2, "score": 0.8}]},
                         {"start": 1.5, "end": 2.0, "text": " again"}]}

SALES_CSV = "quarter,2025,2026\nQ1,120,150\nQ2,180,210\nQ3,90,260\nQ4,200,320\n"

RACE_CSV = "year,name,value\n" + "\n".join(
    f"{y},{n},{v}" for y, row in zip(range(2020, 2024), [(10, 30, 20), (40, 35, 25), (45, 60, 30), (50, 62, 90)])
    for n, v in zip(("Alpha", "Beta", "Gamma"), row))

SHADER_SOLID = """#version 300 es
precision highp float;
uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_tint;
in vec2 v_texCoord;
out vec4 fragColor0;
void main() {
    float left = step(v_texCoord.x, clamp(u_time, 0.0, 1.0));
    fragColor0 = vec4(u_tint * left + vec3(0.0, 0.0, 1.0) * (1.0 - left), 1.0);
}
"""

SHADER_TEXTURE = """#version 300 es
precision highp float;
uniform sampler2D u_image0;
in vec2 v_texCoord;
out vec4 fragColor0;
void main() { fragColor0 = texture(u_image0, v_texCoord); }
"""

SHADERTOY = """void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    fragColor = vec4(uv.x, 0.0, step(0.5, fract(iTime)), 1.0);
}
"""

SHADER_BROKEN = """#version 300 es
precision highp float;
out vec4 fragColor0;
void main() {
    fragColor0 = vec4(undefinedThing, 1.0);
}
"""

CODE_BALL = """function renderAt(t, params) {
  const c = document.getElementById('stage'), g = c.getContext('2d');
  g.clearRect(0, 0, c.width, c.height);
  g.fillStyle = params.color;
  const x = params.x0 + (params.x1 - params.x0) * Math.min(t / 2, 1);
  g.fillRect(x * c.width - 20, c.height / 2 - 20, 40, 40);
}
"""

CODE_STATEFUL = """let calls = 0;
function renderAt(t, params) {
  calls += 1;
  const c = document.getElementById('stage'), g = c.getContext('2d');
  g.clearRect(0, 0, c.width, c.height);
  g.fillStyle = '#ffffff';
  g.fillRect((calls * 37) % (c.width - 40), 20, 40, 40);
}
"""

CODE_FETCH = """let result = 'pending';
fetch('https://example.com/c2v-leak?x=1').then(() => { result = 'loaded'; }, e => { result = 'blocked'; });
function renderAt(t) {
  const c = document.getElementById('stage'), g = c.getContext('2d');
  g.clearRect(0, 0, c.width, c.height);
  g.fillStyle = result === 'blocked' ? '#00ff00' : '#ff0000';
  g.fillRect(0, 0, c.width, c.height);
}
"""

CODE_THREE = """import * as THREE from 'three';
const canvas = document.getElementById('stage');
const renderer = new THREE.WebGLRenderer({canvas, antialias: true, preserveDrawingBuffer: true, alpha: true});
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, canvas.width / canvas.height, 0.1, 100);
camera.position.set(0, 0, 5);
const cube = new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.6, 1.6), new THREE.MeshNormalMaterial());
scene.add(cube);
window.renderAt = (t, params) => {
  renderer.setSize(canvas.width, canvas.height, false);
  cube.rotation.set(t * 0.8, t * 1.1, 0);
  renderer.render(scene, camera);
};
"""

CODE_HTML_ASSET = """<!doctype html>
<script>
let img;
window.composition = {
  async ready() { img = new Image(); img.src = assets[0].url; await img.decode(); },
  renderAt(t, params) {
    const c = document.getElementById('stage'), g = c.getContext('2d');
    g.fillStyle = '#102030';
    g.fillRect(0, 0, c.width, c.height);
    g.drawImage(img, t * 10, 0, c.width / 2, c.height);
  },
};
</script>
"""
