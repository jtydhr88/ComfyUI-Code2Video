from __future__ import annotations

import numpy as np
import pytest

from code2video.preview import engine
from code2video.render import prepare
from code2video.render.audio import RATE, mix, plan, track_signal
from code2video.render.follow import follow
from code2video.render.room import cut, decay, response, reverberant
from code2video.schema import validate
from code2video.schema.build import audio_track, composition, keyframes, layer
from tests import audio_fixtures as fx
from tests.scene_3d import cam, obj

BOTH_BACKENDS = True


def ref(lid, measure="x", **p):
    return {"v": 1, "kind": "ref", "params": {"layer": lid, "measure": measure, **p}}


def tr(**p):
    return {"v": 1, "kind": "transform", "params": p}


def dot(lid, *keys):
    return layer("shape", {"shape": "ellipse", "width": 0.05, "height": 0.05}, id=lid, chain=[tr(x=keyframes(*keys))])


def level(x, t):
    a = int((t - 0.05) * RATE)
    return np.sqrt((x[:, a:a + RATE // 10].astype(np.float64) ** 2).mean(1))


def db(x):
    return 20 * np.log10(x)


@pytest.fixture(autouse=True)
def read_in_the_backend(c2v_backend, monkeypatch):
    if c2v_backend == "chrome":
        monkeypatch.setattr("code2video.render.follow.missing", lambda: ["skia-python"])


@pytest.fixture
def tone(resolver):
    fx.write(resolver.roots["input"] / "tone.wav", fx.tone(440, 3.0, sr=RATE, amp=0.25))
    return "input:tone.wav"


def film(layers, *tracks, duration=2.0):
    return composition(list(layers), width=320, height=180, fps=30, duration=duration, audio=list(tracks))


def played(comp, resolver):
    prep = prepare(comp, resolver=resolver)
    return mix(follow(prep.audio, lambda: prep), comp["canvas"]["duration"])[0]


@pytest.mark.neutral
@pytest.mark.parametrize("size", [0.0, 0.5, 1.0])
def test_the_echo_dies_in_the_time_of_the_room(size):
    room = response(size, RATE)
    left = np.cumsum((room ** 2).sum((0, 1))[::-1])[::-1]
    fall = db(np.sqrt(left / left[0]))
    t60 = 2 * (np.argmax(fall < -35) - np.argmax(fall < -5)) / RATE
    assert 0.8 * decay(size) < t60 < 1.1 * decay(size)
    assert abs((room ** 2).sum() - 2) < 1e-3 and np.array_equal(room, response.__wrapped__(size, RATE))
    assert abs(np.corrcoef(room[0, 0], room[1, 0])[0, 1]) < 0.2


@pytest.mark.neutral
def test_a_dry_share_and_a_wet_share():
    click = np.zeros((2, 100), np.float32)
    click[0, 0] = 1
    out = reverberant(click, 0.25, 0.5, RATE, RATE)
    assert out.shape[1] == RATE and out[0, 0] == 0.75 and not out[1, 0]
    assert abs((out[:, 1:].astype(np.float64) ** 2).sum() / 0.25 ** 2 - 1) < 0.02 and (out[1] ** 2).sum() > 0.01


@pytest.mark.neutral
def test_the_cuts_take_away_twelve_db_an_octave():
    def left(low, high, freq):
        s = np.tile(np.sin(2 * np.pi * freq * np.arange(RATE) / RATE), (2, 1)).astype(np.float32)
        return db(level(cut(s, low, high, RATE), 0.8)[0] / level(s, 0.8)[0])
    assert abs(left(400, 0, 400) + 3) < 0.1 and abs(left(400, 0, 100) + 24) < 0.5 and abs(left(400, 0, 4000)) < 0.1
    assert abs(left(0, 1000, 1000) + 3) < 0.1 and abs(left(0, 1000, 4000) + 24) < 1 and abs(left(0, 1000, 100)) < 0.1
    assert abs(left(0, 96000, 8000)) < 0.1


@pytest.mark.neutral
def test_a_room_rings_on_after_the_track_and_ends_with_its_composition(resolver, tone):
    wet = audio_track(tone, duration=0.5, reverb=0.5, reverb_size=0.5)
    dry = audio_track(tone, duration=0.5)
    out, _ = mix(plan(film([], wet), resolver), 2.0)
    plain, _ = mix(plan(film([], dry), resolver), 2.0)
    assert not plain[:, RATE // 2:].any() and level(out, 0.6).min() > 0.01 and level(out, 1.8).max() < level(out, 0.6).min() / 10
    inner = film([], wet, duration=0.7)
    nested, _ = mix(plan(film([layer("precomp", {"composition": inner}, start=0.2)]), resolver), 2.0)
    assert nested[:, int(0.85 * RATE)].any() and not nested[:, int(0.9 * RATE) + 1:].any()
    alone, start = track_signal(audio_track(tone, start=1.0, duration=0.5, reverb=0.5), resolver)
    assert start == 1.0 and alone.shape[1] > RATE


@pytest.mark.neutral
def test_a_track_without_a_room_or_cuts_is_mixed_bit_for_bit(resolver, tone):
    t = audio_track(tone, start=0.1, pan=0.3, fade_out=0.2, duration=1)
    a, _ = mix(plan(film([], t), resolver), 2.0)
    b, _ = mix(plan(film([], t), resolver), 2.0, heard=lambda p, alone: None)
    assert np.array_equal(a, b)


def test_a_sound_goes_with_a_layer_from_left_to_right(resolver, tone):
    comp = film([dot("ball", (0, 0.1), (2, 0.9))], audio_track(tone, pan=ref("ball", scale=2.0, offset=-1.0)))
    assert validate(comp).ok
    out = played(comp, resolver)
    full = 0.25 / np.sqrt(2)
    for t in (0.2, 0.5, 1.0, 1.5, 1.8):
        pan = 2 * (0.1 + 0.4 * t) - 1
        assert np.allclose(level(out, t), [full * (1 - max(pan, 0)), full * (1 + min(pan, 0))], atol=0.004), t


def test_the_place_is_read_in_the_seconds_of_the_track_and_in_its_own_composition(resolver, tone):
    inner = film([dot("ball", (0, 0.0), (1, 1.0))], audio_track(tone, start=0.5, pan=ref("ball", scale=2.0, offset=-1.0)), duration=1.0)
    nest = layer("precomp", {"composition": inner}, start=0.4, chain=[tr(x=0.9, scale=0.2)])
    out = played(film([nest]), resolver)
    full = 0.25 / np.sqrt(2)
    assert not out[:, :int(0.9 * RATE) - 1].any()
    assert np.allclose(level(out, 1.2), [full * 0.4, full], atol=0.01)


def test_a_sound_grows_quiet_with_the_distance_of_a_3d_object(resolver, tone):
    ball = obj("primitive", [tr(z=keyframes((0, 0), (2, -20)))], shape="sphere", name="ball", material="basic")
    scene = layer("scene3d", {"objects": [ball, cam()], "tone_mapping": "none"}, id="scene")
    for held in (scene, layer("group", {}, id="scene", children=[{k: v for k, v in scene.items() if k != "id"}])):
        out = played(film([held], audio_track(tone, gain=ref("scene", "distance", anchor="ball", scale=-1.0, offset=5.0))), resolver)
        got = [db(level(out, t)[0] / (0.25 / np.sqrt(2))) for t in (0.5, 1.0, 1.5)]
        assert np.allclose(got, [-5, -10, -15], atol=0.1)


def test_a_layer_off_the_screen_gives_the_default(resolver, tone):
    ball = {**dot("ball", (0, 0.0)), "start": 1.0}
    out = played(film([ball], audio_track(tone, gain=ref("ball", scale=0.0, offset=-20.0, default=-6.0))), resolver)
    assert np.allclose(db(level(out, 0.5) / level(out, 1.5)), 14, atol=0.1)


@pytest.mark.neutral
def test_a_layer_that_is_not_there_is_named(resolver, tone):
    bad = film([dot("ball", (0, 0.0))], audio_track(tone, pan=ref("bal")))
    assert any("audio[0]" in i.path and "'bal'" in i.message and "ball" in i.fix for i in validate(bad).errors)
    with pytest.raises(ValueError, match="measured in the Composition"):
        track_signal(audio_track(tone, pan=ref("ball")), resolver)


@pytest.mark.native_only
def test_the_preview_plays_the_sound_where_the_layer_is(resolver, tone, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "MediaResolver", lambda **kw: resolver)
    monkeypatch.setattr(engine, "cache_dir", lambda: tmp_path)
    comp = film([dot("ball", (0, 0.1), (2, 0.9))], audio_track(tone, pan=ref("ball", scale=2.0, offset=-1.0)))
    c = engine.register(comp, {})
    data, _ = engine._mix(c)
    assert np.allclose(data, played(comp, resolver), atol=1e-6)
    assert engine.track_file(c, 0).stat().st_size > RATE


@pytest.mark.neutral
def test_the_node_writes_the_room_and_the_place(resolver, tone, monkeypatch):
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes import audio
    monkeypatch.setattr(audio, "resolver", lambda: resolver)
    at, made = ref("ball", scale=2.0, offset=-1.0), audio.AudioTrackNode
    plain = made.execute(src="tone.wav").args[0]["params"]
    full = made.execute(src="tone.wav", panning=at, pan=0.1, gain=at, low_cut=80.0, reverb=0.2, reverb_size=0.0).args[0]["params"]
    assert plain == {"src": "input:tone.wav", "start": 0.0}
    assert full["pan"]["params"] == {"op": "add", "a": at, "b": 0.1} and full["gain"] == at
    assert (full["low_cut"], full["reverb"], full["reverb_size"]) == (80.0, 0.2, 0.0) and "high_cut" not in full
