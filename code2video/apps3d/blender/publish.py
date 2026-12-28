import json
import sys
from pathlib import Path

import bpy

PATHS = ("FILE_PATH", "DIR_PATH")


def holders():
    for kind in ("images", "volumes", "cache_files", "sounds", "fonts", "libraries", "movieclips"):
        yield from getattr(bpy.data, kind)
    for ob in bpy.data.objects:
        for m in ob.modifiers:
            yield m
            yield from getattr(m, "bakes", ())
            if m.type == "FLUID" and m.fluid_type == "DOMAIN":
                yield m.domain_settings


def main():
    a = json.loads(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.open_mainfile(filepath=a["file"], load_ui=False)
    bpy.ops.file.pack_all()
    before, after, outside = Path(a["files_before"]).resolve(), Path(a["files"]).resolve(), set()
    for x in holders():
        for p in x.bl_rna.properties:
            value = getattr(x, p.identifier, "") if p.type == "STRING" and p.subtype in PATHS and not p.is_readonly else ""
            if not value or value == "<builtin>":
                continue
            at = Path(bpy.path.abspath(value, library=x.library if isinstance(x, bpy.types.ID) else None)).resolve()
            if at.is_relative_to(before):
                setattr(x, p.identifier, str(after / at.relative_to(before)))
            elif not getattr(x, "packed_file", None):
                outside.add(str(at))
    bpy.ops.wm.save_as_mainfile(filepath=a["to"], compress=True)
    Path(a["out"]).write_text(json.dumps(sorted(outside)), encoding="utf-8")


main()
