import json
import os
import sys

import bpy
import numpy as np

SHAPED = ("MESH", "CURVE", "SURFACE", "FONT", "META")
BOXED = ("VOLUME", "CURVES", "POINTCLOUD")
SIMULATED = {"CLOTH": "cloth", "SOFT_BODY": "soft body"}
BLOCKS = ("objects", "meshes", "shape_keys", "curves", "armatures", "materials", "node_groups", "scenes", "volumes")


def shape(e):
    if e.type not in SHAPED or not (me := e.to_mesh()):
        return 0, np.array(e.bound_box) if e.type in BOXED else np.empty((0, 3))
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    out = len(me.loops) - 2 * len(me.polygons), v.reshape(-1, 3).copy()
    e.to_mesh_clear()
    return out


def ends(pts):
    return np.stack([pts.min(0), pts.max(0)]) if len(pts) else np.empty((0, 3))


def box_of(b):
    return np.array([[b[i][0], b[j][1], b[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)])


def put(pts, worlds):
    m = np.reshape(worlds, (-1, 4, 4))
    return (np.einsum("nij,kj->nki", m[:, :3, :3], pts) + m[:, None, :3, 3]).reshape(-1, 3)


def flat(m):
    return [x for row in m for x in row]


def own_shape(i):
    e = i.parent
    return e.type != "MESH" and i.object.original == e.original and i.matrix_world == e.matrix_world


def copied(dg):
    out = {}
    for i in dg.object_instances:
        if i.is_instance and not own_shape(i):
            kinds = out.setdefault(i.parent.original.name, {})
            key = i.object.data.as_pointer() if i.object.data else 0
            if key not in kinds:
                tris, pts = shape(i.object)
                kinds[key] = tris, box_of(ends(pts)) if len(pts) else pts, []
            kinds[key][2].append(flat(i.matrix_world))
    return out


def objects(sc, dg):
    copies, out = copied(dg), []
    for ob in sc.objects:
        if ob.type in ("CAMERA", "LIGHT"):
            continue
        e, kinds = ob.evaluated_get(dg), copies.get(ob.name, {}).values()
        tris, pts = shape(e)
        box = ends(np.concatenate([put(pts, flat(e.matrix_world)), *(ends(put(own, at)) for _, own, at in kinds)]))
        out.append({"name": ob.name, "type": ob.type.lower(), "box": box.tolist(), "triangles": tris, "instances": sum(len(at) for *_, at in kinds),
                    "instance_triangles": sum(n * len(at) for n, _, at in kinds), "hidden": ob.hide_render or not ob.visible_get()})
    return out


def blocks():
    for kind in BLOCKS:
        yield from getattr(bpy.data, kind)
    for m in bpy.data.materials:
        if m.node_tree:
            yield m.node_tree


def animation():
    spans, clips = [], set()
    for x in (x for x in blocks() if x.animation_data):
        ad, own = x.animation_data, {}
        if ad.action:
            own[ad.action.name] = ad.action.frame_range
        own |= {t.name: (t.strips[0].frame_start, t.strips[-1].frame_end) for t in ad.nla_tracks if t.strips}
        spans += own.values()
        clips |= own.keys() if isinstance(x, (bpy.types.Object, bpy.types.Key)) else set()
    return {"from": min(a for a, _ in spans), "to": max(b for _, b in spans), "clips": sorted(clips)} if spans else None


def cache(name, kind, c):
    return {"object": name, "kind": kind, "from": c.frame_start, "to": c.frame_end, "baked": c.is_baked}


def simulates(tree, seen):
    if not tree or tree in seen:
        return False
    seen.add(tree)
    return any(n.bl_idname == "GeometryNodeSimulationOutput" or simulates(getattr(n, "node_tree", None), seen) for n in tree.nodes)


def caches(sc):
    for ob in sc.objects:
        for m in ob.modifiers:
            if m.type == "NODES" and simulates(m.node_group, set()):
                yield {"object": ob.name, "kind": "simulation nodes", "baked": None}
            if m.type in SIMULATED:
                yield cache(ob.name, SIMULATED[m.type], m.point_cache)
            elif m.type == "FLUID" and m.fluid_type == "DOMAIN":
                d = m.domain_settings
                yield {"object": ob.name, "kind": "fluid", "from": d.cache_frame_start, "to": d.cache_frame_end, "baked": d.has_cache_baked_data}
        for p in ob.particle_systems:
            yield cache(ob.name, "particles", p.point_cache)
        if ob.type == "VOLUME" and ob.data.is_sequence:
            yield {"object": ob.name, "kind": "volume", "from": ob.data.frame_start, "to": ob.data.frame_start + ob.data.frame_duration - 1, "baked": True}
    if sc.rigidbody_world and sc.rigidbody_world.collection:
        yield cache("scene", "rigid bodies", sc.rigidbody_world.point_cache)


def python_only(sc):
    for x in blocks():
        for d in x.animation_data.drivers if x.animation_data else ():
            if d.driver.type == "SCRIPTED" and not d.driver.is_simple_expression:
                yield f"driver of {x.name} {d.data_path}: {d.driver.expression}"
    yield from (f"text {t.name}, registered when the file opens" for t in bpy.data.texts if t.use_module)
    yield from (f"handler {h}" for h in sc.get("c2v_handlers", "").splitlines())


def main():
    a = json.loads(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.open_mainfile(filepath=a["file"], load_ui=False)
    sc = bpy.context.scene
    named = {k: [o.name for o in sc.objects if o.type == kind] for k, kind in (("cameras", "CAMERA"), ("lamps", "LIGHT"))}
    out = {"objects": objects(sc, bpy.context.evaluated_depsgraph_get()), **named, "needs_python": [*python_only(sc)], "animation": animation(),
           "caches": [*caches(sc)], "fps": sc.render.fps / sc.render.fps_base,
           "missing_files": sorted(f for f in {*bpy.utils.blend_paths(absolute=True)} if "<UDIM>" not in f and not os.path.exists(f))}
    with open(a["out"], "w", encoding="utf-8") as f:
        json.dump(out, f)


main()
