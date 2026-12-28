import os
import tempfile
import time
from pathlib import Path

import _pytest.pathlib
import psutil
import pytest

from code2video.render import backend, workers
from code2video.render.chrome import PROFILE_PREFIX

workers.IDLE = 1.0
RESOLVE = backend.resolve
_pytest.pathlib._force_symlink = lambda *a: None

API_MODULES = {"test_api_workflows", "test_3d_api", "test_audio_api", "test_bench_api", "test_bench_api_a", "test_bench_api_b13_b14", "test_bench_api_b15_b16",
               "test_bench_api_e", "test_bench_api_g",
               "test_captions_charts_shader_code_api",
               "test_motion_api", "test_annotate_particles_maps_api", "test_shapes_text_api", "test_effects_api"}
NEUTRAL_MODULES = {"test_schema", "test_agent_build"}


def pytest_addoption(parser):
    parser.addoption("--backend", choices=("chrome", "native", "both"), default=None,
                     help="renderer(s) to test (default: both when the native dependencies import)")
    parser.addoption("--comfy-url", help="address of a running ComfyUI for the tests that submit workflows (default: "
                                          "one is started)")


def native_missing() -> list[str]:
    from code2video.render.native import missing
    return missing()


def explicit(config) -> str | None:
    return config.getoption("--backend") or os.environ.get("C2V_TEST_BACKEND")


def selected(config) -> set[str]:
    b = explicit(config)
    if not b:
        b = "chrome" if native_missing() else "both"
    return {"chrome", "native"} if b == "both" else {b}


def pytest_configure(config):
    for m in ("chrome_only: needs the Chrome backend", "native_only: needs the native backend",
              "api: submits workflows to a test ComfyUI",
              "chrome_dup: the chrome run of a test that runs on both backends (not in the default run)",
              "neutral: renders nothing; runs once whatever the backend"):
        config.addinivalue_line("markers", m)


def _dual(item) -> str | None:
    cs = getattr(item, "callspec", None)
    return cs.params.get("c2v_backend") if cs else None


def pytest_collection_modifyitems(config, items):
    sel = selected(config)
    gone = native_missing()
    native_first = not explicit(config) and not gone
    for item in items:
        mod = item.module.__name__.rsplit(".", 1)[-1]
        native_dir = "native" in Path(str(item.fspath)).parts[-2:-1]
        dual = _dual(item)
        if dual == "native":
            item.add_marker(pytest.mark.native_only)
        elif dual == "chrome":
            item.add_marker(pytest.mark.chrome_dup)
        if not native_dir and mod not in NEUTRAL_MODULES and not item.get_closest_marker("native_only") and \
                not item.get_closest_marker("neutral"):
            item.add_marker(pytest.mark.chrome_only)
        if mod in API_MODULES:
            item.add_marker(pytest.mark.api)
        if dual == "chrome" and native_first:
            item.add_marker(pytest.mark.skip(reason="the chrome run of a test that runs on both backends: "
                                                    "--backend chrome or both"))
        if item.get_closest_marker("chrome_only") and "chrome" not in sel:
            item.add_marker(pytest.mark.skip(reason="chrome backend not selected (--backend)"))
        if item.get_closest_marker("native_only"):
            if "native" not in sel:
                item.add_marker(pytest.mark.skip(reason="native backend not selected (--backend)"))
            elif gone:
                item.add_marker(pytest.mark.skip(reason=f"native backend: missing {', '.join(gone)}"))


def pytest_generate_tests(metafunc):
    if getattr(metafunc.module, "BOTH_BACKENDS", False) and not any(
            m.name in ("chrome_only", "neutral") for m in metafunc.definition.iter_markers()):
        metafunc.parametrize("c2v_backend", ["native", "chrome"], indirect=True)
    if "backend_name" in metafunc.fixturenames:
        sel = sorted(selected(metafunc.config))
        if native_missing():
            sel = [b for b in sel if b != "native"]
        metafunc.parametrize("backend_name", sel)


