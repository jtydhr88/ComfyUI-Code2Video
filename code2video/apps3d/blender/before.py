import json
import sys

import bpy


def begin():
    import traceback
    import warnings
    from pathlib import Path
    a = json.loads(sys.argv[sys.argv.index("--") + 1])
    facts = a["facts"]

    def failed(kind, e, tb):
        at = [[f.filename, f.lineno, f.line] for f in traceback.extract_tb(tb)]
        if isinstance(e, SyntaxError) and e.filename:
            at.append([e.filename, e.lineno, (e.text or "").strip()])
        problem = "".join(traceback.format_exception_only(kind, e)).strip()
        Path(a["failed"]).write_text(json.dumps({"problem": problem, "at": at}), encoding="utf-8")
        traceback.print_exception(kind, e, tb)
        print("c2v:script ends", flush=True)
    sys.excepthook = failed
    sys.dont_write_bytecode = True
    warnings.simplefilter("ignore", DeprecationWarning)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sys.path[:0] = a["paths"]
    sc = bpy.context.scene
    if facts.get("fps"):
        sc.render.fps = max(round(facts["fps"]), 1)
        sc.render.fps_base = sc.render.fps / facts["fps"]
    if facts.get("frames"):
        sc.frame_start, sc.frame_end = 0, facts["frames"] - 1
    sc.frame_set(0)
    bpy.app.driver_namespace["c2v"] = facts
    print("c2v:script begins", flush=True)


begin()
