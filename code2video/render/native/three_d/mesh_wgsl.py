from __future__ import annotations

HEMI_ANCHOR = "var irradiance = getAmbientLightIrradiance( ambient_color );"
FRAG_ANCHOR = "@fragment\nfn fs_main(varyings: Varyings, @builtin(front_facing) is_front: bool)"
REFLECTED_ANCHOR = "// Init the reflected light."
PUNCTUAL_INC = "{$ include 'pygfx.light_punctual.wgsl' $}"
SHADOW_ANCHOR = "punctual_light.color *= shadow;"
OUT_ANCHOR = "let out_color = vec4<f32>(physical_color, diffuse_color.a);"
DIRECT_CALL = "RE_Direct( punctual_light, geometry, material, &reflected_light );"
INDIRECT_CALL = "RE_IndirectDiffuse( irradiance, geometry, material, &reflected_light );"
IBL_CALL = "RE_IndirectSpecular(ibl_radiance, ibl_irradiance, clearcoat_ibl_radiance, geometry, material, &reflected_light);"
POS_ANCHOR = "let world_pos = world_transform * vec4<f32>(raw_pos, 1.0);"
NDC_ANCHOR = "var ndc_pos = u_stdinfo.projection_transform * u_stdinfo.cam_transform * world_pos;"
LIGHT_INFO = {"point": "var punctual_light = getPointLightInfo(point_light, geometry);",
              "spot": "var punctual_light = getSpotLightInfo(spot_light, geometry);",
              "dir": "var punctual_light = getDirectionalLightInfo(dir_light, geometry);"}
SHADED = """
        if ({k}_light.c2v_soft.y < 0.0) {{ punctual_light.color = vec3<f32>(0.0); }}
        $$ if c2v_rays and receive_shadow
        if ({k}_light.c2v_soft.y > 0.0) {{
            let shadow = c2v_ray_lit(varyings.position.xy, varyings.world_pos, i32({k}_light.c2v_soft.y) - 1);
            punctual_light.color *= shadow;
        }}
        $$ endif"""
RAYS_WGSL = """
$$ if c2v_rays
fn c2v_ray_lit(at: vec2<f32>, world: vec3<f32>, layer: i32) -> f32 {
    let size = vec2<f32>(textureDimensions(t_c2v_rays));
    var p = at;
    if (u_stdinfo.c2v_lens.x > 0.0) {
        let v = (u_stdinfo.c2v_turn * u_stdinfo.cam_transform * vec4<f32>(world, 1.0)).xyz;
        p = size * 0.5 + c2v_lens_img(v) * vec2<f32>(1.0, -1.0) * size.y / u_stdinfo.c2v_lens.x;
    }
    return textureLoad(t_c2v_rays, clamp(vec2<i32>(p), vec2<i32>(0), vec2<i32>(size) - 1), layer, 0).r;
}
$$ endif

"""
TOON_UNIFORMS = dict(c2v_tn="4xf4", c2v_tr="4xf4", c2v_tx="4xf4", c2v_ol="4xf4")
TOON_WGSL = """
fn c2v_toon(light: IncidentLight, n: vec3<f32>, albedo: vec3<f32>, sh: f32,
            reflected_light: ptr<function, ReflectedLight>) {
    let s = max(u_material.c2v_tx.x, 1e-4);
    let t = smoothstep(u_material.c2v_tn.w - s, u_material.c2v_tn.w + s, dot(n, light.direction)) * sh;
    (*reflected_light).direct_diffuse += light.color * BRDF_Lambert(albedo * mix(u_material.c2v_tn.rgb, vec3<f32>(1.0), t));
}

"""
TOON_PUNCTUAL = {SHADOW_ANCHOR: "\n$$ if c2v_mode == 4\nc2v_sh = shadow;\n$$ else\n" + SHADOW_ANCHOR + "\n$$ endif\n",
                 DIRECT_CALL: "\n$$ if c2v_mode == 4\nc2v_toon(punctual_light, normal, physical_albedo, c2v_sh, "
                              "&reflected_light);\nc2v_sh = 1.0;\n$$ else\n" + DIRECT_CALL + "\n$$ endif\n"}
