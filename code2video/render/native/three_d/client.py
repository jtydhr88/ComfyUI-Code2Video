from __future__ import annotations

import base64
import hashlib
import json
from functools import cached_property
from pathlib import Path
from typing import Callable

import numpy as np

from . import finish as FN
from . import light_path as LP
from . import parts as P
from . import scene as S
from . import toon as TN
from ....kinds.core_3d import BLENDER_ONLY
from ...blender.timed_file import CLIP, Timed, opened
from ...workers import KeptWorker, watched
from ..raycast import comfy_device
from ..values import has_anim
from .anchors import Anchors, corners, transform_many
from .emitter import sprites
from .geometry import primitive_geo
from .instances import layout as instance_layout
from .pictures import told
from .rc_post import untoned
from .studio import STUDIO

PASS_NAMES = ("depth", "normal", "object_id")
PASS_BYTES = {"depth": 4, "normal": 12, "object_id": 4}
POOL3D = KeptWorker("code2video.render.native.three_d.worker:Handler", "info", name="c2v-3d", start_timeout=120,
                    exit_timeout=2)


def ask(op: str, args: dict, frame=None, interrupt=None):
    with POOL3D.lock:
        d = comfy_device()
        POOL3D.start(device=d and ("cpu" if d.type == "privateuseone" else str(d)))
        return watched(POOL3D, "the 3D process", op, args, frame, interrupt)


def out_of_memory(e: Exception) -> bool:
    text = f"{type(e).__name__} {e}".lower()
    return "memory" in text or "exited during" in text


def _b64(a: np.ndarray) -> dict:
    a = np.ascontiguousarray(a)
    return {"b64": base64.b64encode(a.tobytes()).decode(), "dtype": str(a.dtype), "shape": list(a.shape)}


def _stat(path: str) -> list:
    try:
        s = Path(path).stat()
        return [path, s.st_size, s.st_mtime_ns]
    except OSError:
        return [path]


GEOMETRY = ("size", "segments", "tube", "text", "font", "weight", "text_size", "depth", "bevel", "path", "radius",
            "texture_region", "texture_repeat", "texture_offset")
INSTANCE_KEYS = ("layout", "count", "grid", "spacing", "size", "list", "seed", "jitter", "scale_range", "turn", "colors",
                 "tiles", "wave_amplitude", "wave_length", "wave_speed", "spin", "reveal", "reveal_order")


def _animated_keys(o: dict) -> set:
    out = {k for k, v in (o.get("params") or {}).items() if has_anim(v)}
    for e in o.get("chain") or []:
        if e.get("kind") == "animate":
            prop = str((e.get("params") or {}).get("property"))
            out.add((prop[7:] if prop.startswith("params.") else prop).split(".")[0])
    return out


def dynamic_geometry(o: dict) -> bool:
    return bool(_animated_keys(o) & set(GEOMETRY))


def uses_parts(o: dict) -> bool:
    p = o.get("params") or {}
    return bool(p.get("parts") or p.get("explode") or _animated_keys(o) & {"parts", "explode"})


def geo_key(p: dict) -> str:
    return json.dumps([p.get(k) for k in GEOMETRY + ("shape",)], sort_keys=True, default=str)


def material_desc(p: dict, media_path, files: list) -> dict:
    d = {"material": p.get("material", "standard"), "side": p.get("side", "front"), "flat": bool(p.get("flat_shading")),
         "glass": float(p.get("transmission") or 0) > 0 or has_anim(p.get("transmission")),
         "refract": float(p.get("thickness") or 0) > 0 or has_anim(p.get("thickness")),
         "wrap": "repeat" if list(p.get("texture_repeat") or [1, 1]) != [1, 1] or
                 list(p.get("texture_offset") or [0, 0]) != [0, 0] else "clamp"}
    for k in ("texture", "roughness_map", "metalness_map", "normal_map", "height_map", "matcap"):
        if p.get(k) and not (k == "texture" and p.get("video")):
            d[k] = str(media_path(p[k]))
            files.append(d[k])
    return d


