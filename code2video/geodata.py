from __future__ import annotations

import gzip
import json
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from typing import Any

from .kinds.route import project

ID_KEYS = ("id", "iso_a3", "ISO_A3", "adm0_a3", "ADM0_A3", "iso_a2", "ISO_A2", "name", "NAME", "name_en", "NAME_EN")
NAME_KEYS = ("name", "NAME", "name_en", "NAME_EN", "admin", "ADMIN")
COUNTRIES = Path(__file__).resolve().parent / "data" / "ne_admin_0_countries.geojson.gz"


def _fmt(v: float) -> str:
    s = f"{v:.5f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _rings(geom: dict) -> list[list]:
    t = (geom or {}).get("type")
    c = (geom or {}).get("coordinates") or []
    if t == "Polygon":
        return list(c)
    if t == "MultiPolygon":
        return [r for poly in c for r in poly]
    if t == "GeometryCollection":
        return [r for g in geom.get("geometries") or [] for r in _rings(g)]
    return []


def _ring_path(ring: list, bounds: list[float], projection: str) -> str:
    pts = [project(float(q[0]), float(q[1]), bounds, projection) for q in ring if len(q) >= 2]
    out, last = [], None
    for x, y in pts:
        xy = (_fmt(x), _fmt(y))
        if xy != last:
            out.append(xy)
            last = xy
    if len(out) < 3:
        return ""
    return "M" + " L".join(f"{x},{y}" for x, y in out) + " Z"


def _feature_id(f: dict, i: int, id_key: str) -> str:
    props = f.get("properties") or {}
    rid = props.get(id_key) if id_key else None
    if rid is None and id_key:
        raise ValueError(f"regions: feature {i} has no property {id_key!r} (it has {', '.join(sorted(props))})")
    if rid is None:
        rid = f.get("id") if f.get("id") is not None else next((props[k] for k in ID_KEYS if props.get(k) is not None), i)
    return str(rid)


def _name_of(props: dict) -> str | None:
    return next((props[k] for k in NAME_KEYS if isinstance(props.get(k), str)), None)


def region_names(path: Path | None, id_key: str = "") -> dict:
    if path is None:
        feats, id_key = _countries()["features"], "iso_a3"
    else:
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".svg" or text.lstrip().startswith("<"):
            return {"regions": [[s["id"], s.get("name") or s["id"]] for s in from_svg(text)[0]], "keys": []}
        data = json.loads(text)
        feats = data.get("features") or [data]
    keys = list(dict.fromkeys(k for f in feats for k, v in (f.get("properties") or {}).items() if isinstance(v, (str, int))))
    named = [(_feature_id(f, i, id_key), _name_of(f.get("properties") or {})) for i, f in enumerate(feats)]
    return {"regions": [[rid, name or rid] for rid, name in named], "keys": keys if path else []}


def from_geojson(data: Any, bounds: list[float], projection: str = "equirectangular", id_key: str = "") -> list[dict]:
    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        feats = data.get("features") or []
    elif isinstance(data, dict) and data.get("type") == "Feature":
        feats = [data]
    elif isinstance(data, dict) and data.get("type") in ("Polygon", "MultiPolygon", "GeometryCollection"):
        feats = [{"type": "Feature", "geometry": data, "properties": {}}]
    else:
        raise ValueError("regions: GeoJSON must be a FeatureCollection, a Feature or a (Multi)Polygon")
    out, seen = [], set()
    for i, f in enumerate(feats):
        props = f.get("properties") or {}
        rid = _feature_id(f, i, id_key)
        if rid in seen:
            rid = f"{rid}#{i}"
        seen.add(rid)
        d = " ".join(p for p in (_ring_path(r, bounds, projection) for r in _rings(f.get("geometry"))) if p)
        if not d:
            continue
        name = _name_of(props)
        out.append({"id": rid, "d": d, **({"name": name} if name and name != rid else {})})
    if not out:
        raise ValueError("regions: no polygons found in the GeoJSON")
    return out


@lru_cache(maxsize=1)
def _countries() -> dict:
    return json.loads(gzip.decompress(COUNTRIES.read_bytes()))


@lru_cache(maxsize=1)
def _country_keys() -> dict[str, str]:
    out: dict[str, str] = {}
    for f in _countries()["features"]:
        p = f["properties"]
        for k in (p["iso_a3"], p["iso_a2"], p["name"], p["name_local"]):
            if k and k != "-99":
                out.setdefault(k.casefold(), p["iso_a3"])
    return out


