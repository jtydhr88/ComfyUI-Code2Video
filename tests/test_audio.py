from __future__ import annotations

import json
import math

import av
import numpy as np
import pytest

from tests.audio_layers import FPS, comp
from tests.avcheck import beep_times, flash_comp, flash_times
from code2video import audiofeatures as af
from code2video import speech
from code2video.kinds import load_all
from code2video.kinds.audio import frame_values, peak_track
from code2video.render import prepare, render_frames, render_video
from code2video.render.audio import CEILING, RATE, decode, decode_range, mix, plan
from code2video.schema import validate
from code2video.schema.build import audio_track, entry, keyframes, layer
from tests import audio_fixtures as fx
from tests.media_fixtures import make_video

BOTH_BACKENDS = True

load_all()


def mixed(c, resolver, warnings=None):
    out, info = mix(plan(c, resolver, warnings), c["canvas"]["duration"])
    return out, info


def spikes(x, thr=0.1):
    return [int(i) for i in np.flatnonzero(np.abs(x) > thr)]


def rms(x, t0, t1):
    a, b = int(t0 * RATE), int(t1 * RATE)
    return float(np.sqrt((x[a:b].astype(np.float64) ** 2).mean()))


@pytest.fixture
def imp(resolver):
    fx.write(resolver.roots["input"] / "imp.wav", fx.impulses([0.1, 0.5], 1.0))
    return "input:imp.wav"


@pytest.mark.neutral
def test_placement_is_sample_exact(resolver, imp):
    inner = comp(1.0, audio=[audio_track(imp, start=0.2)])
    c = comp(4.0, layers=[layer("precomp", {"composition": inner}, start=0.5)], audio=[
        audio_track(imp, start=1.0, trim_start=0.05),
        audio_track(imp, start=2.0, trim_end=0.6, loop=True, duration=1.5)])
    out, _ = mixed(c, resolver)
    want = sorted(round(t * RATE) for t in (0.8, 1.2, 1.05, 1.45, 2.1, 2.5, 2.7, 3.1, 3.3))
    assert spikes(out[0]) == want and spikes(out[1]) == want
    assert np.allclose(out[0, want], 0.5)


@pytest.mark.neutral
def test_time_remap_and_sequence_place_sound(resolver, imp):
    fx.write(resolver.roots["input"] / "tone.wav", fx.tone(440, 2.0))
    inner = comp(1.0, audio=[audio_track(imp)])
    remap = lambda **p: [{"v": 1, "kind": "timeRemap", "params": p}]  # noqa: E731
    rev = layer("precomp", {"composition": inner}, start=0.0, chain=remap(reverse=True))
    off = layer("precomp", {"composition": inner}, start=1.0, chain=remap(offset=0.2))
    seq = layer("sequence", {}, start=2.0, children=[layer("precomp", {"composition": inner}, duration=0.3),
                                                     layer("precomp", {"composition": inner}, duration=1.0)])
    out, _ = mixed(comp(3.5, layers=[rev, off, seq]), resolver)
    got = [round(i / RATE, 3) for i in spikes(out[0])]
    assert got == [0.5, 0.9, 1.3, 2.1, 2.4, 2.8], got
    fast = layer("precomp", {"composition": comp(2.0, audio=[audio_track("input:tone.wav")])}, duration=1.0,
                 chain=remap(speed=2.0))
    out, _ = mixed(comp(1.0, layers=[fast]), resolver)
    spec = np.abs(np.fft.rfft(out[0, 4800:43200]))
    assert abs(np.argmax(spec) * RATE / 38400 - 880) < 3, "speed 2 plays the tone an octave up"
    warnings = []
    curve = layer("precomp", {"composition": inner}, chain=[{"v": 1, "kind": "timeRemap",
                                                              "params": {"curve": keyframes((0, 0), (1, 0.5))}}])
    out, _ = mixed(comp(1.0, layers=[curve]), resolver, warnings)
    assert not out.any() and "time remap curve" in warnings[0]


