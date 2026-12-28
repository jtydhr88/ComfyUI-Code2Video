from __future__ import annotations

import json
import shutil

import av
import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

from tests.avcheck import beep_times, flash_times, write_beeps
from code2video import speech
from tests import audio_fixtures as fx
from tests.native.preview_media import MEDIA
from tests.comfy_server import ComfyServer
from tests.test_api_workflows import EXAMPLES, decode, run_example

BOTH_BACKENDS = True

FPS = 30


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    write_beeps(media / "c2v_beeps.wav", 1.2, [0.3, 0.9], rate=44100)
    fx.write(media / "c2v_music.wav", fx.drum_loop(120, 8.0)[0])
    fx.write(media / "c2v_voice.wav", fx.speech(fx.WORDS, 6.5))
    fx.write(media / "c2v_click120.wav", fx.click_track(120, 4.0)[0])
    fx.write(media / "c2v_sweep.wav", fx.sweep(60, 12000, 4.0))
    shutil.copyfile(MEDIA / "c2v_speech.wav", media / "c2v_speech.wav")
    for f in media.iterdir():
        srv.upload(f)
    yield srv


def render(comfy, name, tmp_path, w, h, n):
    prompt, hist, path, wall = run_example(comfy, name, tmp_path)
    info, frames = decode(path)
    assert (info["width"], info["height"]) == (w, h) and len(frames) == n
    assert info["audio"] and info["audio"]["codec"] == "aac" and info["audio"]["rate"] == 48000
    print(f"{name}: {wall:.1f}s wall")
    return hist, frames, path


def pcm(path) -> np.ndarray:
    with av.open(str(path)) as c:
        return np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)


def hat_peaks(path, times):
    x = sosfiltfilt(butter(6, 6000, "highpass", fs=48000, output="sos"), pcm(path)[0].astype(np.float64))
    return [float(np.abs(x[int(t * 48000):int((t + 0.05) * 48000)]).max()) for t in times]


def mask(img, rgb, tol=40):
    return np.abs(img.astype(int) - np.array(rgb)).max(-1) < tol


def test_audio_track_example(comfy, tmp_path):
    _, frames, path = render(comfy, "audio_track", tmp_path, 320, 180, 105)
    flashes, (sounds, _) = flash_times(path), beep_times(path)
    print("flashes", flashes, "sounds", sounds)
    assert len(flashes) == len(sounds) == 4
    assert all(abs(f - s) < 1 / FPS for f, s in zip(flashes, sounds)), (flashes, sounds)
    x = pcm(path)
    lr = [np.abs(x[:, int(t * 48000):int((t + 0.04) * 48000)]).max(1) for t in sounds]
    assert abs(lr[0][1] / lr[0][0] - 1) < 0.05, "first track centred"
    assert abs(lr[2][1] / lr[2][0] - 0.5) < 0.05, "second track panned left: right at half"
    assert abs(lr[2][0] / lr[0][0] - 10 ** (-3 / 20)) < 0.05, "second track 3 dB down"


def test_audio_duck_example(comfy, tmp_path):
    _, _, path = render(comfy, "audio_duck", tmp_path, 480, 270, 195)
    free, *ducked = hat_peaks(path, [0.5, 1.0, 1.5, 2.0, 2.5])
    db = 20 * np.log10(np.mean(ducked) / free)
    print(f"music under the voice: {db:.1f} dB")
    assert -15 < db < -9


def test_audio_feature_example(comfy, tmp_path):
    _, f, _ = render(comfy, "audio_feature", tmp_path, 480, 270, 120)
    area = [int(mask(x, (247, 37, 133)).sum()) for x in f]
    for b in (1.25, 2.25, 3.25):
        hit, before = area[round(b * FPS) + 1], area[round((b - 0.12) * FPS)]
        assert hit > 2 * before, (b, hit, before)


def test_beat_grid_example(comfy, tmp_path):
    hist, _, path = render(comfy, "beat_grid", tmp_path, 320, 180, 135)
    flashes, (sounds, _) = flash_times(path), beep_times(path)
    print("flashes", flashes, "sounds", sounds)
    assert len(flashes) == len(sounds) == 8
    assert all(abs(f - s) < 1 / FPS for f, s in zip(flashes, sounds)), (flashes, sounds)
    info = hist["outputs"]["3"]["text"][0]
    print("beat grid:", info)
    assert info.startswith("120.0 BPM, 8 beats")


