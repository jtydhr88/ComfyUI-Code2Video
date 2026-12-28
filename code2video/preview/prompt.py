from __future__ import annotations

from functools import lru_cache

from ..schema.constants import TYPE_COMPOSITION, TYPE_LAYER, TYPE_OBJECT3D

MATCHED = "COMFY_MATCHTYPE_V3"
DRAWN = {TYPE_LAYER, TYPE_OBJECT3D, TYPE_COMPOSITION, MATCHED}


class DescribeError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, told: str = "", **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.told, self.extra = code, message, status, told or message, extra

    def to_json(self) -> dict:
        return {"error": self.code, "message": self.told, **self.extra}


def called(prompt: dict, nid: str) -> str:
    import nodes as comfy_nodes
    kind = prompt[nid]["class_type"]
    shown = comfy_nodes.NODE_DISPLAY_NAME_MAPPINGS.get(kind) or kind.removeprefix("C2V_")
    name = lambda n: (n.get("_meta") or {}).get("title") or shown  # noqa: E731
    own = name(prompt[nid])
    alike = sum(n.get("class_type") == kind and name(n) == own for n in prompt.values()) > 1
    return own + ("" if own == shown else f" ({shown})") + (f" (node {nid})" if alike else "")


def is_link(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)


def is_primitive(node: dict) -> bool:
    return node.get("class_type", "").startswith("Primitive") and "value" in (node.get("inputs") or {})


@lru_cache(maxsize=1)
def _shows() -> dict[str, str]:
    from ..nodes import all_nodes
    out = {}
    for n in all_nodes():
        s = n.GET_SCHEMA()
        if not DRAWN & {o.io_type for o in s.outputs}:
            out.update({s.node_id: i.id for i in s.inputs if TYPE_COMPOSITION in i.get_io_type().split(",")})
    return out


def _target(prompt: dict, node: str | None) -> tuple[str, int]:
    if node is None:
        from ..agent.client import film_renders
        for n in [*(prompt[k] for k in film_renders(prompt)), *prompt.values()]:
            link = (n.get("inputs") or {}).get(_shows().get(n.get("class_type")))
            if is_link(link):
                return link[0], link[1]
        comps = [nid for nid, n in prompt.items() if n.get("class_type") == "C2V_Composition"]
        used = {v[0] for n in prompt.values() for v in (n.get("inputs") or {}).values() if is_link(v)}
        top = [c for c in comps if c not in used] or comps
        if not top:
            raise DescribeError("no_target", "no Composition node in the prompt; name the node to describe")
        return top[0], 0
    node = str(node)
    if node not in prompt:
        raise DescribeError("no_target", f"node {node} is not in the prompt")
    n = prompt[node]
    if n.get("class_type") in _shows():
        link = (n.get("inputs") or {}).get(_shows()[n["class_type"]])
        if not is_link(link):
            raise DescribeError("no_target", f"node {node} ({n['class_type']}) has no composition input link")
        return link[0], link[1]
    return node, 0


def _ancestry(prompt: dict, root: str) -> list[str]:
    order, state = [], {}

    def visit(nid: str, chain: tuple):
        if state.get(nid) == 2:
            return
        if state.get(nid) == 1:
            raise DescribeError("cycle", f"the prompt has a cycle through node {nid}")
        if nid not in prompt:
            raise DescribeError("bad_prompt", f"node {chain[-1] if chain else '?'} links to node {nid}, which is not "
                                "in the prompt")
        n = prompt[nid]
        if not isinstance(n, dict) or not isinstance(n.get("class_type"), str):
            raise DescribeError("bad_prompt", f"node {nid} has no class_type")
        state[nid] = 1
        for v in (n.get("inputs") or {}).values():
            if is_link(v):
                visit(v[0], chain + (nid,))
        state[nid] = 2
        order.append(nid)
    visit(root, ())
    return order


async def _validate(sub: dict, root: str, checked: bool = False) -> dict:
    import execution
    import nodes as comfy_nodes
    validated: dict = {}
    await execution.validate_inputs("c2v-describe", sub, root, validated)
    errs = {nid: {"class_type": sub[nid]["class_type"], "errors": r[1]} for nid, r in validated.items()
            if not r[0] and r[1]}
    own = {k: v for k, v in errs.items() if v["class_type"].startswith("C2V_") and not (
        checked and not getattr(comfy_nodes.NODE_CLASS_MAPPINGS[v["class_type"]], "QUEUE_ONLY", False)
        and all(e.get("type") == "custom_validation_failed" for e in v["errors"]))}
    if own:
        from .waiting import missing_links, refused
        wants = {k: missing_links(v["errors"]) for k, v in own.items()}
        if all(wants.values()):
            told = "; ".join(f"connect {' and '.join(w)} to {called(sub, k)}" for k, w in wants.items())
            raise DescribeError("nothing_yet", f"Nothing to show yet: {told}.", 422, node=next(iter(wants)), node_errors=errs)
        lines = [f"node {k} ({v['class_type']}): " + "; ".join(f"{e.get('message')}: {e.get('details')}"
                                                              for e in v["errors"]) for k, v in own.items()]
        raise DescribeError("invalid_inputs", "inputs that /prompt would reject:\n" + "\n".join(lines), 422,
                            "\n".join(f"{called(sub, k)}: {why}" for k, v in own.items() for why in refused(v["errors"])),
                            node_errors=errs)
    return errs
