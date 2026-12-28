from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field, replace
from typing import Callable

import numpy as np

from ..findings import Finding
from ..kinds.core_3d import BLENDER_ONLY
from ..legible import too_small
from ..media import MediaResolver
from ..render import shaders
from ..render.backend import PER_SCENE, drawn_with
from ..render.follow import follow
from ..render.native.errors import NotCovered
from ..render.prepare import prepare
from ..render.renderer import Session, frame_count
from ..schema.timing import spans
from ..schema.values import looks_like_anim
from . import scene, three_d
from .listen import listen
from .motion import LAYER_JS, Stream, analyse
from .video import FLAT, spread

TEXT_JS = r"""(() => {
  const out = {};
  const pen = document.createElement('canvas').getContext('2d');
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    if (!n.nodeValue.trim()) continue;
    const el = n.parentElement; if (!el) continue;
    const layer = el.closest('.c2v-layer'); if (!layer) continue;
    let op = 1, e = el, hidden = false, turned = getComputedStyle(el).writingMode !== 'horizontal-tb';
    while (e && e !== document.body) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') { hidden = true; break; }
      const m = new DOMMatrix(cs.transform === 'none' ? '' : cs.transform);
      turned = turned || !m.is2D || Math.abs(m.b) + Math.abs(m.c) > 1e-6 || m.d < 0 || cs.rotate !== 'none' && parseFloat(cs.rotate) !== 0;
      op *= parseFloat(cs.opacity); e = e.parentElement;
    }
    if (hidden || op < 0.05) continue;
    const r = document.createRange(); r.selectNodeContents(n);
    const rects = [...r.getClientRects()].filter(q => q.width > 0.5 && q.height > 0.5);
    if (!rects.length) continue;
    const p = layer.dataset.path, own = getComputedStyle(el), upper = own.textTransform === 'uppercase';
    pen.font = `${own.fontStyle} ${own.fontWeight} ${own.fontSize} ${own.fontFamily}`;
    const ink = pen.measureText(upper ? n.nodeValue.toUpperCase() : n.nodeValue);
    const em = ink.fontBoundingBoxAscent + ink.fontBoundingBoxDescent;
    const above = turned ? 0 : (ink.fontBoundingBoxAscent - ink.actualBoundingBoxAscent) / em;
    const below = turned ? 0 : (ink.fontBoundingBoxDescent - ink.actualBoundingBoxDescent) / em;
    const o = out[p] || (out[p] = {path: p, kind: layer.dataset.kind, text: '', x0: 1e9, y0: 1e9, x1: -1e9, y1: -1e9,
                                  opacity: 0, lineH: 1e9});
    for (const q of rects) {
      o.x0 = Math.min(o.x0, q.left); o.y0 = Math.min(o.y0, q.top + above * q.height);
      o.x1 = Math.max(o.x1, q.right); o.y1 = Math.max(o.y1, q.bottom - below * q.height); o.lineH = Math.min(o.lineH, q.height);
    }
    if (o.text.length < 80) o.text += n.nodeValue;
    o.opacity = Math.max(o.opacity, op);
  }
  return Object.values(out);
})()"""

HIDE_JS = """(() => { let s = document.getElementById('c2v-look-hide');
  if (!s) { s = document.createElement('style'); s.id = 'c2v-look-hide'; document.head.appendChild(s); }
  s.textContent = %s; })()"""


@dataclass
class LookReport:
    findings: list[Finding] = field(default_factory=list)
    page_errors: list = field(default_factory=list)
    samples: int = 0
    motion: dict = field(default_factory=dict)
    backend: str = ""
    text_tracks: dict = field(default_factory=dict)
    sample_times: list = field(default_factory=list)
    layer_samples: list = field(default_factory=list)
    measures: dict = field(default_factory=dict)
    sound: dict = field(default_factory=dict)
    three_d: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(f.level in ("error", "warning") for f in self.findings)

    def text(self) -> str:
        head = f"look check: {self.samples} frames sampled ({self.backend} backend), {len(self.findings)} findings"
        m = self.motion
        if m:
            head += (f"\nmotion: {m['events']} event times, longest gap {m['max_gap']} s, last event "
                     f"{m['last_event']:.2f} s, share of change in the first 30 %: {m['early_share']}")
        lines = [head] + [f.line() for f in self.findings]
        lines += [f"error: page {e.get('type')}: {e.get('text')}" for e in self.page_errors]
        return "\n".join(lines)

    def to_json(self) -> dict:
        return {"ok": self.ok, "samples": self.samples, "backend": self.backend, "page_errors": self.page_errors,
                "motion": self.motion, "measures": self.measures, "three_d": self.three_d, "sound": self.sound, "findings": [f.to_json() for f in self.findings]}


