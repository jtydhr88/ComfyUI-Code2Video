import argparse
import fnmatch
import json
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import mathutils

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code2video" / "render"))
from blender.export import write_glb  # noqa: E402
from blender.source import stack_actions  # noqa: E402

IMPORT = {".fbx": lambda f: bpy.ops.import_scene.fbx(filepath=f), ".obj": lambda f: bpy.ops.wm.obj_import(filepath=f),
          ".stl": lambda f: bpy.ops.wm.stl_import(filepath=f), ".ply": lambda f: bpy.ops.wm.ply_import(filepath=f),
          ".glb": lambda f: bpy.ops.import_scene.gltf(filepath=f), ".gltf": lambda f: bpy.ops.import_scene.gltf(filepath=f),
          ".usd": lambda f: bpy.ops.wm.usd_import(filepath=f), ".usdc": lambda f: bpy.ops.wm.usd_import(filepath=f),
          ".usdz": lambda f: bpy.ops.wm.usd_import(filepath=f)}


def args():
    p = argparse.ArgumentParser(prog="blender -b -P tools/blender_to_glb.py --",
                                description="A 3D file (blend, fbx, obj, stl, ply, glb, usd) to a GLB for 3D Model.")
    p.add_argument("src")
    p.add_argument("out")
    p.add_argument("--drop", action="append", default=[], help="objects or collections to leave out (* wildcards)")
    p.add_argument("--rename", action="append", default=[], help="OLD=NEW object name")
    p.add_argument("--split", action="append", default=[],
                   help="a mesh object to split into its loose parts NAME_01, NAME_02... (largest first), each with "
                        "its origin at its own centre")
    p.add_argument("--origin", action="append", default=[], help="NAME=x,y,z: move an object's origin (its pivot) "
                                                                 "to this world point without moving the mesh")
    p.add_argument("--rotate", help="x,y,z degrees: turn the whole model (Blender axes, Z up), e.g. a figure lying "
                                    "in a print layout")
    p.add_argument("--material", help="BASE,MR[,NORMAL]: one metal / roughness material from these textures on every "
                                      "mesh (MR: green roughness, blue metalness, as tools/specgloss_to_pbr.py writes)")
    p.add_argument("--weld", type=float, default=0.0, help="merge vertices closer than this (model units) and shade "
                                                            "smooth: STL and other unwelded meshes")
    p.add_argument("--decimate", type=int, default=0, help="meshes above this many triangles are reduced to it")
    p.add_argument("--ao", type=float, default=0.0, help="bake ambient occlusion within this distance (model units) "
                                                          "into vertex colours")
    p.add_argument("--ao-samples", type=int, default=64)
    p.add_argument("--max-texture", type=int, default=0, help="scale textures down to this many pixels at most")
    p.add_argument("--image-format", default="AUTO", choices=("AUTO", "JPEG", "WEBP", "NONE"))
    p.add_argument("--action", action="append", default=[],
                   help="ACTION=ARMATURE: the rig an action that no object uses belongs to (otherwise the armature "
                        "with the most of its bones)")
    p.add_argument("--no-animations", action="store_true")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])


def load(src: str) -> None:
    if src.lower().endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=src, load_ui=False)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = Path(src).suffix.lower()
    if ext not in IMPORT:
        raise SystemExit(f"blender_to_glb: {ext} files are not read; use one of {', '.join(sorted(IMPORT))} or .blend")
    IMPORT[ext](src)


def tris(me) -> int:
    return sum(len(p.vertices) - 2 for p in me.polygons)


def apply(o, md) -> None:
    with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
        bpy.ops.object.modifier_apply(modifier=md.name)


def split(sc, name: str) -> list:
    o = sc.objects[name]
    for ch in list(o.children):
        mw = ch.matrix_world.copy()
        ch.parent = o.parent
        ch.matrix_world = mw
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.separate(type="LOOSE")
    bpy.ops.object.mode_set(mode="OBJECT")
    parts = sorted([p for p in sc.objects if p.select_get()], key=lambda p: -len(p.data.vertices))
    for i, p in enumerate(parts):
        bpy.ops.object.select_all(action="DESELECT")
        p.select_set(True)
        bpy.context.view_layer.objects.active = p
        bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
        p.name = p.data.name = f"{name}_{i + 1:02d}"
    return [p.name for p in parts]


def set_origin(o, world) -> None:
    d = o.matrix_world.inverted() @ mathutils.Vector(world)
    if o.type == "MESH":
        o.data.transform(mathutils.Matrix.Translation(-d))
    for ch in o.children:
        ch.matrix_parent_inverse = mathutils.Matrix.Translation(-d) @ ch.matrix_parent_inverse
    o.matrix_world = o.matrix_world @ mathutils.Matrix.Translation(d)


