import asyncio

import numpy as np
import pytest

from code2video.render import Session, render_frames
from code2video.render.renderer import edge_noise
from code2video.schema import validate
from code2video.schema.build import composition, entry, keyframes, layer
from code2video.schema.effects import catalogue, effect_names, gl_transitions

BOTH_BACKENDS = True

W, H = 192, 108
BG = layer("background", {"fill": {"type": "linear", "angle": 120, "stops": [[0, "#203060"], [1, "#802040"]]}})


def subject(*chain, **params):
    return layer("text", {"text": "Fx", "size": 0.5, "weight": 900, "color": "#ffcc33", **params},
                 chain=[entry("transform", {"rotation": keyframes((0, -10), (1, 10))}), *chain])


def comp_of(*layers, duration=1.0, **kw):
    return composition([BG, *layers], width=W, height=H, fps=30, duration=duration, **kw)


def effect_case(name):
    return comp_of(subject(entry("effect", {"name": name})))


def transition_case(name):
    seq = layer("sequence", {"transitions": [{"preset": name, "duration": 0.6}]}, children=[
        layer("group", {}, duration=0.8, children=[layer("background", {"fill": "#c03030"}), subject()]),
        layer("group", {}, duration=0.8, children=[layer("background", {"fill": "#3050c0"}),
                                                    subject(text="Go", color="#ffffff")])])
    return comp_of(seq)


def _diff(a, b) -> int:
    return 0 if edge_noise(a, b) else int(np.abs(a.astype(int) - b.astype(int)).max())


def sweep(cases: dict, frames: list[int]) -> dict:
    async def go():
        out = {}
        async with Session(comp_of()) as s:
            for name, comp in cases.items():
                before = len(s.page.errors)
                try:
                    await s.page.load(comp, {})
                    fwd = {f: await s.frame(f) for f in frames}
                    rev = {f: await s.frame(f) for f in reversed(frames)}
                    out[name] = {"errors": s.page.errors[before:], "diff": max(_diff(fwd[f], rev[f]) for f in frames),
                                 "frames": rev}
                except Exception as e:  # noqa: BLE001
                    out[name] = {"errors": [str(e)[:500]], "diff": -1, "frames": {}}
        return out
    return asyncio.run(go())


def shot(comp, times, **kw):
    r = render_frames(comp, times, **kw)
    assert not r.page_errors, r.page_errors
    return r.images


def white_box(*chain, w=0.5, h=0.5):
    return layer("shape", {"width": w, "height": h, "fill": "#ffffff"}, chain=list(chain))


def test_effect_order_is_chain_order():
    gray_then_glow = comp_of(subject(entry("effect", {"name": "grayscale"}),
                                     entry("effect", {"name": "glow", "color": "#ff0000", "radius": 0.05})))
    glow_then_gray = comp_of(subject(entry("effect", {"name": "glow", "color": "#ff0000", "radius": 0.05}),
                                     entry("effect", {"name": "grayscale"})))
    a, b = shot(gray_then_glow, [0.5])[0].astype(int), shot(glow_then_gray, [0.5])[0].astype(int)
    red = lambda im: int(((im[..., 0] - im[..., 2]) > 60).sum())  # noqa: E731
    assert red(a) > 200 and red(b) < red(a) / 4, (red(a), red(b))


def test_tier1_effect_between_webgl_effects_runs_in_webgl():
    plain = shot(comp_of(white_box()), [0.5])[0]
    dark = shot(comp_of(white_box(entry("effect", {"name": "pixelate"}), entry("effect", {"name": "brightness",
                                                                                         "amount": 0.2}),
                                  entry("effect", {"name": "vignette", "intensity": 0}))), [0.5])[0]
    assert plain[54, 96].min() > 240 and dark[54, 96].max() < 80, (plain[54, 96], dark[54, 96])


