from __future__ import annotations

import json
import re

import numpy as np
import pytest

from code2video import chartdata, geodata
from code2video.agent import longform, look, review, sections
from code2video.kinds.route import project
from code2video.render import render_frames, render_video
from code2video.render.native.kinds.chart import mix_data, morph
from code2video.schema.build import composition, entry, layer

pytestmark = pytest.mark.native_only


def _film(scene: float = 3.0, n: int = 3, fps: int = 10) -> dict:
    cols = ["#101010", "#f0f0f0", "#d02020", "#2040d0"]
    scenes = [layer("group", {}, duration=scene, children=[
        layer("background", {"fill": cols[k % 4]}),
        layer("text", {"text": f"Part {k + 1}", "size": 0.2, "color": "#ffffff"},
              chain=[entry("transform", {"x": 0.5, "y": 0.45}), entry("enter", {"preset": "slideUp", "duration": 0.5})])])
        for k in range(n)]
    seq = layer("sequence", {}, children=scenes)
    return composition([seq], width=320, height=180, fps=fps, duration=scene * n)


def test_sections_are_the_scenes_of_the_top_sequence():
    comp = _film()
    secs = sections.sections(comp)
    assert [(s["n"], s["start"], s["end"]) for s in secs] == [(1, 0.0, 3.0), (2, 3.0, 6.0), (3, 6.0, 9.0)]
    assert sections.resolve(comp, "2") == (3.0, 6.0)
    assert sections.resolve(comp, "2-3") == (3.0, 9.0)
    assert sections.resolve(comp, None, (1.5, 4.0)) == (1.5, 4.0)
    with pytest.raises(ValueError, match="no section"):
        sections.resolve(comp, "7")


def test_check_on_a_range_samples_only_that_range():
    comp = _film()
    rep = look.run(comp, step=0.25, span=(3.0, 6.0))
    assert 3.0 <= min(rep.sample_times) and max(rep.sample_times) <= 6.0
    assert not any("first frame" in f.where for f in rep.findings)
    assert not any("running time" in f.problem for f in rep.findings)
    assert set(rep.text_tracks) == {"0/1/1"}


def test_long_film_measures_follow_the_reference_method(tmp_path):
    mp4 = tmp_path / "f.mp4"
    render_video(_film(), mp4, backend="native")
    m = longform.measure(mp4)
    assert m["cuts"] == 2 and abs(m["cuts_per_min"] - 2 / (m["duration"] / 60)) < 0.01
    assert 0 < m["change_share"] < 1 and m["longest_still"] >= 2.0
    part = longform.measure(mp4, (3.0, 6.0))
    assert part["cuts"] == 0 and 2.5 < part["duration"] < 3.1


def test_long_ranges_only_for_kinds_with_enough_films():
    m = {"duration": 400.0, "cuts_per_min": 12.0, "change_share": 0.5, "longest_still": 40.0, "still_share": 0.3, "wpm": 140.0}
    notes = review.outside(m, "explainer")
    assert {n["measured"].split(" ")[0] for n in notes} == {"hard", "longest", "140"}
    assert all("n = " in n["target"] for n in notes)
    assert {n["measured"].split(" ")[0] for n in review.outside({**m, "duration": 45.0}, "explainer")} == {"longest", "140"}
    assert review.outside(m, None) == []
    assert "wpm" not in longform.HUMAN_LONG["data"]
    assert longform.speech_rate([{"text": "a b", "start": 0.0, "end": 1.0}, {"text": "c", "start": 59.0, "end": 60.0}]) \
        == {"wpm": 3.0}


def test_review_sheets_scale_with_the_film_and_snap_to_sections():
    assert review.sheet_spans(0, 60) == [(0, 60, "")]
    secs = [{"n": i + 1, "start": 45.0 * i, "end": 45.0 * (i + 1)} for i in range(8)]
    spans = review.sheet_spans(0, 360, secs)
    assert spans[0][:2] == (0, 45.0) and spans[-1][1] == 360
    assert all(b - a <= 90 for a, b, _ in spans) and all(a in {s["start"] for s in secs} for a, _, _ in spans)
    assert spans[0][2] == "1"


