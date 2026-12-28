from __future__ import annotations

import atexit
import functools
import json
import tempfile
from pathlib import Path

from comfy_api.latest import io

from .common import Object3D, resolver
from .three_d_inputs import CAT3
from .three_d_objects import Model3D

FILE_INPUTS = {"model_3d", "src", "model_info", "model_index", "animation", "animation_speed", "animation_offset",
               "animation_loop", "animation_time", "animation2", "animation2_offset", "animation_mix"}
WASM = Path(__file__).resolve().parents[1] / "vendor" / "sculta" / "sculta.wasm"


@functools.cache
def sculta_engine():
    import wasmtime
    engine = wasmtime.Engine()
    atexit.register(engine.close)
    return engine


@functools.cache
def sculta_module():
    import wasmtime
    module = wasmtime.Module.from_file(sculta_engine(), str(WASM))
    atexit.register(module.close)
    return module


def build_glb(script: str) -> bytes:
    import wasmtime
    module = sculta_module()
    store = wasmtime.Store(sculta_engine())
    ex = wasmtime.Instance(store, module, []).exports(store)
    mem = ex["memory"]

    def result() -> bytes:
        p, n = ex["sculta_result_ptr"](store), ex["sculta_result_len"](store)
        b = bytes(mem.read(store, p, p + n))
        if ex["sculta_result_is_err"](store):
            raise ValueError(f"3D Script Model: {b.decode()}")
        return b

    code = script.encode()
    sid = ex["sculta_session_new"](store)
    ptr = ex["sculta_alloc"](store, len(code))
    mem.write(store, code, ptr)
    ex["sculta_session_eval"](store, sid, ptr, len(code), 0, 1)
    obs = json.loads(result())
    if not obs.get("ok"):
        raise ValueError(f"3D Script Model: {obs.get('error')}")
    ex["sculta_session_export_scene"](store, sid)
    return result()


class ScriptModel3D(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_3DScriptModel", display_name="3D Script Model", category=CAT3,
            description="A model built from a Sculta-Pipe script (revolve, sweep, loft, booleans, bevel, threads) by "
                        "the bundled Sculta engine; every named part can be moved on its own with parts_json or explode and followed "
                        "by an Anchor. For agents: the language is in the guide, topic sculta.",
            inputs=[io.String.Input("script", multiline=True, default="body = box(1, 1, 1) | bevel(all, 0.1, segs=3)",
                                    tooltip="The model as a Sculta-Pipe script, one part per line: name = "
                                            "expression. Every name becomes a part that can be moved on its own; "
                                            "group(\"a/b\", [...]) puts parts together, pivot() sets what they turn "
                                            "about."),
                    *[i for i in Model3D.define_schema().inputs if i.id not in FILE_INPUTS]],
            outputs=[Object3D.Output("object3d")])

    @classmethod
    def execute(cls, script="", **kw) -> io.NodeOutput:
        with tempfile.TemporaryDirectory(prefix="c2v-sculta-") as d:
            out = Path(d) / "model.glb"
            out.write_bytes(build_glb(script))
            ref = resolver().store_file(out)
        return Model3D.execute(src=ref, **kw)


NODES = [ScriptModel3D]
