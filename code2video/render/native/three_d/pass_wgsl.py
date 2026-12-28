from __future__ import annotations

import math

from . import lens as LN

TONE = {"none": 0, "linear": 1, "reinhard": 2, "cineon": 3, "aces": 4, "neutral": 5, "agx": 6, "open": 7}
OPEN = 60000.0
TONE_FN = """
fn c2v_tone(c0: vec3<f32>, e: f32, tone: i32) -> vec3<f32> {
    if (tone == 1) {
    return clamp(c0 * e, vec3<f32>(0.0), vec3<f32>(1.0));
    } else if (tone == 2) {
    let c = c0 * e;
    return clamp(c / (vec3<f32>(1.0) + c), vec3<f32>(0.0), vec3<f32>(1.0));
    } else if (tone == 3) {
    let c = max(vec3<f32>(0.0), c0 * e - vec3<f32>(0.004));
    return pow((c * (6.2 * c + 0.5)) / (c * (6.2 * c + 1.7) + 0.06), vec3<f32>(2.2));
    } else if (tone == 4) {
    let i = mat3x3<f32>(vec3<f32>(0.59719, 0.07600, 0.02840), vec3<f32>(0.35458, 0.90834, 0.13383),
                        vec3<f32>(0.04823, 0.01566, 0.83777));
    let o = mat3x3<f32>(vec3<f32>(1.60475, -0.10208, -0.00327), vec3<f32>(-0.53108, 1.10813, -0.07276),
                        vec3<f32>(-0.07367, -0.00605, 1.07602));
    var c = i * (c0 * e / 0.6);
    c = (c * (c + 0.0245786) - 0.000090537) / (c * (0.983729 * c + 0.4329510) + 0.238081);
    return clamp(o * c, vec3<f32>(0.0), vec3<f32>(1.0));
    } else if (tone == 5) {
    var c = c0 * e;
    let x = min(c.r, min(c.g, c.b));
    let off = select(0.04, x - 6.25 * x * x, x < 0.08);
    c = c - vec3<f32>(off);
    let peak = max(c.r, max(c.g, c.b));
    if (peak < 0.76) { return c; }
    let d = 0.24;
    let np = 1.0 - d * d / (peak + d - 0.76);
    c = c * (np / peak);
    let g = 1.0 - 1.0 / (0.15 * (peak - np) + 1.0);
    return mix(c, vec3<f32>(np), g);
    } else if (tone == 6) {
    let to2020 = mat3x3<f32>(vec3<f32>(0.6274, 0.0691, 0.0164), vec3<f32>(0.3293, 0.9195, 0.0880),
                             vec3<f32>(0.0433, 0.0113, 0.8956));
    let from2020 = mat3x3<f32>(vec3<f32>(1.6605, -0.1246, -0.0182), vec3<f32>(-0.5876, 1.1329, -0.1006),
                               vec3<f32>(-0.0728, -0.0083, 1.1187));
    let inset = mat3x3<f32>(vec3<f32>(0.856627153315983, 0.137318972929847, 0.11189821299995),
                            vec3<f32>(0.0951212405381588, 0.761241990602591, 0.0767994186031903),
                            vec3<f32>(0.0482516061458583, 0.101439036467562, 0.811302368396859));
    let outset = mat3x3<f32>(vec3<f32>(1.1271005818144368, -0.1413297634984383, -0.14132976349843826),
                             vec3<f32>(-0.11060664309660323, 1.157823702216272, -0.11060664309660294),
                             vec3<f32>(-0.016493938717834573, -0.016493938717834257, 1.2519364065950405));
    var c = inset * (to2020 * (c0 * e));
    c = clamp((log2(max(c, vec3<f32>(1e-10))) + 12.47393) / 16.5, vec3<f32>(0.0), vec3<f32>(1.0));
    let x2 = c * c;
    let x4 = x2 * x2;
    c = 15.5 * x4 * x2 - 40.14 * x4 * c + 31.96 * x4 - 6.868 * x2 * c + 0.4298 * x2 + 0.1191 * c - 0.00232;
    c = pow(max(vec3<f32>(0.0), outset * c), vec3<f32>(2.2));
    return clamp(from2020 * c, vec3<f32>(0.0), vec3<f32>(1.0));
    } else if (tone == 7) {
    return c0 * e;
    }
    return c0;
}

fn c2v_encode(c0: vec3<f32>, top: f32) -> vec3<f32> {
    let c = clamp(c0, vec3<f32>(0.0), vec3<f32>(top));
    return select(1.055 * pow(c, vec3<f32>(1.0 / 2.4)) - vec3<f32>(0.055), c * 12.92, c <= vec3<f32>(0.0031308));
}
"""
TONE_WGSL = TONE_FN + """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy);
    let c = textureLoad(colorTex, p, 0) + u_effect.under * (1.0 - textureLoad(colorTex, p, 0).a);
    if (c.a <= 0.0) { return vec4<f32>(0.0); }
    var s = c.rgb / c.a;
    $$ if tone_all
    s = c2v_tone(s, u_effect.exposure, {{ tone }});
    $$ else
    if (textureLoad(depthTex, p, 0) < 1.0) { s = c2v_tone(s, u_effect.exposure, {{ tone }}); }
    $$ endif
    return vec4<f32>(c2v_encode(s, {{ top }}) * c.a, c.a);
}
"""
OUT_WGSL = TONE_FN + """
var<private> c2v_own: f32 = 1.0;
fn c2v_out(c: vec4<f32>, z: f32) -> vec4<f32> {
    let o = u_stdinfo.c2v_out;
    if (o.x == 0.0) { return vec4<f32>(c.rgb * c2v_own, c.a); }
    var s = c.rgb;
    if (z < 0.9999999) { s = c2v_tone(s, o.y, i32(o.z)); }
    return vec4<f32>(c2v_encode(s, o.w) * c2v_own, clamp(c.a, 0.0, 1.0));
}
"""
OUT_APPLY = "fn apply_virtual_fields_of_fragment_output(outp: ptr<function,FragmentOutput>"

