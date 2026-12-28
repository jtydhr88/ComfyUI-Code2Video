from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from tests.prompts import register_nodes

register_nodes()
from code2video.preview import evaluate  # noqa: E402
from code2video.preview.describe import describe  # noqa: E402

pytestmark = pytest.mark.neutral


def _film(start: float, last: float) -> dict:
    def text(at):
        return {"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.1, "color": "#ffffff", "start": at}}
    return {"a": text(start), "b": text(2.0), "c": text(last), "a_at": {"class_type": "C2V_Transform", "inputs": {"target": ["a", 0], "x": 0.3}},
            "comp": {"class_type": "C2V_Composition", "inputs": {"width": 64, "height": 36, "fps": 10, "duration": 5, "background": "#000000",
                                                                 "layers.layer0": ["a_at", 0], "layers.layer1": ["b", 0], "layers.layer2": ["c", 0]}}}


@pytest.fixture
def rendered(monkeypatch):
    monkeypatch.setattr(evaluate, "_memo", {})
    monkeypatch.setattr(evaluate, "_memo_bytes", {})
    kept, made = {}, {}
    run = evaluate._execute

    async def execute(class_def, nid, n, *rest):
        out = await run(class_def, nid, n, *rest)
        made[str(n["inputs"].get("start")), n["class_type"]] = out
        return out
    monkeypatch.setattr(evaluate, "_execute", execute)
    monkeypatch.setattr(evaluate, "_cached", lambda sig: next((SimpleNamespace(outputs=out) for key, out in kept.items() if key[1] == "C2V_TextLayer"
                                                               and f"(1, {key[0]})" in repr(sig)), None))

    def render():
        kept.clear()
        kept.update(copy.deepcopy(made))
    return render


def _sources(start: float, last: float) -> list[tuple]:
    return [(x["start"], x["source"]["node"], (x["source"]["start"] or {}).get("input")) for x in describe(_film(start, last), "comp")["layers"]]


@pytest.mark.parametrize("last", [3.0, 2.0], ids=["three layers", "two of them alike"])
def test_a_layer_names_its_own_node_whatever_was_rendered_before(rendered, last):
    def right(start):
        return [(start, "a", "start"), (2.0, "b", "start"), (last, "c", "start")]
    assert _sources(1.5, last) == right(1.5)
    rendered()
    evaluate._memo.clear()
    for start in (1.5, 1.75, 1.5):
        assert _sources(start, last) == right(start)
        rendered()
        assert _sources(start, last) == right(start)