@pytest.mark.neutral
def test_video_sound_follows_speed(resolver, tmp_path):
    make_video(resolver.roots["input"] / "v.mp4", seconds=2.0, tone=440.0)
    v = layer("video", {"src": "input:v.mp4", "audio": True}, chain=[entry("timeRemap", {"speed": 2.0})], duration=1.0)
    prep = prepare(comp(1.0, layers=[v]), resolver=resolver)
    out, _ = mix(prep.audio, 1.0)
    spec = np.abs(np.fft.rfft(out[0, 4800:43200]))
    assert abs(np.argmax(spec) * RATE / 38400 - 880) < 3
    assert not [w for w in prep.warnings if "not mixed" in w]


@pytest.mark.neutral
def test_gain_pan_and_fades(resolver):
    fx.write(resolver.roots["input"] / "tone.wav", fx.tone(1000, 3.0, amp=0.5))
    t = audio_track("input:tone.wav", gain=keyframes((0, 0), (1, -20)), pan=-1.0, fade_out=0.5, duration=2.0)
    out, _ = mixed(comp(3.0, audio=[t]), resolver)
    a = 0.5 / math.sqrt(2)
    assert abs(rms(out[0], 0.0, 0.05) / a - 10 ** (-0.5 / 20)) < 0.03
    assert abs(rms(out[0], 1.2, 1.4) / a - 0.1) < 0.005
    assert not out[1].any(), "pan -1 leaves the right channel silent"
    assert rms(out[0], 1.75, 1.76) < 0.6 * rms(out[0], 1.2, 1.4) and not out[0, int(2.0 * RATE):].any()
    t2 = audio_track("input:tone.wav", fade_in=1.0, pan=0.5)
    out, _ = mixed(comp(2.0, audio=[t2]), resolver)
    assert abs(rms(out[1], 0.49, 0.51) / a - 0.5) < 0.02 and abs(rms(out[0], 1.5, 1.6) / a - 0.5) < 0.01


@pytest.mark.neutral
def test_limiter_keeps_the_sum_below_the_ceiling(resolver):
    fx.write(resolver.roots["input"] / "loud.wav", fx.tone(300, 1.0, amp=0.7))
    fx.write(resolver.roots["input"] / "quiet.wav", fx.tone(500, 3.0, amp=0.1))
    tracks = [audio_track("input:quiet.wav"), audio_track("input:loud.wav", start=1.5),
              audio_track("input:loud.wav", start=1.5)]
    out, info = mixed(comp(3.0, audio=tracks), resolver)
    raw, _ = mix(plan(comp(3.0, audio=tracks), resolver), 3.0, limiter=False)
    assert info["peak"] > 1.4 and np.abs(out).max() <= CEILING + 1e-6
    assert np.array_equal(out[:, :int(1.4 * RATE)], raw[:, :int(1.4 * RATE)]), "untouched before the loud part"
    assert np.array_equal(out[:, int(2.6 * RATE):], raw[:, int(2.6 * RATE):]), "and again after hold and release"
    assert rms(out[0], 1.7, 2.3) > 0.5, "limited, not silenced"


@pytest.mark.neutral
def test_ducking_lowers_music_under_narration(resolver):
    fx.write(resolver.roots["input"] / "music.wav", fx.tone(200, 6.0, amp=0.2))
    fx.write(resolver.roots["input"] / "voice.wav", fx.speech([("a", 1.0, 2.0), ("b", 3.5, 4.0)], 6.0))
    duck = {"track": audio_track("input:voice.wav"), "depth": 12.0, "threshold": -40.0, "attack": 0.02,
            "release": 0.2, "lookahead": 0.05}
    music = audio_track("input:music.wav", duck=[duck])
    assert validate(comp(6.0, audio=[music])).ok
    out, _ = mixed(comp(6.0, audio=[music]), resolver)
    base = rms(out[0], 0.2, 0.8)
    assert abs(base / (0.2 / math.sqrt(2)) - 1) < 0.01
    assert abs(20 * math.log10(rms(out[0], 1.3, 1.8) / base) + 12) < 1.0
    assert abs(20 * math.log10(rms(out[0], 3.7, 3.9) / base) + 12) < 2.5
    assert rms(out[0], 2.9, 3.3) > 0.95 * base, "recovered between the words"
    assert rms(out[0], 0.96, 1.0) < 0.9 * base, "lookahead starts the duck before the word"