def test_shape_mask_feather_invert_and_keyframes():
    full = lambda *c: comp_of(layer("background", {"fill": "#ffffff"}, chain=list(c)))  # noqa: E731
    sharp = shot(full(entry("mask", {"shape": "ellipse", "width": 0.5, "height": 0.5})), [0.5])[0][..., 0].astype(int)
    soft = shot(full(entry("mask", {"shape": "ellipse", "width": 0.5, "height": 0.5, "feather": 0.05})), [0.5])[0][..., 0]
    inv = shot(full(entry("mask", {"shape": "ellipse", "width": 0.5, "height": 0.5, "invert": True})), [0.5])[0][..., 0]
    bgc = shot(comp_of(), [0.5])[0][..., 0].astype(int)
    assert sharp[54, 96] == 255 and abs(sharp[5, 5] - bgc[5, 5]) <= 1, (sharp[54, 96], sharp[5, 5])
    assert inv[54, 96] < 200 and inv[5, 5] == 255
    edge = np.abs(sharp[54, :] - bgc[54, :]) > 2
    soft_edge = (soft[54, :].astype(int) > bgc[54, :] + 10) & (soft[54, :] < 245)
    assert soft_edge.sum() > (edge & (sharp[54, :] < 245)).sum() + 4
    grow = comp_of(layer("background", {"fill": "#ffffff"}, chain=[entry("mask", {
        "shape": "rect", "width": keyframes((0, 0.1), (1, 1))})]))
    a, b = shot(grow, [0, 0.9])
    assert (a[54, :, 0] == 255).sum() < 40 and (b[54, :, 0] == 255).sum() > 150


def test_track_matte_alpha_luma_invert():
    matte = layer("shape", {"width": 0.5, "height": 1, "fill": "#808080"}, chain=[entry("transform", {"x": 0.25})])
    red = lambda **p: comp_of(layer("background", {"fill": "#ff0000"}, chain=[  # noqa: E731
        entry("mask", {"mode": "layer", "source": matte, **p})]))
    alpha, luma, inv = (shot(red(**p), [0.5])[0].astype(int) for p in ({}, {"matte": "luma"}, {"invert": True}))
    assert alpha[54, 40, 0] == 255 and alpha[54, 150, 0] < 140
    assert 110 < luma[54, 40, 0] < 170, luma[54, 40]
    assert inv[54, 40, 0] < 140 and inv[54, 150, 0] == 255


def test_track_matte_source_runs_on_the_masked_layers_clock():
    def red(s, d):
        matte = layer("shape", {"width": 0.5, "height": 1, "fill": "#ffffff"}, start=s, duration=d)
        return comp_of(layer("background", {"fill": "#ff0000"}, start=0.5, duration=0.5, chain=[
            entry("mask", {"mode": "layer", "source": matte})]))
    same, early, keyed = (shot(c, [0.75])[0].astype(int) for c in (red(0.5, 0.5), red(0, 0.4), red(0.6, 0.4)))
    assert same[54, 96, 0] == 255 and same[54, 10, 0] < 140, (same[54, 96], same[54, 10])
    assert early[54, 96, 0] < 140, early[54, 96]
    assert keyed[54, 96, 0] == 255, keyed[54, 96]


def test_image_mask(resolver):
    from PIL import Image
    a = np.zeros((20, 40, 4), np.uint8)
    a[:, :20] = 255
    Image.fromarray(a).save(resolver.roots["input"] / "m.png")
    comp = comp_of(layer("background", {"fill": "#00ff00"}, chain=[entry("mask", {"mode": "image", "src": "input:m.png"})]))
    img = shot(comp, [0.5], resolver=resolver)[0]
    assert img[54, 30, 1] == 255 and img[54, 160, 1] < 120, (img[54, 30], img[54, 160])


