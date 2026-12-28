from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path

import numpy as np
import torch
from comfy_api.latest import io, ui

from .. import audiofeatures as af
from .. import captions as cap
from .. import speech
from ..input_files import file_widget
from ..preview.sound import components
from ..render.audio import RATE, mix, plan, track_signal, write_wav_float
from ..schema.build import entry
from ..schema.constants import NEVER
from .common import (BIG, CAT, AnimValue, AudioTrack, Layer, NothingYet, layer_out, norm_src, number, param_input, parse_fill,
                     parse_json, resolver, src_mtime, timing_inputs, video_ref)

ACAT = f"{CAT}/Audio"


def video_sound(video) -> dict:
    sound = components(video)[1][0]
    if sound is None:
        raise ValueError("this video has no sound")
    return sound


def audio_ref(audio) -> str:
    if hasattr(audio, "get_stream_source"):
        return video_ref(audio)
    data, sr = af.from_comfy_audio(audio)
    fd, tmp = tempfile.mkstemp(prefix="c2v-audio-", suffix=".wav")
    os.close(fd)
    try:
        write_wav_float(tmp, data, sr)
        return resolver().store_file(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)


def analysis_input(audio, start: float) -> tuple[np.ndarray, int, float]:
    if hasattr(audio, "get_stream_source"):
        audio = video_sound(audio)
    if isinstance(audio, dict) and "waveform" in audio:
        sig, sr = af.from_comfy_audio(audio)
        return sig, sr, start
    if isinstance(audio, dict) and audio.get("kind") == "track":
        sig, t0 = track_signal(audio, resolver())
        return sig, 48000, t0
    raise ValueError("expected an AUDIO, a VIDEO or a C2V_AUDIO_TRACK")


def _r(x: float, n: int = 4) -> float:
    return round(float(x), n)


def _audio_in(optional: bool = False, tip: str = ""):
    return io.MultiType.Input("audio", types=[io.Audio, io.Video, AudioTrack], optional=optional,
                              tooltip=tip or "The sound: from Load Audio, the sound of a video, or an Audio Track, taken as it "
                                             "sounds in the film (trimmed, louder or quieter, looped).")


def _start_in():
    return number("start", 0.0, "When the sound begins in the film, in seconds: the start of its Audio Track. A "
                  "connected Audio Track brings its own.", "s", 0.0)


def _added(value: dict | None, steady: float):
    if value is None:
        return steady
    return {"v": 1, "kind": "math", "params": {"op": "add", "a": value, "b": steady}} if steady else value


class AudioTrackNode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_AudioTrack", display_name="Audio Track", category=ACAT,
            description="Music, narration or an effect for the Composition's audio inputs: placed at start, trimmed, "
                        "made louder or quieter, panned, faded, looped, its lows or highs cut, set in a room.",
            inputs=[io.MultiType.Input("audio", types=[io.Audio, io.Video], optional=True,
                                       tooltip="The sound: from Load Audio, a speech node, or a video, whose sound "
                                               "it plays."),
                    io.String.Input("src", default="", optional=True,
                                    tooltip="A sound or video from ComfyUI's input folder, played when nothing is "
                                            "connected to audio.", extra_dict=file_widget("audio")),
                    param_input("audio", "track", "start", optional=True),
                    param_input("audio", "track", "trim_start", optional=True),
                    param_input("audio", "track", "trim_end", optional=True),
                    param_input("audio", "track", "duration", optional=True),
                    number("gain_db", 0.0, "Louder or quieter: 0 = as recorded, -6 = about half, 6 = about double.", "db"),
                    AnimValue.Input("gain", optional=True,
                                    tooltip="Loudness that changes over time, in dB (Keyframes, Audio Feature, an Anchor that "
                                            "measures the distance of a 3D object, ...); added to gain_db."),
                    param_input("audio", "track", "pan", optional=True),
                    param_input("audio", "track", "fade_in", optional=True),
                    param_input("audio", "track", "fade_out", optional=True),
                    param_input("audio", "track", "loop", optional=True),
                    AnimValue.Input("panning", optional=True,
                                    tooltip="From left to right over time, -1 to 1: Keyframes, or an Anchor on a layer or a 3D object "
                                            "(measure x, scale 2, offset -1), so the sound follows it; added to pan."),
                    *(param_input("audio", "track", n, optional=True) for n in ("low_cut", "high_cut", "reverb", "reverb_size"))],
            outputs=[AudioTrack.Output("track")])

    @classmethod
    def execute(cls, audio=None, src="", start=0.0, trim_start=0.0, trim_end=0.0, duration=0.0, gain_db=0.0, gain=None,
                pan=0.0, fade_in=0.0, fade_out=0.0, loop=False, panning=None, low_cut=0.0, high_cut=0.0, reverb=0.0,
                reverb_size=0.5) -> io.NodeOutput:
        if audio is not None:
            ref = audio_ref(audio)
        elif (src or "").strip():
            ref = norm_src(src)
            resolver().resolve(ref)
        else:
            raise NothingYet("Audio Track: connect a sound to audio or choose a file in src")
        params = {"src": ref, "start": start, "trim_start": trim_start, "trim_end": trim_end, "duration": duration,
                  "gain": _added(gain, gain_db), "pan": _added(panning, pan), "fade_in": fade_in, "fade_out": fade_out, "loop": loop,
                  "low_cut": low_cut, "high_cut": high_cut, "reverb": reverb, **({"reverb_size": reverb_size} if reverb else {})}
        return io.NodeOutput(entry("track", {k: v for k, v in params.items()
                                             if k in ("src", "start", "reverb_size") or v not in (0, 0.0, False)}))

    @classmethod
    def fingerprint_inputs(cls, audio=None, src="", **kw):
        return src_mtime(src) if audio is None and (src or "").strip() else None


