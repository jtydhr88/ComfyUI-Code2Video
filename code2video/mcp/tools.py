from __future__ import annotations

import asyncio
from typing import Any, Callable

from ..kinds.core_3d import ENGINES
from ..render.backend import PER_SCENE
from ..render.master import MASTERS
from . import canvas, editing, films, guide, jobs, looking, media, modelling, nodes, rendering, scope, server, telling
from .args import checked

S: dict[str, Any] = {"type": "string"}
N: dict[str, Any] = {"type": "number"}
OBJECT: dict[str, Any] = {"type": "object", "additionalProperties": True}


def _s(text: str, base: dict = S, **more) -> dict:
    return {**base, "description": text, **more}


def _list(item: dict, text: str) -> dict:
    return {"type": "array", "items": item, "description": text}


FILM = _s("The film's name.")
SECTION = _s("One section of a film of sections (a part with its own render; the part's path is its name), or one scene of the top-level Sequence: its number or name.")
OFFSET = _s("Where the next page starts: next_offset of the previous answer.", {"type": "integer"}, minimum=0)
WAIT = _s(f"Seconds to wait for the result, default {jobs.WAIT}. After that the answer is state running; the same call again joins "
          "the work.", N, minimum=0, maximum=jobs.WAIT)
TEXTS = {"type": "array", "items": S}
YES = {"type": "boolean"}
PART = _s("One part of the film (_meta.part of its nodes, the parts inside it included), \"\" for the outer canvas. The section the part is in is "
          "drawn and times count from the start of that section; a part outside the sections is seen in the whole film. Give part or section.")
EDITS = {
    "part": _s("For get and edit: one part of the film with the parts inside it, or \"\" for the outer canvas. get answers with its nodes and "
               "part.rev, the version of this part. edit then takes that number as rev, whatever changed in other parts: it changes the nodes of this part, "
               "puts new nodes there, and may link to any node of the film."),
    "set": _s("For edit: {\"<id>.<input>\": value}, e.g. {\"title.text\": \"Hello\", \"comp.layers.layer2\": [\"glow\", 0]}; null "
              "takes the input away.", OBJECT),
    "add": _s("For edit: new or replaced nodes {\"<id>\": node}.", OBJECT),
    "remove": _list(S, "For edit: node ids."),
    "parts": _s("For edit: {\"<id>\": \"<part>\"} puts nodes into another part of the film, a subgraph on the canvas; a new name "
                "makes the part, \"Section 2/Chart\" is a part inside a part, \"\" the outer canvas. A node written with "
                "_meta.part is in that part; one without goes where the nodes that use it are.", OBJECT),
    "titles": _s("For edit: {\"<id>\": \"<name>\"} names nodes, the title on the canvas and the name of a layer; \"\" gives back the name of the "
                 "node type.", OBJECT)}


def _engine(default: str) -> dict:
    return _s("What draws the 3D scenes in this call: pygfx (fast), raycast or blender (light bounces from thing to thing, a second or more "
              "per frame; needs Blender on this machine) for every 3D scene of the film, per_scene for the engine each scene names. The "
              f"scenes in the workflow stay as they are. Default: {default}.", enum=[PER_SCENE, *ENGINES])


def _object(props: dict, required: list[str], text: str = "") -> dict:
    return {"type": "object", "properties": props, "required": required, **({"description": text} if text else {})}


BRIEF = _object({
    "category": _s("Only when the request itself is for a kind of piece that topic human-ranges has measures of: its name there. It adds a "
                   "comparison with human pieces of that kind."),
    "format": _object({"width": N, "height": N, "fps": N, "duration": N}, [], "As asked."),
    "copy": _list(S, "The texts the request dictates, verbatim. With it, any other text on screen is reported."),
    "allow": _list(S, "Other strings the request implies: labels, units."),
    "extra_text": _s("The film may have words and numbers of its own beside copy.", YES),
    "bare_end": _s("The film is meant to end on an empty frame.", YES),
    "media": _list(_object({"file": S, "as_given": _s("The request shows that this file must be seen whole and unchanged.", YES)}, ["file"]),
                   "Supplied files."),
    "timing": _list(_object({"text": S, "from": N, "to": N}, ["text"]), "Seconds a text must be readable, when the user gave them."),
    "sections": _list(_object({"name": S, "copy": TEXTS, "media": TEXTS}, []), "Scenes in order."),
    "chart": _object({"type": S, "title": S, "labels": TEXTS, "values": {"type": "array", "items": N}}, []),
    "code_layers": {"type": "integer"},
    "captions": _object({"words": {"description": "input:words.json, or [{text, start, end}]."}}, ["words"])},
    [], "What the user asked for, as data (topic brief). c2v_check holds the film to it.")