AIR_WGSL = LN.LENS_VIEW_WGSL + """
fn c2v_atten(d: f32, cutoff: f32) -> f32 {
    var f = 1.0 / max(d * d, 0.01);
    if (cutoff > 0.0) {
        let q = clamp(1.0 - pow(d / cutoff, 4.0), 0.0, 1.0);
        f = f * q * q;
    }
    return f;
}

@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy);
    var c = textureLoad(colorTex, p, 0);
    let size = vec2<f32>(textureDimensions(colorTex));
    let d = textureLoad(depthTex, p, 0);
    let ndc = vec2<f32>((f32(p.x) + 0.5) / size.x * 2.0 - 1.0, 1.0 - (f32(p.y) + 0.5) / size.y * 2.0);
    let vh = u_effect.inv_proj * vec4<f32>(ndc, min(d, 1.0), 1.0);
    $$ if lens
    let vp = c2v_lens_view(vec2<f32>(p) + 0.5, size, min(d, 1.0), u_effect.lens);
    let depth = length(vp);
    $$ else
    let vp = vh.xyz / vh.w;
    let depth = -vp.z;
    $$ endif
    if (d < 1.0 && u_effect.fog.a > 0.0) {
        let f = clamp((depth - u_effect.fog_range.x) / max(u_effect.fog_range.y - u_effect.fog_range.x, 1e-5), 0.0, 1.0);
        c = vec4<f32>(c.rgb * (1.0 - f) + u_effect.fog.rgb * f * c.a, c.a);
    }
    let eye = (u_effect.cam * vec4<f32>(0.0, 0.0, 0.0, 1.0)).xyz;
    let hit = (u_effect.cam * vec4<f32>(vp, 1.0)).xyz;
    let ray = hit - eye;
    let tmax = length(ray);
    let rd = ray / max(tmax, 1e-6);
    var acc = vec3<f32>(0.0);
    for (var i = 0; i < {{ n }}; i = i + 1) {
        let lp = u_effect.vpos[i];
        let ld = u_effect.vdir[i];
        let lc = u_effect.vcol[i];
        let lr = u_effect.vrange[i];
        let centre = lp.xyz + ld.xyz * lr.x * 0.5;
        let rad = lr.z;
        let oc = eye - centre;
        let b = dot(oc, rd);
        let disc = b * b - (dot(oc, oc) - rad * rad);
        if (disc <= 0.0) { continue; }
        let s = sqrt(disc);
        let t0 = max(-b - s, 0.0);
        let t1 = min(-b + s, tmax);
        if (t1 <= t0) { continue; }
        let dt = (t1 - t0) / {{ steps }}.0;
        var sum = vec3<f32>(0.0);
        for (var k = 0; k < {{ steps }}; k = k + 1) {
            let x = eye + rd * (t0 + (f32(k) + 0.5) * dt);
            let v = x - lp.xyz;
            let dist = length(v);
            let ca = dot(v, ld.xyz) / max(dist, 1e-6);
            let spot = smoothstep(ld.w, lc.w, ca);
            sum = sum + lc.rgb * spot * c2v_atten(dist, lr.y);
        }
        acc = acc + sum * dt * lp.w;
    }
    let m = max(acc.r, max(acc.g, acc.b));
    return vec4<f32>(c.rgb + acc, clamp(c.a + (1.0 - c.a) * m, 0.0, 1.0));
}
"""
AIR_MAX = 4
AIR_STEPS = 48
AO_VIEW_WGSL = LN.LENS_VIEW_WGSL + """
fn c2v_view(p: vec2<i32>, size: vec2<f32>) -> vec4<f32> {
    let q = clamp(p, vec2<i32>(0), vec2<i32>(size) - 1);
    let d = textureLoad(depthTex, q, 0);
    let ndc = vec2<f32>((f32(q.x) + 0.5) / size.x * 2.0 - 1.0, 1.0 - (f32(q.y) + 0.5) / size.y * 2.0);
    $$ if lens
    return vec4<f32>(c2v_lens_view(vec2<f32>(q) + 0.5, size, min(d, 1.0), u_effect.lens), select(0.0, 1.0, d < 1.0));
    $$ else
    let vh = u_effect.inv_proj * vec4<f32>(ndc, min(d, 1.0), 1.0);
    return vec4<f32>(vh.xyz / vh.w, select(0.0, 1.0, d < 1.0));
    $$ endif
}
"""
AO_RAW_WGSL = AO_VIEW_WGSL + """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy);
    let size = vec2<f32>(textureDimensions(depthTex));
    let c = c2v_view(p, size);
    if (c.w == 0.0) { return vec4<f32>(0.0); }
    let P = c.xyz;
    let l = c2v_view(p - vec2<i32>(1, 0), size).xyz;
    let r = c2v_view(p + vec2<i32>(1, 0), size).xyz;
    let u = c2v_view(p - vec2<i32>(0, 1), size).xyz;
    let b = c2v_view(p + vec2<i32>(0, 1), size).xyz;
    let dx = select(r - P, P - l, (abs(l.z - P.z) < abs(r.z - P.z) && any(l != P)) || all(r == P));
    let dy = select(P - u, b - P, (abs(b.z - P.z) < abs(u.z - P.z) && any(b != P)) || all(u == P));
    let cr = cross(dx, dy);
    if (dot(cr, cr) <= 0.0) { return vec4<f32>(0.0); }
    var n = normalize(cr);
    $$ if persp
    let toward = -P;
    $$ if lens
    let rpx = u_effect.radius * u_effect.pscale / max(length(P), 1e-6);
    $$ else
    let rpx = u_effect.radius * u_effect.pscale / max(-P.z, 1e-6);
    $$ endif
    $$ else
    let toward = vec3<f32>(0.0, 0.0, 1.0);
    let rpx = u_effect.radius * u_effect.pscale;
    $$ endif
    if (dot(n, toward) < 0.0) { n = -n; }
    let rad = min(rpx, u_effect.maxpx);
    if (rad < 1.0) { return vec4<f32>(0.0); }
    let phi = fract(52.9829189 * fract(dot(varyings.position.xy, vec2<f32>(0.06711056, 0.00583715)))) * 6.2831853;
    let r2 = u_effect.radius * u_effect.radius;
    var occ = 0.0;
    for (var i = 0; i < 16; i = i + 1) {
        let a = sqrt((f32(i) + 0.5) / 16.0);
        let th = f32(i) * 2.39996323 + phi;
        let q = c2v_view(p + vec2<i32>(round(vec2<f32>(cos(th), sin(th)) * a * rad)), size);
        if (q.w == 0.0) { continue; }
        let v = q.xyz - P;
        let vv = dot(v, v);
        occ = occ + max(dot(v, n) * inverseSqrt(vv + 1e-12) - 0.05, 0.0) * max(1.0 - vv / r2, 0.0);
    }
    return vec4<f32>(clamp(occ / 8.0, 0.0, 1.0), 0.0, 0.0, 1.0);
}
"""
AO_APPLY_WGSL = AO_VIEW_WGSL + """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy);
    let size = vec2<f32>(textureDimensions(depthTex));
    let c = textureLoad(colorTex, p, 0);
    let v0 = c2v_view(p, size);
    if (v0.w == 0.0) { return c; }
    var s = 0.0;
    var w = 0.0;
    for (var dy = -2; dy <= 2; dy = dy + 1) {
        for (var dx = -2; dx <= 2; dx = dx + 1) {
            let q = p + vec2<i32>(dx, dy);
            let vq = c2v_view(q, size);
            $$ if lens
            let z0 = length(v0.xyz);
            let zq = length(vq.xyz);
            $$ else
            let z0 = v0.z;
            let zq = vq.z;
            $$ endif
            let k = select(0.0, 1.0, vq.w > 0.0 && abs(zq - z0) <= 0.02 * abs(z0) + 0.1 * u_effect.radius);
            s = s + textureLoad(aoTex, clamp(q, vec2<i32>(0), vec2<i32>(size) - 1), 0).r * k;
            w = w + k;
        }
    }
    let o = s / max(w, 1.0) * u_effect.strength;
    return vec4<f32>(c.rgb * (1.0 - o), c.a + (1.0 - c.a) * o);
}
"""