@pytest.mark.neutral
def test_mix_is_bitwise_identical(resolver, imp):
    fx.write(resolver.roots["input"] / "loop.wav", fx.drum_loop(120, 2.0)[0])
    fx.write(resolver.roots["input"] / "voice.wav", fx.speech(fx.WORDS, 6.5))
    music = audio_track("input:loop.wav", loop=True, gain=keyframes((0, -6), (3, 3)), pan=0.3, fade_in=0.5,
                        duck=[{"track": audio_track("input:voice.wav"), "depth": 10}])
    c = comp(6.5, audio=[music, audio_track("input:voice.wav", gain=4), audio_track(imp, start=5.0, volume=3)])
    a, ia = mixed(c, resolver)
    b, ib = mixed(c, resolver)
    assert a.tobytes() == b.tobytes() and ia == ib
    assert ia["reduction_db"] > 0, "this mix is loud enough to exercise the limiter"


@pytest.mark.neutral
def test_decode_range_matches_full_decode(resolver, tmp_path):
    p = fx.write(tmp_path / "s.wav", fx.sweep(100, 8000, 3.0, sr=44100), 44100)
    full = decode(p)
    part, length = decode_range(p, 30000, 90000)
    assert length is None and np.array_equal(part, full[:, 30000:90000])
    tail, length = decode_range(p, 100000)
    assert length == full.shape[1] and np.array_equal(tail, full[:, 100000:])


@pytest.mark.neutral
def test_feature_follows_band_and_frames(resolver):
    x, beats = fx.drum_loop(120, 4.0, pad=False)
    low = af.shape(af.band_envelope(x, fx.SR, "low"))
    high = af.shape(af.band_envelope(x, fx.SR, "high"))
    vals = af.smooth(low, 0.0, 0.1)
    frames = frame_values({"values": vals.tolist(), "rate": af.HOP_RATE, "start": 0.0, "rest": 0.0}, FPS, 120)
    for b in beats:
        n = int(b * FPS)
        assert frames[n] > 0.8 and frames[n] >= max(frames[max(n - 3, 0):n], default=0), (b, frames[n - 3:n + 2])
    t_kick, t_hat = beats[2], beats[2] + 0.25
    assert low[int(t_kick * 200) + 2] > 0.5 and low[int(t_hat * 200) + 2] < 0.2
    assert high[int(t_hat * 200) + 1] > 0.5 and high[int(t_kick * 200) + 2] < 0.1
    shifted = frame_values({"values": [0.0, 1.0, 0.0], "rate": 10, "start": 2.0, "rest": -1.0}, 10, 30)
    assert shifted[19] == -1.0 and shifted[21] == 1.0 and shifted[29] == -1.0


@pytest.mark.neutral
def test_bands_follow_a_sweep():
    x = fx.sweep(60, 12000, 4.0)
    lv = af.shape(af.multiband(x, fx.SR, 16), normalize="global", scale="db")
    peaks = [int(np.argmax(lv[int(t * 200)])) for t in (0.5, 1.5, 2.5, 3.5)]
    assert peaks == sorted(peaks) and peaks[0] <= 3 and peaks[-1] >= 12, peaks


@pytest.mark.neutral
def test_peak_hold():
    lv = [[1.0], [0.0], [0.0], [0.0], [0.0], [0.0]]
    assert [r[0] for r in peak_track(lv, 10, 0.2, 2.0)] == [1.0, 1.0, 1.0, 0.8, 0.6, 0.4]


@pytest.mark.neutral
@pytest.mark.parametrize("bpm", [90, 120, 150])
def test_beat_grid_on_click_tracks(bpm):
    x, clicks = fx.click_track(bpm, 20.0)
    g = af.beat_grid(x, fx.SR, method="builtin")
    b = np.array(g["beats"])
    err = np.array([np.abs(b - c).min() for c in clicks]) * 1000
    print(f"\nbeat grid {bpm} BPM ({g['method']}): {len(b)} beats for {len(clicks)} clicks, mean error "
          f"{err.mean():.2f} ms, max {err.max():.2f} ms, {g['bpm']} BPM")
    assert len(b) == len(clicks) and err.mean() < 2 and err.max() < 3
    assert abs(g["bpm"] - bpm) < 0.3
    assert np.allclose(g["downbeats"], clicks[::4], atol=0.003)
    assert len(g["onsets"]) == len(clicks)