def test_lut_layouts_cube_spaces_and_adjustment(resolver):
    from PIL import Image
    from tests.media_fixtures import lut_colors, make_lut, tint_lut
    d = resolver.roots["input"]
    xs = np.linspace(0, 1, 32)
    ramp = np.stack(np.broadcast_arrays(xs[None, :], xs[:, None], xs[::-1][None, :]), -1)
    Image.fromarray(np.rint(ramp * 255).astype(np.uint8)).save(d / "ramp.png")
    src = np.asarray(Image.open(d / "ramp.png")).astype(float) / 255
    make_lut(d / "id.png", 32, lambda c: c)
    make_lut(d / "strip.png", 32, tint_lut)
    make_lut(d / "grid.png", 64, tint_lut, "grid")
    make_lut(d / "column.png", 16, tint_lut, "column")
    rows = lut_colors(17, tint_lut).reshape(-1, 3)
    (d / "tint.cube").write_text("TITLE \"tint\"\nLUT_3D_SIZE 17\n" +
                                 "\n".join(" ".join(f"{x:.6f}" for x in r) for r in rows))

    def run(lut, adjust=False, **p):
        fx = entry("effect", {"name": "lut", "image": f"input:{lut}", **p})
        pic = layer("image", {"src": "input:ramp.png", "width": 1, "height": 1, "fit": "fill"},
                    chain=[] if adjust else [fx])
        comp = composition([pic, layer("adjustment", {}, chain=[fx])] if adjust else [pic], width=32, height=32, fps=30,
                           duration=0.2)
        return shot(comp, [0], resolver=resolver)[0][..., :3].astype(float)
    tinted = tint_lut(src) * 255
    assert np.abs(run("id.png") - src * 255).max() <= 1
    for lut in ("strip.png", "grid.png", "column.png", "tint.cube"):
        assert np.abs(run(lut) - tinted).max() <= 2, lut
    assert np.abs(run("strip.png", intensity=0.5) - (src * 255 + tinted) / 2).max() <= 2
    assert np.abs(run("strip.png", adjust=True) - tinted).max() <= 2
    lin = np.where(src <= 0.04045, src / 12.92, ((src + 0.055) / 1.055) ** 2.4)
    logc = np.clip(0.244161 * np.log10(5.555556 * lin + 0.047996) + 0.386036, 0, 1)
    assert np.abs(run("id.png", space="logc") - logc * 255).max() <= 2
    up = np.minimum(lin * 2, 1)
    up = np.where(up <= 0.0031308, up * 12.92, 1.055 * up ** (1 / 2.4) - 0.055)
    assert np.abs(run("id.png", exposure=1) - up * 255).max() <= 2


def test_adjustment_layer_scope_and_time():
    def make(effects):
        below = white_box(entry("transform", {"x": 0.25}), w=0.3, h=0.3)
        above = layer("shape", {"width": 0.3, "height": 0.3, "fill": "#ff0000"}, chain=[entry("transform", {"x": 0.75})])
        return comp_of(below, layer("adjustment", {}, start=0.4, duration=0.4, chain=effects), above)
    for effects in ([entry("effect", {"name": "invert"})], [entry("effect", {"name": "pixelate"}),
                                                            entry("effect", {"name": "invert"})]):
        before, during, after = shot(make(effects), [0.2, 0.6, 0.9])
        assert before[54, 48].min() > 240 and after[54, 48].min() > 240
        assert during[54, 48].max() < 15, during[54, 48]
        assert tuple(during[54, 144]) == (255, 0, 0)


def test_adjustment_inside_group_stays_inside():
    grp = layer("group", {}, children=[white_box(entry("transform", {"x": 0.25}), w=0.3, h=0.3),
                                       layer("adjustment", {}, chain=[entry("effect", {"name": "invert"})])])
    outside = white_box(entry("transform", {"x": 0.75}), w=0.3, h=0.3)
    img = shot(comp_of(outside, grp), [0.5])[0]
    assert img[54, 48].max() < 15 and img[54, 144].min() > 240, (img[54, 48], img[54, 144])


def test_custom_effect_shader_and_params():
    shader = {"glsl": "vec4 effect(sampler2D tex, vec2 uv, vec2 res) { return vec4(u_tint.rgb, 1.0) * texture2D(tex, uv).a; }",
              "params": {"tint": {"type": "color", "default": "#00ff00"}}}
    img = shot(comp_of(white_box(entry("effect", {"name": "custom", "shader": shader, "tint": "#0000ff"}))), [0.5])[0]
    assert tuple(img[54, 96]) == (0, 0, 255), img[54, 96]
    bad = {"glsl": "vec4 effect(sampler2D tex, vec2 uv, vec2 res) { return nope; }", "params": {}}
    with pytest.raises(Exception, match="does not compile|GLSL compile error"):
        render_frames(comp_of(white_box(entry("effect", {"name": "custom", "shader": bad}))), [0.5])