def material(files: list[str], name: str):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]

    def img(p, data):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(str(Path(p).resolve()))
        if data:
            n.image.colorspace_settings.name = "Non-Color"
        return n
    nt.links.new(img(files[0], False).outputs["Color"], bsdf.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(img(files[1], True).outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    if len(files) > 2:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(img(files[2], True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def bake_ao(meshes, distance: float, samples: int) -> str:
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    dev = "CPU"
    for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == kind
            dev = kind
            break
    sc.cycles.device = "CPU" if dev == "CPU" else "GPU"
    sc.cycles.samples = samples
    if sc.world is None:
        sc.world = bpy.data.worlds.new("World")
    sc.world.light_settings.distance = distance
    for o in meshes:
        a = o.data.color_attributes.get("AO") or o.data.color_attributes.new("AO", "FLOAT_COLOR", "POINT")
        o.data.color_attributes.active_color = a
        o.data.attributes.active_color = a
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.bake(type="AO", target="VERTEX_COLORS", use_selected_to_active=False)
    return dev


def main() -> None:
    a = args()
    t0 = time.time()
    load(str(Path(a.src).resolve()))
    sc = bpy.context.scene
    log = {"src": Path(a.src).name, "warnings": []}
    for c in list(bpy.data.collections):
        if any(fnmatch.fnmatchcase(c.name, p) for p in a.drop):
            for o in list(c.all_objects):
                bpy.data.objects.remove(o, do_unlink=True)
    for o in list(sc.objects):
        if any(fnmatch.fnmatchcase(o.name, p) for p in a.drop):
            bpy.data.objects.remove(o, do_unlink=True)
    for o in list(bpy.data.objects):
        if o.name not in sc.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    for r in a.rename:
        old, new = r.split("=", 1)
        o = sc.objects.get(old)
        if o is None:
            raise SystemExit(f"blender_to_glb: --rename: no object {old!r}")
        o.name = new
        if o.data is not None and o.data.users == 1:
            o.data.name = new
    log["split"] = {n: split(sc, n) for n in a.split}
    for r in a.origin:
        name, xyz = r.split("=", 1)
        set_origin(sc.objects[name], [float(v) for v in xyz.split(",")])
    if a.rotate:
        r = mathutils.Euler([math.radians(float(v)) for v in a.rotate.split(",")]).to_matrix().to_4x4()
        for o in sc.objects:
            if o.parent is None:
                o.matrix_world = r @ o.matrix_world
    meshes = [o for o in sc.objects if o.type == "MESH"]
    if a.material:
        m = material(a.material.split(","), Path(a.out).stem)
        for o in meshes:
            o.data.materials.clear()
            o.data.materials.append(m)
    if a.weld > 0:
        for o in meshes:
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=a.weld)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(o.data)
            bm.free()
            o.data.shade_smooth()
    if a.decimate:
        for o in meshes:
            n = tris(o.data)
            if n <= a.decimate:
                continue
            if o.data.shape_keys:
                log["warnings"].append(f"{o.name}: has shape keys, not decimated")
                continue
            md = o.modifiers.new("decimate", "DECIMATE")
            md.ratio = a.decimate / n
            md.use_collapse_triangulate = True
            o.modifiers.move(len(o.modifiers) - 1, 0)
            apply(o, md)
    if a.max_texture:
        for im in bpy.data.images:
            if max(im.size) > a.max_texture:
                k = a.max_texture / max(im.size)
                im.scale(max(1, round(im.size[0] * k)), max(1, round(im.size[1] * k)))
    if not a.no_animations:
        log["stacked"] = stack_actions(sc, dict(x.split("=", 1) for x in a.action))
    if a.ao > 0 and meshes:
        log["ao_device"] = bake_ao(meshes, a.ao, a.ao_samples)
    bpy.context.view_layer.update()

    def depth(o):
        return 0 if o.parent is None else 1 + depth(o.parent)
    log["parts"] = [{"name": o.name, "parent": o.parent.name if o.parent else "", "type": o.type,
                     "tris": tris(o.data) if o.type == "MESH" else 0,
                     "origin": [round(v, 6) for v in o.matrix_world.translation]}
                    for o in sorted(sc.objects, key=lambda o: (depth(o), o.name))]
    log["tris"] = sum(p["tris"] for p in log["parts"])
    log["armatures"] = {o.name: len(o.data.bones) for o in sc.objects if o.type == "ARMATURE"}
    log["actions"] = [[act.name, list(act.frame_range)] for act in bpy.data.actions] if not a.no_animations else []
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    write_glb(str(out), export_image_format=a.image_format, export_vertex_color="ACTIVE" if a.ao > 0 else "MATERIAL",
              export_animations=not a.no_animations)
    log["mb"] = round(out.stat().st_size / 1e6, 2)
    log["seconds"] = round(time.time() - t0, 1)
    print("BLENDER_TO_GLB " + json.dumps(log, ensure_ascii=False))


main()