TOON_INDIRECT = {INDIRECT_CALL: "\n$$ if c2v_mode == 4\nreflected_light.indirect_diffuse += irradiance * "
                                "BRDF_Lambert(physical_albedo);\n$$ else\n" + INDIRECT_CALL + "\n$$ endif\n",
                 IBL_CALL: "\n$$ if c2v_mode == 4\nreflected_light.indirect_diffuse += ibl_irradiance * "
                           "BRDF_Lambert(physical_albedo);\n$$ else\n" + IBL_CALL + "\n$$ endif\n",
                 POS_ANCHOR: "$$ if c2v_mode == 5\n    let c2v_len = length(load_s_normals(i0));\n    "
                             "if (u_material.c2v_ol.w < 0.0) { raw_pos = raw_pos - normalize(raw_normal) * c2v_len * "
                             "u_material.c2v_ol.w; }\n    $$ endif\n    " + POS_ANCHOR,
                 NDC_ANCHOR: NDC_ANCHOR + """
    $$ if c2v_mode == 5
    if (u_material.c2v_ol.w > 0.0 && u_stdinfo.c2v_lens.x > 0.0) {
        let c2v_t = u_stdinfo.c2v_turn * u_stdinfo.cam_transform;
        let c2v_ln = (c2v_t * vec4<f32>((transpose(u_wobject.world_transform_inv) * vec4<f32>(raw_normal, 0.0)).xyz, 0.0)).xyz;
        if (dot(c2v_ln, c2v_ln) > 1e-12) {
            let c2v_lp = c2v_lens_push((c2v_t * world_pos).xyz, normalize(c2v_ln), c2v_len,
                                       u_material.c2v_ol.w * u_stdinfo.c2v_lens.x);
            ndc_pos = u_stdinfo.projection_transform * transpose(u_stdinfo.c2v_turn) * vec4<f32>(c2v_lp, 1.0);
        }
    } else if (u_material.c2v_ol.w > 0.0) {
        let c2v_wn = (transpose(u_wobject.world_transform_inv) * vec4<f32>(raw_normal, 0.0)).xyz;
        let c2v_px = (u_stdinfo.projection_transform * u_stdinfo.cam_transform * vec4<f32>(c2v_wn, 0.0)).xy *
            u_stdinfo.logical_size;
        if (dot(c2v_px, c2v_px) > 1e-12) {
            let c2v_vn = normalize((u_stdinfo.cam_transform * vec4<f32>(c2v_wn, 0.0)).xyz);
            let c2v_k = vec2<f32>(u_stdinfo.logical_size.y / u_stdinfo.logical_size.x, 1.0) *
                max(c2v_len * length(c2v_vn.xy), 1.0);
            ndc_pos = vec4<f32>(ndc_pos.xy + normalize(c2v_px) * c2v_k * 2.0 * u_material.c2v_ol.w * ndc_pos.w,
                                ndc_pos.zw);
        }
    }
    $$ endif"""}
TOON_OUT = """$$ elif c2v_mode == 4
    let c2v_f = 1.0 - abs(dot(normal, view));
    var c2v_c = physical_color - reflected_light.direct_specular - reflected_light.indirect_specular +
        u_material.c2v_tr.rgb * smoothstep(1.0 - u_material.c2v_tr.w, 1.0, c2v_f);
    $$ if c2v_matcap
    let c2v_vn = (u_stdinfo.c2v_turn * u_stdinfo.cam_transform * vec4<f32>(normal, 0.0)).xyz;
    let c2v_vd = (u_stdinfo.c2v_turn * u_stdinfo.cam_transform * vec4<f32>(view, 0.0)).xyz;
    let c2v_x = normalize(vec3<f32>(c2v_vd.z, 0.0, -c2v_vd.x));
    let c2v_y = cross(c2v_vd, c2v_x);
    let c2v_m = vec2<f32>(dot(c2v_x, c2v_vn), dot(c2v_y, c2v_vn)) * 0.495 + 0.5;
    c2v_c = c2v_c + srgb2physical(textureSample(t_c2v_matcap, s_c2v_matcap, vec2<f32>(c2v_m.x, 1.0 - c2v_m.y)).rgb) *
        u_material.c2v_tx.z;
    $$ endif
    let out_color = vec4<f32>(c2v_c, diffuse_color.a + (1.0 - diffuse_color.a) * u_material.c2v_tx.y * c2v_f);
    $$ elif c2v_mode == 5
    if ((dot(cross(dpdy(varyings.world_pos), dpdx(varyings.world_pos)), view) > 0.0) == is_front) { discard; }
    let out_color = vec4<f32>(u_material.c2v_ol.rgb, 1.0);
    $$ elif c2v_mode == 6
    let out_color = vec4<f32>(physical_albedo, diffuse_color.a);
    """
