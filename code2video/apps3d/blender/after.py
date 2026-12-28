import json
import sys

import bpy

print("c2v:script ends", flush=True)
a = json.loads(sys.argv[sys.argv.index("--") + 1])
if bpy.context.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
for image in bpy.data.images:
    if image.is_dirty:
        image.pack()
bpy.context.scene["c2v_handlers"] = "\n".join(
    f"{kind} {f.__name__}" for kind in dir(bpy.app.handlers) if kind.startswith(("frame_change", "depsgraph", "render"))
    for f in getattr(bpy.app.handlers, kind) if f.__module__ == "__main__")
bpy.ops.wm.save_as_mainfile(filepath=a["made"], compress=True)
