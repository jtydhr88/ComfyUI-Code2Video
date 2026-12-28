from __future__ import annotations

import base64
from collections import OrderedDict
from functools import partial
from pathlib import Path

import numpy as np

from ...blender.timed_file import opened
from ..raycast import api
from .geometry import flat_normals
from .pictures import shared
from .textures import Table, Texture

CLAMP = (33071, 33071)
REPEAT = (10497, 10497)
MIPMAPPED = (9987, 9729)
NEAREST = 9728
OPAQUE, MASK, BLEND = 0, 1, 2
MODES = {"OPAQUE": OPAQUE, "MASK": MASK, "BLEND": BLEND}


def decode(a: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(a["b64"]), a["dtype"]).reshape(a["shape"])


def metal_rough(rough: str | None, metal: str | None) -> np.ndarray:
    from PIL import Image
    ims = {}
    for k, path in (("r", rough), ("m", metal)):
        if path:
            with Image.open(path) as im:
                ims[k] = np.asarray(im.convert("RGB"))
    shape = next(iter(ims.values())).shape
    out = np.full(shape, 255, np.uint8)
    for k, c in (("r", 1), ("m", 2)):
        if k in ims:
            v = ims[k][..., c]
            out[..., c] = v if v.shape == shape[:2] else np.asarray(Image.fromarray(v).resize(shape[1::-1]))
    return out


def read_image(path: str) -> np.ndarray:
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"))


def file_key(path: str | None, dev) -> tuple:
    s = Path(path).stat() if path else None
    return (path, s and s.st_size, s and s.st_mtime_ns, str(dev))


def load_image(path: str, dev, colours: bool = True) -> tuple:
    def make():
        a = read_image(path)
        return Texture(lambda: read_image(path)[..., :3].copy(), a[..., :3].copy() if colours else None,
                       a[..., 3:].copy() if (a[..., 3] < 255).any() else None, dev)
    t = shared(("image", *file_key(path, dev)), make)
    return t, t.alpha


def slot(**kw) -> dict:
    import torch
    s = {"texture": None, "factor": torch.ones(3), "unlit": False, "emissive": None, "emissive_factor": torch.zeros(3),
         "emissive_strength": 1.0, "metallic_roughness": None, "metallic_factor": 0.0, "roughness_factor": 0.5,
         "normal_map": None, "normal_scale": 1.0, "occlusion": None, "occlusion_strength": 1.0, "wrap": CLAMP,
         "filter": MIPMAPPED, "alpha_mode": "OPAQUE", "cutoff": 0.5, "alpha": 1.0, "alpha_tex": None,
         "double": False, "opacity": 1.0, "transparent": False, "trans": 0.0, "ior": 0.0}
    s.update(kw)
    return s


def loose(path: str, ext: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]:
    import trimesh
    m = trimesh.load(path, force="mesh", process=False)
    v, f = np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int64)
    col = None
    if ext == ".ply" and getattr(m.visual, "kind", None) == "vertex":
        c = np.asarray(m.visual.vertex_colors, np.float32)[:, :3] / 255
        col = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) * 0.6038273
    if ext == ".ply":
        return v, np.asarray(m.vertex_normals, np.float32), f, col
    v = v[f].reshape(-1, 3)
    t = v.reshape(-1, 3, 3)
    fn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    return v, np.repeat(fn, 3, 0), np.arange(len(v), dtype=np.int64).reshape(-1, 3), col