@pytest.mark.neutral
def test_beat_grid_on_a_drum_loop():
    x, beats = fx.drum_loop(128, 12.0)
    g = af.beat_grid(x, fx.SR, method="auto")
    b = np.array(g["beats"])
    err = np.array([np.abs(b - t).min() for t in beats]) * 1000
    print(f"\ndrum loop 128 BPM ({g['method']}): mean error {err.mean():.2f} ms, {g['bpm']} BPM")
    assert abs(g["bpm"] - 128) < 1 and err.mean() < 5 and len(b) >= len(beats) - 1
    assert g["method"].startswith(("librosa", "builtin"))


@pytest.mark.neutral
@pytest.mark.parametrize("method", ["builtin", "librosa"])
@pytest.mark.parametrize("bpm0, bpm1", [(120, 120), (128, 128), (122, 134)])
def test_beats_and_onsets_sit_on_the_first_rise_of_a_kick(method, bpm0, bpm1):
    if method == "librosa":
        pytest.importorskip("librosa")
    hits, dur = fx.drifting_times(bpm0, bpm1, 12.0), 12.5
    x, k = np.random.RandomState(1).randn(int(dur * fx.SR)) * 0.01, fx.kick(fx.SR)
    for t in hits:
        a = int(round(t * fx.SR))
        x[a:a + len(k)] += k[:len(x) - a]
    g = af.beat_grid(x, fx.SR, method=method, bpm_hint=128)
    for name in ("beats", "onsets"):
        late = [min((v - t for v in g[name]), key=abs) * 1000 for t in hits[1:-1]]
        assert max(map(abs, late)) < 2, name


@pytest.mark.neutral
def test_bars_of_equal_beats_open_on_the_first_beat():
    x, beats = fx.drum_loop(120, 8.0)
    g = af.beat_grid(x, fx.SR, method="builtin")
    assert np.allclose(g["beats"][:len(beats)], beats, atol=0.002) and np.allclose(g["downbeats"], beats[::4], atol=0.002)


@pytest.mark.neutral
def test_word_timings():
    words = fx.words_json()
    s, p = speech.boundaries(words, pause=0.35)
    assert s == [0.3, 2.8] and p == [0.3, 2.8, 4.8]
    assert speech.find_word(words, "CHART")["start"] == 3.05
    assert speech.find_word(words, index=-1)["text"] == "next."
    with pytest.raises(ValueError, match="occurs 0"):
        speech.find_word(words, "pie")


@pytest.mark.neutral
def test_beat_time_places_cuts_on_beats():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.audio import BeatTime
    x, _ = fx.click_track(110, 10.0)
    beats = json.dumps([round(float(t), 4) for t in af.beat_grid(x, fx.SR, method="builtin")["beats"]])
    b = json.loads(beats)

    def bt(beat, **kw):
        return BeatTime.execute(beats, beat, **kw).result
    assert bt(4) == (b[4], round(b[5] - b[4], 4))
    assert bt(4, length=4) == (b[4], round(b[8] - b[4], 4))
    t, d = bt(6.5, length=0.5)
    assert t == round((b[6] + b[7]) / 2, 4) and abs(t + d - b[7]) < 1e-3
    n = len(b)
    assert bt(n, offset=4.0)[0] == round(2 * b[-1] - b[-2] + 4.0, 4)
    assert bt(n - 1, length=1)[1] == round(b[-1] - b[-2], 4)
    assert bt(-1)[0] == round(2 * b[0] - b[1], 4)
    with pytest.raises(ValueError, match="at least two"):
        BeatTime.execute("[1.0]", 0)


def beat_keys(keys, times, **kw):
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.animation import Keyframes
    return Keyframes.execute(keys, times=times, **kw).result[0]


