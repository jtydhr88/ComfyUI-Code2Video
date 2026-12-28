from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import threading
import time
from itertools import islice
from pathlib import Path
from typing import Callable, Iterable

from ..agent.build import _close, catalogue, dumps
from ..agent.client import _links, film_renders, film_sections, part_of, root_composition, section_of, upstream
from . import scope

PAGE = 38000
RENDER = "C2V_RenderComposition"
PREFIX = "filename_prefix"
SLUG = re.compile(r"[A-Za-z0-9_-]{1,64}")
DEVICE = re.compile(r"(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9¹²³]) *(\.|$)", re.I)
NAME_BYTES = 120
_lock = threading.RLock()


def user_folder() -> Path:
    import folder_paths
    return Path(folder_paths.get_public_user_directory("default"))


def root() -> Path:
    return user_folder() / "code2video" / "films"


def produced(film: str) -> Path:
    import folder_paths
    return Path(folder_paths.get_input_directory()) / "code2video" / film / "models"


def deliveries(film: str) -> Path:
    import folder_paths
    return Path(folder_paths.get_output_directory()) / "code2video" / film


def _put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}")
    tmp.write_text(text, encoding="utf-8")
    with _lock:
        os.replace(tmp, path)


class Film:
    def __init__(self, name: str):
        if not SLUG.fullmatch(name):
            raise ValueError(f"film {name!r}: a film's name is 1-64 letters, digits, - and _")
        if DEVICE.match(name):
            raise ValueError(f"film {name!r}: Windows keeps this name for a device, so no folder can have it; name the film {name}-film")
        self.name, self.folder = name, root() / name
        self.meta: dict = self.read("film.json") or {}

    @property
    def exists(self) -> bool:
        return (self.folder / "workflow.json").is_file()

    @property
    def rev(self) -> int:
        return self.meta.get("rev", 0)

    def rev_of(self, part: str | None) -> int:
        return self.rev if part is None else (self.meta.get("parts") or {}).get(part, 0)

    @property
    def title(self) -> str:
        return self.meta.get("title") or self.name

    @property
    def script(self) -> dict | None:
        kept = self.meta.get("script")
        return kept and {"file": str(self.folder / "scripts" / kept["file"]), "wrote_rev": kept["rev"]}

    def read(self, name: str):
        p = self.folder / name
        with _lock:
            text = p.read_text(encoding="utf-8") if p.is_file() else None
        return text and json.loads(text)

    def put(self, name: str, data) -> None:
        _put(self.folder / name, json.dumps(data, ensure_ascii=False, indent=1))

    def workflow(self) -> dict:
        return self.read("workflow.json")

    def brief(self) -> dict | None:
        return self.read("brief.json")

    def of_now(self, name: str) -> dict | None:
        d = self.read(name)
        return d if d and d["version"] == self.version(self.workflow()) else None

    def version(self, *data) -> str:
        return version(*data, *self.models(data[0]))

    def models(self, wf: dict) -> list[tuple[str, int, int]]:
        text = json.dumps(wf, ensure_ascii=False).replace("\\\\", "/")
        used = sorted(set(re.findall(rf"code2video/{self.name}/models/([^\"\[\]\\]+\.\w+)", text)))
        return [(name, (st := p.stat()).st_size, st.st_mtime_ns) for name in used if (p := produced(self.name) / name).is_file()]


