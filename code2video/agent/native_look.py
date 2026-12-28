from __future__ import annotations

import sys
from contextlib import contextmanager

import numpy as np

from ..schema import markup

TEXT_HELPERS = ("draw_glyphs", "draw_text", "draw_block")
MOST = 2000


class Recorder:
    def __init__(self):
        self.stack: list = []
        self.lay: list = []
        self.order: list[str] = []
        self.texts: dict = {}
        self.drawn: dict = {}
        self.hide: set[str] = set()
        self.hide_glyphs: set[str] = set()
        self.inks: dict[int, tuple | None] = {}

    def ink(self, blob, draw) -> tuple[float, float, float, float] | None:
        k = blob.uniqueID()
        if k not in self.inks:
            self.inks[k] = ink(blob, draw)
        return self.inks[k]


def ink(blob, draw) -> tuple[float, float, float, float] | None:
    import skia
    r = blob.bounds()
    k = min(1.0, 1024 / max(r.width(), r.height(), 1))
    a = np.zeros((int(r.height() * k) + 1, int(r.width() * k) + 1, 4), np.uint8)
    canvas = skia.Surface(a).getCanvas()
    canvas.scale(k, k)
    canvas.translate(-r.left(), -r.top())
    draw(canvas, blob, 0, 0, skia.Paint(AntiAlias=True))
    y, x = np.nonzero(a[..., 3])
    return (r.left() + x.min() / k, r.top() + y.min() / k, r.left() + (x.max() + 1) / k, r.top() + (y.max() + 1) / k) if len(x) else None


def code_layer_drawn(rec: Recorder, item) -> None:
    path, st = item.node.path, item.st
    b = st.data["drawn"]
    rec.drawn[path] = b and (max(b[0], 0.0), max(b[1], 0.0), min(b[2], st.w), min(b[3], st.h))
    seen = set()
    for txt, rect, alpha, size in () if path in rec.hide_glyphs else st.data["texts"]:
        t = rec.texts.setdefault(path, {"item": item, "rects": [], "alpha": 0.0, "text": "", "lineH": 1e9})
        t["rects"].append(rect)
        t["alpha"] = max(t["alpha"], alpha)
        t["lineH"] = min(t["lineH"], 1.2 * size)
        at = (txt, *(round(v / max(0.1 * size, 1)) for v in rect))
        if at not in seen and len(t["text"]) < MOST:
            t["text"] = (t["text"] + " " + txt).strip()
        seen.add(at)


