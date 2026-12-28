import re

import numpy as np
import pytest

from code2video.catalogue import _comfy_on_path
from code2video.render.backend import blender_available
from tests.native.test_blender_models import blender
from tests.test_mcp import Refused, mcp, piece  # noqa: F401

_comfy_on_path()
from code2video.mcp import looking, regions  # noqa: E402

pytestmark = pytest.mark.native_only
needs_blender = pytest.mark.skipif(not blender_available(), reason="no Blender 4.5 or newer on this machine")


def node(kind, part="", **inputs):
    return {"class_type": f"C2V_{kind}", "inputs": inputs, **({"_meta": {"part": part}} if part else {})}


def objects(*keys):
    return {f"objects.object{i}": [k, 0] for i, k in enumerate(keys)}


SQUARE = {
    "tiles": node("3DModel", "Square/Paving", src="tiles.blend", animation="swing"),
    "crate": node("3DPrimitive", "Square/Stall", shape="box", width=0.6, height=0.6, depth=0.6, color="#c08040", position_x=-2, position_y=1, position_z=1),
    "again": node("3DModel", "Square/Stall", src="tiles.blend", scale=0.25, position_x=2.2, position_y=2, position_z=-1.2),
    "turned": node("Transform", "Motion", target=["again", 0], rotation=0),
    "both": node("3DGroup", **objects("crate", "turned")),
    "cam": node("3DCamera", position_x=0.013, position_y=9, position_z=0.018, target_x=0.013, target_y=0, target_z=0.017, fov=30),
    "scene": node("3DScene", engine="blender", samples=8, **objects("tiles", "both", "cam")),
    "words": node("TextLayer", "Words", text="MARKET", size=0.1, color="#ffffff"),
    "comp": node("Composition", width=960, height=540, fps=24, duration=1.5, background="#203040", **{"layers.layer0": ["scene", 0], "layers.layer1": ["words", 0]})}


def test_an_object_is_in_the_part_of_the_node_that_brought_it():
    at = {"layers[0].params.objects[0]": "node tiles (C2V_3DModel)", "layers[0].params.objects[1].params.objects[1]": "node turned (C2V_Transform)"}
    owner = regions.owners(SQUARE, at.get, "0")
    assert [owner(p) for p in ("objects[0]", "objects[1].params.objects[1]", "objects[2]")] == ["Square/Paving", "Square/Stall", ""]


def test_a_part_has_the_numbers_of_the_parts_inside_it():
    rows = [{"part": part, "covers": covers, "pieces": n, "moving": moving} for part, covers, n, moving in (("A", 0.1, 1, 0.0), ("A/B", 0.2, 5, 0.2), ("AB", 0.2, 7, 0.0))]
    facts = [{"t": 1, "result": {"engine": "blender", "smallest_piece_px": 4, "empty": 0.5, "by_part": rows}}]
    assert regions.of_part(facts, "A") == [{"t": 1, "result": {"engine": "blender", "smallest_piece_px": 4, "part": "A", "covers": 0.3, "pieces": 6, "moving": 0.2}}]
    with pytest.raises(ValueError, match="part 'C' has no object"):
        regions.of_part(facts, "C")


@pytest.mark.parametrize("crop, box", [([0, 0, 1, 1], (0, 0, 1920, 1080)), ([0.25, 0.5, 0.5, 1], (480, 540, 960, 1080)),
                                       ([0.1, 0.1, 0.1001, 0.1001], (192, 108, 193, 109))])
def test_a_crop_is_whole_pixels(crop, box):
    assert looking._pixels(crop, {"width": 1920, "height": 1080}) == box


@pytest.fixture(scope="module")
def square(mcp):  # noqa: F811
    blender("blender_scatter.py", mcp.comfy.base / "input" / "tiles.blend", 30, 16, 0.2)
    mcp("film", op="write", film="square", workflow=SQUARE)
    return mcp


@pytest.mark.api
@needs_blender
def test_seen_tells_what_the_camera_sees_of_each_part(square):
    r = square("check", film="square", scene="seen", range=[0.5])
    (fact,) = r["facts"]
    by = {x["part"]: x for x in fact["result"]["by_part"]}
    paving, stall = (by.pop(f"Square/{name}") for name in ("Paving", "Stall"))
    assert not by and "pieces" in r["means"]
    assert paving["covers"] + stall["covers"] + fact["result"]["empty"] == pytest.approx(1, abs=5e-5)
    assert 300 < paving["pieces"] < 485 and 400 < stall["pieces"] < 485
    assert stall["moving"] == 0 < paving["moving"] < paving["covers"]
    (own,) = square("check", film="square", scene="seen", range=[0.5], part="Square/Stall")["facts"]
    assert own["result"] == {"engine": "blender", "smallest_piece_px": 4.0, **stall}
    with pytest.raises(Refused, match="part 'Words' has no object"):
        square("check", film="square", scene="seen", range=[0.5], part="Words")


