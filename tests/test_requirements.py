from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMFY = {"av", "aiohttp", "numpy", "pillow", "psutil", "scipy", "torch", "comfy-angle", "comfy-kitchen", "pyopengl"}
OPTIONAL = {"whisper", "librosa"}
HOST = {"code2video", "comfy", "comfy_api", "comfy_extras", "comfy_execution", "execution", "folder_paths",
        "nodes", "server"}
INSIDE_BLENDER = {"bpy", "mathutils", "openvdb", "OpenImageIO", "pxr", "worker_host"}
BLENDER_SCRIPTS = {ROOT / "code2video" / x / "blender" for x in ("render", "apps3d")}
PIP = {"PIL": "pillow", "OpenGL": "pyopengl", "skia": "skia-python", "fontTools": "fonttools"}


def package(line: str) -> str:
    return re.match(r"[\w.-]+", line).group().lower()


REQUIREMENTS = [x for x in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if x[:1].isalpha()]


def test_every_import_is_required():
    used = set()
    for f in (ROOT / "code2video").rglob("*.py"):
        found = set()
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8-sig"))):
            if isinstance(n, ast.Import):
                found |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and not n.level:
                found.add(n.module.split(".")[0])
        used |= found - INSIDE_BLENDER if f.parent in BLENDER_SCRIPTS else found
    third = used - set(sys.stdlib_module_names) - HOST - OPTIONAL
    pip = {PIP.get(m, m).lower().replace("_", "-") for m in third}
    assert not sorted(pip - COMFY - {package(x) for x in REQUIREMENTS})


def test_pyproject_lists_the_same_packages():
    listed = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    plain = lambda x: re.sub(r"[\s'\"]", "", x)  # noqa: E731
    assert sorted(plain(x) for x in listed if package(x) not in COMFY) == sorted(plain(x) for x in REQUIREMENTS)