@pytest.mark.neutral
def test_keyframes_count_beats():
    def ts(*a, **kw):
        return [k["t"] for k in beat_keys(*a, **kw)["params"]["keys"]]
    beats = "[1.0, 1.5, 2.1, 2.8]"
    assert ts("-1: 0\n0: 1\n1.5: 0\n3: 1\n4: 0", beats, time_unit="beats") == [0.5, 1.0, 1.8, 2.8, 3.5]
    assert ts("0: 0\n0.2: 1", beats) == [1.0, 1.2, 1.5, 1.7, 2.1, 2.3, 2.8, 3.0]
    for times in ("", "[1.0]"):
        with pytest.raises(ValueError, match="at least two times"):
            beat_keys("0: 0\n1: 1", times, time_unit="beats")


@pytest.mark.native_only
@pytest.mark.parametrize("bpm0, bpm1", [(128, 128), (122, 134)])
def test_a_path_in_beats_touches_down_on_the_clicks(bpm0, bpm1):
    dur, fps, start = 9.0, 60, 0.5
    clicks = fx.drifting_times(bpm0, bpm1, dur)
    beats = json.dumps(af.beat_grid(fx.clicks_at(clicks, dur), fx.SR, method="builtin", bpm_hint=128)["beats"])
    keys = "\n".join(f"{b}: 0.8 easeOutQuad\n{b + 0.5}: 0.2 easeInQuad" for b in range(17))
    path = beat_keys(keys, beats, time_unit="beats")
    ball = layer("shape", {"shape": "rect", "width": 0.2, "height": 0.1, "fill": "#ffffff"}, start=start,
                 chain=[entry("animate", {"property": "y", "value": path})])
    errors = []
    for t in clicks[1:16]:
        n = round(t * fps)
        frames = range(n - 6, n + 7)
        imgs = render_frames(comp(dur, [ball], fps=fps, w=64, h=720), [f / fps for f in frames]).images
        ys = [np.flatnonzero(im[..., 0].max(1) > 128).mean() for im in imgs]
        i = int(np.argmax(ys))
        errors.append(frames[i] / fps - t)
        assert ys[i] == pytest.approx(0.8 * 720, abs=32)
    print(f"\n{bpm0}-{bpm1} BPM: touch-down against the click {min(errors) * 1000:.1f} to {max(errors) * 1000:.1f} ms")
    assert max(map(abs, errors)) <= 1 / fps


BEATS = [1.0, 1.5, 2.1, 2.8, 3.4]


def _bar(start=0.0, prop="y", **kw):
    keys = "\n".join(f"{b}: 0.8 linear\n{b + 0.5}: 0.2 linear" for b in range(-3, 8))
    value = beat_keys(keys, json.dumps(BEATS), time_unit="beats")
    return layer("shape", {"shape": "rect", "width": 1.0, "height": 0.02, "fill": "#ffffff"}, start=start,
                 chain=[entry("animate", {"property": prop, "value": value})], **kw)


def _remap(kids, **kw):
    return layer("group", children=kids, start=0.5, chain=[entry("timeRemap", kw)])


def _curve(*keys):
    return {"v": 1, "kind": "keyframes", "params": {"keys": [{"t": t, "value": v, "easing": "linear"} for t, v in keys]}}


def _shots():
    black = layer("background", {"fill": "#000000"})
    return layer("sequence", children=[layer("group", children=[black], duration=0.7),
                                       layer("group", children=[black, _bar(0.1)], duration=5.0)])


def _matte():
    return layer("background", {"fill": "#ffffff"}, start=0.4, chain=[entry("mask", {"mode": "layer", "source": _bar(0.25)})])


def _screen():
    glass = entry("primitive", {"shape": "plane", "size": [2, 2, 1], "material": "basic", "layer": _bar(0.2)})
    eye = entry("camera", {"projection": "orthographic", "ortho_height": 2, "position": [0, 0, 3]})
    return layer("scene3d", {"objects": [glass, eye], "tone_mapping": "none"}, start=0.4)


def _own_remap():
    bar = _bar(0.4)
    size = bar["chain"].pop()["params"]["value"]
    bar["params"].update(height=size, width=1.0)
    bar["chain"] = [entry("timeRemap", {"speed": 1.6, "offset": 0.1})]
    return bar


