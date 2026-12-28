from __future__ import annotations

import math

import bpy
import numpy as np
from mathutils import Matrix

from .build import mesh
from .nodes import decode
from .optics import growth

UPRIGHT = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
LEVEL = UPRIGHT.inverted()
LENS, SENSOR = 50.0, 24.0


def matrix(m: list) -> Matrix:
    return Matrix(np.reshape(m, (4, 4)).tolist())


def place(ob, m: list) -> None:
    world = UPRIGHT @ matrix(m) @ LEVEL
    ob.matrix_basis = world
    ob.matrix_parent_inverse = world @ ob.matrix_basis.inverted_safe()


def extent(ob) -> np.ndarray:
    box = np.array(ob.bound_box)
    return np.ptp(box, 0)


def measure(ob, m: list) -> tuple[np.ndarray, float]:
    return extent(ob), float(np.cbrt(abs(np.linalg.det(np.reshape(m, (4, 4))[:3, :3]))))


def light_path(ob, st: dict, own: tuple = (True, False, False)) -> None:
    ob.visible_camera = own[0] and st["seen"]
    ob.cycles.is_caustics_caster, ob.cycles.is_caustics_receiver = own[1] or st["throws"], own[2] or st["catches"]


def apply(it: dict, st: dict) -> None:
    ob, surface = it["object"], it["surface"]
    place(ob, st["m"])
    ob.visible_shadow = st["cast"]
    light_path(ob, st)
    surface.apply(st)
    data = (st.get("geo") or {}).get("data")
    if data:
        old = ob.data
        ob.data = mesh({k: decode(v) for k, v in data.items()}, it["flat"], it["raised"])
        ob.data.materials.append(surface.mat)
        bpy.data.meshes.remove(old)
    surface.finish.sized(*measure(ob, st["m"]))
    if it["video"] and st["vf"] != it["frame"]:
        surface.show(it["video"]["path"].format(i=st["vf"]))
        it["frame"] = st["vf"]


def camera(ob, c: dict, w: int, h: int) -> None:
    d = ob.data
    ob.matrix_world = UPRIGHT @ matrix(c["matrix"])
    d.clip_start, d.clip_end, d.sensor_fit = c["near"], c["far"], "VERTICAL"
    half = math.tan(c["fov"] / 2) if c["circle"] is None else c["fov"] / 2
    d.lens, d.sensor_height = LENS, SENSOR
    if c["circle"] is not None:
        d.type, d.panorama_type, d.sensor_width = "PANO", "FISHEYE_LENS_POLYNOMIAL", SENSOR * w / h
        for i, k in enumerate((0, -c["fov"] / SENSOR, 0, 0, 0)):
            setattr(d, f"fisheye_polynomial_k{i}", k)
        d.fisheye_fov = 2 * min(c["circle"] * 1.02, math.pi)
    elif c["ortho"]:
        d.type, d.ortho_scale = "ORTHO", 2 * c["ortho"]
    else:
        d.type, d.lens = "PERSP", max(LENS, 0.5 / half)
        d.sensor_height = 2 * d.lens * half
    dof = c["dof"]
    d.dof.use_dof = bool(dof and min(dof["aperture"], dof["maxblur"]) > 0)
    if d.dof.use_dof:
        s = d.dof.focus_distance = dof["focus"]
        opening = 0.8 * growth(dof, c["ortho"]) * c["aspect"] * s * (c["ortho"] or s * half)
        d.dof.aperture_fstop = (1 if c["ortho"] else d.lens / 1000) / (2 * opening)


def movers(objects: list) -> dict:
    out = {}
    for ob in objects:
        out[ob.session_uid, None] = ob, ob.matrix_parent_inverse @ ob.matrix_basis
        for b in ob.pose.bones if ob.pose else ():
            out[ob.session_uid, b.name] = b, b.matrix_basis.copy()
        for k in ob.data.shape_keys.key_blocks if getattr(ob.data, "shape_keys", None) else ():
            out[ob.session_uid, k.name, "key"] = k, k.value
    return out


def still(datas: list) -> None:
    actions = [x.animation_data.action for x in datas]
    for x in datas:
        x.animation_data_clear()
    bpy.data.batch_remove(actions)


def moved(before: dict, after: dict) -> list:
    keyed = []
    for key, (x, end) in after.items():
        start = before[key][1] if key in before else end
        if start == end:
            continue
        keyed.append(x.id_data)
        if isinstance(end, float):
            for at, x.value in enumerate((start, end), 1):
                x.keyframe_insert("value", frame=at)
            continue
        shut = x.matrix_basis.copy()
        turn = shut.to_quaternion()
        for at, x.matrix_basis in enumerate((shut @ end.inverted_safe() @ start, shut), 1):
            q = x.rotation_quaternion.copy()
            q.make_compatible(turn)
            x.rotation_quaternion = q
            for path in ("location", "rotation_quaternion", "scale"):
                x.keyframe_insert(path, frame=at)
    keyed = list(dict.fromkeys(keyed))
    for x in keyed:
        for curve in x.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
    return keyed