@contextmanager
def recording(rec: Recorder):
    import skia
    from ..render.native import compositor
    from ..render.native.kinds import datadraw
    import importlib
    T = importlib.import_module("..render.native.text.layout", __package__)

    orig_item, orig_content, orig_tb = compositor.draw_item, compositor.draw_content, skia.Canvas.drawTextBlob
    helpers = {n: getattr(datadraw, n) for n in TEXT_HELPERS}
    helpers["draw"] = T.draw

    def draw_item(canvas, item, session, blend=None):
        if item.node.path in rec.hide:
            return None
        rec.order.append(item.node.path)
        return orig_item(canvas, item, session, blend)

    def draw_content(canvas, item, session):
        m = canvas.getTotalMatrix()
        inv = skia.Matrix()
        rec.stack.append((item, inv if m.invert(inv) else None))
        item.st.data["no_text"] = item.node.path in rec.hide_glyphs
        try:
            orig_content(canvas, item, session)
        finally:
            rec.stack.pop()
        if item.node.kind == "code":
            code_layer_drawn(rec, item)

    def with_lay(fn):
        def w(canvas, lay, *a, **k):
            rec.lay.append(lay)
            try:
                return fn(canvas, lay, *a, **k)
            finally:
                rec.lay.pop()
        return w

    def draw_text_blob(self, blob, x, y, paint):
        if rec.stack:
            item, inv = rec.stack[-1]
            path = item.node.path
            if path in rec.hide_glyphs:
                return None
            if inv is not None and blob is not None and (box := rec.ink(blob, orig_tb)):
                m = skia.Matrix.Concat(inv, self.getTotalMatrix())
                r = m.mapRect(skia.Rect.MakeLTRB(*box).makeOffset(x, y))
                t = rec.texts.setdefault(path, {"item": item, "rects": [], "alpha": 0.0, "text": "", "lineH": 1e9})
                t["rects"].append((r.left(), r.top(), r.right(), r.bottom()))
                t["alpha"] = max(t["alpha"], paint.getAlphaf())
                if rec.lay:
                    lay = rec.lay[-1]
                    txt = "".join(lay.graphemes)
                    sc = abs(m.getScaleY()) + abs(m.getSkewY()) or 1.0
                    size = lay.style.size if lay.style is not None else (lay.ascent + lay.descent) / 1.2
                    t["lineH"] = min(t["lineH"], 1.2 * size * sc)
                else:
                    prm = item.st.params or {}
                    txt = (markup.plain if prm.get("markup") else str)(str(prm.get("text") or ""))
                    t["lineH"] = min(t["lineH"], m.mapRect(blob.bounds()).height())
                if txt and txt not in t["text"] and len(t["text"]) < MOST:
                    t["text"] = (t["text"] + " " + txt).strip()
        return orig_tb(self, blob, x, y, paint)

    swapped = []
    native = compositor.__name__.rpartition(".")[0]
    for name, mod in list(sys.modules.items()):
        if not name.startswith(native) or mod is None:
            continue
        for h, fn in helpers.items():
            if getattr(mod, h, None) is fn:
                swapped.append((mod, h, fn))
                setattr(mod, h, with_lay(fn))
    compositor.draw_item, compositor.draw_content = draw_item, draw_content
    skia.Canvas.drawTextBlob = draw_text_blob
    try:
        yield rec
    finally:
        compositor.draw_item, compositor.draw_content = orig_item, orig_content
        skia.Canvas.drawTextBlob = orig_tb
        for mod, h, fn in swapped:
            setattr(mod, h, fn)


def _opacity(st) -> float:
    op = 1.0
    while st is not None:
        op *= max(0.0, min(1.0, float(st.tr.get("opacity", 1.0)) * float(st.mod.get("opacity", 1.0))))
        st = st.parent
    return op


def _walk(items):
    for it in items:
        yield it
        yield from _walk(it.children)


def _canvas_box(node, st, rect, W, H):
    from ..render.native.kinds.refs import apply, box_matrix, corners
    try:
        m = box_matrix(node, st)
    except Exception:
        return None, 1.0
    c = apply(m, corners(*rect))
    det = abs(m[0, 0] * m[1, 1] - m[0, 1] * m[1, 0]) ** 0.5
    return (float(c[:, 0].min()), float(c[:, 1].min()), float(c[:, 0].max()), float(c[:, 1].max())), det


