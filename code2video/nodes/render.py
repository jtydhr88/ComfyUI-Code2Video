from __future__ import annotations

import json
import shutil
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import torch
from comfy_api.latest import InputImpl, io, ui

from ..families import font_findings
from ..findings import LAYER, Finding, of_issues
from ..kinds.core_3d import ENGINES
from ..kinds.core_3d_checks import walk_objects
from ..legible import small_text
from ..placed import sight
from ..plain import in_words, nowhere, report, told
from ..media import MediaError
from ..render import render_frames, render_range, render_video, reuse
from ..render.backend import PER_SCENE, drawn_with
from ..render.blender.needed import blender_findings
from ..render.native.three_d.passes import mirrored
from ..render.native.three_d.radiance import FROM_SRGB
from ..render.chrome import find_chrome
from ..render.master import MASTERS, files
from ..render.renderer import frame_count
from ..render.settle import settled
from ..render.shots import folder_of
from ..schema import ValidationError, resolve_composition, validate
from ..schema.build import composition as build_comp
from ..schema.timing import content_duration, spans
from .common import CAT, Composition, Layer, number, on_its_own, parse_json, resolver

ASKED = [io.Hidden.prompt, io.Hidden.unique_id]
ENCODE = {"draft": ("jpeg", 23, "veryfast", False), "final": ("png", 18, "medium", False),
          "high": ("png", 12, "medium", True)}


def places(cls, link: str = "composition"):
    from ..preview.describe import places as of_prompt
    from ..preview.prompt import DescribeError
    from ..preview.routes import on_describe
    prompt = cls.hidden.prompt if cls.hidden else None
    made = ((prompt or {}).get(str(cls.hidden.unique_id)) or {}).get("inputs", {}).get(link) if prompt else None
    if not isinstance(made, list):
        return nowhere
    try:
        return on_describe(of_prompt, prompt, made[0])
    except DescribeError:
        return nowhere


@contextmanager
def in_the_films_words(cls):
    try:
        yield
    except ValidationError as e:
        found = told(of_issues(e.report.errors), places(cls))
        raise ValidationError(e.report, "\n".join(f["text"] for f in found)) from e
    except (ValueError, RuntimeError, FileNotFoundError) as e:
        if not LAYER.search(str(e)):
            raise
        raise RuntimeError(in_words(str(e), places(cls))) from e


def _out_of_sight(cls, composition: dict, values: dict | None) -> list[dict]:
    found = sight(resolve_composition(composition, values)[0])
    out = told(found, places(cls)) if found else []
    for f in out:
        print(f"[Code2Video] {f['text']}")
    return out


def _values(text: str) -> dict | None:
    v = parse_json(text, "param_values", None)
    if v is not None and not isinstance(v, dict):
        raise ValueError("param_values must be a JSON object {name: value}")
    return v


def _values_input():
    return io.String.Input("param_values", default="", optional=True, advanced=True,
                           tooltip="Other values for the form of the composition, for this render only: {\"name\": "
                                   "value}.")


def _engine_input():
    return io.Combo.Input("engine_3d", options=[PER_SCENE, *ENGINES], default=PER_SCENE, optional=True, advanced=True,
                          tooltip="What draws the 3D scenes, for this render only. per_scene: what each 3D Scene has as its "
                                  "engine. pygfx (fast), raycast or blender (light bounces from thing to thing, a second or more "
                                  "per frame): that one for every 3D scene of the film.")


def _progress(total_hint: int):
    from comfy.utils import ProgressBar
    bar = ProgressBar(total_hint)
    return lambda i, n: bar.update_absolute(i, n)


def _tensor(images: list[np.ndarray]) -> torch.Tensor:
    return torch.from_numpy(np.stack([i[..., :3] for i in images]).astype(np.float32) / 255.0)


