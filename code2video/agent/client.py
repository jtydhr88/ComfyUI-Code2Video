from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Callable

SERVER = "http://127.0.0.1:8188"
COMP_SOURCES = {"C2V_Composition", "C2V_JSONToComposition"}
TOOL = "c2vtool"


def load_workflow(path: str | Path) -> dict:
    wf = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(wf, dict) and "prompt" in wf and isinstance(wf["prompt"], dict):
        wf = wf["prompt"]
    if not isinstance(wf, dict) or not all(isinstance(v, dict) and "class_type" in v for v in wf.values()):
        raise ValueError(f"{path}: not an API-format workflow ({{id: {{class_type, inputs}}}})")
    inline_files(wf, [Path(path).parent], str(path))
    return wf


def inline_files(wf: dict, bases: list[Path], where: str = "workflow") -> list[tuple[str, str, Path]]:
    done = []
    for nid, n in wf.items():
        for k, v in (n.get("inputs") or {}).items():
            if isinstance(v, str) and v.startswith("@file:"):
                name = v[6:].strip()
                f = next((b / name for b in bases if (b / name).is_file()), None)
                if f is None:
                    raise ValueError(f"{where}: node {nid} input {k} refers to {bases[0] / name}, which does not exist")
                n["inputs"][k] = f.read_text(encoding="utf-8")
                done.append((nid, k, f))
    return done


def _links(node: dict):
    for k, v in (node.get("inputs") or {}).items():
        if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int):
            yield k, v


def part_of(node: dict) -> str:
    return (node.get("_meta") or {}).get("part") or ""


def levels(path: str) -> list[str]:
    names = path.split("/") if path else []
    return ["/".join(names[:i]) for i in range(1, len(names) + 1)]


def film_renders(wf: dict) -> list[str]:
    users: dict[str, set[str]] = {}
    for nid, n in wf.items():
        for _, v in _links(n):
            users.setdefault(v[0], set()).add(nid)

    def feeds_another(nid: str) -> bool:
        seen, at = {nid}, list(users.get(nid, ()))
        while at:
            k = at.pop()
            if (ct := wf[k].get("class_type")) == "C2V_RenderComposition" or ct in COMP_SOURCES and k not in users:
                return True
            if k not in seen:
                seen.add(k)
                at += users.get(k, ())
        return False
    return [k for k, n in wf.items() if n.get("class_type") == "C2V_RenderComposition" and not feeds_another(k)]


def _order(key: str) -> tuple:
    digits = key.rpartition(".")[2].lstrip("abcdefghijklmnopqrstuvwxyz_")
    return not key.startswith("videos."), int(digits) if digits.isdigit() else 0


def as_played(wf: dict, renders: list[str]) -> list[str]:
    out, seen = [], set()

    def visit(nid: str) -> None:
        if nid in seen or nid not in wf:
            return
        seen.add(nid)
        if nid in renders:
            out.append(nid)
            return
        for _, v in sorted(_links(wf[nid]), key=lambda x: _order(x[0])):
            visit(v[0])
    joined = {v[0] for n in wf.values() if n["class_type"] == "ConcatenateVideo" for _, v in _links(n)}
    for nid, n in wf.items():
        if n["class_type"] == "ConcatenateVideo" and nid not in joined:
            visit(nid)
    return out + [r for r in renders if r not in out]


def film_sections(wf: dict) -> list[tuple[str, str, str]]:
    out = []
    for nid in as_played(wf, film_renders(wf)):
        link = (wf[nid].get("inputs") or {}).get("composition")
        if isinstance(link, list):
            out.append((nid, str(link[0]), part_of(wf[nid]) or nid))
    return out if any(n["class_type"] == "ConcatenateVideo" for n in wf.values()) else []


def reached(wf: dict, *roots: str) -> dict:
    out, todo = {}, [*roots]
    while todo:
        k = todo.pop()
        if k in wf and k not in out:
            out[k] = wf[k]
            todo += [v[0] for _, v in _links(wf[k])]
    return out


def section_of(wf: dict, renders: list[str], part: str) -> str | None:
    for path in reversed(levels(part)):
        within = [r for r in renders if path in levels(part_of(wf[r]))]
        own = [r for r in within if part_of(wf[r]) == path]
        if len(own) == 1:
            return own[0]
        if within:
            alone = len(within) == 1 and (path == part or any(part in levels(part_of(n)) for n in reached(wf, within[0]).values()))
            return within[0] if alone else None
    return None


def transparent_renders(wf: dict) -> list[str]:
    return [k for k in film_renders(wf) if (wf[k].get("inputs") or {}).get("transparent") is True]


def root_composition(wf: dict, node: str | None = None) -> str:
    if node:
        if node not in wf:
            raise ValueError(f"node {node} is not in the workflow")
        return node
    parts = film_sections(wf)
    if len(parts) > 1:
        raise ValueError(f"this workflow is a film of {len(parts)} sections; name the section's composition with "
                         "--node: " + "; ".join(f"{c} ({t})" for _, c, t in parts))
    for nid in film_renders(wf):
        link = (wf[nid].get("inputs") or {}).get("composition")
        if isinstance(link, list):
            return link[0]
    used = {v[0] for n in wf.values() if n["class_type"] == "C2V_Precomp" for _, v in _links(n)}
    roots = [nid for nid, n in wf.items() if n["class_type"] in COMP_SOURCES and nid not in used]
    if not roots:
        raise ValueError("no C2V_Composition in the workflow")
    if len(roots) > 1:
        consumed = {v[0] for n in wf.values() for _, v in _links(n)}
        tops = [r for r in roots if r not in consumed] or roots
        roots = tops
    return roots[-1]