class AudioDuck(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_AudioDuck", display_name="Audio Duck", category=ACAT,
            description="Lowers one track (music) while another (narration) sounds. Connect both tracks to the Composition: this node "
                        "returns only the ducked one.",
            inputs=[AudioTrack.Input("main", tooltip="The track that pushes the other one down, such as a narration."),
                    AudioTrack.Input("ducked", tooltip="The track that gets quieter, such as music."),
                    number("depth", 12.0, "How much quieter it gets.", "db", 0.0, optional=False),
                    number("threshold", -35.0, "How loud the main track has to be before the other one goes down; a lower "
                           "number reacts to quieter speech.", "db", optional=False),
                    number("attack", 0.05, "Seconds it takes to go down.", "s", 0.0, optional=False),
                    number("release", 0.4, "Seconds it takes to come back up.", "s", 0.0, optional=False),
                    number("lookahead", 0.05, "How many seconds before the main track gets loud it starts to go down.", "s", 0.0)],
            outputs=[AudioTrack.Output("track")])

    @classmethod
    def execute(cls, main, ducked, depth, threshold, attack, release, lookahead=0.05) -> io.NodeOutput:
        out = copy.deepcopy(ducked)
        p = out.setdefault("params", {})
        p["duck"] = [*(p.get("duck") or []), {"track": copy.deepcopy(main), "depth": depth, "threshold": threshold,
                                              "attack": attack, "release": release, "lookahead": lookahead}]
        return io.NodeOutput(out)


class MixAudio(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_MixAudio", display_name="Mix Audio", category=ACAT,
            description="Mixes audio tracks into one sound, as a Composition does: the soundtrack of a long film made of sections, given to Concatenate Video's "
                        "complete_audio so narration and music run across the section joins.",
            inputs=[io.Autogrow.Input("tracks", template=io.Autogrow.TemplatePrefix(
                        AudioTrack.Input("track"), prefix="track", min=1, max=100),
                        tooltip="Audio tracks, each with its start in seconds of the film."),
                    number("duration", 60.0, "Film length in seconds (the sum of the sections).", "s", 0.01, optional=False)],
            outputs=[io.Audio.Output("audio")])

    @classmethod
    def execute(cls, tracks, duration) -> io.NodeOutput:
        warnings: list[str] = []
        comp = {"canvas": {"duration": duration, "fps": 30.0}, "layers": [], "audio": list(tracks.values())}
        data, _ = mix(plan(comp, resolver(), warnings), duration)
        for w in warnings:
            print(f"[Code2Video] {w}")
        return io.NodeOutput({"waveform": torch.from_numpy(np.ascontiguousarray(data))[None], "sample_rate": RATE})


def rate_values(lv: np.ndarray, rate: int) -> np.ndarray:
    if rate >= af.HOP_RATE:
        return lv
    n = int(np.ceil(len(lv) * rate / af.HOP_RATE))
    edges = np.minimum(np.ceil(np.arange(n + 1) * af.HOP_RATE / rate).astype(int), len(lv))
    return np.stack([lv[a:max(b, a + 1)].max(0) for a, b in zip(edges[:-1], edges[1:])])


