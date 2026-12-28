from __future__ import annotations

from .api_to_workflow import FRONT_END_INPUTS, LINK, MISSING, _default, _input_spec, _is_widget, _opts, _saved, _spec_type, preset_values, same


class _Level:
    def __init__(self, graph: dict, subs: dict, host: dict | None = None, above: _Level | None = None, path: str = ""):
        self.host, self.above, self.path = host, above, path
        self.links = {x["id"]: x for x in (x if isinstance(x, dict) else dict(zip(LINK, x)) for x in graph["links"])}
        self.nodes = {n["id"]: n for n in graph["nodes"] if n.get("mode", 0) not in (2, 4)}
        self.inner = {}
        for k, n in self.nodes.items():
            if sub := subs.get(n["type"]):
                name = n.get("title") or sub["name"]
                self.inner[k] = _Level(sub, subs, n, self, f"{path}/{name}" if path else name)

    def source(self, link: int | None) -> list | None:
        lk = self.links.get(link)
        if lk is None:
            return None
        if lk["origin_id"] == -10:
            return self.above.source(self.host["inputs"][lk["origin_slot"]]["link"])
        if inner := self.inner.get(lk["origin_id"]):
            return inner.source(next((x["id"] for x in inner.links.values() if x["target_id"] == -20
                                      and x["target_slot"] == lk["origin_slot"]), None))
        return [_film_id(self.nodes[lk["origin_id"]]), lk["origin_slot"]] if lk["origin_id"] in self.nodes else None

    def prompt(self, oi: dict) -> dict:
        out = {}
        for k, node in self.nodes.items():
            if k in self.inner:
                out |= self.inner[k].prompt(oi)
                continue
            inputs = {}
            for name, spec, v in _positional(node, oi[node["type"]])[0]:
                v = _default(spec) if v is MISSING else v
                inputs[name] = {"__type__": "CURVE", "__value__": v} if _spec_type(spec) == "CURVE" else v
            inputs |= {i["name"]: v for i in node["inputs"] if (v := self.source(i.get("link")))}
            out[_film_id(node)] = {"class_type": node["type"], "_meta": {"part": self.path}, "inputs": inputs}
        return out


def _film_id(node: dict) -> str:
    return str(node["properties"].get("c2v_id", node["id"]))


def workflow_to_api(wf: dict, oi: dict) -> dict:
    return _Level(wf, {d["id"]: d for d in (wf.get("definitions") or {}).get("subgraphs") or []}).prompt(oi)


def _positional(node: dict, info: dict) -> tuple[list[tuple[str, list, object]], int]:
    order = []
    for section in ("required", "optional"):
        for name in info.get("input_order", {}).get(section, []):
            spec = info["input"][section][name]
            if _is_widget(spec) and _saved(spec):
                order.append((name, spec))
                if spec[0] == "COMFY_DYNAMICCOMBO_V3":
                    order += [(i["name"], None) for i in node["inputs"]
                              if i["name"].startswith(name + ".") and "widget" in i]
    vals = node.get("widgets_values") or []
    out, seen, i = [], {}, 0
    for name, spec in order:
        spec = spec or _input_spec(info, name, seen)
        v = vals[i] if i < len(vals) else MISSING
        seen[name] = v
        out.append((name, spec, v))
        o = _opts(spec)
        i += 1 + bool(_spec_type(spec) == "INT" and (o.get("control_after_generate") or name in ("seed", "noise_seed"))) \
            + bool(o.get("image_upload") or o.get("video_upload") or o.get("audio_upload"))
    return out, i


def _fits(v, spec: list) -> bool:
    t = _spec_type(spec)
    if t == "COMBO":
        o = _opts(spec)
        uploads = o.get("image_upload") or o.get("video_upload") or o.get("audio_upload")
        return bool(uploads) or v in (spec[0] if isinstance(spec[0], list) else o.get("options", []))
    if t in ("INT", "FLOAT"):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "BOOLEAN":
        return isinstance(v, bool)
    return t != "STRING" or isinstance(v, str)


def widget_problems(wf: dict, oi: dict) -> list[str]:
    out = []
    nodes = wf["nodes"] + [n for d in (wf.get("definitions") or {}).get("subgraphs") or [] for n in d["nodes"]]
    for node in nodes:
        if node["type"] not in oi:
            continue
        slots, count = _positional(node, oi[node["type"]])
        saved = len(node.get("widgets_values") or [])
        if saved != count:
            out.append(f"{node['type']} #{node['id']}: {saved} widget values for {count} widget slots")
        out += [f"{node['type']} #{node['id']}.{name}: {v!r} does not fit {_spec_type(spec)}"
                for name, spec, v in slots if v is not MISSING and not _fits(v, spec)]
    return out


def _num(nid: str):
    return (0, int(nid)) if nid.isdigit() else (1, nid)


def compare_prompts(src: dict, out: dict, oi: dict) -> list[str]:
    diffs = []
    if set(src) != set(out):
        diffs.append(f"node ids: missing {sorted(set(src) - set(out))}, extra {sorted(set(out) - set(src))}")
    for k in sorted(set(src) & set(out), key=_num):
        s, o = src[k], out[k]
        if s["class_type"] != o["class_type"]:
            diffs.append(f"{k}: class {s['class_type']} != {o['class_type']}")
            continue
        si = {n: ([str(v[0]), v[1]] if isinstance(v, list) else v) for n, v in s["inputs"].items()}
        filled = preset_values(s["class_type"], si)
        for n in sorted(set(si) | set(o["inputs"])):
            if n not in o["inputs"]:
                diffs.append(f"{k}.{n}: missing (source {si[n]!r})")
            elif n in si:
                if not same(si[n], o["inputs"][n]):
                    diffs.append(f"{k}.{n}: {si[n]!r} != {o['inputs'][n]!r}")
            elif n not in FRONT_END_INPUTS:
                spec = _input_spec(oi[s["class_type"]], n, si)
                if spec is None or not same(filled.get(n, _default(spec)), o["inputs"][n]):
                    diffs.append(f"{k}.{n}: extra {o['inputs'][n]!r}")
    return diffs
