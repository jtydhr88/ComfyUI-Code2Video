"""Agent work-loop tools: python -m code2video.agent <command> --help

  check    structure check (Check Composition) + rendered look checks + brief.json fidelity of an API workflow
  frames   contact sheet of chosen moments (Render Frames) and the page errors
  render   the MP4 (Render Composition), a 16-frame sheet of it and its mechanical checks
  cancel   stop a prompt that an earlier, stopped command left running or waiting in ComfyUI
  scene    facts about the 3D scenes from their real geometry: object transforms and bounds, what each object rests
           on, gaps, intersections, the camera's clearance, where a marked face is on screen; `scene check` warns
           about floating, sunk, overhanging and intersecting objects and the camera inside or cutting into one
  sheet    contact sheet of any MP4 at even or chosen times
  inspect  mechanical checks of any MP4 (duration, size, black / flat frames, frozen stretches)
  review   contact sheets + the brief to a fresh reviewer model: the errors any viewer sees, and the measures outside
           what human pieces of the brief's category do
  deliver  copy the render to a new version, final_v1.mp4, final_v2.mp4...; a render the review did not see gets the
           mechanical checks first

check, frames, scene and render send the workflow to a running ComfyUI: http://127.0.0.1:8188, or the one --url names.
check and scene read the film's media from the folders of the ComfyUI this pack is installed in (another one: --base,
and --input-dir when it was started with --input-directory).
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
from pathlib import Path

from . import client, work
from .client import Comfy, load_workflow
from .work import Place
from .workflow import sections as film_parts


def _seconds(text: str | None) -> list[float]:
    return [float(x) for x in (text or "").replace(";", ",").split(",") if x.strip()]


def _times(a) -> list[float]:
    from .video import strip_times
    ts = [] if (a.times or "").strip().lower() == "auto" else _seconds(a.times)
    for c in a.strip or []:
        ts += strip_times(float(c))
    if a.every:
        if not a.duration:
            raise SystemExit("--every needs --duration (seconds of the composition)")
        k = 0
        while k * a.every < a.duration:
            ts.append(round(k * a.every, 3))
            k += 1
    return ts


def _out_dir(wf_path: Path) -> Path:
    d = wf_path.parent / "c2v-out"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _place(a) -> Place:
    from ..media import MediaResolver
    if "base" not in a:
        return Place(url=a.url, tag=" ".join(sys.argv[1:]))
    base = Path(a.base) if a.base else None if a.url else client.comfy_dir()
    res = None
    if base:
        temp = base / "temp" / "temp" if (base / "temp" / "temp").is_dir() else base / "temp"
        res = MediaResolver({"input": Path(a.input_dir or base / "input"), "output": base / "output", "temp": temp},
                            allow_files=False)
    return Place(res, a.url, tag=" ".join(sys.argv[1:]))


def cmd_check(a) -> int:
    from . import brief as briefs
    from . import sections
    wf_path = Path(a.workflow)
    wf = load_workflow(wf_path)
    bpath = _brief_path(wf_path)
    place = _place(a)
    done = work.check(wf, place, node=a.node, section=a.section, span=sections.parse_range(a.range),
                      brief=briefs.load(bpath) if bpath else None, step=a.step, rendered=not a.no_look)
    print(done.report)
    if done.composition is None:
        return 1
    out = _out_dir(wf_path)
    work.save_check(done, out)
    if done.look is None:
        if done.ok and not a.no_look:
            print("look checks skipped: they read the media from the ComfyUI's folders; name its base directory with --base")
        return 0 if done.ok else 1
    if sections.table(done.composition):
        print(sections.table(done.composition))
    print((f"range {done.span[0]:.2f}-{done.span[1]:.2f} s: " if done.span else "") + done.look.text())
    if done.brief is not None:
        print(briefs.text(done.brief))
    elif done.span is not None:
        print("brief check skipped: it needs the whole piece (run check without --range / --section)")
    else:
        print("brief check skipped: no brief.json (write it in the plan step; see the skill's Brief section)")
    print(f"(look check took {done.seconds:.0f} s; composition JSON in {out / 'composition.json'})")
    return 0


def _brief_path(wf_path: Path) -> Path | None:
    return next((p for p in (wf_path.parent / "brief.json", Path("brief.json")) if p.is_file()), None)


def cmd_scene(a) -> int:
    from . import scene
    from .sections import parse_range
    place = _place(a)
    d = json.loads(Path(a.workflow).read_text(encoding="utf-8"))
    plain = isinstance(d.get("canvas"), dict) and "layers" in d
    comps = [(d, 0.0, "")] if plain else scene.film_compositions(load_workflow(a.workflow), place, a.node)
    out = scene.query(comps, a.query, a.names, resolver=place.resolver, at=_seconds(a.at),
                      span=parse_range(a.range), section=a.section, step=a.step, layer=a.layer, tolerance=a.tolerance)
    if a.query != "check":
        for r in out:
            print(json.dumps(r, ensure_ascii=False))
        return 0
    for r in out:
        st = r["stats"]
        print(f"3d check{' ' + r['section'] if r['section'] else ''}: {st['samples']} times, {st['placement_checks']} "
              f"placement checks, {len(r['findings'])} findings ({st['seconds']} s)")
        for x in r["findings"]:
            print(x.line())
    return 1 if any(r["findings"] for r in out) else 0


def cmd_frames(a) -> int:
    wf_path = Path(a.workflow)
    wf, times = load_workflow(wf_path), _times(a)
    out = _out_dir(wf_path)
    r = work.frames(wf, _place(a), Path(a.out) if a.out else out / "frames.png", node=a.node, times=times,
                    each=out if a.each else None)
    if r.sheet:
        print(f"contact sheet: {r.sheet}")
    for f in r.frames:
        print(f"frame: {f}")
    print(json.dumps({"times": r.times, "page_errors": r.page_errors, "warnings": r.warnings}, ensure_ascii=False))
    return 1 if r.page_errors else 0


def cmd_render(a) -> int:
    wf_path = Path(a.workflow)
    wf = load_workflow(wf_path)
    place, dest = _place(a), Path(a.out) if a.out else _out_dir(wf_path) / "render.mp4"
    if client.film_sections(wf) and not a.node:
        r = work.render(wf, place, dest=dest, quality=a.quality)
        print(f"video: {r.video} (film of {len(r.sections)} sections; rendered {len(r.drawn)}: "
              f"{', '.join(r.drawn) or 'none'}; the others unchanged, kept from an earlier render; {r.seconds:.0f} s)")
    else:
        r = work.render_composition(wf, place, dest=dest, node=a.node, quality=a.quality or "draft")
        print(f"video: {r.video} (render took {r.seconds:.0f} s)")
    print(f"sheet: {r.sheet}")
    print(json.dumps(r.inspected, ensure_ascii=False))
    return 0


def cmd_sheet(a) -> int:
    from .video import contact_sheet, strip_times
    ts = None
    if a.times:
        ts = [float(x) for x in a.times.split(",") if x.strip()]
    if a.strip:
        ts = (ts or []) + [t for c in a.strip for t in strip_times(float(c))]
    p = contact_sheet(a.video, a.out, n=a.n, times=sorted(ts) if ts else None, cols=a.cols)
    print(p)
    return 0


def cmd_inspect(a) -> int:
    from .video import inspect
    rep = inspect(a.video)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 1 if rep["problems"] else 0


def cmd_review(a) -> int:
    from . import longform, review, sections
    src = Path(a.video)
    film = load_workflow(src) if src.suffix.lower() == ".json" else None
    if film:
        mp4 = src.parent / "c2v-out" / "render.mp4"
        if not mp4.exists() or mp4.stat().st_mtime < src.stat().st_mtime:
            raise ValueError(f"render {src} first (review looks at {mp4}, which is missing or older than the workflow)")
        src = mp4
    base = src.parent if src.parent.name == "c2v-out" else src.parent / "c2v-out"
    bpath, look_json, comp_j = _brief_path(base.parent / "workflow.json"), base / "look.json", base / "composition.json"
    brief = json.loads(bpath.read_text(encoding="utf-8")) if bpath else None
    comp = json.loads(comp_j.read_text(encoding="utf-8")) if comp_j.exists() else None
    secs = film_parts(film) if film else []
    if secs:
        t = secs[-1]["end"]
        if a.section and not (a.section.isdigit() and 1 <= int(a.section) <= len(secs)):
            raise ValueError(f"--section of a film takes a section number 1-{len(secs)}")
        span = (secs[int(a.section) - 1]["start"], secs[int(a.section) - 1]["end"]) if a.section else \
            sections.resolve({"canvas": {"duration": t}, "layers": []}, None, sections.parse_range(a.range))
    else:
        if a.section and comp is None:
            raise ValueError(f"--section reads the sections from {comp_j}: run check first (or use --range)")
        span = sections.resolve(comp or {"canvas": {"duration": 1e9}}, a.section, sections.parse_range(a.range))
        secs = sections.sections(comp) if comp else []
    kind, measures = review.kind_of(brief), None
    if span is None and kind in longform.HUMAN_LONG:
        measures = longform.measure(src) | longform.speech_rate(review.spoken_words(comp, brief))
        print("measured: " + ", ".join(f"{k} {v}" for k, v in measures.items()))
    elif span is None and look_json.exists() and look_json.stat().st_mtime >= src.stat().st_mtime - 3600:
        measures = review.measures_from_look(look_json, review.decode(src, times=[0.0])[1]["duration"])
    text = Path(a.brief).read_text(encoding="utf-8") if Path(a.brief).is_file() else a.brief
    n = 1
    while (base / f"review-{n}").exists():
        n += 1
    folder = base / f"review-{n}"
    review.make_inputs(src, text.split("\n---\n")[0], folder, [float(x) for x in a.strip] if a.strip else None, brief,
                       span=span, sections=secs)
    blocking, outside = review.run_reviewer(review.reviewer_cmd(a.reviewer), folder), review.outside(measures, kind)
    unseen = review.uncompared(measures, kind, "not measured, run check on the whole piece first") if kind else None
    (folder / "review.json").write_text(json.dumps({"blocking": blocking, "outside": outside, "not_compared": unseen}, indent=1, ensure_ascii=False),
                                        encoding="utf-8")
    with open(base / "reviews.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"folder": folder.name, "video": str(src), "sha256": work.sha256(src),
                            "blocking": len(blocking), "outside": len(outside),
                            "verdict": review.verdict(blocking, outside, unseen)[0]}) + "\n")
    print(f"review folder: {folder}")
    print(review.report(blocking, outside, unseen))
    return 0


def cmd_deliver(a) -> int:
    wf = Path(a.workflow)
    src = wf.parent / "c2v-out" / "render.mp4"
    if not src.exists() or src.stat().st_mtime < wf.stat().st_mtime:
        raise ValueError(f"render {wf} first ({src} is missing or older than the workflow)")
    log = src.parent / "reviews.jsonl"
    reviews = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()] if log.exists() else []
    done = work.deliver(src, Path(a.out) if a.out else wf.parent / "final.mp4", reviews)
    if done.problems:
        print("\n".join(f"error: {x}" for x in done.problems))
        return 1
    hit = done.review
    if hit is None:
        last = reviews[-1] if reviews else None
        print("note: this render was not reviewed" + (f"; {last['folder']} ({last['verdict']}) reviewed an earlier "
                                                       "render" if last else "") + "; the mechanical checks pass")
    (src.parent / "delivered.json").write_text(json.dumps({
        "video": str(done.video), "sha256": done.sha256, "reviewed": hit is not None, "review": hit and hit["folder"],
        "verdict": hit and hit["verdict"]}, indent=1), encoding="utf-8")
    print(f"delivered {done.video}" + (f": the render {hit['folder']} reviewed ({hit['verdict']})" if hit else ""))
    return 0


def cmd_cancel(a) -> int:
    for pid, cmd in work.cancel(Comfy(a.url), a.prompt).items():
        print(f"cancelled {pid} ({cmd})")
    return 0


def _span_args(p) -> None:
    p.add_argument("--range", help="only START-END seconds of the composition (e.g. 120-135.5)")
    p.add_argument("--section", help="only these sections: the scenes of the top-level Sequence by number (3, 3-5, "
                                     "2,7) or name; check lists them")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m code2video.agent", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def wf_cmd(name, fn, help):
        p = sub.add_parser(name, help=help)
        p.add_argument("workflow", help="API-format workflow JSON")
        p.add_argument("--node", help="id of the composition node (default: what Render Composition renders, or the "
                                      "top C2V_Composition)")
        p.add_argument("--url", help="the ComfyUI that runs it (default http://127.0.0.1:8188)")
        p.set_defaults(fn=fn)
        return p

    def media_args(p):
        p.add_argument("--base", help="ComfyUI base directory (default: the ComfyUI this pack is installed in)")
        p.add_argument("--input-dir", help="ComfyUI input directory (default input in the base)")

    p = wf_cmd("check", cmd_check, "structure + rendered look checks + fidelity to brief.json (beside the workflow, else here)")
    media_args(p)
    p.add_argument("--no-look", action="store_true", help="structure only (no rendering)")
    p.add_argument("--step", type=float, default=0.25, help="seconds between sampled frames for the look checks")
    _span_args(p)
    p = wf_cmd("frames", cmd_frames, "contact sheet of moments")
    p.add_argument("--times", default="auto", help="'auto' or seconds separated by commas")
    p.add_argument("--strip", action="append", help="8 frames around this second (repeatable)")
    p.add_argument("--every", type=float, help="a frame every N seconds (needs --duration)")
    p.add_argument("--duration", type=float)
    p.add_argument("--each", action="store_true", help="also save every frame as a PNG")
    p.add_argument("--out", help="sheet path (default c2v-out/frames.png beside the workflow)")
    p = wf_cmd("scene", cmd_scene, "facts about the 3D scenes from their real geometry; `scene check` warns")
    from .scene import add_arguments
    media_args(p)
    add_arguments(p)
    p = wf_cmd("render", cmd_render, "render the MP4")
    p.add_argument("--quality", choices=["draft", "final", "high"],
                   help="from lowest to highest; default draft; high: dithered, gradients without banding, larger file. A film: every "
                        "section (default: as the workflow sets it)")
    p.add_argument("--out", help="MP4 path (default c2v-out/render.mp4 beside the workflow)")
    p = sub.add_parser("sheet", help="contact sheet of an MP4")
    p.add_argument("video")
    p.add_argument("--out", required=True)
    p.add_argument("--n", type=int, default=16)
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--times")
    p.add_argument("--strip", action="append")
    p.set_defaults(fn=cmd_sheet)
    p = sub.add_parser("inspect", help="mechanical checks of an MP4")
    p.add_argument("video")
    p.set_defaults(fn=cmd_inspect)
    p = sub.add_parser("review", help="a fresh reviewer model looks at contact sheets of the render and the brief")
    p.add_argument("video", help="the rendered MP4, or the workflow JSON (then its c2v-out/render.mp4)")
    p.add_argument("--brief", default="TASK.md", help="the brief: a file (default TASK.md) or the text itself")
    p.add_argument("--strip", action="append", help="second to show densely (repeatable, up to 3; default 30 %% "
                                                    "and 75 %% of the running time)")
    p.add_argument("--reviewer", required=True, help="reviewer command; gets the prompt on stdin, runs in the review "
                                                     "folder, answers with JSON")
    _span_args(p)
    p.set_defaults(fn=cmd_review)
    p = sub.add_parser("deliver", help="copy the render to a new version of final.mp4, checking that it is the reviewed "
                                       "one")
    p.add_argument("workflow", help="the workflow JSON whose c2v-out/render.mp4 is delivered")
    p.add_argument("--out", help="destination (default final.mp4 beside the workflow); written as <name>_v1.mp4, _v2..., the "
                                 "next free one")
    p.set_defaults(fn=cmd_deliver)
    p = sub.add_parser("cancel", help="stop a prompt an earlier, stopped command left in ComfyUI")
    p.add_argument("prompt", help="the prompt id (the next command names it)")
    p.add_argument("--url", help="ComfyUI URL (default http://127.0.0.1:8188)")
    p.set_defaults(fn=cmd_cancel)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (RuntimeError, ValueError, TimeoutError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130


if __name__ == "__main__":
    for name in ("SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)
    sys.exit(main())
