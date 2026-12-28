from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

from . import gltf_file
from .apply import LEVEL, UPRIGHT, place
from .build import mesh
from .living import Follower, Living, Source
from .looks import Look
from .nodes import decode, node

UP, DOWN = np.array(UPRIGHT), np.array(LEVEL)
WORLD, TITLE = "c2v_world", "c2v_title"


def y_up(m) -> np.ndarray:
    return DOWN @ np.array(m) @ UP


def numbered(name: str) -> int | None:
    kind, _, n = name.partition(".")[0].partition("c2v_")
    return int(n) if not kind and n else None


def imported(path: str, doc: dict, chunks: bytes | None) -> list:
    file = gltf_file.write(gltf_file.neutral(doc, Path(path).parent), chunks, Path(bpy.app.tempdir, "model"))
    objects, folders = set(bpy.data.objects), set(bpy.data.collections)
    bpy.ops.import_scene.gltf(filepath=str(file), bone_heuristic="TEMPERANCE", import_scene_extras=False)
    file.unlink()
    bpy.context.view_layer.update()
    made = [o for o in bpy.data.objects if o not in objects]
    for ob in made:
        ob[WORLD] = [x for row in ob.matrix_world for x in row]
        for c in ob.users_collection:
            c.objects.unlink(ob)
    for c in set(bpy.data.collections) - folders:
        bpy.data.collections.remove(c)
    return made


def appended(path: str) -> tuple[dict, dict]:
    with bpy.data.libraries.load(path) as (there, here):
        objects, mats = list(there.objects), list(there.materials)
        here.objects, here.materials = there.objects, there.materials
    for n, o in zip(objects, here.objects):
        o[TITLE] = n
    return {o: n for n, o in zip(objects, here.objects) if WORLD in o}, dict(zip(here.materials, mats))


def still(ob) -> None:
    for x in (ob, ob.data, getattr(ob.data, "shape_keys", None)):
        if x:
            x.animation_data_clear()
    ob.constraints.clear()
    for b in ob.pose.bones if ob.pose else ():
        while b.constraints:
            b.constraints.remove(b.constraints[0])


def operands(ob) -> list:
    found = [getattr(m, p.identifier) for m in ob.modifiers for p in m.bl_rna.properties if p.type == "POINTER"]
    return [x for v in found for x in (v.all_objects if isinstance(v, bpy.types.Collection) else [v]) if isinstance(x, bpy.types.Object)]


class Rig:
    def __init__(self, ob, place, rows: dict, rest: np.ndarray, posed: bool):
        self.ob, self.place, self.bones = ob, place, []
        ob.data.pose_position = "POSE"
        world = np.reshape(ob[WORLD], (4, 4))
        for b in sorted(ob.data.bones, key=lambda b: len(b.parent_recursive)):
            b.use_inherit_rotation, b.use_local_location, b.inherit_scale = True, True, "FULL"
            own, pose = np.array(b.matrix_local), ob.pose.bones[b.name]
            step = np.linalg.inv(np.array(b.parent.matrix_local)) @ own if b.parent else own
            row, start = rows[b.name], np.array(pose.matrix) if posed else own
            offset = None if row is None else np.linalg.pinv(rest[row]) @ y_up(world @ start)
            self.bones.append((b.name, b.parent and b.parent.name, step, row, offset))
            pose.rotation_mode = "QUATERNION"

    def apply(self, nodes: np.ndarray) -> None:
        row, offset = self.place
        inside, pose = np.linalg.pinv(offset if row is None else nodes[row] @ offset), {}
        for name, parent, step, row, offset in self.bones:
            start = pose[parent] @ step if parent else step
            pose[name] = start if row is None else UP @ inside @ nodes[row] @ offset @ DOWN
            self.ob.pose.bones[name].matrix_basis = Matrix(np.linalg.pinv(start) @ pose[name])


