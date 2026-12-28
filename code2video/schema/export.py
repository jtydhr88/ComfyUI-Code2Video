from __future__ import annotations

import json
import sys

from .constants import BLEND_CSS, BLEND_GLSL, BLEND_MODES, EASINGS, HASH_GLSL, SCHEMA_VERSION
from .presets import RUNTIME_DIR

SCHEMA_PATH = RUNTIME_DIR / "schema.json"


def schema_json() -> dict:
    from . import registry
    reg = registry()
    scripts = sorted({k.script for f in ("layer", "chain", "anim", "object3d") for k in reg.kinds(f)
                      if k.script and k.engine == "runtime"})
    return {"v": SCHEMA_VERSION, "generated": "python -m code2video.schema.export", "scripts": scripts,
            "easings": list(EASINGS), "blend_modes": list(BLEND_MODES), "blend_css": BLEND_CSS,
            "blend_glsl": BLEND_GLSL, "hash_glsl": HASH_GLSL,
            "kinds": reg.to_json()}


def render() -> str:
    return json.dumps(schema_json(), indent=1, ensure_ascii=False) + "\n"


def is_fresh() -> bool:
    return SCHEMA_PATH.exists() and SCHEMA_PATH.read_text(encoding="utf-8").replace("\r\n", "\n") == render()


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        ok = is_fresh()
        print("schema.json is up to date" if ok else "schema.json is stale: run python -m code2video.schema.export")
        return 0 if ok else 1
    SCHEMA_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {SCHEMA_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