@pytest.mark.native_only
@pytest.mark.parametrize("made", [
    lambda: _bar(), lambda: _bar(0.25), lambda: _bar(0.9, duration=2.5),
    lambda: layer("group", children=[_bar(0.25)], start=0.6), _shots,
    lambda: layer("precomp", {"composition": comp(5.0, [_bar(0.2)], fps=30, w=64, h=360)}, start=0.3),
    lambda: _remap([_bar(0.25)], speed=2.0, offset=0.2), lambda: _remap([_bar(0.25)], speed=0.5),
    lambda: _remap([_bar(0.25)], reverse=True),
    lambda: _remap([_bar(0.25)], curve=_curve((0, 0), (1.2, 2.5), (4, 3.5))), _matte, _own_remap, _screen,
], ids=["top", "start", "trimmed", "group", "shot", "precomp", "fast", "slow", "backwards", "curve", "matte", "own remap", "3d screen"])
def test_keys_in_beats_find_the_beats_of_the_film(made):
    lyr = made()
    tall = made is _own_remap
    fps, dur = 30, 4.0
    c = comp(dur, [lyr], fps=fps, w=64, h=360)
    half = [(a + b) / 2 for a, b in zip(BEATS, BEATS[1:])]
    imgs = render_frames(c, BEATS[:-1] + half, backend="native").images
    for i, im in enumerate(imgs):
        rows = np.flatnonzero(im[..., 0].max(1) > 128)
        got = (len(rows) if tall else rows.mean()) / 360
        assert got == pytest.approx(0.8 if i < len(BEATS) - 1 else 0.2, abs=0.05), i


@pytest.mark.native_only
def test_one_keyframes_value_drives_layers_with_different_starts():
    a, b = _bar(0.0), _bar(0.55)
    b["chain"][0]["params"]["value"] = a["chain"][0]["params"]["value"]
    for lyr, x in ((a, 0.25), (b, 0.75)):
        lyr["params"]["width"] = 0.4
        lyr["chain"].append(entry("transform", {"x": x}))
    for im in render_frames(comp(4.0, [a, b], fps=30, w=64, h=360), BEATS[:-1], backend="native").images:
        for half in (im[:, :32], im[:, 32:]):
            assert np.flatnonzero(half[..., 0].max(1) > 128).mean() / 360 == pytest.approx(0.8, abs=0.05)


@pytest.mark.neutral
def test_gain_in_beats_and_a_remap_curve_in_beats(resolver):
    from code2video.schema.timing import spans
    fx.write(resolver.roots["input"] / "tone.wav", fx.tone(440, 4.0))
    gain = beat_keys("0: 0 hold\n1: -60 hold\n2: 0", json.dumps(BEATS), time_unit="beats")
    c = comp(4.0, audio=[audio_track("input:tone.wav", start=0.4, gain=gain)])
    x = np.abs(mixed(c, resolver)[0][0])
    loud = lambda t: x[int(t * 48000):int((t + 0.05) * 48000)].max()  # noqa: E731
    assert loud(1.4) > 0.2 and loud(1.55) < 0.01 and loud(2.0) < 0.01 and loud(2.15) > 0.2
    held = beat_keys("0: 0 linear\n1: 1", json.dumps(BEATS), time_unit="beats")
    inner = layer("background", {"fill": "#ffffff"}, start=0.5, duration=9.0)
    s = spans(comp(4.0, [layer("group", children=[inner], start=0.6, chain=[entry("timeRemap", {"curve": held})])], fps=30))[1]
    assert s.start == pytest.approx(1.25, abs=1 / 30 + 1e-6)


@pytest.mark.neutral
def test_validation_of_audio_entries():
    bad = audio_track("input:x.wav", duck=[{"track": {"v": 1, "kind": "track", "params": {}}, "deepth": 3}])
    rep = validate(comp(1.0, audio=[bad]))
    msgs = " ".join(i.message for i in rep.errors)
    assert "unknown duck field 'deepth'" in msgs and "required param 'src'" in msgs
    lyr = layer("spectrum", {"mode": "waveform"})
    rep = validate(comp(1.0, layers=[lyr]))
    assert any("waveform mode needs" in i.message for i in rep.errors)
    a = {"v": 1, "kind": "audio", "params": {"values": ["x"]}}
    rep = validate(comp(1.0, layers=[layer("shape", {}, chain=[{"v": 1, "kind": "animate", "params": {
        "property": "opacity", "value": a}}])]))
    assert any("list of numbers" in i.message for i in rep.errors)


