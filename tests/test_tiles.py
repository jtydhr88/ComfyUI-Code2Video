import sys

import numpy as np
import pytest

from tests.comfy_server import COMFY

if str(COMFY) not in sys.path:
    sys.path.insert(0, str(COMFY))

from code2video.nodes.tiles import DEFAULT_VARY, TileSplit  # noqa: E402
from code2video.render import render_frames  # noqa: E402
from code2video.schema import validate  # noqa: E402
from code2video.schema.build import composition, entry, layer  # noqa: E402

BOTH_BACKENDS = True

W, H = 320, 180
BG = layer("background", {"fill": "#101820"})
PICTURE = layer("shape", {"shape": "rect", "width": 0.5, "height": 0.6, "fill": {"type": "linear", "angle": 90,
                                                                                 "stops": [[0, "#ff006e"], [1, "#3a86ff"]]}})


def split(**kw):
    args = dict(columns=4, rows=3, width=0.0, height=0.0, duration=0.5, delay=0.05, order="random",
                seed=1, easing="easeOutCubic", vary=DEFAULT_VARY)
    args.update(kw)
    return TileSplit.execute(PICTURE, **args).result[0]


@pytest.mark.neutral
def test_tile_split_builds_masked_copies():
    g = split(exit_at=2.0)
    assert g["kind"] == "group" and len(g["children"]) == 12
    kinds = [[e["kind"] for e in c["chain"]] for c in g["children"]]
    assert all(k[-2:] == ["mask", "transform"] for k in kinds)
    assert validate(composition([BG, g], width=W, height=H, duration=3.0)).ok
    with pytest.raises(ValueError, match="property 'spin'"):
        split(vary='[{"property": "spin", "from": 0, "to": 1}]')
    with pytest.raises(ValueError, match="width and height"):
        TileSplit.execute(layer("text", {"text": "x"}), 2, 2, 0.0, 0.0, 0.5, 0.05, "forward", 0,
                          "linear", DEFAULT_VARY)


def test_tile_split_assembles_the_layer_and_flies_apart():
    whole = composition([BG, layer("shape", PICTURE["params"], chain=[entry("transform", {"x": 0.5, "y": 0.5})])],
                        width=W, height=H, duration=3.0)
    tiles = composition([BG, split(exit_at=2.0)], width=W, height=H, duration=3.0)
    ref = render_frames(whole, [1.5]).images[0].astype(int)
    got = render_frames(tiles, [0.1, 1.5, 2.7]).images
    assert np.abs(got[1].astype(int) - ref).mean() < 0.5
    assert np.abs(got[0].astype(int) - ref).mean() > 10 and np.abs(got[2].astype(int) - ref).mean() > 10