def test_sequence_mixed_preset_and_webgl_seams():
    scene = lambda c: layer("background", {"fill": c}, duration=1.0)  # noqa: E731
    seq = layer("sequence", {"transitions": [{"preset": "crossfade", "duration": 0.4, "easing": "linear"},
                                             {"preset": "wipeReveal", "duration": 0.4, "easing": "linear",
                                              "params": {"softness": 0, "edge_width": 0}}]},
                children=[scene("#ff0000"), scene("#00ff00"), scene("#0000ff")])
    a, b, c = shot(comp_of(seq, duration=2.2), [0.8, 1.4, 2.0])
    assert a[54, 96, 0] > 60 and a[54, 96, 1] > 60, a[54, 96]
    assert tuple(b[54, 5]) == (0, 0, 255) and tuple(b[54, 186]) == (0, 255, 0), (b[54, 5], b[54, 186])
    assert tuple(c[54, 96]) == (0, 0, 255)


def test_clock_wipe_smoothness():
    scene = lambda c: layer("background", {"fill": c}, duration=1.0)  # noqa: E731
    seq = lambda **p: layer("sequence", {"transitions": [  # noqa: E731
        {"preset": "clockWipe", "duration": 1.0, "easing": "linear", "params": {"starting_angle": 0, **p}}]},
        children=[scene("#ff0000"), scene("#0000ff")])
    hard, zero, soft = (shot(comp_of(seq(**p), duration=1.0), [0.5])[0].astype(int)
                        for p in ({}, {"smoothness": 0.0}, {"smoothness": 1.0}))
    assert np.array_equal(hard, zero)
    h, w = hard.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    sweep = np.arctan2(0.5 - (y + 0.5) / h, (x + 0.5) / w - 0.5) + np.pi
    e = np.clip(sweep + 1.0 - 0.5 * (2 * np.pi + 1.0), 0, 1)
    assert np.abs(soft[..., 0] - 255 * e * e * (3 - 2 * e)).max() <= 2
    assert np.abs(hard[..., 0] - 255 * (sweep > np.pi)).max() == 0


def test_motion_blur():
    from code2video.render.motion_blur import offsets
    bar = layer("shape", {"width": 0.05, "height": 0.6, "fill": "#ffffff"}, chain=[
        entry("transform", {"x": keyframes((0, -0.5), (1, 1.5))})])
    comp = comp_of(bar)
    assert offsets(comp) is None
    comp["canvas"]["motion_blur"] = {"samples": 4, "shutter": 180}
    assert offsets(comp) == pytest.approx([-0.1875, -0.0625, 0.0625, 0.1875])
    comp["canvas"]["motion_blur"]["samples"] = 8
    assert validate(comp).ok
    blurred = shot(comp, [0.5])[0][54, :, 0].astype(int)
    del comp["canvas"]["motion_blur"]
    sharp = shot(comp, [0.5])[0][54, :, 0].astype(int)
    bg = shot(comp_of(), [0.5])[0][54, :, 0].astype(int)
    mid = lambda row: int(((row > bg + 20) & (row < 235)).sum())  # noqa: E731
    assert mid(blurred) >= mid(sharp) + 4, (mid(blurred), mid(sharp))
    comp["canvas"]["motion_blur"] = {"samples": 0, "speed": 1}
    errs = validate(comp).text()
    assert "unknown motion_blur field 'speed'" in errs and "below the minimum" in errs