class RenderComposition(io.ComfyNode):
    QUEUE_ONLY = True

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_RenderComposition", display_name="Render Composition", category=f"{CAT}/Render",
            description="Makes the film: renders every frame of the composition and "
                        "saves it as an MP4 with its sound, or as a WebM with a see-through background, in the output folder.",
            inputs=[Composition.Input("composition", tooltip="The film, from a Composition node."),
                    io.String.Input("filename_prefix", default="code2video/render", optional=True,
                                    tooltip="Folder and name of the file in ComfyUI's output folder."),
                    io.Combo.Input("quality", options=list(ENCODE), default="final", optional=True,
                                   tooltip="From lowest to highest: draft, final, high. draft: about twice as fast, coarser, to look at. "
                                           "final: the finished film, clean and sharp. high: above final, with a trace of fine "
                                           "grain that keeps gradients from showing bands; larger file."),
                    io.Boolean.Input("determinism_check", default=True, advanced=True, optional=True,
                                     tooltip="Draw a few frames twice before the render and stop when they come out "
                                             "different, which happens with Code Layers that use random numbers or "
                                             "the clock."),
                    _values_input(),
                    io.Boolean.Input("transparent", default=False, optional=True, advanced=True,
                                     tooltip="A WebM file with a see-through background, to lay over another video; "
                                             "the background colour of the composition is left out."),
                    _engine_input(),
                    io.Combo.Input("master", options=list(MASTERS), default="none", optional=True, advanced=True,
                                   tooltip="A master for festivals, grading and sound work, saved beside the video under the same name. prores: "
                                           "a ProRes 422 HQ .mov, 10 bits, with 24-bit sound; ProRes 4444 with alpha when transparent is on. "
                                           "png: a folder of numbered 16-bit PNG pictures and a 24-bit WAV. With both, the captions as a .vtt file.")],
            outputs=[io.Video.Output("video")], is_output_node=True, hidden=ASKED)

    @classmethod
    def execute(cls, composition, filename_prefix="code2video/render", quality="final", determinism_check=True,
                param_values="", transparent=False, engine_3d=PER_SCENE, master="none") -> io.NodeOutput:
        with in_the_films_words(cls):
            return cls.film(drawn_with(composition, engine_3d), filename_prefix, quality, determinism_check, param_values, transparent, master)

    @classmethod
    def part(cls) -> str:
        from ..agent.client import part_of
        prompt = cls.hidden.prompt if cls.hidden else None
        node = (prompt or {}).get(str(cls.hidden.unique_id)) or {} if prompt else {}
        link = (node.get("inputs") or {}).get("composition")
        return part_of(node) or part_of((prompt or {}).get(link[0]) or {} if isinstance(link, list) else {})

    @classmethod
    def film(cls, composition, filename_prefix, quality, determinism_check, param_values, transparent, master) -> io.NodeOutput:
        import folder_paths
        c = composition["canvas"]
        out_dir, name, counter, subfolder, _ = folder_paths.get_save_image_path(
            filename_prefix, folder_paths.get_output_directory(), c["width"], c["height"])
        path = Path(out_dir).resolve() / f"{name}_{counter:05}_.{'webm' if transparent else 'mp4'}"
        capture, crf, preset, dither = ENCODE[quality]
        values, media = _values(param_values), resolver()
        report = validate(composition, values=values, media_exists=media.exists)
        if not report.ok:
            raise ValidationError(report)
        unseen = _out_of_sight(cls, composition, values)
        composition = settled(composition, values, resolver())
        key = reuse.key(composition, media, ENCODE[quality], determinism_check, transparent, master)
        done = reuse.find(key)
        here = done and done.parent == path.parent and done.name.startswith(f"{name}_")
        if here:
            path = done
        elif done and master == "none":
            shutil.copyfile(done, path)
        else:
            r = render_video(composition, path, resolver=media, capture=capture, crf=crf, preset=preset,
                             dither=dither, determinism=determinism_check, transparent=transparent, store=reuse.layers(),
                             held=reuse.held(), progress=_progress(frame_count(composition)), master=master,
                             shot=None if quality == "draft" else folder_of(Path(folder_paths.get_output_directory()), filename_prefix, cls.part()))
            for w in r.warnings:
                print(f"[Code2Video] {w}")
            for e in r.page_errors:
                print(f"[Code2Video] page {e.get('type')}: {e.get('text')}")
            if r.chrome != "native":
                media.used.add(Path(find_chrome()))
            if not r.page_errors:
                reuse.keep(key, path, media, files(path, master))
        shown = ui.PreviewVideo([ui.SavedResult(path.name, subfolder, io.FolderType.output)]).as_dict()
        made = [ui.SavedResult(p.name, subfolder, io.FolderType.output) for p in files(path, master)]
        return io.NodeOutput(InputImpl.VideoFromFile(str(path)), ui={
            **shown, "reused": [bool(done) and (here or master == "none")], "told": unseen, **({"master": made} if made else {})})


