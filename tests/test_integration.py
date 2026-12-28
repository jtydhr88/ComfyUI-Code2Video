import av
import numpy as np
import pytest

from tests.avcheck import beep_times, flash_times, write_beeps
from code2video import audiofeatures as af
from code2video import captions as cap
from code2video import chartdata
from code2video.render import render_video
from code2video.schema.build import audio_track, composition, entry, keyframes, layer
from tests import audio_fixtures as AFX
from tests.integration_fixtures import H, W, changed, click_value, comp_of, lit, run
from tests import layer_fixtures as F
from tests.media_fixtures import make_video, read_code

BOTH_BACKENDS = True


def test_effect_and_mask_on_text_animator():
    def text(*extra):
        return layer("text", {"text": "KINETIC", "size": 0.3, "weight": 900, "color": "#ffffff"}, chain=[
            entry("textAnimator", {"split": "char", "preset": "rise", "mode": "in", "duration": 0.5, "stagger": 0.08}),
            *extra])
    fx = [entry("effect", {"name": "glow", "radius": 0.03, "intensity": 1.5, "color": "#00e5ff"}),
          entry("mask", {"shape": "ellipse", "width": 0.7, "height": 1.2})]
    f = run("text_animator_fx_mask", comp_of(text(*fx)), [0, 6, 15, 45, 59])
    plain = run("text_animator_plain", comp_of(text()), [45])
    assert lit(f[0]) < lit(f[15]) < lit(f[45]), [lit(f[n]) for n in (0, 15, 45)]
    cyan = lambda im: int(((im[..., 2] > 180) & (im[..., 1] > 150) & (im[..., 0] < 140)).sum())  # noqa: E731
    assert cyan(f[45]) > 200, cyan(f[45])
    edge = (slice(None), slice(0, int(0.2 * W)))
    assert lit(plain[45][edge]) > 50 and lit(f[45][edge]) < lit(plain[45][edge]) / 4, "the mask cuts the first letter"


@pytest.mark.chrome_only
def test_effects_on_chart_shader_and_code_layers():
    chart = layer("chart", {"data": chartdata.parse(F.SALES_CSV), "chart": "bar", "width": 0.3, "height": 0.45},
                  chain=[entry("transform", {"x": 0.18, "y": 0.3})])
    shader = layer("shader", {"preset": "grid", "width": 0.3, "height": 0.45},
                   chain=[entry("transform", {"x": 0.5, "y": 0.3})])
    code = layer("code", {"code": F.CODE_BALL, "params": {"color": "#ff0000", "x0": 0.2, "x1": 0.8},
                          "width": 0.3, "height": 0.45}, chain=[entry("transform", {"x": 0.82, "y": 0.3})])
    fx = [entry("effect", {"name": "pixelate", "pixel_size": 0.04}), entry("effect", {"name": "grayscale"})]

    def with_fx(lyr):
        return {**lyr, "chain": [*lyr["chain"], *fx]}
    plain = run("data_code_plain", comp_of(chart, shader, code), [30])[30]
    f = run("data_code_fx", comp_of(with_fx(chart), with_fx(shader), with_fx(code)), [0, 30, 59])
    for x0, x1 in ((0.03, 0.33), (0.35, 0.65), (0.67, 0.97)):
        box = (slice(int(0.08 * H), int(0.52 * H)), slice(int(x0 * W), int(x1 * W)))
        a, b = plain[box].astype(int), f[30][box].astype(int)
        assert changed(a, b) > 200, (x0, changed(a, b))
        sat = lambda im: float((im.max(-1) - im.min(-1)).mean())  # noqa: E731
        assert sat(b) < 0.5 * sat(a) + 4, (x0, sat(a), sat(b))
    assert changed(f[0], f[59]) > 200, "shader and code layer still animate under the effects"


