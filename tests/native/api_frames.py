from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "api"

PARITY = {
    "title_intro": ([0.0, 1.0, 2.0, 3.0, 3.95], "text"),
    "precomp_reuse": ([0.0, 0.9, 1.75, 2.6, 3.45], "geometry"),
    "media_mix": ([0.0, 1.0, 2.0, 2.95], "geometry"),
    "effects_stack": ([0.0, 1.0, 2.0, 2.95], "effects"),
    "sequence_transitions": ([1.0, 1.33, 1.5, 2.33], "transition"),
}


def _package_parity() -> None:
    import importlib
    import tests.native.scenes  # noqa: F401
    for f in sorted(Path(__file__).parent.glob("scenes_*.py")):
        for name, v in getattr(importlib.import_module(f"tests.native.{f.stem}"), "PARITY", {}).items():
            assert name not in PARITY, f"example {name} listed twice ({f.name})"
            PARITY[name] = v


_package_parity()


def prompt_with_frames(name: str, times: list[float], backend: str) -> tuple[dict, str]:
    prompt = json.loads((EXAMPLES / f"{name}.json").read_text("utf-8"))
    rid = next(k for k, n in prompt.items() if n["class_type"] == "C2V_RenderComposition")
    src = prompt[rid]["inputs"]["composition"]
    del prompt[rid]
    prompt["900"] = {"class_type": "C2V_RenderFrames", "inputs": {
        "composition": src, "times": ",".join(f"{t:g}" for t in times)}}
    prompt["901"] = {"class_type": "SaveImage", "inputs": {"images": ["900", 0],
                                                           "filename_prefix": f"c2v_ref/{name}_{backend}"}}
    prompt["902"] = {"class_type": "PreviewAny", "inputs": {"source": ["900", 2]}}
    return prompt, "901"


def frames_via_prompt(server, name: str, times: list[float], backend: str, tmp: Path) -> list[np.ndarray]:
    prompt, save = prompt_with_frames(name, times, backend)
    h = server.run(prompt, backend=backend)
    assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
    assert backend != "native" or "rendered with Chrome" not in h["outputs"]["902"]["text"][0]
    out = []
    for i, item in enumerate(h["outputs"][save]["images"]):
        p = server.download(item, tmp / f"{name.replace('/', '_')}_{backend}_{i}.png")
        out.append(np.asarray(Image.open(p).convert("RGB")))
    assert len(out) == len(times)
    return out


def upload_test_media(server, tmp: Path) -> None:
    from tests.bench_media import write_bench_media
    from tests.media_fixtures import make_image, make_video
    make_video(tmp / "c2v_test_video.mp4")
    make_image(tmp / "c2v_test_image.png")
    from tests.test_annotate_particles_maps_api import make_map
    make_map(tmp / "c2v_test_map.png")
    from tests.layer_fixtures import write_lottie
    write_lottie(tmp / "c2v_test_lottie.json")
    for f in ("c2v_test_video.mp4", "c2v_test_image.png", "c2v_test_map.png", "c2v_test_lottie.json"):
        server.upload(tmp / f)
    if any(n.startswith("bench/") for n in PARITY):
        for f in write_bench_media(tmp / "bench"):
            server.upload(f)
    if any(n.startswith("3d_") for n in PARITY):
        from tests import fixtures_3d as F3
        for f in (F3.animated_glb(tmp / "c2v_test_arm.glb"), F3.product_glb(tmp / "c2v_test_product.glb"),
                  F3.equirect(tmp / "c2v_test_sky.png"), F3.card(tmp / "c2v_test_card2.png", (40, 120, 220), "B"),
                  F3.card(tmp / "c2v_test_card3.png", (240, 170, 40), "C"), F3.skinned_glb(tmp / "c2v_test_skinned.glb")):
            server.upload(f)
