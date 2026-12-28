from __future__ import annotations

from code2video.agent.client import root_composition
from code2video.catalogue import _comfy_on_path


def register_nodes() -> None:
    _comfy_on_path()
    import nodes

    from code2video.nodes import all_nodes
    nodes.NODE_CLASS_MAPPINGS.update({n.GET_NODE_INFO_V1()["name"]: n for n in all_nodes()})


def composition(wf: dict, node: str | None = None) -> dict:
    register_nodes()
    from code2video.preview.describe import describe
    return describe(wf, node or root_composition(wf))["composition"]
