from __future__ import annotations

import math

import numpy as np

SHARP = 1.25
MOST = 8192
OVERLAP = 0.02
GLASS_OVERLAP = 0.25
ROUND = 32
GRID = 256
FACES = {"front": np.eye(3),
         "left": np.array([[0.0, 0, 1], [0, 1, 0], [-1, 0, 0]]),
         "right": np.array([[0.0, 0, -1], [0, 1, 0], [1, 0, 0]]),
         "up": np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]]),
         "down": np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]]),
         "back": np.array([[-1.0, 0, 0], [0, 1, 0], [0, 0, -1]])}

LENS_VIEW_WGSL = """
fn c2v_lens_view(p: vec2<f32>, size: vec2<f32>, d: f32, lens: vec4<f32>) -> vec3<f32> {
    let e = vec2<f32>(p.x - size.x * 0.5, size.y * 0.5 - p.y) * lens.x / size.y;
    let th = length(e);
    let s = select(1.0, sin(th) / max(th, 1e-9), th > 1e-6);
    return vec3<f32>(e * s, -cos(th)) * (lens.y * lens.z / (lens.z - (lens.z - lens.y) * d));
}
"""

RESAMPLE_WGSL = """
struct U {
    lens: vec4<f32>,
    rect: vec4<f32>,
    size: vec4<f32>,
    turn: mat4x4<f32>,
};
@group(0) @binding(0) var<uniform> u: U;
@group(0) @binding(1) var smp: sampler;
@group(0) @binding(2) var colorTex: texture_2d<f32>;
@group(0) @binding(3) var depthTex: texture_depth_2d;
PICK_IN

struct Out {
    @location(0) color: vec4<f32>,
    PICK_FIELD
    @builtin(frag_depth) depth: f32,
};

fn c2v_depth(p: vec2<f32>) -> f32 {
    let hi = vec2<i32>(u.size.zw) - 1;
    let q = p - 0.5;
    let i = vec2<i32>(floor(q));
    let k = q - floor(q);
    let a = textureLoad(depthTex, clamp(i, vec2<i32>(0), hi), 0);
    let b = textureLoad(depthTex, clamp(i + vec2<i32>(1, 0), vec2<i32>(0), hi), 0);
    let c = textureLoad(depthTex, clamp(i + vec2<i32>(0, 1), vec2<i32>(0), hi), 0);
    let d = textureLoad(depthTex, clamp(i + vec2<i32>(1, 1), vec2<i32>(0), hi), 0);
    let near = textureLoad(depthTex, min(vec2<i32>(p), hi), 0);
    let n = u.lens.y;
    let f = u.lens.z;
    let lo = f - (f - n) * max(max(a, b), max(c, d));
    let most = f - (f - n) * min(min(a, b), min(c, d));
    if (max(max(a, b), max(c, d)) >= 1.0 || most > lo * 1.05) { return near; }
    return mix(mix(a, b, k.x), mix(c, d, k.x), k.y);
}

@vertex
fn vs_main(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    return vec4<f32>(f32(i32(i & 1u) * 4 - 1), f32(i32(i >> 1u) * 4 - 1), 0.0, 1.0);
}

@fragment
fn fs_main(@builtin(position) pos: vec4<f32>) -> Out {
    let e = vec2<f32>(pos.x - u.size.x * 0.5, u.size.y * 0.5 - pos.y) * u.lens.x / u.size.y;
    let th = length(e);
    if (th > 3.14159265) { discard; }
    let s = select(1.0, sin(th) / max(th, 1e-9), th > 1e-6);
    let q = (u.turn * vec4<f32>(e * s, -cos(th), 0.0)).xyz;
    if (-q.z < max(abs(q.x), abs(q.y)) * 0.99999) { discard; }
    let t = q.xy / -q.z;
    let uv = vec2<f32>((t.x - u.rect.x) / (u.rect.y - u.rect.x), (u.rect.w - t.y) / (u.rect.w - u.rect.z));
    if (any(uv < vec2<f32>(0.0)) || any(uv > vec2<f32>(1.0))) { discard; }
    let px = min(vec2<i32>(uv * u.size.zw), vec2<i32>(u.size.zw) - 1);
    let d = c2v_depth(uv * u.size.zw);
    let n = u.lens.y;
    let f = u.lens.z;
    var o: Out;
    o.color = textureSampleLevel(colorTex, smp, uv, 0.0);
    PICK_OUT
    o.depth = 1.0;
    if (d < 1.0) {
        let dist = n * f / (f - (f - n) * d) * sqrt(1.0 + dot(t, t));
        o.depth = clamp(f * (dist - n) / (dist * (f - n)), 0.0, 0.99999994);
    }
    return o;
}
"""

MASK_WGSL = """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let size = vec2<f32>(textureDimensions(colorTex));
    let c = clamp(u_effect.radius * size.y - length(varyings.position.xy - size * 0.5) + 0.5, 0.0, 1.0);
    return textureLoad(colorTex, vec2<i32>(varyings.position.xy), 0) * c + vec4<f32>(0.0, 0.0, 0.0, 1.0 - c);
}
"""

OUTLINE_WGSL = """
fn c2v_lens_img(v: vec3<f32>) -> vec2<f32> {
    let s = length(v.xy);
    return v.xy * atan2(s, -v.z) / max(s, 1e-9);
}

fn c2v_lens_push(v: vec3<f32>, n: vec3<f32>, len: f32, width: f32) -> vec3<f32> {
    let r = length(v);
    let e = c2v_lens_img(v);
    let g = c2v_lens_img(v + n * r * 1e-3) - e;
    if (dot(g, g) < 1e-14) { return v; }
    let side = length(n - v * dot(n, v) / (r * r));
    let q = e + normalize(g) * width * max(len * side, 1.0);
    let th = length(q);
    return vec3<f32>(q * sin(th) / max(th, 1e-9), -cos(th)) * r;
}

"""


