import sys
from pathlib import Path

import bpy

render = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, render)
from worker_host import serve

CACHE_MB = 1024


@bpy.app.handlers.persistent
def small_cache(*_):
    bpy.context.preferences.system.memory_cache_limit = CACHE_MB


bpy.app.handlers.load_factory_preferences_post.append(small_cache)
small_cache()
log, parent = sys.argv[sys.argv.index("--") + 1:]
serve(render, log, int(parent))
