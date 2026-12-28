from __future__ import annotations

import json
import time
from pathlib import Path

import av
import numpy as np
import pytest

from tests.comfy_server import ComfyServer
from tests.media_fixtures import make_image, make_video, read_code

BOTH_BACKENDS = True

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "api"


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    make_video(media / "c2v_test_video.mp4")
    make_image(media / "c2v_test_image.png")
    for f in media.iterdir():
        srv.upload(f)
    yield srv


@pytest.mark.neutral
def test_the_address_of_a_running_comfyui_is_a_pytest_option(pytestconfig):
    given = pytestconfig.getoption("--comfy-url")
    assert ComfyServer().url == "" and ComfyServer(url=given).url == (given or "")
    assert ComfyServer(url="http://127.0.0.1:8240/").start().url == "http://127.0.0.1:8240"


def decode(path: Path) -> tuple[dict, list[np.ndarray]]:
    with av.open(str(path)) as c:
        v = c.streams.video[0]
        info = {"codec": v.codec_context.name, "width": v.width, "height": v.height, "fps": float(v.average_rate),
                "pix_fmt": v.codec_context.pix_fmt, "audio": None}
        if c.streams.audio:
            a = c.streams.audio[0]
            info["audio"] = {"codec": a.codec_context.name, "rate": a.rate,
                             "duration": float(a.duration * a.time_base) if a.duration else None}
        frames = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
    return info, frames


def run_example(comfy: ComfyServer, name: str, out_dir: Path):
    prompt = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    h = comfy.run(prompt)
    wall = time.perf_counter() - t0
    status = h["status"]
    assert status["status_str"] == "success", json.dumps(status["messages"], indent=1)[-3000:]
    render_id = next(k for k, n in prompt.items() if n["class_type"] == "C2V_RenderComposition")
    item = h["outputs"][render_id]["images"][0]
    path = comfy.download(item, out_dir / f"{name}.mp4")
    return prompt, h, path, wall


def common_checks(info, frames, w, h, n):
    assert info["codec"] == "h264" and info["pix_fmt"] == "yuv420p"
    assert (info["width"], info["height"]) == (w, h)
    assert len(frames) == n
    means = np.array([f.mean() for f in frames])
    assert (means > 8).mean() > 0.95, f"dark frames: {np.flatnonzero(means <= 8)[:10]}"
    diffs = np.array([np.abs(a.astype(np.int16) - b.astype(np.int16)).mean() for a, b in zip(frames, frames[1:])])
    assert (diffs > 0.05).mean() > 0.5, "most frames are identical to the one before"
    assert np.abs(frames[0].astype(np.int16) - frames[-1].astype(np.int16)).mean() > 2


def test_title_intro(comfy, tmp_path):
    prompt, h, path, wall = run_example(comfy, "title_intro", tmp_path)
    info, frames = decode(path)
    common_checks(info, frames, 1280, 720, 120)
    assert info["audio"] is None
    report = h["outputs"]["31"]["text"][0]
    assert report.startswith("OK"), report
    row = slice(int(0.38 * 720), int(0.52 * 720))
    ink = [float((f[row, :, :].min(-1) > 200).mean()) for f in (frames[9], frames[45])]
    assert ink[0] < ink[1], ink
    print(f"title_intro: {wall:.1f}s wall")


def test_media_mix(comfy, tmp_path):
    prompt, h, path, wall = run_example(comfy, "media_mix", tmp_path)
    info, frames = decode(path)
    common_checks(info, frames, 640, 360, 90)
    assert info["audio"] and info["audio"]["codec"] == "aac"
    assert abs(info["audio"]["duration"] - 3.0) < 0.05
    codes = [read_code(f) for f in frames]
    wrong = [(i, c) for i, c in enumerate(codes) if c != i]
    assert not wrong, f"video layer shows the wrong source frame: {wrong[:8]}"
    comp = json.loads(h["outputs"]["22"]["text"][0])
    assert comp["canvas"]["width"] == 640 and comp["canvas"]["fps"] == 30 and comp["canvas"]["duration"] == 3.0
    srcs = [lyr["params"]["src"] for lyr in comp["layers"] if lyr["kind"] in ("image", "video")]
    assert any(s.startswith("input:") for s in srcs) and any(s.startswith("sha256:") for s in srcs), srcs
    print(f"media_mix: {wall:.1f}s wall")


