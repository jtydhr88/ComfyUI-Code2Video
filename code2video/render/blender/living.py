from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

from .apply import LEVEL, UPRIGHT, light_path, matrix
from .finish import REST
from .moving import curves, domain, gas, sequences

SEEN_BY = ("visible_camera", "visible_diffuse", "visible_glossy", "visible_transmission", "visible_volume_scatter", "is_holdout",
           "is_shadow_catcher", "pass_index", "color")
AS_MESH = ("MESH", "CURVE", "SURFACE", "FONT", "META")


def spots(me) -> np.ndarray:
    out = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", out)
    return out


def corners(me) -> np.ndarray:
    out = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", out)
    return out


def _picture_at(user, frame: int) -> int:
    n = frame - user.frame_start + 1
    if user.use_cyclic and user.frame_duration:
        n = n % user.frame_duration or user.frame_duration
    return min(max(n, 0), user.frame_duration) + user.frame_offset


def _twins(own, theirs, seen: set):
    if own and theirs and own not in seen:
        seen.add(own)
        yield own, theirs
        for n in theirs.nodes:
            if getattr(n, "node_tree", None) and n.name in own.nodes:
                yield from _twins(own.nodes[n.name].node_tree, n.node_tree, seen)


class Follower:
    def __init__(self, look, theirs):
        self.look, self.pairs = look, []
        for own, tree in _twins(look.tree, theirs.node_tree, set()):
            own.animation_data_clear()
            paths = {c.data_path for c in curves(tree.animation_data) if "." in c.data_path}
            if paths or sequences(tree):
                self.pairs.append((own, tree, sorted(paths), [n.name for n in sequences(tree)]))

    def apply(self, graph, frame: float) -> None:
        for own, tree, paths, films in self.pairs:
            now = tree.evaluated_get(graph)
            for path in paths:
                where, _, name = path.rpartition(".")
                holder = own.path_resolve(where)
                setattr(holder, name, now.path_resolve(path))
                self.look.rebase(holder)
            for name in films:
                n = _picture_at(tree.nodes[name].image_user, int(frame))
                user = own.nodes[name].image_user
                if (user.frame_offset, user.frame_duration) != (n - 1, 1):
                    user.frame_start, user.frame_duration, user.frame_offset, user.use_cyclic = 1, 1, n - 1, False


class Source:
    def __init__(self, path: str, time: dict):
        with bpy.data.libraries.load(path) as (there, here):
            objects, mats = list(there.objects), list(there.materials)
            here.scenes, here.objects, here.materials = [time["scene"]], there.objects, there.materials
        self.scene, self.start, self.rate, self.now = here.scenes[0], time["start"], time["fps"], None
        self.moving, self.alive = set(time["names"]), set(time["alive"])
        self.objects, self.mats = dict(zip(objects, here.objects)), dict(zip(mats, here.materials))
        self.names, self.titles = ({x: n for n, x in given.items()} for given in (self.mats, self.objects))
        for m in [m for o in here.objects for m in o.modifiers]:
            m.show_viewport = m.show_render
            if m.type in ("SUBSURF", "MULTIRES"):
                m.levels = m.render_levels

    def seek(self, at: float):
        frame = self.start + at
        if frame != self.now:
            self.scene.frame_set(int(frame), subframe=frame - int(frame))
            self.now = frame
        return self.scene.view_layers[0].depsgraph


