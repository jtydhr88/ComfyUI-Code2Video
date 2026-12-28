from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image, ImageDraw

from code2video import speech
from code2video.render.renderer import edge_noise
from code2video.schema.values import substitute
from tests.bench_media import write_bench_media
from tests.test_api_workflows import EXAMPLES

REFS = Path(os.environ.get("C2V_BENCH_REFS", Path(__file__).resolve().parents[1] / "research" / "code-video-refs"))
OUT = os.environ.get("C2V_BENCH_OUT")
RESULTS: dict[str, list] = {}


@pytest.fixture(scope="module")
def comfy(tmp_path_factory, comfy_session):
    srv = comfy_session
    media = tmp_path_factory.mktemp("media")
    write_bench_media(media)
    for f in media.iterdir():
        srv.upload(f)
    yield srv
    if OUT:
        Path(OUT).mkdir(parents=True, exist_ok=True)
        old = Path(OUT) / "results.json"
        merged = json.loads(old.read_text(encoding="utf-8")) if old.exists() else {}
        merged.update(RESULTS)
        old.write_text(json.dumps(merged, indent=1, ensure_ascii=False), encoding="utf-8")


class Clip:
    def __init__(self, path: Path):
        self.path = path
        with av.open(str(path)) as c:
            v = c.streams.video[0]
            self.fps, self.w, self.h = float(v.average_rate), v.width, v.height
        self.n = None

    def frames(self, idx) -> dict[int, np.ndarray]:
        want, out = set(idx), {}
        with av.open(str(self.path)) as c:
            for i, fr in enumerate(c.decode(video=0)):
                if i in want:
                    out[i] = fr.to_ndarray(format="rgb24")
            self.n = i + 1
        return out

    def at(self, times) -> dict[float, np.ndarray]:
        f = self.frames([round(t * self.fps) for t in times])
        return {t: f[round(t * self.fps)] for t in times if round(t * self.fps) in f}


def filled_in(prompt: dict) -> dict:
    fields = {k: {n: d.get("default") for n, d in json.loads(v["inputs"]["params"]).items()} for k, v in prompt.items() if v["class_type"] == "C2V_CompositionParams"}
    words = {n: x for f in fields.values() for n, x in f.items()}
    assert len(words) == sum(map(len, fields.values())), "a field name stands in two forms"

    def value(v):
        if isinstance(v, list) and len(v) == 2 and prompt.get(v[0], {}).get("class_type") == "C2V_FormValue":
            of = prompt[v[0]]["inputs"]
            x = fields[of["params"][0]][of["name"]]
            return (x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) if v[1] == 0 else float(x) if v[1] == 1 else round(float(x))
        if isinstance(v, str) and "$param" in v:
            return json.dumps(substitute(json.loads(v), words), ensure_ascii=False)
        x = substitute(v, words) if isinstance(v, str) else v
        return json.dumps(x, ensure_ascii=False) if isinstance(v, str) and isinstance(x, (dict, list)) else x
    return {k: v if k in fields else {**v, "inputs": {n: value(x) for n, x in v["inputs"].items()}} for k, v in copy.deepcopy(prompt).items()}