def version(*data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def open_film(name: str) -> Film:
    film = Film(name)
    if not film.exists:
        known = names()
        raise ValueError(f"no film {name!r}{_close(name, known)}; " + (
            f"films: {', '.join(known)}" if known else "write one with c2v_film op write"))
    return film


def names() -> list[str]:
    return sorted(p.parent.name for p in root().glob("*/workflow.json"))


def slug(title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:56].strip("-") or "film"
    base += "-film" if DEVICE.match(base) else ""
    taken, k = {name.lower() for name in names()}, 1
    while (name := base if k == 1 else f"{base}-{k}") in taken:
        k += 1
    return name


def parsed(wf, where: str) -> dict:
    if isinstance(wf, dict) and isinstance(wf.get("prompt"), dict):
        wf = wf["prompt"]
    if isinstance(wf, dict) and isinstance(wf.get("nodes"), list):
        raise ValueError(f"{where} is in the editor's format (nodes, links); give the API format "
                         "{\"<id>\": {\"class_type\": ..., \"inputs\": {...}}}")
    if not isinstance(wf, dict) or not wf:
        raise ValueError(f"{where} must be an object {{\"<id>\": {{\"class_type\": ..., \"inputs\": {{...}}}}}}")
    return {str(k): _node(str(k), n) for k, n in wf.items()}


def _input(kind: str | None, v):
    pair = isinstance(v, list) and len(v) == 2 and type(v[1]) is int
    if kind == "STRING" and (isinstance(v, dict) or isinstance(v, list) and not (pair and isinstance(v[0], str))):
        return json.dumps(v, ensure_ascii=False)
    return [str(v[0]), v[1]] if pair and type(v[0]) is int else v


def part_path(where: str, path) -> str:
    if not isinstance(path, str) or path and not all(name and name == name.strip() for name in path.split("/")):
        raise ValueError(f"{where}: a part is a name, or names joined by / for a part inside a part (\"Card 1\", \"Section 2/Chart\"); "
                         f"\"\" is the outer canvas; got {json.dumps(path, ensure_ascii=False)}")
    return path


def _node(nid: str, n) -> dict:
    if ":" in nid:
        raise ValueError(f"node id {nid!r}: an id holds no ':'; name the part a node belongs to in its _meta, "
                         "{\"_meta\": {\"part\": \"Card 1\"}}")
    if not isinstance(n, dict) or not isinstance(n.get("class_type"), str) or not isinstance(n.get("inputs", {}), dict):
        raise ValueError(f"node {nid} must be {{\"class_type\": \"C2V_...\", \"inputs\": {{...}}}}")
    if not isinstance(n.get("_meta") or {}, dict):
        raise ValueError(f"node {nid}: _meta must be an object, {{\"part\": \"Card 1\"}}")
    part_path(f"node {nid} _meta.part", (n.get("_meta") or {}).get("part", ""))
    types = {i["name"]: i["type"] for i in (catalogue().get(n["class_type"]) or {"inputs": []})["inputs"]}
    inputs = {k: _input(types.get(k.partition(".")[0]), v) for k, v in (n.get("inputs") or {}).items()}
    for k, v in inputs.items():
        if isinstance(v, str) and v.startswith("@file:"):
            raise ValueError(f"node {nid} input {k} is {v!r}: write the text of that file into the input")
    return {**n, "inputs": inputs}


def from_input(src: str) -> dict:
    from ..media import MediaResolver, plain_ref
    ref = plain_ref(src)
    if not ref.startswith("input:"):
        raise ValueError(f"src {src!r}: name a workflow JSON file in ComfyUI's input folder, input:<path>")
    try:
        return parsed(json.loads(MediaResolver(allow_files=False).resolve(ref).read_text(encoding="utf-8-sig")), src)
    except json.JSONDecodeError as e:
        raise ValueError(f"{src} is not JSON: {e}") from None


def file_name(title: str, film: str) -> str:
    name = re.sub(r'[\\/:*?"<>|%\x00-\x1f\x7f]+', "-", title).strip(" .-")[:64]
    name = name.encode()[:NAME_BYTES].decode(errors="ignore").strip(" .-") or film
    return "_" + name if DEVICE.match(name) else name


def _prefixes(wf: dict, film: str, title: str) -> dict[str, str]:
    name, sections = f"code2video/{film}/{file_name(title, film)}", {r: t for r, _, t in film_sections(placed(wf))}
    return {k: f"{name} - {file_name(sections[k], k)}" if k in sections else name
            for k, n in wf.items() if n["class_type"] in (RENDER, "SaveVideo")}


def named(wf: dict, film: str, title: str, before: Film | None = None) -> dict:
    ours, out = _prefixes(before.workflow(), film, before.title) if before else {}, dict(wf)
    for k, prefix in _prefixes(wf, film, title).items():
        if k not in ours or wf[k]["inputs"].get(PREFIX) in (None, ours[k]):
            out[k] = {**wf[k], "inputs": {**wf[k]["inputs"], PREFIX: prefix}}
    return out


def with_render(wf: dict, film: str) -> dict:
    if film_renders(wf):
        return wf
    try:
        comp = root_composition(wf)
    except ValueError:
        return wf
    rid = str(max(int(k) for k in wf) + 1) if all(k.isdigit() for k in wf) else "render"
    while rid in wf:
        rid += "_"
    return {**wf, rid: {"class_type": RENDER, "inputs": {"composition": [comp, 0], PREFIX: f"code2video/{film}/{film}"}}}


def in_part(node: dict, path: str) -> dict:
    return {**node, "_meta": {**(node.get("_meta") or {}), "part": path}}


def title_of(node: dict) -> str:
    return (node.get("_meta") or {}).get("title") or ""


def _titled(nid: str, node: dict, title: str | None) -> dict:
    if title is not None and not isinstance(title, str):
        raise ValueError(f"titles {nid}: a title is a text, got {json.dumps(title, ensure_ascii=False)}")
    meta = {k: v for k, v in (node.get("_meta") or {}).items() if k != "title"}
    return {**node, "_meta": {**meta, "title": title} if title else meta}


def _instead(was: dict, node: dict) -> dict:
    kept = {"title": title} if (title := title_of(was)) and was["class_type"] == node["class_type"] else {}
    return {**node, "_meta": {"part": part_of(was), **kept, **(node.get("_meta") or {})}}


def changed(wf: dict, remove: list[str], add: dict, values: dict, parts: dict | None = None, titles: dict | None = None) -> dict:
    wf = copy.deepcopy(wf)
    for nid in remove:
        if nid not in wf:
            raise ValueError(f"remove: no node {nid}{_close(nid, wf)}")
        del wf[nid]
    for nid, n in (parsed(add, "add") if add else {}).items():
        wf[nid] = _instead(wf[nid], n) if nid in wf else n
    for nid, path in (parts or {}).items():
        if nid not in wf:
            raise ValueError(f"parts: no node {nid}{_close(nid, wf)}")
        wf[nid] = in_part(wf[nid], part_path(f"parts {nid}", path))
    for nid, title in (titles or {}).items():
        if nid not in wf:
            raise ValueError(f"titles: no node {nid}{_close(nid, wf)}")
        wf[nid] = _titled(nid, wf[nid], title)
    for key, v in values.items():
        nid = scope.owner(key, wf)
        if nid is None:
            at = key.split(".")[0]
            raise ValueError(f"set {key!r}: no node {at}{_close(at, wf)}; a key is \"<node id>.<input>\"")
        name = key[len(nid) + 1:]
        if v is None:
            wf[nid]["inputs"].pop(name, None)
        else:
            wf[nid] = _node(nid, {**wf[nid], "inputs": {**wf[nid]["inputs"], name: v}})
    return wf


def edited(wf: dict, a: dict) -> dict:
    part, add = a.get("part"), parsed(a["add"], "add") if a.get("add") else {}
    if part is not None:
        part_path("part", part)
        add = {k: n if k in wf or "part" in (n.get("_meta") or {}) else in_part(n, part) for k, n in add.items()}
    out = changed(wf, a.get("remove") or [], add, a.get("set") or {}, a.get("parts"), a.get("titles"))
    if part is not None:
        scope.held(part, wf, out, add)
    return out


def placed(wf: dict) -> dict:
    users: dict[str, list[str]] = {k: [] for k in wf}
    for k, n in wf.items():
        for _, v in _links(n):
            if v[0] in users:
                users[v[0]].append(k)
    at = {k: n["_meta"]["part"] for k, n in wf.items() if "part" in (n.get("_meta") or {})}

    def place(k: str) -> str:
        if k not in at:
            at[k] = ""
            at[k] = "/".join(os.path.commonprefix([place(u).split("/") for u in users[k]]))
        return at[k]
    return {k: in_part(n, place(k)) for k, n in wf.items()}


def packed(wf: dict) -> dict:
    out = {}
    for nid, n in wf.items():
        inputs = n["inputs"]
        for i in (catalogue().get(n["class_type"]) or {"inputs": []})["inputs"]:
            if i["type"] != "autogrow":
                continue
            head = f"{i['name']}.{i['prefix']}"
            own = sorted((k for k in inputs if k.startswith(head) and k[len(head):].isdigit()), key=lambda k: int(k[len(head):]))
            name = {k: f"{head}{j}" for j, k in enumerate(own)}
            if any(k != v for k, v in name.items()):
                inputs = {**{k: v for k, v in inputs.items() if k not in name}, **{name[k]: inputs[k] for k in own}}
        out[nid] = n if inputs is n["inputs"] else {**n, "inputs": inputs}
    return out


def build_script(src: str) -> str | None:
    from ..media import MediaResolver, plain_ref
    made = MediaResolver(allow_files=False).resolve(plain_ref(src))
    script = made.with_name(made.name + ".py")
    return script.read_text(encoding="utf-8") if script.is_file() and script.stat().st_mtime >= made.stat().st_mtime else None


def _keep_script(film: Film, text: str) -> None:
    now = film.script
    if now and Path(now["file"]).read_text(encoding="utf-8") == text:
        name = film.meta["script"]["file"]
    else:
        name = f"{film.name}_rev{film.rev}.py"
        _put(film.folder / "scripts" / name, text)
    film.meta["script"] = {"file": name, "rev": film.rev}


class Moved(ValueError):
    pass


def save(film: Film, wf: dict, rev: int | None, **meta) -> Film:
    with _lock:
        now = Film(film.name)
        if now.exists and rev != now.rev:
            raise Moved(f"film {film.name} ({now.title}) is at rev {now.rev}, " + (
                "not " + str(rev) + ": read what changed with c2v_film op get, then send your change with "
                if rev is not None else "give another film name for a new film, or replace this one with ") +
                f"rev={now.rev}")
        brief, script = meta.pop("brief", None), meta.pop("script", None)
        if now.exists:
            meta.pop("made_by", None)
        wf = placed(packed(wf))
        now.meta |= {k: v for k, v in meta.items() if v is not None} | {"rev": now.rev + 1, "changed": time.time(), "parts": scope.counted(
            now.meta.get("parts") or {}, now.workflow() or {}, wf)}
        _put(now.folder / "workflow.json", dumps(wf))
        if brief is not None:
            now.put("brief.json", brief)
        if script is not None:
            _keep_script(now, script)
        now.put("film.json", now.meta)
        return now


def remember(film: str, **meta) -> None:
    with _lock:
        now = Film(film)
        now.put("film.json", now.meta | meta)


def rendered(film: str, *items: dict) -> None:
    known = Film(film).meta.get("renders") or []
    for item in items:
        if item not in known:
            known.append(item)
    remember(film, renders=known)


def remove(film: Film) -> list[str]:
    import folder_paths
    folder, gone = deliveries(film.name), []
    with _lock:
        if not film.meta.get("delivered"):
            for item in film.meta.get("renders") or []:
                file = Path(folder_paths.get_directory_by_type(item["type"])) / item["subfolder"] / item["filename"]
                if file.parent == folder and file.exists():
                    shutil.rmtree(file) if file.is_dir() else file.unlink()
                    gone.append(file.name)
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
            if (models := produced(film.name)).is_dir():
                shutil.rmtree(models)
                if not any(models.parent.iterdir()):
                    models.parent.rmdir()
        shutil.rmtree(film.folder)
    return gone


def pick(wf: dict, nodes: list[str] | None, section: str | None, part: str | None = None) -> dict:
    if part is not None:
        if section is not None:
            raise ValueError(scope.EITHER)
        wf = {k: n for k, n in wf.items() if scope.inside(part_of(n), part)}
    if section is not None:
        from ..agent.work import target
        render = target(wf, None, section)[2]
        renders = [r for r, _, _ in film_sections(wf)]
        if not renders:
            raise ValueError("this film is one composition: get it without section")
        own = {path for path in {part_of(n) for n in wf.values()} if section_of(wf, renders, path) == render}
        return {k: n for k, n in wf.items() if part_of(n) in own} or upstream(wf, render)
    for nid in nodes or []:
        if nid not in wf:
            raise ValueError(f"no node {nid}{_close(nid, wf)}")
    return {k: wf[k] for k in nodes} if nodes else wf


def page(items: Iterable[tuple[str, object]], offset: int = 0, sized: Callable[[str], int] = len) -> tuple[list[tuple[str, object]], int | None]:
    size, out = 0, []
    for k, item in islice(items, offset, None):
        size += len(k) + sized(json.dumps(item, ensure_ascii=False)) + 6
        if out and size > PAGE:
            return out, offset + len(out)
        out.append((k, item))
    return out, None