def auto_times(comp: dict) -> list[float]:
    c = comp["canvas"]
    dur, step = float(c["duration"]), 1.0 / float(c["fps"])
    ts = {0.0, dur / 2, dur - step}
    for s in spans(comp):
        if s.depth == 0 and s.end > s.start:
            ts.add(min(s.start + min(0.5, (s.end - s.start) / 2), s.end - step))
    out = sorted(t for t in ts if 0 <= t < dur)
    while len(out) > 16:
        out = out[::2] + ([out[-1]] if out[-1] not in out[::2] else [])
    return out


class RenderFrames(io.ComfyNode):
    QUEUE_ONLY = True

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_RenderFrames", display_name="Render Frames", category=f"{CAT}/Render",
            description="Renders single moments as pictures, and all of them on one sheet: to look at a film before the full "
                        "render, or for a thumbnail.",
            inputs=[Composition.Input("composition", tooltip="The film, from a Composition node."),
                    io.String.Input("times", default="auto", optional=True,
                                    tooltip="Seconds separated by commas, or 'auto': first frame, each top-level "
                                            "layer shortly after it starts, the middle and the last frame. Each time "
                                            "is drawn at its nearest frame."),
                    _values_input(), _engine_input()],
            outputs=[io.Image.Output("images"), io.Image.Output("contact_sheet"), io.String.Output("errors")],
            is_output_node=True, hidden=ASKED)

    @classmethod
    def execute(cls, composition, times="auto", param_values="", engine_3d=PER_SCENE) -> io.NodeOutput:
        t = times.strip().lower()
        ts = auto_times(composition) if t in ("", "auto") else [float(x) for x in t.replace(";", ",").split(",")
                                                                 if x.strip()]
        unseen = _out_of_sight(cls, composition, _values(param_values))
        with in_the_films_words(cls):
            r = render_frames(drawn_with(composition, engine_3d), ts, values=_values(param_values), resolver=resolver(),
                              store=reuse.layers(), held=reuse.held())
        report = {"times": ts, "frames": r.frames, "page_errors": r.page_errors, "blocked": r.blocked_urls,
                  "warnings": [*(f["text"] for f in unseen), *r.warnings]}
        text = json.dumps(report, ensure_ascii=False, indent=1)
        sheet = _tensor([r.contact_sheet])
        return io.NodeOutput(_tensor(r.images), sheet, text, ui=ui.PreviewImage(sheet, cls=cls))


