from __future__ import annotations

import numpy as np

PALETTE = np.array([[230, 25, 75], [60, 180, 75], [255, 225, 25], [0, 130, 200], [245, 130, 48], [145, 30, 180],
                    [70, 240, 240], [240, 50, 230], [210, 245, 60], [250, 190, 212], [0, 128, 128], [220, 190, 255],
                    [170, 110, 40], [255, 250, 200], [128, 0, 0], [170, 255, 195], [128, 128, 0], [255, 215, 180],
                    [0, 0, 128], [128, 128, 128]], np.float32) / 255


def mirrored(lyr: dict) -> bool:
    return lyr.get("name") == "reflection" and any((e.get("params") or {}).get("scale") == [-1, 1] for e in lyr.get("chain") or [])


def scene3d_layers(layers: list, out: list | None = None) -> list[dict]:
    out = [] if out is None else out
    for lyr in layers or []:
        if not isinstance(lyr, dict):
            continue
        if lyr.get("kind") == "scene3d" and not mirrored(lyr):
            out.append(lyr)
        scene3d_layers(lyr.get("children"), out)
        comp = (lyr.get("params") or {}).get("composition") if lyr.get("kind") == "precomp" else None
        if isinstance(comp, dict):
            scene3d_layers(comp.get("layers"), out)
    return out


def pick(comp: dict, which: str) -> dict:
    found = scene3d_layers(comp.get("layers"))
    if not found:
        raise ValueError("3D Passes: the composition has no 3D scene layer")
    w = str(which or "").strip()
    if not w:
        return found[0]
    for lyr in found:
        if w in (lyr.get("id"), lyr.get("name")):
            return lyr
    if w.lstrip("-").isdigit() and -len(found) <= int(w) < len(found):
        return found[int(w)]
    names = ", ".join(str(lyr.get("id") or lyr.get("name") or i) for i, lyr in enumerate(found))
    raise ValueError(f"3D Passes: no 3D scene layer {w!r}; the composition has {len(found)}: {names}")


def _find(items, layer):
    for it in items:
        if it.node.layer is layer:
            return it
        got = _find(it.children, layer)
        if got is not None:
            return got
    return None


def held(flat: list[dict], index: int) -> list[int]:
    out = {index}
    for i, f in enumerate(flat):
        if f["parent"] in out:
            out.add(i)
    return sorted(out - {-1})


def scene_passes(comp: dict, times: list[float], names: tuple, *, layer: str = "", normal_space: str = "view",
                 ao_radius: float = 1.0, object_index: int = -1, resolver=None, values: dict | None = None) -> tuple[list[dict], list[str]]:
    from ....media import MediaResolver
    from ...prepare import prepare
    from .. import thread
    resolver = resolver or MediaResolver()
    prep = prepare(comp, values=values, resolver=resolver)
    target = pick(prep.composition, layer)

    def run():
        from ..errors import NotCovered
        from ..evaluate import evaluate_frame
        from ..session import NativeSession
        from .raycast_engine import RaycastLayer
        try:
            s = NativeSession(prep, True)
        except NotCovered:
            from ....schema.build import composition
            c = prep.composition["canvas"]
            sub = prepare(composition([target], width=c["width"], height=c["height"], fps=c["fps"],
                                      duration=c["duration"]), values=values, resolver=resolver)
            return scene_passes_in(NativeSession(sub, True), pick(sub.composition, ""), times, names, normal_space,
                                   ao_radius, object_index, RaycastLayer, evaluate_frame)
        return scene_passes_in(s, target, times, names, normal_space, ao_radius, object_index, RaycastLayer,
                               evaluate_frame)
    return thread.call(run)


def scene_passes_in(s, target, times, names, normal_space, ao_radius, object_index, RaycastLayer, evaluate_frame):
    try:
        out, lay, size = [], None, None
        for t in times:
            vf = max(0.0, float(t)) * s.fps
            it = _find(evaluate_frame(s, s.roots, vf), target)
            if it is None:
                out.append(None)
                continue
            node, st = it.node, it.st
            if lay is None:
                params = {**node.defaults, **(node.layer.get("params") or {})}
                lay = RaycastLayer(params, f"3d scene layer {node.label()}", s.media_path, s.video_frames,
                                   node.scope.values, node.path)
            lay.params = st.params
            size = (int(st.w), int(st.h))
            out.append(lay.passes(st.ct, size[0], size[1], names, normal_space, ao_radius))
        if size is None:
            raise ValueError("3D Passes: the 3D scene layer is not on screen at any of the times")
        w, h = size
        empty = {"depth": np.full((h, w), np.inf, np.float32), "normal": np.zeros((h, w, 3), np.float32),
                 "object_id": np.full((h, w), -1, np.int32), "ao": np.ones((h, w), np.float32),
                 "shadow": np.zeros((h, w), np.float32)}
        out = [o if o is not None else {n: empty[n] for n in names} for o in out]
        if "object_id" in names:
            for o in out:
                o["object_mask"] = np.isin(o["object_id"], held(lay.flat, object_index))
        return out, list(lay.warnings)
    finally:
        if lay is not None:
            lay.close()
        s.close()


def depth_image(depths: list[np.ndarray], mode: str) -> np.ndarray:
    d = np.stack(depths)
    fin = np.isfinite(d)
    if mode == "raw":
        out = np.where(fin, d, 0)
    else:
        lo, hi = (float(d[fin].min()), float(d[fin].max())) if fin.any() else (0.0, 1.0)
        out = np.where(fin, (hi - d) / max(hi - lo, 1e-9) * (1 - 1 / 255) + 1 / 255, 0)
    return np.repeat(out[..., None], 3, -1).astype(np.float32)


def normal_image(normals: list[np.ndarray]) -> np.ndarray:
    n = np.stack(normals)
    return np.where((np.abs(n).sum(-1) > 0)[..., None], n * 0.5 + 0.5, 0).astype(np.float32)


def id_image(ids: list[np.ndarray]) -> np.ndarray:
    i = np.stack(ids)
    return np.where((i >= 0)[..., None], PALETTE[np.maximum(i, 0) % len(PALETTE)], 0).astype(np.float32)
