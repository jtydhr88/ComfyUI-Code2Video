import hashlib
import re
from glob import escape, glob
from pathlib import Path

import bpy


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


def write_glb(path: str, **more) -> None:
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_yup=True, export_apply=True, export_cameras=False,
                              export_lights=False, use_visible=False, export_animation_mode="ACTIONS", export_skins=True,
                              export_morph=True, export_force_sampling=True, **more)


def own_copies(sc) -> None:
    for o in [o for o in sc.objects if o.instance_type == "COLLECTION" and o.visible_get()]:
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.ops.object.duplicates_make_real(use_base_parent=True, use_hierarchy=True)
    for x in list(bpy.data.user_map()):
        if x.library:
            x.make_local()


def loosen(sc) -> None:
    for o in [o for o in sc.objects if o.type == "ARMATURE" and o.visible_get()]:
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.mode_set(mode="EDIT")
        for b in o.data.edit_bones:
            b.use_connect = False
        bpy.ops.object.mode_set(mode="OBJECT")


def used_files() -> list[str]:
    series = {bpy.path.abspath(i.filepath, library=i.library) for i in bpy.data.images if i.source == "SEQUENCE"}
    out = set()
    for f in bpy.utils.blend_paths(absolute=True):
        each = re.sub(r"\d+(?=\.\w+$)", "[0-9]*", escape(f)) if f in series else escape(f).replace("<UDIM>", "[0-9]*")
        out |= {*glob(each)} or {f}
    return sorted(out)


def convert(src: str, glb: str, blend: str) -> list[str]:
    bpy.ops.wm.open_mainfile(filepath=src, load_ui=False)
    files = used_files()
    sc = bpy.context.scene
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    own_copies(sc)
    stack_actions(sc, {})
    bpy.context.view_layer.update()
    for o in sc.objects:
        o["c2v_world"] = [x for row in o.matrix_world for x in row]
        if o.type == "ARMATURE":
            o.hide_render = False
    write_glb(glb, use_renderable=True, use_active_scene=True)
    loosen(sc)
    bpy.ops.file.make_paths_absolute()
    sc["c2v_files"] = " ".join(hashlib.sha256(Path(f).read_bytes()).hexdigest() if Path(f).is_file() else "-" for f in files)
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True, compress=True)
    return files
