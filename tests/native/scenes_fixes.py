from __future__ import annotations

from tests.native.scenes import Scene, anim, bg, comp, enter, kf, shape, text, tr


def anim_axes(media):
    ta = {"v": 1, "kind": "textAnimator", "params": {"split": "char", "preset": "none", "mode": "in", "duration": 0.6,
                                                    "stagger": 0.08, "properties": {"x": [3, 0], "y": [-1, 0],
                                                                                    "opacity": [0, 1]}}}
    return comp([
        bg("#101828"),
        shape([tr(x=0.25, y=0.3), anim("scale_x", kf((0, 0.2, None), (1, 1.5, "easeInOutCubic")))],
              shape="rect", width=0.2, height=0.15, fill="#ff6b6b"),
        shape([tr(x=0.6, y=0.3, scale=[1.5, 1]), anim("scale_y", kf((0, 0.3, None), (1, 1.2, None))),
               anim("anchor_y", kf((0, 0.5, None), (1, 0.0, None)))],
              shape="ellipse", width=0.15, height=0.15, fill="#4ecdc4"),
        text("Axis names", [tr(x=0.5, y=0.75), ta], font="Inter", size=0.12, weight=700, color="#ffffff"),
    ], duration=1.5)


def group_wipe(media):
    def title(x, y, word):
        return [text(word, [tr(x=x, y=y)], font="Inter", size=0.09, weight=800, color="#ffffff"),
                shape([tr(x=x, y=y + 0.08)], shape="rect", width=0.2, height=0.012, fill="#ffd166")]
    return comp([
        bg("#1d3557"),
        {"v": 1, "kind": "group", "params": {}, "start": 0.2, "children": title(0.3, 0.35, "TITLE"),
         "chain": [enter("wipeRight", 1.0, easing="linear")]},
        {"v": 1, "kind": "group", "params": {}, "start": 0.2, "children": [
            {"v": 1, "kind": "group", "params": {}, "children": title(0.72, 0.62, "NESTED"),
             "chain": [tr(rotation=-8)]}], "chain": [enter("wipeUp", 1.0, easing="linear")]},
    ], duration=1.5)


def counter_reached(media):
    def counter(y, frm, to, **p):
        return {"v": 1, "kind": "counter", "params": {"from": frm, "to": to, "count_duration": 10.0, "easing": "linear",
                                                      "prefix": "00:", "digits": 2, "size": 0.14, "font": "Inter",
                                                      **p}, "chain": [tr(x=0.5, y=y)]}
    return comp([bg("#111111"), counter(0.2, 0, 10, rounding="reached"), counter(0.5, 10, 0, rounding="reached"),
                 counter(0.8, 0, 10, decimals=1, rounding="reached")], duration=10.0)


def radial_fade(media):
    def glow(x, y, end, **g):
        return shape([tr(x=x, y=y)], shape="ellipse", width=0.4, height=0.6,
                     fill={"type": "radial", "stops": [[0, "#ffd166"], [0.4, "#ff6b6b"], [1, end]], **g})
    return comp([bg("#1d3557"), glow(0.28, 0.5, "transparent", size="closest-side"),
                 glow(0.72, 0.5, "rgba(255,107,107,0)", cx=0.4, size="closest-side"),
                 shape([tr(x=0.5, y=0.15)], shape="rect", width=0.5, height=0.15,
                       fill={"type": "linear", "angle": 90, "stops": [[0, "#ffffff"], [1, "transparent"]]})],
                duration=1.0)


SCENES = {
    "fix_anim_axes": Scene(anim_axes, [0.0, 0.35, 0.7, 1.2], "text"),
    "fix_group_wipe": Scene(group_wipe, [0.3, 0.5, 0.7, 0.9, 1.3], "text"),
    "fix_counter_reached": Scene(counter_reached, [0.0, 4.5, 9.5, 9.99], "text"),
    "fix_radial_fade": Scene(radial_fade, [0.0], "geometry"),
}
