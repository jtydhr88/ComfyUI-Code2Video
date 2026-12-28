from __future__ import annotations

from .prompt import is_link

CORE = ("nodes", "comfy_extras")


def _size_hint(prompt: dict, nid: str) -> tuple[int, int]:
    seen, todo = set(), [nid]
    while todo:
        cur = todo.pop(0)
        if cur in seen or cur not in prompt:
            continue
        seen.add(cur)
        ins = prompt[cur].get("inputs") or {}
        w, h = ins.get("width"), ins.get("height")
        if isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0:
            return w, h
        todo.extend(v[0] for v in ins.values() if is_link(v))
        if len(seen) > 64:
            break
    return 512, 512


def _checker(w: int, h: int, n: int = 1):
    import torch
    k = max(8, min(w, h) // 8)
    y, x = torch.meshgrid(torch.arange(h), torch.arange(w), indexing="ij")
    cell = ((x // k + y // k) % 2).float()
    img = (0.32 + 0.1 * cell)[None, :, :, None].repeat(n, 1, 1, 3)
    return img


def placeholder(type_name: str, prompt: dict, nid: str):
    if type_name == "IMAGE":
        w, h = _size_hint(prompt, nid)
        return _checker(w, h)
    if type_name == "VIDEO":
        from fractions import Fraction

        from comfy_api.latest import InputImpl, Types
        w, h = _size_hint(prompt, nid)
        k = min(1.0, 512 / max(w, h))
        w, h = max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)
        return InputImpl.VideoFromComponents(Types.VideoComponents(images=_checker(w, h, 16), audio=None,
                                                                   frame_rate=Fraction(8)))
    if type_name == "AUDIO":
        import torch
        return {"waveform": torch.zeros(1, 2, 96000), "sample_rate": 48000}
    if type_name == "STRING":
        return ""
    if type_name in ("INT", "FLOAT"):
        return 0
    if type_name == "BOOLEAN":
        return False
    return None


def _output_types(class_def) -> list[str]:
    t = getattr(class_def, "RETURN_TYPES", None)
    return [x if isinstance(x, str) else "COMBO" for x in (t or [])]


def _from_core(class_def) -> bool:
    return getattr(class_def, "RELATIVE_PYTHON_MODULE", "nodes").split(".")[0] in CORE and \
        not getattr(class_def, "OUTPUT_NODE", False)


class _Missing:
    def __init__(self, nid: str, type_name: str):
        self.nid, self.type = nid, type_name


def _input_type(class_def, name: str) -> str:
    try:
        it = class_def.INPUT_TYPES()
    except Exception:
        return ""
    for group in ("required", "optional"):
        spec = (it.get(group) or {}).get(name)
        if spec and isinstance(spec[0], str):
            return spec[0]
    return ""


def _placeholder_for(miss: _Missing, consumer_type: str, prompt: dict):
    for t in [miss.type, *consumer_type.split(",")]:
        v = placeholder(t.strip(), prompt, miss.nid)
        if v is not None:
            return v
    return None