def test_precomp_reuse(comfy, tmp_path):
    prompt, h, path, wall = run_example(comfy, "precomp_reuse", tmp_path)
    info, frames = decode(path)
    common_checks(info, frames, 1280, 720, 105)
    f = frames[60].astype(int)
    left, right = f[300:420, 150:300].mean((0, 1)), f[300:420, 1000:1150].mean((0, 1))
    assert left[0] > left[2] + 60, left
    assert right[2] > right[0] + 60, right
    before = frames[15].astype(int)[300:420, 1000:1150].mean((0, 1))
    assert abs(before - np.array([20, 22, 28])).max() < 12, before
    print(f"precomp_reuse: {wall:.1f}s wall")


def test_cached_rerun(comfy, tmp_path):
    prompt = json.loads((EXAMPLES / "precomp_reuse.json").read_text(encoding="utf-8"))
    comfy.run(prompt)
    t0 = time.perf_counter()
    h = comfy.run(prompt)
    wall = time.perf_counter() - t0
    cached = next(m[1]["nodes"] for m in h["status"]["messages"] if m[0] == "execution_cached")
    assert "21" in cached and wall < 5, (cached, wall)


@pytest.mark.neutral
def test_bad_json_is_reported(comfy):
    prompt = {"1": {"class_type": "C2V_JSONToComposition", "inputs": {"json": json.dumps({
        "v": 1, "kind": "composition", "canvas": {"width": 320, "height": 180, "fps": 30, "duration": 1},
        "layers": [{"v": 1, "kind": "text", "params": {"txt": "typo"}}]})}},
        "2": {"class_type": "C2V_CompositionToJSON", "inputs": {"composition": ["1", 0]}}}
    h = comfy.run(prompt)
    assert h["status"]["status_str"] == "error"
    err = next(m[1] for m in h["status"]["messages"] if m[0] == "execution_error")
    assert "unknown param 'txt'" in err["exception_message"] and "text" in err["exception_message"]


def test_render_frames_layer_and_curve_nodes(comfy, tmp_path):
    curve = {"points": [[0, 0], [0.3, 0.9], [1, 1]], "interpolation": "monotone_cubic"}
    prompt = {
        "1": {"class_type": "C2V_TextLayer", "inputs": {"text": "Alpha", "size": 0.3, "color": "#ffffff"}},
        "2": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 0.2\n1: 0.8", "easing": "curve", "curve": curve}},
        "3": {"class_type": "C2V_Animate", "inputs": {"target": ["1", 0], "property": "x", "value": ["2", 0]}},
        "4": {"class_type": "C2V_RenderLayer", "inputs": {"source": ["3", 0], "width": 320, "height": 180, "fps": 10,
                                                          "start": 0, "end": 1}},
        "5": {"class_type": "PreviewImage", "inputs": {"images": ["4", 0]}},
        "6": {"class_type": "MaskToImage", "inputs": {"mask": ["4", 1]}},
        "7": {"class_type": "PreviewImage", "inputs": {"images": ["6", 0]}},
        "8": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#203040"}},
        "9": {"class_type": "C2V_Composition", "inputs": {"width": 320, "height": 180, "fps": 10, "duration": 2,
                                                          "background": "#000000", "layers.layer0": ["8", 0],
                                                          "layers.layer1": ["3", 0]}},
        "10": {"class_type": "C2V_RenderFrames", "inputs": {"composition": ["9", 0], "times": "auto"}},
    }
    h = comfy.run(prompt)
    assert h["status"]["status_str"] == "success", h["status"]["messages"]
    assert len(h["outputs"]["5"]["images"]) == 10 and len(h["outputs"]["7"]["images"]) == 10
    from PIL import Image
    masks = [np.asarray(Image.open(comfy.download(i, tmp_path / i["filename"])))[..., 0] for i in h["outputs"]["7"]["images"]]
    assert masks[0].min() == 0 and masks[0].max() == 255, "mask should be 1 outside the text, 0 on it"
    xs = [np.nonzero(m < 128)[1].mean() for m in masks]
    assert xs[3] - xs[0] > 0.8 * (xs[9] - xs[0]), "curve easing should be ahead of linear at 0.3"
    sheet = h["outputs"]["10"]["images"]
    assert len(sheet) == 1
