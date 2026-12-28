import os
import subprocess
import sys
import time

import numpy as np


class Fill:
    def handle(self, op, args, ctx):
        if op == "fill":
            f = ctx.frame()
            f[...] = args["rgba"]
            f[0, 0] = (args["n"] % 256, 0, 0, 255)
            return {"pid": os.getpid()}
        if op == "sleep":
            time.sleep(args["s"])
            return {}
        if op == "fail":
            raise ValueError("asked to fail")
        if op == "print":
            print("hello from the worker", flush=True)
            return {}
        return {"echo": args}


class HangOnClose(Fill):
    def close(self):
        while True:
            pass


class Spawner(Fill):
    def handle(self, op, args, ctx):
        if op == "spawn":
            p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
            return {"child": p.pid}
        return super().handle(op, args, ctx)


class Pygfx:
    def __init__(self):
        import pygfx as gfx
        from rendercanvas.offscreen import RenderCanvas
        self.gfx = gfx
        self.canvas = RenderCanvas(size=(320, 180), pixel_ratio=1)
        self.renderer = gfx.renderers.WgpuRenderer(self.canvas)
        self.scene = gfx.Scene()
        self.scene.add(gfx.Background.from_color("#203040"))
        self.mesh = gfx.Mesh(gfx.box_geometry(1, 1, 1), gfx.MeshBasicMaterial(color="#ff8800"))
        self.scene.add(self.mesh)
        self.camera = gfx.PerspectiveCamera(50, 16 / 9)
        self.camera.local.position = (0, 0, 3)

    def handle(self, op, args, ctx):
        self.mesh.local.euler_y = args.get("angle", 0.0)
        self.canvas.request_draw(lambda: self.renderer.render(self.scene, self.camera))
        img = np.asarray(self.canvas.draw())
        f = ctx.frame()
        f[...] = img[: f.shape[0], : f.shape[1], :4]
        import wgpu
        return {"adapter": str(self.renderer.device.adapter.info.get("device", "")), "wgpu": wgpu.__version__}

    def close(self):
        while True:
            pass