@pytest.mark.api
@needs_blender
def test_a_model_in_two_scenes_is_in_the_part_of_its_node_in_each(square):
    far = {"yard_tiles": node("3DModel", "Yard/Floor", src="tiles.blend", position_z=1.5), "yard": node("3DScene", engine="blender", samples=8, **objects("yard_tiles", "cam"))}
    comp = {**SQUARE["comp"]["inputs"], "layers.layer1": ["yard", 0]}
    square("film", op="write", film="yards", workflow={**SQUARE, **far, "comp": node("Composition", **comp)})
    first, second = square("check", film="yards", scene="seen", range=[0.5])["facts"]
    assert [[x["part"] for x in f["result"]["by_part"]] for f in (first, second)] == [["Square/Paving", "Square/Stall"], ["Yard/Floor"]]
    (own,) = square("check", film="yards", scene="seen", range=[0.5], part="Yard")["facts"]
    assert own["layer"] == second["layer"] and own["result"]["pieces"] == second["result"]["by_part"][0]["pieces"] > 200


@pytest.mark.api
@needs_blender
def test_seen_is_refused_where_the_render_has_another_engine(square):
    wf = {**SQUARE, "out": node("RenderComposition", composition=["comp", 0], engine_3d="pygfx")}
    square("film", op="write", film="square-fast", workflow=wf)
    with pytest.raises(Refused, match=r"node scene \(C2V_3DScene\).*drawn by pygfx.*instances"):
        square("check", film="square-fast", scene="seen", range=[0.5])


def rgb(picture):
    return np.asarray(picture.convert("RGB"), int)


@pytest.mark.api
def test_a_crop_is_the_region_pixel_for_pixel(mcp):  # noqa: F811
    mcp("film", op="write", film="cropped", workflow=piece("Pixel", 2.0, (1200, 800)))
    mcp("frames", film="cropped", times=[1], each=True)
    whole = rgb(mcp.pictures[1])[240:560, 300:900]
    r = mcp("frames", film="cropped", times=[1], crop=[0.25, 0.3, 0.75, 0.7])
    (cut,) = mcp.pictures
    assert r["crop_px"] == [300, 240, 900, 560] and cut.size == (600, 320) and np.abs(rgb(cut) - whole).mean() < 1.5
    mcp("frames", film="cropped", times=[0.2, 1, 1.5], crop=[0.25, 0.3, 0.75, 0.7])
    (sheet,) = mcp.pictures
    assert sheet.size == (2 * 604 + 4, 2 * 340 + 4) and np.abs(rgb(sheet)[20:340, 608:1208] - whole).mean() < 1.5


@pytest.mark.api
@pytest.mark.parametrize("asked, why", [
    ({"times": [1], "crop": [0, 0, 1, 1]}, "pixel for pixel: take at most 0.783"), ({"times": [1], "crop": [0.5, 0, 0.2, 1]}, "crop is"),
    ({"times": [1], "crop": [0, 0, 0.5, 0.5], "each": True}, "give one of them"), ({"n": 9, "crop": [0, 0, 0.7, 0.9]}, "at most 4"),
    ({"crop": [0, 0, 0.5, 0.5]}, "at moments you name")])
def test_a_crop_that_cannot_be_shown_is_refused(mcp, asked, why):  # noqa: F811
    name = f"wide-{len(why)}"
    mcp("film", op="write", film=name, workflow=piece("Wide", 2.0, (2000, 1000)))
    with pytest.raises(Refused, match=why):
        mcp("frames", film=name, **asked)


@pytest.mark.api
@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (2000, 2400)])
def test_the_share_a_refused_crop_names_is_accepted_wherever_it_starts(mcp, size):  # noqa: F811
    name = f"share-{size[0]}"
    mcp("film", op="write", film=name, workflow=piece("Share", 2.0, size))
    with pytest.raises(Refused) as told:
        mcp("frames", film=name, times=[1], crop=[0, 0, 1, 1])
    w, h = map(float, re.search(r"at most (\S+) of its width and (\S+) of its height", str(told.value)).groups())
    for x, y in ((0, 0), (0.1001 * (w < 1), 0.1001 * (h < 1))):
        r = mcp("frames", film=name, times=[1], crop=[x, y, x + w, y + h])
        assert 1560 < max(np.subtract(r["crop_px"][2:], r["crop_px"][:2])) <= 1568