class Piece:
    def __init__(self, comfy, name, tmp):
        self.comfy, self.name, self.tmp = comfy, name, tmp
        self.shipped = json.loads((EXAMPLES / "bench" / f"{name}.json").read_text(encoding="utf-8"))
        self.prompt = filled_in(self.shipped)
        for v in self.prompt.values():
            if v["class_type"] == "C2V_Transcribe" and speech.whisper_help(v["inputs"]["model"]):
                pytest.skip(f"no whisper {v['inputs']['model']} checkpoint on this machine")
        self.rows = RESULTS[name] = []
        self.comp = next(v["inputs"]["composition"] for v in self.prompt.values()
                         if v["class_type"] == "C2V_RenderComposition")

    def node(self, cls):
        return next(k for k, v in self.prompt.items() if v["class_type"] == cls)

    def render(self) -> Clip:
        h = self.comfy.run(self.shipped, timeout=3600)
        assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
        self.check_ok = not any(f["level"] == "error" for f in h["outputs"][self.node("C2V_CheckComposition")]["findings"])
        self.clip = Clip(self.comfy.download(h["outputs"][self.node("C2V_RenderComposition")]["images"][0],
                                             self.tmp / f"{self.name}.mp4"))
        return self.clip

    def stills(self, times, edit=None) -> tuple[dict[float, np.ndarray], dict]:
        q = copy.deepcopy(self.prompt)
        if edit:
            edit(q)
        for k in [k for k, v in q.items() if v["class_type"] == "C2V_RenderComposition"]:
            del q[k]
        q["900"] = {"class_type": "C2V_RenderFrames", "inputs": {"composition": self.comp,
                                                                  "times": ",".join(f"{t:.5f}" for t in times)}}
        q["901"] = {"class_type": "PreviewImage", "inputs": {"images": ["900", 0]}}
        q["902"] = {"class_type": "PreviewAny", "inputs": {"source": ["900", 2]}}
        h = self.comfy.run(q, timeout=3600)
        assert h["status"]["status_str"] == "success", json.dumps(h["status"]["messages"])[-3000:]
        imgs = []
        for i, it in enumerate(h["outputs"]["901"]["images"]):
            p = self.comfy.download(it, self.tmp / f"{self.name}-still-{len(list(self.tmp.iterdir()))}-{i}.png")
            imgs.append(np.asarray(Image.open(p).convert("RGB")))
        report = json.loads(h["outputs"]["902"]["text"][0])
        return dict(zip(times, imgs)), report

    def crit(self, n, ok, note=""):
        self.rows.append([n, "not checked" if ok is None else ok if isinstance(ok, str) else "pass" if bool(ok) else "fail",
                          note])

    def shared(self, times):
        a, rep = self.stills(times)
        b, _ = self.stills(list(reversed(times)))
        self.crit("S1", self.check_ok and not rep["page_errors"], f"page errors: {rep['page_errors'][:3]}")
        d = [np.abs(a[t].astype(int) - b[t].astype(int)).max(-1) for t in times]
        lv, px = max(int(x.max()) for x in d), max(int((x > 0).sum()) for x in d)
        noise = all(edge_noise(a[t], b[t]) for t in times)
        self.crit("S2", True if lv == 0 else "noise" if noise else False,
                  f"{len(times)} lossless frames rendered twice (second time in reverse order): max {lv} levels, at "
                  f"most {px} px differ")
        self.crit("S5", not any(v["class_type"] == "C2V_CodeLayer" for v in self.prompt.values()), "no Code Layer")
        return a

    def finish(self, sheet_times, refs):
        if OUT:
            pid = self.name.split('_')[0]
            sheet(self.clip, sheet_times, refs, Path(OUT) / f"{pid}.jpg", self.name)
            (Path(OUT) / "videos").mkdir(parents=True, exist_ok=True)
            shutil.copy(self.clip.path, Path(OUT) / "videos" / f"{pid}.mp4")
        bad = [r for r in self.rows if r[1] == "fail"]
        assert not bad, bad


def sheet(clip: Clip, times, refs, out: Path, title: str) -> None:
    w, h = 480, 270
    got = clip.at(times)
    ims = [(t, Image.fromarray(got[t]).resize((w, h))) for t in times if t in got]
    rows = (len(ims) + 3) // 4
    refs = [Image.open(REFS / r).convert("RGB") for r in refs if (REFS / r).exists()]
    refs = [r.resize((4 * w, round(r.height * 4 * w / r.width))) for r in refs]
    s = Image.new("RGB", (4 * w, 24 + h * rows + sum(r.height + 24 for r in refs)), (16, 16, 16))
    d = ImageDraw.Draw(s)
    d.text((6, 5), f"{title}: rendered through /prompt (MP4 frames)", fill=(255, 255, 255))
    for k, (t, im) in enumerate(ims):
        x, y = (k % 4) * w, 24 + (k // 4) * h
        s.paste(im, (x, y))
        d.rectangle((x, y, x + 60, y + 15), fill=(0, 0, 0))
        d.text((x + 3, y + 2), f"{t:.2f}s", fill=(255, 255, 255))
    y = 24 + h * rows
    for name, r in zip([r for r in refs], refs):
        d.text((6, y + 5), "reference", fill=(255, 220, 120))
        s.paste(r, (0, y + 24))
        y += r.height + 24
    s.save(out, quality=86)
