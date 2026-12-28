from __future__ import annotations

import math

import numpy as np

from . import lens

SOFT_RAYS = 16
RAY_CHUNK = 1 << 21


class SkinShadow:
    def __init__(self, desc: dict):
        from ..raycast import api
        from .rc_scene import RCScene
        self.A = api()
        self.rc = RCScene(desc, colours=False)

    def visibility(self, state: dict, z: np.ndarray, k: int, lights: list[int]) -> list[np.ndarray]:
        import torch
        from .rc_scene import occlusion_fn
        A, dev = self.A, self.A.device
        objs = [None if o is None else {**o, "vis": o["vis"] and o["cast"]} for o in state["objects"]]
        soup = self.rc.assemble({**state, "objects": objs})
        H, W = z.shape
        out = []
        if soup is None:
            return [np.full((H, W), 255, np.uint8) for _ in lights]
        cam = state["camera"]
        m = np.asarray(cam["matrix"], np.float64).reshape(4, 4)
        T = lambda v: torch.tensor(v, dtype=torch.float32, device=dev)  # noqa: E731
        eye, f, r, u = T(m[:3, 3]), T(-m[:3, 2]), T(m[:3, 0]), T(m[:3, 1])
        zt = torch.from_numpy(z).to(dev).reshape(-1)
        pix = torch.nonzero(zt > 0).reshape(-1)
        o, d, _, cos = lens.rays(A, cam, (eye, f, r, u), H, W, pix)
        zz = zt[pix]
        P = o + d * (zz / cos)[:, None]
        P = P - d * (1e-3 * zz + 1e-4)[:, None]
        bvh = soup["bvh"]
        occluded = occlusion_fn(A, soup) if any(s.get("blend") or s["alpha_mode"] == "MASK"
                                                 for s in soup["slots"]) else None
        px = torch.stack([pix % W, pix // W], -1).float()
        phi = torch.frac(52.9829189 * torch.frac(px @ T([0.06711056, 0.00583715]))) * 6.2831853
        for i in lights:
            L = state["lights"]["lights"][i]
            pos, tgt = T(L["position"]), T(L["target"])
            if L["type"] == "directional":
                dirs = torch.nn.functional.normalize(pos - tgt, dim=-1).expand_as(P).contiguous()
                tmax = torch.full((P.shape[0],), 1e30, device=dev)
            else:
                v = pos[None] - P
                dist = v.norm(dim=-1).clamp_min(1e-6)
                dirs = v / dist[:, None]
                tmax = dist - 1e-3
            rad = L.get("radius", 0.0)
            n = SOFT_RAYS if rad > 0 else 1
            if rad > 0:
                side = torch.where(dirs[:, 1:2].abs() < 0.9, T([0.0, 1.0, 0.0]), T([1.0, 0.0, 0.0]))
                e1 = torch.nn.functional.normalize(torch.cross(dirs, side, dim=-1), dim=-1)
                e2 = torch.cross(dirs, e1, dim=-1)
            blocked = torch.zeros(P.shape[0], device=dev)
            for j in range(n):
                for s in range(0, P.shape[0], RAY_CHUNK):
                    q = slice(s, s + RAY_CHUNK)
                    dj, tj = dirs[q], tmax[q]
                    if rad > 0:
                        a = phi[q] + j * 2.39996323
                        off = (e1[q] * torch.cos(a)[:, None] + e2[q] * torch.sin(a)[:, None]) * ((j + 0.5) / n) ** 0.5
                        if L["type"] == "directional":
                            dj = torch.nn.functional.normalize(dj + off * math.tan(math.radians(rad) / 2), dim=-1)
                        else:
                            v = dj * dist[q, None] + off * rad
                            tj = v.norm(dim=-1) - 1e-3
                            dj = v / tj.clamp_min(1e-6)[:, None]
                    if occluded is not None:
                        blocked[q] += occluded(P[q], dj, 1e-4, tj)
                    else:
                        blocked[q] += A.any_hit(P[q], dj, soup["tri"], bvh, 1e-4, tj).float()
            blocked /= n
            if L["type"] == "spot":
                axis = torch.nn.functional.normalize(pos - tgt, dim=-1)
                blocked[(dirs * axis).sum(-1) <= math.cos(L["angle"])] = 0.0
            vis = torch.full((H * W,), 255, dtype=torch.uint8, device=dev)
            vis[pix] = ((1 - blocked) * 255 + 0.5).to(torch.uint8)
            out.append(vis.reshape(H, W).cpu().numpy())
        return out
