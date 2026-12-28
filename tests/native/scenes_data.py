from __future__ import annotations

from code2video import geodata
from tests.native.scenes import Scene, bg, comp, kf, shape, text, tr

IMG = "input:c2v_test_image.png"


def lay(kind, chain=(), children=None, **p):
    out = {"v": 1, "kind": kind, "params": p, "chain": list(chain)}
    if children is not None or kind in ("callout", "device"):
        out["children"] = children or []
    return out


Q = {"labels": ["Q1", "Q2", "Q3", "Q4"], "series": [{"name": "2025", "values": [120, 180, 90, 200]},
                                                     {"name": "2026", "values": [150, 210, 260, 320]}]}
WEEK = {"labels": ["Mon", "Tue", "Wed", "Thu", "Fri"],
        "series": [{"name": "visits", "values": [12, 30, 22, 41, 37], "color": "#06d6a0"},
                   {"name": "signups", "values": [5, 9, 14, 11, 20]}]}
SHARE = {"labels": ["Alpha", "Beta", "Gamma", "Delta"], "series": [{"name": "share", "values": [40, 25, 20, 15]}]}


def chart_bars(media):
    return comp([
        bg("#0d1b2a"),
        lay("chart", [tr(x=0.27, y=0.5)], chart="bar", data=Q, width=0.5, height=0.8, legend=True, prefix="$",
            suffix="k", entrance="count", entrance_duration=1.5, font="Inter", font_size=0.032),
        lay("chart", [tr(x=0.76, y=0.5)], chart="line", data=WEEK, width=0.44, height=0.6, entrance="draw",
            font="Inter", font_size=0.03, legend=True),
    ], duration=2.0)


def chart_kinds(media):
    return comp([
        bg("#111522"),
        lay("chart", [tr(x=0.25, y=0.27)], chart="hbar", data=Q, width=0.46, height=0.46, font="Inter",
            font_size=0.03, entrance="draw", entrance_duration=1.2),
        lay("chart", [tr(x=0.75, y=0.27)], chart="area", data=WEEK, width=0.46, height=0.46, font="Inter",
            font_size=0.03, grid_color="", min=-10, decimals=1),
        lay("chart", [tr(x=0.25, y=0.76)], chart="pie", data=SHARE, width=0.46, height=0.46, font="Inter",
            font_size=0.028, entrance="grow", suffix="%"),
        lay("chart", [tr(x=0.75, y=0.76)], chart="donut", data=SHARE, width=0.46, height=0.46, font="Inter",
            font_size=0.026, entrance="draw", legend=True, values=False, labels=False),
    ], duration=1.5)


def chart_more(media):
    race = {"labels": ["2020", "2021", "2022", "2023"],
            "series": [{"name": n, "values": v} for n, v in (("Ada", [10, 30, 35, 60]), ("Bo", [25, 28, 50, 52]),
                                                              ("Cy", [18, 40, 30, 45]), ("Di", [5, 12, 44, 70]))]}
    return comp([
        bg("#14111f"),
        lay("chart", [tr(x=0.18, y=0.27)], chart="stacked", data=Q, width=0.34, height=0.46, font="Inter",
            font_size=0.028, legend=True, entrance="draw"),
        lay("chart", [tr(x=0.52, y=0.27)], chart="segments", data=SHARE, width=0.3, height=0.36, font="Inter",
            font_size=0.03, suffix="%", max=100, entrance="draw", entrance_duration=1.4),
        lay("chart", [tr(x=0.85, y=0.27)], chart="gauge", data={"labels": ["Score"], "series": [{"values": [72]}]},
            width=0.24, height=0.4, font="Inter", font_size=0.03, suffix="%", inner_radius=0.8, entrance="count"),
        lay("chart", [tr(x=0.25, y=0.76)], chart="radar",
            data={"labels": ["Speed", "Power", "Range", "Comfort", "Price"],
                  "series": [{"name": "A", "values": [4, 3, 5, 2, 4]}, {"name": "B", "values": [2, 5, 3, 4, 3]}]},
            width=0.28, height=0.38, font="Inter", font_size=0.03, max=5),
        lay("chart", [tr(x=0.72, y=0.76)], chart="race", data=race, width=0.5, height=0.42, font="Inter",
            font_size=0.03, period=0.6, top_n=3),
    ], duration=2.0)


