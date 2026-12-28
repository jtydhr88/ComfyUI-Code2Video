import json
import os
import shutil
from pathlib import Path

import av
import numpy as np
import pytest

from tests import audio_fixtures as AFX
from tests.integration_fixtures import changed, mask, run
from tests.native.preview_media import MEDIA
from tests.test_api_workflows import comfy, decode, run_example  # noqa: F401

BOTH_BACKENDS = True


@pytest.mark.chrome_only
def test_integration_workflow(comfy, tmp_path):
    prompt, hist, path, wall = run_example(comfy, "integration_all", tmp_path)
    assert hist["outputs"]["82"]["text"][0].startswith("OK"), hist["outputs"]["82"]["text"][0]
    info, frames = decode(path)
    assert (info["width"], info["height"]) == (640, 360) and len(frames) == round(4.8 * 24)
    assert min(f.mean() for f in frames) > 5, "black frame"
    sheet = hist["outputs"]["84"]["images"]
    assert len(sheet) == 1
    if os.environ.get("C2V_KEEP"):
        keep = Path(os.environ["C2V_KEEP"])
        keep.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, keep / path.name)
        comfy.download(sheet[0], keep / "integration_all_sheet.png")
    hsv_sat = lambda f: float((f.max(-1).astype(int) - f.min(-1)).mean())  # noqa: E731
    d_adj, d_after = frames[round(4.0 * 24)], frames[round(4.7 * 24)]
    assert hsv_sat(d_adj) < 0.5 * hsv_sat(d_after), (hsv_sat(d_adj), hsv_sat(d_after))
    print(f"integration_all: {wall:.1f}s wall")


def test_integration_3d_audio_workflow(comfy, tmp_path):
    fx_music, beats = AFX.drum_loop(120, 8.0)
    for name, sig in (("c2v_music.wav", fx_music), ("c2v_voice.wav", AFX.speech(AFX.WORDS, 6.5))):
        comfy.upload(AFX.write(tmp_path / name, sig))
    prompt, hist, path, wall = run_example(comfy, "integration_3d_audio", tmp_path)
    assert hist["outputs"]["61"]["text"][0].startswith("OK"), hist["outputs"]["61"]["text"][0]
    info, frames = decode(path)
    assert (info["width"], info["height"]) == (640, 360) and len(frames) == 120
    assert info["audio"] and info["audio"]["codec"] == "aac" and abs(info["audio"]["duration"] - 4.0) < 0.05
    if os.environ.get("C2V_KEEP"):
        keep = Path(os.environ["C2V_KEEP"])
        keep.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, keep / path.name)
        comfy.download(hist["outputs"]["63"]["images"][0], keep / "integration_3d_audio_sheet.png")
    beats = [b for b in beats if b < 3.9]
    flash = [float(f[int(0.07 * 360):int(0.17 * 360), int(0.05 * 640):int(0.11 * 640)].min()) > 200 for f in frames]
    onsets = [i / 30 for i in range(1, 120) if flash[i] and not flash[i - 1]] + ([0.0] if flash[0] else [])
    assert len(onsets) == len(beats) and all(abs(a - b) < 1 / 30 + 0.005 for a, b in zip(sorted(onsets), beats)), \
        (sorted(onsets), beats)
    with av.open(str(path)) as c:
        pcm = np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)[0]
    from scipy.signal import butter, sosfilt
    low = np.abs(sosfilt(butter(4, 120, "lowpass", fs=48000, output="sos"), pcm.astype(np.float64)))
    kicks = [b for b in beats if low[int((b - 0.03) * 48000):int((b - 0.005) * 48000)].max()
             < 0.5 * low[int(b * 48000):int((b + 0.05) * 48000)].max()]
    assert len(kicks) == len(beats), "every kick starts in the mix at its beat time (A/V sync)"
    centre = (slice(40, 330), slice(150, 550))
    torus = lambda f: f[centre][..., :3].min(-1) > 200  # noqa: E731
    on = [int(torus(frames[round(b * 30) + 2]).sum()) for b in beats[:6]]
    off = [int(torus(frames[round((b + 0.4) * 30)]).sum()) for b in beats[:6]]
    assert min(on) > 1.5 * max(off), ("the Audio Feature drives the 3D scale", on, off)
    cx = np.nonzero(torus(frames[45]))[1].mean() + 150
    assert abs(cx - 361) < 6, ("Transform 3D x = 0.5 moves the torus 0.5 units (41 px) right", cx)
    f45 = frames[45][centre].astype(int)
    halo = int(((f45[..., 0] > f45[..., 1] + 40) & (f45[..., 2] > f45[..., 1] + 40) & (f45[..., 0] > 60)).sum())
    assert halo > 500, ("glow on the 3D layer", halo)
    box = (slice(110, 250), slice(20, 200))
    chart = lambda f: int(((f[box][..., 0] > 200) & (f[box][..., 1] < 90) & (f[box][..., 2] > 100)).sum())  # noqa: E731
    assert chart(frames[45]) < 20 and chart(frames[78]) > 400, \
        ("Word Timings start the chart at 1.6 s", chart(frames[45]), chart(frames[78]))
    band = (slice(int(0.8 * 360), int(0.96 * 360)), slice(int(0.1 * 640), int(0.9 * 640)))
    gold = [int(mask(f[band], (255, 209, 102), 40).sum()) for f in (frames[30], frames[38], frames[90])]
    assert min(gold) > 300 and changed(frames[30][band], frames[38][band]) > 100, gold
    print(f"integration_3d_audio: {wall:.1f}s wall")


