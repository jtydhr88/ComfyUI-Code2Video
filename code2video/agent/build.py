from __future__ import annotations

import contextlib
import difflib
import functools
import json
import re
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Iterable

from ..catalogue import node_entries
from ..fonts import FONT_FILES
from ..media import SCHEMES, plain_ref
from .client import Comfy, inline_files, root_composition

WIDGETS = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
MATCH = "COMFY_MATCHTYPE_V3"
_S = lambda name, **kw: {"name": name, "type": "STRING", "required": True, **kw}  # noqa: E731
CORE = {
    "LoadImage": {"inputs": [_S("image")], "outputs": [{"name": "IMAGE", "type": "IMAGE"},
                                                      {"name": "MASK", "type": "MASK"}]},
    "LoadAudio": {"inputs": [_S("audio")], "outputs": [{"name": "AUDIO", "type": "AUDIO"}]},
    "LoadVideo": {"inputs": [_S("file")], "outputs": [{"name": "VIDEO", "type": "VIDEO"}]},
}


def definitions(url: str | None = None) -> dict[str, dict]:
    nodes = json.loads(Comfy(url).get("/code2video/catalogue?nodes=1"))["nodes"] if url else node_entries()
    return {n["id"]: n for n in nodes} | {k: {"id": k, **v} for k, v in CORE.items()}


def foreign(url: str, class_type: str) -> dict:
    info = json.loads(Comfy(url).get(f"/object_info/{urllib.parse.quote(class_type)}")).get(class_type)
    return {} if info is None else {"outputs": [{"name": n, "type": t if isinstance(t, str) else "COMBO"}
                                                for n, t in zip(info["output_name"], info["output"])]}


@functools.lru_cache(maxsize=1)
def catalogue() -> dict[str, dict]:
    return definitions()


def unknown_inputs(wf: dict, nodes: dict[str, dict] | None = None) -> list[str]:
    return [where + text for where, text in unknown(wf, nodes)]


def unknown(wf: dict, nodes: dict[str, dict] | None = None) -> list[tuple[str, str]]:
    out, nodes = [], nodes or catalogue()
    for nid, n in wf.items():
        spec = nodes.get(n.get("class_type")) if n.get("class_type", "").startswith("C2V_") else None
        if spec is None:
            continue
        by_name = {i["name"]: i for i in spec["inputs"]}
        for k in n.get("inputs") or {}:
            base, _, sub = k.partition(".")
            i = by_name.get(base)
            if i is not None and i["type"] == "autogrow" and not sub:
                out.append((f"node {nid} ({n['class_type']})", f": the links of {k!r} are numbered inputs, {base}.{i['prefix']}0, "
                            f"{base}.{i['prefix']}1, ...; {k!r} itself would be ignored"))
            elif i is None or i["type"] != "autogrow" and sub:
                out.append((f"node {nid} ({n['class_type']})", f" has no input {k!r}{_close(base, by_name)}; it "
                            f"would be ignored"))
            elif sub and not (sub.startswith(i["prefix"]) and sub[len(i["prefix"]):].isdigit()
                              and int(sub[len(i["prefix"]):]) < i["max"]):
                out.append((f"node {nid} ({n['class_type']})", f": {k!r} is not one of {base}.{i['prefix']}0 .. "
                            f"{base}.{i['prefix']}{i['max'] - 1}; it would be ignored"))
    return out


class NotAnOption(ValueError):
    def __init__(self, text: str, fix: str):
        super().__init__(text)
        self.fix = fix


def _font_file_fix(choice: str) -> str:
    ref = plain_ref(choice).replace("\\", "/")
    if ref.partition(":")[0] not in SCHEMES:
        ref = f"input:{ref.rpartition('/')[2] if ref.startswith('/') or ':' in ref else ref}"
    return (f"a font file goes into font_css: take font away and set font_css to '\"{ref}\", sans-serif'; the file has to be in "
            "ComfyUI's input folder (c2v_media puts it there)")