def chart_highlight(media):
    months = {"labels": ["Jan", "Feb", "Mar", "Apr", "May", "Jun"],
              "series": [{"name": "value", "values": [3, 5, 4, 6, 8, 12]}]}
    return comp([
        bg("#000000"),
        lay("chart", [tr(x=0.27, y=0.55)], chart="bar", data=months, width=0.46, height=0.6, font="Inter",
            font_size=0.03, highlight=5, highlight_at=0.4, tooltip="{label}: {value}k", entrance_duration=0.5),
        lay("chart", [tr(x=0.76, y=0.55)], chart="hbar", data=months, width=0.4, height=0.6, font="Inter",
            font_size=0.03, highlight=2, highlight_at=0.4, highlight_color="", tooltip="{series} {value}",
            tooltip_fill="#ffd166", entrance_duration=0.5, axis=False),
    ], duration=1.5)


def counters(media):
    return comp([
        bg("#000000"),
        lay("counter", [tr(x=0.5, y=0.18)], **{"from": 0, "to": 1234567.89}, decimals=2, prefix="$",
            font="JetBrains Mono", size=0.1, color="#ffd166", count_duration=1.5),
        lay("counter", [tr(x=0.25, y=0.45)], **{"from": 100, "to": 0}, decimals=1, suffix=" %", font="Bebas Neue",
            size=0.12, color="#7fe9ff", locale="de-DE", easing="linear", count_duration=0, shadow_color="#ff006e",
            shadow_blur=0.02),
        lay("counter", [tr(x=0.72, y=0.45)], **{"from": 1, "to": 9}, style="roll", digits=2, count_duration=1.6,
            easing="linear", font="Inter", size=0.14),
        lay("counter", [tr(x=0.3, y=0.8)], **{"from": 1200, "to": 24000}, style="flap", count_duration=2,
            font="Inter", size=0.09),
        lay("counter", [tr(x=0.78, y=0.8)], **{"from": 0, "to": 99.5}, style="roll", decimals=1, prefix="+",
            suffix="%", roll_time=0.3, count_duration=1.8, font="Inter", size=0.08, color="#06d6a0", tabular=False),
    ], duration=2.0)


def counter_board(media):
    return comp([
        bg("#14161c"),
        lay("counter", [tr(x=0.5, y=0.3)], text="NOW BOARDING", style="flap", step_time=0.05, stagger=0.04,
            font="Inter", size=0.08, card_color="#24272f"),
        lay("counter", [tr(x=0.5, y=0.6)], text="GATE B12", from_text="GATE A07", style="flap", step_time=0.08,
            stagger=0.0, roll_time=0.5, font="JetBrains Mono", size=0.07, color="#ffd166"),
        lay("counter", [tr(x=0.5, y=0.85)], text="10:45", from_text="10:39", style="roll", step_time=0.1,
            characters="0123456789:", font="Inter", size=0.08),
    ], duration=2.0)


def counter_flap_fill(media):
    card = {"type": "linear", "angle": 180, "stops": [[0, "#3b3f4a"], [0.5, "#2a2d35"], [0.5, "#1a1c22"], [1, "#101115"]]}
    return comp([
        bg("#0b0c10"),
        lay("counter", [tr(x=0.5, y=0.35)], text="DEPARTURES", from_text="          ", style="flap", step_time=0.05,
            stagger=0.03, font="Inter", size=0.1, color="#ffb703", card_color=card, card_gap=0.18, card_radius=0.1),
        lay("counter", [tr(x=0.5, y=0.72)], **{"from": 0, "to": 90}, count_duration=1.5, style="flap", digits=2, font="JetBrains Mono", size=0.12,
            card_color=card, card_gap=0.25),
    ], duration=2.0)