def _hints(reads: bool = False, destroys: bool = False, repeats: bool = True) -> dict:
    return {"readOnlyHint": reads, "destructiveHint": destroys, "idempotentHint": repeats, "openWorldHint": False}


READS, WORKS = _hints(reads=True), _hints()
CHANGES, DELIVERS = _hints(destroys=True, repeats=False), _hints(repeats=False)


def _spec(title: str, zh: str, hints: dict, description: str, props: dict, required: list[str], run: Callable) -> dict:
    schema = {"type": "object", "properties": props, "required": required}

    async def handler(arguments: dict) -> dict:
        try:
            a = checked(schema, arguments)
            server.seen(a.get("film"))
            return await run(a) if asyncio.iscoroutinefunction(run) else await asyncio.to_thread(run, a)
        except (RuntimeError, OSError, SyntaxError) as e:
            raise ValueError(str(e) or type(e).__name__) from e
    return {"title": title, "titles": {"zh": zh}, "annotations": hints, "description": description, "inputSchema": schema, "handler": handler}


async def _work(kind: str, a: dict, do: Callable, *also) -> dict:
    film, page = films.open_film(a["film"]), {}
    ask = {k: v for k, v in a.items() if k not in ("film", "wait")}
    if not jobs.running(film.name, kind, ask):
        film, page = await canvas.current(film.name)
    wf = film.workflow()
    of, read, does = scope.of_work(wf, ask)
    out = await jobs.settle(film.name, kind, film.version(read, *(x(film) for x in also)), ask, a.get("wait"),
                            lambda job: do(film, wf, does, job), of, does)
    return {**looking.of_part(out, wf, a.get("part")), **page}


async def _check(a: dict) -> dict:
    return telling.tell(a["film"], await _work("check", a, looking.checked, films.Film.brief))


async def _frames(a: dict) -> dict:
    return await _work("frames", a, looking.frames)


async def _render(a: dict) -> dict:
    return await _work("render", a, rendering.render)


def _model_props() -> dict:
    return {
        "film": FILM,
        "part": _s("The part of the film this script belongs to, one region or thing: one script, one part. A new name is fine. A thing that many scenes show has a part of its own, \"assets/<kind>/<name>\". \"\": the modules that "
                   "every script of the film can import (measures, builders of things that come back), given in modules; nothing runs then."),
        "name": _s("The model's name within its part: letters, digits, - and _. Left out, it is the part's only model."),
        "app": _s("The 3D application, a name from applications_3d of c2v_guide's server facts; left out when there is one."),
        "script": _s("The whole script, new or written again. It saves nothing itself. Give script, src, replace or back; none of them runs the kept script again, "
                     "or joins its run."),
        "replace": _list(_object({"old": S, "new": S}, ["old", "new"]), "Changes to the kept script and its modules: each old text is there exactly once."),
        "modules": _s("Modules beside the script, which it can import: {\"<name>\": \"<text>\"}, null takes one away.", OBJECT),
        "src": _s("Instead of script: input:<path> of a script file in ComfyUI's input folder."),
        "read": _s("Run nothing: give back the kept script, modules, the runs so far and the last result. With part \"\": the shared modules and "
                   "all models of the film.", YES),
        "back": _s("Take the script and modules of this run (its number) and run them again.", {"type": "integer"}, minimum=1),
        "publish": _s("The name of an asset: keeps the model of its last good run as the next version of that asset, input:code2video/assets/<asset>/<asset>.v<n>.blend with a .glb "
                      "beside it. A version never changes and stays when the film is deleted; scenes, other films and apps name it in src. Give it with film, part and name alone."),
        "remove": _list(S, "Runs nothing: takes away models of this part and the parts inside it, each with its script, runs, file and caches. A model is named by the path below "
                        "part, \"<name>\" or \"<part inside>/<name>\"; with part \"\" any model of the film, \"<part>/<name>\". A script that runs for it is stopped first. One that "
                        "a node of the film or a delivered workflow shows is refused. Published versions stay. Give it with film and part alone."),
        "pin": _s("With part \"\": the film goes on with the versions of the application and the pack that are here today. A run with others than "
                  "the film began with says so.", YES),
        "offset": OFFSET, "wait": WAIT}


