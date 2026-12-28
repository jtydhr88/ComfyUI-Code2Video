from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

OLDEST = (4, 5)
UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
HELP = ("A Blender from the official installer (on macOS: in /Applications) is found automatically; for any other, set the "
        "C2V_BLENDER environment variable to its executable or put blender on PATH")

if sys.platform == "win32":
    import winreg


class Blender(NamedTuple):
    path: str
    version: tuple[int, ...]


def _numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", text)]


def registered() -> dict[Path, list[int]]:
    found = {}
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            apps = winreg.OpenKey(hive, UNINSTALL, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        except FileNotFoundError:
            continue
        with apps:
            for i in range(winreg.QueryInfoKey(apps)[0]):
                with winreg.OpenKey(apps, winreg.EnumKey(apps, i)) as app:
                    values = dict(winreg.EnumValue(app, n)[:2] for n in range(winreg.QueryInfoKey(app)[1]))
                if values.get("DisplayName") == "Blender" and values.get("InstallLocation"):
                    found[Path(values["InstallLocation"], "blender.exe")] = _numbers(values["DisplayVersion"])
    return found


def default_places() -> list[Path]:
    if sys.platform == "win32":
        unpacked = Path(os.environ.get("PROGRAMFILES", "C:/Program Files"), "Blender Foundation").glob("Blender */blender.exe")
        found = {**{p: _numbers(p.parent.name) for p in unpacked}, **registered()}
        return sorted(found, key=found.get, reverse=True)
    if sys.platform == "darwin":
        return [Path("/Applications/Blender.app/Contents/MacOS/Blender")]
    return []


def candidates() -> list[Path]:
    named = [p for p in (os.environ.get("C2V_BLENDER"), shutil.which("blender")) if p]
    return [p for p in (*map(Path, named), *default_places()) if p.is_file()]


@lru_cache(maxsize=None)
def _version(path: str, changed: int) -> tuple[int, ...]:
    try:
        out = subprocess.run([path, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                             timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    m = re.search(r"^Blender (\d+)\.(\d+)\.(\d+)", out, re.M)
    return tuple(map(int, m.groups())) if m else ()


def find_blender() -> Blender:
    passed = []
    for p in candidates():
        v = _version(str(p), p.stat().st_mtime_ns)
        if v >= OLDEST:
            return Blender(str(p), v)
        passed.append(f"{p} is Blender {'.'.join(map(str, v))}" if v else f"{p} does not report a Blender version")
    if passed:
        raise FileNotFoundError(f"Blender 4.5 or newer is needed, and {'; '.join(passed)}. {HELP}")
    raise FileNotFoundError(f"Blender not found: install Blender 4.5 or newer. {HELP}")