class RenderLayer(io.ComfyNode):
    QUEUE_ONLY = True

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_RenderLayer", display_name="Render Layer (alpha)", category=f"{CAT}/Render",
            description="Renders a layer or a composition on a see-through canvas, as pictures and a mask, to go on working with "
                        "in other nodes. In the mask see-through is white, as Load Image gives it.",
            inputs=[io.MultiType.Input("source", types=[Layer, Composition], tooltip="The layer or composition to render."),
                    io.Int.Input("width", default=0, min=0, max=8192, step=2,
                                 tooltip="Width in pixels when a layer is connected; 0 = 1920. A composition keeps "
                                         "its own."),
                    io.Int.Input("height", default=0, min=0, max=8192, step=2, tooltip="Height in pixels when a "
                                                                                       "layer is connected; 0 = "
                                                                                       "1080. A composition keeps "
                                                                                       "its own."),
                    number("fps", 0.0, "Pictures a second when a layer is connected; 0 = 30.", "fps", 0.0, optional=False),
                    number("start", 0.0, "First second that is rendered.", "s", 0.0, optional=False),
                    number("end", 0.0, "Last second that is rendered; 0 = to the end.", "s", 0.0, optional=False),
                    _values_input(),
                    io.Combo.Input("alpha", options=["straight", "premultiplied"], default="straight", optional=True,
                                   tooltip="straight: soft edges keep their full colour, as Image Composite Masked "
                                           "and Join Image with Alpha expect; premultiplied: they are darkened by "
                                           "their transparency, as some video programs expect.")],
            outputs=[io.Image.Output("images"), io.Mask.Output("mask")])

    @classmethod
    def execute(cls, source, width, height, fps, start, end, param_values="", alpha="straight") -> io.NodeOutput:
        if source.get("kind") == "composition":
            comp = source
        else:
            on_its_own("Render Layer", source, "Connect a Composition that holds "
                       "this layer and the params instead, or give the values in param_values.", _values(param_values))
            dur = content_duration([source]) or 5.0
            comp = build_comp([source], width=width or 1920, height=height or 1080, fps=fps or 30.0, duration=dur)
        c = comp["canvas"]
        n = frame_count(comp)
        a = min(max(int(round(start * c["fps"])), 0), n - 1)
        b = n if not end else min(max(int(round(end * c["fps"])), a + 1), n)
        r = render_range(comp, list(range(a, b)), values=_values(param_values), resolver=resolver(), transparent=True,
                         store=reuse.layers(), held=reuse.held())
        rgba = np.stack(r.images).astype(np.float32) / 255.0
        rgb = rgba[..., :3] * rgba[..., 3:] if alpha == "premultiplied" else rgba[..., :3]
        return io.NodeOutput(torch.from_numpy(rgb.copy()), torch.from_numpy(1.0 - rgba[..., 3]))


def surroundings_findings(comp: dict) -> list[Finding]:
    r, out = resolver(), []

    def bright(ref) -> bool:
        if not str(ref).endswith(".hdr") or not r.exists(ref):
            return False
        with open(r.resolve(ref), "rb") as f:
            return FROM_SRGB.encode() in f.read(64)
    for s in spans(comp, on_screen=False, mattes=True):
        if s.layer.get("kind") != "scene3d" or mirrored(s.layer):
            continue
        for o, where in walk_objects((s.layer.get("params") or {}).get("objects")):
            p = o.get("params") or {}
            if o.get("kind") == "lights" and any(map(bright, [p.get("env_map"), *(k["src"] for k in p.get("env_maps") or [])])):
                out.append(Finding("warning", s.start, f"layers[{s.path}].params.{where}.params.environment_color_space",
                                   "a picture in environment is read as sRGB and has values above 1", "set environment_color_space to linear for an .hdr or .exr file"))
    return out


def look_findings(comp: dict) -> list[Finding]:
    out = []
    dur = float(comp["canvas"]["duration"])
    first = [s for s in spans(comp) if s.depth == 0 and s.start <= 0 < s.end]
    if not first:
        out.append(Finding("info", 0.0, "first frame", "nothing is on screen in the first frame", ""))
    for s in spans(comp):
        lyr = s.layer
        p = lyr.get("params") or {}
        where = f"layers[{s.path}]"
        if lyr.get("kind") == "code" and not p.get("params"):
            out.append(Finding("info", s.start, where, "Code Layer has no params: its colours, words and amounts can "
                               "only be changed in the script", "Move them into params to keep them editable"))
        ins = [e for e in lyr.get("chain") or [] if e.get("kind") in ("enter", "exit")]
        busy = sum(float((e.get("params") or {}).get("duration", 0.6)) for e in ins)
        if ins and s.end > s.start and (s.end - s.start) / s.rate < busy - 1e-6:
            out.append(Finding("warning", s.start, where, f"is on screen {s.end - s.start:.2f}s, shorter than its enter "
                               f"+ exit ({busy * s.rate:.2f}s)", "longer duration or shorter animations"))
    out += small_text(comp) + font_findings(comp) + surroundings_findings(comp)
    if not comp.get("audio") and not any(s.layer.get("kind") == "video" and (s.layer.get("params") or {}).get("audio")
                                         for s in spans(comp)):
        out.append(Finding("info", None, "audio", f"no audio; the {dur:g}s video is silent", ""))
    return out


