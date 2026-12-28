from __future__ import annotations

import json
import math

from code2video.catalogue import _comfy_on_path


def hexed(*linear: float) -> str:
    srgb = [c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in linear]
    return "#" + "".join(f"{round(c * 255):02x}" for c in srgb)


def nodes_music_box(engine: str = "blender", samples: int = 128) -> dict:
    _comfy_on_path()
    from code2video.nodes.three_d import Camera3D, Lights3D, Scene3D
    from code2video.nodes.three_d_objects import Group3D, Primitive3D

    def made(shape, size, color, **kw):
        w, h, d = size
        return Primitive3D.execute(shape=shape, width=w, height=h, depth=d, color=color, **kw).result[0]

    def numbered(objects):
        return {f"object{i}": o for i, o in enumerate(objects)}

    pin = dict(metalness=1.0, roughness=0.18)
    barrel = [made("cylinder", (2, 4.6, 2), hexed(.83, .56, .2), metalness=1.0, roughness=0.3, segments=128, rotation_z=90.0)]
    for i in range(40):
        a, x = i * 2.399, -2.1 + 4.2 * ((i * 0.618) % 1)
        barrel.append(made("box", (.04, .13, .04), hexed(.8, .81, .84), position_x=x, position_y=1.015 * math.cos(a),
                           position_z=1.015 * math.sin(a), rotation_x=math.degrees(a), **pin))
    teeth = [made("box", (.18, .05, 1.98 - .03 * k), hexed(.62, .64, .67), metalness=1.0, roughness=0.27, position_x=(k - 9.5) * .24,
                  position_y=-.125, position_z=1.02 + (1.98 - .03 * k) / 2) for k in range(20)]
    floor = made("box", (10, .1, 9), hexed(.17, .065, .024), roughness=0.4, position_y=-1.35, position_z=.5)
    lamps = [{"type": "rectArea", "intensity": watts / (math.pi * w * h), "width": w, "height": h, "color": hexed(*color),
              "position": dict(zip("xyz", at)), "target": dict(zip("xyz", to))}
             for watts, w, h, color, at, to in ((420, 5, 2, (1, .86, .68), (-3, 6, -3.5), (0, 0, .8)),
                                                (200, 1.2, 4, (1, .78, .55), (5, 5, 3), (0, 0, 1)))]
    lights = Lights3D.execute("none", fill=.03 * math.pi, sky_color=hexed(1, .8, .667), fill_ground_color=hexed(1, .8, .667),
                              lights_json=json.dumps(lamps)).result[0]
    camera = Camera3D.execute(fov=math.degrees(2 * math.atan(36 / 31 / 2 * 9 / 16)), position_x=-2.2, position_y=3.3, position_z=4.6,
                              target_x=-.2, target_y=-.2, target_z=1.15, dof=True, focus=5.0, aperture=.00033).result[0]
    objects = [Group3D.execute(numbered(barrel)).result[0], Group3D.execute(numbered(teeth)).result[0], floor, lights, camera]
    return Scene3D.execute(numbered(objects), engine=engine, samples=samples, tone_mapping="agx", shadows="pcf").result[0]
