import numpy as np

from code2video.render import check_determinism, render_frames
from code2video.schema.build import entry, layer
from tests.scene_3d import H, W, bbox, cam, frames, lit, near, obj, scene

BOTH_BACKENDS = True


def embers(**kw):
    return obj("emitter", **{"shape": "box", "extent": [5, 0.1, 0.3], "position": [0, -1.2, 0], "rate": 200,
                             "prewarm": 4, "lifetime": 3, "velocity": [0, 0.8, 0], "spread": 20, "size": 0.08,
                             "color": "#ffa040", "intensity": 4, **kw})


def test_emitter_particles_hide_behind_surfaces():
    wall = obj("primitive", shape="plane", size=[1.4, 3, 1], color="#404040", material="basic")
    plain, behind, front = (frames(scene(wall, *e, cam()), [1.0])[0] for e in ((), (embers(position=[0, -1.2, -1]),),
                                                                             (embers(position=[0, -1.2, 1]),)))
    inner = (slice(30, 150), slice(135, 185))
    assert np.abs(behind[inner][..., :3].astype(int) - plain[inner][..., :3]).max() <= 3, "hidden by the wall"
    assert (front[inner][..., :3].astype(int) - plain[inner][..., :3] > 60).any(-1).sum() > 40, "drawn in front of it"
    assert lit(behind[:, :110]).sum() > 40, "seen beside the wall"


def test_emitter_frames_are_a_function_of_time():
    comp = scene(obj("primitive", size=[1, 1, 1], color="#808080"), embers(turbulence=0.4, flicker=0.6, size_end=0.02,
                                                                          color_end="#ff2000"), cam(), duration=2)
    assert lit(frames(comp, [0])[0]).sum() > 40, "prewarm fills the air at the start"
    alone = frames(comp, [1.5])[0]
    assert np.array_equal(alone, frames(comp, [0.0, 0.5, 1.0, 1.5])[-1])
    assert np.array_equal(alone, frames(comp, [1.9, 0.2, 1.5])[-1])
    rep = check_determinism(comp)
    assert rep["mismatches"] == [], rep


def test_emitter_time_offset_continues_the_field():
    shifted = frames(scene(embers(turbulence=0.4, flicker=0.6, time_offset=1.5), cam()), [0])[0]
    later = frames(scene(embers(turbulence=0.4, flicker=0.6), cam()), [1.5])[0]
    assert lit(later).sum() > 40 and np.array_equal(shifted, later)


def test_emitter_name_is_an_anchor():
    sparks = embers(name="sparks", position=[1.2, 0, 0], extent=[0.6, 0.6, 0.6], rate=20)
    ref = lambda m: {"v": 1, "kind": "ref", "params": {"layer": "s", "measure": m, "anchor": "sparks"}}  # noqa: E731
    c = scene(sparks, cam(), tone_mapping="none")
    c["layers"][-1]["id"] = "s"
    c["layers"].append(layer("shape", {"shape": "ellipse", "width": 0.03, "height": 0.05, "fill": "#00ff00"},
                             chain=[entry("transform", {"x": ref("x"), "y": ref("y")})]))
    dot = bbox(near(frames(c, [0.5])[0], (0, 255, 0), 60))
    assert dot and abs((dot[0] + dot[2]) / 2 - (W / 2 + 1.2 * 49.4)) < 4 and abs((dot[1] + dot[3]) / 2 - H / 2) < 4


def test_emitter_min_size_keeps_far_embers_glowing():
    def two(**kw):
        p = {"extent": [0.3, 0.3, 0.3], "velocity": [0, 0, 0], "rate": 5, "prewarm": 3, "lifetime": 4, "size": 0.01,
             "size_var": 0, "color": "#ff8a2a", "intensity": 3, "fade_in": 0, "fade_out": 0, **kw}
        return [embers(**p, position=[-0.25, 0, 4]), embers(**p, seed=2, position=[2.5, 0, -10])]
    plain, kept = (frames(scene(*two(**kw), cam(), w=640, h=360, tone_mapping="neutral", bloom=1.5, bloom_radius=0.02),
                          [1.0])[0][..., :3].astype(int) for kw in ({}, {"min_size": 0.005}))
    near_half, far = (slice(None), slice(0, 300)), (slice(100, 260), slice(380, 520))
    assert np.abs(plain[near_half] - kept[near_half]).max() <= 3, "embers at 1 m larger than the minimum are unchanged"
    assert plain[far][..., 0].max() < 120 and kept[far][..., 0].max() > 200, "at 15 m they stay bright points"
    assert 0 < (kept[far][..., 0] > 100).sum() < 20 * 8, "20 small points, not enlarged discs"


def test_defocused_particle_spreads_its_light():
    one = embers(shape="point", position=[0, 0, 3], velocity=[0, 0, 0], rate=1, prewarm=0.5, lifetime=10,
                 lifetime_var=0, size=0.05, size_var=0, fade_in=0, fade_out=0, color="#ffffff", intensity=0.4)
    sharp, soft = (frames(scene(one, cam(dof=True, focus=f, aperture=0.05, max_blur=0.05)), [0.2])[0][..., :3]
                   .astype(float) for f in (2.0, 5.0))
    assert (soft.max(-1) > 2).sum() > 2 * (sharp.max(-1) > 2).sum() and soft.max() < 0.6 * sharp.max(), \
        "a larger, dimmer disc out of focus"
    assert abs(soft.sum() / sharp.sum() - 1) < 0.15, "with the same light in all"


def test_bloom_spreads_light_above_the_threshold():
    hot = obj("primitive", shape="sphere", size=[0.6, 0.6, 0.6], position=[-1.2, 0, 0], color="#000000",
              emissive="#ff8030", emissive_intensity=6)
    white = obj("primitive", size=[0.6, 0.6, 0.6], position=[1.2, 0, 0], color="#ffffff", material="basic")
    off, on = (frames(scene(hot, white, cam(), bloom=b, bloom_radius=0.05), [0])[0] for b in (0.0, 2.0))
    d = on[..., :3].astype(int) - off[..., :3]
    assert (d[:, :W // 2].max(-1) > 10).sum() > 300, "the emissive ball glows"
    assert np.abs(d[:, W // 2 + 20:]).max() <= 3, "white at 1.0 stays below the threshold"
    rgba = render_frames(scene(hot, cam(), bg=None, bloom=2.0, bloom_radius=0.05), [0], transparent=True).images[0]
    ring = rgba[H // 2, W // 2 - 59 - 40:W // 2 - 59 - 16, 3]
    assert ring.max() > 20 and rgba[5, 5, 3] == 0, "the glow is drawn over a transparent background"