def audio_value(values: np.ndarray, rate: int, start: float, rest) -> dict:
    vals = [[_r(x, 4) for x in row] for row in values.tolist()] if values.ndim > 1 else [_r(x, 5) for x in values]
    return {"v": 1, "kind": "audio", "params": {"values": vals, "rate": float(rate), "start": _r(start, 6),
                                                "rest": rest}}


class AudioFeature(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_AudioFeature", display_name="Audio Feature", category=ACAT,
            description="Turns the loudness of a sound into a changing value, from min when it is silent to max at its loudest: a "
                        "title that pulses with the bass, a light that flickers with the drums. Connect it to Animate.",
            inputs=[_audio_in(),
                    io.Combo.Input("band", options=["full", "low", "mid", "high", "custom"], default="full",
                                   tooltip="Which part of the sound to follow: low 20-250 Hz (kick drum, bass), mid "
                                           "250-4000 Hz (voices), high 4-16 kHz (cymbals, hiss), full = all of it, "
                                           "custom = low_hz to high_hz."),
                    number("low_hz", 60.0, "custom: lowest frequency; 0 = from the very bottom.", "hz", 0.0, 24000.0, advanced=True),
                    number("high_hz", 150.0, "custom: highest frequency; 0 = to the very top.", "hz", 0.0, 24000.0, advanced=True),
                    number("attack", 0.01, "Seconds the value takes to rise when the sound gets louder.", "s", 0.0, optional=False),
                    number("release", 0.15, "Seconds the value takes to fall when the sound gets quieter.", "s", 0.0, optional=False),
                    number("min", 0.0, "The value while it is silent.", "", optional=False),
                    number("max", 1.0, "The value at the loudest moment.", "", optional=False),
                    number("gate", 0.0, "Sounds quieter than this count as silence, 0-1 of the loudest.", "share", 0.0, 1.0),
                    io.Combo.Input("scale", options=["linear", "db"], default="linear", optional=True,
                                   tooltip="linear reacts mostly to loud moments, db evenly to loud and quiet ones."),
                    io.Boolean.Input("normalize", default=True, optional=True, advanced=True,
                                     tooltip="On: the loudest moment of this sound gives max. Off: only a sound at "
                                             "full level does."),
                    io.Int.Input("rate", default=100, min=10, max=200, optional=True, advanced=True,
                                 tooltip="How many times a second the loudness is measured."),
                    _start_in()],
            outputs=[AnimValue.Output("value")])

    @classmethod
    def execute(cls, audio, band, attack, release, min, max, low_hz=60.0, high_hz=150.0, gate=0.0, scale="linear",
                normalize=True, rate=100, start=0.0) -> io.NodeOutput:
        sig, sr, t0 = analysis_input(audio, start)
        env = af.band_envelope(sig, sr, band, low_hz, high_hz)
        lv = af.smooth(af.shape(env, normalize="global" if normalize else "none", scale=scale, gate=gate),
                       attack, release)
        vals = min + rate_values(lv, rate) * (max - min)
        return io.NodeOutput(audio_value(vals, rate, t0, _r(min, 6)))


class AudioBands(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_AudioBands", display_name="Audio Bands", category=ACAT,
            description="How loud the low, middle and high parts of a sound are at every moment, for the bars of a Spectrum "
                        "Layer.",
            inputs=[_audio_in(),
                    io.Int.Input("bands", default=24, min=1, max=256, tooltip="Number of bands."),
                    number("fmin", 40.0, "Lowest frequency, Hz.", "hz", 1.0, 20000.0),
                    number("fmax", 16000.0, "Highest frequency, Hz.", "hz", 100.0, 24000.0),
                    number("attack", 0.02, "Seconds a bar takes to rise.", "s", 0.0),
                    number("release", 0.25, "Seconds a bar takes to fall.", "s", 0.0),
                    io.Combo.Input("scale", options=["db", "linear"], default="db", optional=True,
                                   tooltip="db shows quiet and loud parts alike, linear mostly the loud ones."),
                    io.Combo.Input("normalize", options=["band", "global", "none"], default="band", optional=True,
                                   tooltip="band: each band reaches 1 at its own loudest point (lively bars); "
                                           "global: the loudest band overall is 1 (true spectrum shape)."),
                    number("gate", 0.0, "Sounds quieter than this give no bar, 0-1 of the loudest.", "share", 0.0, 1.0),
                    io.Int.Input("rate", default=60, min=10, max=200, optional=True, advanced=True,
                                 tooltip="How many times a second the bands are measured."),
                    _start_in()],
            outputs=[AnimValue.Output("levels")])

    @classmethod
    def execute(cls, audio, bands, fmin=40.0, fmax=16000.0, attack=0.02, release=0.25, scale="db",
                normalize="band", gate=0.0, rate=60, start=0.0) -> io.NodeOutput:
        sig, sr, t0 = analysis_input(audio, start)
        mb = af.multiband(sig, sr, bands, fmin, fmax)
        lv = af.smooth(af.shape(mb, normalize=normalize, scale=scale, gate=gate), attack, release)
        return io.NodeOutput(audio_value(rate_values(lv, rate), rate, t0, [0.0] * bands))