def _close(word: str, options: Iterable[str]) -> str:
    m = difflib.get_close_matches(word, list(options), n=4, cutoff=0.5)
    return f" (did you mean {', '.join(m)}?)" if m else ""


def _short(class_type: str) -> str:
    s = class_type[4:] if class_type.startswith("C2V_") else class_type
    s = re.sub(r"Layer$", "", s) or s
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower().replace("3_d", "3d")


class Ref:
    __slots__ = ("wf", "id", "index")

    def __init__(self, wf: "Workflow", id: str, index: int = 0):
        self.wf, self.id, self.index = wf, id, index

    def __getitem__(self, index: int) -> "Ref":
        outs = self.wf.spec(self.id).get("outputs")
        if index < 0 or outs is not None and index >= max(len(outs), 1):
            raise ValueError(f"node {self.id} ({self.class_type}) has outputs 0" + ("" if outs is None else f"..{len(outs) - 1}") + f", not {index}")
        return Ref(self.wf, self.id, index)

    def out(self, name: str) -> "Ref":
        known = self.wf.spec(self.id).get("outputs")
        if known is None:
            raise ValueError(f"the outputs of node {self.id} ({self.class_type}) have no names here: take one by its number, ref[1], or "
                             "give Workflow the url of the ComfyUI it is for")
        outs = [o["name"] for o in known]
        if name not in outs:
            raise ValueError(f"node {self.id} ({self.class_type}) has no output {name!r}; outputs: {', '.join(outs)}")
        return Ref(self.wf, self.id, outs.index(name))

    @property
    def class_type(self) -> str:
        return self.wf.nodes[self.id]["class_type"]

    @property
    def type(self) -> str | None:
        return self.wf.output_type(self.id, self.index)

    def link(self) -> list:
        return [self.id, self.index]

    def animate(self, property: str, keys, easing: str | None = None, **kw) -> "Ref":
        return self.wf.animate(self, property, keys, easing, **kw)

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        ct = self.wf.resolve(name)

        def call(_id: str | None = None, **inputs):
            spec = self.wf.catalogue[ct]
            slot = next((i["name"] for i in spec["inputs"] if i.get("link") and i["required"]
                         and self.wf.accepts(i, self.type)), None)
            if slot is None:
                raise ValueError(f"{ct} has no input that takes a {self.type} (from node {self.id})")
            return self.wf.add(ct, _id=_id, **{slot: self}, **inputs)
        return call

    def __repr__(self) -> str:
        return f"Ref({self.id!r}, {self.index})"


