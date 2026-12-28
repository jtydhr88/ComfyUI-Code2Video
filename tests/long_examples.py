from __future__ import annotations

import json
from pathlib import Path

from code2video.agent.build import Workflow

GEOJSON = "c2v_regions.geojson"
IDEAL = "share,wealth\nBottom 20%,11\nSecond,14\nMiddle,21\nFourth,22\nTop 20%,32"
THINK = "share,wealth\nBottom 20%,3\nSecond,8\nMiddle,12\nFourth,18\nTop 20%,59"
ACTUAL = "share,wealth\nBottom 20%,0.1\nSecond,0.2\nMiddle,4\nFourth,11\nTop 20%,84"
YEARS = [("1800", {"A": "#c0392b"}), ("1850", {"B": "#c0392b", "C": "#2e86de"}), ("1900", {"D": "#2e86de"}),
         ("1950", {"A": "#27ae60", "E": "#c0392b"})]


def chart_steps() -> dict:
    wf = Workflow(1280, 720, fps=30)
    title = wf.TextLayer(text="Who holds the wealth", size=0.06, color="#ffffff", weight=800).Transform(y=0.12)
    label = wf.animate(wf.TextLayer(text="Ideal", size=0.04, color="#ffd166").Transform(y=0.2), "params.text",
                       [(0, "Ideal"), (4.0, "What we think"), (8.0, "What it is")])
    steps = json.dumps([{"at": 4.0, "duration": 1.5, "data": THINK},
                        {"at": 8.0, "duration": 1.5, "data": ACTUAL, "easing": "easeOutCubic"}])
    chart = wf.ChartLayer(data=IDEAL, chart="bar", width=0.8, height=0.6, entrance="grow", steps=steps, suffix="%",
                          max="100").Transform(y=0.58)
    wf.composition([wf.BackgroundLayer(fill="#14181f"), title, label, chart], duration=12.0)
    return wf.prompt()


def geojson() -> dict:
    cells = {"A": [[-10, 40], [0, 40], [0, 50], [-10, 50]], "B": [[0, 40], [10, 40], [10, 50], [0, 50]],
             "C": [[10, 40], [20, 40], [20, 50], [10, 50]], "D": [[-10, 50], [5, 50], [5, 58], [-10, 58]],
             "E": [[5, 50], [20, 50], [20, 58], [5, 58]]}
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": k}, "geometry": {"type": "Polygon", "coordinates": [v + [v[0]]]}}
        for k, v in cells.items()]}


def map_regions() -> dict:
    wf = Workflow(1280, 720, fps=30)
    steps = [{"at": 1.0 + 2.0 * i, "duration": 0.8, "fill": fills} for i, (_, fills) in enumerate(YEARS)]
    regions = wf.RegionsLayer(src=GEOJSON, bounds="-12, 38, 22, 60", projection="mercator", fill="#3a506b",
                              steps=json.dumps(steps), stroke_color="#e0fbfc")
    year = wf.animate(wf.TextLayer(text="1750", size=0.07, color="#ffffff", weight=800).Transform(x=0.12, y=0.88),
                      "params.text", [(0, "1750")] + [(1.0 + 2.0 * i, y) for i, (y, _) in enumerate(YEARS)])
    route = wf.RouteLayer(points="-5, 45\n8, 44\n15, 54", bounds="-12, 38, 22, 60", projection="mercator",
                          draw_start=2.0, draw_duration=4.0, marker="dot")
    wf.composition([wf.BackgroundLayer(fill="#0b132b"), regions, route, year], duration=10.0)
    return wf.prompt()


def write_media(folder: Path) -> None:
    (folder / GEOJSON).write_text(json.dumps(geojson()), encoding="utf-8")