def test_chart_steps_move_the_values_and_switch_labels():
    a = {"labels": ["x", "y"], "series": [{"name": "s", "values": [10, 20]}]}
    b = {"labels": ["x", "y", "z"], "series": [{"name": "t", "values": [30, None, 6]}]}
    m = mix_data(a, b, 0.25)
    assert m["labels"] == ["x", "y", "z"] and m["series"][0]["name"] == "s"
    assert m["series"][0]["values"] == [15.0, 15.0, 1.5]
    assert mix_data(a, b, 0.75)["series"][0]["name"] == "t"
    p = {"steps": [{"at": 1.0, "data": b, "duration": 2.0, "easing": "linear"}]}
    assert morph(p, a, 0.5) is a and morph(p, a, 2.0)["series"][0]["values"][0] == 20.0
    assert morph(p, a, 3.0) is b


def test_chart_steps_are_checked():
    good = chartdata.parse_steps('[{"at": 2, "data": "a,v\\nA,1\\nB,2"}, {"at": 3, "data": {"A": 4, "B": 1}}]')
    assert good[0]["data"]["series"][0]["values"] == [1.0, 2.0] and chartdata.check_steps(good) == []
    bad = [{"at": 3, "data": good[0]["data"]}, {"at": 1, "data": good[0]["data"], "easing": "wobble", "x": 1}]
    errs = " ".join(chartdata.check_steps(bad))
    assert "time order" in errs and "not an easing" in errs and "unknown field" in errs


def test_regions_from_geojson_and_svg(tmp_path):
    gj = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"ISO_A3": "AAA", "NAME": "Aland"},
         "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 0]]]}},
        {"type": "Feature", "id": "B", "properties": {}, "geometry": {"type": "MultiPolygon", "coordinates": [
            [[[20, 0], [30, 0], [30, 5], [20, 0]]], [[[40, 0], [45, 0], [45, 5], [40, 0]]]]}}]}
    (tmp_path / "w.geojson").write_text(json.dumps(gj), encoding="utf-8")
    shapes, box = geodata.load(tmp_path / "w.geojson", [-10, -10, 50, 20], "mercator")
    assert box == [0.0, 0.0, 1.0, 1.0] and [s["id"] for s in shapes] == ["AAA", "B"]
    assert shapes[0]["name"] == "Aland" and shapes[1]["d"].count("M") == 2
    x, y = project(10, 10, [-10, -10, 50, 20], "mercator")
    assert f"{round(x, 5):g},{round(y, 5):g}".replace("0.", ".") in shapes[0]["d"].replace("0.", ".")
    (tmp_path / "m.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" view_box="0 0 200 100">'
                                    '<path id="n" d="M0 0 H100 V50 Z"/><g><path id="s" d="M100 50 H200 V100 Z"/></g>'
                                    '</svg>', encoding="utf-8")
    shapes, box = geodata.load(tmp_path / "m.svg")
    assert box == [0.0, 0.0, 200.0, 100.0] and [s["id"] for s in shapes] == ["n", "s"]
    errs = geodata.check_steps([{"at": 1, "fill": {"zz": "#fff"}, "opacity": {"n": 2}}], {"n", "s"})
    assert any("no region 'zz'" in e for e in errs) and any("0-1" in e for e in errs)


