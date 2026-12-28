import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code2video" / "render"))
from blender.stage import Stage  # noqa: E402

asked, out = sys.argv[sys.argv.index("--") + 1:]
job = json.loads(Path(asked).read_text(encoding="utf-8"))
stage, made = Stage(job["desc"], None, "CPU"), {}
for n, state in enumerate(job["states"]):
    stage.apply(state, 64, 64)
    layer = stage.scene.view_layers[0]
    layer.update()
    points = []
    for it in stage.items:
        for ob, *_ in it["model"].objects if "model" in it else ():
            if ob.type == "MESH" and not ob.hide_render:
                me = ob.evaluated_get(layer.depsgraph).data
                co = np.empty(3 * len(me.vertices), np.float32)
                me.vertices.foreach_get("co", co)
                world = np.array(ob.evaluated_get(layer.depsgraph).matrix_world)
                points.append((np.insert(co.reshape(-1, 3), 3, 1, 1) @ world.T)[:, [0, 2, 1]] * [1, 1, -1])
    made[f"s{n}"] = np.concatenate(points)
np.savez(out, **made)