class File:
    def __init__(self, o: dict):
        before = set(bpy.data.objects)
        self.doc, chunks = gltf_file.read(o["path"])
        self.order, self.rest, self.blend = o["order"], decode(o["rest"]), bool(o.get("blend"))
        self.split, self.looks, self.keys, self.rigs = o.get("parts"), {}, [], []
        self.mats = self.doc.get("materials") or []
        self.rows: dict[str, list[int]] = {}
        for k, i in enumerate(self.order):
            self.rows.setdefault(self.doc["nodes"][i].get("name") if self.blend else f"c2v_{i}", []).append(k)
        if self.blend:
            self.names, mats = appended(o["blend"])
            at = {m.get("name"): i for i, m in enumerate(self.mats)}
            self.given, self.index = mats, {m: at.get(n) for m, n in mats.items()}
        else:
            self.names, self.index = {ob: ob.name.split(".")[0] for ob in imported(o["path"], self.doc, chunks)}, {}
        self.world = {ob: y_up(np.reshape(ob[WORLD], (4, 4))) for ob in self.names}
        self.own = {ob: self.row(n, self.world[ob]) for ob, n in self.names.items()}
        self.bones = {ob: {b.name: self.row(b.name, self.world[ob] @ y_up(b.matrix_local)) for b in ob.data.bones}
                      for ob in self.names if ob.type == "ARMATURE"}
        self.users = {x: ob for ob in self.names if self.own[ob] is not None for x in operands(ob)}
        self.places = {ob: self.offset(ob) for ob in self.names}
        self.objects = [(ob, *self.places[ob], self.hidden(ob)) for ob in self.names]
        self.brought = [(ob, ob.get(TITLE) or self.title(ob.name)) for ob in bpy.data.objects if ob not in before]
        self.source, self.followers, self.dressed = Source(o["blend"], o["time"]) if self.blend and o.get("time") else None, [], {}
        self.living = [(ob, n) for ob, n in self.names.items() if self.source and n in self.source.moving]
        for ob in self.names:
            self.rigs += [Rig(ob, self.places[ob], self.bones[ob], self.rest, not self.blend)] if ob in self.bones else []
            still(ob)
            self.dress(ob)
            if getattr(ob.data, "shape_keys", None) and self.own[ob] is not None and (ob, self.names[ob]) not in self.living:
                self.morph(ob)

    def title(self, name: str) -> str | None:
        i = numbered(name)
        return None if i is None or i >= len(self.doc["nodes"]) else self.doc["nodes"][i].get("name")

    def row(self, name: str, world: np.ndarray) -> int | None:
        rows = self.rows.get(name)
        return rows and min(rows, key=lambda k: np.linalg.norm(self.rest[k][:3, 3] - world[:3, 3]))

    def carrier(self, ob) -> int | None:
        while ob in self.names:
            if self.own[ob] is not None:
                return self.own[ob]
            if ob.parent_type == "BONE" and self.bones[ob.parent].get(ob.parent_bone) is not None:
                return self.bones[ob.parent][ob.parent_bone]
            ob = ob.parent
        return None

    def offset(self, ob) -> tuple[int | None, np.ndarray]:
        rig = next((m.object for m in ob.modifiers if m.type == "ARMATURE" and m.object in self.names), None)
        if rig is None and self.own[ob] is not None:
            return self.own[ob], np.eye(4)
        user = self.users.get(ob) if self.own[ob] is None else None
        row = self.offset(user)[0] if user else self.carrier(rig or ob)
        return row, self.world[ob] if row is None else np.linalg.pinv(self.rest[row]) @ self.world[ob]

    def hidden(self, ob) -> bool:
        return self.own[ob] is None and (self.blend or numbered(self.names[ob]) is not None)

    def dress(self, ob) -> None:
        if not hasattr(ob.data, "materials"):
            return
        if not ob.material_slots:
            ob.data.materials.append(None)
        row = self.own[ob] if self.own[ob] is not None else self.carrier(ob)
        for slot in ob.material_slots:
            worn = self.worn(slot.material, row)
            slot.link, slot.material = "OBJECT", worn

    def worn(self, plain, row: int | None):
        mat = plain or bpy.data.materials.new("c2v")
        i = self.index.get(mat) if self.blend else numbered(mat.name)
        i = None if i is None or i >= len(self.mats) else i
        if self.split:
            mat = mat.copy()
        if mat not in self.looks:
            m = gltf_file.BARE if i is None else self.mats[i]
            look = Look(mat) if self.blend else Look(mat, gltf_file.factors(m), not m.get("doubleSided"))
            self.looks[mat] = look, (None if row is None else self.order[row], i)
            if self.source and self.given.get(plain) in self.source.alive:
                self.followers.append(Follower(look, self.source.mats[self.given[plain]]))
        return mat

    def wear(self, name: str | None, row: int | None):
        if (name, row) not in self.dressed:
            self.dressed[name, row] = self.worn(next((m for m, n in self.given.items() if n == name), None), row)
        return self.dressed[name, row]

    def morph(self, ob) -> None:
        if ob.data.users > 1:
            ob.data = ob.data.copy()
        i = self.order[self.own[ob]]
        m = self.doc["meshes"][self.doc["nodes"][i]["mesh"]]
        names = (m.get("extras") or {}).get("targetNames") if self.blend else [f"c2v_{k}" for k in range(gltf_file.targets(m))]
        for k in ob.data.shape_keys.key_blocks:
            k.slider_min, k.slider_max = -10, 10
        self.keys.append((ob, str(i), names))