class Scene3DLayer:
    interrupt = None
    exposes = False
    form = ""
    undrawn = ()
    sprites = staticmethod(sprites)

    def primitive_desc(self, p: dict, ol: str, files: list, i: int, anim: bool) -> dict:
        g = self.geometry(p, ol)
        self.geos[i] = g
        d = {"geo": {k: _b64(v) for k, v in g.items()}, **material_desc(p, self.media_path, files)}
        lk, _ = TN.primitive(p, anim)
        if TN.styled(lk):
            d["look"] = lk
            self.looks[i] = True
        return d

    def model_looks(self, i: int, p: dict) -> dict:
        return TN.model(p, self.info.get(i), self.outlined[i])

    def model_desc(self, i: int, p: dict, src: str, files: list) -> dict:
        return {}

    def bounds(self, i: int, cur: dict, t: float):
        kind = self.objects[i].get("kind")
        if kind == "model":
            if i in self.timed:
                return P.box_now(self.info[i], self.node_worlds(i, cur), self.boxes(i, cur))
            return self.info[i]["bounds"] if i in self.info else None
        if kind == "emitter":
            p = cur["params"][i]
            e = np.array(S.vec(p.get("extent"), (1, 1, 1))) / 2 * {"point": 0, "disc": [1, 0, 1]}.get(p.get("shape"), 1)
            return -e, e
        g = self.dyn[i][2] if i in self.dyn and self.dyn[i][2:] else self.geos.get(i)
        if g is None or not len(g["pos"]):
            return None
        lo, hi = g["pos"].min(0).astype(np.float64), g["pos"].max(0).astype(np.float64)
        if kind == "instances":
            tm = S.place(S.eval_object(self.templates[i], t, self.values)[0], {})
            m, _, _ = instance_layout({**cur["params"][i], "t": t}, t, tm)
            return transform_many(m, corners(lo, hi, self.lattice))
        return lo, hi

    def moment(self, i: int, op: dict, seconds: float) -> float:
        return self.timed[i].at(str(op.get("animation") or "").strip(), seconds)

    def period(self, i: int, clip, length: float) -> float:
        return self.timed[i].length if i in self.timed and str(clip or "").strip() == CLIP else length

    def boxes(self, i: int, cur: dict) -> dict | None:
        if i not in self.timed:
            return None
        at = self.moment(i, cur["params"][i], cur["objs"][i]["ct"])
        return {n: self.timed[i].box(n, at) for n in self.timed[i].nodes}

    def own_time(self, i: int, op: dict, st: dict) -> None:
        made, inf = self.timed[i], self.info[i]
        at = st["time"] = self.moment(i, op, st["ct"])
        given, gone = made.dials(at), {inf["order"].index(n) for n in made.gone(at)}
        if self.exposes:
            st["gone"] = sorted(gone)
            return
        mat = dict((st.get("parts") or {}).get("mat") or {})
        for n, prims in inf["prims"].items():
            for j, m in enumerate(prims):
                if v := {**given.get(m, {}), **({"vis": False} if inf["order"].index(n) in gone else {}), **mat.get(f"{n}:{j}", {})}:
                    mat[f"{n}:{j}"] = v
        st["parts"] = {"rel": {}, **(st.get("parts") or {}), "mat": mat}

    def pose(self, i: int, cur: dict) -> tuple[dict, dict]:
        op, st, inf = cur["params"][i], cur["objs"][i], self.info[i]
        picks = []
        if op.get("animation") or op.get("animation2"):
            cl = P.clips(self.srcs[i])
            mix = st.get("mix", 0.0) if op.get("animation2") else 0.0
            picks = [(P.clip_index(cl, op.get("animation")), st["ct"], 1 - mix),
                     (P.clip_index(cl, op.get("animation2")), st.get("ct2", 0.0), mix)]
        trs = P.blend(cl, inf["nodes"], picks) if picks else {}
        rel = (cur["parts"].get(i) or {}).get("rel") or {}
        return P.worlds(inf, trs, {k: np.asarray(v).reshape(4, 4) for k, v in rel.items()}), trs

    def node_worlds(self, i: int, cur: dict) -> dict:
        return self.pose(i, cur)[0]

    def anchors(self, t: float, w: int, h: int) -> "Anchors":
        return Anchors(self, t, w, h)

    def geometry(self, p: dict, ol: str) -> dict:
        tf = (self.params.get("typefaces") or {}).get(f"{p.get('font', 'Inter')}:{int(p.get('weight', 400))}")
        try:
            g, warn = primitive_geo(p, str(self.media_path(tf)) if tf and p.get("shape") == "text" else None)
        except ValueError as e:
            raise ValueError(f"{ol}: {e}") from None
        self.warnings += [f"{ol}: {w}" for w in warn if f"{ol}: {w}" not in self.warnings]
        return g

    def __init__(self, params: dict, label: str, media_path: Callable[[str], Path], video_frames: Callable,
                 values: dict, node_path: str):
        self.params, self.label, self.values = params, label, values
        self.media_path = media_path
        self.flat = S.flatten(params.get("objects") or [])
        self.objects = [f["o"] for f in self.flat]
        self.parent = [f["parent"] for f in self.flat]
        self.templates = [f["template"] for f in self.flat]
        self.warnings: list[str] = []
        desc, files = {"objects": [], "shadow_map_size": int(params.get("shadow_map_size") or 2048)}, []
        self.video: dict[int, dict] = {}
        self.dyn: dict[int, tuple] = {}
        self.info: dict[int, dict] = {}
        self.fits: dict[int, np.ndarray] = {}
        self.timed: dict[int, Timed] = {}
        self.known: dict[str, str] = {}
        self.srcs: dict[int, str] = {}
        self.geos: dict[int, dict] = {}
        self.looks: dict[int, object] = {}
        self.outlined: dict[int, bool] = {}
        for i, f in enumerate(self.flat):
            o = f["o"]
            kind = o.get("kind")
            ol = f"{label} {f['path']} ({kind})"
            p, _ = S.eval_object(o, 0, values)
            d = {"kind": kind, "label": ol, "top": f["top"]}
            self.outlined[i] = "outline_width" in _animated_keys(o if kind != "instances" else f["template"])
            if kind in ("primitive", "instances"):
                tp = p if kind == "primitive" else S.eval_object(f["template"], 0, values)[0]
                d.update(self.primitive_desc(tp, ol, files, i, self.outlined[i]), **FN.plan(f["template"] if kind == "instances" else o))
                if kind == "primitive" and p.get("video"):
                    vf = video_frames(f"{node_path}#{f['path']}", p["video"])
                    self.video[i] = vf
                    d["video"] = {"path": vf["path"], "fps": vf["fps"], "count": vf["count"]}
                    files.append(vf["path"])
                if kind == "primitive" and dynamic_geometry(o):
                    self.dyn[i] = (geo_key(p), ol)
                    d["dynamic"] = True
                if kind == "instances":
                    d["instances"] = True
            elif kind == "model":
                src = str(media_path(p["src"]))
                if Path(src).suffix.lower() == ".fbx":
                    raise ValueError(f"{ol}: FBX models are drawn by Chrome only; convert it to GLB")
                d.update(path=src, fit=float(p.get("fit") or 0), animation=str(p.get("animation") or ""),
                         animation2=str(p.get("animation2") or ""))
                if Path(src).suffix.lower() in (".glb", ".gltf"):
                    self.info[i] = P.info(src)
                    self.srcs[i] = src
                    if p.get("time_file"):
                        self.timed[i] = made = opened(p["time_file"])
                        self.info[i] = P.with_boxes(self.info[i], {n: made.whole(n) for n, v in made.nodes.items() if v["volume"]})
                        d["time"] = p["time_file"]
                        files.append(d["time"])
                    self.fits[i] = P.fit_matrix(self.info[i], float(p.get("fit") or 0))
                    d["bounds"] = [b.tolist() for b in self.info[i]["bounds"]]
                    d["parts"] = uses_parts(o) or i in self.timed
                    d["finish"] = FN.part_plans(self.info[i], o, media_path, files)
                looks = {k: lk for k, (lk, _) in self.model_looks(i, p).items() if TN.styled(lk)}
                if looks:
                    d["looks"] = looks
                    self.looks[i] = set(looks)
                if p.get("matcap"):
                    d["matcap"] = str(media_path(p["matcap"]))
                    files.append(d["matcap"])
                files.append(src)
                d.update(self.model_desc(i, p, src, files))
                if p.get("made_from"):
                    self.known |= {f: p["made_from"] for f in (src, d.get("blend"), p.get("time_file")) if f}
            elif kind in ("group", "emitter"):
                pass
            elif kind == "lights" and S.maps(p):
                d["env_maps"] = [x if x == STUDIO else str(media_path(x)) for x in S.maps(p)]
                files += [x for x in d["env_maps"] if x != STUDIO]
            elif kind not in ("camera", "lights"):
                raise ValueError(f"{ol}: unknown 3D object kind")
            elif f["parent"] >= 0:
                raise ValueError(f"{ol}: cameras and lights belong in the scene, not in a 3D group")
            desc["objects"].append(d)
        self.desc = desc
        h = hashlib.sha1(json.dumps(desc, sort_keys=True).encode())
        h.update(json.dumps([_stat(f) for f in files]).encode())
        self.key, self.files = h.hexdigest(), files
        self.loaded: dict | None = None
        self.sent: dict[int, str] = {}
        self.warnings += self.beyond()
        if params.get("shadows") in ("basic", "vsm"):
            self.warnings.append(f"{label}: shadows {params['shadows']!r} are drawn as 'pcf' by the native backend")

    def beyond(self) -> list[str]:
        used, coats = LP.used(self.flat, self.params) + FN.used(self.flat, FN.BEYOND), FN.used(self.flat, self.undrawn)
        if any(x.get("type") == "rectArea" for x in LP.lamps(self.flat)) and FN.used(self.flat, ("sheen",)) and "sheen" not in coats:
            used.append("sheen under rectArea lamps")
        return ([f"{self.label}: {', '.join(used)}: {BLENDER_ONLY}"] if used else []) + \
            ([f"{self.label}: {', '.join(coats)}: drawn by the pygfx and blender engines, not by raycast"] if coats else [])

    def fault(self, e: Exception) -> Exception:
        return type(e)(f"{self.label}: {e}{told(self.desc) if out_of_memory(e) else ''}")

    @property
    def pool(self) -> KeptWorker:
        return POOL3D

    def ask(self, op: str, args: dict, frame=None):
        return ask(op, args, frame, self.interrupt)

    def ensure(self) -> dict:
        loaded = self.pool.loaded
        res = loaded.get(self.key)
        if res is None:
            try:
                res, _ = self.ask("load", {"key": self.key, "desc": self.desc})
            except Exception as e:
                raise self.fault(e) from None
            loaded = self.pool.loaded
            loaded[self.key] = res
            self.sent = {}
            while len(loaded) > 16:
                loaded.pop(next(iter(loaded)))
        if self.loaded is not res:
            self.loaded = res
            self._warn(res)
        return res

    def _warn(self, res: dict) -> None:
        out = list(res.get("warnings") or [])
        if POOL3D.info.get("software"):
            out.append(f"{self.label}: 3D drawn on a software adapter ({POOL3D.info.get('device')}), slow")
        if self.params.get("shadows", "off") != "off" and self.params.get("ray_traced_shadows") == "off":
            for i, sk in enumerate(res.get("deforms") or res.get("skinned") or []):
                o = self.objects[i]
                if sk and (o.get("params") or {}).get("cast_shadow", True) is not False:
                    out.append(f"{self.label} objects[{i}] (model {(o.get('params') or {}).get('src')}): a skinned "
                               "or morphed mesh casts its shadow in the bind pose (ray_traced_shadows is off)")
        self.warnings += [w for w in out if w not in self.warnings]

    def _asked(self, op: str, args: dict, frame):
        try:
            return self.ask(op, {"key": self.key, **args}, frame)
        except Exception as e:
            self.pool.stop()
            raise self.fault(e) from None

    def _call(self, op: str, build, frame):
        self.ensure()
        args = build()
        with self.pool.lock:
            res, img = self._asked(op, args, frame)
            if res.get("missing"):
                self.pool.loaded.pop(self.key, None)
                self.loaded, self.sent = None, {}
                self.ensure()
                res, img = self._asked(op, build(), frame)
        if res.get("missing"):
            raise RuntimeError(f"{self.label}: the 3D worker lost the scene twice")
        return res, img

    def durations(self, key: str) -> list[float]:
        out = [0.0] * len(self.objects)
        for i, src in self.srcs.items():
            name, clips = self.desc["objects"][i][key], P.clips(src)
            if name.strip():
                at = P.clip_index(clips, name)
                if at is None:
                    have = ", ".join(f"{k}: {c['name']}" for k, c in enumerate(clips)) or "none"
                    raise ValueError(f"{self.desc['objects'][i]['label']}: no animation clip {name!r}; the file has {have}")
                out[i] = clips[at]["duration"]
        return out

    @cached_property
    def lengths(self) -> dict:
        return {"durations": self.durations("animation"), "durations2": self.durations("animation2")}

    def screens(self, t: float) -> list[tuple[Callable, int]]:
        return [(v["draw"], k) for i, v in self.video.items() if "draw" in v
                for k in {0, S.video_index(self.objects[i]["params"], max(t, 0.0), v)}]

    def state(self, t: float, w: int, h: int, upload: bool = True) -> dict:
        for draw, k in self.screens(t):
            draw(k)
        p = self.params
        lengths = self.loaded or self.lengths
        durations, durations2 = lengths["durations"], lengths["durations2"]
        shadows = p.get("shadows", "off") != "off"
        objs, cams, lights, emitters = [], [], [], []
        n = len(self.objects)
        worlds, ops, viss = [np.eye(4)] * n, [1.0] * n, [True] * n
        self.cur = {"t": t, "w": w, "h": h, "params": [None] * n, "worlds": worlds, "parts": {}, "objs": objs}
        for i, o in enumerate(self.objects):
            kind = o.get("kind")
            op, tr = S.eval_object(o, t, self.values)
            self.cur["params"][i] = op
            if kind == "camera":
                cams.append((op, tr))
                objs.append(None)
                continue
            if kind == "lights":
                lights.append((op, tr))
                objs.append(None)
                continue
            m, a, vis = S.place(op, tr), S.opacity(op, tr), op.get("visible") is not False
            par = self.parent[i]
            if par >= 0:
                m, a, vis = worlds[par] @ m, a * ops[par], vis and viss[par]
                op.update({k: False for k in ("cast_shadow", "receive_shadow") if self.cur["params"][par].get(k) is False})
            worlds[i], ops[i], viss[i] = m, a, vis
            if kind in ("group", "emitter"):
                if kind == "emitter" and vis and a > 0:
                    emitters.append((op, m, a))
                objs.append(None)
                continue
            st = {"vis": vis and a > 0, "m": m.reshape(-1).tolist(),
                  "cast": op.get("cast_shadow") is not False, "recv": op.get("receive_shadow") is not False, "op": a,
                  "wire": bool(op.get("wireframe")),
                  **LP.of(S.eval_object(self.templates[i], t, self.values)[0] if kind == "instances" else op)}
            if kind == "model":
                st.update(tint=S.color_lin(op["tint"]) if op.get("tint") else None,
                          metal=float(op.get("metalness", 1)), rough=float(op.get("roughness", 1)),
                          ct=S.clip_time(op, t, self.period(i, op.get("animation"), durations[i])))
                if op.get("animation2"):
                    st.update(ct2=S.clip_time(op, t, self.period(i, op.get("animation2"), durations2[i]), True),
                              mix=min(max(float(op.get("animation_mix") or 0), 0.0), 1.0))
                if i in self.info:
                    ps = P.state(self.info[i], op.get("parts") or [], float(op.get("explode") or 0), self.fits[i])
                    self.cur["parts"][i] = ps
                    if ps["rel"] or ps["mat"]:
                        st["parts"] = {"rel": ps["rel"], "mat": ps["mat"]}
                    if i in self.timed:
                        self.own_time(i, op, st)
                if i in self.looks:
                    lv = self.model_looks(i, op)
                    st["toon"] = {k: lv[k][1] for k in self.looks[i] if k in lv}
            else:
                mp = op if kind == "primitive" else S.eval_object(self.templates[i], t, self.values)[0]
                st.update(color=S.color_lin(mp.get("color")), metal=float(mp.get("metalness", 0)),
                          rough=float(mp.get("roughness", 0.5)), emissive=S.color_lin(mp.get("emissive"), "#000000"),
                          ei=float(mp.get("emissive_intensity", 1)), ns=float(mp.get("normal_scale", 1)),
                          trans=float(mp.get("transmission") or 0), ior=float(mp.get("ior", 1.5)),
                          thick=float(mp.get("thickness") or 0), finish=S.finish(mp))
                if i in self.looks:
                    st["toon"] = TN.primitive(mp, self.outlined[i])[1]
                if i in self.video:
                    st["vf"] = S.video_index(op, t, self.video[i])
                if i in self.dyn:
                    key = geo_key(op)
                    if key != self.dyn[i][0] or not self.dyn[i][2:]:
                        g = self.geometry(op, self.dyn[i][1])
                        self.dyn[i] = (key, self.dyn[i][1], g)
                    st["geo"] = {"key": key}
                    if upload and self.sent.get(i) != key:
                        st["geo"]["data"] = {k: _b64(v) for k, v in self.dyn[i][2].items()}
                        self.sent[i] = key
                if kind == "instances":
                    st["op"] *= S.opacity(mp, {})
                    moving = op.get("wave_amplitude") or op.get("spin")
                    st["inst"] = {**{k: op[k] for k in INSTANCE_KEYS if k in op}, "t": t if moving else 0.0,
                                  "tmpl": S.place(mp, {}).reshape(-1).tolist()}
            objs.append(st)
        cp, ctr = cams[S.camera_index(p, len(cams))] if cams else (S.kind_defaults("object3d", "camera"), {})
        aa = 2 if p.get("antialias", True) else 1
        k = max(1, int(round(aa * float(p.get("supersample", 1) or 1))))
        bg, under = [0.0] * 4, [0.0] * 4
        if p.get("background"):
            c = S.parse_color(p["background"])
            if c:
                bg = [c[0] / 255 * c[3], c[1] / 255 * c[3], c[2] / 255 * c[3], c[3]]
                if self.form == "open":
                    bg = [x * c[3] for x in untoned(tuple(S.color_lin(p["background"])), p.get("tone_mapping", "neutral"))] + [c[3]]
                under = [x * c[3] for x in S.color_lin(p["background"])] + [c[3]]
        self.lattice = 5 if cp.get("projection") == "fisheye" else 2
        lit = S.lights(lights, shadows, t)
        cam, air = S.camera(cp, ctr, t, w / max(h, 1)), S.air(p, lit["lights"])
        rows = [self.sprites(op, t, m, a, cam, w * k, h * k, k, (air or {}).get("fog")) for op, m, a in emitters]
        parts = _b64(np.concatenate([np.zeros((0, 12), np.float32), *rows])) \
            if any(o.get("kind") == "emitter" for o in self.objects) else None
        return {"objects": objs, "camera": cam, "lights": lit, "air": air, "ao": S.ao(p), "particles": parts,
                "bloom": S.bloom(p),
                "shadows": shadows, "skin_shadow": p.get("ray_traced_shadows") or "auto",
                "post": {"k": k, "tone": "open" if self.form == "open" else p.get("tone_mapping", "neutral"), "exposure": float(p.get("exposure", 1)),
                         "deep": bool(self.form),
                         "background": bg, "under": under}}

    def frame(self, t: float, w: int, h: int, shadows_off: list[int] | None = None) -> np.ndarray:
        def build():
            args = {"state": self.state(max(t, 0.0), w, h), "w": w, "h": h}
            if shadows_off is not None:
                args["shadows_off"] = list(shadows_off)
            return args
        res, img = self._call("frame", build, (h, 2 * w if self.form else w))
        self.warnings += [x for x in res.get("warnings") or [] if x not in self.warnings]
        return img.reshape(-1).view(np.float16).reshape(h, w, 4) if self.form else img

    def linear(self, t: float, w: int, h: int) -> np.ndarray:
        params, form = self.params, self.form
        try:
            self.params, self.form = {**params, "background": "", "exposure": 1.0}, "open"
            img = self.frame(t, w, h).astype(np.float32)
        finally:
            self.params, self.form = params, form
        return S.linear(img[..., :3] / np.maximum(img[..., 3:], 1 / 255))

    def light(self, t: float, w: int, h: int, i: int) -> np.ndarray:
        _, buf = self._call("light", lambda: {"state": self.state(max(t, 0.0), w, h), "w": w, "h": h, "light": i},
                            (h, w * 3))
        return buf.reshape(-1).view(np.float32).reshape(h, w, 3).copy()

    def passes(self, t: float, w: int, h: int, names=PASS_NAMES, normal_space: str = "world") -> dict:
        names = [n for n in names if n in PASS_BYTES]
        units = -(-sum(PASS_BYTES[n] for n in names) // 4)
        box = {}

        def build():
            box["st"] = self.state(max(t, 0.0), w, h)
            return {"state": box["st"], "w": w, "h": h, "names": names}
        res, buf = self._call("passes", build, (h, w * units))
        st = box["st"]
        flat = buf.reshape(-1)
        out = {}
        for name, m in res["passes"].items():
            n = int(np.prod(m["shape"])) * np.dtype(m["dtype"]).itemsize
            out[name] = flat[m["offset"]:m["offset"] + n].view(m["dtype"]).reshape(m["shape"]).copy()
        if "normal" in out and normal_space == "view":
            R = np.asarray(st["camera"]["matrix"]).reshape(4, 4)[:3, :3]
            out["normal"] = (out["normal"] @ R).astype(np.float32)
        return out
