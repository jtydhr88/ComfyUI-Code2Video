import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code2video" / "render"))
from blender import mattes  # noqa: E402

out, *names = sys.argv[sys.argv.index("--") + 1:]
out = Path(out)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine, sc.render.film_transparent, sc.render.use_motion_blur = "CYCLES", True, True
sc.camera = bpy.data.objects.new("eye", bpy.data.cameras.new("eye"))
sc.collection.objects.link(sc.camera)
sc.camera.location = (0, 0, 8)
bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(-1.4, 0, 0))
ball = bpy.context.object
for frame, x in ((0, -1.7), (2, -1.1)):
    ball.location.x = x
    ball.keyframe_insert("location", frame=frame)
bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=2, location=(1.2, 0, 0), rotation=(0.4, 0.3, 0))
post = bpy.context.object
sc.frame_set(1)


def shares():
    mattes.write(sc, out.with_suffix(".exr"), 320, 180, 256)
    return mattes.read(out.with_suffix(".exr"))


mattes.turn_on(sc)
with mattes.titled([*zip((ball, post), names)]):
    planes, ids = shares()
who, share = mattes.ranked(planes)
alone = {}
for ob, name, other in ((ball, names[0], post), (post, names[1], ball)):
    other.hide_render = True
    alone[name] = float(shares()[0]["Combined.A"].mean())
    other.hide_render = False
whole = (share * (who != 0)).sum(-1)
solid = planes["Combined.A"] > 0.999
out.write_text(json.dumps({"ids": list(ids), "least": float(whole[solid].min()), "most": float(whole.max()), "mixed": int(((share[..., 0] > 0.05) & (share[..., 0] < 0.95)).sum()),
                           "shares": {n: float((share * (who == ids[n])).sum(-1).mean()) for n in names}, "alone": alone}), encoding="utf-8")