class Loose:
    def __init__(self, o: dict):
        g = {k: decode(v) for k, v in o["geo"].items()}
        mat = bpy.data.materials.new("c2v")
        mat.use_nodes = True
        main, me = mat.node_tree.nodes["Principled BSDF"].inputs, mesh(g, False)
        main["Base Color"].default_value, main["Roughness"].default_value = [*o["color"], 1], o["rough"]
        if "col" in g:
            me.color_attributes.new("c2v", "FLOAT_COLOR", "POINT").data.foreach_set("color", g["col"].ravel())
            colour = node(mat.node_tree, "ShaderNodeAttribute", attribute_name="c2v").outputs["Color"]
            mat.node_tree.links.new(colour, main["Base Color"])
        me.materials.append(mat)
        self.looks, self.keys, self.rigs = {mat: (Look(mat), None)}, [], []
        self.source, self.followers, self.living = None, [], []
        self.objects = [(bpy.data.objects.new("c2v", me), None, np.eye(4), False)]
        self.brought, self.blend = [(ob, None) for ob, *_ in self.objects], False


class Model:
    def __init__(self, o: dict, root, link):
        made = Loose(o) if "geo" in o else File(o)
        self.rigs, self.looks, self.keys, self.source, self.followers = made.rigs, made.looks, made.keys, made.source, made.followers
        self.brought, self.split = made.brought, [] if made.blend else [ob for ob, _ in made.brought]
        still = {ob for ob, _ in made.living}
        self.objects = [(ob, row, offset, hidden or ob in still) for ob, row, offset, hidden in made.objects]
        self.inner, self.prims = np.reshape(o["inner"], (4, 4)), o.get("prims") or {}
        for ob, *_ in self.objects:
            ob.parent, ob.parent_type, ob.rotation_mode = root, "OBJECT", "QUATERNION"
            link(ob)
        self.living = [Living(self.source, n, made.places[ob], lambda name, row=made.places[ob][0]: made.wear(name, row), link)
                       for ob, n in made.living]

    def shown(self) -> list:
        return [x[0] for x in self.objects] + [ob for x in self.living for ob, _ in x.shown]

    def born(self) -> list:
        return [(ob, x.titles.get(ob, x.name)) for x in self.living for ob, _ in x.shown]

    def outlines(self) -> dict:
        return {x.parts["mesh"]: x.was for x in self.living if "mesh" in x.parts}

    def marks(self) -> tuple:
        return self.source and self.source.now, [x.was for x in self.living]

    def flows(self) -> bool:
        return any(x.flows for x in self.living)

    def blurred(self, marks: tuple) -> list:
        then, was = marks
        return [k for x, a in zip(self.living, was) for k in x.blurred(a, (self.source.now - then) / self.source.rate)]

    def apply(self, st: dict) -> None:
        gone = st.get("gone") or ()
        for ob, row, _, hidden in self.objects:
            ob.hide_render = hidden or not st["vis"] or row in gone
        if not st["vis"]:
            for x in self.living:
                x.hide()
            return
        base = np.reshape(st["m"], (4, 4)) @ self.inner
        nodes = decode(st["nodes"]) if "nodes" in st else None
        for ob, row, offset, _ in self.objects:
            ob.visible_shadow = st["cast"]
            place(ob, base @ offset if row is None else base @ nodes[row] @ offset)
        if self.source:
            graph = self.source.seek(st["time"])
            for x in self.living:
                x.seek(st["time"])
                x.apply(base, nodes, x.place[0] not in gone, st["cast"])
            for f in self.followers:
                f.apply(graph, self.source.now)
        for rig in self.rigs:
            rig.apply(nodes)
        for ob, i, names in self.keys:
            for name, w in zip(names, (st.get("weights") or {}).get(i) or ()):
                ob.data.shape_keys.key_blocks[name].value = w
        parts = {}
        for key, v in ((st.get("parts") or {}).get("mat") or {}).items():
            i, j = key.split(":")
            parts[int(i), self.prims[i][int(j)]] = v
        for look, key in self.looks.values():
            look.apply(st, parts.get(key) or {})