def _lum(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def contrast_ratio(a: np.ndarray, b: np.ndarray) -> float:
    la, lb = float(np.median(_lum(a))), float(np.median(_lum(b)))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _read_time(text: str) -> float:
    cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text))
    words = len(re.findall(r"[A-Za-z0-9'’]+", text))
    return 0.4 + words / 3.3 + cjk / 7.0


def _label(box: dict) -> str:
    t = " ".join(box["text"].split())
    return f"layers[{box['path']}] {box['kind']} \"{t[:32]}\""


def _carried(path: str, layers: dict[str, dict]) -> bool:
    above = [layers[p] for p in layers if path.startswith(p + "/")]
    return any(e["kind"] in ("camera", "motionPath") or _animated(e.get("params")) for x in above for e in x.get("chain") or [])


def _overlap(a: dict, b: dict) -> bool:
    ix = max(0.0, min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]))
    iy = max(0.0, min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]))
    small = min((a["x1"] - a["x0"]) * (a["y1"] - a["y0"]), (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]))
    return small > 0 and ix * iy > 0.15 * small


def _treated(path: str, layers: dict[str, dict]) -> tuple:
    flip, effects = [False, False], []
    for p, lyr in layers.items():
        if p == path or path.startswith(p + "/"):
            for e in lyr.get("chain") or []:
                effects += [e.get("params")] if e.get("kind") == "effect" else []
                s = (e.get("params") or {}).get("scale") if e.get("kind") == "transform" else None
                for k, v in enumerate(s if isinstance(s, list) else (s, s)):
                    flip[k] ^= isinstance(v, (int, float)) and v < 0
    return flip, effects


def _animated(v) -> bool:
    return looks_like_anim(v) or any(map(_animated, v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()))


def _frames(prep, step: float, span: tuple[float, float] | None = None) -> tuple[float, list[int]]:
    c = prep.composition["canvas"]
    fps, n = float(c["fps"]), frame_count(prep.composition)
    a, b = (0, n - 1) if span is None else (max(0, round(span[0] * fps)), min(n - 1, round(span[1] * fps)))
    if b < a or (b == a and n > 1):
        raise ValueError(f"the range {span[0]:g}-{span[1]:g} s has no frames in the {n / fps:g} s composition")
    t0 = a / fps
    return fps, sorted({min(b, round((t0 + i * step) * fps)) for i in range(int((b - a) / fps / step) + 1)} | {a, b})


def pick_backend(comp: dict, backend: str = "auto") -> str:
    if backend in ("chrome", "native"):
        return backend
    from ..render.native import missing
    from ..render.native.check import uncovered
    return "chrome" if missing() or uncovered(comp) else "native"


class _Digest:
    def __init__(self, frames: list[int], fps: float, W: int, H: int, beat: Callable[..., None] | None = None):
        self.W, self.H, self.count, self.beat = W, H, len(frames), beat
        dt = (frames[-1] - frames[0]) / fps / max(1, len(frames) - 1) if len(frames) > 1 else 1.0
        self.motion = Stream(dt or 1.0, W, H)
        self.fills: list[float] = []
        self.edge: list[dict] = []
        self.first_std: float | None = None

    def __call__(self, i: int, img: np.ndarray, texts: list[dict], layers: list[dict]) -> None:
        from . import collide, fill
        if self.beat:
            self.beat(f"frame {i + 1} of {self.count}")
        if self.first_std is None:
            self.first_std = spread(img)
        self.motion.add(img)
        self.fills.append(fill.detail(img))
        z = {o["path"]: o["z"] for o in layers}
        for b in texts:
            b.setdefault("z", z.get(b["path"], -1))
        self.edge.append(collide.edge_contrast(img, texts, layers, self.W, self.H))