class RCScene:
    def __init__(self, desc: dict, colours: bool = True):
        import torch
        self.A = api()
        self.dev = self.A.device
        self.colours = colours
        self.torch = torch
        self.warnings: list[str] = []
        self._frames: OrderedDict = OrderedDict()
        self.items: list[dict | None] = []
        for i, o in enumerate(desc["objects"]):
            kind = o["kind"]
            if kind in ("primitive", "instances"):
                self.items.append(self.primitive(o))
            elif kind == "model":
                self.items.append(self.model(o))
            else:
                self.items.append({"kind": kind, "env_map": o.get("env_map")})
        self.durations = [it.get("duration", 0.0) for it in self.items]
        self.durations2 = [it.get("duration2", 0.0) for it in self.items]
        self._key = None
        self._soup = None
        self._texels = ((), None)

    def T(self, a, dtype=None):
        return self.torch.from_numpy(np.array(a, dtype)).to(self.dev)

    def primitive(self, o: dict) -> dict:
        g = {k: decode(v) for k, v in o["geo"].items()}
        if o.get("flat"):
            g = flat_normals({"pos": g["pos"][g["idx"]].reshape(-1, 3), "uv": g["uv"][g["idx"]].reshape(-1, 2),
                              "idx": np.arange(g["idx"].size, dtype=np.int32).reshape(-1, 3)})
        geo = {"pos": self.T(g["pos"], np.float32), "nrm": self.T(g["nrm"], np.float32),
               "uv": self.T(g["uv"], np.float32), "col": None, "faces": self.T(g["idx"], np.int64),
               "mat": self.torch.zeros(g["idx"].shape[0], dtype=self.torch.long, device=self.dev), "deformed": False}
        s = slot(unlit=o.get("material") == "basic", double=o.get("side") == "double",
                 wrap=REPEAT if o.get("wrap") == "repeat" else CLAMP, catcher=o.get("material") == "shadow",
                 glass=bool(o.get("glass")), refract=bool(o.get("refract")))
        it = {"kind": o["kind"], "geo": geo, "slots": [s], "video": o.get("video"), "frame": None,
              "inner": np.eye(4), "deforms": False, "tmpl": g, "inst_key": None}
        if it["video"]:
            s["texture"], s["alpha_tex"] = self.video_frame(it["video"], 0)
        elif o.get("texture"):
            s["texture"], s["alpha_tex"] = load_image(o["texture"], self.dev, self.colours)
        s["has_map"] = s["texture"] is not None
        if o.get("roughness_map") or o.get("metalness_map"):
            rough, metal = o.get("roughness_map"), o.get("metalness_map")
            s["metallic_roughness"] = shared(("metal_rough", file_key(rough, self.dev), file_key(metal, self.dev)),
                                             lambda: Texture(partial(metal_rough, rough, metal)))
            s["metallic_roughness_wrap"] = s["wrap"]
        if o.get("normal_map"):
            s["normal_map"] = shared(("rgb", *file_key(o["normal_map"], self.dev)),
                                     lambda: Texture(lambda: read_image(o["normal_map"])[..., :3].copy()))
            s["normal_wrap"] = s["wrap"]
        if o.get("kind") == "instances":
            geo["col"] = self.torch.ones_like(geo["pos"])
        return it

    def geo_of(self, g: dict, col=None) -> dict:
        import torch
        return {"pos": self.T(g["pos"], np.float32), "nrm": self.T(g["nrm"], np.float32),
                "uv": self.T(g["uv"], np.float32), "col": None if col is None else self.T(col, np.float32),
                "faces": self.T(g["idx"], np.int64),
                "mat": torch.zeros(len(g["idx"]), dtype=torch.long, device=self.dev), "deformed": False}

    def instances(self, it: dict, inst: dict) -> None:
        from .instances import layout
        key = repr(sorted(inst.items(), key=lambda kv: kv[0]))
        if key == it["inst_key"]:
            return
        it["inst_key"] = key
        g = it["tmpl"]
        m, cols, regions = layout(inst, float(inst.get("t", 0)), np.asarray(inst["tmpl"], np.float64).reshape(4, 4))
        n, v = len(m), len(g["pos"])
        lin = m[:, :3, :3]
        pos = np.einsum("nij,vj->nvi", lin, g["pos"].astype(np.float64)) + m[:, None, :3, 3]
        det = np.linalg.det(lin) if n else np.zeros(0)
        inv = np.linalg.inv(np.where(np.abs(det)[:, None, None] > 1e-12, lin, np.eye(3))) if n else lin
        nrm = np.einsum("nji,vj->nvi", inv, g["nrm"].astype(np.float64))
        nrm /= np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-12)
        uv = np.broadcast_to(g["uv"], (n, v, 2)).astype(np.float64)
        if regions is not None:
            r = regions[:, None, :]
            uv = r[..., :2] + uv * (r[..., 2:] - r[..., :2])
        idx = (g["idx"][None] + (np.arange(n) * v)[:, None, None])
        flip = det < 0
        if flip.any():
            idx[flip] = idx[flip][..., ::-1]
        col = np.repeat(cols if cols is not None else np.ones((n, 3)), v, 0)
        it["geo"] = self.geo_of({"pos": pos.reshape(-1, 3), "nrm": nrm.reshape(-1, 3), "uv": uv.reshape(-1, 2),
                                 "idx": idx.reshape(-1, 3)}, col) if n else None

    def video_frame(self, v: dict, i: int):
        key = (v["path"], i)
        if key not in self._frames:
            self._frames[key] = load_image(v["path"].format(i=i), self.dev, self.colours)
            while len(self._frames) > 8:
                self._frames.popitem(last=False)
        return self._frames[key]

    def model(self, o: dict) -> dict:
        path, ext = o["path"], Path(o["path"]).suffix.lower()
        label = o.get("label", "model")
        if ext in (".glb", ".gltf"):
            from .rc_gltf import gltf_model
            g = gltf_model(path, self.dev)
            per_prim = bool(o.get("parts"))
            clip, clip2 = (g.clip_index(o.get(k)) for k in ("animation", "animation2"))
            for k, c in (("animation", clip), ("animation2", clip2)):
                if str(o.get(k) or "").strip() and c is None:
                    have = ", ".join(f"{i}: {c['name']}" for i, c in enumerate(g.clips)) or "none"
                    raise ValueError(f"{label}: no animation clip {o[k]!r}; the file has {have}")
            slots = []
            for m in ([p["material"] for p in g.prims] if per_prim else g.materials):
                s = slot(**g.material(m))
                s["base"] = (s["factor"].clone(), s["metallic_factor"], s["roughness_factor"])
                s["transparent"] = s["alpha_mode"] == "BLEND"
                s["has_map"] = False
                slots.append(s)
            self.warnings += [f"{label}: {msg}" for msg in g.notes.values()]
            bind = g.pose(per_prim=per_prim)
            it = {"kind": "model", "gltf": g, "clip": clip, "clip2": clip2, "slots": slots, "deforms": g.deforms(),
                  "per_prim": per_prim, "prim_keys": [f"{p['node']}:{p['prim']}" for p in g.prims] if per_prim else [],
                  "duration": g.clips[clip]["duration"] if clip is not None else 0.0,
                  "duration2": g.clips[clip2]["duration"] if clip2 is not None else 0.0, "geo": bind,
                  "timed": opened(o["time"]) if o.get("time") else None}
        elif ext in (".obj", ".stl", ".ply"):
            geo, s = self.trimesh(path, ext)
            s["base"] = (s["factor"].clone(), s["metallic_factor"], s["roughness_factor"])
            it = {"kind": "model", "gltf": None, "clip": None, "slots": [s], "deforms": False, "duration": 0.0,
                  "geo": geo}
        else:
            raise ValueError(f"{label}: model files {ext} are not drawn here; convert it to GLB")
        inner = np.eye(4)
        if o.get("fit", 0) > 0 and (o.get("time") or it["geo"]["pos"].shape[0]):
            p = it["geo"]["pos"]
            lo, hi = map(np.array, o["bounds"]) if o.get("time") else (x.cpu().numpy().astype(np.float64) for x in (p.amin(0), p.amax(0)))
            c, r = (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2
            s = o["fit"] / max(2 * r, 1e-9)
            inner[:3, :3] *= s
            inner[:3, 3] = -c * s
        it["inner"] = inner
        return it

    def trimesh(self, path: str, ext: str):
        import torch
        v, n, f, col = loose(path, ext)
        geo = {"pos": self.T(v, np.float32), "nrm": self.T(n, np.float32),
               "uv": torch.zeros((len(v), 2), device=self.dev), "col": self.T(col, np.float32) if col is not None else None,
               "faces": self.T(f, np.int64), "mat": torch.zeros(len(f), dtype=torch.long, device=self.dev),
               "deformed": False}
        if ext == ".obj":
            s = slot(factor=torch.ones(3), roughness_factor=0.55, wrap=REPEAT)
        else:
            s = slot(factor=torch.full((3,), 0.6038273), roughness_factor=0.6, wrap=REPEAT)
        s["has_map"] = False
        return geo, s

    def update(self, state: dict) -> None:
        torch = self.torch
        for it, st in zip(self.items, state["objects"]):
            if st is None or it.get("geo") is None or not st["vis"]:
                continue
            if it["kind"] == "model":
                tint = torch.tensor(st["tint"]) if st.get("tint") else None
                pm = (st.get("parts") or {}).get("mat") or {}
                for k, s in enumerate(it["slots"]):
                    f, m, r = s["base"]
                    v = pm.get(it["prim_keys"][k], {}) if it.get("per_prim") else {}
                    c = torch.tensor(v["color"]) if "color" in v else f
                    if "tint" in v:
                        c = c * torch.tensor(v["tint"])
                    elif tint is not None:
                        c = c * tint
                    s["factor"] = c
                    s["metallic_factor"] = v.get("metalness", min(m * st["metal"], 1.0))
                    s["roughness_factor"] = v.get("roughness", min(r * st["rough"], 1.0))
                    s["opacity"] = 0.0 if v.get("vis") is False else st["op"] * v.get("op", 1.0)
                    if s["ior"]:
                        s["opacity"] *= 1 - min(s["trans"], 1.0)
                    s["blend"] = s["transparent"] or s["opacity"] < 1
                    if "emissive" in v:
                        s["emissive_factor"] = torch.tensor(v["emissive"])
                rel = {int(k): np.asarray(v, np.float64).reshape(4, 4)
                       for k, v in ((st.get("parts") or {}).get("rel") or {}).items()}
                moving = it.get("clip") is not None or it.get("clip2") is not None
                if it["gltf"] is not None and (moving or rel or it.get("posed") or it["timed"]):
                    mix = st.get("mix", 0.0)
                    picks = [(it["clip"], st.get("ct", 0.0), 1 - mix), (it["clip2"], st.get("ct2", 0.0), mix)]
                    own = (it["timed"], st["time"]) if it["timed"] else None
                    it["geo"] = it["gltf"].pose(picks, rel, it.get("per_prim", False), it["geo"], own)
                    it["posed"] = bool(rel)
            else:
                s = it["slots"][0]
                s["factor"] = torch.tensor(st["color"])
                s["metallic_factor"], s["roughness_factor"] = st["metal"], st["rough"]
                s["emissive_factor"] = torch.tensor(st["emissive"]) * st["ei"]
                s["opacity"] = st["op"]
                s["blend"] = st["op"] < 1 or s["has_map"] or s["catcher"] or s["glass"]
                if s["glass"]:
                    s["opacity"] = st["op"] * (1 - min(max(st.get("trans", 0.0), 0.0), 1.0))
                if s["refract"]:
                    s["ior"] = st["ior"] if s["glass"] and st["thick"] > 0 else 0.0
                if s.get("normal_map") is not None:
                    s["normal_scale"] = st.get("ns", 1.0)
                geo = st.get("geo")
                if geo and geo.get("data"):
                    it["tmpl"] = {k: decode(v) for k, v in geo["data"].items()}
                    it["inst_key"] = None
                    if it["kind"] == "primitive":
                        it["geo"] = self.geo_of(it["tmpl"])
                if it["kind"] == "instances":
                    self.instances(it, st["inst"])
                if it["video"] and st.get("vf") is not None and st["vf"] != it["frame"]:
                    s["texture"], s["alpha_tex"] = self.video_frame(it["video"], st["vf"])
                    it["frame"] = st["vf"]

    def assemble(self, state: dict) -> dict | None:
        torch = self.torch
        self.update(state)
        parts, key = [], []
        for i, (it, st) in enumerate(zip(self.items, state["objects"])):
            if st is None or it.get("geo") is None or not st["vis"] or not it["geo"]["faces"].shape[0]:
                continue
            m = np.asarray(st["m"], np.float64).reshape(4, 4) @ it["inner"]
            parts.append((i, it, st, m))
            key.append((i, m.tobytes(), id(it["geo"]["pos"]), st["cast"], st["recv"], st["wire"]))
        key = tuple(key)
        if self._soup is not None and key == self._key:
            self._soup["slots"] = self._slots(parts)
            self._soup["alpha"] = self.alpha_table(self._soup["slots"])
            return self._soup
        self._soup = None
        if not parts:
            self._key, self._soup = key, None
            return None
        lv, vn, uv, col, lf, fobj, fslot, flags = [], [], [], [], [], [], [], []
        any_col = any(it["geo"]["col"] is not None for _, it, _, _ in parts)
        off = nslot = 0
        for i, it, st, m in parts:
            g = it["geo"]
            M = torch.as_tensor(m, dtype=torch.float32, device=self.dev)
            lin = M[:3, :3]
            lv.append(g["pos"] @ lin.T + M[:3, 3])
            det = float(np.linalg.det(m[:3, :3]))
            nm = torch.as_tensor(np.linalg.inv(m[:3, :3]).T if abs(det) > 1e-12 else m[:3, :3], dtype=torch.float32,
                                 device=self.dev)
            vn.append(torch.nn.functional.normalize(g["nrm"] @ nm.T, dim=-1, eps=1e-12))
            uv.append(g["uv"])
            if any_col:
                col.append(g["col"] if g["col"] is not None else torch.ones((g["pos"].shape[0], 3), device=self.dev))
            faces = g["faces"] if det >= 0 else g["faces"][:, [2, 1, 0]]
            lf.append(faces + off)
            nf = faces.shape[0]
            fobj.append(torch.full((nf,), i, dtype=torch.long, device=self.dev))
            fslot.append(g["mat"] + nslot)
            dbl = torch.tensor([bool(s["double"]) for s in it["slots"]], device=self.dev)[g["mat"]]
            flags.append(torch.stack([torch.full((nf,), bool(st["cast"]), device=self.dev),
                                      torch.full((nf,), bool(st["recv"]), device=self.dev), dbl,
                                      torch.full((nf,), bool(st["wire"]), device=self.dev)]))
            off += g["pos"].shape[0]
            nslot += len(it["slots"])
        lvt, lft = torch.cat(lv), torch.cat(lf)
        fl = torch.cat(flags, 1)
        tri = lvt[lft]
        soup = {"lv": lvt, "vn": torch.cat(vn), "uv": torch.cat(uv), "col": torch.cat(col) if any_col else None,
                "lf": lft, "tri": tri, "fobj": torch.cat(fobj), "fslot": torch.cat(fslot), "fcast": fl[0],
                "frecv": fl[1], "fdouble": fl[2], "fwire": fl[3], "slots": self._slots(parts)}
        soup["alpha"] = self.alpha_table(soup["slots"])
        soup["bvh"] = self.A.build_bvh(tri)
        if bool(soup["fcast"].all()):
            cidx = torch.arange(tri.shape[0], device=self.dev)
            soup["casters"] = {"tri": tri, "bvh": dict(soup["bvh"]), "faces": cidx}
        else:
            cidx = torch.nonzero(soup["fcast"]).reshape(-1)
            ctri = tri[cidx] if cidx.numel() else torch.full((1, 3, 3), 1e9, device=self.dev)
            soup["casters"] = {"tri": ctri, "bvh": self.A.build_bvh(ctri), "faces": cidx}
        self._key, self._soup = key, soup
        return soup

    def _slots(self, parts) -> list[dict]:
        return [s for _, it, _, _ in parts for s in it["slots"]]

    def alpha_table(self, slots: list[dict]) -> dict:
        torch = self.torch
        rows, groups, starts, texs, n = [], {}, {}, [], 0
        for s in slots:
            blend, mask, t = bool(s.get("blend")), s["alpha_mode"] == "MASK", s["alpha_tex"]
            row = [float(s["alpha"]) * float(s["opacity"]) if blend or mask else 1.0, s["cutoff"], blend, mask, -1, 0, 1, 1]
            if t is not None and (blend or mask):
                if id(t) not in starts:
                    starts[id(t)] = n
                    texs.append(t)
                    n += t.shape[0] * t.shape[1]
                mode = "nearest" if s["filter"] and s["filter"][1] == NEAREST else "bilinear"
                row[4:] = [groups.setdefault((s["wrap"], mode), len(groups)), starts[id(t)], *t.shape[:2]]
            rows.append(row)
        if tuple(map(id, texs)) != tuple(map(id, self._texels[0])):
            self._texels = (texs, Table(self.A, torch.cat([torch.from_numpy(t).to(self.dev).reshape(-1, 1) for t in texs])) if texs else None)
        kinds = (torch.float32, torch.float32, torch.bool, torch.bool) + (torch.long,) * 4
        cols = [torch.tensor(c, dtype=k, device=self.dev) for c, k in zip(zip(*rows), kinds)]
        return {**dict(zip(("value", "cutoff", "blend", "mask", "group", "offset", "height", "width"), cols)),
                "groups": list(groups), "texels": self._texels[1]}


def hit_alpha(A, soup: dict, fh, bary) -> tuple:
    torch = __import__("torch")
    t, sl = soup["alpha"], soup["fslot"][fh]
    a = t["value"][sl]
    for g, (wrap, mode) in enumerate(t["groups"]):
        q = torch.nonzero(t["group"][sl] == g).reshape(-1)
        if q.numel():
            uv = (bary[q][:, :, None] * soup["uv"][soup["lf"][fh[q]]]).sum(1)
            sq = sl[q]
            a[q] *= A.sample_texels(t["texels"], t["offset"][sq], t["height"][sq], t["width"][sq],
                                    torch.nan_to_num(uv, nan=0.0, posinf=0.0, neginf=0.0), mode, wrap)[:, 0]
    return torch.where(t["blend"][sl], a, 1.0), t["mask"][sl] & (a < t["cutoff"][sl])


def occlusion_fn(A, soup: dict, depth: int = 6):
    torch = __import__("torch")
    c = soup["casters"]
    sub = {**soup, "lf": soup["lf"][c["faces"]], "fslot": soup["fslot"][c["faces"]]} if c["faces"].numel() else soup

    def occluded(orig, dirs, tmin, tmax):
        n = orig.shape[0]
        tm = tmax if torch.is_tensor(tmax) else torch.full((n,), float(tmax), device=orig.device)
        trans = torch.ones(n, device=orig.device)
        act = torch.arange(n, device=orig.device)
        o = orig.clone()
        far = tm.clone()
        for _ in range(depth):
            if act.numel() == 0:
                break
            t, f, hit = A.closest_hit(o[act], dirs[act], c["tri"], c["bvh"], tmin, float(far[act].max()), cull_backface=False)
            hit = hit & (t < far[act])
            act, t, f = act[hit], t[hit], f[hit]
            if act.numel() == 0:
                break
            p = o[act] + dirs[act] * t[:, None]
            bary = A.barycentric(p, c["tri"][f])
            a, discard = hit_alpha(A, sub, f, bary)
            a = torch.where(discard, torch.zeros_like(a), a)
            trans[act] = trans[act] * (1 - a)
            go = trans[act] > 1e-3
            act, p, t = act[go], p[go], t[go]
            o[act] = p
            far[act] = far[act] - t
        return 1 - trans
    return occluded
