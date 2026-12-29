from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..kinds import load_all
from ..media import SCHEMES, MediaResolver, extract_frames, plain_ref, probe_video
from ..schema import ValidationError, markup, validate
from ..schema.registry import FAMILIES, REGISTRY
from ..schema.timing import Clock, matte_sources, spans
from ..schema.values import looks_like_anim, resolve_composition
from .audio import plan as plan_audio

Preparer = Callable[[dict, "PrepareContext"], None]
_PREPARERS: dict[tuple[str, str], Preparer] = {}


def register_preparer(family: str, kind: str, fn: Preparer) -> None:
    _PREPARERS[(family, kind)] = fn


@dataclass
class PrepareContext:
    composition: dict
    resolver: MediaResolver
    fps: float
    duration: float
    span: Any = None
    warnings: list[str] = field(default_factory=list)
    url_for: Callable[[str], str] | None = None
    files: dict[str, Path] = field(default_factory=dict)
    video_frames: dict[str, dict] = field(default_factory=dict)
    frame_size: tuple[int, int] | None = None
    remapped: set[str] = field(default_factory=set)
    content: float = 0.0
    drawn: dict[str, Any] = field(default_factory=dict)
    prepare: Callable[[dict], Any] | None = None

    def time_remapped(self) -> bool:
        parts = self.span.path.split("/") if self.span else []
        return any("/".join(parts[:i]) in self.remapped for i in range(1, len(parts) + 1))


@dataclass
class Prepared:
    composition: dict
    options: dict
    files: dict[str, Path]
    assets: dict[str, Path]
    audio: list[dict]
    warnings: list[str]
    report: Any = None
    drawn: dict[str, Any] = field(default_factory=dict)
    resolver: MediaResolver | None = None


MEDIA_TYPES = ("media", "media_list")


def _media_refs(family: str, kind: str, params: dict | None) -> list[str]:
    k = REGISTRY.get(family, kind)
    values = [(params or {}).get(p.name) for p in k.params if p.type in MEDIA_TYPES] if k else []
    return [x for v in values for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]


def plain_media(obj: Any) -> Any:
    names = {p.name for f in FAMILIES for k in REGISTRY.kinds(f) for p in k.params if p.type in MEDIA_TYPES}

    def walk(v):
        if isinstance(v, dict):
            return {k: refs(x) if k in names else walk(x) for k, x in v.items()}
        return [walk(x) for x in v] if isinstance(v, list) else v

    def refs(v):
        if isinstance(v, list):
            return [refs(x) for x in v]
        return plain_ref(v) if isinstance(v, str) else walk(v)
    return walk(obj)


def _fill_video_durations(layers: list, resolver: MediaResolver) -> None:
    for lyr in layers:
        if not isinstance(lyr, dict):
            continue
        p = lyr.get("params") or {}
        if lyr.get("kind") == "video" and lyr.get("duration") is None and not p.get("loop"):
            info = probe_video(resolver.resolve(p["src"]))
            lyr["duration"] = max(info["duration"] - float(p.get("trim_start", 0)), 1e-3)
        _fill_video_durations([*(lyr.get("children") or []), *matte_sources(lyr)], resolver)
        if lyr.get("kind") == "precomp" and isinstance(p.get("composition"), dict):
            _fill_video_durations(p["composition"].get("layers") or [], resolver)