def country_id(name: str) -> str:
    rid = _country_keys().get(str(name).strip().casefold())
    if rid is None:
        raise ValueError(f"regions: no country {name!r} in the bundled Natural Earth countries (give an ISO 3166 "
                         "alpha-3 or alpha-2 code or the English name)")
    return rid


def countries(bounds: list[float], projection: str = "equirectangular", select: list[str] = ()) -> list[dict]:
    want = {country_id(s) for s in select}
    feats = [f for f in _countries()["features"] if not want or f["properties"]["iso_a3"] in want]
    return from_geojson({"type": "FeatureCollection", "features": feats}, bounds, projection, "iso_a3")


def from_svg(text: str) -> tuple[list[dict], list[float]]:
    root = ET.fromstring(text)
    vb = root.get("view_box")
    if vb:
        box = [float(x) for x in re.split(r"[\s,]+", vb.strip())]
    else:
        w, h = (float(re.sub(r"[a-z%]+$", "", root.get(k, "0")) or 0) for k in ("width", "height"))
        box = [0.0, 0.0, w, h]
    if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
        raise ValueError("regions: the SVG needs a view_box (or width and height)")
    out, seen = [], set()
    for i, el in enumerate(e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "path"):
        d = (el.get("d") or "").strip()
        if not d:
            continue
        rid = el.get("id") or el.get("data-id") or str(i)
        if rid in seen:
            rid = f"{rid}#{i}"
        seen.add(rid)
        name = el.get("data-name") or el.get("title")
        out.append({"id": rid, "d": d, **({"name": name} if name else {})})
    if not out:
        raise ValueError("regions: no <path> elements in the SVG")
    return out, box


def load(path: str | Path, bounds: list[float] | None = None, projection: str = "equirectangular",
         id_key: str = "") -> tuple[list[dict], list[float]]:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".svg" or text.lstrip().startswith("<"):
        return from_svg(text)
    if bounds is None:
        raise ValueError("regions: GeoJSON needs bounds [west, south, east, north]")
    return from_geojson(json.loads(text), bounds, projection, id_key), [0.0, 0.0, 1.0, 1.0]


def check(shapes: Any) -> list[str]:
    if not isinstance(shapes, list) or not shapes:
        return ["shapes must be a non-empty list [{id, d, name?}]"]
    errs, ids = [], set()
    for i, s in enumerate(shapes):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not isinstance(s.get("d"), str):
            errs.append(f"shapes[{i}] must be {{id: text, d: SVG path, name?}}")
            continue
        if set(s) - {"id", "d", "name"}:
            errs.append(f"shapes[{i}]: unknown field(s) {', '.join(sorted(set(s) - {'id', 'd', 'name'}))}")
        if s["id"] in ids:
            errs.append(f"shapes[{i}]: id {s['id']!r} is used twice")
        ids.add(s["id"])
    return errs


def check_steps(steps: Any, ids: set[str] | None = None) -> list[str]:
    if not isinstance(steps, list):
        return ["steps must be a list [{at, fill?, opacity?, duration?, easing?}]"]
    from .schema.constants import EASINGS
    errs, last = [], -1.0
    for i, st in enumerate(steps):
        if not isinstance(st, dict):
            errs.append(f"steps[{i}] must be {{at, fill?, opacity?, duration?, easing?}}")
            continue
        extra = set(st) - {"at", "fill", "opacity", "duration", "easing"}
        if extra:
            errs.append(f"steps[{i}]: unknown field(s) {', '.join(sorted(extra))}")
        at = st.get("at")
        if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
            errs.append(f"steps[{i}].at must be seconds >= 0")
        elif at < last:
            errs.append(f"steps[{i}].at {at:g} comes before steps[{i - 1}].at {last:g}: keep the steps in time order")
        else:
            last = float(at)
        du = st.get("duration", 0.5)
        if isinstance(du, bool) or not isinstance(du, (int, float)) or du < 0:
            errs.append(f"steps[{i}].duration must be seconds >= 0")
        if "easing" in st and st["easing"] not in EASINGS:
            errs.append(f"steps[{i}].easing {st['easing']!r} is not an easing")
        for key in ("fill", "opacity"):
            m = st.get(key, {})
            if not isinstance(m, dict):
                errs.append(f"steps[{i}].{key} must be {{region id: value}}")
                continue
            for rid, v in m.items():
                if ids is not None and rid not in ids:
                    errs.append(f"steps[{i}].{key}: no region {rid!r}")
                if key == "opacity" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1):
                    errs.append(f"steps[{i}].opacity[{rid!r}] must be 0-1")
                if key == "fill" and not isinstance(v, str):
                    errs.append(f"steps[{i}].fill[{rid!r}] must be a colour")
    return errs
