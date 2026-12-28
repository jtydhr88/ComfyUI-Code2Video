from __future__ import annotations


def _hash(p):
    import torch
    h = torch.sin((p * torch.tensor([12.9898, 78.233, 37.719], device=p.device)).sum(-1)) * 43758.5453
    return h - h.floor()


def _onb(n):
    import torch
    up = torch.where(n[:, 2:3].abs() < 0.999, torch.tensor([0.0, 0.0, 1.0], device=n.device).expand_as(n),
                     torch.tensor([1.0, 0.0, 0.0], device=n.device).expand_as(n))
    t = torch.nn.functional.normalize(torch.cross(up, n, dim=-1), dim=-1, eps=1e-6)
    return t, torch.cross(n, t, dim=-1)


def refract(d, fn, vn, bary, ior):
    import torch
    n = torch.nn.functional.normalize((bary[:, :, None] * vn).sum(1), dim=-1, eps=1e-6)
    n = torch.where(((n * d).sum(-1) > 0)[:, None], -n, n)
    eta = torch.where((fn * d).sum(-1) > 0, ior, 1 / ior)
    c = -(n * d).sum(-1)
    k = 1 - eta * eta * (1 - c * c)
    t = eta[:, None] * d + (eta * c - k.clamp_min(0).sqrt())[:, None] * n
    return torch.nn.functional.normalize(torch.where((k > 0)[:, None], t, d + 2 * c[:, None] * n), dim=-1, eps=1e-6)