class BeatGrid(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_BeatGrid", display_name="Beat Grid", category=f"{CAT}/Timing",
            description="Finds the beat of music: its tempo and the seconds of every beat, first beat of a bar (downbeats) and "
                        "start of a sound (onsets), for the times of Keyframes and Stagger and for Beat Time.",
            inputs=[_audio_in(),
                    io.Combo.Input("method", options=["auto", "librosa", "builtin"], default="auto", optional=True,
                                   tooltip="How the beats are found: auto takes librosa when it is installed, else "
                                           "the built-in way."),
                    io.Int.Input("beats_per_bar", default=4, min=1, max=int(BIG), optional=True,
                                 tooltip="Beats in a bar, for downbeats: 4 for most music, 3 for a waltz."),
                    number("bpm_hint", 120.0, "The tempo you expect, in beats a minute; it decides when twice or half "
                           "that speed would fit too.", "whole", 1.0, advanced=True),
                    io.Int.Input("every", default=1, min=1, max=int(BIG), optional=True,
                                 tooltip="Keep every Nth beat (2 = half time)."),
                    _start_in()],
            outputs=[io.String.Output("beats"), io.Float.Output("bpm"), io.String.Output("downbeats"),
                     io.String.Output("onsets"), io.String.Output("info")], is_output_node=True)

    @classmethod
    def execute(cls, audio, method="auto", beats_per_bar=4, bpm_hint=120.0, every=1, start=0.0) -> io.NodeOutput:
        sig, sr, t0 = analysis_input(audio, start)
        g = af.beat_grid(sig, sr, method=method, beats_per_bar=beats_per_bar, bpm_hint=bpm_hint)
        sh = lambda ts: json.dumps([_r(t + t0) for t in ts])  # noqa: E731
        info = f"{g['bpm']} BPM, {len(g['beats'])} beats, {len(g['onsets'])} onsets; method: {g['method']}"
        return io.NodeOutput(sh(g["beats"][::every]), float(g["bpm"]), sh(g["downbeats"]), sh(g["onsets"]), info,
                             ui=ui.PreviewText(info))


def beat_at(beats: list, x: float) -> float:
    i = min(max(int(np.floor(x)), 0), len(beats) - 2)
    return beats[i] + (x - i) * (beats[i + 1] - beats[i])


class BeatTime(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_BeatTime", display_name="Beat Time", category=f"{CAT}/Timing",
            description="The time of beat N of a Beat Grid list and the length of a span of beats, as numbers for a "
                        "layer's start and duration, so cuts land on the beat. A fractional beat lies between two "
                        "beats (2.5 = halfway from beat 2 to beat 3); before the first and after the last beat the "
                        "nearest beat interval continues. Connect downbeats instead of beats to count in bars.",
            inputs=[io.String.Input("beats", multiline=True, default="",
                                    tooltip="The beats or downbeats of a Beat Grid."),
                    number("beat", 0.0, "Beat number, 0 = the first beat in the list.", "times", step=0.5, optional=False),
                    number("length", 1.0, "How many beats long: duration is the time from beat to beat + length.", "times", step=0.5),
                    number("offset", 0.0, "Seconds added to time.", "s")],
            outputs=[io.Float.Output("time"), io.Float.Output("duration")])

    @classmethod
    def execute(cls, beats, beat, length=1.0, offset=0.0) -> io.NodeOutput:
        ts = parse_json(beats, "beats", None)
        if not isinstance(ts, list) or len(ts) < 2:
            raise ValueError("Beat Time: beats needs a JSON list of at least two times (Beat Grid beats)")
        t = beat_at(ts, beat)
        return io.NodeOutput(_r(t + offset), _r(beat_at(ts, beat + length) - t))