class Living:
    def __init__(self, source: Source, name: str, place: tuple, wear, link):
        self.source, self.ob, self.place, self.wear, self.link = source, source.objects[name], place, wear, link
        self.name, self.parts, self.titles = name, {}, {}
        self.shown: list = []
        self.was, self.faces, self.flows, self.rest = None, None, False, None
        self.gas = gas(self.ob)
        if self.ob.type in AS_MESH and not self.gas:
            me = self.mesh(source.seek(0.0))
            self.rest = spots(me)
            bpy.data.meshes.remove(me)

    def mesh(self, graph):
        return bpy.data.meshes.new_from_object(self.ob.evaluated_get(graph), preserve_all_data_layers=True, depsgraph=graph)

    def body(self, key, data):
        ob = self.parts.get(key)
        if ob is None:
            ob = self.parts[key] = bpy.data.objects.new("c2v", data)
            self.dress(ob)
        elif ob.data != data:
            old, ob.data = ob.data, data
            if not old.users:
                getattr(bpy.data, {"VOLUME": "volumes", "CURVES": "hair_curves", "POINTCLOUD": "pointclouds"}.get(ob.type, "meshes")).remove(old)
        if ob.type == "MESH" and REST not in data.attributes:
            at = spots(data)
            data.attributes.new(REST, "FLOAT_VECTOR", "POINT").data.foreach_set("vector", self.rest if self.rest is not None and len(self.rest) == len(at) else at)
        for i, m in enumerate(data.materials):
            if m is None or m.original in self.source.names:
                data.materials[i] = self.wear(m and self.source.names[m.original], ob, self.box(data))
        if not len(data.materials):
            data.materials.append(self.wear(None, ob, self.box(data)))
        return ob

    def box(self, data) -> np.ndarray:
        at = self.rest if self.rest is not None and len(self.rest) else spots(data) if isinstance(data, bpy.types.Mesh) else ()
        return np.ptp(np.reshape(at, (-1, 3)), 0) if len(at) else np.ones(3)

    def dress(self, ob) -> None:
        for k in SEEN_BY:
            setattr(ob, k, getattr(self.ob, k))
        ob.cycles.is_caustics_caster, ob.cycles.is_caustics_receiver = self.ob.cycles.is_caustics_caster, self.ob.cycles.is_caustics_receiver
        ob.rotation_mode = "QUATERNION"
        self.link(ob)

    def seek(self, at: float) -> None:
        graph = self.source.seek(at)
        e, self.shown, self.flows = self.ob.evaluated_get(graph), [], False
        if self.gas:
            self.smoke(e, int(self.source.now))
        else:
            self.solid(e, graph)
            self.other(e)
            self.repeated(e, graph)

    def solid(self, e, graph) -> None:
        if e.type not in AS_MESH:
            return
        me = self.mesh(graph)
        if not len(me.vertices):
            bpy.data.meshes.remove(me)
            self.was = None
            return
        ob, now = self.body("mesh", me), spots(me)
        self.flows = "velocity" in me.attributes and len(now) != len(self.rest)
        if len(now) == len(self.rest):
            me.vertices.foreach_set("co", self.rest)
            ob.shape_key_add(name="c2v").data.foreach_set("co", now)
            me.update()
        self.was, self.faces = now, corners(me)
        self.shown.append((ob, Matrix()))

    def other(self, e) -> None:
        got = e.evaluated_geometry()
        for key in ("curves", "pointcloud"):
            data = getattr(got, key)
            if data and e.type not in ("CURVE", "SURFACE", "FONT"):
                self.shown.append((self.body(key, data.copy()), Matrix()))
        if got.volume and (e.type == "VOLUME" and not e.modifiers and self.filed(e) or e.modifiers):
            data = self.kept if e.type == "VOLUME" and not e.modifiers else got.volume.copy()
            self.shown.append((self.body("volume", data), Matrix()))

    def filed(self, e) -> bool:
        grids = e.data.grids
        if not grids.load() or not grids.frame_filepath or not len(grids):
            return False
        return self.cloud(grids.frame_filepath, self.ob.data)

    def cloud(self, path: str, like=None) -> bool:
        if "volume" in self.parts:
            self.kept = self.parts["volume"].data
        else:
            self.kept = like.copy() if like else bpy.data.volumes.new("c2v")
            self.kept.is_sequence = False
        if self.kept.filepath != path:
            self.kept.filepath = path
        return True

    def smoke(self, e, frame: int) -> None:
        import openvdb
        s = domain(e)
        folder = Path(bpy.path.abspath(s.cache_directory))
        at = min(max(frame + s.cache_frame_offset, s.cache_frame_start), s.cache_frame_end)
        coarse, fine = folder / "data" / f"fluid_data_{at:04}.vdb", folder / "noise" / f"fluid_noise_{at:04}.vdb"
        if not coarse.is_file():
            return
        file = fine if s.use_noise and fine.is_file() else coarse
        size = [openvdb.readAllGridMetadata(str(f))[0].transform.voxelSize()[0] for f in (coarse, file)]
        self.cloud(str(file))
        if not len(self.kept.materials):
            for slot in self.ob.material_slots:
                self.kept.materials.append(slot.material)
        corner = [p + c * size[1] / size[0] / 2 for p, c in zip(s.start_point, s.cell_size)]
        local = Matrix.Translation(corner) @ Matrix.Diagonal([*(c / size[0] for c in s.cell_size), 1.0])
        self.shown.append((self.body("volume", self.kept), local))

    def repeated(self, e, graph) -> None:
        made, places = {}, []
        for i in graph.object_instances:
            if i.is_instance and i.parent and i.parent.original == self.ob and i.object.type in AS_MESH:
                key = i.object.data.as_pointer()
                if key not in made:
                    made[key] = i.object.data.copy() if i.object.type == "MESH" else \
                        bpy.data.meshes.new_from_object(i.object, preserve_all_data_layers=True, depsgraph=graph)
                places.append((made[key], i.parent.matrix_world.inverted_safe() @ i.matrix_world, i.object.original))
        for n, (data, local, whole) in enumerate(places):
            ob = self.body(n, data)
            self.titles[ob] = self.source.titles.get(whole, self.name)
            self.shown.append((ob, local))

    def hide(self) -> None:
        for ob in self.parts.values():
            ob.hide_render = True

    def apply(self, base: np.ndarray, nodes: np.ndarray, visible: bool, st: dict) -> None:
        row, offset = self.place
        world = UPRIGHT @ matrix(base @ (offset if row is None else nodes[row] @ offset)) @ LEVEL
        self.hide()
        for ob, local in self.shown if visible else ():
            ob.hide_render, ob.visible_shadow = False, st["cast"]
            light_path(ob, st, (self.ob.visible_camera, self.ob.cycles.is_caustics_caster, self.ob.cycles.is_caustics_receiver))
            ob.matrix_basis = world @ local

    def drift(self, me, seconds: float) -> None:
        way = np.empty(3 * len(me.vertices), np.float32)
        me.attributes["velocity"].data.foreach_get("vector", way)
        render = bpy.context.scene.render
        me.vertices.foreach_set("co", spots(me) - way * seconds / 2)
        me.attributes["velocity"].data.foreach_set("vector", way * seconds * render.fps / render.fps_base)
        me.update()

    def blurred(self, opened: np.ndarray | None, faces: np.ndarray | None, seconds: float) -> list:
        ob = self.parts.get("mesh")
        if self.flows and seconds > 0:
            self.drift(ob.data, seconds)
        if ob is None or opened is None or self.was is None or len(opened) != len(self.was) or not ob.data.shape_keys or np.array_equal(opened, self.was) or \
                not np.array_equal(faces, self.faces):
            return []
        key = ob.shape_key_add(name="c2v_open")
        key.data.foreach_set("co", opened)
        for frame, key.value in ((1, 1.0), (2, 0.0)):
            key.keyframe_insert("value", frame=frame)
        return [ob.data.shape_keys]
