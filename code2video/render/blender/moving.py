from __future__ import annotations

import hashlib
from pathlib import Path

import bpy
import numpy as np

from .timed_file import SNORM, Writer

SAMPLES = 16
AHEAD = 8
MOST = 2_000_000
SOLVERS = {"CLOTH": "cloth", "SOFT_BODY": "soft body", "PARTICLE_SYSTEM": "particle system", "DYNAMIC_PAINT": "dynamic paint",
           "FLUID": "fluid (cache format OpenVDB)"}
FACTORS = {"color": "Base Color", "metalness": "Metallic", "roughness": "Roughness", "op": "Alpha"}
STILL = "is not baked, or its cache is missing, and stands still: bake it in Blender and save the file"
OWN = "changes inside its shader nodes: the blender engine draws that, the other engines draw it as it is saved"
VAPOUR = "smoke, fire, mist and other volumes are drawn by the blender engine only"


def shown(m) -> bool:
    return m.show_viewport or m.show_render


def domain(ob):
    m = next((m for m in ob.modifiers if m.type == "FLUID" and m.fluid_type == "DOMAIN" and shown(m)), None)
    return m and m.domain_settings


def gas(ob) -> bool:
    d = domain(ob)
    return bool(d) and d.domain_type == "GAS"


def _caches(ob, m) -> list:
    if m.type in ("CLOTH", "SOFT_BODY"):
        return [m.point_cache]
    if m.type == "PARTICLE_SYSTEM":
        s = m.particle_system
        return [s.point_cache] if s.settings.type == "EMITTER" or s.use_hair_dynamics else []
    if m.type == "DYNAMIC_PAINT" and m.canvas_settings:
        return [s.point_cache for s in m.canvas_settings.canvas_surfaces if s.is_active]
    return []


def _solved(ob, m) -> bool:
    if m.type == "FLUID":
        d = domain(ob) if m.fluid_type == "DOMAIN" else None
        if d and not Path(bpy.path.abspath(d.cache_directory)).is_dir():
            return False
        return not d or (d.has_cache_baked_data and d.cache_data_format == "OPENVDB" if d.domain_type == "GAS" else
                         d.has_cache_baked_mesh or d.has_cache_baked_data)
    return all(c.is_baked or c.use_external for c in _caches(ob, m))


def quiet(sc) -> list[str]:
    told = []
    for ob in sc.objects:
        for m in [m for m in ob.modifiers if m.type in SOLVERS and shown(m)]:
            if not _solved(ob, m):
                told.append(f"{ob.name}: its {SOLVERS[m.type]} {STILL}")
                if m.type == "PARTICLE_SYSTEM" and m.particle_system.settings.type == "HAIR":
                    m.particle_system.use_hair_dynamics = False
                    continue
                ob.hide_render = ob.hide_render or m.type == "FLUID"
                m.show_viewport = m.show_render = False
                continue
            for c in _caches(ob, m):
                if c.use_disk_cache and not c.use_external:
                    c.use_disk_cache = False
    world = sc.rigidbody_world
    if world and world.enabled and world.collection and not (world.point_cache.is_baked or world.point_cache.use_external):
        told.append(f"the rigid body simulation {STILL}")
        world.enabled = False
    return told


def animated() -> list:
    pools = [v for name in dir(bpy.data) if isinstance(v := getattr(bpy.data, name), bpy.types.bpy_prop_collection)]
    blocks = [x for pool in pools for x in pool] + [m.node_tree for m in bpy.data.materials if m.node_tree]
    return [x for x in dict.fromkeys(blocks) if getattr(x, "animation_data", None)]


def scripts() -> list[str]:
    told = [f"the script {t.name!r}, which runs when the file is opened in Blender, is not run" for t in bpy.data.texts if t.use_module]
    for x in animated():
        for c in x.animation_data.drivers:
            if c.driver.type == "SCRIPTED" and not c.driver.is_simple_expression:
                told.append(f"{x.name}: the driver of {c.data_path}, written in Python, is not run")
    return list(dict.fromkeys(told))


