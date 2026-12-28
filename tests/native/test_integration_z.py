import numpy as np
import pytest

pytestmark = pytest.mark.native_only


def particles_comp(sprite: str) -> dict:
    return {"v": 1, "kind": "composition", "canvas": {"width": 640, "height": 360, "fps": 30, "duration": 3,
                                                      "background": "#000000"}, "params": {}, "layers": [
        {"v": 1, "kind": "particles", "params": {"rate": 3000, "lifetime": 1.5, "lifetime_var": 0.2,
                                                 "turbulence": 0.08, "turbulence_scale": 0.15, "turbulence_speed": 0.7,
                                                 "sprite": sprite, "emitter": "box", "emitter_width": 0.8,
                                                 "emitter_height": 0.6, "speed": 0.1, "size": 0.012, "seed": 7},
         "chain": []}]}


def moved(rows: np.ndarray, turb: tuple) -> np.ndarray:
    from code2video.render.native.kinds.particles_sim import fbm
    px, k, z, seed = turb
    back = np.where(rows[:, 10] == 3, (rows[:, 2] - rows[:, 3]) / 2, 0)
    x, y = (rows[:, 0] + np.cos(rows[:, 8]) * back) * k, (rows[:, 1] + np.sin(rows[:, 8]) * back) * k
    out = rows[:, :11].copy()
    ramp = px * (1 - np.exp(-3 * rows[:, 11]))
    out[:, 0] += ramp * fbm(seed + 101, x + z, y)
    out[:, 1] += ramp * fbm(seed + 202, x, y + z)
    return out


@pytest.mark.parametrize("sprite", ["glow", "streak", "dot"])
def test_gpu_turbulence_matches_numpy(sprite, monkeypatch):
    from code2video.render import render_frames
    from code2video.render.native.kinds import load_all
    load_all()
    from code2video.render.native.kinds import particles as P
    out, render = {}, P.render

    def in_numpy(parts, W, H, blend, sprite_path=None, turb=None):
        return render(moved(parts, turb), W, H, blend, sprite_path)
    for gpu in (False, True):
        monkeypatch.setattr(P, "render", render if gpu else in_numpy)
        out[gpu] = render_frames(particles_comp(sprite), [0.7, 2.1], backend="native").images
    for a, b in zip(out[False], out[True]):
        d = np.abs(a.astype(int) - b.astype(int)).max(-1)
        assert d.mean() < 0.05 and (d > 8).mean() < 2e-4, (sprite, d.mean(), (d > 8).mean())
