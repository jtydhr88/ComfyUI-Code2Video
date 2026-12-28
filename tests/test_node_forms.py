import json

import pytest

from code2video import fonts, forms
from code2video.geodata import region_names
from code2video.kinds.shapes_text import glyph_outlines
from code2video.schema import registry
from code2video.schema.effects import catalogue


def test_every_effect_parameter_has_a_default_and_every_number_a_range():
    for name, fields in forms.forms()["effects"].items():
        assert [f["name"] for f in fields] == list(catalogue()["effects"][name].get("params") or {})
        for f in fields:
            assert "default" in f, (name, f)
            assert f["type"] not in ("number", "int") or f["min"] < f["max"], (name, f)


def test_the_parameters_of_a_shader_preset_are_its_uniforms():
    grid = {f["name"]: f for f in forms.forms()["shaders"]["grid"]}
    assert grid["horizon"] == {"name": "horizon", "type": "number", "default": 0.42} and grid["sky"]["type"] == "color"
    assert "time" not in grid


def test_what_a_value_can_drive():
    f = forms.forms()
    assert "stroke_width" in f["animate"]["C2V_ShapeLayer"] and "shape" not in f["animate"]["C2V_ShapeLayer"]
    assert "feather" in f["driven"]["C2V_Mask"] and "mode" not in f["driven"]["C2V_Mask"]
    assert "radius" in f["effectDriven"]["vignette"] and "shape" not in f["effectDriven"]["vignette"]
    known = {p.name for p in registry().get("chain", "transform").params} | {"scale_x", "scale_y", "anchor_x", "anchor_y"}
    assert set(f["transform"]) <= known


def test_the_names_in_a_file(tmp_path):
    shapes = tmp_path / "a.geojson"
    ring = [[[0, 0], [1, 0], [1, 1], [0, 0]]]
    shapes.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"code": "N1", "name": "North"}, "geometry": {"type": "Polygon", "coordinates": ring}}]}), "utf-8")
    assert region_names(shapes) == {"regions": [["North", "North"]], "keys": ["code", "name"]}
    assert region_names(shapes, "code")["regions"] == [["N1", "North"]]
    assert ["FRA", "France"] in region_names(None)["regions"]


def test_a_font_of_this_machine_is_used_by_its_name():
    mine = fonts.installed()
    if not mine:
        pytest.skip("no fonts installed here")
    name = next((n for n in ("Arial", "DejaVu Sans", "Liberation Sans") if n in mine), mine[0])
    assert fonts.font_css(f"system: {name}") == f'"{name}", sans-serif' and fonts.font_css("system: serif") == "serif"
    assert fonts.known_font(name) and not fonts.known_font("No Such Font")
    drawn = glyph_outlines(["A"], name, 400)
    assert drawn.get("A", "").startswith("M") and drawn != glyph_outlines(["A"], "Inter", 400)