def test_layer_motion_blur_keeps_other_layers_sharp():
    from code2video.render.motion_blur import offsets

    def scene(switch, blur=None):
        bar = layer("shape", {"width": 0.05, "height": 0.3, "fill": "#ffffff"}, chain=[
            entry("transform", {"x": keyframes((0, -0.5), (1, 1.5)), "y": 0.75,
                                **({"motion_blur": True} if switch else {})})])
        title = layer("text", {"text": "Title", "size": 0.2, "weight": 800, "color": "#ffcc33"},
                      chain=[entry("transform", {"y": 0.25})])
        c = comp_of(bar, title)
        if blur:
            c["canvas"]["motion_blur"] = blur
        return c

    assert offsets(scene(True)) == pytest.approx([(-90 + (k + 0.5) * 22.5) / 360 for k in range(8)])
    assert offsets(scene(True, {"samples": 1})) is None
    switched, sharp = shot(scene(True), [0.5])[0].astype(int), shot(scene(False), [0.5])[0].astype(int)
    whole = shot(scene(False, {"samples": 8, "shutter": 180}), [0.5])[0].astype(int)
    assert np.array_equal(switched[:H // 2], sharp[:H // 2])
    assert np.abs(whole[:H // 2] - sharp[:H // 2]).max() == 0
    row = lambda img: img[81, :, 0]  # noqa: E731
    mid = lambda r: int(((r > row(shot(comp_of(), [0.5])[0].astype(int)) + 20) & (r < 235)).sum())  # noqa: E731
    assert mid(row(switched)) >= mid(row(sharp)) + 4, (mid(row(switched)), mid(row(sharp)))
    assert np.abs(switched[H // 2:] - whole[H // 2:]).max() <= 3
    assert np.array_equal(shot(scene(True, {"samples": 1}), [0.5])[0].astype(int), sharp)


def test_layer_motion_blur_takes_the_motion_of_its_group_and_path():
    dot = layer("shape", {"shape": "ellipse", "width": 0.06, "height": 0.1, "fill": "#ffffff"}, chain=[
        entry("motionPath", {"points": [[0.2, 0.3], [0.5, 0.1], [0.8, 0.3]], "easing": "linear"}),
        entry("transform", {"motion_blur": True})])
    inner = layer("shape", {"width": 0.05, "height": 0.2, "fill": "#ffffff"},
                  chain=[entry("transform", {"y": 0.75, "motion_blur": True})])
    rig = layer("group", {}, children=[inner], chain=[entry("transform", {"x": keyframes((0, 0.0), (1, 1.0))})])
    c = comp_of(dot, rig)
    c["canvas"]["fps"] = 10
    blurred = shot(c, [0.5])[0].min(-1).astype(int)
    for k in (dot, inner):
        k["chain"][-1]["params"].pop("motion_blur")
    sharp = shot(c, [0.5])[0].min(-1).astype(int)
    for rows in (slice(0, H // 2), slice(H // 2, H)):
        mid = lambda img: int(((img[rows] > 90) & (img[rows] < 220)).sum())  # noqa: E731
        assert mid(blurred) > 2 * mid(sharp) + 10, (rows, mid(blurred), mid(sharp))


def fx_group(name, *children, bg="#1c2333", size=(320, 180), **params):
    grp = layer("group", {}, children=list(children), chain=[entry("effect", {"name": name, **params})])
    return composition([layer("background", {"fill": bg}), grp], width=size[0], height=size[1], fps=30, duration=1.0)


def test_glow_default_keeps_the_picture_and_bleeds_its_bright_parts():
    dark = layer("background", {"fill": "#303840"})
    lamp = layer("shape", {"width": 0.2, "height": 0.4, "fill": "#ff8800"})
    img = shot(fx_group("glow", dark, lamp, radius=0.05), [0.5])[0].astype(int)
    assert np.abs(img[10, 10] - (48, 56, 64)).max() <= 2, img[10, 10]
    assert img[90, 160, 0] > 240 and img[90, 160, 2] < 40, img[90, 160]
    assert img[90, 197, 0] > img[10, 10, 0] + 15, img[90, 197]


@pytest.mark.parametrize("size", [(640, 360), (1920, 1080)])
def test_film_grain_is_random_in_space_and_time(size):
    grey = layer("background", {"fill": "#808080"})
    imgs = [i[..., 1].astype(float) for i in shot(fx_group("filmGrain", grey, size=size, amount=0.5), [0.4, 1.3 / 3])]
    a, b = (i - i.mean() for i in imgs)
    assert 12 < a.std() < 25, a.std()
    assert abs((a * b).mean() / (a.std() * b.std())) < 0.05
    ac = np.abs(np.fft.irfft2(np.abs(np.fft.rfft2(a)) ** 2, s=a.shape))
    peak = ac[0, 0]
    ac[np.ix_([*range(-4, 5)], [*range(-4, 5)])] = 0
    assert ac.max() / peak < 0.15, (ac.max() / peak, np.unravel_index(ac.argmax(), ac.shape))


@pytest.mark.parametrize("mode", ["blackWhite", "duotone"])
def test_halftone_keeps_dark_dark_and_light_light(mode):
    dark, light = (layer("shape", {"width": 0.5, "height": 1, "fill": c}, chain=[entry("transform", {"x": x})])
                   for c, x in (("#282828", 0.25), ("#e0e0e0", 0.75)))
    img = shot(fx_group("halftone", dark, light, color_mode=mode), [0.5])[0].astype(float)
    a, b = img[20:160, 10:150].mean(), img[20:160, 170:310].mean()
    assert a < 100 and b > 170, (a, b)


def test_burn_dissolve_is_gone_at_zero_and_whole_at_one():
    pic = layer("shape", {"width": 0.6, "height": 0.6, "fill": "#40a060"})
    gone, whole = (shot(fx_group("burnDissolve", pic, progress=p), [0.5])[0].astype(int) for p in (0, 1))
    assert np.abs(gone - (0x1c, 0x23, 0x33)).max() <= 1
    assert np.abs(whole[90, 160] - (0x40, 0xa0, 0x60)).max() <= 1


@pytest.mark.parametrize("name, params", [("prismSplit", {}), ("vhsDistortion", {}),
                                          ("glassRefraction", {"refraction_amount": 0, "roughness": 4, "highlight_amount": 4})])
def test_effect_leaves_the_transparent_area_transparent(name, params):
    word = layer("text", {"text": "Fx", "size": 0.3, "weight": 900, "color": "#ffcc33"})
    img = shot(fx_group(name, word, **params), [0.5])[0].astype(int)
    far = np.concatenate([img[:30].reshape(-1, 3), img[-30:].reshape(-1, 3)])
    assert np.abs(far - (0x1c, 0x23, 0x33)).max() <= 1


@pytest.mark.parametrize("after", [[], [entry("effect", {"name": "vignette", "intensity": 0})]])
def test_drop_shadow_blur_is_the_standard_deviation(after):
    box = layer("shape", {"width": 0.5, "height": 0.5, "fill": "#ffffff"}, chain=[
        *([entry("effect", {"name": "vignette", "intensity": 0})] if after else []),
        entry("effect", {"name": "dropShadow", "x": 0, "y": 0.12, "blur": 0.03, "color": "#000000"}), *after])
    comp = composition([layer("background", {"fill": "#ffffff"}), box], width=640, height=360, fps=30, duration=0.2)
    col = shot(comp, [0])[0][272:, 320, 0].astype(float)
    d = np.clip(np.diff(col), 0, None)
    x = np.arange(len(d))
    c = (d * x).sum() / d.sum()
    sigma = np.sqrt((d * (x - c) ** 2).sum() / d.sum())
    assert sigma == pytest.approx(10.8, abs=1.2), sigma


@pytest.mark.parametrize("outer", ["group", "adjustment"])
def test_blended_layer_over_a_layer_with_an_effect_inside_an_effect(outer):
    fx = entry("effect", {"name": "vignette", "intensity": 0})
    kids = [layer("shape", {"width": 0.5, "height": 0.5, "fill": "#204060"}, chain=[fx]),
            layer("background", {"fill": "#804020"}, chain=[entry("transform", {"blend": "screen"})])]
    top = [layer("group", {}, children=kids, chain=[fx])] if outer == "group" else [*kids, layer("adjustment", {}, chain=[fx])]
    img = shot(composition(top, width=W, height=H, fps=30, duration=0.2), [0])[0].astype(int)
    assert np.abs(img[H // 2, W // 2] - (0x90, 0x70, 0x74)).max() <= 2, img[H // 2, W // 2]
    assert np.abs(img[4, 4] - (0x80, 0x40, 0x20)).max() <= 2, img[4, 4]


def test_first_frame_shows_effects_inside_a_group_with_an_effect():
    fx = entry("effect", {"name": "vignette", "intensity": 0})
    group = layer("group", {}, children=[white_box(fx, entry("transform", {"x": keyframes((0, 0.3), (1, 0.7))}))], chain=[fx])
    first = shot(comp_of(group), [0.5])[0]
    later = shot(comp_of(group), [0, 0.2, 0.5])[2]
    assert first[H // 2, W // 2].min() >= 254, first[H // 2, W // 2]
    assert _diff(first, later) == 0


@pytest.mark.chrome_only
def test_first_paint_later_than_the_paint_timer(page_script):
    slow = """const later = window.setTimeout;
window.setTimeout = (f, ms, ...a) => (ms === 3000 ? queueMicrotask(f) : later(f, ms, ...a));"""
    comp = effect_case("displacement")

    async def go(*scripts):
        page_script(*scripts)
        async with Session(comp) as s:
            return await s.frame(15)
    late, plain = asyncio.run(go(slow)), asyncio.run(go())
    assert _diff(late, plain) == 0


@pytest.mark.chrome_only
@pytest.mark.parametrize("name", ["fractalNoise", "noiseDissolve", "burnDissolve", "displacement", "glassRefraction",
                                  "frostedGlass", "heatHaze", "seam noiseDissolve", "seam burnDissolve",
                                  "seam burnThrough", "seam inkBleed"])
def test_noise_has_no_seams_between_backends(name):
    from code2video.render.native import missing
    if missing():
        pytest.skip("needs the native backend")
    stripes = layer("background", {"fill": {"type": "linear", "angle": 60, "stops": [
        [k / 8, "#ffffff" if k % 2 else "#204080"] for k in range(9)]}})
    if name.startswith("seam "):
        seq = layer("sequence", {"transitions": [{"preset": name[5:], "duration": 0.6, "easing": "linear"}]}, children=[
            layer("background", {"fill": c}, duration=0.8) for c in ("#c03030", "#3050c0")])
        comp = composition([seq], width=640, height=360, fps=30, duration=1.0)
    else:
        strong = {"displacement": {"amount": 0.2}, "heatHaze": {"intensity": 8, "noise_amount": 2}}
        comp = fx_group(name, stripes, size=(640, 360), **strong.get(name, {}))
    a, b = (shot(comp, [0.5], backend=k)[0].astype(int) for k in ("native", "chrome"))
    assert (np.abs(a - b).max(-1) > 24).mean() < 0.002, np.abs(a - b).mean()


@pytest.mark.neutral
@pytest.mark.parametrize("entry_, message", [
    (entry("effect", {"name": "glow", "radios": 1}), "unknown param 'radios'"),
    (entry("effect", {"name": "glow", "radius": "big"}), "must be a number"),
    (entry("effect", {"name": "glow", "color": "#zzz"}), "must be a colour"),
    (entry("effect", {"name": "custom"}), "a custom effect needs shader"),
    (entry("effect", {"name": "custom", "shader": {"glsl": "vec4 effect(sampler2D t, vec2 u, vec2 r) { return vec4(0.0); }",
                                                   "params": {"k": {"type": "vector"}}}}), "type must be one of"),
    (entry("effect", {"name": "curves", "master": [[0, 0]]}), "must be 2-8 points"),
    (entry("effect", {"name": "colorMatrix", "matrix": [1, 0]}), "list of 20 numbers"),
    (entry("mask", {"mode": "layer"}), "needs a source layer"),
    (entry("mask", {"shape": "path"}), "needs path"),
    (entry("mask", {"mode": "image"}), "needs src"),
])
def test_validation_of_effect_entries(entry_, message):
    assert message in validate(comp_of(white_box(entry_))).text()


@pytest.mark.neutral
def test_validation_of_adjustment_and_transitions():
    adj = layer("adjustment", {}, chain=[entry("enter", {"preset": "fade"})])
    assert "takes effects and masks only" in validate(comp_of(adj)).text()
    assert validate(comp_of(layer("adjustment", {}, chain=[entry("effect", {"name": "blur"}), entry("mask", {"shape": "ellipse"})]))).ok
    seq = lambda t: layer("sequence", {"transitions": [t]}, children=[  # noqa: E731
        layer("background", {}, duration=1), layer("background", {}, duration=1)])
    assert "transition 'circleOpen' has no param 'smooth'" in validate(comp_of(seq({
        "preset": "circleOpen", "duration": 0.5, "params": {"smooth": 1}}))).text()
    assert "takes no params" in validate(comp_of(seq({"preset": "crossfade", "duration": 0.5,
                                                      "params": {"x": 1}}))).text()
    assert validate(comp_of(seq({"preset": "circleOpen", "duration": 0.5, "params": {"smoothness": 0.1}}))).ok


@pytest.mark.neutral
def test_catalogue_is_valid():
    for name in effect_names():
        assert validate(effect_case(name)).ok, (name, validate(effect_case(name)).text())
    for name in gl_transitions():
        assert validate(transition_case(name)).ok, name


def test_every_effect_renders_and_is_deterministic():
    plain = sweep({"none": comp_of(subject())}, [15])["none"]["frames"][15]
    res = sweep({n: effect_case(n) for n in effect_names()}, [0, 15, 29])
    bad = {n: r["errors"] for n, r in res.items() if r["errors"]}
    assert not bad, bad
    nondet = {n: r["diff"] for n, r in res.items() if r["diff"] != 0}
    assert not nondet, nondet
    same = sorted(n for n, r in res.items() if _diff(r["frames"][15], plain) == 0)
    assert set(same) <= IDENTITY, same


IDENTITY = {"colorCorrection", "curves", "liftGammaGain", "lut", "unsharpMask"}


def test_every_gl_transition_renders_and_is_deterministic():
    res = sweep({n: transition_case(n) for n in gl_transitions()}, [10, 15, 20])
    bad = {n: r["errors"] for n, r in res.items() if r["errors"]}
    assert not bad, bad
    nondet = {n: r["diff"] for n, r in res.items() if r["diff"] != 0}
    assert not nondet, nondet
    static = sweep({"a": comp_of(layer("background", {"fill": "#c03030"})),
                    "b": comp_of(layer("background", {"fill": "#3050c0"}))}, [15])
    a, b = static["a"]["frames"][15], static["b"]["frames"][15]
    alone = sorted(n for n, r in res.items() if np.array_equal(r["frames"][15], a) or np.array_equal(r["frames"][15], b))
    assert not alone, alone


@pytest.mark.chrome_only
def test_adjustment_with_a_time_range_leaves_the_other_frames_alone():
    title = layer("text", {"text": "RIDGE", "size": 0.2, "color": "#ffffff"}, chain=[
        entry("transform", {"x": 20.5 / W, "y": 0.4, "anchor": [0, 0]}), entry("enter", {"preset": "fade", "duration": 0.1})])
    adj = layer("adjustment", start=0.4, duration=0.4, chain=[entry("effect", {"name": "lightLeak", "amount": 0})])
    order = [0.2, 0.6, 1.0, 0.7, 0.3]
    with_adj = render_frames(comp_of(title, adj), order).images
    without = render_frames(comp_of(title), order).images
    diff = [int(np.abs(a.astype(int) - b.astype(int)).max()) for a, b in zip(with_adj, without)]
    assert [diff[i] for i in (0, 2, 4)] == [0, 0, 0] and max(diff) <= 2, diff
