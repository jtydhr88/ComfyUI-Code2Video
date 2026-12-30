import json
import re
from pathlib import Path

import numpy as np
import pytest

from code2video.fonts import bundled
from code2video.render import render_frames
from code2video.schema.build import composition, layer

BOTH_BACKENDS = True


def comp_of(*layers):
    return composition([layer("background", {"fill": "#000000"}), *layers], width=320, height=180, duration=2)


@pytest.mark.parametrize("generic, family", [
    ("sans-serif", "Noto Sans SC"), ("serif", "EB Garamond"), ("monospace", "JetBrains Mono"), ("cursive", "Kaushan Script"),
    ("fantasy", "Bebas Neue"), ("system-ui", "Noto Sans SC"), ("ui-serif", "EB Garamond"), ("ui-rounded", "Nunito"),
    ("fangsong", "Noto Serif SC")])
def test_generic_fonts_are_bundled_ones(generic, family):
    a, b = (render_frames(comp_of(layer("text", {"text": "Hamburg 0123", "size": 0.2, "font": f, "color": "#ffffff"})), [0]).images[0]
            for f in (generic, f'"{family}"'))
    assert np.array_equal(a, b)


@pytest.mark.neutral
def test_large_bundled_fonts_unpack_without_rebuilding_their_glyphs():
    from fontTools.ttLib import TTFont
    from code2video.render.native.text.fontbook import FONTS
    large = [p for p in FONTS.glob("*.woff2") if p.stat().st_size > 1 << 20]
    assert len(large) == 3 and [p.name for p in large if TTFont(str(p)).reader.tables["glyf"].transformed] == []


@pytest.mark.neutral
def test_the_check_names_a_font_the_machine_lacks(resolver):
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.render import composition_findings

    def told(*layers):
        found, text = composition_findings(comp_of(*layers), None, resolver.exists)
        said = [f for f in found if "is not on this machine" in f.problem]
        assert all(f.problem in text for f in said)
        return [(f.level, f.where, f.problem) for f in said]
    words = {"text": "Hamburg", "size": 0.2}
    assert told(*(layer("text", {**words, "font": f}) for f in ("Inter", "Bebas Neue, Nowhere Sans", "serif", '"input:fonts/Brand.ttf", serif'))) == []
    assert told(layer("text", {**words, "font": "Nowhere Black, 'Nowhere Sans', serif"}),
                layer("group", {}, children=[layer("text", {"text": '<b font="Nowhere Mono">x</b>', "markup": True, "size": 0.2})])) == [
        ("warning", "layers[1]", "font Nowhere Black, Nowhere Sans is not on this machine; its text is drawn in EB Garamond"),
        ("warning", "layers[2/0]", "font Nowhere Mono is not on this machine; its text is drawn in Noto Sans SC")]


@pytest.mark.neutral
def test_examples_name_only_fonts_that_come_with_the_pack():
    from code2video.render.native.text.fontbook import GENERIC
    root = Path(__file__).resolve().parents[1]
    ours = {f["family"].lower() for f in bundled()} | set(GENERIC) | {"system: " + g for g in GENERIC}
    names = []
    for p in [*(root / "examples" / "api").rglob("*.json"), *(root / "example_workflows").glob("*.json")]:
        for css in re.findall(r'"(?:font|font_css)": "((?:[^"\\\\]|\\\\.)*)"', p.read_text("utf-8")):
            names += [(p.name, n) for s in css.replace("\\", "").split(",") if (n := s.strip().strip("\"'").lower()) and n not in ours]
    assert names == []


@pytest.mark.neutral
def test_examples_write_only_characters_the_bundled_fonts_have():
    from code2video.render.native.text.fontbook import book
    from code2video.render.native.thread import call
    root = Path(__file__).resolve().parents[1] / "examples" / "api"

    def missing():
        faces = [f for name in book().spec for f in book().bundled_faces(name)]
        return [(p.name, c) for p in root.rglob("*.json") for c in sorted(set(json.dumps(json.loads(p.read_text("utf-8")), ensure_ascii=False)))
                if ord(c) > 126 and not any(f.covers(ord(c)) for f in faces)]
    assert call(missing) == []


@pytest.mark.neutral
def test_a_font_whose_axes_the_system_cannot_read_has_none(monkeypatch):
    import skia
    from code2video.render.native.text.fontbook import Face, book
    from code2video.render.native.thread import call

    def refuse(tf):
        raise RuntimeError("Failed to get; Likely no parameter")

    def made():
        tf = book().bundled_faces("Bebas Neue")[0].tf
        monkeypatch.setattr(skia.Typeface, "getVariationDesignParameters", refuse)
        face = Face(tf)
        return face.axes, face.wght, face.upem
    assert call(made) == ({}, False, 1000)
