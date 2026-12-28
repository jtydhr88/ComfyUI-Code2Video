import pytest


@pytest.mark.native_only
def test_every_kind_has_an_implementation():
    from code2video.render.native.kinds import load_all
    from code2video.render.native.registry import ANIMS, CHAINS, LAYERS
    from code2video.schema import registry
    load_all()
    for family, impls in (("layer", LAYERS), ("chain", CHAINS), ("anim", ANIMS)):
        assert set(registry().names(family)) == set(impls) - {"_copy"}, family


def test_check_names_uncovered_layers():
    from code2video.render.native.check import message, uncovered
    comp = {"v": 1, "kind": "composition", "canvas": {"width": 64, "height": 64, "fps": 30, "duration": 1},
            "layers": [{"v": 1, "kind": "group", "children": [
                {"v": 1, "kind": "text", "name": "Revenue", "params": {"text": "x"},
                 "chain": [{"v": 1, "kind": "effect", "params": {"name": "noSuchEffect"}}]},
                {"v": 1, "kind": "code", "params": {"code": "new THREE.Scene()"}}]}]}
    items = uncovered(comp)
    got = {(i["path"], i["what"]) for i in items}
    assert got == {("0/0", "effect noSuchEffect"), ("0/1", "code that uses three.js")}
    text = message(items)
    assert "layers[0/0] (text 'Revenue')" in text and "not in the effects catalogue" in text and "The render nodes draw it with Chrome" in text
    assert "runs JavaScript that draws on a 2D canvas" in text


def test_unpacked_fonts_live_in_the_user_folder_of_comfyui(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    from code2video.render.native.text import fontbook
    monkeypatch.setitem(sys.modules, "folder_paths", SimpleNamespace(
        get_system_user_directory=lambda name: str(tmp_path / "user" / f"__{name}")))
    font = fontbook.FONTS / fontbook.TABLE["fonts"][0]["files"][0]["file"]
    data = fontbook._ttf(font)
    kept = list((tmp_path / "user" / "__code2video" / "fonts").iterdir())
    assert [p.suffix for p in kept] == [".ttf"] and kept[0].read_bytes() == data == fontbook._ttf(font)