def cursor(media):
    path = [[0, 0.85, 0.9], [0.6, 0.3, 0.6], {"t": 1.1, "x": 0.6, "y": 0.3, "easing": "linear"}, [1.6, 0.8, 0.5]]
    return comp([
        bg("#1b263b"),
        shape([tr(x=0.3, y=0.6)], shape="rect", width=0.18, height=0.12, radius=0.02, fill="#3a86ff"),
        lay("cursor", style="arrow", path=path, clicks=[0.7, {"t": 1.2, "x": 0.62, "y": 0.32}], overshoot=0.4,
            trail=0.3, size=0.06),
        lay("cursor", style="hand", path=[[0, 0.1, 0.2]], clicks=[0.5], size=0.07, color="#ffd166",
            ripple_width=0),
        lay("cursor", style="ibeam", path=[[0, 0.2, 0.85], [1.5, 0.45, 0.85]], size=0.06),
        lay("cursor", style="touch", path=[[0, 0.92, 0.15]], clicks=[0.3, 0.9], size=0.05,
            color="rgba(255,255,255,0.8)",
            outline=""),
    ], duration=2.0)


def callouts(media):
    kids = [shape([tr(x=0.85, y=0.2)], shape="star", width=0.08, height=0.14, fill="#ffd166"),
            text("ZOOM", [tr(x=0.85, y=0.32)], font="Inter", size=0.04, weight=800)]
    return comp([
        bg({"type": "linear", "angle": 135, "stops": [[0, "#1b263b"], [1, "#3d1b2b"]]}),
        *kids,
        lay("callout", style="line", target=[0.15, 0.6], elbow=[0.3, 0.38], text="Press to start",
            subtext="one click, no setup", font="Inter"),
        lay("callout", style="bubble", target=[0.55, 0.75], elbow=[0.45, 0.88], text="Bubble",
            subtext="with a tail", font="Inter", size=0.035),
        lay("callout", style="bracket", target=[0.55, 0.35], region=[0.08, 0.2], text="Bracket", font="Inter",
            size=0.035, text_reveal="wipe", dash=0.01),
        lay("callout", style="lens", target=[0.85, 0.2], elbow=[0.7, 0.55], text="Lens", font="Inter", size=0.035,
            zoom=2.2, lens_size=0.12, children=kids, text_reveal="fade"),
        lay("callout", style="box", target=[0.15, 0.85], region=[0.2, 0.15], text="Box label", font="Inter",
            size=0.03, radius=0.02, text_reveal="none"),
        lay("callout", style="line", target=[0.92, 0.9], elbow=[0.72, 0.8], arrow=True, text="Arrow", font="Inter",
            size=0.03, color="#ffd166", line_color="#ffd166"),
    ], duration=2.0)


def spotlight(media):
    return comp([
        bg("#2a9d8f"),
        shape([tr(x=0.3, y=0.5)], shape="rect", width=0.2, height=0.2, fill="#e9c46a"),
        lay("callout", style="spotlight", target=[0.3, 0.5], region=[0.26, 0.3], radius=0.03, dim=0.6, text=""),
        lay("callout", style="box", target=[0.72, 0.5], region=[0.3, 0.35], shape="ellipse", text="Ellipse",
            subtext="box", font="Inter", size=0.035),
    ], duration=1.5)


def screen(**kw):
    return [bg("#3a0ca3"), shape([tr(x=0.5, y=0.4)], shape="ellipse", width=0.5, height=0.3, fill="#f72585"),
            text("Hello", [tr(x=0.5, y=0.75)], font="Inter", size=0.12, weight=800)]


def devices(media):
    img = [lay("image", src=IMG, width=1, height=1, fit="cover")]
    return comp([
        bg("#e0e1dd"),
        lay("device", [tr(x=0.1, y=0.5)], device="phone", width=0.13, children=img),
        lay("device", [tr(x=0.28, y=0.5)], device="tablet", width=0.2, theme="light", children=screen()),
        lay("device", [tr(x=0.62, y=0.3)], device="browser", width=0.4, title="Dashboard", url="app.example.com",
            reflection=0.3, children=screen()),
        lay("device", [tr(x=0.55, y=0.78)], device="laptop", width=0.3, children=screen()),
        lay("device", [tr(x=0.88, y=0.75)], device="monitor", width=0.2, theme="light", children=img),
        lay("device", [tr(x=0.88, y=0.25)], device="window", width=0.2, title="Notes", shadow=0),
    ], duration=1.0)