def test_spectrum_example(comfy, tmp_path):
    _, f, _ = render(comfy, "spectrum", tmp_path, 640, 360, 120)
    region = (slice(54, 234), slice(64, 576))
    tallest = []
    for n in (15, 45, 75, 105):
        lit = (f[n][region].astype(int) - np.array([13, 27, 42])).max(-1) > 60
        cols = [lit[:, int(k * 512 / 16 + 8):int((k + 1) * 512 / 16 - 8)].sum() for k in range(16)]
        tallest.append(int(np.argmax(cols)))
    assert tallest == sorted(tallest) and tallest[-1] - tallest[0] >= 8, tallest
    red = [np.flatnonzero(mask(x[280:335], (255, 0, 0), 60).any(0)) for x in (f[30], f[90])]
    heads = [int(r.mean()) for r in red]
    assert abs(heads[0] - (64 + 0.25 * 512)) < 6 and abs(heads[1] - (64 + 0.75 * 512)) < 6, heads


def test_word_timings_example(comfy, tmp_path):
    hist, f, _ = render(comfy, "word_timings", tmp_path, 640, 360, 210)
    assert json.loads(hist["outputs"]["22"]["text"][0]) == [0.8, 3.3]
    blue = [int(mask(x[:300], (76, 201, 240)).sum()) for x in (f[100], f[105], f[130])]
    assert blue[0] == 0 and blue[2] > 500, f"the chart starts at 3.55 s, when 'chart' is spoken: {blue}"
    spoken = int(mask(f[round(3.7 * FPS)][250:], (255, 214, 10)).sum())
    assert spoken > 30, "the spoken word is highlighted"


def test_transcribe_example(comfy, tmp_path):
    if not speech.whisper_available() or "base" not in speech.whisper_models():
        pytest.skip("no whisper base checkpoint on this machine")
    prompt, hist, path, wall = run_example(comfy, "transcribe", tmp_path)
    words = json.loads(hist["outputs"]["22"]["text"][0])
    text = " ".join(w["text"] for w in words).lower()
    print("transcribed:", text, f"({wall:.1f}s)")
    assert "chart" in text and "revenue" in text
    t_word = speech.find_word(words, "quarter")["start"]
    _, frames = decode(path)
    star = [int(mask(x[:100], (255, 209, 102)).sum()) for x in frames]
    first = next(i for i, s in enumerate(star) if s > 50)
    assert abs(first / FPS - t_word) <= 1 / FPS + 1e-6, (first, t_word)
    fill = [int(mask(x[100:], (255, 209, 102)).sum()) for x in (frames[2], frames[-2])]
    assert fill[0] < fill[1], "karaoke fills as the words are spoken"


def test_music_video_example(comfy, tmp_path):
    _, f, path = render(comfy, "music_video", tmp_path, 640, 360, 240)
    area = [int(mask(x, (247, 37, 133)).sum()) for x in f]
    for b in (2.25, 4.25, 6.25):
        assert area[round(b * FPS) + 1] > 1.5 * area[round((b - 0.12) * FPS)], b
    bars = (slice(int(0.74 * 360), int(0.96 * 360)), slice(32, 608))
    moved = (np.abs(f[60][bars].astype(int) - f[68][bars].astype(int)).max(-1) > 60).mean()
    assert moved > 0.02, f"the spectrum moves: {moved:.3f} of the bar area changed"
    gold = [int(mask(x, (255, 209, 102)).sum()) for x in (f[3], f[30])]
    assert gold[0] == 0 and gold[1] > 50, "the downbeat squares appear on the first downbeat"


def test_narrated_explainer_example(comfy, tmp_path):
    _, f, path = render(comfy, "narrated_explainer", tmp_path, 640, 360, 210)
    free, *ducked = hat_peaks(path, [0.5, 1.0, 1.5, 2.0, 2.5])
    db = 20 * np.log10(np.mean(ducked) / free)
    print(f"music under the narration: {db:.1f} dB")
    assert -17 < db < -10
    blue = [int(mask(x[60:300], (76, 201, 240)).sum()) for x in (f[100], f[140])]
    assert blue[0] == 0 and blue[1] > 500, blue
    assert int(mask(f[round(2.0 * FPS)][250:], (255, 209, 102)).sum()) > 30, "karaoke fill of spoken words"


@pytest.mark.neutral
def test_examples_are_listed():
    names = {p.stem for p in EXAMPLES.glob("*.json")}
    assert {"audio_track", "audio_duck", "audio_feature", "beat_grid", "beat_path", "spectrum", "word_timings", "transcribe",
            "music_video", "narrated_explainer"} <= names