def curves(ad) -> list:
    if not ad:
        return []
    used = [(ad.action, ad.action_slot_handle)] + [(s.action, s.action_slot_handle) for t in ad.nla_tracks for s in t.strips]
    return [c for act, slot in used if act for ly in act.layers for st in ly.strips for cb in st.channelbags if cb.slot_handle == slot
            for c in cb.fcurves] + list(ad.drivers)


def trees(tree, seen: set | None = None):
    seen = set() if seen is None else seen
    if tree and tree not in seen:
        seen.add(tree)
        yield tree
        for n in tree.nodes:
            yield from trees(getattr(n, "node_tree", None), seen)


def sequences(tree) -> list:
    return [n for n in tree.nodes if getattr(n, "image", None) and n.image.source in ("SEQUENCE", "MOVIE") and hasattr(n, "image_user")]


def filled(mat) -> str:
    end = mat and mat.node_tree and mat.node_tree.get_output_node("CYCLES")
    if not end or not end.inputs["Volume"].is_linked:
        return ""
    face = end.inputs["Surface"]
    return "inside" if face.is_linked and face.links[0].from_node.bl_idname != "ShaderNodeBsdfTransparent" else "open"


def misty(ob) -> str:
    if ob.type == "VOLUME" or gas(ob):
        return "open"
    found = {filled(s.material) for s in ob.material_slots}
    return next((x for x in ("open", "inside") if x in found), "")


def alive(mat) -> bool:
    return any(curves(t.animation_data) or sequences(t) for t in trees(mat.node_tree))


