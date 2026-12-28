import json
import os
import struct
import subprocess
from pathlib import Path

import psutil
import pytest

from code2video.render.backend import blender_available
from code2video.render.blender import find
from code2video.render.blender.pool import BLENDER, command
from code2video.render.worker_host import START

needs_blender = pytest.mark.skipif(not blender_available(), reason="no Blender 4.5 or newer on this machine")


@pytest.fixture
def places(tmp_path, monkeypatch):
    versions = {}
    paths = {n: tmp_path / n / "blender.exe" for n in ("env", "path", "default")}

    def install(**found):
        for name, version in found.items():
            p = paths[name]
            p.parent.mkdir()
            p.touch()
            versions[str(p)] = version
        return paths
    monkeypatch.setenv("C2V_BLENDER", str(paths["env"]))
    monkeypatch.setattr(find.shutil, "which", lambda n: str(paths["path"]) if paths["path"].exists() else None)
    monkeypatch.setattr(find, "default_places", lambda: [paths["default"]])
    monkeypatch.setattr(find, "_version", lambda path, changed: versions[path])
    return install


def test_variable_then_path_then_default_folder(places):
    paths = places(default=(5, 3, 1))
    assert find.find_blender() == (str(paths["default"]), (5, 3, 1))
    places(path=(4, 5, 0))
    assert find.find_blender() == (str(paths["path"]), (4, 5, 0))
    places(env=(5, 0, 0))
    assert find.find_blender() == (str(paths["env"]), (5, 0, 0))


def test_too_old_is_passed_over_and_named_when_nothing_else_is_there(places):
    paths = places(env=(4, 4, 3), path=())
    with pytest.raises(FileNotFoundError) as e:
        find.find_blender()
    for text in ("Blender 4.5 or newer is needed", f"{paths['env']} is Blender 4.4.3",
                 f"{paths['path']} does not report a Blender version", "official installer", "C2V_BLENDER", "PATH"):
        assert text in str(e.value)
    assert not blender_available()
    places(default=(4, 5, 18))
    assert find.find_blender().path == str(paths["default"])


def test_nothing_installed(places):
    with pytest.raises(FileNotFoundError, match="Blender not found.*official installer.*C2V_BLENDER.*PATH"):
        find.find_blender()


class Key(dict):
    __enter__ = lambda self: self
    __exit__ = lambda self, *a: None


class Registry:
    HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER, KEY_READ, KEY_WOW64_64KEY = "machine", "user", 1, 256

    def __init__(self, **hives):
        self.hives = hives

    def OpenKey(self, key, name, reserved=0, access=1):
        if isinstance(key, Key):
            return key[name]
        assert access & self.KEY_WOW64_64KEY and name == r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        if key not in self.hives:
            raise FileNotFoundError(name)
        return self.hives[key]

    def QueryInfoKey(self, key):
        return sum(isinstance(v, Key) for v in key.values()), sum(not isinstance(v, Key) for v in key.values()), 0

    def EnumKey(self, key, i):
        return list(key)[i]

    def EnumValue(self, key, i):
        return *list(key.items())[i], 1


@pytest.fixture
def windows(tmp_path, monkeypatch):
    monkeypatch.setattr(find.sys, "platform", "win32")
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path / "C"))
    monkeypatch.delenv("C2V_BLENDER", raising=False)
    monkeypatch.setattr(find.shutil, "which", lambda n: None)

    def install(folder, version, **more):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "blender.exe").touch()
        return Key({"DisplayName": "Blender", "DisplayVersion": version, "InstallLocation": f"{tmp_path / folder}{os.sep}", **more})

    def registry(**hives):
        monkeypatch.setattr(find, "winreg", Registry(**{h: Key(k) for h, k in hives.items()}), raising=False)
    registry()
    return install, registry


def test_default_folder_takes_the_highest_version(tmp_path, windows):
    install, _ = windows
    for version in ("4.5", "10.0", "5.3"):
        install(f"C/Blender Foundation/Blender {version}", version)
    assert [p.parent.name for p in find.candidates()] == ["Blender 10.0", "Blender 5.3", "Blender 4.5"]


def test_the_installer_registered_a_blender_on_another_drive(tmp_path, monkeypatch, windows):
    install, registry = windows
    install("C/Blender Foundation/Blender 4.5", "4.5.3")
    registry(machine={"{a}": install("D/Blender 4.4", "4.4.3"), "{b}": install("D/Render tools", "5.3.1"),
                      "{c}": install("D/Other", "9.0.0", DisplayName="Blender Launcher"), "{d}": Key({"DisplayVersion": "1.0"}),
                      "{e}": Key({"DisplayName": "Blender", "DisplayVersion": "9.0.0", "InstallLocation": str(tmp_path / "gone")}),
                      "{f}": Key({"DisplayName": "Blender", "DisplayVersion": "9.0.0", "InstallLocation": ""})},
             user={"{g}": install("E/Blender 5.1", "5.1.1")})
    assert [str(p.parent.relative_to(tmp_path)).replace(os.sep, "/") for p in find.candidates()] == [
        "D/Render tools", "E/Blender 5.1", "C/Blender Foundation/Blender 4.5", "D/Blender 4.4"]
    monkeypatch.setattr(find, "_version", lambda path, changed: (5, 3, 1) if "Render tools" in path else (4, 4, 3))
    assert find.find_blender() == (str(tmp_path / "D/Render tools/blender.exe"), (5, 3, 1))


def test_an_install_in_the_default_folder_is_named_once(tmp_path, windows):
    install, registry = windows
    registry(machine={"{a}": install("C/Blender Foundation/Blender 5.3", "5.3.1")})
    assert find.candidates() == [tmp_path / "C/Blender Foundation/Blender 5.3/blender.exe"]

@needs_blender
def test_the_kept_worker_reports_version_and_device():
    with BLENDER.lock:
        BLENDER.start()
        info, pid = BLENDER.info, BLENDER.worker.pid
        assert BLENDER.call("info", {}, 30)[0] == info
    try:
        assert Path(psutil.Process(pid).exe()) == Path(find.find_blender().path).resolve()
        assert info["version"].split()[0] == ".".join(map(str, find.find_blender().version))
        assert info["device"] in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL", "CPU")
        assert bool(info["names"]) == (info["device"] != "CPU")
        print(info)
    finally:
        BLENDER.stop()


@needs_blender
def test_stdout_of_blender_carries_only_protocol_bytes_after_the_start_marker(tmp_path):
    requests = [{"op": "hello", "handler": "blender.handler:Handler"}, {"op": "info"}, {"op": "nothing"}, {"op": "close"}]
    sent = b"".join(struct.pack("<I", len(d)) + d for d in (json.dumps(r).encode() for r in requests))
    log = tmp_path / "blender.log"
    p = subprocess.run([*command(), str(log), str(os.getpid())], input=sent, stdout=subprocess.PIPE, timeout=120)
    replies, rest = [], p.stdout.partition(START)[2]
    while rest:
        n = struct.unpack("<I", rest[:4])[0]
        replies.append(json.loads(rest[4:4 + n]))
        rest = rest[4 + n:]
    assert p.returncode == 0 and len(replies) == 3
    assert replies[0]["result"]["pid"] and replies[1]["result"]["version"]
    assert replies[2] == {"error": "ValueError: unknown op nothing"} and "unknown op nothing" in log.read_text("utf-8")
