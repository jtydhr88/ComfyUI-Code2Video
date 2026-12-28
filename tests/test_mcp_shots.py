import json
from pathlib import Path

import pytest

from tests.test_mcp import mcp, piece  # noqa: F401

pytestmark = [pytest.mark.native_only, pytest.mark.api]
EXAMPLE = json.loads((Path(__file__).resolve().parents[1] / "examples" / "api" / "3d_camera_cuts.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def film(mcp):  # noqa: F811
    wf = json.loads(json.dumps(EXAMPLE))
    wf["21"]["inputs"]["engine_3d"] = "raycast"
    mcp("film", op="write", film="cuts", workflow=EXAMPLE)
    mcp("film", op="write", film="cuts-ray", workflow=wf)
    return mcp


def test_check_tells_the_shots_and_lamps_of_a_film(film):
    r = film("check", film="cuts", step=1)
    assert r["clean"] and not [f for f in r["findings"] if f["level"] != "info"]
    (s,) = r["looked_at"][0]["three_d"]
    print(json.dumps(s))
    assert s["scene"].startswith("node 15 (C2V_3DScene), layers[0]") and s["engine"] == "pygfx"
    assert [(x["from"], x["to"], x["camera"]) for x in s["shots"]] == [(0, 3, 0), (3, 6, 1), (6, 9, 2)] and [x["casts_shadow"] for x in s["lamps"]] == [True, False]


def test_check_warns_of_settings_without_effect_and_names_the_scene(film):
    wf = json.loads(json.dumps(EXAMPLE))
    wf["12"]["inputs"] |= {"aperture": 0.0005}
    wf["13"]["inputs"] |= {"light": "rectArea"}
    wf["22"] = {"class_type": "C2V_3DCamera", "inputs": {}}
    wf["15"]["inputs"]["objects.object10"] = ["22", 0]
    film("film", op="write", film="without", workflow=wf)
    found = [f for f in film("check", film="without", step=1)["findings"] if f["level"] == "warning"]
    print(json.dumps(found))
    assert len(found) == 3 and all(f["where"].startswith("3d scene node 15 (C2V_3DScene)") for f in found)
    assert {f["problem"].split(";")[0] for f in found} == {
        "camera 2: depth of field is on", "camera 3 is connected and never shown", "shadows are on and no lamp casts one"}


def test_light_is_told_for_the_engine_of_the_render(film):
    r = film("check", film="cuts", scene="light ball", range=[7])
    print(json.dumps(r))
    (fact,) = r["facts"]
    assert fact["t"] == 7 and [x["name"] for x in fact["result"]["objects"]] == ["ball"] and "at_white" in r["means"]
    ray = film("check", film="cuts-ray", scene="light ball", range=[7])["facts"][0]["result"]
    assert (fact["result"]["engine"], ray["engine"]) == ("pygfx", "raycast")
    assert ray["objects"][0]["lit"]["scene"] == pytest.approx(fact["result"]["objects"][0]["lit"]["scene"], rel=0.1)


def test_a_render_from_before_films_named_a_3d_engine_is_delivered(film):
    film("film", op="write", film="older", workflow=piece("Older", 1.0))
    film("render", film="older", quality="draft")
    record, = film.comfy.base.glob("user*/*/code2video/films/older/render.json")
    made = json.loads(record.read_text(encoding="utf-8"))
    assert made.pop("engine_3d") == "per_scene"
    record.write_text(json.dumps(made), encoding="utf-8")
    done = film("deliver", film="older")
    assert done["delivered"]["filename"] == "older_v1.mp4" and "engine_3d" not in done["changed_in_the_workflow"]