def measure_frame(session, rec: Recorder, f: int) -> tuple[np.ndarray, list[dict], list[dict]]:
    from ..render.native.evaluate import evaluate_frame
    rec.order.clear()
    rec.texts.clear()
    rec.drawn.clear()
    img = session.frame(f)[..., :3]
    W, H = float(session.width), float(session.height)
    z = {p: i for i, p in enumerate(rec.order)}
    texts = []
    for path, t in rec.texts.items():
        item = t["item"]
        r = np.array(t["rects"])
        box, sc = _canvas_box(item.node, item.st, (r[:, 0].min(), r[:, 1].min(), r[:, 2].max(), r[:, 3].max()), W, H)
        if box is None:
            continue
        op = _opacity(item.st) * t["alpha"]
        if op < 0.05:
            continue
        texts.append({"path": path, "kind": item.node.kind, "text": t["text"][:80], "full": t["text"], "x0": box[0], "y0": box[1],
                      "x1": box[2], "y1": box[3], "opacity": op, "lineH": t["lineH"] * sc, "z": z.get(path, -1)})
        if item.node.kind == "code":
            texts[-1]["runs"] = [dict(zip(("x0", "y0", "x1", "y1"), _canvas_box(item.node, item.st, q, W, H)[0])) for q in t["rects"]]
    layers = []
    items = evaluate_frame(session, session.roots, float(f))
    for it in _walk(items):
        p = it.node.path
        if p not in z:
            continue
        op = _opacity(it.st)
        if op < 0.02:
            continue
        own = rec.drawn.get(p, (0.0, 0.0, float(it.st.w), float(it.st.h)))
        box = own and _canvas_box(it.node, it.st, own, W, H)[0]
        if box is None:
            continue
        x0, y0, x1, y1 = max(0.0, box[0]), max(0.0, box[1]), min(W, box[2]), min(H, box[3])
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        prm = it.st.params or {}
        plate = None
        if it.node.kind == "text" and prm.get("background"):
            plate = {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
        layers.append({"path": p, "kind": it.node.kind, "op": op, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "raw": box,
                       "plate": plate, "z": z[p], "name": it.node.layer.get("name") or it.node.layer.get("id"),
                       "src": prm.get("src") if isinstance(prm.get("src"), str) else None})
    return img, texts, layers


def crop_box(b: dict, W: int, H: int) -> tuple[int, int, int, int]:
    pad = max(8.0, float(b["lineH"]))
    return (int(max(0, b["x0"] - pad)), int(max(0, b["y0"] - pad)), int(min(W, b["x1"] + pad + 1)),
            int(min(H, b["y1"] + pad + 1)))


def sample(prep, frames: list[int], on_frame, raster: str = "auto"):
    from ..render.native import NativeSession, thread

    def go():
        s = NativeSession(prep, raster=raster)
        s.cache_static = False
        rec = Recorder()
        boxes, layers = {}, {}
        W, H = int(s.width), int(s.height)
        try:
            for i, f in enumerate(frames):
                with recording(rec):
                    img, boxes[f], layers[f] = measure_frame(s, rec, f)
                on_frame(i, img, boxes[f], layers[f])
                del img
                thread.yield_point()
            hidden = {}
            with recording(rec):
                seen: dict[str, list[int]] = {}
                for f in frames:
                    for b in boxes[f]:
                        if b["opacity"] > 0.8:
                            seen.setdefault(b["path"], []).append(f)
                for p, fs in seen.items():
                    f = fs[len(fs) // 2]
                    x0, y0, x1, y1 = crop_box(next(b for b in boxes[f] if b["path"] == p), W, H)
                    if x1 - x0 < 2 or y1 - y0 < 2:
                        continue
                    shot = s.frame(f)[y0:y1, x0:x1, :3].copy()
                    for mode in ("glyphs", "layer"):
                        (rec.hide_glyphs if mode == "glyphs" else rec.hide).add(p)
                        img = s.frame(f)[y0:y1, x0:x1, :3].copy()
                        rec.hide_glyphs.discard(p)
                        rec.hide.discard(p)
                        if (np.abs(img.astype(np.int16) - shot.astype(np.int16)).max(axis=-1) >= 4).sum() >= 30:
                            hidden[p] = (f, (x0, y0), shot, img)
                            break
        finally:
            s.close()
        return boxes, layers, hidden, list(s.warnings)
    return thread.call(go)


def read_texts(prep, frames: list[int], raster: str = "auto") -> list[list[dict]]:
    from ..render.native import NativeSession, thread

    def go():
        s = NativeSession(prep, raster=raster)
        s.cache_static = False
        rec = Recorder()
        try:
            out = []
            for f in frames:
                with recording(rec):
                    out.append(measure_frame(s, rec, f)[1])
                thread.yield_point()
            return out
        finally:
            s.close()
    return thread.call(go)


def render_without(prep, f: int, hide: set[str], raster: str = "auto") -> np.ndarray:
    from ..render.native import NativeSession, thread

    def go():
        s = NativeSession(prep, raster=raster)
        s.cache_static = False
        rec = Recorder()
        rec.hide |= hide
        try:
            with recording(rec):
                return s.frame(f)[..., :3]
        finally:
            s.close()
    return thread.call(go)