PREMUL_OUT = """
    $$ if c2v_premul
    c2v_own = u_material.color.a * u_material.opacity;
    $$ endif
    $$ if c2v_premul and c2v_mode != 6
    let c2v_d = reflected_light.direct_diffuse + reflected_light.indirect_diffuse;
    let c2v_ta = diffuse_color.a / max(c2v_own, 1e-6);
    let c2v_out = vec4<f32>(c2v_d + (out_color.rgb - c2v_d) * c2v_ta, out_color.a);
    $$ else
    let c2v_out = out_color;
    $$ endif"""
MODE_OUT = """$$ if c2v_mode == 1
    let out_color = vec4<f32>(vec3<f32>(0.0), diffuse_color.a * (1.0 - c2v_shadow));
    $$ elif c2v_mode == 2
    let c2v_t = clamp(u_material.c2v_glass, 0.0, 1.0);
    $$ if lighting
    let c2v_spec = reflected_light.direct_specular + reflected_light.indirect_specular;
    $$ else
    let c2v_spec = vec3<f32>(0.0);
    $$ endif
    let c2v_rest = physical_color - c2v_spec;
    let c2v_a = clamp(1.0 - c2v_t + max(c2v_spec.r, max(c2v_spec.g, c2v_spec.b)), 0.0, 1.0);
    let out_color = vec4<f32>((c2v_rest * (1.0 - c2v_t) + c2v_spec) * diffuse_color.a, c2v_a * diffuse_color.a);
    $$ elif c2v_mode == 3
    let c2v_t = clamp(u_material.c2v_glass, 0.0, 1.0);
    let c2v_spec = reflected_light.direct_specular + reflected_light.indirect_specular;
    let c2v_a = clamp(1.0 - c2v_t + max(c2v_spec.r, max(c2v_spec.g, c2v_spec.b)), 0.0, 1.0);
    let c2v_w = u_wobject.world_transform;
    let c2v_s = vec3<f32>(length(c2v_w[0].xyz), length(c2v_w[1].xyz), length(c2v_w[2].xyz));
    let c2v_ray = normalize(refract(-view, normal, 1.0 / u_material.c2v_ior)) * u_material.c2v_thick * c2v_s;
    let c2v_clip = u_stdinfo.projection_transform * u_stdinfo.cam_transform * vec4<f32>(varyings.world_pos + c2v_ray, 1.0);
    let c2v_uv = vec2<f32>(0.5, 0.5) + vec2<f32>(0.5, -0.5) * c2v_clip.xy / c2v_clip.w;
    let c2v_wide = select(f32(textureDimensions(t_c2v_back).x), u_stdinfo.c2v_lens.y, u_stdinfo.c2v_lens.y > 0.0);
    let c2v_lod = log2(c2v_wide) * u_material.roughness *
        clamp(u_material.c2v_ior * 2.0 - 2.0, 0.0, 1.0);
    let c2v_b = textureSampleLevel(t_c2v_back, s_c2v_back, c2v_uv, c2v_lod);
    let c2v_g = vec4<f32>((physical_color - c2v_spec) * (1.0 - c2v_t) + c2v_spec + c2v_b.rgb * (1.0 - c2v_a),
                          c2v_a + c2v_b.a * (1.0 - c2v_a));
    let out_color = c2v_g * diffuse_color.a +
        textureLoad(t_c2v_back, vec2<i32>(varyings.position.xy), 0) * (1.0 - diffuse_color.a);
    $$ else
    let out_color = vec4<f32>(physical_color, diffuse_color.a);
    $$ endif"""
RECT_MAX = 4
ENV_IRRADIANCE = ("return max(vec3<f32>(u_material.c2v_er.x, u_material.c2v_eg.x, u_material.c2v_eb.x) + vec3<f32>("
                  "dot(normal, u_material.c2v_er.yzw), dot(normal, u_material.c2v_eg.yzw), dot(normal, "
                  "u_material.c2v_eb.yzw)), vec3<f32>(0.0)) * u_material.env_map_intensity;")

