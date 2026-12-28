from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PIL import Image

from code2video.render import encode
from code2video.render.encode import BT709, VideoWriter


def whole(rgb, noise):
    x = rgb[..., :3].astype(np.float32)
    q = x[0::2, 0::2] + x[1::2, 0::2] + x[0::2, 1::2] + x[1::2, 1::2]
    return [np.clip(v, 0, 255).astype(np.uint8) for v in (
        x @ BT709[0] + 16.5 + noise[0], q @ BT709[1] + 128.5 + noise[1], q @ BT709[2] + 128.5 + noise[2])]


def noise_of(w, h):
    rng = np.random.default_rng(0)
    return [rng.random(s, np.float32) - rng.random(s, np.float32) for s in ((h, w), (h // 2, w // 2), (h // 2, w // 2))]


@pytest.mark.parametrize("w, h", [(1920, 1080), (322, 182), (64, 2), (34, 6), (2, 10)])
def test_the_bands_make_the_same_planes(w, h):
    rng = np.random.default_rng(w)
    ramp = np.linspace(0, 255, w * h * 4).reshape(h, w, 4).astype(np.uint8)
    noise = noise_of(w, h)
    with ThreadPoolExecutor(encode.BAND_THREADS) as pool:
        for rgb in (rng.integers(0, 256, (h, w, 3), np.uint8), ramp, np.full((h, w, 3), 255, np.uint8)):
            frame = encode._dithered_yuv420(rgb, noise, pool)
            for p, want in zip(frame.planes, whole(rgb, noise)):
                got = np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width]
                assert np.array_equal(got, want)


def bled_whole(rgba):
    im = Image.fromarray(rgba)
    small = im.resize((max(1, im.width // encode.BLEED), max(1, im.height // encode.BLEED)), Image.BOX)
    near = small.resize(im.size, Image.BILINEAR)
    near.paste(im, mask=im.getchannel("A").point([0] + [255] * 255))
    near.putalpha(im.getchannel("A"))
    return np.asarray(near)


@pytest.mark.parametrize("w, h", [(1920, 1080), (704, 1280), (362, 202), (30, 20)])
def test_the_bands_bleed_the_same_colours(w, h):
    empty = np.zeros((h, w, 4), np.uint8)
    bar, full = empty.copy(), empty.copy()
    bar[-h // 9:, : w // 3] = (255, 200, 90, 255)
    full[:] = np.random.default_rng(w).integers(1, 256, full.shape, np.uint8)
    with ThreadPoolExecutor(encode.BAND_THREADS) as pool:
        for rgba in (empty, bar, full):
            d = np.abs(encode.bled(rgba, pool).astype(int) - bled_whole(rgba)).max(-1)
            seen = rgba[..., 3] > 0
            chroma = seen.reshape(h // 2, 2, w // 2, 2).any((1, 3)).repeat(2, 0).repeat(2, 1)
            assert not d[seen].any() and d[chroma].max(initial=0) <= 8


def test_the_writer_ends_its_threads(tmp_path):
    for end in ("close", "abort"):
        w = VideoWriter(tmp_path / f"{end}.mp4", 64, 48, 30, dither=True)
        w.write(np.zeros((48, 64, 3), np.uint8))
        getattr(w, end)()
        for pool in (w.pool, w.encoder):
            with pytest.raises(RuntimeError):
                pool.submit(print)
    assert [p.name for p in tmp_path.iterdir()] == ["close.mp4"]


def test_a_frame_the_encoder_refuses_stops_the_render(tmp_path, monkeypatch):
    w = VideoWriter(tmp_path / "x.webm", 64, 48, 30, transparent=True)
    monkeypatch.setattr(w, "_encode", lambda frame, frames: 1 / 0)
    w.write(np.zeros((48, 64, 4), np.uint8))
    with pytest.raises(ZeroDivisionError):
        w.write(np.zeros((48, 64, 4), np.uint8))
    w.abort()
    assert not list(tmp_path.iterdir())
