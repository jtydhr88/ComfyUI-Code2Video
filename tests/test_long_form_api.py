from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from tests import long_examples as X
from tests.filled import filled
from tests.prompts import composition, register_nodes
from tests.test_api_workflows import EXAMPLES, decode, run_example

BOTH_BACKENDS = True


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    media = tmp_path_factory.mktemp("geo")
    X.write_media(media)
    for f in media.iterdir():
        comfy_session.upload(f)
    return comfy_session


@pytest.mark.neutral
@pytest.mark.parametrize("name", ["chart_steps", "map_regions"])
def test_examples_are_the_film_of_the_builder(name, tmp_path, monkeypatch):
    register_nodes()
    import folder_paths
    X.write_media(tmp_path)
    monkeypatch.setattr(folder_paths, "input_directory", str(tmp_path))
    example = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    assert filled(composition(getattr(X, name)())) == filled(composition(example))


def _bar_top(frame: np.ndarray, x: int) -> int:
    col = frame[:, x, :3].astype(int)
    blue = np.where((col[:, 2] > 200) & (col[:, 1] > 150) & (col[:, 0] < 120))[0]
    return int(blue.min()) if len(blue) else frame.shape[0]


def test_chart_reshapes_in_place(comfy, tmp_path):
    _, _, path, _ = run_example(comfy, "chart_steps", tmp_path)
    _, frames = decode(path)
    x = int(0.1 * 1280 + 0.8 * 1280 * 0.9)
    tops = [_bar_top(frames[int(t * 30)], x) for t in (3.0, 4.6, 6.0, 9.6, 11.5)]
    assert tops[0] > tops[1] > tops[2] > tops[3] and abs(tops[3] - tops[4]) <= 2


def test_regions_fill_year_by_year(comfy, tmp_path):
    _, _, path, _ = run_example(comfy, "map_regions", tmp_path)
    _, frames = decode(path)
    a = (int(0.2 * 1280), int(0.75 * 720))
    red, base = np.array([0xc0, 0x39, 0x2b]), np.array([0x3a, 0x50, 0x6b])
    px = lambda t: frames[int(t * 30)][a[1], a[0], :3].astype(int)
    assert np.abs(px(0.5) - base).max() < 12 and np.abs(px(2.5) - red).max() < 12
    assert np.abs(px(9.5) - np.array([0x27, 0xae, 0x60])).max() < 12