def test_time_remapped_group_with_effected_layer():
    def grp(*fx):
        box = layer("shape", {"width": 0.15, "height": 0.25, "fill": "#ffffff"}, chain=[
            entry("animate", {"property": "x", "value": keyframes((0, 0.1), (2, 0.9))}), *fx])
        return layer("group", {}, duration=2.0, children=[box], chain=[entry("timeRemap", {"speed": 0.5})])
    glow = entry("effect", {"name": "glow", "radius": 0.05, "intensity": 2.0, "color": "#ff2200"})
    plain = run("remap_plain", comp_of(grp()), [30])[30]
    for name, comp in (("remap_fx", comp_of(grp(glow))),
                       ("remap_fx_blur", comp_of(grp(glow), blur={"samples": 6, "shutter": 180}))):
        f = run(name, comp, [0, 15, 30, 45, 59])
        xs = [np.nonzero(f[n][..., :3].min(-1) > 220)[1].mean() for n in (0, 30, 59)]
        assert abs(xs[1] / W - 0.3) < 0.04 and abs(xs[2] / W - 0.5) < 0.04, (name, [x / W for x in xs])
        glow_px = int(((f[30][..., 0].astype(int) - plain[..., 0]) > 15).sum())
        assert glow_px > 100, (name, glow_px)


def test_camera_on_group_with_masked_layers():
    disc = layer("shape", {"shape": "ellipse", "width": 0.3, "height": 0.5, "fill": "#ffd166"},
                 chain=[entry("transform", {"x": 0.3, "y": 0.5, "depth": 1.0}),
                        entry("mask", {"shape": "rect", "width": 1.0, "height": 0.5, "y": 0.25})])
    fill = layer("background", {"fill": "#00f5d4"}, chain=[
        entry("mask", {"mode": "layer", "source": layer("text", {"text": "CAM", "size": 0.35, "weight": 900},
                                                          chain=[entry("transform", {"x": 0.7})])})])
    for parallax in (False, True):
        grp = layer("group", {}, children=[disc, fill], chain=[
            entry("camera", {"preset": "pushIn", "amount": 0.3, "parallax": parallax})])
        name = f"camera_masks{'_parallax' if parallax else ''}"
        f = run(name, comp_of(grp), [0, 20, 40, 59])
        yellow = [np.nonzero((f[n][..., 0] > 200) & (f[n][..., 2] < 140))[0] for n in (0, 59)]
        assert all(len(y) > 100 for y in yellow), name
        assert yellow[0].max() < 0.52 * H, (name, yellow[0].max() / H)
        teal = [int(((f[n][..., 1] > 200) & (f[n][..., 2] > 180) & (f[n][..., 0] < 100)).sum()) for n in (0, 59)]
        assert teal[0] > 300 and teal[1] > teal[0] * 1.15, (name, teal)


def test_sequence_with_captions_counters_and_webgl_transition():
    def scene(fill, *kids):
        return layer("group", {}, duration=1.5, children=[layer("background", {"fill": fill}), *kids])
    seq = layer("sequence", {"transitions": [{"preset": "circleOpen", "duration": 0.6, "params": {"smoothness": 0.1}}]},
                children=[
                    scene("#c1121f", layer("captions", {"words": cap.parse(F.SRT), "highlight": "karaoke"}),
                          layer("counter", {"to": 500, "size": 0.2}, chain=[entry("transform", {"y": 0.35})])),
                    scene("#003049", layer("counter", {"from": 100, "to": 0, "size": 0.2}),
                          layer("captions", {"words": cap.parse(F.SRT), "position": "top"}))])
    f = run("sequence_captions_counters", comp_of(seq, duration=2.4), [10, 30, 40, 50, 70])
    red = lambda im: float(((im[..., 0] > 150) & (im[..., 2] < 80)).mean())  # noqa: E731
    blue = lambda im: float(((im[..., 2] > 30) & (im[..., 0] < 30)).mean())  # noqa: E731
    assert red(f[10]) > 0.5 and blue(f[70]) > 0.5, (red(f[10]), blue(f[70]))
    mid = f[40]
    assert red(mid) > 0.1 and blue(mid) > 0.1, ("both scenes show mid-transition", red(mid), blue(mid))
    assert lit(f[10]) > 100 and lit(f[70]) > 100, "captions and counters are drawn"


def test_adjustment_layer_over_shader():
    shader = layer("shader", {"preset": "gradientFlow"})
    adj = layer("adjustment", {}, start=0.5, duration=1.0,
                chain=[entry("effect", {"name": "grayscale"}), entry("effect", {"name": "vignette", "intensity": 0.9})])
    f = run("adjustment_over_shader", comp_of(shader, adj), [5, 30, 59])
    sat = lambda im: float((im[..., :3].max(-1).astype(int) - im[..., :3].min(-1)).mean())  # noqa: E731
    assert sat(f[5]) > 20 and sat(f[59]) > 20 and sat(f[30]) < 3, [sat(f[n]) for n in (5, 30, 59)]
    corner, centre = f[30][:20, :20].mean(), f[30][80:100, 150:170].mean()
    assert corner < centre - 10, (corner, centre)


