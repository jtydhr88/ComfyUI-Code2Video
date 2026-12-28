import json
import time

import pytest

from tests.native import harness as Hn
from tests.native.api_frames import EXAMPLES, PARITY, frames_via_prompt, upload_test_media
from tests import test_api_workflows as A

pytestmark = [pytest.mark.native_only, pytest.mark.api]


@pytest.fixture(scope="module")
def comfy(comfy_session, tmp_path_factory):
    upload_test_media(comfy_session, tmp_path_factory.mktemp("media"))
    return comfy_session


def run_native(comfy, name, tmp_path):
    prompt = json.loads((EXAMPLES / f"{name}.json").read_text("utf-8"))
    rid = next(k for k, n in prompt.items() if n["class_type"] == "C2V_RenderComposition")
    t0 = time.perf_counter()
    h = comfy.run(prompt, backend="native")
    wall = time.perf_counter() - t0
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
    path = comfy.download(h["outputs"][rid]["images"][0], tmp_path / f"{name}.mp4")
    print(f"{name}: native {wall:.1f}s wall")
    return A.decode(path)


@pytest.mark.parametrize("name", list(PARITY))
def test_example_matches_chrome(comfy, tmp_path, name):
    refs = Hn.ref_frames(name)
    assert refs is not None, f"no Chrome references for {name} in tests/refs/chrome"
    times, ref = refs
    imgs = frames_via_prompt(comfy, name, times, "native", tmp_path)
    for t, img, r in zip(times, imgs, ref):
        Hn.assert_close(img, r, PARITY[name][1], where=f"{name} t{t}")
