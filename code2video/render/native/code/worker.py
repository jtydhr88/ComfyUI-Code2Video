from __future__ import annotations

import gc
import mimetypes
import re
from pathlib import Path

import skia

from ..cache import MEDIA, image_file
from ..surfaces import Raster
from ..text import Style, book
from ..text.breaker import _breaks
from ..text.layout import _ascent_descent, _font, layout
from .engine import FRAME, READY, SETUP, CodeError, NeedsBrowser, Sandbox, Worked
from .player import Player
from .text import Text

MAX_PIXELS = 1 << 27
_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear)


class Program:
    def __init__(self, raster, budget, args: dict):
        images = [image_file(p) if p else None for _, p in args["assets"]]
        names = [re.split(r"[/:]", ref)[-1] if ref else "" for ref, _ in args["assets"]]
        assets = [img and {"name": n, "type": mimetypes.guess_type(n)[0] or "", "width": img.width(), "height": img.height()}
                  for n, img in zip(names, images)]
        text = Text()
        self.player = Player(raster, images, text, budget)
        self.box = Sandbox(text.host)
        self.waiting = []
        try:
            self.box.call(SETUP, {**args["setup"], "assets": assets})
            self.box.eval(args["code"])
            self.box.call(READY)
            self.waiting.append(self.box.output())
        except BaseException:
            self.box.close()
            raise

    def run(self, args: list) -> None:
        self.box.arm()
        self.box.call(FRAME, args)
        self.waiting.append(self.box.output())

    def draw(self, raster, w: int, h: int, show_text: bool, out) -> dict:
        worked, notes = Worked(), []
        self.player.show_text = show_text
        for o in self.waiting:
            notes += self.player.play(*o, worked)
        self.waiting.clear()
        stage = self.player.stage
        surface = stage.surface
        if (stage.w, stage.h) != (w, h):
            surface = raster.surface(w, h)
            surface.getCanvas().clear(0)
            surface.getCanvas().drawImageRect(stage.surface.makeImageSnapshot(), skia.Rect.MakeWH(w, h), _SAMPLING)
        raster.flush()
        info = skia.ImageInfo.Make(w, h, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType)
        surface.readPixels(info, out, w * 4, 0, 0)
        b = self.player.bounds
        return {"notes": notes, "texts": self.player.texts, "drawn": b and [b.left(), b.top(), b.right(), b.bottom()]}


class Handler:
    def __init__(self):
        self.sessions: dict[int, dict[str, Program]] = {}
        self.raster = None

    def handle(self, op: str, args: dict, ctx):
        try:
            return getattr(self, "op_" + op)(args, ctx)
        except NeedsBrowser as e:
            return {"failed": str(e), "browser": e.what}
        except CodeError as e:
            return {"failed": str(e)}
        except (LookupError, TypeError, ValueError, OverflowError, RecursionError) as e:
            return {"failed": f"bad drawing commands ({type(e).__name__}: {str(e)[:200]})"}
        except MemoryError:
            return {"failed": "out of memory"}

    def op_warm(self, args, ctx):
        self.raster = Raster(args["raster"])
        self.raster.read(self.raster.surface(16, 16))
        book().unpack(Path(args["fonts"]))
        layout("warm", Style("Inter, sans-serif", 20))

    def op_load(self, args, ctx):
        for ref, path in args["fonts"].items():
            book().add_file(ref, Path(path))
        for _, path in args["assets"]:
            if path:
                image_file(path)

    def op_open(self, args, ctx):
        programs = self.sessions.setdefault(args["session"], {})
        if old := programs.pop(args["key"], None):
            old.box.close()

        def budget(w: int, h: int, but) -> None:
            used = sum(sum(p.player.held.values()) + sum(c.w * c.h for c in p.player.canvases.values() if c is not but)
                       for p in programs.values())
            if used + w * h > MAX_PIXELS:
                raise CodeError(f"the canvases of this composition's code layers hold more than {MAX_PIXELS >> 20} million pixels")
        programs[args["key"]] = Program(self.raster, budget, args)

    def op_run(self, args, ctx):
        self.sessions[args["session"]][args["key"]].run(args["frame"])

    def op_draw(self, args, ctx):
        return self.sessions[args["session"]][args["key"]].draw(self.raster, args["w"], args["h"], args["text"], ctx.frame())

    def op_forget(self, args, ctx):
        for p in self.sessions.pop(args["session"], {}).values():
            p.box.close()
        for f in (layout, _font, _ascent_descent, _breaks):
            f.cache_clear()
        MEDIA.clear()
        gc.collect()
        if self.raster.gr is not None:
            self.raster.gr.freeGpuResources()