def test_motion_blur_with_motion_path():
    def dot():
        return layer("shape", {"shape": "ellipse", "width": 0.05, "height": 0.09, "fill": "#ffffff"}, chain=[
            entry("motionPath", {"points": [[0.1, 0.5], [0.5, 0.2], [0.9, 0.5]], "smooth": True,
                                 "auto_orient": True, "easing": "linear"})])
    sharp = run("motion_path_sharp", comp_of(dot(), fps=10), [5, 10])
    blurred = run("motion_path_blur", comp_of(dot(), fps=10, blur={"samples": 8, "shutter": 180}), [0, 5, 10, 15, 19])
    for n in (5, 10):
        s, b = sharp[n][..., :3].max(-1), blurred[n][..., :3].max(-1)
        bright_s, bright_b = int((s > 240).sum()), int((b > 240).sum())
        mid_s, mid_b = int(((s > 160) & (s < 230)).sum()), int(((b > 160) & (b < 230)).sum())
        assert mid_b > mid_s + 40 and bright_b < bright_s, (n, mid_s, mid_b, bright_s, bright_b)
        cs, cb = (np.argwhere(x > 160).mean(0) for x in (s, b))
        assert np.abs(cs - cb).max() < 6, (n, cs, cb)


def test_gradient_under_redrawing_chart_and_captions():
    chart = layer("chart", {"data": chartdata.parse(F.SALES_CSV), "chart": "bar", "width": 0.6, "height": 0.45,
                            "entrance": "grow"}, start=0.3, chain=[entry("transform", {"y": 0.45})])
    capl = layer("captions", {"words": cap.parse(F.SRT), "highlight": "karaoke"})
    shape = layer("shape", {"width": 0.9, "height": 0.9, "fill": {"type": "radial", "stops": [[0, "#3a4660"],
                                                                                            [1, "#0d1018"]]}})
    for name, comp in (("gradient_chart_captions", comp_of(chart, capl)),
                       ("gradient_shape_chart", comp_of(shape, chart))):
        run(name, comp, [9, 15, 22, 30, 45, 59])


CAM3 = entry("camera", {"position": [0, 0, 5], "target": [0, 0, 0], "fov": 40})


def box3(color="#ffffff", size=(1.0, 1.0, 1.0), chain=None, **p):
    o = entry("primitive", {"shape": "box", "size": list(size), "color": color, "material": "basic", **p})
    o["chain"] = [entry("animate", {"property": "rotation_y", "value": keyframes((0, 0), (2, 180))}), *(chain or [])]
    return o


def scene3(*objects, chain=None, **kw):
    return layer("scene3d", {"objects": [*objects, CAM3], "tone_mapping": "none"}, chain=chain, **kw)


def cyan(img) -> int:
    return int(((img[..., 2] > 180) & (img[..., 1] > 150) & (img[..., 0] < 140)).sum())


def test_3d_scene_with_glow_and_mask():
    glow = entry("effect", {"name": "glow", "radius": 0.03, "intensity": 1.5, "color": "#00e5ff"})
    mask = entry("mask", {"shape": "rect", "width": 0.2, "height": 1.0})
    wide = box3(size=(5.0, 1.0, 0.4))
    plain = run("3d_plain", comp_of(scene3(wide)), [0])[0]
    f = run("3d_glow_mask", comp_of(scene3(wide, chain=[glow, mask])), [0, 15, 30, 45, 59])
    side = (slice(None), slice(0, int(0.38 * W)))
    assert lit(plain[side]) > 300 and lit(f[0][side]) == 0, ("the mask cuts the ends of the box",
                                                             lit(plain[side]), lit(f[0][side]))
    centre = (slice(None), slice(int(0.41 * W), int(0.59 * W)))
    glow_px = int(((f[0][centre][..., 2].astype(int) - plain[centre][..., 2]) > 25).sum())
    assert lit(f[0][centre]) > 1000 and glow_px > 50, (lit(f[0][centre]), glow_px)
    assert changed(f[0], f[30]) > 300, "the box still turns under the effects"