def device_tilt(media):
    return comp([
        bg("#000000"),
        lay("device", [tr(x=0.5, y=0.5, perspective=1.5, rotation_y=25, rotation_x=8)], device="phone",
            reflection=0.4, children=[lay("video", src="input:c2v_test_video.mp4", width=1, height=1, fit="cover")]),
    ], duration=1.0)


def route(media):
    pts = [[-9.14, 38.72], [-3.70, 40.42], [2.35, 48.86], [4.35, 50.85], [13.40, 52.52]]
    stops = [[-9.14, 38.72, "Lisbon"], {"lon": 2.35, "lat": 48.86, "label": "Paris"}, [13.40, 52.52, "Berlin"]]
    return comp([
        bg("#000000"),
        lay("route", [tr(x=0.5, y=0.5, anchor=[0.5, 0.5])], points=pts, bounds=[-12, 35, 20, 56],
            projection="mercator", map=IMG, stops=stops, marker="plane", glow=0.006,
            ghost_color="rgba(255,255,255,0.25)", draw_duration=1.6, line_color="#ffd166"),
        lay("route", [tr(x=0.5, y=0.5)], points=[[-10, 50], [0, 40], [15, 45]], bounds=[-12, 35, 20, 56],
            smooth=False, dash=0.015, marker="dot", line_color="#7fe9ff", draw_start=0.3, draw_duration=1.0,
            stops=[[0, 40]], stop_color="#06d6a0"),
    ], duration=2.0)


IDEAL = {"labels": ["Q1", "Q2", "Q3", "Q4", "Q5"], "series": [{"name": "ideal", "values": [11, 14, 21, 22, 32]}]}
THINK = {"labels": ["Q1", "Q2", "Q3", "Q4", "Q5"], "series": [{"name": "think", "values": [3, 8, 12, 18, 59]}]}
ACTUAL = {"labels": ["Q1", "Q2", "Q3", "Q4", "Q5", "Top 1%"],
          "series": [{"name": "actual", "values": [0.1, 0.2, 4, 11, 84, 40], "color": "#ef476f"}]}


def chart_steps(media):
    steps = [{"at": 0.4, "data": THINK, "duration": 0.6}, {"at": 1.2, "data": ACTUAL, "duration": 0.6,
                                                          "easing": "easeOutCubic"}]
    line = {"labels": ["a", "b", "c"], "series": [{"name": "x", "values": [2, 5, 3]}]}
    return comp([
        bg("#14181f"),
        lay("chart", [tr(x=0.3, y=0.5)], chart="bar", data=IDEAL, steps=steps, width=0.5, height=0.7, font="Inter",
            font_size=0.03, entrance="none", decimals=1),
        lay("chart", [tr(x=0.78, y=0.5)], chart="line", data=line, width=0.36, height=0.5, font="Inter",
            font_size=0.03, entrance="none", max=10,
            steps=[{"at": 0.5, "duration": 1.0, "data": {"labels": ["a", "b", "c", "d"],
                                                         "series": [{"name": "x", "values": [6, 1, 8, 4]}]}}]),
    ], duration=2.0)