def look_lines(findings: list[Finding]) -> list[str]:
    return [f"{f.level}: " + (f"{f.where} " if f.where.startswith("layers[") else "") + f"{f.problem}." +
            (f" {'' if f.level == 'info' else 'Fix: '}{f.fix}." if f.fix else "") for f in findings]


def native_findings(comp: dict) -> list[Finding]:
    from ..render.backend import chrome_available
    from ..render.native import install_help, missing
    from ..render.native.check import lottie_notes, uncovered
    gone = missing()
    if gone:
        why = install_help(gone)
        return [Finding("info", None, "renderer", f"{why}; this composition renders in Chrome", "")] \
            if chrome_available() else [Finding("warning", None, "renderer", f"{why}, and Chrome is not installed: "
                                                "nothing can draw this composition", "")]
    r = resolver()

    def media(ref):
        try:
            return r.resolve(ref)
        except MediaError:
            return None
    try:
        items = uncovered(comp, media)
        notes = [Finding("info", None, "lottie", n, "") for n in lottie_notes(comp, media)]
    except ValueError as e:
        return [Finding("error", None, "lottie", str(e), "export the animation again as Lottie JSON")]
    if not items:
        return [Finding("info", None, "renderer", "the native backend draws every layer of this composition", "")] + notes
    return [Finding("info", None, i["label"], f"{i['what']} ({i['reason']}); it renders in Chrome", "")
            for i in items[:10]] + notes


def native_lines(findings: list[Finding]) -> list[str]:
    return [f"{f.level}: " + (f"native backend: {f.where}: " if f.where.startswith("layers[") else "") + f"{f.problem}."
            for f in findings]


def native_notes(comp: dict) -> list[str]:
    return native_lines(native_findings(comp))


def code_findings(comp: dict) -> list[Finding]:
    from ..render.native.check import uncovered
    from ..render.native.code import compile_error
    codes = [(s, c) for s in spans(comp) if s.layer.get("kind") == "code" and
             isinstance(c := (s.layer.get("params") or {}).get("code"), str)]
    browser = {i["path"] for i in uncovered(comp)} if codes else set()
    return [Finding("error", s.start, f"layers[{s.path}]", f"code: {e}", "correct the script at that line")
            for s, c in codes if s.path not in browser and (e := compile_error(c))]


def composition_findings(comp: dict, values: dict | None, media_exists) -> tuple[list[Finding], str]:
    rep = validate(comp, values=values, media_exists=media_exists)
    if not rep.ok:
        return of_issues(rep.issues), rep.text()
    comp, _ = resolve_composition(comp, values)
    bad, look, native = code_findings(comp) + blender_findings(comp, resolver()), look_findings(comp) + sight(comp), native_findings(comp)
    return of_issues(rep.issues) + bad + look + native, "\n".join([
        rep.text(), *look_lines(bad + look), *native_lines(native)])


class CheckComposition(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="C2V_CheckComposition", display_name="Check Composition", category=f"{CAT}/Render",
            description="Looks a film over before the render: values that do not work, missing files, layers still empty, text too "
                        "small to read, layers outside the picture. Each finding names its node and says what to do.",
            inputs=[Composition.Input("composition", tooltip="The film, from a Composition node."), _values_input()],
            outputs=[io.String.Output("report"), io.Boolean.Output("ok")], is_output_node=True, hidden=ASKED)

    @classmethod
    def execute(cls, composition, param_values="") -> io.NodeOutput:
        found, _ = composition_findings(composition, _values(param_values), resolver().exists)
        text = report(told(found, places(cls)))
        return io.NodeOutput(text, not any(f.level == "error" for f in found),
                             ui={**ui.PreviewText(text).as_dict(), "findings": [f.to_json() for f in found]})


NODES = [RenderComposition, RenderFrames, RenderLayer, CheckComposition]
__all__ = ["NODES", "ValidationError"]