RECT_WGSL = """
fn c2v_rect(m: mat4x4<f32>, geometry: GeometricContext, material: PhysicalMaterial,
            reflected_light: ptr<function, ReflectedLight>) {
    let rad = m[3].rgb;
    if (rad.r + rad.g + rad.b <= 0.0) { return; }
    let c = m[0].xyz;
    let ex = m[1].xyz;
    let ey = m[2].xyz;
    let p = geometry.position;
    let n = geometry.normal;
    let ln = normalize(cross(ex, ey));
    if (dot(p - c, ln) <= 0.0) { return; }
    var pts = array<vec3<f32>, 4>(c - ex - ey, c + ex - ey, c + ex + ey, c - ex + ey);
    var vff = vec3<f32>(0.0);
    for (var i = 0; i < 4; i = i + 1) {
        let a = normalize(pts[i] - p);
        let b = normalize(pts[(i + 1) % 4] - p);
        let cr = cross(a, b);
        let l = length(cr);
        if (l > 1e-7) {
            vff = vff + acos(clamp(dot(a, b), -1.0, 1.0)) * cr / l;
        }
    }
    vff = vff / 6.283185307;
    if (dot(vff, c - p) < 0.0) { vff = -vff; }
    let fl = length(vff);
    let ff = max((fl * fl + dot(vff, n)) / (fl + 1.0), 0.0);
    if (ff <= 0.0) { return; }
    (*reflected_light).direct_diffuse += rad * ff * material.diffuse_color;
    let v = geometry.view_dir;
    let r = reflect(-v, n);
    let den = dot(r, ln);
    var hit = c;
    if (abs(den) > 1e-5) {
        hit = p + r * max(dot(c - p, ln) / den, 0.0);
    }
    let lx = length(ex);
    let ly = length(ey);
    let q = c + ex / lx * clamp(dot(hit - c, ex / lx), -lx, lx) + ey / ly * clamp(dot(hit - c, ey / ly), -ly, ly);
    let dir = normalize(q - p);
    let alpha = max(material.roughness * material.roughness, 0.002);
    let a2 = clamp(alpha + sqrt(lx * ly) / (2.0 * max(length(q - p), 1e-3)), 0.0, 1.0);
    let norm = (alpha / a2) * (alpha / a2);
    (*reflected_light).direct_specular += rad * ff * 3.14159265 * norm *
        BRDF_GGX(dir, v, n, material.specular_color, material.specular_f90, material.roughness, material);
}

"""
SOFT_WGSL = """
$$ if receive_shadow
fn c2v_soft_z(d: f32, soft: vec4<f32>) -> f32 {
    if (soft.w <= 0.0) { return d; }
    return soft.z * soft.w / (soft.w - d * (soft.w - soft.z));
}

fn c2v_soft_shadow(t: texture_depth_2d_array, smp: sampler_comparison, layer: i32, coords: vec4<f32>, bias: f32,
                   soft: vec4<f32>, m: mat4x4<f32>, pos: vec3<f32>, nrm: vec3<f32>, frag: vec2<f32>) -> f32 {
    if (coords.w <= 0.0) { return 1.0; }
    let proj = coords.xyz / coords.w;
    let uv = proj.xy * vec2<f32>(0.5, -0.5) + vec2<f32>(0.5, 0.5);
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) { return 1.0; }
    let size = vec2<f32>(textureDimensions(t));
    var t1 = cross(nrm, vec3<f32>(0.0, 1.0, 0.0));
    if (dot(t1, t1) < 1e-4) { t1 = cross(nrm, vec3<f32>(1.0, 0.0, 0.0)); }
    t1 = normalize(t1);
    let t2 = cross(nrm, t1);
    let c1 = m * vec4<f32>(t1, 0.0);
    let c2 = m * vec4<f32>(t2, 0.0);
    let g1 = (c1.xyz - proj * c1.w) / coords.w;
    let g2 = (c2.xyz - proj * c2.w) / coords.w;
    let u1 = g1.xy * vec2<f32>(0.5, -0.5);
    let u2 = g2.xy * vec2<f32>(0.5, -0.5);
    let det = u1.x * u2.y - u1.y * u2.x;
    if (abs(det) < 1e-12) { return 1.0; }
    var gz = vec2<f32>(g1.z * u2.y - g2.z * u1.y, u1.x * g2.z - u2.x * g1.z) / det;
    let gl = length(gz);
    if (soft.x > 0.0 && gl > 4.0) { gz = gz * (4.0 / gl); }
    let d = proj.z - bias - (abs(gz.x) + abs(gz.y)) / size.x;
    if (soft.x <= 0.0) {
        var hard = textureSampleCompareLevel(t, smp, uv, layer, saturate(d));
        for (var i = 0; i < 9; i = i + 1) {
            if (i == 4) { continue; }
            let o = vec2<f32>(f32(i % 3 - 1), f32(i / 3 - 1)) / size;
            let dz = min(dot(gz, o), 0.0);
            hard = hard + textureSampleCompareLevel(t, smp, uv + o, layer, saturate(d + dz));
            hard = hard + textureSampleCompareLevel(t, smp, uv + 2.0 * o, layer, saturate(d + 2.0 * dz));
        }
        return hard / 17.0;
    }
    let zr = c2v_soft_z(d, soft);
    let phi = fract(52.9829189 * fract(dot(frag, vec2<f32>(0.06711056, 0.00583715)))) * 6.2831853;
    var search = soft.x * zr;
    if (soft.w > 0.0) { search = soft.x * (zr - soft.z) / (zr * soft.z); }
    search = clamp(search, 1.0 / size.x, 0.05);
    var sum = 0.0;
    var cnt = 0.0;
    for (var i = 0; i < 16; i = i + 1) {
        let r = sqrt((f32(i) + 0.5) / 16.0);
        let th = f32(i) * 2.39996323 + phi;
        let o = vec2<f32>(cos(th), sin(th)) * r * search;
        let q = clamp(vec2<i32>((uv + o) * size), vec2<i32>(0), vec2<i32>(size) - 1);
        let z = textureLoad(t, q, layer, 0);
        if (z < d + dot(gz, o)) {
            sum = sum + z;
            cnt = cnt + 1.0;
        }
    }
    if (cnt == 0.0) { return 1.0; }
    let zb = c2v_soft_z(sum / cnt, soft);
    var pen = soft.x * max(zr - zb, 0.0);
    if (soft.w > 0.0) { pen = soft.x * max(zr - zb, 0.0) / (zb * zr); }
    pen = clamp(pen, 1.0 / size.x, 0.05);
    var lit = 0.0;
    for (var i = 0; i < 32; i = i + 1) {
        let r = sqrt((f32(i) + 0.5) / 32.0);
        let th = f32(i) * 2.39996323 + phi;
        let o = vec2<f32>(cos(th), sin(th)) * r * pen;
        lit = lit + textureSampleCompareLevel(t, smp, uv + o, layer, saturate(d + dot(gz, o)));
    }
    return lit / 32.0;
}

fn c2v_cube_bias(p: vec3<f32>, nrm: vec3<f32>, size: f32) -> f32 {
    let a = abs(p);
    let z = max(max(a.x, a.y), a.z);
    let n = abs(nrm);
    let side = n.x + n.y + n.z - dot(n, step(vec3<f32>(z), a));
    return side / max(abs(dot(nrm, p)), 1e-4) / size;
}
$$ endif

"""
FACET_WGSL = """var c2v_facet = cross(dpdy(varyings.world_pos), dpdx(varyings.world_pos));
    c2v_facet = select(surface_normal, normalize(c2v_facet), dot(c2v_facet, c2v_facet) > 0.0);
    """
SOFT_CALLS = {"get_shadow(u_shadow_map_spot_light, u_shadow_sampler, i, coords, spot_light.shadow_bias)":
              "c2v_soft_shadow(u_shadow_map_spot_light, u_shadow_sampler, i, coords, spot_light.shadow_bias, "
              "spot_light.c2v_soft, spot_light.light_view_proj_matrix, geometry.position, c2v_facet, "
              "varyings.position.xy)",
              "get_shadow(u_shadow_map_dir_light, u_shadow_sampler, i, coords, dir_light.shadow_bias)":
              "c2v_soft_shadow(u_shadow_map_dir_light, u_shadow_sampler, i, coords, dir_light.shadow_bias, "
              "dir_light.c2v_soft, dir_light.light_view_proj_matrix, geometry.position, c2v_facet, "
              "varyings.position.xy)",
              "punctual_light.direction, point_light.shadow_bias)":
              "punctual_light.direction, point_light.shadow_bias + c2v_cube_bias(geometry.position - "
              "point_light.world_transform[3].xyz, c2v_facet, f32(textureDimensions(u_shadow_map_point_light).x)))"}
