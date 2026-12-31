import json
import runpy
import sys
import types
from pathlib import Path

import bpy

worker, out = sys.argv[sys.argv.index("--") + 1:]
seen, host = [], types.ModuleType("worker_host")
host.serve = lambda *a: seen.append(bpy.context.preferences.system.memory_cache_limit)
sys.modules["worker_host"], sys.argv = host, ["", "--", "log", "0"]
runpy.run_path(worker)
bpy.ops.wm.read_factory_settings()
host.serve()
Path(out).write_text(json.dumps(seen), encoding="utf-8")