COPY_WGSL = """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    return textureLoad(colorTex, vec2<i32>(varyings.position.xy), 0);
}
"""

PARTICLE_WGSL = """
struct U {
    size: vec4<f32>,
    cam: vec4<f32>,
};
@group(0) @binding(0) var<uniform> u: U;
@group(0) @binding(1) var<storage, read> parts: array<vec4<f32>>;
@group(0) @binding(2) var depthTex: texture_depth_2d;

struct V {
    @builtin(position) pos: vec4<f32>,
    @location(0) off: vec2<f32>,
    @location(1) @interpolate(flat) i: u32,
};

@vertex
fn vs_main(@builtin(vertex_index) vi: u32, @builtin(instance_index) ii: u32) -> V {
    var corners = array<vec2<f32>, 6>(vec2<f32>(-1.0, -1.0), vec2<f32>(1.0, -1.0), vec2<f32>(-1.0, 1.0),
                                      vec2<f32>(-1.0, 1.0), vec2<f32>(1.0, -1.0), vec2<f32>(1.0, 1.0));
    let a = parts[ii * 3u];
    let off = corners[vi] * (a.z + 1.0);
    let px = a.xy + off;
    var o: V;
    o.pos = vec4<f32>(px.x / u.size.x * 2.0 - 1.0, 1.0 - px.y / u.size.y * 2.0, 0.0, 1.0);
    o.off = off;
    o.i = ii;
    return o;
}

@fragment
fn fs_main(v: V) -> @location(0) vec4<f32> {
    let a = parts[v.i * 3u];
    let b = parts[v.i * 3u + 1u];
    let c = parts[v.i * 3u + 2u];
    let k = 1.0 - smoothstep(1.0 - b.z - b.y, 1.0, length(v.off) / a.z);
    let d = textureLoad(depthTex, vec2<i32>(v.pos.xy), 0);
    var fade = 1.0;
    if (d < 1.0) {
        let n = u.cam.x;
        let f = u.cam.y;
        var z = n + d * (f - n);
        if (u.cam.z > 0.5) { z = n * f / (f - (f - n) * d); }
        fade = clamp((z - a.w) / max(b.x, 1e-6), 0.0, 1.0);
    }
    let rgb = c.rgb * (k * fade);
    return vec4<f32>(rgb, min(max(rgb.r, max(rgb.g, rgb.b)), 1.0));
}
"""
PARTICLE_BLEND = {"color": {"operation": "add", "src_factor": "one", "dst_factor": "one"},
                  "alpha": {"operation": "add", "src_factor": "one-minus-dst-alpha", "dst_factor": "one"}}

