import pytest

import asyncio
from fractions import Fraction

import av
import numpy as np
import torch

from code2video.render import Session, prepare
from code2video.schema.build import composition, entry, layer
from tests.annotate_fixtures import W, comp_of, frames_of, near
from tests.media_fixtures import make_video, read_code

BOTH_BACKENDS = True


def _matte_video(path, n=30, fps=30, w=320, h=180):
    with av.open(str(path), "w") as c:
        s = c.add_stream("libx264", rate=Fraction(fps))
        s.width, s.height, s.pix_fmt = w, h, "yuv420p"
        s.options = {"crf": "1"}
        for i in range(n):
            img = np.zeros((h, w, 3), np.uint8)
            if i % 2 == 0:
                img[:, : w // 2] = 255
            else:
                img[:, w // 2:] = 255
            f = av.VideoFrame.from_ndarray(img, format="rgb24")
            f.pts = i
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)


@pytest.mark.chrome_only
def test_video_matte_is_frame_aligned(resolver):
    make_video(resolver.roots["input"] / "v.mp4", w=640, h=360, seconds=1.0)
    _matte_video(resolver.roots["input"] / "m.mp4")
    vid = layer("video", {"src": "input:v.mp4"}, chain=[entry("videoMatte", {"src": "input:m.mp4"})], duration=1.0)
    comp = composition([layer("background", {"fill": "#ff00ff"}), vid], width=640, height=360, fps=30, duration=1.0)
    prep = prepare(comp, resolver=resolver)

    async def go():
        out = []
        async with Session(prep) as s:
            for f in (0, 1, 2, 7, 6, 13):
                out.append((f, await s.frame(f)))
            rep = await s.check_determinism()
        return out, rep
    out, rep = asyncio.run(go())
    for f, img in out:
        magenta = near(img, (255, 0, 255), 20)
        left, right = magenta[:, :300].mean(), magenta[:, 340:].mean()
        if f % 2 == 0:
            assert left < 0.02 and right > 0.98, (f, left, right)
            assert read_code(img) & 1 == 0
        else:
            assert left > 0.98 and right < 0.02, (f, left, right)
    assert rep["mismatches"] == [], rep


def _alpha_video(path, codec, pix_fmt, n=10, fps=10, w=160, h=90):
    with av.open(str(path), "w") as c:
        s = c.add_stream(codec, rate=Fraction(fps))
        s.width, s.height, s.pix_fmt = w, h, pix_fmt
        s.options = {"profile": "4444"} if codec == "prores_ks" else {"auto-alt-ref": "0", "b": "1M"}
        for i in range(n):
            img = np.zeros((h, w, 4), np.uint8)
            img[..., 0] = 255
            img[:, : w // 4 * (1 + i % 2), 3] = 255
            f = av.VideoFrame.from_ndarray(img, format="rgba")
            f.pts = i
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)


@pytest.mark.parametrize("name,codec,pix_fmt", [("a.mov", "prores_ks", "yuva444p10le"),
                                                ("a.webm", "libvpx-vp9", "yuva420p"),
                                                ("a8.webm", "libvpx", "yuva420p")])
def test_video_alpha_shows_the_layers_below(resolver, name, codec, pix_fmt):
    from code2video.media import probe_video
    _alpha_video(resolver.roots["input"] / name, codec, pix_fmt)
    assert probe_video(resolver.roots["input"] / name)["alpha"]
    vid = layer("video", {"src": f"input:{name}", "width": 1, "height": 1, "fit": "fill"}, duration=1.0)
    comp = composition([layer("background", {"fill": "#0000ff"}), vid], width=320, height=180, fps=10, duration=1.0)
    for i, img in enumerate(frames_of(comp, [0.0, 0.1], resolver=resolver)):
        edge = 80 * (1 + i)
        red, blue = near(img, (255, 0, 0), 30), near(img, (0, 0, 255), 30)
        assert red[:, : edge - 6].mean() > 0.97 and blue[:, edge + 6:].mean() > 0.97, (name, i)


@pytest.mark.neutral
def test_video_without_alpha_stays_jpeg(resolver):
    from pathlib import Path
    from code2video.media import extract_frames
    make_video(resolver.roots["input"] / "v.mp4", w=160, h=90, seconds=0.5)
    info = extract_frames(resolver.roots["input"] / "v.mp4", resolver.cache / "frames")
    assert info["ext"] == "jpg" and (Path(info["dir"]) / "0.jpg").is_file()


def test_image_sequence_plays_frame_accurate_with_straight_or_premultiplied_alpha(resolver, monkeypatch):
    from PIL import Image
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.media import MediaError
    from code2video.nodes import layers
    monkeypatch.setattr(layers, "resolver", lambda: resolver)
    for kind in ("straight", "premultiplied"):
        d = resolver.roots["input"] / kind
        d.mkdir()
        for i in range(12):
            img = np.zeros((90, 160, 4), np.uint8)
            img[:, :10 * (i + 1)] = (255, 0, 0, 255)
            img[:, 10 * (i + 1):10 * (i + 2)] = (0, 128 if kind == "premultiplied" else 255, 0, 128)
            Image.fromarray(img).save(d / f"f_{i + 3:04d}.png")
    for kind in ("straight", "premultiplied"):
        vid = layers.VideoLayer.execute(src=f"{kind}/f_%04d.png", fps=12.0, alpha=kind, width=1.0, height=1.0,
                                        fit="fill").args[0]
        assert abs(vid["duration"] - 1.0) < 1e-6
        comp = composition([layer("background", {"fill": "#0000ff"}), vid], width=320, height=180, fps=24,
                           duration=1.0)
        for t, img in zip((0.0, 0.25, 0.5), frames_of(comp, [0.0, 0.25, 0.5], resolver=resolver)):
            edge = 20 * (int(t * 12) + 1)
            assert near(img, (255, 0, 0), 30)[:, :edge - 2].mean() > 0.97, (kind, t)
            assert near(img, (0, 128, 127), 12)[:, edge + 2:edge + 18].mean() > 0.97, (kind, t, img[90, edge + 10])
            assert near(img, (0, 0, 255), 30)[:, edge + 22:].mean() > 0.97, (kind, t)
    from comfy_extras.nodes_compositing import JoinImageWithAlpha
    from comfy_extras.nodes_video import CreateVideo
    from code2video.nodes import common, handoff
    for mod in (common, handoff):
        monkeypatch.setattr(mod, "resolver", lambda: resolver)
    imgs = torch.zeros(12, 90, 160, 3)
    imgs[..., 0] = 1.0
    masks = torch.ones(12, 90, 160)
    for i in range(12):
        masks[i, :, :10 * (i + 1)] = 0.0
    rgba = JoinImageWithAlpha.execute(imgs, masks).args[0]
    for kw in ({"video": CreateVideo.execute(rgba, 12.0).args[0]},
               {"video": CreateVideo.execute(imgs, 12.0).args[0], "mask": masks, "mask_invert": True}):
        vid = layers.VideoLayer.execute(width=1.0, height=1.0, fit="fill", **kw).args[0]
        comp = composition([layer("background", {"fill": "#0000ff"}), vid], width=320, height=180, fps=24,
                           duration=1.0)
        for t, img in zip((0.0, 0.5), frames_of(comp, [0.0, 0.5], resolver=resolver)):
            edge = 20 * (int(t * 12) + 1)
            assert near(img, (255, 0, 0), 30)[:, :edge - 2].mean() > 0.97, (list(kw), t)
            assert near(img, (0, 0, 255), 30)[:, edge + 2:].mean() > 0.97, (list(kw), t)
    (resolver.roots["input"] / "straight" / "f_0007.png").unlink()
    with pytest.raises(MediaError, match="frame 7 is missing"):
        layers.VideoLayer.execute(src="straight/f_%04d.png")


def test_batch_to_layers_transition_params_and_easing(resolver, monkeypatch):
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes import common, handoff
    for mod in (common, handoff):
        monkeypatch.setattr(mod, "resolver", lambda: resolver)
    imgs = torch.zeros(2, 90, 160, 3)
    imgs[0, ..., 0] = imgs[1, ..., 2] = 1.0
    batch = lambda p: handoff.BatchToLayers.execute(  # noqa: E731
        imgs, "sequence", 1.0, transition="wipeReveal", transition_duration=1.0, easing="easeInOutCubic",
        transition_params=p).args[0]
    for angle, left, right in ((0, (0, 0, 255), (255, 0, 0)), (180, (255, 0, 0), (0, 0, 255))):
        out = batch('{"angle": %d, "softness": 0, "edge_width": 0}' % angle)
        for t, p in ((0.3, 0.108), (0.5, 0.5)):
            img = frames_of(comp_of(out, duration=1.0), [t], resolver=resolver)[0]
            x = round(W * (p if angle == 0 else 1 - p))
            assert near(img, left, 6)[:, :x - 2].all() and near(img, right, 6)[:, x + 2:].all(), (angle, t)
    with pytest.raises(ValueError, match="transition 'wipeReveal' has no param 'edge'"):
        batch('{"edge": 0}')


def test_depth_split_layers_recompose_the_image():
    from code2video.depthsplit import depth_split
    h, w = 90, 160
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.stack([xx / w, yy / h, 0.5 + 0 * xx], -1).astype(np.float32)
    depth = (xx / w).astype(np.float32)
    depth[30:60, 60:100] = 1.0
    parts, centres = depth_split(torch.from_numpy(img)[None], torch.from_numpy(depth)[None, ..., None].repeat(1, 1, 1, 3),
                                 4, softness=0.02)
    assert len(parts) == 4 and centres == sorted(centres)
    out = np.zeros_like(img)
    for p in parts:
        a = p[..., 3:]
        out = p[..., :3] * a + out * (1 - a)
    assert np.abs(out - img).max() < 0.02, np.abs(out - img).max()
    assert parts[0][..., 3].min() == 1, "the farthest layer is opaque everywhere"
    far = parts[0][30:60, 60:100, :3]
    assert np.abs(far - img[30:60, 60:100]).mean() > 0.01 and far.std() < img.std(), "the hole is filled from its edges"
    plate = np.full_like(img, 0.25)
    mask = np.zeros((h, w), np.float32)
    mask[25:65, 55:105] = 1
    parts2, _ = depth_split(torch.from_numpy(img)[None], torch.from_numpy(depth)[None, ..., None].repeat(1, 1, 1, 3),
                            4, softness=0.02, plate=torch.from_numpy(plate)[None], plate_mask=torch.from_numpy(mask)[None])
    for p in parts2[:3]:
        assert np.abs(p[34:56, 64:96, :3] - 0.25).max() < 1e-5, "behind the subject the layers show the plate"
    assert np.array_equal(parts2[3], parts[3]), "the nearest layer is unchanged"
    assert np.array_equal(parts2[0][:, :50], parts[0][:, :50]), "outside the plate mask nothing changes"
