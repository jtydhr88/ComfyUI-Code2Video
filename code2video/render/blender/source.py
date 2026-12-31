from __future__ import annotations

import re
from glob import escape, glob
from pathlib import Path

import bpy

from . import moving


def series(path: str) -> list[str]:
    return glob(re.sub(r"\d+(?=\.\w+$)", "[0-9]*", escape(path)))


def cache_folders() -> list[Path]:
    found = []
    for m in [m for o in bpy.data.objects for m in o.modifiers]:
        if m.type == "FLUID" and m.domain_settings:
            found.append(m.domain_settings.cache_directory)
        if m.type == "NODES":
            found += [m.bake_directory, *(b.directory for b in m.bakes if b.use_custom_path)]
    return [p for f in found if f and (p := Path(bpy.path.abspath(f))).is_dir()]


def used_files() -> list[str]:
    numbered = {bpy.path.abspath(i.filepath, library=i.library) for i in bpy.data.images if i.source == "SEQUENCE"}
    numbered |= {bpy.path.abspath(v.filepath, library=v.library) for v in bpy.data.volumes if v.is_sequence}
    out = set()
    for f in bpy.utils.blend_paths(absolute=True):
        out |= {*(series(f) if f in numbered else glob(escape(f).replace("<UDIM>", "[0-9]*")))} or {f}
    for folder in cache_folders():
        out |= {str(f) for f in sorted((f for f in folder.rglob("*") if f.is_file()), key=lambda f: f.stat().st_mtime_ns)[-1:]}
    return sorted(f for f in out if not Path(f).is_dir())


def absolute() -> None:
    bpy.ops.file.make_paths_absolute()
    for m in [m for o in bpy.data.objects for m in o.modifiers]:
        if m.type == "FLUID" and m.domain_settings:
            m.domain_settings.cache_directory = bpy.path.abspath(m.domain_settings.cache_directory)
        if m.type == "NODES":
            if m.bake_directory:
                m.bake_directory = bpy.path.abspath(m.bake_directory)
            for b in [b for b in m.bakes if b.use_custom_path]:
                b.directory = bpy.path.abspath(b.directory)


def mist():
    mat = bpy.data.materials.new("volume")
    mat.use_nodes = True
    t = mat.node_tree
    t.nodes.remove(t.nodes["Principled BSDF"])
    t.links.new(t.nodes.new("ShaderNodeVolumePrincipled").outputs[0], t.nodes["Material Output"].inputs["Volume"])
    return mat


def _volumes(src: str, sc) -> None:
    files = sorted(series(src), key=lambda f: int(re.search(r"(\d+)\.\w+$", f)[1])) if re.search(r"\d\.vdb$", src, re.I) else [src]
    bpy.ops.object.volume_import(filepath=files[0], directory=str(Path(src).parent), files=[{"name": Path(f).name} for f in files],
                                 use_sequence_detection=True, relative_path=False)
    sc.frame_start, sc.frame_end = 1, len(files)
    for v in bpy.data.volumes:
        v.materials.append(mist())


def _usd(src: str, sc) -> None:
    from pxr import Usd
    bpy.ops.wm.usd_import(filepath=src, set_frame_range=True, import_cameras=False, import_lights=False, relative_path=False)
    rate = Usd.Stage.Open(src).GetTimeCodesPerSecond()
    sc.render.fps = max(round(rate), 1)
    sc.render.fps_base = sc.render.fps / rate


def imported(src: str) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kind, sc = Path(src).suffix.lower(), bpy.context.scene
    if kind == ".abc":
        bpy.ops.wm.alembic_import(filepath=src, as_background_job=False, set_frame_range=True, relative_path=False)
        for m in [m for o in sc.objects for m in o.modifiers if m.type == "MESH_SEQUENCE_CACHE"]:
            m.use_vertex_interpolation = True
    elif kind == ".vdb":
        _volumes(src, sc)
    else:
        _usd(src, sc)
    for o in [o for o in sc.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(o)
    sc.frame_set(sc.frame_start)


def stack_actions(sc, pick: dict) -> list[str]:
    used = {o.animation_data.action for o in sc.objects if o.animation_data and o.animation_data.action}
    used |= {s.action for o in sc.objects if o.animation_data for t in o.animation_data.nla_tracks for s in t.strips}
    arms = [o for o in sc.objects if o.type == "ARMATURE"]
    out = []
    for act in bpy.data.actions:
        if act in used or not arms:
            continue
        paths = {fc.data_path for ly in act.layers for st in ly.strips for cb in st.channelbags for fc in cb.fcurves}
        bones = {p.split('"')[1] for p in paths if p.startswith('pose.bones["')}
        arm = sc.objects[pick[act.name]] if act.name in pick else \
            max(arms, key=lambda o: (len(bones & set(o.data.bones.keys())), -len(o.data.bones)))
        if act.name not in pick and not bones & set(arm.data.bones.keys()):
            continue
        ad = arm.animation_data_create()
        tr = ad.nla_tracks.new()
        tr.name = act.name
        tr.strips.new(act.name, int(act.frame_range[0]), act)
        out.append(f"{act.name} -> {arm.name}")
    return out


def own_copies(sc) -> None:
    for o in [o for o in sc.objects if o.instance_type == "COLLECTION" and o.visible_get()]:
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.ops.object.duplicates_make_real(use_base_parent=True, use_hierarchy=True)
    for x in list(bpy.data.user_map()):
        if x.library:
            x.make_local()


def opened(src: str) -> tuple:
    if own := Path(src).suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=src, load_ui=False)
    else:
        imported(src)
    files, told, sc = used_files(), moving.scripts(), bpy.context.scene
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    own_copies(sc)
    stack_actions(sc, {})
    told += moving.quiet(sc)
    bpy.context.view_layer.update()
    for o in sc.objects:
        o["c2v_world"] = [x for row in o.matrix_world for x in row]
        if o.type == "ARMATURE":
            o.hide_render = False
    return sc, files if own else sorted({src, *files}), told