@pytest.mark.chrome_only
def test_python_samples_anims_like_the_runtime():
    import asyncio
    import json

    from code2video import animeval
    from code2video.render import Session
    k = lambda keys: {"v": 1, "kind": "keyframes", "params": {"keys": keys}}  # noqa: E731
    anims = [
        k([{"t": 0, "value": -12, "easing": e}, {"t": 1, "value": 3}]) for e in
        ("easeInOutCubic", "easeOutBack", "easeInOutElastic", "easeOutBounce", [0.3, 0.1, 0.2, 1], "steps(4)",
         "spring(120, 8)", {"lut": [0, 0.7, 0.9, 1]}, "hold", "ease")]
    anims += [
        {"v": 1, "kind": "oscillator", "params": {"wave": w, "frequency": 1.7, "amplitude": 2, "offset": 1, "seed": 3,
                                                  "phase": 0.1}} for w in ("sine", "triangle", "square", "saw", "noise",
                                                                          "wiggle")]
    anims += [{"v": 1, "kind": "spring", "params": {"from": 0, "to": 1, "start": 0.2, "targets": [[0.6, -1], [1.0, 2]]}},
              {"v": 1, "kind": "math", "params": {"op": "remap", "a": anims[0], "in_min": -12, "in_max": 3,
                                                  "out_min": 0, "out_max": 1}},
              {"v": 1, "kind": "math", "params": {"op": "loop", "a": anims[1], "period": 0.4, "loop_start": 0.3}},
              {"v": 1, "kind": "audio", "params": {"values": [0, 1, 0.5, 0.25], "rate": 4, "start": 0.1, "rest": -1,
                                                   "layer_start": 0.2}}]
    times = [i * 0.037 - 0.1 for i in range(45)]

    async def js():
        async with Session(comp(0.5)) as s:
            return await s.page.evaluate(
                f"JSON.stringify({json.dumps(anims)}.map(a => {json.dumps(times)}.map(t => "
                "c2v.util.resolve(a, t, {values: {}, W: 1, H: 1, fps: 30}))))")
    got = json.loads(asyncio.run(js()))
    for a, row in zip(anims, got):
        py = animeval.series(a, times)
        assert np.allclose(py, row, atol=1e-9), (a["kind"], a["params"].get("wave") or a["params"].get("keys"))

def test_av_sync_in_the_render(resolver, tmp_path):
    from tests.avcheck import write_beeps
    write_beeps(resolver.roots["input"] / "beeps.wav", 1.2, [0.3, 0.9], rate=44100)
    inner = comp(1.2, layers=[layer("background", {"fill": "#ffffff"}, start=0.55, duration=1 / FPS)])
    inner["audio"] = [audio_track("input:beeps.wav", start=0.25, duration=0.5)]
    c = flash_comp(4.0, [0.6, 1.2, 2.7, 3.3])
    c["layers"].insert(1, layer("precomp", {"composition": inner}, start=1.6))
    c["audio"] = [audio_track("input:beeps.wav", start=0.4, trim_start=0.1),
                  audio_track("input:beeps.wav", start=2.4, trim_end=0.6, loop=True, duration=1.2)]
    outs = []
    for k in range(2):
        out = tmp_path / f"sync{k}.mp4"
        render_video(c, out, resolver=resolver)
        outs.append(out)
    flashes = flash_times(outs[0])
    sounds, _ = beep_times(outs[0])
    print("flashes", flashes, "sounds", sounds)
    assert len(flashes) == len(sounds) == 5
    assert all(abs(f - s) < 1 / FPS for f, s in zip(flashes, sounds)), (flashes, sounds)

    def pcm(p):
        with av.open(str(p)) as ct:
            return np.concatenate([f.to_ndarray() for f in ct.decode(audio=0)], axis=1)
    assert np.array_equal(pcm(outs[0]), pcm(outs[1])), "two renders give the same audio"
