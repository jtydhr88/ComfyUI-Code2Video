import hashlib
from pathlib import Path

import bpy
import numpy as np

from . import gltf_file, moving
from .source import absolute, opened
from .timed_file import CLIP

FIELDS = {"translation": (0.0, 0.0, 0.0), "rotation": (0.0, 0.0, 0.0, 1.0), "scale": (1.0, 1.0, 1.0)}
WHOLE = dict(export_animation_mode="SCENE", export_bake_animation=True, export_anim_slide_to_zero=True, export_anim_scene_split_object=False,
             export_optimize_animation_size=False)


def write_glb(path: str, **more) -> None:
    bpy.ops.export_scene.gltf(**{**dict(filepath=path, export_format="GLB", export_yup=True, export_apply=True, export_cameras=False,
                                        export_lights=False, use_visible=False, export_animation_mode="ACTIONS", export_skins=True,
                                        export_morph=True, export_force_sampling=True), **more})


def loosen(sc) -> None:
    for o in [o for o in sc.objects if o.type == "ARMATURE" and o.visible_get()]:
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.mode_set(mode="EDIT")
        for b in o.data.edit_bones:
            b.use_connect = False
        bpy.ops.object.mode_set(mode="OBJECT")


def rest_of(node: dict, field: str) -> np.ndarray:
    return np.array(node.get(field) or FIELDS[field])


class Clip:
    def __init__(self, doc: dict, chunks: bytes | None):
        self.doc, self.data = doc, bytearray(gltf_file.data_of(chunks))
        self.moves: dict = {"name": CLIP, "channels": [], "samplers": []}

    def add(self, a: np.ndarray, kind: str, **more) -> int:
        self.data.extend(b"\0" * (-len(self.data) % 4))
        views, accessors = self.doc.setdefault("bufferViews", []), self.doc.setdefault("accessors", [])
        views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": a.nbytes})
        self.data.extend(a.tobytes())
        accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": a.size if kind == "SCALAR" else len(a), "type": kind, **more})
        return len(accessors) - 1

    def channel(self, node: int, path: str, times: np.ndarray, values: np.ndarray, how: str = "LINEAR") -> None:
        times, values = times.astype(np.float32).ravel(), values.astype(np.float32)
        kind = {"rotation": "VEC4", "weights": "SCALAR"}.get(path, "VEC3")
        self.moves["samplers"].append({"input": self.add(times, "SCALAR", min=[float(times.min())], max=[float(times.max())]),
                                       "output": self.add(values, kind), "interpolation": how})
        self.moves["channels"].append({"sampler": len(self.moves["samplers"]) - 1, "target": {"node": node, "path": path}})

    def copy(self, other: dict, chunks: bytes | None, end: float) -> None:
        src, nodes = gltf_file.data_of(chunks), self.doc["nodes"]
        for anim in other.get("animations") or []:
            for ch in anim["channels"]:
                s, node, path = anim["samplers"][ch["sampler"]], ch["target"]["node"], ch["target"]["path"]
                times, values = (gltf_file.floats(other, src, s[k]) for k in ("input", "output"))
                if path == "weights" or np.ptp(values, 0).max() > 1e-6 or not np.allclose(values[0], rest_of(nodes[node], path), atol=1e-5):
                    held = np.concatenate([values, values[-(len(values) // len(times)):]])
                    self.channel(node, path, np.append(times, end), held, s.get("interpolation", "LINEAR"))

    def still(self, end: float) -> None:
        i, n = next((i, n) for i, n in enumerate(self.doc["nodes"]) if "matrix" not in n)
        self.channel(i, "scale", np.array([0.0, end]), np.stack([rest_of(n, "scale")] * 2))

    def close(self) -> bytes:
        self.doc.setdefault("animations", []).append(self.moves)
        self.doc["buffers"] = [{"byteLength": len(self.data)}]
        return gltf_file.chunk(self.data)


def plain(doc: dict, dials: dict) -> None:
    for i, rows in dials.items():
        m = doc["materials"][i]
        if "emissive" in rows:
            (m.get("extensions") or {}).pop("KHR_materials_emissive_strength", None)
            m["emissiveFactor"] = [min(c, 1.0) for c in rows["emissive"][0]]
        if "op" in rows:
            m.setdefault("pbrMetallicRoughness", {}).setdefault("baseColorFactor", [1, 1, 1, 1])[3] = 1.0


def unseen(doc: dict) -> bool:
    mist = [m for m in doc.get("materials") or [] if moving.filled(bpy.data.materials.get(m.get("name", ""))) == "open"]
    for m in mist:
        m.update(pbrMetallicRoughness={"baseColorFactor": [1, 1, 1, 0]}, alphaMode="MASK")
    return bool(mist)


def write_moving(bake, glb: str, told: list[str], how: dict) -> None:
    bake.stand()
    write_glb(glb, **how)
    whole = str(Path(glb).with_name("whole.glb"))
    write_glb(whole, **how, **WHOLE)
    doc, chunks = gltf_file.read(glb)
    head = moving.finish(bake, doc, told)
    clip = Clip(doc, chunks)
    clip.copy(*gltf_file.read(whole), head["count"] / head["fps"])
    if not clip.moves["channels"]:
        clip.still(head["count"] / head["fps"])
    plain(doc, head["materials"])
    unseen(doc)
    gltf_file.write(doc, clip.close(), Path(glb).with_suffix(""))


def convert(src: str, glb: str, blend: str, time: str) -> list[str]:
    sc, files, told = opened(src)
    now, how = sc.frame_current, dict(use_renderable=True, use_active_scene=True)
    bake = moving.Bake(sc, time)
    sc.frame_set(now)
    if bake.moves:
        write_moving(bake, glb, told, how)
        sc = opened(src)[0]
    else:
        write_glb(glb, **how)
        doc, chunks = gltf_file.read(glb)
        if unseen(doc):
            gltf_file.write(doc, chunks, Path(glb).with_suffix(""))
        moving.finish(bake, None, told)
    loosen(sc)
    absolute()
    sc["c2v_files"] = " ".join(hashlib.sha256(Path(f).read_bytes()).hexdigest() if Path(f).is_file() else "-" for f in files)
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True, compress=True, relative_remap=False)
    return files
