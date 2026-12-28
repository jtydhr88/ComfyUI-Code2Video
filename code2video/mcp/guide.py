from __future__ import annotations

import re
import sys
from pathlib import Path

from .. import apps3d
from ..agent.build import _close
from . import films, in_app, server

PACK = Path(__file__).resolve().parents[2]
SKILL = PACK / "skills" / "code2video"
SIDE_BY_SIDE = 6

INSTRUCTIONS = """Code2Video makes code-generated video as ComfyUI workflows: layers, keyframes, effects, masks, scenes, sound, and 3D scenes drawn in real time or path traced by Blender Cycles, with the c2v_ tools. Call c2v_guide first: the work loop and the topics to read.

Loop: c2v_guide -> c2v_nodes for your nodes -> c2v_film (op write) -> c2v_check until no error or warning -> c2v_frames (moves) to look -> c2v_render -> c2v_deliver, then tell the user what its answer says.

- Positions and sizes are fractions of the canvas (x, y = the layer's centre, 0..1, or its left edge with anchor_x 0; text size = share of the height); times are seconds, relative to the parent.
- A film is JSON {"<id>": {"class_type", "inputs"}}; a link is ["<id>", 0]; layers go into "layers.layer0" (bottom), "layers.layer1", ...
- What the user dictates (words, numbers, times, size) is exact; what the request leaves open you decide.
- Music, voice and sound effects only when the user asks for sound.
- Several scenes and 20 s or more: one section per scene in one graph (topic workflow), so a changed word renders one section.
- Change a film with c2v_film op edit (set, add, remove) and the rev you last got. A film open on the user's page is the version there: start with op canvas.
- The user reads every sentence you write, notes between two tool calls too: in the user's language. The English in tool answers is for you.
- "state": "running" is no result yet: make the call named in "next", it joins the work."""


def topics() -> dict[str, Path]:
    return {p.stem: p for p in sorted((SKILL / "references").glob("*.md")) if p.stem != "build" or not server.host()}


def _text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return in_app.told(text) if server.host() else text


def _body(text: str) -> str:
    return re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S).strip()


def _title(path: Path) -> str:
    return path.read_text(encoding="utf-8").split("\n", 1)[0].lstrip("# ")


def _server() -> dict:
    import folder_paths

    from ..render.backend import chrome_available
    from ..render.blender.find import find_blender
    from ..render.native import missing
    try:
        blender = find_blender()
    except FileNotFoundError:
        blender = None
    base, inputs = server.public(), Path(folder_paths.get_input_directory())
    known = {"films": films.names(), "files_in_input": sum(1 for p in inputs.iterdir() if p.is_file()),
             "renderers": ([] if missing() else ["native"]) + (["chrome"] if chrome_available() else []) +
             (["blender"] if blender else []),
             "applications_3d": [{"name": app.name, "version": known["version"], "language": app.language} for app in apps3d.APPS if (known := app.found())],
             "side_by_side": SIDE_BY_SIDE}
    if server.host():
        return known
    return {**known,
            **({"blender": {"version": ".".join(map(str, blender.version)), "path": blender.path}} if blender else {}),
            "send_a_file": f"curl -F \"image=@clip.mp4\" {base}/api/upload/image puts it into ComfyUI's input folder; it is then "
                           "input:clip.mp4. On this computer, copying it into the input folder does the same.",
            "input_folder": str(inputs),
            "large_films_with_a_shell": {
                "how": "write <film>.py, named as the film, with the builder (topic build) and Workflow(..., url=<the url here>), run it "
                       "with this Python and PYTHONPATH, wf.save('input:code2video/<film>/workflow.json') sends the workflow to this "
                       "ComfyUI; hand it over with c2v_film op write, src the same input: path: the film keeps the script",
                "url": base,
                "python": sys.executable, "PYTHONPATH": str(PACK)}}


def guide(topic: str | None = None) -> dict:
    known = topics()
    if topic is None:
        return {"guide": _body(_text(SKILL / "SKILL.md")),
                "topics": {k: _title(p) for k, p in known.items()}, "server": _server()}
    if topic not in known:
        raise ValueError(f"no topic {topic!r}{_close(topic, known)}; topics: {', '.join(known)}. c2v_guide without a topic "
                         "says which ones every film needs")
    return {"topic": topic, "text": _text(known[topic])}
