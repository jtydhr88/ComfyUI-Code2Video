from __future__ import annotations

import wave

import av
import numpy as np
import pytest

from code2video.render import motion_blur, render_range, render_video, reuse
from code2video.render.cues import vtt
from code2video.render.encode import VideoWriter
from code2video.render.master import ProRes, files, pcm24
from code2video.schema.build import audio_track, composition, keyframes, layer
from tests import audio_fixtures as fx

BOTH_BACKENDS = True
W, H, FPS = 320, 180, 24
WORDS = [{"text": "Rain", "start": 0.1, "end": 0.3}, {"text": "&", "start": 0.3, "end": 0.35}, {"text": "wind", "start": 0.35, "end": 0.5},
         {"text": "Sun", "start": 0.7, "end": 0.9, "new_page": True}]


def film(layers=(), audio=None, duration=1.0, background="#203040", **canvas):
    slope = {"type": "linear", "angle": 90, "stops": [[0, "#000000"], [1, "#ffffff"]]}
    bar = layer("shape", {"shape": "rect", "width": 1.0, "height": 0.4, "fill": slope}, chain=[
        {"v": 1, "kind": "transform", "params": {"x": keyframes((0, 0.4), (1, 0.6)), "y": 0.3}}])
    comp = composition([bar, *layers], width=W, height=H, fps=FPS, duration=duration, background=background, audio=audio)
    comp["canvas"].update(canvas)
    return comp


def tone(resolver):
    fx.write(resolver.roots["input"] / "tone.wav", fx.tone(440, 1.0, sr=48000))
    return [audio_track("input:tone.wav")]