def regions(media):
    gj = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": "W"}, "geometry": {"type": "Polygon", "coordinates": [
            [[-10, 40], [0, 40], [0, 50], [-6, 52], [-10, 48], [-10, 40]]]}},
        {"type": "Feature", "properties": {"id": "E"}, "geometry": {"type": "MultiPolygon", "coordinates": [
            [[[0, 40], [12, 40], [14, 47], [0, 50], [0, 40]]], [[[15, 52], [18, 52], [18, 54], [15, 54], [15, 52]]]]}},
        {"type": "Feature", "properties": {"id": "N"}, "geometry": {"type": "Polygon", "coordinates": [
            [[-6, 52], [0, 50], [14, 47], [12, 56], [-2, 57], [-6, 52]]]}}]}
    shapes = geodata.from_geojson(gj, [-12, 38, 20, 58], "mercator")
    steps = [{"at": 0, "duration": 0, "fill": {"N": "#5bc0be"}},
             {"at": 0.3, "duration": 0.5, "fill": {"W": "#ef476f"}},
             {"at": 0.9, "fill": {"E": "#ffd166"}, "opacity": {"N": 0.3}, "duration": 0.4},
             {"at": 1.5, "duration": 0, "fill": {"W": "#06d6a0"}}]
    return comp([
        bg("#0b132b"),
        lay("regions", [tr(x=0.5, y=0.5)], shapes=shapes, steps=steps, fill="#3a506b",
            stroke_color="#e0fbfc", stroke_width=0.002),
        lay("route", [tr(x=0.5, y=0.5)], points=[[-8, 45], [5, 44], [16, 53]], bounds=[-12, 38, 20, 58],
            projection="mercator", draw_duration=1.0, marker="dot", line_color="#ffffff"),
    ], duration=2.0)


def regions_world(media):
    steps = [{"at": 0.2 + 0.2 * i, "duration": 0.3, "fill": {k: c}} for i, (k, c) in enumerate(
        [("BRA", "#06d6a0"), ("NGA", "#ffd166"), ("IND", "#ef476f"), ("JPN", "#118ab2"), ("CHN", "#f78c6b")])]
    return comp([
        bg("#0b132b"),
        lay("regions", [tr(x=0.5, y=0.5, scale=kf((0, 1, "easeInOutCubic"), (1.6, 3.2, None)),
                           anchor=kf((0, [0.5, 0.5], "easeInOutCubic"), (1.6, [0.82, 0.33], None)))],
            shapes=geodata.countries([-180, -90, 180, 90]), steps=steps, fill="#3a506b",
            stroke_color="#e0fbfc", stroke_width=0.002),
    ], duration=2.0)


SCENES = {
    "lf_chart_steps": Scene(chart_steps, [0.2, 0.7, 1.1, 1.5, 1.9], "text"),
    "lf_regions": Scene(regions, [0.2, 0.55, 1.1, 1.6], "geometry"),
    "lf_regions_world": Scene(regions_world, [0.0, 0.9, 1.9], "text"),
    "e_chart_bars": Scene(chart_bars, [0.3, 0.8, 1.9], "text"),
    "e_chart_kinds": Scene(chart_kinds, [0.4, 1.4], "text"),
    "e_chart_more": Scene(chart_more, [0.5, 1.0, 1.9], "text"),
    "e_chart_highlight": Scene(chart_highlight, [0.3, 0.55, 1.4], "text"),
    "e_counter": Scene(counters, [0.0, 0.5, 0.95, 1.9], "text"),
    "e_counter_board": Scene(counter_board, [0.0, 0.3, 0.62, 0.87, 1.9], "text"),
    "e_counter_flap_fill": Scene(counter_flap_fill, [0.3, 0.62, 1.1, 1.9], "text"),
    "e_cursor": Scene(cursor, [0.0, 0.4, 0.75, 1.25, 1.9], "geometry"),
    "e_callout": Scene(callouts, [0.25, 0.6, 1.0, 1.9], "text"),
    "e_spotlight": Scene(spotlight, [0.2, 0.6, 1.4], "text"),
    "e_device": Scene(devices, [0.5], "text"),
    "e_device_tilt": Scene(device_tilt, [0.2, 0.8], "geometry"),
    "e_route": Scene(route, [0.4, 0.9, 1.9], "text"),
}

PARITY = {
    "chart_bars": ([0.3, 0.8, 1.6, 2.9], "text"),
    "counter": ([0.3, 1.0, 2.9], "text"),
    "counter_chart_extras": ([0.4, 1.0, 1.6, 2.9], "text"),
    "cursor_callout": ([1.8, 2.6], "text"),
    "device_mockup": ([0.3, 1.0, 1.9], "text"),
    "route_map": ([0.5, 1.2, 2.9], "text"),
}