def _film_props() -> dict:
    return {
        "op": _s("list: the films here. write: a whole film. edit: change nodes. get: read it back. canvas: read the workflow in front on "
                 "the user's ComfyUI page, with the changes made there by hand, as a film. delete: take away a film made in this session, a "
                 "test or a draft, with its renders and models; delivered videos and workflows stay. A film whose maker's session is over goes too, with "
                 "rev, once no other session has worked on it for an hour (can_be_deleted in op list).", enum=["list", "write", "edit", "get", "canvas", "delete"]),
        "papers": {"anyOf": [OBJECT, TEXTS], "description": (
            "Texts kept with the film for everyone who works on it: a plan, what the parts agree on, a journal, a part's report. For write and edit: "
            "{\"<name>\": \"<text>\"} writes the whole text, {\"<name>\": {\"append\": \"<lines>\"}} adds lines at its end without reading it (a journal), null takes one "
            "away. A name begins with the path of the part it is about, \"<part>/report\": an edit with part writes the papers under that part and the parts inside it, "
            "also before the part has nodes when a paper is already kept under it; the papers of the whole film are written without part or with part \"\". An edit "
            "of papers alone needs no rev and leaves the film's rev as it is. Each write makes a new rev of the paper, and every rev stays. For get, instead of nodes: "
            "[\"<name>\", ...] reads papers in full, {\"<name>\": {\"rev\": 3}} an earlier version, {\"<name>\": {\"last\": 40}} the last 40 lines (next_offset: a text "
            "goes on on the next page, at character from); [] lists the papers with rev and length, with part those of that part. Without papers, get lists them "
            "after the nodes.")},
        "allowance": _s("For edit without part or with part \"\": {\"<part>\": seconds} limits the time that checks, pictures and scripts asked for with that part "
                        "take, the parts inside it included, waiting for other work on this computer too. It counts from when it is first set; a new number "
                        "changes the limit and keeps the count, null ends both. Answers for the part then have left, the seconds that remain; at 0 its next "
                        "call is refused. Only when the user wants a limit.", OBJECT),
        "film": _s("The film's name: letters, digits, - and _. On write it may be left out when title is given; on canvas, to take "
                   "whatever is in front."),
        "title": _s("The film's name for the user, in their language: the tab, the workflow in the list and the video files have it."),
        "workflow": _s("For write: the API-format workflow {\"<id>\": {\"class_type\": \"C2V_...\", \"inputs\": {...}}}. It ends in one "
                       "C2V_Composition; a Render Composition node is added when it has none. A film of several scenes that lasts 20 s or more has "
                       "one of each per scene, joined by ConcatenateVideo (topic workflow, Films of sections). An input that holds JSON text "
                       "(fill, data, params) may be given as an object.", OBJECT),
        "src": _s("For write, instead of workflow: input:<path> of a workflow JSON file in ComfyUI's input folder. The script beside it "
                  "(<file>.py, written by the builder) is kept with the film."),
        "rev": _s("The rev your change was made against. Required by edit (with part: part.rev), by write when the film exists, and by delete of a film another session made.", {"type": "integer"}),
        **EDITS,
        "brief": BRIEF,
        "values": _s("Values of the film's fields (Composition Params) {name: value}, written where each one lives; <node>.<name> "
                     "picks one of several with the same name. null takes back what values set since the last delivery, {\"offer\": null}: the "
                     "field has the value it had before. So a value tried for a look goes back.", OBJECT),
        "poster": _s("Second of the film shown as its thumbnail; by default the first moment every text is on screen, or, when the picture is near empty then, the first one that is filled.", N, minimum=0),
        "nodes": _list(S, "For get and canvas: only these node ids."),
        "section": _s("For get and canvas: only the nodes of this section (number or name)."),
        "offset": OFFSET}