def rgba(f):
    assert (f.colorspace, f.color_primaries, f.color_trc, f.color_range) == (1, 1, 1, 1)
    full = 2 ** (f.format.components[0].bits - 8)
    planes = [np.frombuffer(p, np.uint16).reshape(p.height, -1)[:, :p.width] / full for p in f.planes]
    y, u, v = (planes[0] - 16) / 219, *((p.repeat(f.width // p.shape[1], 1) - 128) / 224 for p in planes[1:3])
    alpha = [planes[3] * full / (2 ** (8 + np.log2(full)) - 1)] if len(planes) > 3 else []
    return np.dstack([y + 1.5748 * v, y - 0.1873 * u - 0.4681 * v, y + 1.8556 * u, *alpha]) * 255


def pictures(path):
    with av.open(str(path)) as c:
        v = c.streams.video[0]
        return v, [rgba(f) for f in c.decode(v)]


def luma(path):
    with av.open(str(path)) as c:
        return [np.frombuffer(f.planes[0], np.uint16).reshape(f.height, -1)[:, :f.width].copy() for f in c.decode(video=0)]


def same_film(a, b) -> bool:
    seen = []
    for path in (a, b):
        with av.open(str(path)) as c:
            seen.append([f.to_ndarray(format="rgb24").astype(int) for f in c.decode(video=0)])
    far = [np.abs(x - y) for x, y in zip(*seen, strict=True)]
    return max(d.max() for d in far) <= 48 and max(d.mean() for d in far) < 0.5


def heard(path):
    with av.open(str(path)) as c:
        a = c.streams.audio[0]
        return a, np.concatenate([f.to_ndarray() for f in c.decode(a)], 1).reshape(-1, 2) >> 8


def test_a_prores_master_lies_beside_the_same_film(tmp_path, resolver):
    comp = film([layer("captions", {"words": WORDS})], tone(resolver))
    r = render_video(comp, tmp_path / "f.mp4", resolver=resolver, master="prores")
    assert [p.name for p in files(tmp_path / "f.mp4", "prores")] == ["f.mov", "f.vtt"]
    render_video(comp, tmp_path / "alone.mp4", resolver=resolver)
    assert same_film(tmp_path / "f.mp4", tmp_path / "alone.mp4") and r.frames == FPS
    with av.open(str(tmp_path / "f.mov")) as c:
        v, a = c.streams.video[0], c.streams.audio[0]
        cc = v.codec_context
        assert (cc.name, cc.profile, cc.codec_tag, v.pix_fmt, v.frames, v.average_rate) == ("prores", "HQ", "apch", "yuv422p10le", FPS, FPS)
        assert (cc.colorspace, cc.color_primaries, cc.color_trc, cc.color_range) == (1, 1, 1, 1)
        assert (a.codec_context.name, a.rate, a.channels) == ("pcm_s24le", 48000, 2)
        assert a.duration * a.time_base == v.duration * v.time_base == 1
    got = pictures(tmp_path / "f.mov")[1]
    want = render_range(comp, [0, 12, 23], resolver=resolver, transparent=False).images
    for n, img in zip((0, 12, 23), want):
        assert np.abs(got[n] - img[..., :3]).mean() < 1.5


def test_the_sound_of_a_master_has_24_bits(tmp_path):
    ramp = np.stack([np.linspace(-1, 1, 48000), np.linspace(1e-6, 2e-6, 48000)]).astype(np.float32)
    m = ProRes(tmp_path / "a.mov", 64, 48, 24000 / 1001, ramp, False)
    for _ in range(24):
        m.write(np.zeros((48, 64, 3), np.uint8))
    m.close()
    _, got = heard(tmp_path / "a.mov")
    assert len(got) == round(24 * 48000 * 1001 / 24000)
    assert np.array_equal(got[:48000], pcm24(ramp, 48000)) and got[:48000, 1].max() == 17


def test_the_ten_bits_hold_more_than_eight(tmp_path):
    fine = np.repeat(np.repeat(np.linspace(100, 104, 256, dtype=np.float32)[None, :, None], 64, 0), 3, 2)
    m = ProRes(tmp_path / "a.mov", 256, 64, 24, None, False)
    for frame in (fine, np.rint(fine).astype(np.uint8), np.full((64, 256, 3), 255, np.uint8)):
        m.write(frame)
    m.close()
    smooth, coarse, white = luma(tmp_path / "a.mov")
    assert len(np.unique(smooth)) >= 13 and len(np.unique(coarse)) <= 9 and abs(int(white.mean()) - 940) <= 1
    assert np.abs(smooth[32] - (64 + 876 * fine[32, :, 0] / 255)).max() < 1.5


def test_a_transparent_film_is_4444_with_alpha(tmp_path):
    comp = film(background="#ff0000")
    r = render_video(comp, tmp_path / "over.webm", transparent=True, master="prores")
    v, got = pictures(tmp_path / "over.mov")
    assert r.frames == len(got) and v.pix_fmt.startswith("yuva444p1") and v.codec_context.codec_tag == "ap4h"
    want = render_range(comp, [12]).images[0]
    assert np.abs(got[12][..., 3] - want[..., 3]).max() <= 1
    seen = want[..., 3] == 255
    assert np.abs(got[12][seen][:, :3] - want[seen][:, :3]).mean() < 1.5


@pytest.mark.parametrize("transparent", [False, True])
def test_a_picture_sequence_of_sixteen_bits_and_a_wav(tmp_path, resolver, transparent):
    comp = film((), tone(resolver), duration=0.5)
    path = tmp_path / ("v 1.2_00001_" + (".webm" if transparent else ".mp4"))
    render_video(comp, path, resolver=resolver, transparent=transparent, master="png")
    folder, wav = files(path, "png")
    assert wav.name == "v 1.2_00001_.wav" and [p.name for p in sorted(folder.iterdir())] == [f"v 1.2_00001_{n:06}.png" for n in range(1, 13)]
    form = "rgba64be" if transparent else "rgb48be"
    want = render_range(comp, [7], resolver=resolver, transparent=transparent).images[0]
    with av.open(str(folder / "v 1.2_00001_000008.png")) as c:
        f = next(c.decode(video=0))
        assert f.format.name == form
        got = f.reformat(format=form.replace("be", "le")).to_ndarray()
    seen = want[..., 3] > 127 if transparent else np.ones(want.shape[:2], bool)
    assert np.abs(got[seen].astype(int) - want[seen].astype(int) * 257).max() <= 2 * 257
    with wave.open(str(wav)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (2, 3, 48000, 24000)


def test_a_master_takes_the_average_of_a_blurred_frame_with_its_fractions(tmp_path):
    comp = film(duration=0.25, motion_blur={"samples": 8, "shutter": 180})
    render_video(comp, tmp_path / "b.mp4", master="png")
    render_video(comp, tmp_path / "plain.mp4")
    assert same_film(tmp_path / "b.mp4", tmp_path / "plain.mp4")
    with av.open(str(tmp_path / "b" / "b000003.png")) as c:
        got = next(c.decode(video=0)).reformat(format="rgb48le").to_ndarray()
    assert (got % 257 != 0).any() and (got % 257 != 0).mean() > 0.05
    assert len(motion_blur.offsets(comp)) == 8


def test_cues_have_the_times_of_the_film_and_the_lines_on_the_screen():
    long = [{"text": x, "start": i * 0.2, "end": i * 0.2 + 0.2} for i, x in enumerate("one two three four".split())]
    own = layer("captions", {"words": WORDS, "linger": 0.0}, start=1.0)
    inner = composition([layer("captions", {"words": long, "max_chars": 9, "linger": 0.0})], width=W, height=H, fps=FPS, duration=1)
    fast = layer("precomp", {"composition": inner}, start=3.0, chain=[{"v": 1, "kind": "timeRemap", "params": {"speed": 0.5}}], duration=2.0)
    text = vtt(film([own, fast], duration=6.0), [])
    assert text == ("WEBVTT\n\n00:00:01.100 --> 00:00:01.500\nRain &amp; wind\n\n00:00:01.700 --> 00:00:01.900\nSun\n\n"
                    "00:00:03.000 --> 00:00:04.200\none two\nthree\n\n"
                    "00:00:04.200 --> 00:00:04.600\nfour\n")
    assert vtt(film(), []) == ""


def test_a_cancelled_render_leaves_no_file_of_a_master(tmp_path, resolver):
    def stop(i, n):
        if i == 5:
            raise KeyboardInterrupt
    out = tmp_path / "made"
    out.mkdir()
    for kind in ("prores", "png"):
        with pytest.raises(KeyboardInterrupt):
            render_video(film((), tone(resolver)), out / f"{kind}.mp4", resolver=resolver, master=kind, progress=stop)
    assert not list(out.iterdir())


@pytest.mark.neutral
def test_a_kept_render_is_used_while_its_master_is_whole(tmp_path, resolver, monkeypatch):
    monkeypatch.setattr(reuse, "_folder", lambda name: tmp_path / name)
    video = tmp_path / "f.mp4"
    w = VideoWriter(video, 64, 48, 24)
    w.write(np.zeros((48, 64, 3), np.uint8))
    w.close()
    (tmp_path / "f").mkdir()
    for n in range(3):
        (tmp_path / "f" / f"{n}.png").write_bytes(b"x")
    reuse.keep("k", video, resolver, files(video, "png"))
    assert reuse.find("k") == video
    (tmp_path / "f" / "1.png").unlink()
    assert reuse.find("k") is None