SPECTRUM_OPT = ["bands", "smoothing", "width", "height", "gap", "rounded", "min_height", "line_width", "inner_radius",
                "peak_hold", "peak_fall", "peak_color", "dim_color", "playhead_color"]
SPECTRUM_ADV = {"min_height", "line_width", "inner_radius", "peak_fall", "dim_color", "playhead_color", "gap"}


class SpectrumLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_SpectrumLayer", display_name="Spectrum Layer", category=f"{CAT}/Layers",
            description="Audio bars, mirrored bars, a line or a ring from Audio Bands levels; or, in waveform mode, "
                        "the static waveform of the audio with a moving playhead.",
            inputs=[AnimValue.Input("levels", optional=True, tooltip="spectrum: the output of Audio Bands, which "
                                                                     "moves the bars."),
                    _audio_in(optional=True, tip="waveform: the sound that is drawn. An Audio Track also says "
                                                 "when the playhead starts."),
                    param_input("layer", "spectrum", "mode"), param_input("layer", "spectrum", "style"),
                    io.String.Input("fill", default="#4cc9f0", optional=True,
                                    tooltip="Colour of the bars, or a gradient: {\"type\": \"linear\", "
                                            "\"angle\": 0, \"stops\": [[0, \"#4cc9f0\"], [1, \"#f72585\"]]}."),
                    *[param_input("layer", "spectrum", n, optional=True, advanced=(n in SPECTRUM_ADV) or None)
                      for n in SPECTRUM_OPT],
                    io.Int.Input("columns", default=200, min=8, max=4000, optional=True, advanced=True,
                                 tooltip="waveform: how finely the sound is measured; bands sets how many lines are "
                                         "drawn."),
                    io.String.Input("levels_json", default="", optional=True, advanced=True,
                                    tooltip="Bars that stand still, as a list of heights 0-1, when nothing is "
                                            "connected to levels."),
                    number("audio_start", 0.0, "waveform: when the sound begins in the film, in seconds; an Audio Track "
                           "brings its own.", "s", 0.0, advanced=True),
                    *timing_inputs()],
            outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, mode, style, levels=None, audio=None, fill="#4cc9f0", columns=200, levels_json="",
                audio_start=0.0, start=0.0, duration=0.0, **kw) -> io.NodeOutput:
        params = {"mode": mode, "style": style, "fill": parse_fill(fill), **kw}
        if mode == "waveform":
            if audio is None:
                raise NothingYet("waveform draws a sound: connect one to audio")
            sig, sr, t0 = analysis_input(audio, audio_start)
            params.update(waveform=af.waveform_peaks(sig, columns), wave_start=_r(t0, 6),
                          wave_duration=_r(sig.shape[-1] / sr, 6))
            if not duration:
                duration = max(t0 + sig.shape[-1] / sr - start, 0.0)
        else:
            lv = levels if levels is not None else parse_json(levels_json, "levels_json", None)
            if lv is None:
                raise NothingYet("the bars need a sound: connect Audio Bands to levels")
            params["levels"] = lv
        return io.NodeOutput(layer_out("spectrum", params, start, duration))