class Workflow:
    def __init__(self, width: int = 1920, height: int = 1080, fps: float = 30, prefix: str = "",
                 url: str | None = None):
        self.catalogue, self.url = definitions(url), url
        self.width, self.height, self.fps = width, height, fps
        self.nodes: dict[str, dict] = {}
        self.prefix = prefix
        self._count: dict[str, int] = {}
        self._part = ""
        self._foreign: dict[str, dict] = {}

    def resolve(self, name: str) -> str:
        cat = self.catalogue
        ct = name if name in cat else f"C2V_{name}"
        if ct not in cat:
            raise ValueError(f"unknown node {name}{_close(ct, cat) or _close(name, [k[4:] for k in cat])}")
        return ct

    def __getattr__(self, name: str):
        if not name[:1].isupper() and not name[:1].isdigit():
            raise AttributeError(name)
        ct = self.resolve(name)
        return lambda _id=None, **inputs: self.add(ct, _id=_id, **inputs)

    def spec(self, nid: str) -> dict:
        ct = self.nodes[nid]["class_type"]
        if ct not in self.catalogue and self.url and ct not in self._foreign:
            self._foreign[ct] = foreign(self.url, ct)
        return self.catalogue.get(ct) or self._foreign.get(ct) or {}

    def output_type(self, nid: str, index: int) -> str | None:
        n = self.nodes[nid]
        outs = self.spec(nid).get("outputs") or []
        if index >= len(outs):
            return None
        t = outs[index]["type"]
        if t == "*" or t == MATCH and "inputs" not in self.spec(nid):
            return None
        if t == MATCH:
            v = next((v for i in self.spec(nid)["inputs"] if i["type"] == MATCH
                      for v in [n["inputs"].get(i["name"])] if isinstance(v, list)), None)
            return self.output_type(v[0], v[1]) if v else None
        return t

    @staticmethod
    def accepts(spec: dict, t: str | None) -> bool:
        if t is None:
            return True
        want = spec.get("item_type") if spec["type"] == "autogrow" else spec["type"]
        if want == MATCH:
            return t in ("C2V_LAYER", "C2V_OBJECT3D")
        if want == "COMBO":
            return t in ("COMBO", "STRING")
        return want == "*" or t in want.split(",")

    def add(self, class_type: str, _id: str | None = None, _title: str = "", **inputs) -> Ref:
        ct = self.resolve(class_type) if class_type not in CORE else class_type
        spec = self.catalogue[ct]
        nid = str(_id) if _id is not None else self._new_id(ct)
        if nid in self.nodes:
            raise ValueError(f"node id {nid} is taken")
        by_name = {i["name"]: i for i in spec["inputs"]}
        flat: dict[str, Any] = {}
        for k, v in inputs.items():
            if v is None:
                continue
            base, _, sub = k.partition(".")
            if base not in by_name:
                raise ValueError(f"{ct} has no input {k!r}{_close(base, by_name)}; inputs: {', '.join(by_name)}")
            i = by_name[base]
            if i["type"] == "autogrow":
                items = [(k, v)] if sub else [(f"{base}.{i['prefix']}{n}", x) for n, x in enumerate(_listify(v))]
                if len(items) > i["max"]:
                    raise ValueError(f"{ct}.{base}: at most {i['max']} items, got {len(items)}")
                for key, x in items:
                    flat[key] = self._link(ct, key, i, x)
            elif sub:
                raise ValueError(f"{ct}.{base} is not an autogrow input; write {base}=...")
            else:
                flat[k] = self._value(ct, i, v)
        for i in spec["inputs"]:
            if i["required"] and i["type"] in WIDGETS and i["name"] not in flat and "default" in i:
                flat[i["name"]] = i["default"]
        self.nodes[nid] = self._placed({"class_type": ct, "inputs": flat}, _title)
        return Ref(self, nid)

    def node(self, class_type: str, _id: str | None = None, _title: str = "", **inputs) -> Ref:
        if class_type in self.catalogue or f"C2V_{class_type}" in self.catalogue:
            return self.add(class_type, _id, _title, **inputs)
        nid = str(_id) if _id is not None else self._new_id(class_type)
        self.nodes[nid] = self._placed({"class_type": class_type,
                                        "inputs": {k: v.link() if isinstance(v, Ref) else v for k, v in inputs.items()}}, _title)
        return Ref(self, nid)

    def _placed(self, node: dict, title: str) -> dict:
        meta = {k: v for k, v in (("part", self._part), ("title", title)) if v}
        return {**node, "_meta": meta} if meta else node

    def _new_id(self, ct: str) -> str:
        stem = self.prefix + _short(ct)
        while True:
            n = self._count[stem] = self._count.get(stem, 0) + 1
            if f"{stem}{n}" not in self.nodes:
                return f"{stem}{n}"

    @contextlib.contextmanager
    def scope(self, prefix: str):
        old, self.prefix = self.prefix, prefix
        try:
            yield self
        finally:
            self.prefix = old

    @contextlib.contextmanager
    def part(self, name: str):
        old, self._part = self._part, f"{self._part}/{name}" if self._part else name
        try:
            yield self
        finally:
            self._part = old

    def frames(self, seconds: float) -> float:
        return round(round(seconds * self.fps) / self.fps, 6)

    def film(self, renders: list, audio: Ref | None = None, filename_prefix: str = "code2video/film") -> Ref:
        inputs = {f"videos.video{i}": r for i, r in enumerate(renders)}
        if audio is not None:
            inputs["complete_audio"] = audio
        cat = self.node("ConcatenateVideo", **inputs, codec="auto")
        self.node("SaveVideo", video=cat, filename_prefix=filename_prefix, format="mp4", **{"format.codec": "auto"})
        return cat

    def _is_link(self, v) -> bool:
        return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int) and v[0] in self.nodes

    def _link(self, ct: str, key: str, i: dict, v) -> list:
        if self._is_link(v):
            v = Ref(self, v[0], v[1])
        if not isinstance(v, Ref):
            raise ValueError(f"{ct}.{key} takes a link (a node result), got {v!r}")
        if v.wf is not self:
            raise ValueError(f"{ct}.{key}: node {v.id} belongs to another Workflow")
        if not self.accepts(i, v.type):
            want = i.get("item_type") if i["type"] == "autogrow" else i["type"]
            raise ValueError(f"{ct}.{key} expects {want}, got {v.type} from node {v.id} ({v.class_type})")
        return v.link()

    def _value(self, ct: str, i: dict, v):
        name, t = f"{ct}.{i['name']}", i["type"]
        if isinstance(v, Ref) or self._is_link(v) or i.get("link") and "default" not in i:
            return self._link(ct, i["name"], i, v)
        if t == "COMBO":
            opts = i.get("options") or []
            if opts and v not in opts:
                shown = ", ".join(map(str, opts)) if len(opts) <= 40 else ", ".join(map(str, opts[:40])) + ", ..."
                file = i["name"] == "font" and Path(plain_ref(str(v))).suffix.lower() in FONT_FILES and any(
                    x["name"] == "font_css" for x in self.catalogue[ct]["inputs"])
                raise NotAnOption(f"{name}: {v!r} is not an option{_close(str(v), map(str, opts))}; options: {shown}",
                                  _font_file_fix(str(v)) if file else f"set {i['name']} to one of the options")
            return v
        if t == "BOOLEAN":
            if not isinstance(v, bool):
                raise ValueError(f"{name} takes true / false, got {v!r}")
            return v
        if t in ("INT", "FLOAT"):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{name} takes a number, got {v!r}")
            if t == "INT":
                if v != int(v):
                    raise ValueError(f"{name} takes a whole number, got {v!r}")
                v = int(v)
            lo, hi = i.get("min"), i.get("max")
            if lo is not None and v < lo or hi is not None and v > hi:
                raise ValueError(f"{name} = {v!r} is outside {lo:g}..{hi:g}")
            return v
        if t == "STRING":
            if isinstance(v, (dict, list)):
                return json.dumps(v, ensure_ascii=False)
            if not isinstance(v, str):
                raise ValueError(f"{name} takes text, got {v!r}")
            return v
        return v

    def keyframes(self, keys, easing: str | None = None, _id: str | None = None, **kw) -> Ref:
        return self.add("C2V_Keyframes", _id=_id, keys=keys_text(keys), easing=easing, **kw)

    def animate(self, target: Ref, property: str, keys, easing: str | None = None, **kw) -> Ref:
        if isinstance(keys, Ref) and (easing or kw):
            raise ValueError(f"animate {property!r}: easing and times belong to the node that makes the value, {keys.id} ({keys.class_type})")
        return self.add("C2V_Animate", target=target, property=property, value=keys if isinstance(keys, Ref) else self.keyframes(keys, easing, **kw))

    def group(self, layers: list, _id: str | None = None, **kw) -> Ref:
        return self.add("C2V_Group", _id=_id, layers=layers, **kw)

    def scene(self, layers: list, duration: float, _id: str | None = None, **kw) -> Ref:
        return self.add("C2V_Group", _id=_id, layers=layers, duration=duration, **kw)

    def sequence(self, scenes: list, transition: str = "crossfade", transition_duration: float = 0.6,
                 _id: str | None = None, **kw) -> Ref:
        return self.add("C2V_Sequence", _id=_id, scenes=scenes, transition=transition,
                        transition_duration=transition_duration, **kw)

    def composition(self, layers: list, duration: float = 0.0, background: str = "#000000", _id: str | None = None,
                    **kw) -> Ref:
        kw = {"width": self.width, "height": self.height, "fps": float(self.fps), **kw}
        return self.add("C2V_Composition", _id=_id, layers=layers, duration=duration, background=background, **kw)

    def check(self) -> None:
        errs = unknown_inputs(self.nodes, self.catalogue)
        for nid, n in self.nodes.items():
            errs += [f"node {nid} ({n['class_type']}): {x}" for x in self.incomplete(n)]
        if errs:
            raise ValueError("\n".join(errs))

    def incomplete(self, n: dict) -> list[str]:
        out, inputs = [], n.get("inputs") or {}
        for i in (self.catalogue.get(n["class_type"]) or {"inputs": []})["inputs"]:
            if i["required"] and i["type"] == "autogrow":
                first = [f"{i['name']}.{i['prefix']}{j}" for j in range(i.get("min") or 0)]
                if sum(1 for k in inputs if k.startswith(i["name"] + ".")) < len(first):
                    out.append(f"{i['name']} needs at least {i['min']} item(s)")
                elif gone := [k for k in first if k not in inputs]:
                    out.append(f"{', '.join(gone)} is missing: {i['name']} count from {i['prefix']}0")
            elif i["required"] and i["name"] not in inputs:
                out.append(f"required input {i['name']} is missing")
        return out

    def prompt(self, render: bool = True, bases: list[Path] | None = None) -> dict:
        self.check()
        wf = json.loads(json.dumps(self.nodes))
        if render and not any(n["class_type"] == "C2V_RenderComposition" for n in wf.values()):
            rid = "render"
            while rid in wf:
                rid += "_"
            wf[rid] = {"class_type": "C2V_RenderComposition", "inputs": {"composition": [root_composition(wf), 0]}}
        inline_files(wf, bases or [Path.cwd()])
        return wf

    def save(self, path: str | Path = "workflow.json", render: bool = True) -> Path:
        script = Path(sys._getframe(1).f_code.co_filename)
        if str(path).startswith("input:"):
            folder, _, name = str(path)[6:].rpartition("/")
            with tempfile.TemporaryDirectory() as tmp:
                made = self._write(Path(tmp) / name, render, script)
                for file in (made, made.with_name(name + ".py")):
                    if file.is_file():
                        Comfy(self.url).upload(file, subfolder=folder)
            return Path(path)
        return self._write(Path(path), render, script)

    def _write(self, p: Path, render: bool, script: Path) -> Path:
        wf = self.prompt(render, [Path.cwd(), p.resolve().parent])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(dumps(wf), encoding="utf-8")
        kept = p.with_name(p.name + ".py")
        if script.is_file():
            kept.write_text(script.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            kept.unlink(missing_ok=True)
        return p


def _listify(v) -> list:
    if isinstance(v, Ref):
        return [v]
    if isinstance(v, (list, tuple)):
        return list(v)
    raise ValueError(f"autogrow inputs take a list of node results, got {v!r}")


def _val(v) -> str:
    if isinstance(v, str):
        try:
            float(v)
        except ValueError:
            return v
        return json.dumps(v)
    return json.dumps(v)


def keys_text(keys) -> str:
    if isinstance(keys, str):
        return keys
    if isinstance(keys, dict):
        keys = list(keys.items())
    lines = []
    for k in keys:
        if len(k) not in (2, 3):
            raise ValueError(f"keyframe {k!r}: expected (time, value) or (time, value, easing)")
        line = f"{_val(k[0])}: {_val(k[1])}"
        lines.append(f"{line} {k[2]}" if len(k) == 3 and k[2] else line)
    return "\n".join(lines)


def dumps(wf: dict) -> str:
    body = ",\n".join(f"  {json.dumps(str(k))}: {json.dumps(v, ensure_ascii=False)}" for k, v in wf.items())
    return "{\n" + body + "\n}\n"
