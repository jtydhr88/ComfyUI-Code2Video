from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np

from . import mattes
from .nodes import math, node
from .stage import new_scene

MOVES, PIECE = "c2v_moves", "c2v_piece"
GLASS = ("ShaderNodeFresnel", "ShaderNodeLayerWeight")
LAYERS, GRID = 1024, 1e5
CARRIERS = (bpy.types.Object, bpy.types.Mesh, bpy.types.NodeTree, bpy.types.Collection)


def solid(t, socket):
    n = socket.links[0].from_node if socket.is_linked else None
    kind = n and n.bl_idname
    if kind == "NodeReroute":
        return solid(t, n.inputs[0])
    if kind == "ShaderNodeBsdfTransparent":
        return 0.0
    if kind not in ("ShaderNodeBsdfPrincipled", "ShaderNodeMixShader"):
        return 1.0
    given = n.inputs["Alpha" if kind == "ShaderNodeBsdfPrincipled" else 0]
    share = given.links[0].from_socket if given.is_linked else given.default_value
    if kind == "ShaderNodeBsdfPrincipled":
        return share
    if given.is_linked and given.links[0].from_node.bl_idname in GLASS:
        return 1.0
    a, b = solid(t, n.inputs[1]), solid(t, n.inputs[2])
    return a if a == b else math(t, "ADD", math(t, "MULTIPLY", math(t, "SUBTRACT", 1.0, share), a), math(t, "MULTIPLY", share, b))


def mark(t) -> tuple:
    end = t.get_output_node("CYCLES")
    if end is None:
        return t, [], []
    surface, volume = end.inputs["Surface"], end.inputs["Volume"]
    own, links = set(t.nodes), [(x, x.links[0].from_socket) for x in (surface, volume) if x.is_linked]
    share = solid(t, surface) if surface.is_linked or not volume.is_linked else 0.0
    if volume.is_linked:
        t.links.remove(volume.links[0])
    moves = node(t, "ShaderNodeAttribute", attribute_type="INSTANCER", attribute_name=MOVES).outputs["Fac"]
    welded = node(t, "ShaderNodeAttribute", attribute_name=PIECE).outputs["Fac"]
    island = node(t, "ShaderNodeNewGeometry").outputs["Random Per Island"]
    piece = math(t, "ADD", welded, math(t, "MULTIPLY", island, math(t, "LESS_THAN", welded, 0.5)))
    colour = node(t, "ShaderNodeCombineColor", node(t, "ShaderNodeObjectInfo").outputs["Random"], piece, moves).outputs[0]
    shown = node(t, "ShaderNodeMixShader", math(t, "GREATER_THAN", share, 0.4999), node(t, "ShaderNodeBsdfTransparent").outputs[0],
                 node(t, "ShaderNodeEmission", colour, 1.0).outputs[0])
    t.links.new(shown.outputs[0], surface)
    return t, [n for n in t.nodes if n not in own], links


def unmark(t, made: list, links: list) -> None:
    for n in made:
        t.nodes.remove(n)
    for there, source in links:
        t.links.new(source, there)


def weld(me) -> None:
    if PIECE in me.attributes or not len(me.polygons):
        return
    at, ends = np.empty(3 * len(me.vertices), np.float32), np.empty(2 * len(me.edges), np.int32)
    corners, first = np.empty(len(me.loops), np.int32), np.empty(len(me.polygons), np.int32)
    for data, field, out in ((me.vertices, "co", at), (me.edges, "vertices", ends),
                             (me.loops, "vertex_index", corners), (me.polygons, "loop_start", first)):
        data.foreach_get(field, out)
    at = at.reshape(-1, 3) - at.reshape(-1, 3).min(0)
    cells = np.rint(at / max(float(at.max()), 1e-12) * GRID).astype(np.int64) @ (1, 1 << 20, 1 << 40)
    point = np.unique(cells, return_inverse=True)[1]
    a, b = point[ends].reshape(-1, 2).T
    piece = np.arange(point.max() + 1)
    while (piece[a] != piece[b]).any():
        here, there = piece[a], piece[b]
        low = np.minimum(here, there)
        np.minimum.at(piece, here, low)
        np.minimum.at(piece, there, low)
        piece = piece[piece]
    me.attributes.new(PIECE, "FLOAT", "FACE").data.foreach_set("value", (piece[point[corners[first]]] + 1).astype(np.float32))