BRIGHT_WGSL = """
fn c2v_bright(c: vec3<f32>) -> vec3<f32> {
    let lum = dot(c, vec3<f32>(0.2126, 0.7152, 0.0722));
    let t = u_effect.threshold;
    return c * (smoothstep(t - 0.1, t + 0.1, lum) * max(lum - t, 0.0) / max(lum, 1e-4));
}

@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy) * 2;
    let hi = vec2<i32>(textureDimensions(colorTex)) - 1;
    var s = vec3<f32>(0.0);
    for (var j = 0; j < 2; j = j + 1) {
        for (var i = 0; i < 2; i = i + 1) {
            s = s + c2v_bright(textureLoad(colorTex, min(p + vec2<i32>(i, j), hi), 0).rgb);
        }
    }
    return vec4<f32>(s * 0.25, 1.0);
}
"""
DOWN_WGSL = """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy) * 2;
    let hi = vec2<i32>(textureDimensions(srcTex)) - 1;
    return (textureLoad(srcTex, min(p, hi), 0) + textureLoad(srcTex, min(p + vec2<i32>(1, 0), hi), 0) +
            textureLoad(srcTex, min(p + vec2<i32>(0, 1), hi), 0) + textureLoad(srcTex, min(p + vec2<i32>(1, 1), hi), 0))
        * 0.25;
}
"""
BLUR_WGSL = """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = vec2<i32>(varyings.position.xy);
    let hi = vec2<i32>(textureDimensions(srcTex)) - 1;
    let d = vec2<i32>(i32(u_effect.dx), i32(u_effect.dy));
    let n = i32(u_effect.taps);
    var s = vec4<f32>(0.0);
    var w = 0.0;
    for (var i = -n; i <= n; i = i + 1) {
        let k = exp(-0.5 * f32(i * i) / (u_effect.sigma * u_effect.sigma));
        s = s + textureLoad(srcTex, clamp(p + d * i, vec2<i32>(0), hi), 0) * k;
        w = w + k;
    }
    return s / w;
}
"""
MIX_WGSL = """
fn c2v_up(t: texture_2d<f32>, p: vec2<f32>, s: f32) -> vec3<f32> {
    let q = p / s - 0.5;
    let i = floor(q);
    let f = q - i;
    let hi = vec2<i32>(textureDimensions(t)) - 1;
    let a = vec2<i32>(i);
    let t00 = textureLoad(t, clamp(a, vec2<i32>(0), hi), 0).rgb;
    let t10 = textureLoad(t, clamp(a + vec2<i32>(1, 0), vec2<i32>(0), hi), 0).rgb;
    let t01 = textureLoad(t, clamp(a + vec2<i32>(0, 1), vec2<i32>(0), hi), 0).rgb;
    let t11 = textureLoad(t, clamp(a + vec2<i32>(1, 1), vec2<i32>(0), hi), 0).rgb;
    return mix(mix(t00, t10, f.x), mix(t01, t11, f.x), f.y);
}

@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let p = varyings.position.xy;
    let c = textureLoad(colorTex, vec2<i32>(p), 0);
    let b = (c2v_up(b0Tex, p, u_effect.s0) + c2v_up(b1Tex, p, u_effect.s1) + c2v_up(b2Tex, p, u_effect.s2) +
             c2v_up(b3Tex, p, u_effect.s3) + c2v_up(b4Tex, p, u_effect.s4)) * (u_effect.strength / 5.0);
    let m = min(max(b.r, max(b.g, b.b)), 1.0);
    return vec4<f32>(c.rgb + b, c.a + (1.0 - c.a) * m);
}
"""
BLOOM_SCALES = 5
BLOOM_LEVELS = 10


