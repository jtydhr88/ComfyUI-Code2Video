import sys
from pathlib import Path

render = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, render)
from worker_host import serve
log, parent = sys.argv[sys.argv.index("--") + 1:]
serve(render, log, int(parent), protocol_fd=2)