def redrawn(st: dict) -> list:
    return [st.get("vf"), (st.get("geo") or {}).get("key"), (st.get("inst") or {}).get("key")]


def moving(stage, state: dict, w: int, h: int, around: list) -> set:
    places, shapes = [], []
    for s in (*around, state):
        stage.expose(s, w, h, None)
        places.append(stage.movers(s))
        shapes.append({ob: at for it in stage.items if "model" in it for ob, at in it["model"].outlines().items()})
    now, outlines, moved = places.pop(), shapes.pop(), set()
    for then, shape, s in zip(places, shapes, around):
        moved |= {ob for ob, at in outlines.items() if not np.array_equal(shape.get(ob), at)}
        moved |= {x.id_data for k, (x, at) in now.items() if k in then and then[k][1] != at}
        moved |= {it["object"] for it, a, b in zip(stage.items, s["objects"], state["objects"]) if "object" in it and redrawn(a) != redrawn(b)}
    users, todo = bpy.data.user_map(), [*moved]
    while todo:
        new = {x for x in users.get(todo.pop(), ()) if isinstance(x, CARRIERS)} - moved
        moved |= new
        todo += new
    return moved


def index(stage, state: dict, w: int, h: int, around: list, places: list[str]) -> tuple[np.ndarray, list]:
    moved = moving(stage, state, w, h, around)
    things = [(i, ob, name) for i, it in enumerate(stage.items) for ob, name in (
        it["model"].brought if "model" in it else [(it[k], None) for k in ("object", "template") if k in it])]
    born = [(i, ob, name) for i, it in enumerate(stage.items) if "model" in it for ob, name in it["model"].born()]
    row = {(i, name): k for k, (i, _, name) in enumerate(things, 1)}
    sc, camera = new_scene(stage.scene.cycles.device, True), stage.scene.camera
    c = sc.cycles
    sc.render.use_persistent_data = c.use_adaptive_sampling = c.use_denoising = False
    c.pixel_filter_type, c.filter_width, c.max_bounces, c.transparent_max_bounces = "BOX", 0.01, 0, LAYERS
    mattes.turn_on(sc, 2)
    sc.collection.objects.link(camera)
    sc.camera, camera.data.dof.use_dof = camera, False
    for it in stage.items:
        for ob in it["model"].shown() if "model" in it else [it["object"]] if "object" in it else []:
            ob[MOVES] = float(ob in moved)
            if not ob.is_shadow_catcher:
                sc.collection.objects.link(ob)
        for ob in it["model"].split if "model" in it else [it[k] for k in ("object", "template") if k in it]:
            if ob.type == "MESH":
                weld(ob.data)
    marks = [mark(m.node_tree) for m in bpy.data.materials if m.use_nodes and m.node_tree]
    path = Path(bpy.app.tempdir, "objects.exr")
    with mattes.titled([(ob, "/".join(filter(None, (places[i], name)))) for i, ob, name in (*things, *born)]):
        mattes.write(sc, path, w, h, 1)
        planes, ids = mattes.read(path)
        codes = np.array([0, *(ids.get(ob.name, 0) for _, ob, _ in (*things, *born))], np.float32).view(np.uint32)
    path.unlink()
    for x in marks:
        unmark(*x)
    bpy.data.scenes.remove(sc)
    who, share = mattes.ranked(planes)
    first = np.where(share[..., 0] > 0.5, who[..., 0], 0).astype(np.float32).view(np.uint32)
    order = np.argsort(codes, kind="stable")
    at = order[np.searchsorted(codes, first, sorter=order).clip(max=len(codes) - 1)]
    if (codes[at] != first).any():
        raise RuntimeError("the picture has an object that no 3D object of the scene brought in")
    at = np.array([*range(len(things) + 1), *(row[i, name] for i, _, name in born)])[at]
    return np.stack([*(planes[f"Combined.{k}"] for k in "RGB"), at], -1).astype(np.float32), [[i, name] for i, _, name in things]