def auto_is(b: str, monkeypatch) -> None:
    monkeypatch.setattr(backend, "resolve", lambda x: (b, False) if x in (None, "auto") else RESOLVE(x))


@pytest.fixture(autouse=True)
def c2v_backend(request, monkeypatch):
    from tests import comfy_server
    b = getattr(request, "param", None)
    if b is None:
        b = "native" if request.node.get_closest_marker("native_only") else \
            "chrome" if request.node.get_closest_marker("chrome_only") else None
    if b:
        auto_is(b, monkeypatch)
        monkeypatch.setattr(comfy_server, "BACKEND", b)
    return b


@pytest.fixture
def page_script(monkeypatch):
    from code2video.render.page import Page
    opened, scripts = Page.open, []

    async def open_(self, *a, **kw):
        await opened(self, *a, **kw)
        for s in scripts:
            await self.evaluate(s)
    monkeypatch.setattr(Page, "open", open_)
    return lambda *code: scripts.__setitem__(slice(None), code)


@pytest.fixture
def no_kitchen(monkeypatch):
    from code2video.render.native import raycast
    from code2video.render.native.raycast import mesh
    from code2video.render.native.three_d.client import POOL3D

    def leave_out():
        monkeypatch.setattr(mesh, "_ck", lambda: None)
        monkeypatch.setattr(POOL3D, "handler", "tests.native.worker_3d_handlers:NoKitchen")
        raycast.api.cache_clear()
        POOL3D.stop()
    yield leave_out
    raycast.api.cache_clear()
    POOL3D.stop()


@pytest.fixture
def frames(backend_name):
    from code2video.render import render_frames

    def run(comp, times, **kw):
        return render_frames(comp, times, backend=backend_name, **kw).images
    return run


def _family() -> dict[int, float]:
    out = {}
    for p in [psutil.Process(), *psutil.Process().children(recursive=True)]:
        try:
            out[p.pid] = p.create_time()
        except psutil.Error:
            pass
    return out


def our_chrome() -> list[int]:
    out = []
    for p in psutil.Process().children(recursive=True):
        try:
            if any(PROFILE_PREFIX in a for a in (p.cmdline() or [])):
                out.append(p.pid)
        except (psutil.Error, TypeError):
            pass
    return out


def is_worker(p: psutil.Process) -> bool:
    cmd = " ".join(p.cmdline()).replace("\\", "/")
    return "c2v_workers" in cmd or "render/blender/worker.py" in cmd


def our_workers() -> list[int]:
    out = []
    for c in psutil.Process().children(recursive=True):
        try:
            if is_worker(c) or any(map(is_worker, c.parents())):
                out.append(c.pid)
        except psutil.Error:
            pass
    return out


def leftover_profiles() -> list[Path]:
    family = {str(pid): born for pid, born in _family().items()}
    out = []
    for p in Path(tempfile.gettempdir()).glob(PROFILE_PREFIX + "*"):
        born = family.get(p.name[len(PROFILE_PREFIX):].split("-")[0])
        try:
            if born is not None and p.stat().st_ctime >= born - 1:
                out.append(p)
        except FileNotFoundError:
            pass
    return out


@pytest.fixture(autouse=True)
def no_leaks(request):
    yield
    if request.module.__name__.endswith("test_schema"):
        return
    deadline = time.monotonic() + 10
    while (our_chrome() or leftover_profiles() or our_workers()) and time.monotonic() < deadline:
        time.sleep(0.25)
    assert our_chrome() == []
    assert leftover_profiles() == []
    assert our_workers() == []


@pytest.fixture(scope="session")
def comfy_session(request, tmp_path_factory):
    from tests.comfy_server import ComfyServer
    srv = ComfyServer(base=tmp_path_factory.mktemp("comfy"), url=request.config.getoption("--comfy-url")).start()
    yield srv
    srv.stop()


@pytest.fixture
def resolver(tmp_path):
    from code2video.media import MediaResolver
    roots = {"input": tmp_path / "input", "output": tmp_path / "output", "temp": tmp_path / "temp"}
    for p in roots.values():
        p.mkdir()
    return MediaResolver(roots, store=tmp_path / "store")
