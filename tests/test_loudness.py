import json

import numpy as np
import pytest

from code2video import speech
from code2video.catalogue import _comfy_on_path
from code2video.loudness import RATE, Meter, quiet
from code2video.render.audio import write_wav_float

_comfy_on_path()
from code2video.agent import listen, video  # noqa: E402
from code2video.mcp import media  # noqa: E402

pytestmark = pytest.mark.neutral


def tone(seconds: float, db: float = 0.0, hz: float = 997.0) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return np.stack([np.sin(2 * np.pi * hz * t) * 10 ** (db / 20)] * 2).astype(np.float32)


def result(signal: np.ndarray) -> dict:
    meter = Meter()
    for k in range(0, signal.shape[1], 7001):
        meter.add(signal[:, k:k + 7001])
    return meter.result()


@pytest.mark.parametrize("db", [0, -23, -50])
def test_a_reference_tone_measures_as_bs1770_says(db):
    assert result(tone(4, db))["lufs"] == pytest.approx(db, abs=0.1) and result(tone(4, db))["peak_db"] == pytest.approx(db, abs=0.1)


def test_pauses_do_not_lower_the_loudness_and_are_named():
    hush = np.zeros((2, 3 * RATE), np.float32)
    r = result(np.concatenate([hush, tone(4, -20), hush], 1))
    assert r["lufs"] == pytest.approx(-20, abs=0.5) and sum(r["silent"], []) == pytest.approx([0, 3, 7, 10], abs=0.11)
    assert result(hush) == {"lufs": None, "peak_db": None, "silent": [[0.0, 3.0]]}
    assert Meter().result() == {"lufs": None, "peak_db": None, "silent": []}


def test_a_quiet_sound_is_told_with_the_practice_it_is_held_against():
    assert quiet(-14) is None and quiet(-25) is None
    assert quiet(-30)[0] == quiet(-60)[0] == "info" and "EBU R 128" in quiet(-60)[1]
    assert quiet(None)[0] == "warning"


@pytest.fixture
def track(tmp_path):
    from code2video.render.audio import Placement

    def make(name: str, signal: np.ndarray, **kw) -> Placement:
        file = tmp_path / f"{name}.wav"
        write_wav_float(file, signal, RATE)
        return Placement(file, 0.0, 4.0, 0.0, 1.0, 0.0, 1.0, label=name, **kw)
    return make


def test_every_track_is_measured_as_it_sounds_in_the_film(track):
    facts, found = listen.listen([track("audio[0]", tone(4, -20)), track("audio[1]", tone(4, -20), gain=-30), track("audio[2]", np.zeros((2, 4 * RATE)))], 4.0)
    assert [t["lufs"] for t in facts["tracks"]] == [pytest.approx(-20, abs=.1), pytest.approx(-50, abs=.1), None]
    assert [(f.level, f.where) for f in found] == [("info", "audio[1]"), ("warning", "audio[2]")] and "30.0 LU below audio[0]" in found[0].problem


def test_a_quiet_film_is_the_authors_choice_and_a_silent_one_is_told(track):
    for signal, level, says in ((tone(4, -50), "info", "-50"), (np.zeros((2, 4 * RATE)), "warning", "silent")):
        _, found = listen.listen([track("audio[0]", signal)], 4.0)
        assert [f.level for f in found] == [level] and says in found[0].problem
    _, found = listen.listen([track("layers[0]", np.zeros((2, 4 * RATE)))], 4.0)
    assert [f.level for f in found] == ["info"]


def test_a_mix_over_full_scale_clips():
    found = listen.of_mix(listen.measured(tone(4, 3)))
    assert [f.level for f in found] == ["warning"] and "3 dB above digital full scale" in found[0].problem
    assert listen.of_mix(listen.measured(tone(4, 0))) == []


def test_the_sound_of_a_rendered_file_is_measured(tmp_path):
    from code2video.render.encode import VideoWriter
    w = VideoWriter(tmp_path / "a.mp4", 64, 64, 30, audio_data=tone(2, -50))
    for i in range(60):
        w.write(np.full((64, 64, 3), i * 4, np.uint8))
    w.close()
    sound = video.inspect(tmp_path / "a.mp4")["sound"]
    assert sound["lufs"] == pytest.approx(-50, abs=1) and "ATSC A/85" in sound["quiet"]


def test_a_named_sound_file_is_described(tmp_path, monkeypatch):
    import folder_paths
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(tmp_path))
    monkeypatch.setattr(folder_paths, "get_system_user_directory", lambda name: str(tmp_path / name))
    monkeypatch.setattr(speech, "whisper_models", lambda: {"base": tmp_path})
    words = [{"text": "你好", "start": 0.1, "end": 0.4, "new_page": True}, {"text": "世界", "start": 0.5, "end": 0.9},
             {"text": "one", "start": 1.5, "end": 1.7, "new_page": True}, {"text": "two", "start": 1.8, "end": 2.0}]
    monkeypatch.setattr(speech, "transcribe", lambda *a: {"words": words, "language": "", "detected": ""})
    hits = np.zeros((2, 8 * RATE), np.float32)
    for k in range(2, 14):
        hits[:, k * RATE // 2:k * RATE // 2 + 2400] = tone(0.05, -6, 200)
    write_wav_float(tmp_path / "hits.wav", hits, RATE)
    assert "sound" not in media.listing()["files"][0]
    sound = media.listing("input:hits.wav")["files"][0]["sound"]
    assert sound["bpm"] == pytest.approx(120, abs=1) and sound["silent"][0] == [0.0, 1.0] and "speech" not in sound
    assert len(sound["level"]) == 8 and sound["level"][0] is None and sound["beat_drift"] < 0.02
    assert len(sound["onset_db"]) == len(sound["onsets"]) and max(sound["onset_db"]) == -6
    media._sound.cache_clear()
    speech.heard(hits, RATE, "base")
    assert media.listing("input:hits.wav")["files"][0]["sound"]["speech"] == [{"model": "base", "segments": [
        {"start": 0.1, "end": 0.9, "text": "你好世界"}, {"start": 1.5, "end": 2.0, "text": "one two"}]}]
    whole = media.listing("input:hits.wav")["files"][0]
    assert whole["sound"]["seconds"] == [0, 8] and "next_offset" not in whole and len(json.dumps(whole["sound"])) < 1500
    monkeypatch.setattr(media.films, "PAGE", 100)
    pages, at = [], 0
    while at is not None:
        page = media.listing("input:hits.wav", offset=at)["files"][0]
        pages, at = [*pages, page["sound"]], page.get("next_offset")
    assert len(pages) > 2 and all({k: p[k] for k in ("lufs", "bpm", "silent", "count")} == {k: whole["sound"][k] for k in ("lufs", "bpm", "silent", "count")} for p in pages)
    for k in ("level", "beats", "downbeats", "onsets", "onset_db"):
        assert sum((p[k] for p in pages), []) == whole["sound"][k]
    assert sum((p["speech"][0]["segments"] for p in pages), []) == whole["sound"]["speech"][0]["segments"] and whole["sound"]["count"]["beats"] == len(whole["sound"]["beats"])