def test_transcribe_drives_3d_scene_and_captions(comfy, tmp_path):
    from code2video import speech
    if not speech.whisper_available() or "base" not in speech.whisper_models():
        pytest.skip("no whisper base checkpoint on this machine")
    shutil.copyfile(MEDIA / "c2v_speech.wav", tmp_path / "c2v_say.wav")
    comfy.upload(tmp_path / "c2v_say.wav")
    prompt = {
        "1": {"class_type": "LoadAudio", "inputs": {"audio": "c2v_say.wav"}},
        "2": {"class_type": "C2V_Transcribe", "inputs": {"audio": ["1", 0], "model": "base", "language": "en"}},
        "3": {"class_type": "C2V_WordTimings", "inputs": {"timings": ["2", 0], "word": "revenue"}},
        "5": {"class_type": "C2V_3DPrimitive", "inputs": {"shape": "box", "width": 1.2, "height": 1.2, "depth": 1.2,
                                                          "color": "#ff4040", "material": "basic"}},
        "6": {"class_type": "C2V_3DScene", "inputs": {"objects.object0": ["5", 0], "start": ["3", 1]}},
        "7": {"class_type": "C2V_CaptionsLayer", "inputs": {"captions": ["2", 0], "size": 0.07, "color": "#ffffff",
                                                            "highlight": "color", "highlight_color": "#ffd60a",
                                                            "position": "bottom"}},
        "8": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#101820"}},
        "9": {"class_type": "C2V_Composition", "inputs": {"width": 320, "height": 180, "fps": 10, "duration": 0,
                                                          "background": "#000000", "layers.layer0": ["8", 0],
                                                          "layers.layer1": ["6", 0], "layers.layer2": ["7", 0]}},
        "10": {"class_type": "C2V_CompositionToJSON", "inputs": {"composition": ["9", 0]}},
    }
    h = comfy.run(prompt)
    assert h["status"]["status_str"] == "success", h["status"]["messages"]
    comp = json.loads(h["outputs"]["10"]["text"][0])
    t0 = comp["layers"][1]["start"]
    words = comp["layers"][2]["params"]["words"]
    assert 0.3 < t0 < 3.0 and any("revenue" in w["text"].lower() for w in words), (t0, words)
    comp["canvas"]["duration"] = max(comp["canvas"]["duration"], t0 + 1.0)
    f = run("transcribe_3d", comp, [max(int(t0 * 10) - 2, 0), int(t0 * 10) + 3])
    before, after = (f[k] for k in sorted(f))
    red3 = lambda im: int(((im[:126, :, 0] > 200) & (im[:126, :, 1] < 100)).sum())  # noqa: E731
    assert red3(before) == 0 and red3(after) > 300, (red3(before), red3(after))