def _principled(mat):
    return next((n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)


def factors(mat) -> dict:
    main = mat.node_tree and _principled(mat)
    if not main:
        return {}
    out = {}
    for name, key in FACTORS.items():
        if not main.inputs[key].is_linked:
            v = main.inputs[key].default_value
            out[name] = list(v)[:3] if name == "color" else v
    glow, power = main.inputs["Emission Color"], main.inputs["Emission Strength"]
    if not glow.is_linked and not power.is_linked:
        out["emissive"] = [c * power.default_value for c in list(glow.default_value)[:3]]
    return out


def hidden_inside(mat) -> bool:
    main = _principled(mat)
    plain = {f'nodes["{main.name}"].inputs[{i}].default_value' for i, s in enumerate(main.inputs)
             if s.name in (*FACTORS.values(), "Emission Color", "Emission Strength") and not s.is_linked} if main else set()
    return any(sequences(t) or any(t != mat.node_tree or c.data_path not in plain for c in curves(t.animation_data)) for t in trees(mat.node_tree))


def frames(sc) -> range:
    return range(sc.frame_start, max(sc.frame_end, sc.frame_start) + 1)


def updated(sc) -> tuple[list, list]:
    shape, place = {}, {}

    def note(scene, graph):
        for u in graph.updates:
            if isinstance(u.id, bpy.types.Object):
                if u.is_updated_geometry:
                    shape[u.id.original] = True
                if u.is_updated_transform:
                    place[u.id.original] = True
    bpy.app.handlers.frame_change_post.append(note)
    for f in frames(sc)[:3]:
        sc.frame_set(f)
    bpy.app.handlers.frame_change_post.remove(note)
    return [o for o in shape if o.name in sc.objects], [o for o in place if o.name in sc.objects]


def _floats(data, field: str, width: int) -> np.ndarray:
    out = np.empty(len(data) * width, np.float32)
    data.foreach_get(field, out)
    return out.reshape(-1, width)


def _ints(data, field: str, width: int = 1) -> np.ndarray:
    out = np.empty(len(data) * width, np.int32)
    data.foreach_get(field, out)
    return out.reshape(-1, width) if width > 1 else out


def outline(ob) -> bytes:
    e = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if e.type != "MESH":
        return repr([list(c) for c in e.bound_box]).encode()
    return hashlib.sha1(_floats(e.data.vertices, "co", 3).tobytes()).digest()


def bones_only(sc, ob) -> bool:
    bends = [m for m in ob.modifiers if m.type == "ARMATURE" and m.show_viewport]
    keys = getattr(ob.data, "shape_keys", None)
    keyed = bool(keys and curves(keys.animation_data))
    if not bends and not keyed:
        return False
    pinned = ob.show_only_shape_key, ob.active_shape_key_index
    for m in bends:
        m.show_viewport = False
    if keyed:
        ob.active_shape_key_index, ob.show_only_shape_key = 0, True
    span = frames(sc)
    seen = set()
    for f in span[::max(len(span) // SAMPLES, 1)]:
        sc.frame_set(f)
        seen.add(outline(ob))
    for m in bends:
        m.show_viewport = True
    if keyed:
        ob.show_only_shape_key, ob.active_shape_key_index = pinned
    return len(seen) == 1


def steps(ob) -> bool:
    return any(m.type == "NODES" and m.show_viewport and any(b.node and b.node.bl_idname == "GeometryNodeSimulationOutput" for b in m.bakes)
               for m in ob.modifiers)


def unsolved(sc, obs: list) -> list:
    obs, span = [o for o in obs if steps(o)], frames(sc)
    if not obs:
        return []
    at = span[min(AHEAD, len(span) - 1)]
    sc.frame_set(at)
    jumped = [outline(o) for o in obs]
    for f in range(span[0], at + 1):
        sc.frame_set(f)
    return [o for o, was in zip(obs, jumped) if outline(o) != was]


def loose(sc, ob) -> bool:
    world = sc.rigidbody_world
    if ob.constraints or (ob.rigid_body and world and world.enabled) or (ob.animation_data and ob.animation_data.drivers):
        return True
    while ob:
        ad = ob.animation_data
        if ad and (ad.action or any(t.strips for t in ad.nla_tracks)):
            return False
        ob = ob.parent
    return True


def fans(me, tris_of: int) -> np.ndarray:
    corners = np.arange(len(me.loops))
    if me.normals_domain == "POINT":
        return np.zeros(tris_of, np.int64)
    starts, sizes = _ints(me.polygons, "loop_start"), _ints(me.polygons, "loop_total")
    face = np.repeat(np.arange(len(starts)), sizes)
    if me.normals_domain == "FACE":
        return face
    after = np.where(corners + 1 == (starts + sizes)[face], starts[face], corners + 1)
    edge, vert = _ints(me.loops, "edge_index"), _ints(me.loops, "vertex_index")
    smooth, sharp = np.empty(len(starts), bool), np.empty(len(me.edges), bool)
    me.polygons.foreach_get("use_smooth", smooth)
    me.edges.foreach_get("use_edge_sharp", sharp)
    order = np.argsort(edge, kind="stable")
    pair = np.flatnonzero((edge[order][1:] == edge[order][:-1]))
    a, b = order[pair], order[pair + 1]
    keep = ~sharp[edge[a]] & smooth[face[a]] & smooth[face[b]]
    a, b = a[keep], b[keep]
    same = vert[a] == vert[b]
    x, y = np.concatenate([a, after[a]]), np.concatenate([np.where(same, b, after[b]), np.where(same, after[b], b)])
    label = corners.copy()
    while True:
        low = np.minimum(label[x], label[y])
        was = label.copy()
        np.minimum.at(label, x, low)
        np.minimum.at(label, y, low)
        if np.array_equal(was, label):
            return label


class Shapes:
    def __init__(self):
        self.plans: dict = {}

    def plan(self, me, vert, tris, mats, uv, nrm) -> list[tuple[int, np.ndarray, np.ndarray]]:
        key = hashlib.sha1(b"|".join(x.tobytes() for x in (vert, tris, mats, uv)) + me.normals_domain.encode()).digest()
        if key not in self.plans:
            if len(self.plans) > 64:
                self.plans.clear()
            row = np.column_stack([vert, fans(me, len(vert)), np.rint(uv * 1e5).astype(np.int64),
                                   np.rint(nrm * 64).astype(np.int64) if me.normals_domain == "CORNER" else np.zeros((len(vert), 0), np.int64)])
            out = []
            for slot in np.unique(mats):
                own = tris[mats == slot]
                _, first, idx = np.unique(row[own.ravel()], axis=0, return_index=True, return_inverse=True)
                out.append((int(slot), own.ravel()[first], idx.reshape(-1, 3).astype(np.int32)))
            self.plans[key] = out
        return self.plans[key]

    def pieces(self, me, place=None) -> list[dict]:
        me.calc_loop_triangles()
        if not len(me.loop_triangles):
            return []
        vert, tris = _ints(me.loops, "vertex_index"), _ints(me.loop_triangles, "loops", 3)
        mats, co, nrm = _ints(me.loop_triangles, "material_index"), _floats(me.vertices, "co", 3), _floats(me.corner_normals, "vector", 3)
        layer = next((x for x in me.uv_layers if x.active_render), None)
        uv = _floats(layer.uv, "vector", 2) if layer else np.zeros((len(vert), 2), np.float32)
        paint = me.color_attributes.active_color if me.color_attributes else None
        col = _floats(paint.data, "color", 4)[..., :3] if paint and paint.domain in ("POINT", "CORNER") else None
        turned = False
        if place is not None:
            m = np.array(place)
            co = co @ m[:3, :3].T + m[:3, 3]
            nrm, turned = nrm @ np.linalg.pinv(m[:3, :3]), np.linalg.det(m[:3, :3]) < 0
        out = []
        for slot, corner, idx in self.plan(me, vert, tris, mats, uv, nrm):
            mat = me.materials[slot] if slot < len(me.materials) else None
            out.append({"mat": mat and mat.name, "pos": co[vert[corner]], "nrm": nrm[corner], "uv": uv[corner] * [1, -1] + [0, 1],
                        "col": None if col is None else col[vert[corner] if paint.domain == "POINT" else corner],
                        "idx": idx[:, ::-1] if turned else idx})
        return out


def joined(parts: list[dict]) -> list[dict]:
    out = []
    for name in dict.fromkeys(p["mat"] for p in parts):
        own = [p for p in parts if p["mat"] == name]
        base = np.cumsum([0] + [len(p["pos"]) for p in own[:-1]])
        nrm = np.concatenate([p["nrm"] for p in own])
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        out.append({"mat": name, "pos": (np.concatenate([p["pos"] for p in own])[:, [0, 2, 1]] * [1, 1, -1]).astype(np.float32),
                    "nrm": np.rint(nrm[:, [0, 2, 1]] * [1, 1, -1] * SNORM).astype(np.int16),
                    "uv": np.concatenate([p["uv"] for p in own]).astype(np.float32),
                    "col": np.concatenate([p["col"] for p in own]).astype(np.float32) if all(p["col"] is not None for p in own) else None,
                    "idx": np.concatenate([p["idx"] + k for p, k in zip(own, base)]).astype(np.int32)})
    return out


def corner_box(ob) -> list | None:
    c = np.array([list(p) for p in ob.bound_box])[:, [0, 2, 1]] * [1, 1, -1]
    return [c.min(0).tolist(), c.max(0).tolist()] if np.ptp(c) > 0 else None


class Bake:
    def __init__(self, sc, path: str):
        self.sc, self.writer, self.span, self.crowded = sc, Writer(path), frames(sc), {}
        shape, place = updated(sc) if len(self.span) > 1 else ([], [])
        lazy = unsolved(sc, shape)
        self.told = [f"{o.name}: its simulation nodes: the simulation {STILL}" for o in lazy]
        self.obs = [o for o in shape if o not in lazy and not bones_only(sc, o)]
        self.mats = [m for m in bpy.data.materials if m.users and m.node_tree and alive(m)] if len(self.span) > 1 else []
        self.blinks = [o for o in sc.objects if any(c.data_path == "hide_render" for c in curves(o.animation_data))]
        self.only = [f"{m.name}: the material {OWN}" for m in self.mats if hidden_inside(m)]
        mist = {o.name: air for o in sc.objects if not o.hide_render and (air := misty(o))}
        self.only += [f"{name}: {VAPOUR}" for name, air in mist.items() if air == "open"]
        self.air = next((x for x in ("open", "inside") if x in mist.values()), "")
        self.loose = any(loose(sc, o) for o in place)
        self.shapes: dict = {o.name: {"shapes": [], "order": [], "volume": o.type == "VOLUME" or gas(o)} for o in self.obs}
        self.dials: dict = {m.name: [] for m in self.mats}
        self.seen: dict = {o.name: [] for o in self.blinks}
        if self.obs or self.mats or self.blinks:
            self.play()
        self.shapes = {k: v for k, v in self.shapes.items() if len(v["shapes"]) > 1}
        self.moves = bool(self.shapes or self.mats or self.blinks or self.loose)
        self.head = {"scene": sc.name, "count": len(self.span) if self.moves else 1, "start": self.span[0],
                     "fps": sc.render.fps / sc.render.fps_base, "alive": [m.name for m in self.mats]}

    def play(self) -> None:
        made = Shapes()
        for f in self.span:
            self.sc.frame_set(f)
            graph = bpy.context.evaluated_depsgraph_get()
            copies = self.copies(graph, made)
            for ob in self.obs:
                e, row = ob.evaluated_get(graph), self.shapes[ob.name]
                groups = [] if row["volume"] else self.own(e, graph, made) + copies.get(ob.name, [])
                one = {"at": f, "groups": [], "box": corner_box(e)} if row["volume"] else self.stored(joined(groups))
                if one not in row["shapes"]:
                    row["shapes"].append(one)
                row["order"].append(row["shapes"].index(one))
            for m in self.mats:
                self.dials[m.name].append(factors(m.evaluated_get(graph)))
            for ob in self.blinks:
                self.seen[ob.name].append(not ob.evaluated_get(graph).hide_render)

    def own(self, e, graph, made: Shapes) -> list[dict]:
        if e.type == "MESH":
            return made.pieces(e.data)
        if e.type not in ("CURVE", "SURFACE", "FONT", "META"):
            return []
        try:
            return made.pieces(e.to_mesh(preserve_all_data_layers=True, depsgraph=graph))
        finally:
            e.to_mesh_clear()

    def copies(self, graph, made: Shapes) -> dict[str, list]:
        out, count, names = {}, {}, {o.name for o in self.obs if not self.shapes[o.name]["volume"]}
        for i in graph.object_instances if names else ():
            if not i.is_instance or not i.parent or (name := i.parent.original.name) not in names or i.object.type != "MESH":
                continue
            count[name] = count.get(name, 0) + len(i.object.data.vertices)
            if count[name] > MOST:
                self.crowded[name] = f"{name}: it holds more copies than the other engines are given; the blender engine draws them all"
                continue
            out.setdefault(name, []).extend(made.pieces(i.object.data, i.parent.matrix_world.inverted_safe() @ i.matrix_world))
        return out

    def stored(self, groups: list[dict]) -> dict:
        kept = [{"mat": g["mat"], **{k: None if g[k] is None else self.writer.add(g[k]) for k in ("pos", "nrm", "uv", "col", "idx")}} for g in groups]
        box = groups and [np.min([g["pos"].min(0) for g in groups], 0).tolist(), np.max([g["pos"].max(0) for g in groups], 0).tolist()]
        return {"groups": kept, "box": box or None}

    def changing(self) -> dict[str, dict]:
        out = {}
        for name, rows in self.dials.items():
            keys = [k for k in rows[0] if all(k in r for r in rows) and any(r[k] != rows[0][k] for r in rows)] if rows else []
            if keys:
                out[name] = {k: [r[k] for r in rows] for k in keys}
        return out

    def stand(self) -> None:
        read = self.writer.read
        rest = min(max(self.sc.frame_current - self.sc.frame_start, 0), len(self.span) - 1)
        for ob in self.blinks:
            ob.animation_data_clear()
            ob.hide_render = False
        for name, row in self.shapes.items():
            ob, shapes = self.sc.objects[name], row["shapes"]
            if row["volume"] and ob.type == "VOLUME":
                continue
            found = {}
            for s in [shapes[row["order"][rest]], *shapes]:
                for g in s["groups"]:
                    found.setdefault(g["mat"], g)
            me = plain_mesh([{**g, **{k: read(g[k]) for k in ("pos", "nrm", "uv", "col", "idx") if g[k] is not None}} for g in found.values()])
            if ob.type != "MESH":
                bpy.ops.object.select_all(action="DESELECT")
                ob.select_set(True)
                bpy.context.view_layer.objects.active = ob
                bpy.ops.object.convert(target="MESH")
            ob.modifiers.clear()
            ob.data = me


def plain_mesh(groups: list[dict]):
    me = bpy.data.meshes.new("c2v")
    if not groups:
        return me
    base = np.cumsum([0] + [len(g["pos"]) for g in groups[:-1]])
    pos, idx = np.concatenate([g["pos"] for g in groups])[:, [0, 2, 1]] * [1, -1, 1], np.concatenate([g["idx"] + k for g, k in zip(groups, base)])
    me.vertices.add(len(pos))
    me.vertices.foreach_set("co", pos.astype(np.float32).ravel())
    me.loops.add(idx.size)
    me.loops.foreach_set("vertex_index", idx.ravel())
    me.polygons.add(len(idx))
    me.polygons.foreach_set("loop_start", np.arange(0, idx.size, 3, dtype=np.int32))
    me.polygons.foreach_set("material_index", np.repeat(np.arange(len(groups)), [len(g["idx"]) for g in groups]).astype(np.int32))
    uv = np.concatenate([g["uv"] for g in groups])[idx.ravel()] * [1, -1] + [0, 1]
    me.uv_layers.new(name="UVMap").uv.foreach_set("vector", uv.astype(np.float32).ravel())
    if all(g["col"] is not None for g in groups):
        col = np.concatenate([g["col"] for g in groups])
        me.color_attributes.new("c2v", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.insert(col, 3, 1, 1).astype(np.float32).ravel())
    for g in groups:
        me.materials.append(g["mat"] and bpy.data.materials[g["mat"]])
    me.update(calc_edges=True)
    me.normals_split_custom_set_from_vertices((np.concatenate([g["nrm"] for g in groups])[:, [0, 2, 1]] * [1, -1, 1] / SNORM).tolist())
    return me


def finish(bake: Bake, doc: dict | None, told: list[str]) -> dict:
    names = {n.get("name"): i for i, n in enumerate((doc or {}).get("nodes") or [])}
    mats = (doc or {}).get("materials") or []
    index = {m.get("name"): i for i, m in enumerate(mats)}
    nodes, dials = {}, {}
    for name, row in bake.shapes.items():
        if name in names:
            for s in row["shapes"]:
                for g in s["groups"]:
                    g["mat"] = index.get(g["mat"])
            nodes[names[name]] = {"name": name, **row}
    for name, rows in bake.changing().items():
        if name in index:
            dials[index[name]] = rows
    head = {**bake.head, "air": bake.air, "nodes": nodes, "materials": dials, "shown": {names[k]: v for k, v in bake.seen.items() if k in names},
            "told": told + bake.told, "only": bake.only + list(bake.crowded.values())}
    bake.writer.close(head)
    return head

