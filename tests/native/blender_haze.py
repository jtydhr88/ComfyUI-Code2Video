import sys
from pathlib import Path

import bpy

OUT = Path(sys.argv[sys.argv.index("--") + 1])


def filled(file, colour, density, glass=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=2)
    ob, mat = bpy.context.object, bpy.data.materials.new("Haze")
    ob.name, mat.use_nodes = "Haze", True
    ob.data.materials.append(mat)
    t = mat.node_tree
    if glass:
        t.nodes["Principled BSDF"].inputs["Transmission Weight"].default_value = 1
    else:
        t.nodes.remove(t.nodes["Principled BSDF"])
    air = t.nodes.new("ShaderNodeVolumeScatter")
    air.inputs["Color"].default_value, air.inputs["Density"].default_value, air.inputs["Anisotropy"].default_value = (*colour, 1), density, 0
    t.links.new(air.outputs[0], t.nodes["Material Output"].inputs["Volume"])
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / file))


filled("cloud.blend", (1, 1, 1), 2.0)
filled("tint.blend", (0.2, 0.5, 1.0), 0.5)
filled("milk.blend", (1, 1, 1), 2.0, glass=True)