def upstream(wf: dict, *nodes: str) -> dict:
    out, seen = {}, set()

    def visit(nid: str):
        if nid in seen:
            return
        seen.add(nid)
        for k, v in _links(wf[nid]):
            if v[0] not in wf:
                raise ValueError(f"node {nid} input {k} links to node {v[0]}, which is not in the workflow")
            visit(v[0])
        out[nid] = wf[nid]
    for nid in nodes:
        visit(nid)
    return out


def with_tools(wf: dict, comp: str, tools: dict) -> dict:
    out = upstream(wf, comp)
    for k, v in tools.items():
        out[f"{TOOL}{k}"] = json.loads(json.dumps(v).replace('"@comp"', json.dumps(comp)).replace(
            '"@', f'"{TOOL}'))
    return out


class Stopped(RuntimeError):
    pass


class Comfy:
    def __init__(self, url: str | None = None, tag: str = "", say: Callable[[str], None] = print,
                 beat: Callable[..., None] | None = None):
        self.url, self.tag, self.say, self.beat = (url or SERVER).rstrip("/"), tag, say, beat

    def get(self, path: str, timeout: float = 60) -> bytes:
        try:
            with urllib.request.urlopen(self.url + "/api" + path, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError as e:
            raise RuntimeError(f"no ComfyUI answers at {self.url} ({e.reason})") from None

    def post(self, path: str, data: dict) -> dict:
        req = urllib.request.Request(self.url + "/api" + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                j = json.loads(body)
                raise RuntimeError(_node_errors(j)) from None
            except ValueError:
                raise RuntimeError(f"HTTP {e.code}: {body[:3000]}") from None

    def queued(self) -> dict[str, str]:
        q = self._queue()
        return {i[1]: i[3]["c2v_agent"] for i in q["queue_running"] + q["queue_pending"] if "c2v_agent" in i[3]}

    def _queue(self) -> dict:
        return json.loads(self.get("/queue"))

    def cancel(self, pid: str) -> None:
        self.post("/queue", {"delete": [pid]})
        self.post("/interrupt", {"prompt_id": pid})

    def ended(self, pid: str) -> dict | None:
        return json.loads(self.get(f"/history/{pid}")).get(pid)

    def finished(self, pid: str) -> dict | None:
        while True:
            queue = self._queue()
            done = self.ended(pid)
            if done or not any(i[1] == pid for i in queue["queue_running"] + queue["queue_pending"]):
                return done if done and (done.get("status") or {}).get("status_str") == "success" else None
            time.sleep(0.2)

    def run(self, prompt: dict) -> dict:
        for pid, cmd in self.queued().items() if self.beat is None else ():
            self.say(f"note: waiting for prompt {pid} of an earlier command ({cmd}). If that command was stopped, "
                     f"cancel its prompt: python -m code2video.agent cancel {pid}")
        r = self.post("/prompt", {"prompt": prompt, "client_id": f"c2v-agent-{uuid.uuid4().hex[:8]}",
                                  "extra_data": {"c2v_agent": self.tag}})
        if r.get("node_errors"):
            raise RuntimeError(_node_errors(r))
        pid = r["prompt_id"]
        try:
            while True:
                if self.beat:
                    self.beat(prompt=pid)
                q = self._queue()
                h = json.loads(self.get(f"/history/{pid}"))
                if pid not in h and not any(i[1] == pid for i in q["queue_running"] + q["queue_pending"]):
                    raise RuntimeError(f"prompt {pid} was cancelled")
                if pid in h:
                    st = h[pid].get("status") or {}
                    if st.get("status_str") == "error":
                        raise RuntimeError(_exec_error(st))
                    return h[pid]
                time.sleep(0.5)
        except (KeyboardInterrupt, TimeoutError):
            self.cancel(pid)
            raise
        except Stopped:
            self.cancel(pid)
            if done := self.finished(pid):
                return done
            raise

    def fetch(self, item: dict, dest: Path) -> Path:
        q = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                    "type": item.get("type", "output")})
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.get(f"/view?{q}", timeout=300))
        return dest

    def upload(self, path: Path, name: str | None = None, subfolder: str = "") -> str:
        boundary = uuid.uuid4().hex
        name = name or path.name
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + (
            f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"subfolder\"\r\n\r\n{subfolder}\r\n"
            f"--{boundary}--\r\n").encode()
        req = urllib.request.Request(self.url + "/api/upload/image", body,
                                     {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())["name"]


def _node_errors(r: dict) -> str:
    lines = []
    if r.get("error"):
        e = r["error"]
        lines.append(f"{e.get('message', '')}: {e.get('details', '')}".strip(": "))
    for nid, ne in (r.get("node_errors") or {}).items():
        for e in ne.get("errors", []):
            lines.append(f"node {nid} ({ne.get('class_type')}): {e.get('message')}: {e.get('details', '')}")
    return "prompt rejected:\n" + "\n".join(lines)


def _exec_error(status: dict) -> str:
    for kind, data in status.get("messages") or []:
        if kind == "execution_error":
            return (f"node {data.get('node_id')} ({data.get('node_type')}) failed: "
                    f"{data.get('exception_type')}: {data.get('exception_message', '').strip()}")
        if kind == "execution_interrupted":
            return f"prompt {data.get('prompt_id')} was cancelled"
    return "execution failed"


def ui_items(hist: dict, node: str, key: str) -> list:
    return ((hist.get("outputs") or {}).get(f"{TOOL}{node}") or {}).get(key) or []


def ui_text(hist: dict, node: str) -> str:
    t = ui_items(hist, node, "text")
    return "\n".join(t) if isinstance(t, (list, tuple)) else str(t)


def comfy_dir() -> Path | None:
    pack = Path(__file__).resolve().parents[2]
    return next((p for p in pack.parents if (p / "main.py").exists() and (p / "comfy").is_dir()), None)