def test_regions_bundled_countries():
    world = geodata.countries([-180, -90, 180, 90])
    ids = [s["id"] for s in world]
    assert len(ids) == len(set(ids)) == 245 and {"FRA", "NOR", "CHN", "BRA", "USA", "VAT"} <= set(ids)
    assert [geodata.country_id(k) for k in ("FR", "fra", "France", "Japan", "jp")] == ["FRA"] * 3 + ["JPN"] * 2
    with pytest.raises(ValueError, match="no country 'Atlantis'"):
        geodata.country_id("Atlantis")
    few = geodata.countries([-12, 34, 32, 60], "mercator", ["FR", "Germany", "ITA"])
    assert sorted(s["id"] for s in few) == ["DEU", "FRA", "ITA"]
    fra = next(s for s in few if s["id"] == "FRA")
    assert fra["name"] == "France" and fra["d"].count("M") >= 3
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.route import RegionsLayer
    out = RegionsLayer.execute(src="", bounds="-180, -90, 180, 90", projection="equirectangular", countries="",
                               steps='[{"at": 0, "duration": 0, "fill": {"France": "#ef476f", "BR": "#ffd166"}}, '
                                     '{"at": 1, "fill": {"Japan": "#06d6a0"}}]').result[0]
    p = out["params"]
    assert len(p["shapes"]) == 245 and p["steps"][0]["fill"] == {"FRA": "#ef476f", "BRA": "#ffd166"}
    assert p["steps"][1]["fill"] == {"JPN": "#06d6a0"}


def test_regions_change_fill_over_time():
    shapes = geodata.from_geojson({"type": "Polygon", "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]},
                                  [0, 0, 10, 10])
    rid = shapes[0]["id"]
    lyr = layer("regions", {"shapes": shapes, "fill": "#0000ff", "stroke_color": "", "steps": [
        {"at": 1.0, "duration": 1.0, "fill": {rid: "#ff0000"}, "easing": "linear"},
        {"at": 2.5, "duration": 0, "opacity": {rid: 0.0}}]})
    comp = composition([layer("background", {"fill": "#000000"}), lyr], width=64, height=64, fps=10, duration=3.0)
    imgs = render_frames(comp, [0.5, 1.5, 2.2, 2.7], backend="native").images
    c = [img[32, 32, :3].astype(int) for img in imgs]
    assert c[0][2] > 240 and c[0][0] < 10
    assert 100 < c[1][0] < 160 and 100 < c[1][2] < 160
    assert c[2][0] > 240 and c[2][2] < 10 and c[3].max() < 10


def test_thousands_of_repeater_copies():
    n, cols = 3000, 100
    fig = layer("shape", {"shape": "rect", "fill": "#ffffff", "width": 0.004, "height": 0.006},
                chain=[entry("transform", {"x": 0.02, "y": 0.02}),
                       entry("repeater", {"copies": n, "mode": "grid", "columns": cols, "x": 0.009, "y": 0.016})])
    comp = composition([layer("background", {"fill": "#000000"}), fig], width=1280, height=720, fps=10, duration=1.0)
    img = render_frames(comp, [0.5], backend="native").images[0][..., :3]
    lit = img[..., 0] > 128
    runs = lambda v: int(np.sum(v[1:] & ~v[:-1]) + v[0])
    assert runs(lit.any(axis=0)) == cols and runs(lit.any(axis=1)) == n // cols


def test_review_inputs_of_a_long_film(tmp_path):
    mp4 = tmp_path / "f.mp4"
    render_video(_film(scene=50.0, n=3, fps=5), mp4, backend="native")
    secs = sections.sections(_film(scene=50.0, n=3, fps=5))
    inp = review.make_inputs(mp4, "an explainer", tmp_path / "r", sections=secs)
    assert [i for i in inp["images"] if i.startswith("sheet")] == ["sheet01.jpg", "sheet02.jpg", "sheet03.jpg"]
    prompt = (tmp_path / "r" / "prompt.md").read_text(encoding="utf-8")
    assert "sheet02.jpg: 16 frames at even times from 50.0 to 100.0 s (sections 2)" in prompt
    part = review.make_inputs(mp4, "an explainer", tmp_path / "p", span=(50.0, 100.0), sections=secs)
    assert [i for i in part["images"] if i.startswith("sheet")] == ["sheet.jpg"]
    assert "from 50.0 to 100.0 s" in (tmp_path / "p" / "prompt.md").read_text(encoding="utf-8")