def bloom_plan(W: int, H: int, radius: float) -> tuple[list, list]:
    want = []
    for j in range(BLOOM_SCALES):
        sp = radius * 2.0 ** (j - BLOOM_SCALES + 1) * H
        want.append((min(max(math.floor(math.log2(max(sp, 1e-9))) - 2, 0), BLOOM_LEVELS - 1), sp))
    sizes = [(max(W // 2, 1), max(H // 2, 1))]
    while len(sizes) <= max(lv for lv, _ in want) and min(sizes[-1]) > 2:
        sizes.append((max(sizes[-1][0] // 2, 1), max(sizes[-1][1] // 2, 1)))
    scales = []
    for lv, sp in want:
        lv = min(lv, len(sizes) - 1)
        sig = max(sp / 2 ** (lv + 1), 1e-3)
        scales.append((lv, sig, min(math.ceil(3 * sig), 32)))
    return sizes, scales


AVG_WGSL = """
@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let base = vec2<i32>(varyings.position.xy) * {{ k }};
    var acc = vec4<f32>(0.0);
    for (var dy = 0; dy < {{ k }}; dy = dy + 1) {
        for (var dx = 0; dx < {{ k }}; dx = dx + 1) {
            acc = acc + textureLoad(colorTex, base + vec2<i32>(dx, dy), 0);
        }
    }
    acc = acc / f32({{ k }} * {{ k }});
    return acc + u_effect.background * (1.0 - acc.a);
}
"""

# three.js BokehShader (MIT) with its rings replaced by an even disc: one tap per BOKEH_TAP square samples, turned at
# every sample; on premultiplied colour so transparent edges keep their colour, alpha kept
BOKEH_TAP, BOKEH_LEAST, BOKEH_MOST = 4.0, 32, 128
BOKEH_WGSL = """
fn c2v_view_z(d: f32) -> f32 {
    let n = u_effect.near;
    let f = u_effect.far;
    $$ if persp
    return n * f / ((f - n) * d - f);
    $$ else
    return d * (n - f) - n;
    $$ endif
}

fn c2v_blur(vz: f32) -> f32 {
    return clamp((u_effect.focus + vz) * u_effect.aperture, -u_effect.maxblur, u_effect.maxblur);
}

@fragment
fn fs_main(varyings: Varyings) -> @location(0) vec4<f32> {
    let uv = varyings.texCoord;
    let size = vec2<f32>(textureDimensions(colorTex));
    let z0 = c2v_view_z(textureLoad(depthTex, vec2<i32>(uv * size), 0));
    let b0 = abs(c2v_blur(z0));
    let r0 = 0.4 * b0 * size.x;
    let count = i32(clamp(ceil(3.14159265 * r0 * r0 / TAP), LEAST, MOST));
    let phi = fract(52.9829189 * fract(dot(floor(varyings.position.xy), vec2<f32>(0.06711056, 0.00583715)))) * 6.2831853;
    var col = textureSampleLevel(colorTex, texSampler, uv, 0.0);
    var wsum = 1.0;
    let reach = vec2<f32>(0.4 * b0, 0.4 * b0 * u_effect.aspect);
    for (var i = 1; i < count; i = i + 1) {
        let r = sqrt((f32(i) + 0.5) / f32(count));
        let th = f32(i) * 2.39996323 + phi;
        let q = uv + vec2<f32>(cos(th), sin(th)) * r * reach;
        let zi = c2v_view_z(textureLoad(depthTex, clamp(vec2<i32>(q * size), vec2<i32>(0), vec2<i32>(size) - 1), 0));
        let w = select(clamp(abs(c2v_blur(zi)) / max(b0 * r, 1e-6), 0.0, 1.0), 1.0, zi <= z0 + 1e-4);
        col = col + textureSampleLevel(colorTex, texSampler, q, 0.0) * w;
        wsum = wsum + w;
    }
    return col / wsum;
}
""".replace("TAP", str(BOKEH_TAP)).replace("LEAST", f"{BOKEH_LEAST}.0").replace("MOST", f"{BOKEH_MOST}.0")