def _sample_native(prep, frames: list[int], digest: _Digest):
    from . import native_look
    boxes, layers, hidden, warns = native_look.sample(prep, frames, digest)

    def without(f: int, paths: set) -> np.ndarray:
        return native_look.render_without(prep, f, paths)

    def texts_at(times: list[float]) -> list[list[dict]]:
        fps, last = float(prep.composition["canvas"]["fps"]), frame_count(prep.composition) - 1
        return native_look.read_texts(prep, [min(round(t * fps), last) for t in times])
    return boxes, layers, hidden, [], without, texts_at, [w for w in warns if w not in prep.warnings]


async def _sample(prep, frames: list[int], digest: _Digest):
    from .native_look import crop_box
    boxes, layers = {}, {}
    async with Session(prep, "jpeg") as s:
        for i, f in enumerate(frames):
            img = (await s.frame(f))[..., :3]
            boxes[f] = await s.page.evaluate(TEXT_JS)
            layers[f] = await s.page.evaluate(LAYER_JS)
            digest(i, img, boxes[f], layers[f])
            del img
        mids: dict[str, int] = {}
        seen: dict[str, list[int]] = {}
        for f in frames:
            for b in boxes[f]:
                if b["opacity"] > 0.8:
                    seen.setdefault(b["path"], []).append(f)
        for p, fs in seen.items():
            mids[p] = fs[len(fs) // 2]
        hidden = {}
        n_err = len(s.page.errors)
        for p, f in mids.items():
            x0, y0, x1, y1 = crop_box(next(b for b in boxes[f] if b["path"] == p), s.width, s.height)
            if x1 - x0 < 2 or y1 - y0 < 2:
                continue
            sel = f'.c2v-layer[data-path="{p}"]'
            styles = [f"{sel},{sel} *{{color:transparent!important;-webkit-text-fill-color:transparent!important;"
                      f"-webkit-text-stroke-color:transparent!important;text-shadow:none!important}}",
                      f"{sel}{{visibility:hidden!important}}"]
            await s.page.evaluate(HIDE_JS % json.dumps(""))
            shot = (await s.frame(f))[y0:y1, x0:x1, :3].copy()
            for css in styles:
                try:
                    await s.page.evaluate(HIDE_JS % json.dumps(css))
                    img = (await s.frame(f))[y0:y1, x0:x1, :3].copy()
                except Exception:
                    continue
                if (np.abs(img.astype(np.int16) - shot.astype(np.int16)).max(axis=-1) >= 4).sum() >= 30:
                    hidden[p] = (f, (x0, y0), shot, img)
                    break
        await s.page.evaluate(HIDE_JS % json.dumps(""))
        errors = list(s.page.errors)[:n_err]
    return boxes, layers, hidden, errors, None


def caption_words(comp: dict, words: list[dict] | None = None) -> list[dict] | None:
    if words:
        return words
    out = []
    for s in spans(comp):
        if s.layer.get("kind") == "captions":
            for w in (s.layer.get("params") or {}).get("words") or []:
                if isinstance(w, dict) and isinstance(w.get("start"), (int, float)):
                    word = {"text": str(w.get("text", "")), "start": s.zero + w["start"] * s.rate,
                            "end": s.zero + float(w.get("end", w["start"] + 0.3)) * s.rate}
                    if word not in out:
                        out.append(word)
    return out or None


def run(comp: dict, resolver: MediaResolver | None = None, step: float = 0.25,
        values: dict | None = None, backend: str = "auto", words: list[dict] | None = None,
        span: tuple[float, float] | None = None, bare_end: bool = False,
        beat: Callable[..., None] | None = None, engine_3d: str | None = None) -> LookReport:
    comp = drawn_with(comp, engine_3d if engine_3d in ("pygfx", "raycast") else PER_SCENE)
    spoken = words
    resolver = resolver or MediaResolver(allow_files=False)
    used = pick_backend(comp, backend)
    prep = prepare(comp, values=values, resolver=resolver)
    shaders.ready(prep)
    fps, frames = _frames(prep, step, span)
    whole = span is None
    comp_r = prep.composition
    W, H = int(comp_r["canvas"]["width"]), int(comp_r["canvas"]["height"])
    dg = _Digest(frames, fps, W, H, beat)
    warns = []
    if used == "native":
        try:
            boxes, layers, hidden, errors, without, texts_at, warns = _sample_native(prep, frames, dg)
        except NotCovered:
            if backend != "auto":
                raise
            used, dg = "chrome", _Digest(frames, fps, W, H, beat)
    if used == "chrome":
        boxes, layers, hidden, errors, without, texts_at = *asyncio.run(_sample(prep, frames, dg)), None
    rep = LookReport(page_errors=errors, samples=len(frames), backend=used)
    F = rep.findings
    F += [Finding("warning", None, "renderer", w, "the frames show the renderer's fallback; fix what the warning "
                  "names for the intended look") for w in warns if engine_3d != "blender" or not w.endswith(BLENDER_ONLY)]
    t_of = {f: f / fps for f in frames}
    dt = (frames[-1] - frames[0]) / fps / max(1, len(frames) - 1)

    tracks: dict[str, list[tuple[int, dict]]] = {}
    for f in frames:
        for b in boxes[f]:
            tracks.setdefault(b["path"], []).append((f, b))

    held = {s.path: s.layer for s in spans(comp_r)}
    for p, tr in tracks.items():
        vis = [(f, b) for f, b in tr if b["opacity"] > 0.5]
        out = [(f, b) for f, b in vis if b["x0"] < -2 or b["y0"] < -2 or b["x1"] > W + 2 or b["y1"] > H + 2]
        read = sum(b["opacity"] > 0.8 for _, b in vis if not any(b is x for _, x in out)) * dt
        passes = bool(out) and _carried(p, held) and (not whole or read >= _read_time(out[0][1]["text"]))
        if _consecutive(out, frames) >= 2 and not passes:
            f, b = out[len(out) // 2]
            F.append(Finding("warning", t_of[f], _label(b), f"text runs off the canvas (box x {b['x0']:.0f}..{b['x1']:.0f}"
                             f", y {b['y0']:.0f}..{b['y1']:.0f} on {W}x{H}) for {len(out) * dt:.2f} s",
                             "smaller size, set max_width to wrap, or move it inside the canvas"))
        if vis:
            f, b = max(vis, key=lambda x: x[1]["lineH"])
            F += too_small(b["lineH"] / 1.2, W, H, t_of[f], _label(b))
        full = [(f, b) for f, b in tr if b["opacity"] > 0.8]
        if full and tr[0][1]["kind"] not in ("captions", "counter", "chart", "code"):
            shown = len(full) * dt
            txt = max((b["text"] for _, b in full), key=len)
            need = _read_time(txt)
            words = len(txt.split())
            ends_with_comp = full[-1][0] >= frames[-2] if len(frames) > 1 else False
            cut = not whole and full[0][0] == frames[0]
            if shown + 1e-6 < need and not ends_with_comp and not cut:
                F.append(Finding("warning" if words > 2 else "info", t_of[full[0][0]], _label(full[0][1]),
                                 f"fully readable for about {shown:.2f} s, reading it needs about {need:.1f} s",
                                 "hold the text longer (layer duration or later exit) or cut words"))

    shown_at: dict[str, dict[int, dict]] = {}
    for f in frames:
        for x in boxes[f]:
            if x["opacity"] > 0.5:
                shown_at.setdefault(x["path"], {}).setdefault(f, x)
    paths = list(tracks)
    for i, a in enumerate(paths):
        for b2 in paths[i + 1:]:
            if b2.startswith(a + "/") or a.startswith(b2 + "/"):
                continue
            sa, sb = shown_at.get(a, {}), shown_at.get(b2, {})
            hits = []
            for f in sorted(sa.keys() & sb.keys()):
                A, B = sa[f], sb[f]
                if any(_overlap(q, r) for q in A.get("runs", (A,)) for r in B.get("runs", (B,))) and not (
                        A["text"] == B["text"] and _treated(a, held) != _treated(b2, held)):
                    hits.append((f, A))
            if _consecutive(hits, frames) >= 2:
                f, A = hits[len(hits) // 2]
                B = next(x for x in boxes[f] if x["path"] == b2)
                F.append(Finding("warning", t_of[f], f"{_label(A)} and {_label(B)}", f"two texts overlap for "
                                 f"{len(hits) * dt:.2f} s", "move one, or time them so one "
                                 "leaves before the other arrives"))

    for p, (f, _, shot, img_h) in hidden.items():
        d = np.abs(shot.astype(np.int16) - img_h.astype(np.int16)).max(axis=-1)
        ink = d >= max(4, 0.6 * int(d.max()))
        if ink.sum() < 30:
            continue
        cr = contrast_ratio(shot[ink], img_h[ink])
        b = next(x for x in boxes[f] if x["path"] == p)
        big = b["lineH"] / 1.2 >= 0.045 * H
        if cr < 3.0 or (cr < 4.5 and not big):
            F.append(Finding("warning" if cr < 3.0 else "info", t_of[f], _label(b), f"contrast {cr:.1f}:1 against "
                             "what is behind it (want >= 4.5:1, >= 3:1 for large display text)",
                             "darken / lighten the text or the background under it, add a plate, a scrim or a shadow"))
    times = [t_of[f] for f in frames]
    mf, rep.motion = analyse(comp_r, times, dg.motion, [layers[f] for f in frames], [boxes[f] for f in frames], whole)
    F += [Finding(m.level, m.t, m.where, m.problem, m.fix) for m in mf]
    from . import collide
    cf = collide.analyse(comp_r, times, [layers[f] for f in frames],
                         [boxes[f] for f in frames], hidden, frames, dg.edge, without, caption_words(comp_r, spoken), texts_at)
    F += [Finding(m.level, m.t, m.where, m.problem, m.fix) for m in cf]
    from . import fill, labels
    lf = labels.chart_params(comp_r) + labels.sampled(comp_r, times, [layers[f] for f in frames],
                                                      [boxes[f] for f in frames])
    F += [Finding(m.level, m.t, m.where, m.problem, m.fix) for m in lf]
    ff, fs = fill.analyse(times, dg.fills, float(comp_r["canvas"]["duration"]), bare_end)
    F += [Finding(x["level"], x["t"], x["where"], x["problem"], x["fix"]) for x in ff]
    big = max(((b["lineH"] / 1.2 / H, b) for f in frames for b in boxes[f] if b["opacity"] > 0.8),
              key=lambda x: x[0], default=None)
    rep.measures = {"peak_fill": fs.get("peak_fill"), "end_fill": fs.get("end_fill")}
    if frames[0] == 0:
        rep.measures["first_frame_flat"] = dg.first_std < FLAT
    if big:
        rep.measures |= {"max_text": round(big[0], 4), "max_text_label": _label(big[1])}
    rep.sample_times = [t_of[f] for f in frames]
    rep.layer_samples = [layers[f] for f in frames]
    for f in frames:
        for b in boxes[f]:
            rep.text_tracks.setdefault(b["path"], []).append((t_of[f], round(float(b["opacity"]), 3), b.get("full", b["text"]),
                                                                 round(float(b["lineH"]) / 1.2 / H, 4)))
    if used == "native" and scene.has_scene(comp_r["layers"]):
        F += scene.check(comp_r, replace(prep, composition=drawn_with(comp_r, engine_3d or PER_SCENE)), frames, beat=beat)[0]
        rep.three_d, found = three_d.survey(prep, frames, engine_3d, whole, beat)
        F += found
    if whole and prep.audio:
        rep.sound, heard = listen(follow(prep.audio, lambda: prep), frame_count(comp_r) / fps)
        F += heard
    F.sort(key=lambda x: ({"error": 0, "warning": 1, "info": 2}[x.level], x.t if x.t is not None else -1))
    return rep


def _consecutive(hits: list, frames: list[int]) -> int:
    idx = sorted(frames.index(f) for f, _ in hits)
    best = cur = 0
    for i, k in enumerate(idx):
        cur = cur + 1 if i and k == idx[i - 1] + 1 else 1
        best = max(best, cur)
    return best
