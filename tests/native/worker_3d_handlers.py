class NoAdapter:
    def __init__(self):
        import wgpu
        wgpu.gpu.request_adapter_sync = lambda **kw: None
        from code2video.render.native.three_d.worker import Handler
        Handler()


class Warp:
    def __init__(self):
        import wgpu

        class Fake:
            info = {"device": "Microsoft Basic Render Driver", "adapter_type": "CPU", "backend_type": "D3D12"}
        wgpu.gpu.request_adapter_sync = lambda **kw: Fake()
        from code2video.render.native.three_d.worker import Handler
        Handler()


class Counted:
    def __init__(self):
        from code2video.render.native.three_d.worker import Handler
        self.h = Handler()

    def handle(self, op, args, ctx):
        if op != "counts":
            return self.h.handle(op, args, ctx)
        import gc
        import sys
        import wgpu
        gc.collect()
        torch = sys.modules.get("torch")
        return {"buffers": wgpu.diagnostics.wgpu_native_counts.get_dict()["Buffer"]["count"],
                "torch": torch is not None, "cuda": torch is not None and torch.cuda.is_initialized()}


class NoKitchen:
    def __init__(self):
        from code2video.render.native.raycast import mesh
        from code2video.render.native.three_d.worker import Handler
        mesh._ck = lambda: None
        self.handle = Handler().handle


class OldPygfx:
    def __init__(self):
        import pygfx
        pygfx.__version__ = "0.17.1"
        from code2video.render.native.three_d.worker import Handler
        Handler()


class Bones:
    def __init__(self):
        from code2video.render.native.three_d.worker import Handler
        Handler()

    def handle(self, op, args, ctx):
        import pygfx as gfx
        from code2video.render.native.three_d.pygfx_scene import Scene
        g = gfx.load_gltf(args["path"], quiet=True)
        plain = next(m.skeleton for m in g.scene.iter() if isinstance(m, gfx.SkinnedMesh))
        mixer = gfx.AnimationMixer()
        actions = [mixer.clip_action(c).play() for c in g.animations]
        names = [c.name for c in g.animations]
        it = Scene({"objects": [{"kind": "model", "path": args["path"], "animation": names[0],
                                 "animation2": names[1]}]}).items[0]
        ours = it["rig"].skeletons[0][0]
        out = []
        for times, weights in args["at"]:
            for acts, mix in ((actions, mixer), (it["actions"], it["mixer"])):
                for a, t, w in zip(acts, times, weights):
                    a.time = t
                    a.set_effective_weight(w)
                mix.update(0)
            plain.update()
            it["rig"].pose([])
            a, b = (sk.bone_matrices_buffer.data["bone_matrices"] for sk in (plain, ours))
            out.append([float(abs(a - b).max()), float(b[1][0][1])])
        return {"at": out}


class Repeat:
    SIZE, PART = (5120, 2880), 256

    def __init__(self):
        from code2video.render.native.three_d.worker import Handler
        Handler()

    def textures(self):
        import numpy as np
        import wgpu
        from pygfx.renderers.wgpu import get_shared
        dev, use, (w, h) = get_shared().device, wgpu.TextureUsage, self.SIZE

        def texture(fmt, usage):
            return dev.create_texture(size=(w, h, 1), format=fmt, usage=use.RENDER_ATTACHMENT | usage)
        color = texture("rgba16float", use.TEXTURE_BINDING | use.COPY_DST)
        depth, target = texture("depth32float", use.TEXTURE_BINDING), texture("rgba32float", use.COPY_SRC)
        noise = np.random.default_rng(0).random((h, w, 4), np.float32).astype(np.float16)
        dev.queue.write_texture({"texture": color, "mip_level": 0, "origin": (0, 0, 0)}, noise,
                                {"offset": 0, "bytes_per_row": 8 * w, "rows_per_image": h}, (w, h, 1))
        views = [t.create_view() for t in (color, depth, target)]
        enc = dev.create_command_encoder()
        enc.begin_render_pass(color_attachments=[], depth_stencil_attachment={
            "view": views[1], "depth_clear_value": 0.99, "depth_load_op": "clear", "depth_store_op": "store"}).end()
        dev.queue.submit([enc.finish()])
        return dev, views, target

    def outcomes(self, effect, dev, views, target, seconds):
        import time
        seen, end = set(), time.monotonic() + seconds
        while time.monotonic() < end and len(seen) < 2:
            enc = dev.create_command_encoder()
            effect.render(enc, *views)
            dev.queue.submit([enc.finish()])
            seen.add(bytes(dev.queue.read_texture(
                {"texture": target, "mip_level": 0, "origin": (self.SIZE[0] // 4, self.SIZE[1] // 4, 0)},
                {"offset": 0, "bytes_per_row": 16 * self.PART, "rows_per_image": self.PART}, (self.PART, self.PART, 1))))
        return len(seen)

    def handle(self, op, args, ctx):
        import numpy as np
        from code2video.render.native.three_d.pygfx_passes import AirPass, BokehPass
        out, scene = [], self.textures()
        for conf in args["passes"]:
            if op == "shaft":
                effect = AirPass()
                effect.configure(conf, np.array(args["inv_proj"]), args["cam"])
            else:
                effect = BokehPass()
                effect.configure(conf, args["cam"])
            effect.blend_state = None
            out.append(self.outcomes(effect, *scene, args["seconds"]))
        return {"outcomes": out}


class Textures:
    def __init__(self):
        import tracemalloc
        import pygfx
        from PIL import Image
        from code2video.render.native.three_d.worker import Handler
        self.h, self.gfx, self.image = Handler(), pygfx, Image.Image
        tracemalloc.start()

    def handle(self, op, args, ctx):
        import gc
        import tracemalloc
        import wgpu
        if op == "fail":
            def crop(im, box=None):
                raise MemoryError("Unable to allocate") if args["with"] == "memory" else wgpu.GPUOutOfMemoryError("Not enough memory left")
            self.image.crop = crop
            return {}
        if op != "textures":
            return self.h.handle(op, args, ctx)
        gc.collect()
        found = [o for o in gc.get_objects() if isinstance(o, self.gfx.Texture) and o.size[:2] == (args["side"],) * 2 and o.format == "4xu1"]
        return {"gpu": sum(o._wgpu_object is not None for o in found), "kept": sum(o.data.nbytes for o in found if o.data is not None),
                "peak": tracemalloc.get_traced_memory()[1]}