class WordTimings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_WordTimings", display_name="Word Timings", category=f"{CAT}/Timing",
            description="Tells when a word is spoken, to start a layer with it, and when every sentence and phrase begins. Reads "
                        "the words of Transcribe or a subtitle file (SRT, WebVTT).",
            inputs=[io.String.Input("timings", multiline=True, default="",
                                    tooltip="The spoken words with their times: connect Transcribe, or paste "
                                            "subtitles (SRT, WebVTT). Seconds count from the start of the speech."),
                    io.String.Input("word", default="", optional=True,
                                    tooltip="Find the first occurrence of this word (case and punctuation ignored); "
                                            "wins over index."),
                    io.Int.Input("index", default=0, min=-100000, max=100000, optional=True,
                                 tooltip="Else the word at this position (0 = first, -1 = last)."),
                    io.Int.Input("occurrence", default=1, min=1, max=1000, optional=True, advanced=True,
                                 tooltip="Which occurrence of word: 1 = the first."),
                    io.Combo.Input("edge", options=["start", "end"], default="start", optional=True,
                                   tooltip="The word's start or end time."),
                    number("offset", 0.0, "Seconds added to time, sentences and phrases: the narration track's "
                                           "start, so they are composition seconds.", "s"),
                    number("pause", 0.35, "A gap this long between words starts a new phrase.", "s", 0.0, advanced=True),
                    io.Combo.Input("missing", options=["error", "never"], default="error", optional=True,
                                   tooltip="When word is empty or is not spoken: error stops with a message; never gives a time after "
                                           "any film's end, so the layer that starts there does not appear.")],
            outputs=[io.String.Output("words"), io.Float.Output("time"), io.String.Output("sentences"),
                     io.String.Output("phrases")])

    @classmethod
    def execute(cls, timings, word="", index=0, occurrence=1, edge="start", offset=0.0, pause=0.35,
                missing="error") -> io.NodeOutput:
        words = cap.parse(timings)
        if not words:
            raise NothingYet("timings is empty: connect Transcribe, or paste subtitles")
        try:
            time = NEVER if missing == "never" and not (word or "").strip() else speech.find_word(words, word or "", index, occurrence)[edge] + offset
        except ValueError as e:
            if missing == "error":
                raise ValueError(f"Word Timings: {e}") from None
            time = NEVER
        sentences, phrases = speech.boundaries(words, pause)
        sh = lambda ts: json.dumps([_r(t + offset) for t in ts])  # noqa: E731
        return io.NodeOutput(json.dumps(words, ensure_ascii=False), _r(time), sh(sentences), sh(phrases))


class Transcribe(io.ComfyNode):
    QUEUE_ONLY = KEEPS_OUTPUT = True

    @classmethod
    def define_schema(cls):
        models = list(speech.whisper_models()) or ["(no whisper model found)"]
        return io.Schema(
            node_id="C2V_Transcribe", display_name="Transcribe (Whisper)", category=ACAT,
            description="Writes down what is said and when, with OpenAI Whisper, with a model already on this computer "
                        "(in models/whisper or ~/.cache/whisper). Connect it to a Captions Layer or Word Timings.",
            inputs=[io.MultiType.Input("audio", types=[io.Audio, io.Video],
                                       tooltip="A core AUDIO, or a VIDEO: its sound is read, its pictures are not."),
                    io.Combo.Input("model", options=models, default="base" if "base" in models else models[0],
                                   tooltip="Memory each takes while it listens, by the table in OpenAI's Whisper README: tiny and base about 1 GB, "
                                           "small 2, medium 5, turbo 6, large 10; without a GPU large-v3 took ComfyUI to 14.7 GB "
                                           "for a clip of 9 s. It is given back afterwards. Speed against large in the same "
                                           "table (English speech on an A100): tiny about 10 times, turbo 8, base 7, small 4, medium 2; the larger ones mishear less."),
                    io.String.Input("language", default="", optional=True,
                                    tooltip="Empty = found from the speech. A code (en, zh, de, ...) forces that "
                                            "language: speech in another one then comes out as invented words."),
                    io.String.Input("prompt", default="", optional=True,
                                    tooltip="Text the transcript continues from: sets script and spelling, e.g. a "
                                            "sentence in simplified Chinese, or names that occur.")],
            outputs=[io.String.Output("words")])

    @classmethod
    def validate_inputs(cls, model) -> bool | str:
        return model is None or not (why := speech.whisper_help(model)) or why

    @classmethod
    def execute(cls, audio, model, language="", prompt="") -> io.NodeOutput:
        said = cls.said(audio, model, language, prompt)
        return io.NodeOutput(json.dumps(said["words"], ensure_ascii=False),
                             ui={"speech": [{k: said[k] for k in ("language", "detected")}]})

    @classmethod
    def said(cls, audio, model, language="", prompt="") -> dict:
        if why := speech.whisper_help(model):
            raise ValueError(why)
        sig, sr = af.from_comfy_audio(video_sound(audio) if hasattr(audio, "get_stream_source") else audio)
        return speech.heard(sig, sr, model, language.strip(), prompt.strip())


NODES = [AudioTrackNode, AudioDuck, MixAudio, AudioFeature, AudioBands, BeatGrid, BeatTime, SpectrumLayer,
         WordTimings, Transcribe]
