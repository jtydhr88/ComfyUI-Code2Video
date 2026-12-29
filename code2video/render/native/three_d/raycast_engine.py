from __future__ import annotations

import math

import numpy as np

from ..raycast import api, kitchen_warning
from . import finish, lens
from .client import PASS_NAMES, Scene3DLayer, out_of_memory
from .rc_env import EnvMap, Between
from .rc_post import blur_ao, bokeh, encode, tone
from .rc_scene import RCScene, hit_alpha, occlusion_fn
from .rc_vectors import _hash, _onb, refract
from .textures import sampler

MAX_LAYERS = 8
CHUNK = 1 << 22
WIRE = 1.5
RECT_GRID = 4
AO_RAYS = 16
SHADOW_RAYS = 16


class RaycastLayer(Scene3DLayer):
    undrawn = finish.COAT

    def __init__(self, params: dict, label: str, media_path, video_frames, values: dict, node_path: str):
        super().__init__(params, label, media_path, video_frames, values, node_path)
        self.warnings = [w for w in self.warnings if "drawn as 'pcf'" not in w]
        A = self.A = api()
        if not A.kitchen:
            self.warnings.append(kitchen_warning(label))
        try:
            self.rc = RCScene(self.desc)
        except (ValueError, MemoryError, RuntimeError) as e:
            raise self.fault(e) from None
        self.warnings += [w for w in self.rc.warnings if w not in self.warnings]
        self.loaded = {"durations": self.rc.durations, "durations2": self.rc.durations2}
        self.mip = sampler(A)
        self._env = {}

    def ensure(self) -> dict:
        return self.loaded

    def close(self) -> None:
        self.rc = self.mip = None
        self._env = {}

    def env(self, lights: dict):
        e = lights.get("env_map")
        if not e:
            return None
        srcs = next((it["env_maps"] for it in self.rc.items if it.get("kind") == "lights" and it.get("env_maps")), None)
        if srcs is None:
            return None
        keys = [(srcs[i], round(e["rotation"], 6)) for i in e["maps"]]
        self._env = {k: v for k, v in self._env.items() if k in keys}
        for k in keys:
            if k not in self._env:
                self._env[k] = EnvMap(k[0], e["rotation"], self.A.device)
        a, b = (self._env[k] for k in keys)
        return Between(a, b, e["blend"]) if e["blend"] > 0 else a

    def camera(self, cam: dict):
        import torch
        dev = self.A.device
        m = np.asarray(cam["matrix"], np.float64).reshape(4, 4)
        T = lambda v: torch.tensor(v, dtype=torch.float32, device=dev)  # noqa: E731
        return T(m[:3, 3]), T(-m[:3, 2]), T(m[:3, 0]), T(m[:3, 1])

    def core_lights(self, L: dict) -> list[dict]:
        out = []
        for x in L["lights"]:
            outer = math.degrees(x["angle"])
            out.append({"type": x["type"], "color": list(x["color"]), "intensity": float(x["intensity"]),
                        "position": list(x["position"]), "target": list(x["target"]), "range": float(x["range"]),
                        "inner_cone": outer * (1 - x["penumbra"]), "outer_cone": outer, "radius": x["radius"],
                        "cast_shadow": bool(x["cast_shadow"])})
        return out

    def rays(self, cam, eye, f, r, u, H, W, pix):
        o, d, cos, unit = lens.rays(self.A, cam, (eye, f, r, u), H, W, pix)
        return o + d * (cam["near"] / cos)[:, None], d, cos, unit

    def trace(self, soup, frame: dict, pix, shade: bool = True, out=None) -> dict:
        post = out
        import torch
        A, dev = self.A, self.A.device
        cam, eye, f, r, u, H, W = frame["cam"], *frame["basis"], frame["H"], frame["W"]
        o, d, cos, unit = self.rays(cam, eye, f, r, u, H, W, pix)
        n = pix.shape[0]
        far = (cam["far"] - cam["near"]) / cos
        out = {"rgb": torch.zeros((n, 3), device=dev), "trans": torch.ones(n, device=dev),
               "depth": torch.full((n,), float("inf"), device=dev), "face": torch.full((n,), -1, dtype=torch.long,
                                                                                     device=dev),
               "point": torch.zeros((n, 3), device=dev), "bary": torch.zeros((n, 3), device=dev), "d": d}
        travelled = torch.zeros(n, device=dev)
        act = torch.arange(n, device=dev)
        tri, lf = soup["tri"], soup["lf"]
        sior = torch.tensor([float(s["ior"]) for s in soup["slots"]], device=dev)
        bend = bool((sior > 0).any())
        wire_any = bool(soup["fwire"].any())
        for _ in range(MAX_LAYERS):
            if act.numel() == 0:
                break
            t, fh, hit = A.closest_hit(o[act], d[act], tri, soup["bvh"], 1e-4, float(far[act].max()), cull_backface=False)
            hit = hit & (t < far[act])
            act, t, fh = act[hit], t[hit], fh[hit]
            if act.numel() == 0:
                break
            da = d[act]
            P = o[act] + da * t[:, None]
            corners = tri[fh]
            bary = A.barycentric(P, corners)
            fn = torch.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0], dim=-1)
            skip = ((fn * da).sum(-1) > 0) & ~soup["fdouble"][fh]
            alpha, discard = hit_alpha(A, soup, fh, bary)
            skip = skip | discard
            nb = None
            if wire_any or shade:
                nrays = [self.rays(cam, eye, f, r, u, H, W, q)[:2] for q in A.quad_neighbour_pixels(pix[act], H, W)]
                nb = A.neighbour_barycentrics(corners, nrays)
            if wire_any:
                w = soup["fwire"][fh]
                if bool(w.any()):
                    grad = sum((b - bary).abs() for b in nb).clamp_min(1e-9)
                    edge = (bary / grad).amin(-1) < WIRE * frame["k"] / 2
                    skip = skip | (w & ~edge)
            keep = ~skip
            ka = act[keep]
            if ka.numel():
                a = alpha[keep]
                if shade:
                    c = self.shade(soup, frame, fh[keep], bary[keep], P[keep], da[keep], [b[keep] for b in nb])
                    cat = torch.tensor([bool(s.get("catcher")) for s in soup["slots"]], device=dev)[
                        soup["fslot"][fh[keep]]]
                    if bool(cat.any()):
                        fk, pk = fh[keep][cat], P[keep][cat]
                        nv = torch.nn.functional.normalize((bary[keep][cat][:, :, None] * soup["vn"][lf[fk]]).sum(1),
                                                           dim=-1, eps=1e-6)
                        a = a.clone()
                        a[cat] = a[cat] * self.shadow_fraction(soup, frame, fk, pk, nv)
                        c[cat] = 0.0
                    fog = frame.get("fog")
                    if fog is not None:
                        z = P[keep] - eye
                        z = z.norm(dim=-1) if cam["circle"] is not None else (z * f).sum(-1)
                        k = ((z - fog["near"]) / max(fog["far"] - fog["near"], 1e-5)).clamp(0, 1)[:, None]
                        c = c * (1 - k) + torch.tensor(fog["color"], device=dev) * k
                    if post is not None:
                        c = post(c)
                    out["rgb"][ka] += (out["trans"][ka] * a)[:, None] * c
                first = torch.isinf(out["depth"][ka]) & (a >= 0.5)
                fa = ka[first]
                out["depth"][fa] = cam["near"] * (unit[fa] / cos[fa]) + (travelled[fa] + t[keep][first]) * unit[fa]
                out["face"][fa] = fh[keep][first]
                out["point"][fa] = P[keep][first]
                out["bary"][fa] = bary[keep][first]
                out["trans"][ka] = out["trans"][ka] * (1 - a)
            go = skip | (out["trans"][act] > 1e-3)
            if bend:
                eta = sior[soup["fslot"][fh]]
                rf = (eta > 0) & ~discard
                if bool(rf.any()):
                    d[act[rf]] = refract(da[rf], fn[rf], soup["vn"][lf[fh[rf]]], bary[rf], eta[rf])
            o[act] = P
            far[act] = far[act] - t
            travelled[act] = travelled[act] + t
            act = act[go]
        if act.numel():
            t, _, hit = A.closest_hit(o[act], d[act], tri, soup["bvh"], 1e-4, float(far[act].max()), cull_backface=False)
            if bool((hit & (t < far[act])).any()):
                w = f"{self.label}: more than {MAX_LAYERS} surfaces behind one another (hidden back sides counted): raycast " \
                    f"draws the first {MAX_LAYERS}; use engine pygfx, or fewer transparent layers"
                if w not in self.warnings:
                    self.warnings.append(w)
        return out

    def surface(self, slots, ids, uv, uv_grad) -> list:
        import torch
        order = torch.argsort(ids)
        uv, uv_grad = uv[order], [g[order] for g in uv_grad]
        rows, a = [], 0
        for slot, n in zip(slots, torch.bincount(ids, minlength=len(slots)).tolist()):
            if n:
                q = slice(a, a + n)
                rows.append(self.A.material_surface([slot], torch.zeros_like(ids[q]), uv[q], ids.device,
                                                    sampler=self.mip, uv_grad=[g[q] for g in uv_grad]))
                a += n
        back = torch.empty_like(order)
        back[order] = torch.arange(order.shape[0], device=order.device)
        return [torch.cat(x)[back] for x in zip(*rows)]

    def shade(self, soup, frame, fh, bary, P, d, nb):
        import torch
        A, dev = self.A, self.A.device
        lf = soup["lf"]

        def interp(attr, b):
            return (b[:, :, None] * attr[lf[fh]]).sum(1)
        uvh = interp(soup["uv"], bary)
        uv_grad = [interp(soup["uv"], b) - uvh for b in nb]
        albedo, unlit, emission, metal, rough, tnorm, occl = self.surface(
            soup["slots"], soup["fslot"][fh], uvh, uv_grad)
        if soup["col"] is not None:
            albedo = albedo * interp(soup["col"], bary)
        unit = lambda b: torch.nn.functional.normalize(interp(soup["vn"], b), dim=-1, eps=1e-6)  # noqa: E731
        geometric = unit(bary)
        facing = torch.where((geometric * d).sum(-1, keepdim=True) > 0, -1.0, 1.0)
        geometric = geometric * facing
        normal = geometric
        if any(s.get("normal_map") is not None for s in soup["slots"]):
            T, B = A.derivative_tangent_frame(soup["lv"], lf, soup["uv"], fh, geometric)
            normal = torch.nn.functional.normalize(T * facing * tnorm[:, 0:1] + B * facing * tnorm[:, 1:2]
                                                   + geometric * tnorm[:, 2:3], dim=-1, eps=1e-6)
        view = -d
        groughness = A.geometry_roughness(lambda b: unit(b) * facing, geometric, nb, frame["view_basis"])
        surf = A.PhysicalSurface(albedo, metal, rough, normal, view, groughness)
        L = frame["lights"]
        irr = frame["amb"] + normal @ frame["hemi"].T
        env = frame["env"]
        if env is not None:
            irr = irr + env.irradiance(normal) * frame["env_i"]
        rad = surf.ambient(irr.clamp_min(0), occl)
        if env is not None:
            refl = torch.nn.functional.normalize(2 * (normal * view).sum(-1, keepdim=True) * normal - view, dim=-1)
            refl = torch.nn.functional.normalize(refl + (normal - refl) * (surf.roughness ** 4)[:, None], dim=-1)
            lod = torch.log2((surf.roughness ** 2 * env.levels[0].shape[-1]).clamp_min(1))
            dfg = A.sample_dfg(surf.roughness, (normal * view).sum(-1).clamp(0, 1))
            spec = surf.f0 * dfg[:, 0:1] + dfg[:, 1:2]
            rad = rad + env.sample(refl, lod) * frame["env_i"] * spec * surf.multi_scattering
        recv = soup["frecv"][fh]
        cast = frame["casters"]
        geometric = geometric * nearness(frame, P)
        for light in L:
            if light["cast_shadow"] and not bool(recv.all()):
                parts = torch.zeros_like(rad)
                for sel, lt in ((recv, light), (~recv, {**light, "cast_shadow": False})):
                    if bool(sel.any()):
                        parts[sel] = surf_direct(A, surf, sel, lt, P[sel], normal[sel], geometric[sel], cast, dev)
                rad = rad + parts
            else:
                rad = rad + surf.direct(*A.light_contribution(light, P, normal, cast["tri"], cast["bvh"], dev,
                                                              SHADOW_RAYS, geometric_normal=geometric))
        for rect in frame["rects"]:
            rad = rad + self.rect(surf, rect, P, normal)
        return torch.where(unlit[:, None], albedo, rad + emission)

    def rect(self, surf, rect: dict, P, N):
        import copy
        import torch
        dev = P.device
        c, ex, ey = (torch.tensor(rect[k], dtype=torch.float32, device=dev) for k in ("center", "ex", "ey"))
        rad = torch.tensor(rect["radiance"], dtype=torch.float32, device=dev)
        ln = torch.nn.functional.normalize(torch.cross(ex, ey, dim=-1), dim=-1)
        lx, ly = float(ex.norm()), float(ey.norm())
        area = 4 * lx * ly / RECT_GRID ** 2
        ff = torch.zeros(P.shape[0], device=dev)
        g = (torch.arange(RECT_GRID, device=dev) + 0.5) / RECT_GRID * 2 - 1
        for sx in g:
            for sy in g:
                v = c + ex * sx + ey * sy - P
                dist2 = (v * v).sum(-1).clamp_min(1e-8)
                Ld = v / dist2.sqrt()[:, None]
                ff = ff + (-(Ld * ln).sum(-1)).clamp_min(0) * (N * Ld).sum(-1).clamp_min(0) * area / dist2
        E = rad[None] * ff[:, None]
        V = surf.V
        r = 2 * (N * V).sum(-1, keepdim=True) * N - V
        den = (r * ln).sum(-1, keepdim=True)
        tp = ((c - P) * ln).sum(-1, keepdim=True) / torch.where(den.abs() > 1e-5, den, torch.ones_like(den))
        hit = torch.where(den.abs() > 1e-5, P + r * tp.clamp_min(0), c.expand_as(P))
        ux, uy = ex / lx, ey / ly
        q = c + ux * ((hit - c) @ ux).clamp(-lx, lx)[:, None] + uy * ((hit - c) @ uy).clamp(-ly, ly)[:, None]
        dq = q - P
        dist = dq.norm(dim=-1).clamp_min(1e-3)
        alpha = (surf.roughness ** 2).clamp_min(0.002)
        a2 = (alpha + math.sqrt(lx * ly) / (2 * dist)).clamp(0, 1)
        spec = copy.copy(surf)
        spec.diffuse = torch.zeros_like(surf.diffuse)
        spec.roughness = a2.sqrt()
        specular = spec.direct(E, dq / dist[:, None]) * ((alpha / a2) ** 2)[:, None]
        return E * surf.diffuse + specular

    def setup(self, t: float, w: int, h: int, k: int, shadows: bool | None = None) -> tuple:
        import torch
        params = self.params if shadows is None else {**self.params, "shadows": "pcf" if shadows else "off"}
        keep, self.params = self.params, params
        try:
            st = self.state(max(t, 0.0), w, h)
        finally:
            self.params = keep
        soup = self.rc.assemble(st)
        cam = st["camera"]
        eye, f, r, u = self.camera(cam)
        L = st["lights"]
        dev = self.A.device
        frame = {"cam": cam, "basis": (eye, f, r, u), "H": h * k, "W": w * k, "k": k, "state": st,
                 "view_basis": torch.stack([r, u, f]), "lights": self.core_lights(L), "rects": L.get("rects") or [],
                 "amb": torch.tensor(L["ambient"], dtype=torch.float32, device=dev),
                 "hemi": torch.tensor(L["hemi"], dtype=torch.float32, device=dev).reshape(3, 3),
                 "env": self.env(L), "env_i": float((L.get("env_map") or {}).get("intensity", 1.0)),
                 "fog": (st.get("air") or {}).get("fog")}
        if (st.get("air") or {}).get("volumes"):
            w = f"{self.label}: volumetric spot light cones are drawn by the pygfx engine, not by raycast"
            if w not in self.warnings:
                self.warnings.append(w)
        if st.get("particles") or st.get("bloom"):
            w = f"{self.label}: particle emitters and bloom are drawn by the pygfx engine, not by raycast"
            if w not in self.warnings:
                self.warnings.append(w)
        if any(o and o.get("toon") for o in st["objects"]):
            w = f"{self.label}: toon and unlit shading, outlines and the blend option are drawn by the pygfx engine; " \
                "raycast draws those materials as the file or the standard material says"
            if w not in self.warnings:
                self.warnings.append(w)
        if soup is not None and any(x.get("glass") for x in soup["slots"]):
            w = f"{self.label}: glass (transmission) is drawn as plain transparency by raycast, without the reflections"
            if w not in self.warnings:
                self.warnings.append(w)
        if soup is not None:
            cast = soup["casters"]
            if any(s.get("blend") or s["alpha_mode"] == "MASK" for s in soup["slots"]):
                cast = {**cast, "bvh": {**cast["bvh"], "occlusion": occlusion_fn(self.A, soup)}}
            frame["casters"] = cast
        return st, soup, frame

    def frame(self, t: float, w: int, h: int) -> np.ndarray:
        try:
            return self.drawn(t, w, h)
        except (MemoryError, RuntimeError) as e:
            raise (self.fault(e) if out_of_memory(e) else e) from None

    def drawn(self, t: float, w: int, h: int) -> np.ndarray:
        import torch
        p = self.params
        aa = 2 if p.get("antialias", True) else 1
        k = max(1, int(round(aa * float(p.get("supersample", 1) or 1))))
        st, soup, fr = self.setup(t, w, h, k)
        H, W = h * k, w * k
        dev = self.A.device
        rgb = torch.zeros((H * W, 3), device=dev)
        alpha = torch.zeros(H * W, device=dev)
        depth = torch.full((H * W,), float("inf"), device=dev)
        env = fr["env"] if (st["lights"].get("env_map") or {}).get("background") else None
        post = st["post"]
        dof, ao = st["camera"].get("dof"), st.get("ao")
        linear, top = dof or ao, math.inf if post["tone"] == "open" else 1.0
        out = None if linear else (lambda c: encode(tone(c, post["tone"], post["exposure"]), top))
        occ = torch.zeros(H * W, device=dev) if ao else None
        with torch.no_grad():
            for s in range(0, H * W, CHUNK):
                pix = torch.arange(s, min(s + CHUNK, H * W), device=dev)
                if soup is not None:
                    tr = self.trace(soup, fr, pix, out=out)
                    rgb[pix], alpha[pix], depth[pix] = tr["rgb"], 1 - tr["trans"], tr["depth"]
                    dirs = tr["d"]
                    ok = tr["face"] >= 0
                    if ao and bool(ok.any()):
                        pk, fh = pix[ok], tr["face"][ok]
                        nv = torch.nn.functional.normalize((tr["bary"][ok][:, :, None] * soup["vn"][soup["lf"][fh]])
                                                           .sum(1), dim=-1, eps=1e-6)
                        nv = torch.where((nv * dirs[ok]).sum(-1, keepdim=True) > 0, -nv, nv)
                        occ[pk] = self.occlusion(soup, tr["point"][ok], nv, ao["radius"])
                else:
                    dirs = self.rays(fr["cam"], *fr["basis"], H, W, pix)[1]
                if env is not None:
                    rest = 1 - alpha[pix]
                    e = env.sample(dirs)
                    rgb[pix] = rgb[pix] + (e if linear else encode(e, top)) * rest[:, None]
                    alpha[pix] = 1.0
            if ao:
                o = blur_ao(occ.reshape(H, W), depth.reshape(H, W), ao["radius"]).reshape(-1) * ao["strength"]
                rgb = rgb * (1 - o)[:, None]
                alpha = alpha + (1 - alpha) * o
            img = torch.cat([rgb, alpha[:, None]], -1).reshape(H, W, 4)
            if linear:
                if dof:
                    under = torch.tensor(post["under"], dtype=torch.float32, device=dev)
                    img = img + under * (1 - img[..., 3:4])
                    img = bokeh(img, depth.reshape(H, W), dof, st["camera"])
                a = img[..., 3:4]
                c = img[..., :3] / a.clamp_min(1e-12)
                toned = tone(c, post["tone"], post["exposure"])
                if not dof:
                    toned = torch.where(torch.isinf(depth.reshape(H, W, 1)), c, toned)
                img = torch.cat([torch.where(a > 0, encode(toned, top) * a, 0), a], -1)
            if st["camera"]["circle"] is not None:
                img = lens.masked(img, st["camera"])
            if k > 1:
                img = torch.nn.functional.avg_pool2d(img.permute(2, 0, 1)[None], k)[0].permute(1, 2, 0)
            bg = torch.tensor(post["background"], dtype=torch.float32, device=dev)
            img = img + bg * (1 - img[..., 3:4])
            if self.form:
                return img.clamp_min(0).half().cpu().numpy()
            return (img.clamp(0, 1) * 255 + 0.5).to(torch.uint8).cpu().numpy()

    def passes(self, t: float, w: int, h: int, names=PASS_NAMES, normal_space: str = "world",
               ao_radius: float = 1.0) -> dict:
        import torch
        names = list(names)
        st, soup, fr = self.setup(t, w, h, 1, shadows=True if "shadow" in names else None)
        dev = self.A.device
        out = {}
        n = h * w
        depth = torch.full((n,), float("inf"), device=dev)
        normal = torch.zeros((n, 3), device=dev)
        oid = torch.full((n,), -1, dtype=torch.long, device=dev)
        ao = torch.ones(n, device=dev)
        shadow = torch.zeros(n, device=dev)
        with torch.no_grad():
            for s in range(0, n, CHUNK):
                pix = torch.arange(s, min(s + CHUNK, n), device=dev)
                if soup is None:
                    break
                tr = self.trace(soup, fr, pix, shade=False)
                depth[pix] = tr["depth"]
                ok = tr["face"] >= 0
                if not bool(ok.any()):
                    continue
                pk, fh, bary = pix[ok], tr["face"][ok], tr["bary"][ok]
                nv = torch.nn.functional.normalize((bary[:, :, None] * soup["vn"][soup["lf"][fh]]).sum(1), dim=-1,
                                                   eps=1e-6)
                nv = torch.where((nv * tr["d"][ok]).sum(-1, keepdim=True) > 0, -nv, nv)
                normal[pk] = nv
                oid[pk] = soup["fobj"][fh]
                P = tr["point"][ok]
                if "ao" in names:
                    ao[pk] = 1 - self.occlusion(soup, P, nv, ao_radius)
                if "shadow" in names:
                    shadow[pk] = self.shadow_fraction(soup, fr, fh, P, nv)
        if st["camera"]["circle"] is not None:
            y, x = torch.meshgrid(torch.arange(h, device=dev) + 0.5, torch.arange(w, device=dev) + 0.5, indexing="ij")
            dark = (torch.hypot(x - w / 2, y - h / 2) > lens.reach(st["camera"]) * h).reshape(-1)
            for a, v in ((depth, float("inf")), (normal, 0), (oid, -1), (ao, 1), (shadow, 0)):
                a[dark] = v
        if "depth" in names:
            out["depth"] = depth.reshape(h, w).cpu().numpy().astype(np.float32)
        if "normal" in names:
            nrm = normal.reshape(h, w, 3).cpu().numpy().astype(np.float32)
            if normal_space == "view":
                R = np.asarray(st["camera"]["matrix"]).reshape(4, 4)[:3, :3]
                nrm = (nrm @ R).astype(np.float32)
            out["normal"] = nrm
        if "object_id" in names:
            out["object_id"] = oid.reshape(h, w).cpu().numpy().astype(np.int32)
        if "ao" in names:
            out["ao"] = ao.reshape(h, w).cpu().numpy().astype(np.float32)
        if "shadow" in names:
            out["shadow"] = shadow.reshape(h, w).cpu().numpy().astype(np.float32)
        return out

    def occlusion(self, soup, P, N, radius: float):
        import torch
        A = self.A
        t1, t2 = _onb(N)
        phi = _hash(P) * 2 * math.pi
        hits = torch.zeros(P.shape[0], device=P.device)
        o = P + N * 1e-3
        for i in range(AO_RAYS):
            rr = math.sqrt((i + 0.5) / AO_RAYS)
            a = phi + i * 2.399963229728653
            x, y = rr * torch.cos(a), rr * torch.sin(a)
            z = (1 - rr * rr) ** 0.5
            dirs = t1 * x[:, None] + t2 * y[:, None] + N * z
            hits += A.any_hit(o, dirs, soup["tri"], soup["bvh"], 1e-4, float(radius)).float()
        return hits / AO_RAYS

    def shadow_fraction(self, soup, fr, fh, P, N):
        import torch
        A, dev = self.A, self.A.device
        lit = torch.zeros(P.shape[0], device=dev)
        full = torch.zeros(P.shape[0], device=dev)
        cast = fr["casters"]
        lum = torch.tensor([0.2126, 0.7152, 0.0722], device=dev)
        for light in fr["lights"]:
            if not light["cast_shadow"]:
                continue
            irr, _ = A.light_contribution(light, P, N, cast["tri"], cast["bvh"], dev, SHADOW_RAYS,
                                          geometric_normal=N * nearness(fr, P))
            irr0, _ = A.light_contribution({**light, "cast_shadow": False}, P, N, cast["tri"], cast["bvh"], dev, 1)
            lit += irr @ lum
            full += irr0 @ lum
        recv = soup["frecv"][fh]
        return torch.where((full > 0) & recv, 1 - lit / full.clamp_min(1e-12), torch.zeros_like(full)).clamp(0, 1)


def nearness(frame, P):
    return (P - frame["basis"][0]).norm(dim=-1, keepdim=True).clamp(max=1)


def surf_direct(A, surf, sel, light, P, N, G, cast, dev):
    import copy
    sub = copy.copy(surf)
    for k in ("N", "V", "roughness", "diffuse", "f0", "multi_scattering", "ambient_diffuse"):
        setattr(sub, k, getattr(surf, k)[sel])
    return sub.direct(*A.light_contribution(light, P, N, cast["tri"], cast["bvh"], dev, SHADOW_RAYS,
                                            geometric_normal=G))
