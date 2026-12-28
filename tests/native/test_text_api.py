import pytest

from tests.native import harness as Hn
from tests.native.api_frames import frames_via_prompt
from tests.native.scenes_text import EXAMPLE_KERNING, EXAMPLE_KERNING_CROSS
from tests.media_fixtures import make_image, make_video

pytestmark = [pytest.mark.native_only, pytest.mark.api]


@pytest.fixture(scope="module")
def comfy(comfy_session, tmp_path_factory):
    media = tmp_path_factory.mktemp("media")
    make_video(media / "c2v_test_video.mp4")
    make_image(media / "c2v_test_image.png")
    for f in media.iterdir():
        comfy_session.upload(f)
    return comfy_session


@pytest.mark.parametrize("name", sorted(EXAMPLE_KERNING))
def test_example_close_to_chrome(comfy, tmp_path, name):
    refs = Hn.ref_frames(name)
    assert refs is not None, "python -m tests.native.scenes_text (writes these references)"
    times, ref = refs
    imgs = frames_via_prompt(comfy, name, times, "native", tmp_path)
    for t, img, r in zip(times, imgs, ref):
        m = Hn.compare(img, r, "text").metrics
        lim = EXAMPLE_KERNING_CROSS[name] if Hn.refs_cross() else {k: EXAMPLE_KERNING[name][k] for k in ("ssim", "mean")}
        assert not Hn.check(m, lim), (name, t, m)
