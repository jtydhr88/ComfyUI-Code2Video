from __future__ import annotations

import psutil
import pytest

pytestmark = pytest.mark.native_only


def _grown_mb(srv, pid: int) -> float:
    def render(i):
        h = srv.run({"1": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": f"#0000{i:02x}"}},
                     "2": {"class_type": "C2V_Composition", "inputs": {
                         "width": 1920, "height": 1080, "fps": 10, "duration": 1.0, "background": "#000000",
                         "layers.layer0": ["1", 0]}},
                     "3": {"class_type": "C2V_RenderFrames", "inputs": {
                         "composition": ["2", 0], "times": "0,0.1,0.2,0.3,0.4,0.5,0.6,0.7"}}})
        assert h["status"]["status_str"] == "success"
        return psutil.Process(pid).memory_info().vms / (1 << 20)
    used = [render(i) for i in range(7)]
    return used[-1] - used[1]


def test_test_server_drops_the_pictures_of_earlier_workflows(comfy_session):
    if comfy_session.proc is None:
        pytest.skip("C2V_COMFY_URL names a server this test did not start")
    assert _grown_mb(comfy_session, comfy_session.proc.pid) < 400