def resample_wgsl(pick: bool) -> str:
    code = RESAMPLE_WGSL
    for name, text in (("PICK_IN", "@group(0) @binding(4) var pickTex: texture_2d<u32>;"),
                       ("PICK_FIELD", "@location(1) pick: vec4<u32>,"),
                       ("PICK_OUT", "o.pick = textureLoad(pickTex, px, 0);")):
        code = code.replace(name, text if pick else "")
    return code


def scale(cam: dict, h: float) -> float:
    return h / cam["fov"]


def reach(cam: dict) -> float:
    return cam["circle"] / cam["fov"]


def project(cam: dict, w: float, h: float, v: np.ndarray) -> np.ndarray:
    s = np.hypot(v[:, 0], v[:, 1])
    th = np.arctan2(s, -v[:, 2])
    k = np.where(s > 1e-12, th / np.maximum(s, 1e-12), 0) * scale(cam, h)
    return np.c_[w / 2 + v[:, 0] * k, h / 2 - v[:, 1] * k, np.linalg.norm(v, axis=1)]


def lit(cam: dict, w: float, h: float, x, y):
    return cam.get("circle") is None or np.hypot(x - w / 2, y - h / 2) <= reach(cam) * h


def rim(cam: dict, w: float, h: float, n: int = 512) -> tuple[np.ndarray, np.ndarray]:
    S, most = scale(cam, h), min(cam["circle"], math.pi) * (1 - 1e-6)
    k, a = np.linspace(0, 1, n), np.linspace(0, 2 * math.pi, 4 * n, endpoint=False)
    x = np.r_[k * w, k * w, 0 * k, 0 * k + w, w / 2 + np.cos(a) * most * S]
    y = np.r_[0 * k, 0 * k + h, k * h, k * h, h / 2 + np.sin(a) * most * S]
    ex, ey = (x - w / 2) / S, (h / 2 - y) / S
    th = np.hypot(ex, ey)
    on = (th <= most * (1 + 1e-9)) & (x >= 0) & (x <= w) & (y >= 0) & (y <= h)
    s = np.sinc(th / math.pi)
    return np.c_[x / w, y / h][on], np.c_[ex * s, ey * s, -np.cos(th)][on]


def rays(A, cam: dict, basis: tuple, H: int, W: int, pix) -> tuple:
    import torch
    eye, f, r, u = basis
    if cam.get("circle") is None:
        o, d = A.pixel_rays(eye, f, r, u, cam["fov"], H, W, cam["ortho"], pix)
        cos = (d * f).sum(-1).clamp_min(1e-6)
        return o, d, cos, cos
    S = scale(cam, H)
    x = ((pix % W).float() + 0.5 - W / 2) / S
    y = (H / 2 - (pix // W).float() - 0.5) / S
    th = torch.hypot(x, y)
    s = torch.where(th > 1e-6, torch.sin(th) / th.clamp_min(1e-9), torch.ones_like(th))
    c = torch.stack([x * s, y * s, -torch.cos(th)], -1)
    d = torch.nn.functional.normalize(c[:, :1] * r + c[:, 1:2] * u - c[:, 2:] * f, dim=-1, eps=1e-6)
    return eye[None, :].expand(pix.shape[0], 3), d, c.abs().amax(-1), torch.ones_like(th)


def masked(img, cam: dict):
    import torch
    H, W = img.shape[:2]
    y, x = torch.meshgrid(torch.arange(H, device=img.device) + 0.5, torch.arange(W, device=img.device) + 0.5, indexing="ij")
    c = (reach(cam) * H - torch.hypot(x - W / 2, y - H / 2) + 0.5).clamp(0, 1)[..., None]
    return torch.cat([img[..., :3] * c, img[..., 3:] * c + 1 - c], -1)


def faces(cam: dict, w: int, h: int, spill: bool, glass: bool) -> list[tuple[np.ndarray, list[float]]]:
    S = scale(cam, h)
    x, y = np.meshgrid(np.linspace(-w / 2, w / 2, GRID + 1) / S, np.linspace(-h / 2, h / 2, GRID + 1) / S)
    th = np.hypot(x, y)
    step = math.hypot(w, h) / GRID / S
    keep = th <= min(math.pi, math.pi if spill else cam["circle"] + step)
    x, y, th = x[keep], y[keep], th[keep]
    s = np.sinc(th / math.pi)
    d = np.c_[x * s, y * s, -np.cos(th)]
    over = GLASS_OVERLAP if glass else OVERLAP
    out = []
    for R in FACES.values():
        q = d @ R
        on = -q[:, 2] >= np.abs(q[:, :2]).max(1) * (1 - 2 * step)
        on &= q[:, 2] < -1e-6
        if not on.any():
            continue
        t = q[on, :2] / -q[on, 2:]
        lo = np.maximum(t.min(0) - 2 * step - over, -1 - over)
        hi = np.minimum(t.max(0) + 2 * step + over, 1 + over)
        out.append((R, [float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1])]))
    return out


def sizes(rects: list[list[float]], cam: dict, h: int, ps: float) -> list[tuple[int, int]]:
    S = scale(cam, h)
    S = min(S, MOST / ps / max(max(r[1] - r[0], r[3] - r[2]) for r in rects))
    return [tuple(max(math.ceil((b - a) * S / ROUND), 1) * ROUND for a, b in ((r[0], r[1]), (r[2], r[3])))
            for r in rects]