CANVAS_LAYERS = {
    "shader": lambda chain: layer("shader", {"code": LEVEL_GLSL, "uniforms": {"level": 1.0}, "width": 0.125,
                                             "height": 0.2}, chain=chain),
    "spectrum": lambda chain: layer("spectrum", {"levels": [1, 1, 1, 1], "width": 0.125, "height": 0.2,
                                                 "fill": "#ff0000", "gap": 0, "rounded": False, "min_height": 1},
                                    chain=chain),
    "scene3d": lambda chain: scene3(entry("primitive", {"shape": "box", "size": [0.6, 0.6, 0.6], "color": "#ff0000",
                                                        "material": "basic"}), chain=chain),
}


def red_box(img):
    ys, xs = np.nonzero((img[..., 0] > 200) & (img[..., 1] < 60))
    return xs.min(), xs.max(), ys.min(), ys.max()


def test_canvas_layers_keep_their_place_under_padded_effects():
    glow = entry("effect", {"name": "glow", "radius": 0.04, "intensity": 1.0, "color": "#0000ff"})
    for name, mk in CANVAS_LAYERS.items():
        plain = run(f"{name}_plain", comp_of(mk(None)), [0])[0]
        fx = run(f"{name}_glow", comp_of(mk([glow])), [0])[0]
        a, b = red_box(plain), red_box(fx)
        assert max(abs(p - q) for p, q in zip(a, b)) <= 1, (name, a, b)


@pytest.mark.chrome_only
@pytest.mark.xfail(strict=True, reason="a canvas inside an effect host whose drawable is larger than the layer (a CSS "
                   "effect such as dropShadow or blur before a WebGL effect) is drawn by drawElementImage scaled by "
                   "layer size / drawable size; docs/effects.md")
def test_canvas_layer_with_css_filter_before_webgl_effect():
    chain = [entry("effect", {"name": "dropShadow", "x": 0.02, "y": 0.02, "blur": 0.01, "color": "#00000080"}),
             entry("effect", {"name": "glow", "radius": 0.04, "intensity": 1.0, "color": "#0000ff"})]
    plain = run("shader_plain", comp_of(CANVAS_LAYERS["shader"](None)), [0])[0]
    fx = run("shader_css_glow", comp_of(CANVAS_LAYERS["shader"](chain)), [0])[0]
    a, b = red_box(plain), red_box(fx)
    assert max(abs(p - q) for p, q in zip(a, b)) <= 1, (a, b)


