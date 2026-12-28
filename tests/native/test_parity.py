import pytest

from tests.native import harness as Hn
from tests.native.scenes import OWN_TESTS, SCENES, media_dir, resolver_for

pytestmark = pytest.mark.native_only


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


@pytest.mark.parametrize("name", [n for n, s in SCENES.items() if s.parity and n not in OWN_TESTS])
def test_scene_matches_chrome(name, media):
    from code2video.render import render_frames
    sc = SCENES[name]
    if sc.cross_skip and Hn.refs_cross():
        pytest.skip(sc.cross_skip)
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, frames = refs
    assert times == sc.times, "scene times changed: regenerate its references"
    imgs = render_frames(sc.build(media), times, backend="native", resolver=resolver_for(media)).images
    for t, img, ref in zip(times, imgs, frames):
        Hn.assert_close(img, ref, sc.cls, where=f"{name} t{t}")