def _font_refs(obj: Any, out: set[str]) -> set[str]:
    if isinstance(obj, dict):
        if obj.get("markup") is True and isinstance(obj.get("text"), str):
            for _, a in markup.parse(obj["text"]):
                _font_refs({"font": a.get("font", "")}, out)
        for k, v in obj.items():
            if k == "font" and isinstance(v, str):
                out.update(n for n in (s.strip().strip("\"'").strip() for s in v.split(","))
                           if n.split(":", 1)[0] in (*SCHEMES, "sha256") and ":" in n)
            else:
                _font_refs(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _font_refs(v, out)
    return out


def _walk_anims(obj: Any, fn: Callable[[dict], None]) -> None:
    if isinstance(obj, dict):
        if looks_like_anim(obj) and REGISTRY.get("anim", obj["kind"]):
            fn(obj)
        for v in obj.values():
            _walk_anims(v, fn)
    elif isinstance(obj, list):
        for v in obj:
            _walk_anims(v, fn)


def _held_layers(v: Any, names: set[str]):
    for k, x in v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ():
        if k in names and isinstance(x, dict) and REGISTRY.get("layer", x.get("kind")):
            yield x
        else:
            yield from _held_layers(x, names)


def _place_film_keys(comp: dict, layers: list, clock: Clock | None = None) -> None:
    names = {p.name for f in FAMILIES for k in REGISTRY.kinds(f) for p in k.params if p.type == "layer"}
    for s in spans({**comp, "layers": layers}, clock=clock):
        params = [v for k, v in (s.layer.get("params") or {}).items() if not (s.layer.get("kind") == "precomp" and k == "composition")]
        chain = [e.get("params") for e in s.layer.get("chain") or []]
        for v, base, at in ((params, s.inside, s.inside), (chain, s.around, s.own)):
            for x in _held_layers(v, names):
                _place_film_keys(comp, [x], base)
            at.place(v)


def _anim_hook(ctx: "PrepareContext") -> Callable[[dict], None]:
    def run(o: dict) -> None:
        if fn := _PREPARERS.get(("anim", o["kind"])):
            fn(o, ctx)
    return run


def prepare(comp: dict, *, values: dict | None = None, resolver: MediaResolver | None = None, check: bool = True,
            frame_size: tuple[int, int] | None = None, full_size: tuple[int, int] | None = None) -> Prepared:
    load_all()
    resolver = resolver or MediaResolver()
    report = None
    if check:
        report = validate(comp, values=values, media_exists=resolver.exists)
        if not report.ok:
            raise ValidationError(report)
    resolved, missing = resolve_composition(comp, values)
    resolved = plain_media(resolved)
    canvas = resolved["canvas"]
    _fill_video_durations(resolved["layers"], resolver)
    _place_film_keys(resolved, resolved["layers"])
    ctx = PrepareContext(resolved, resolver, float(canvas["fps"]), float(canvas["duration"]))
    warnings = ctx.warnings
    warnings.extend(f"param {m!r} has no value" for m in sorted(missing))
    files: dict[str, Path] = ctx.files
    media: dict[str, str] = {}
    frames: dict[str, dict] = ctx.video_frames
    size = ctx.frame_size = frame_size or (int(canvas["width"]), int(canvas["height"]))

    def url_for(ref: str) -> str:
        if ref not in media:
            path = resolver.resolve(ref)
            rel = f"m/{len(media)}/{ref.removeprefix('sha256:') if ref.startswith('sha256:') else path.name}"
            files[rel] = path
            media[ref] = "/" + rel
        return media[ref]

    ctx.url_for = url_for
    ctx.prepare = lambda sub: prepare(sub, resolver=resolver, check=False)
    all_spans = spans(resolved, on_screen=False, mattes=True)
    remapped = ctx.remapped = {s.path for s in all_spans
                               if any(e.get("kind") == "timeRemap" for e in s.layer.get("chain") or [])}
    for s, shown in zip(all_spans, spans(resolved, mattes=True)):
        lyr, ctx.content = s.layer, shown.content
        kind, p = lyr.get("kind"), lyr.get("params") or {}
        ctx.span = s
        for ref in _media_refs("layer", kind, p):
            url_for(ref)
        for e in lyr.get("chain") or []:
            for ref in _media_refs("chain", e.get("kind"), e.get("params")):
                url_for(ref)
            if fn := _PREPARERS.get(("chain", e.get("kind"))):
                fn(e, ctx)
        if fn := _PREPARERS.get(("layer", kind)):
            fn(lyr, ctx)
        _walk_anims({k: v for k, v in p.items() if not (kind == "precomp" and k == "composition")}, _anim_hook(ctx))
        sources = [id(x) for x in matte_sources(lyr)]
        _walk_anims([v for e in lyr.get("chain") or [] for v in (e.get("params") or {}).values() if id(v) not in sources],
                    _anim_hook(ctx))
        if kind == "video":
            src = resolver.resolve(p["src"])
            trim = float(p.get("trim_start", 0))
            remap = ctx.time_remapped()
            length = None if p.get("loop") or remap else s.end - s.zero + 1.0 / ctx.fps
            info = extract_frames(src, resolver.cache / "frames", trim_start=trim, length=length,
                                  max_size=full_size if p.get("fit") == "none" and full_size else size)
            key = Path(info["dir"]).name
            frames[s.path] = {"url": f"/vf/{key}/{{i}}.{info['ext']}", "fps": info["fps"], "count": info["count"],
                              "t0": info["t0"]}

    fonts = sorted(_font_refs(resolved, set()))
    for ref in fonts:
        url_for(ref)
    audio = plan_audio(resolved, resolver, warnings)
    options = {"media": media, "videoFrames": frames, "fonts": fonts}
    return Prepared(resolved, options, files, {"vf": resolver.cache / "frames"}, audio, warnings, report, ctx.drawn, resolver)