def test_3d_video_texture_and_spectrum_under_time_remap(resolver):
    make_video(resolver.roots["input"] / "clip.mp4", fps=30, seconds=2.0)
    screen = entry("primitive", {"shape": "plane", "size": [2 * 640 / 360, 2, 1], "video": "input:clip.mp4",
                                 "material": "basic"})
    cam = entry("camera", {"position": [0, 0, 5], "projection": "orthographic", "ortho_height": 2})
    sc = layer("scene3d", {"objects": [screen, cam], "tone_mapping": "none", "antialias": False})
    rows = [[1.0 if b == (k // 6) % 4 else 0.0 for b in range(4)] for k in range(60)]
    spec = layer("spectrum", {"levels": entry("audio", {"values": rows, "rate": 30, "start": 0.0}), "width": 0.5,
                              "height": 0.3, "fill": "#ff0000", "gap": 0.2, "rounded": False, "min_height": 0},
                 chain=[entry("transform", {"y": 0.8})])
    grp = layer("group", {}, duration=2.0, children=[sc, spec], chain=[entry("timeRemap", {"speed": 2.0})])
    comp = composition([grp], width=640, height=360, fps=30, duration=0.9)
    f = run("3d_video_spectrum_remap", comp, [0, 3, 7, 12, 20, 26], resolver=resolver)
    assert [read_code(f[n]) for n in sorted(f)] == [2 * n for n in sorted(f)], "the texture plays at twice the speed"
    for n in sorted(f):
        cols = [int((f[n][int(0.7 * 360):int(0.9 * 360), int((0.25 + 0.125 * b) * 640):int((0.25 + 0.125 * (b + 1)) * 640),
                         0] > 200).sum()) for b in range(4)]
        assert int(np.argmax(cols)) == (2 * n // 6) % 4, (n, cols)


def test_3d_scene_in_sequence_with_webgl_transition():
    def scene(fill, obj):
        return layer("group", {}, duration=1.2, children=[layer("background", {"fill": fill}), scene3(obj)])
    seq = layer("sequence", {"transitions": [{"preset": "circleOpen", "duration": 0.6,
                                              "params": {"smoothness": 0.1}}]},
                children=[scene("#c1121f", box3("#ffffff")),
                          scene("#003049", entry("primitive", {"shape": "torus", "size": [1.6, 1.6, 1.6],
                                                               "color": "#ffd166", "material": "basic"}))])
    f = run("3d_sequence", comp_of(seq, duration=1.8), [5, 22, 27, 32, 50])
    red = lambda im: float(((im[..., 0] > 150) & (im[..., 2] < 80) & (im[..., 1] < 80)).mean())  # noqa: E731
    blue = lambda im: float(((im[..., 2] > 30) & (im[..., 0] < 30)).mean())  # noqa: E731
    yellow = lambda im: int(((im[..., 0] > 200) & (im[..., 1] > 170) & (im[..., 2] < 140)).sum())  # noqa: E731
    assert red(f[5]) > 0.5 and lit(f[5]) > 500 and blue(f[50]) > 0.5 and yellow(f[50]) > 500
    assert red(f[27]) > 0.05 and blue(f[27]) > 0.05, ("both scenes mid-transition", red(f[27]), blue(f[27]))
    assert yellow(f[27]) > 50, "the incoming 3D scene draws inside the transition"


def test_3d_scene_under_camera_and_motion_blur():
    def grp(camera=True):
        mover = box3(size=(0.6, 0.6, 0.6), chain=[entry("animate", {"property": "x",
                                                                    "value": keyframes((0, -3.0), (2, 3.0))})])
        inner = layer("background", {"fill": {"type": "linear", "angle": 90, "stops": [[0, "#102030"],
                                                                                       [1, "#304050"]]}})
        chain = [entry("camera", {"preset": "pushIn", "amount": 0.3})] if camera else []
        return layer("group", {}, children=[inner, scene3(mover)], chain=chain)
    flat = run("3d_no_camera", comp_of(grp(False)), [45])[45]
    cam = run("3d_camera", comp_of(grp()), [0, 30, 45])
    assert lit(cam[45]) > 1.2 * lit(flat), ("the camera pushes in on the 3D layer", lit(flat), lit(cam[45]))
    sharp = run("3d_sharp", comp_of(grp(False), fps=10), [5, 10])
    blur = run("3d_blur", comp_of(grp(False), fps=10, blur={"samples": 8, "shutter": 180}), [0, 5, 10, 19])
    for n in (5, 10):
        s, b = sharp[n][..., :3].max(-1), blur[n][..., :3].max(-1)
        mid_s, mid_b = int(((s > 120) & (s < 220)).sum()), int(((b > 120) & (b < 220)).sum())
        assert mid_b > 1.6 * mid_s + 30, (n, mid_s, mid_b)
        cs, cb = (np.argwhere(x > 120).mean(0)[1] for x in (s, b))
        assert abs(cs - cb) < 6, (n, cs, cb)


LEVEL_GLSL = """#version 300 es
precision highp float;
uniform float u_level;
out vec4 fragColor0;
void main() { fragColor0 = vec4(u_level, 0.0, 0.0, 1.0); }
"""


def test_audio_feature_drives_3d_effect_and_shader():
    obj = box3(size=(0.8, 0.8, 0.8), chain=[entry("animate", {"property": "scale", "value": click_value(0.6, 1.6)}),
                                             entry("animate", {"property": "rotation_x", "value": click_value(0, 40)})])
    glow = entry("effect", {"name": "glow", "radius": 0.03, "intensity": click_value(0.0, 2.0), "color": "#00e5ff"})
    shader = layer("shader", {"code": LEVEL_GLSL, "uniforms": {"level": click_value(0.0, 1.0)}, "width": 0.2,
                              "height": 0.3}, chain=[entry("transform", {"x": 0.12, "y": 0.2})])
    f = run("audio_drives_3d", comp_of(scene3(obj, chain=[glow]), shader), [0, 12, 24, 27, 45, 59])
    red = [int(f[n][int(0.2 * H), int(0.12 * W), 0]) for n in (12, 24)]
    assert red[0] > red[1] + 100, f"the shader uniform follows the clicks: {red}"
    centre = (slice(int(0.15 * H), int(0.85 * H)), slice(int(0.3 * W), int(0.7 * W)))
    size = [lit(f[n][centre]) for n in (12, 24, 27)]
    assert size[0] > 1.5 * size[1] and size[2] > 1.5 * size[1], f"the object's scale follows the clicks: {size}"
    glow_px = [cyan(f[n]) for n in (12, 24)]
    assert glow_px[0] > glow_px[1] + 100, f"the effect param follows the clicks: {glow_px}"


def test_spectrum_layer_with_effect_and_mask():
    sig = AFX.sweep(80, 12000, 2.0)
    lv = af.smooth(af.shape(af.multiband(sig, AFX.SR, 16), normalize="global", scale="db"), 0.02, 0.2)
    levels = entry("audio", {"values": [[round(float(x), 4) for x in row] for row in lv], "rate": af.HOP_RATE,
                             "start": 0.0, "rest": [0.0] * 16})
    spec = layer("spectrum", {"levels": levels, "width": 0.8, "height": 0.5, "fill": "#ffffff", "peak_hold": 0.3},
                 chain=[entry("effect", {"name": "glow", "radius": 0.02, "intensity": 1.5, "color": "#00e5ff"}),
                        entry("mask", {"shape": "rect", "width": 0.5, "height": 1.0, "x": 0.25})])
    f = run("spectrum_fx", comp_of(spec), [6, 30, 54])
    cols = lambda im: np.nonzero((im[..., :3].min(-1) > 200).any(0))[0]  # noqa: E731
    for n in (6, 30, 54):
        c = cols(f[n])
        assert len(c) and c.max() < 0.55 * W, (n, "the mask keeps the left half", c.max() if len(c) else None)
    assert cyan(f[30]) > 50 and changed(f[6], f[54]) > 200


def test_av_sync_tracks_video_sound_and_remapped_precomp(resolver, tmp_path):
    inp = resolver.roots["input"]
    write_beeps(inp / "top.wav", 3.4, [0.4, 2.2], rate=48000)
    write_beeps(inp / "inner.wav", 2.0, [1.2], rate=48000)
    make_video(inp / "clip.mp4", seconds=1.0)
    flash = lambda t, d=1 / 30: layer("background", {"fill": "#ffffff"}, start=t, duration=d)  # noqa: E731
    inner = composition([flash(1.2, 2 / 30)], width=640, height=360, fps=30, duration=2.0,
                        audio=[audio_track("input:inner.wav")])
    comp = composition([layer("background", {"fill": "#000000"}), flash(0.4), flash(2.2),
                        layer("precomp", {"composition": inner}, start=0.8, duration=1.0,
                              chain=[entry("timeRemap", {"speed": 2.0})]),
                        layer("video", {"src": "input:clip.mp4", "audio": True}, start=2.6)],
                       width=640, height=360, fps=30, duration=3.4, audio=[audio_track("input:top.wav")])
    out = tmp_path / "sync.mp4"
    r = render_video(comp, out, resolver=resolver)
    assert not r.page_errors and r.audio, r.page_errors
    flashes = flash_times(out)
    beeps, _ = beep_times(out)
    assert len(flashes) == 3 and all(abs(a - b) < 0.034 for a, b in zip(flashes, [0.4, 1.4, 2.2])), flashes
    assert len(beeps) == 4 and all(abs(a - b) < 0.012 for a, b in zip(beeps, [0.4, 1.4, 2.2, 2.6])), beeps
    with av.open(str(out)) as c:
        frames = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
    codes = [read_code(frames[78 + k]) for k in range(20)]
    assert codes == list(range(20)), f"the video layer shows its source frames from 2.6 s: {codes}"
    def pcm(p):
        with av.open(str(p)) as c:
            return np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)
    blurred = dict(comp, canvas={**comp["canvas"], "motion_blur": {"samples": 4, "shutter": 180}})
    out2 = tmp_path / "sync_blur.mp4"
    assert not render_video(blurred, out2, resolver=resolver).page_errors
    a, b = pcm(out), pcm(out2)
    assert a.shape == b.shape and np.array_equal(a, b), "motion blur sub-frames leave the mix as it is"
