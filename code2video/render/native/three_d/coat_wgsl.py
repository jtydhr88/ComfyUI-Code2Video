from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import numpy as np

TABLES = Path(__file__).parents[4] / "web/runtime/vendor/three/addons/lights/RectAreaLightTexturesLib.js"
OLD_SHEEN = "fn IBLSheenBRDF(normal: vec3<f32>, view_dir: vec3<f32>, roughness: f32) -> f32 {"
SHEEN_WGSL = """fn c2v_sheen_albedo(normal: vec3<f32>, dir: vec3<f32>, roughness: f32) -> f32 {
    let r_inv = 1.0 / (roughness + 0.1);
    let a = -1.9362 + 1.0678 * roughness + 0.4573 * roughness * roughness - 0.8469 * r_inv;
    let b = -0.6014 + 0.5538 * roughness - 0.4670 * roughness * roughness - 0.1255 * r_inv;
    return saturate(exp(a * saturate(dot(normal, dir)) + b));
}

fn c2v_under_sheen(albedo: f32, material: PhysicalMaterial) -> f32 {
    return 1.0 - max(material.sheen_color.r, max(material.sheen_color.g, material.sheen_color.b)) * albedo;
}

"""
ALBEDO = "c2v_sheen_albedo(geometry.normal, geometry.view_dir, material.sheen_roughness)"
KEPT = """    var c2v_kept = 1.0;
    $$ if USE_SHEEN is defined
        c2v_kept = c2v_under_sheen(""" + ALBEDO + """, material);
    $$ endif
"""
DIFFUSE = "    (*reflected_light).indirect_diffuse += irradiance * BRDF_Lambert( material.diffuse_color );"
IBL = "    (*reflected_light).indirect_specular += (radiance * single_scatter"
IBL_DIFFUSE = "(*reflected_light).indirect_diffuse += diffuse * cosine_weighted_irradiance;"
PBR = {
    OLD_SHEEN: SHEEN_WGSL + OLD_SHEEN,
    "geometry.clearcoat_normal, material.specular_color, material.clearcoat_f90":
        "geometry.clearcoat_normal, material.clearcoat_f0, material.clearcoat_f90",
    "let irradiance = dot_nl * direct_light.color;": "var irradiance = dot_nl * direct_light.color;",
    "geometry.normal, material.sheen_color, material.sheen_roughness );":
        "geometry.normal, material.sheen_color, material.sheen_roughness );\n        irradiance *= c2v_under_sheen(max(" + ALBEDO
        + ", c2v_sheen_albedo(geometry.normal, direct_light.direction, material.sheen_roughness)), material);",
    "irradiance * material.sheen_color * IBLSheenBRDF( geometry.normal, geometry.view_dir, material.sheen_roughness )":
        "irradiance * RECIPROCAL_PI * material.sheen_color * " + ALBEDO,
    IBL: KEPT + IBL.replace("+= (", "+= c2v_kept * ("),
    IBL_DIFFUSE: IBL_DIFFUSE.replace("+= ", "+= c2v_kept * "),
    DIFFUSE: KEPT + "    $$ if USE_SHEEN is defined\n        sheen_specular_indirect += irradiance * RECIPROCAL_PI * material.sheen_color * "
        + ALBEDO + ";\n    $$ endif\n" + DIFFUSE.replace("+= ", "+= c2v_kept * ")}
MESH = {"physical_color = physical_color * sheen_energy_comp + (": "physical_color = physical_color + ("}
COAT_WGSL = """
$$ if USE_CLEARCOAT is defined
fn c2v_ltc_edge(v1: vec3<f32>, v2: vec3<f32>) -> vec3<f32> {
    let x = dot(v1, v2);
    let y = abs(x);
    let v = (0.8543985 + (0.4965155 + 0.0145206 * y) * y) / (3.4175940 + (4.1616724 + y) * y);
    return cross(v1, v2) * select(0.5 * inverseSqrt(max(1.0 - x * x, 1e-7)) - v, v, x > 0.0);
}

fn c2v_rect_coat(m: mat4x4<f32>, geometry: GeometricContext, material: PhysicalMaterial) {
    let c = m[0].xyz - geometry.position;
    let ex = m[1].xyz;
    let ey = m[2].xyz;
    if (dot(m[3].rgb, vec3<f32>(1.0)) <= 0.0 || dot(c, cross(ex, ey)) > 0.0) { return; }
    let n = geometry.clearcoat_normal;
    let v = geometry.view_dir;
    let uv = vec2<f32>(material.clearcoat_roughness, sqrt(1.0 - saturate(dot(n, v)))) * 63.0 / 64.0 + 0.5 / 64.0;
    let t1 = textureSampleLevel(t_c2v_ltc1, s_c2v_ltc1, uv, 0.0);
    let t2 = textureSampleLevel(t_c2v_ltc2, s_c2v_ltc2, uv, 0.0);
    let x = normalize(v - n * dot(v, n) + 1e-5 * (ex - n * dot(ex, n)));
    let to = mat3x3<f32>(vec3<f32>(t1.x, 0.0, t1.y), vec3<f32>(0.0, 1.0, 0.0), vec3<f32>(t1.z, 0.0, t1.w)) *
        transpose(mat3x3<f32>(x, -cross(n, x), n));
    let p0 = normalize(to * (c - ex - ey));
    let p1 = normalize(to * (c + ex - ey));
    let p2 = normalize(to * (c + ex + ey));
    let p3 = normalize(to * (c - ex + ey));
    let f = c2v_ltc_edge(p0, p1) + c2v_ltc_edge(p1, p2) + c2v_ltc_edge(p2, p3) + c2v_ltc_edge(p3, p0);
    let l = length(f);
    clearcoat_specular_direct += m[3].rgb * max((l * l + f.z) / (l + 1.0), 0.0) *
        (material.clearcoat_f0 * t2.x + (material.clearcoat_f90 - material.clearcoat_f0) * t2.y);
}
$$ endif

"""


def swapped(code: str, changes: dict) -> str | None:
    for k, v in changes.items():
        if code.count(k) != 1:
            return None
        code = code.replace(k, v)
    return code


@lru_cache(maxsize=1)
def tables() -> list[np.ndarray]:
    found = re.findall(r"const LTC_MAT_\d = \[(.*?)\];", TABLES.read_text(encoding="utf-8"), re.S)
    return [np.array(t.replace(" ", "").split(","), np.float32).reshape(64, 64, 4) for t in found]
