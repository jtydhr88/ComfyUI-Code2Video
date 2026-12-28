from __future__ import annotations

import json
from pathlib import Path

import av
import numpy as np
import pytest

from tests import film_example as F
from tests.filled import filled
from tests.prompts import composition

BOTH_BACKENDS = True
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "api" / "film_sections.json"
SECONDS = 4.0


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    media = tmp_path_factory.mktemp("film")
    F.write_media(media, 130.0)
    for f in media.iterdir():
        comfy_session.upload(f)
    return comfy_session


@pytest.mark.neutral
def test_example_is_the_film_of_the_build_script(tmp_path):
    ours, example = (json.loads(p.read_text(encoding="utf-8")) for p in (F.save(tmp_path / "f.json"), EXAMPLE))
    sections = [k for k, n in ours.items() if n["class_type"] == "C2V_Composition"]
    assert len(sections) == 4
    for k in sections:
        assert filled(composition(ours, k)) == filled(composition(example, k))


def _run(comfy, prompt):
    h = comfy.run(prompt, timeout=1800)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-2000:]
    cached = next((m[1]["nodes"] for m in h["status"]["messages"] if m[0] == "execution_cached"), [])
    return h, [k for k in prompt if k not in cached]


def _packets(path):
    with av.open(str(path)) as c:
        return [bytes(p) for p in c.demux(c.streams.video[0]) if p.size]


def test_film_of_sections_caches_unchanged_sections(comfy, tmp_path):
    prompt = F.build(SECONDS).prompt(render=False)
    _run(comfy, prompt)
    renders = [k for k, n in prompt.items() if n["class_type"] == "C2V_RenderComposition"]
    _run(comfy, {"1": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#123456"}},
                 "2": {"class_type": "C2V_Composition", "inputs": {"width": 320, "height": 180, "fps": 10,
                                                                  "duration": 1.0, "background": "#000000",
                                                                  "layers.layer0": ["1", 0]}},
                 "3": {"class_type": "C2V_RenderFrames", "inputs": {"composition": ["2", 0], "times": "0.5"}}})
    h, _ = _run(comfy, prompt)
    assert [h["outputs"][r]["reused"] for r in renders] == [[True]] * len(renders)
    k = next(k for k, n in prompt.items() if n["class_type"] == "C2V_TextLayer" and "What it costs" in n["inputs"]["text"])
    prompt[k]["inputs"]["text"] = "03  What it really costs"
    h, ran = _run(comfy, prompt)
    assert [x for x in ran if x in renders] == [renders[2]]
    assert {prompt[x]["class_type"] for x in ran} == {"C2V_TextLayer", "C2V_Transform", "C2V_Enter", "C2V_Exit",
                                                       "C2V_Composition", "C2V_RenderComposition",
                                                       "ConcatenateVideo", "SaveVideo"}
    save = next(k for k, n in prompt.items() if n["class_type"] == "SaveVideo")
    film = comfy.download(h["outputs"][save]["images"][0], tmp_path / "film.mp4")
    parts = [comfy.download(h["outputs"][r]["images"][0], tmp_path / f"s{i}.mp4") for i, r in enumerate(renders)]
    assert _packets(film) == [p for s in parts for p in _packets(s)]
    with av.open(str(film)) as c:
        assert c.streams.video[0].frames == round(4 * SECONDS * F.FPS)
        a = np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)[0].astype(np.float64)
    d2 = np.abs(np.diff(a, 2))
    calm = d2[int(1.0 * 48000):int(3.0 * 48000)].max()
    for j in range(1, 4):
        i = int(j * SECONDS * 48000)
        assert d2[i - 2400:i + 2400].max() <= 1.2 * calm