def table() -> dict[str, dict]:
    return {
        "c2v_guide": _spec(
            "Code2Video guide", "代码视频：读指南", READS,
            "How to make a video with Code2Video. Use Code2Video when the user asks for code, Code2Video or c2v, in any language; when the "
            "result needs what a video generation model cannot give (exact text, numbers or layout, charts from data, timing locked to "
            "beats, words or frames, motion graphics and animated titles over existing footage, a film whose values are changed and "
            "rendered again); for a 3D shot built from models and code (a product, a mechanism, a set with several cameras), drawn in real "
            "time or path traced by Blender Cycles; or when the effect asked for is one of its own (c2v_nodes finds them). Without topic: the work loop, the list of topics with when to read each, and facts "
            "about this server (films, files, renderers, applications_3d, side_by_side: how many agents can work here at once, how to send a file). With topic: that text. Call it before the first film.",
            {"topic": _s("A topic from the list, e.g. workflow, motion.")}, [], lambda a: guide.guide(**a)),
        "c2v_nodes": _spec(
            "Code2Video nodes", "代码视频：查节点", READS,
            "The nodes a film is made of. names: exact inputs with types, defaults, ranges and options, outputs and a snippet of each "
            "node (TextLayer or C2V_TextLayer), with examples that use it; also preset tables (effects, transitions, easings, enter_exit...), "
            "one effect's params (glow), all example films with the mechanism each shows (examples), and one example as a whole film "
            "(example:Value Math) in the form c2v_film op write takes. search: one line per "
            "node, effect, transition and example that has most of the words, best first. Neither: every node in one line each.",
            {"names": _list(S, "Node names, preset table names, effect names, examples, or one example:<name>."),
             "search": _s("Words or a phrase, e.g. path, reveal through a matte."), "offset": OFFSET}, [],
            lambda a: nodes.nodes(**a)),
        "c2v_media": _spec(
            "Code2Video media", "代码视频：查素材", READS,
            "Files a film can use, newest first: the reference to write into src, the kind, pixel size, duration, frame rate, frame count, whether "
            "it has sound. Without folder: ComfyUI's input folder. One file named in folder is measured: of a sound, or a video with sound, its loudness, "
            "peak, silent stretches, tempo, how many beats and onsets, then the level of each second, the beats, onsets and the speech heard in it here, "
            "all with their times; a long recording gives those by pages: next_offset is the second where the next one starts.",
            {"folder": _s("A folder or a file: clips, input:clips/talk.mp4, input:song.mp3, output:code2video."),
             "film": _s("List the input folder of this film, input:code2video/<film>."), "offset": OFFSET}, [],
            lambda a: media.listing(**a)),
        "c2v_film": _spec(
            "Code2Video film", "代码视频：写片子", CHANGES,
            "Write, change and read films. A film is a named API-format workflow kept on the server. write and edit answer at once with "
            "the film's rev, size, duration, sections, canvas (nodes on the outer canvas and in each part), fields (the values a person can change) and findings: wrong input names, options "
            "and links, invalid values, missing media, script errors. Fix every error with edit, then call c2v_check. A film that is open "
            "on the user's ComfyUI page is the version there: op canvas reads it, and edit changes it in place; each edit is one undo step for the user. "
            "papers keeps texts with the film, for work that several agents share or another session takes up.",
            _film_props(), ["op"], editing.run),
        "c2v_model": _spec(
            "Build a 3D model with a script", "代码视频：建模", _hints(destroys=True),
            "Runs your script in a 3D application on this machine (c2v_guide's server facts: applications_3d, with its script language) and keeps what it built "
            "with the film: geometry, materials, textures, instances, baked animation. The answer has src, for the src of a C2V_3DModel node, and what is in "
            "the file: objects with box, triangles and instances, what the film will not use. An error comes with its line and the last output. Look at "
            "it through the film's camera with c2v_frames, then change the script with replace: the node reads the new file, src stays the same. Every run is kept (back); remove takes a model away. publish makes a version for other scenes to use. "
            "Another script for the same part stops the one that runs; two run at once. A long bake goes on in the background: state running, call again.",
            _model_props(), ["film", "part"], modelling.run),
        "c2v_check": _spec(
            "Check a Code2Video film", "代码视频：检查", WORKS,
            "Draws the film and looks for what a viewer would see as wrong: text cut off, overlapping, too small, too low in contrast "
            "or too short to read, empty frames, collisions, labels out of step, 3D objects floating or intersecting, 3D settings without "
            "effect, and every difference from the film's brief. looked_at.three_d: the shots, lamps and blur of each 3D scene. "
            "Each finding has level, time, place, problem and fix; alike ones on many layers are one, with the others under also. A finding you were given before and that still holds is named "
            "under still_there. Takes seconds to minutes. The answer is for you: a note about it to the user, also a short one before the next call, is in the user's language.",
            {"film": FILM, "section": SECTION,
             "part": {**PART, "description": PART["description"] + " Told are the findings on the nodes of the part, on the 3D scenes it stands in and "
                      "on the picture as a whole."},
             "range": _list(N, "[start, end]: only these seconds (of the section when section names one of a film)."),
             "step": _s("Seconds between the frames looked at, default 0.25.", N, minimum=0.02),
             "scene": _s("Ask about the 3D scene instead: check, objects, facts NAME, support NAME, gap A B, inside A B, intersections, "
                         "camera, view NAME@face, light or light NAME, seen (topic 3d). light: the share of pixels at white and near black, and how bright each "
                         "object's lit and shaded sides are. seen: what the camera sees of each part of the film, counted in Blender's picture with every "
                         "instance: the share of the picture it covers, how many of its pieces show, the share that moves, and the share where nothing "
                         "is; with part, the numbers of that part. Both every second or every step. range [t] asks about one moment."),
             "wait": WAIT}, ["film"], _check),
        "c2v_frames": _spec(
            "Look at a Code2Video film", "代码视频：看画面", WORKS,
            "Pictures of chosen moments and movements, without a render: a contact sheet with the time on every frame, and page errors. "
            "Without times, moves, strip or n it picks the moments itself.",
            {"film": FILM, "section": SECTION, "part": PART,
             "times": _list(N, "Seconds of the film; of the section when section names one of a film."),
             "moves": _list({"type": "array", "items": N}, "[first second, last second] of each movement: 8 frames from its first to its "
                            "last, so its whole way is seen, a camera move or a change of scene as much as a layer's."),
             "strip": _list(N, "8 frames around each of these seconds (half a second), to see one quick moment."),
             "n": _s("This many moments spread evenly.", {"type": "integer"}, minimum=1),
             "crop": _list(N, "[x0, y0, x1, y1], fractions of the frame from its top left corner: only this region, pixel for pixel as the film has it, "
                           "to look at detail. With times; not with each."),
             "each": _s("Also the frames at full size, for at most 3 moments.", {"type": "boolean"}),
             "engine_3d": _engine("per_scene"), "wait": WAIT}, ["film"], _frames),
        "c2v_render": _spec(
            "Render a Code2Video film", "代码视频：渲染", WORKS,
            "Renders the film to MP4 through ComfyUI's queue, or to a WebM with alpha when its Render Composition has transparent on. The answer has the video, a sheet of 16 frames, its checks (duration, "
            "size, black or flat frames, frozen stretches, flicker_s: [start, end, level] of noise in still parts while a 3D Scene drawn by "
            "blender is on screen, jumps_s: single wrong frames) and, for a film of sections, which were rendered and which were reused: "
            "after a change only the changed sections render. When it says running, there is no video yet: call it again. "
            "What you write while it runs is in the user's language.",
            {"film": FILM, "quality": _s("From lowest to highest: draft, final, high. draft: fast, to look at. final: for delivery. high: above "
                                         "final, no banding in gradients, larger file. "
                                         "Default: as the workflow sets it.", enum=["draft", "final", "high"]),
             "engine_3d": _engine("as the workflow sets it"),
             "master": _s("When the user asks for a master for a festival, grading or sound work: also saves one beside the video, listed in "
                          "master_files. prores: a ProRes 422 HQ .mov, 10 bits, with 24-bit sound (4444 with alpha for a transparent film). png: "
                          "numbered 16-bit pictures and a 24-bit WAV. Both with the captions as .vtt. A film of sections has a master of each "
                          "section. Default: as the workflow sets it.", enum=list(MASTERS)),
             "section": _s("Render only this section (number or name)."), "wait": WAIT}, ["film"], _render),
        "c2v_deliver": _spec(
            "Deliver a Code2Video film", "代码视频：交付", DELIVERS,
            "Hands the rendered film to the user under its title. An app that shows films itself puts it on its node or card. In ComfyUI it is the video as "
            "a new version, <title>_v1.mp4 (.webm for a transparent film), _v2..., and the workflow, laid out, in a tab of the open page and in the "
            "Workflows list; a master goes with it under the same name (master_files). Tell the user where it is as the answer says. Needs a c2v_render of the present version.",
            {"film": FILM,
             "accept": _s("When the render's checks found something the brief asks for (a still hold, a black opening): the brief's "
                          "words that ask for it.")}, ["film"], rendering.deliver),
        "c2v_cancel": _spec(
            "Stop work on a Code2Video film", "代码视频：停止", WORKS,
            "Stops the check, frames, render or model script that is running or waiting for this film. stopped: what ended early, and where it was. "
            "finished: what was complete before the stop reached it, a render with its video: tell the user it finished, not that it was "
            "stopped. When the user asks to stop, call this before anything else.",
            {"film": FILM, "part": _s("Stop only the work asked for this part, or for the section it is, and for the parts inside it. Without part: all work of the film.")},
            ["film"], rendering.cancel)}
