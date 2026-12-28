import numpy as np
import pytest

from tests.native import harness as Hn
from tests.native.scenes import SCENES, bg, comp, media_dir, resolver_for, shape, tr
from tests.native.scenes_data import IMG, Q, lay

pytestmark = pytest.mark.native_only


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    media_dir(root)
    return root


def session(c, media=None):
    from code2video.render import prepare
    from code2video.render.native import NativeSession
    from code2video.render.native.thread import call
    s = call(NativeSession, prepare(c, resolver=resolver_for(media) if media else None))
    return s, (lambda f: call(s.frame, f))


def states(s, frame):
    from code2video.render.native.evaluate import evaluate_frame
    from code2video.render.native.thread import call
    return call(lambda: evaluate_frame(s, s.roots, frame))


@pytest.mark.parametrize("name", ["e_chart_more", "e_chart_highlight", "e_counter", "e_cursor", "e_callout",
                                  "e_device_tilt", "e_route"])
def test_order_independent(name, media):
    s, render = session(SCENES[name].build(media), media)
    n = s.frames
    picks = sorted({0, n // 5, n // 3, n // 2, (2 * n) // 3, n - 1})
    assert Hn.order_independent(render, picks, lambda: session(SCENES[name].build(media), media)[1]) == []


def test_holds_do_not_flicker_and_static_chart_stays():
    c = comp([bg("#101418"),
              lay("chart", [tr(x=0.3, y=0.5)], chart="bar", data=Q, width=0.5, height=0.7, entrance_duration=0.5,
                  font="Inter"),
              lay("counter", [tr(x=0.8, y=0.3)], **{"from": 0, "to": 250}, count_duration=0.5, style="roll",
                  font="Inter", size=0.1),
              lay("cursor", path=[[0, 0.7, 0.6], [1.0, 0.9, 0.9]], size=0.06)], duration=1.0)
    _, render = session(c)
    hold = [render(f) for f in range(18, 30)]
    assert Hn.flicker([h[:, :400] for h in hold]) == 0, "chart and counter hold after their 0.5 s entrance"
    frames = [render(f) for f in range(18, 30, 3)]
    assert Hn.static_region_changes(frames, (0, 0, 400, 360)) == 0
    assert Hn.flicker(hold) > 0, "the cursor moves meanwhile"


@pytest.mark.parametrize("v, p, want", [
    (1234567.891, {"decimals": 2, "locale": "de-DE"}, "1.234.567,89"),
    (1234.5, {"decimals": 1, "locale": "es-ES"}, "1234,5"),
    (12345.5, {"decimals": 1, "locale": "es-ES"}, "12.345,5"),
    (-1234567.5, {"locale": "en-IN"}, "-12,34,568"),
    (1234567.5, {"decimals": 1, "locale": "fr-FR"}, "1\u202f234\u202f567,5"),
    (-42.5, {"decimals": 1, "locale": "sv-SE"}, "\u221242,5"),
    (1234.5, {"decimals": 1, "locale": "ar-EG"}, "\u0661\u066c\u0662\u0663\u0664\u066b\u0665"),
    (1.005, {"decimals": 2, "locale": "en-US"}, "1.01"),
    (1.005, {"decimals": 2}, "1.00"),
    (-0.001, {"decimals": 2}, "0.00"),
    (1234567.25, {"decimals": 1, "separator": " ", "decimal_mark": ",", "prefix": "$", "suffix": "k"}, "$1 234 567,3"
     "k"),
    (987654, {"separator": ""}, "987654"),
])
def test_number_format_matches_intl_and_to_fixed(v, p, want):
    from code2video.render.native.kinds.datadraw import format_number
    assert format_number(v, {"separator": ",", "decimal_mark": ".", **p}) == want


def test_counter_digits_and_odometer():
    from code2video.render.native.kinds.counter import digit_pos, plain_text
    assert plain_text(7, {"digits": 3, "separator": ",", "decimal_mark": "."}) == "007"
    assert plain_text(-7.25, {"digits": 2, "decimals": 1, "separator": ",", "decimal_mark": ".",
                              "prefix": "$"}) == "$-07.3"
    assert plain_text(5, {"digits": 2, "separator": ",", "decimal_mark": ".", "prefix": "00:"}) == "00:05"
    assert digit_pos(129.5, 0, 1) == pytest.approx(9.5)
    assert digit_pos(129.5, 1, 1) == pytest.approx(2.5), "tens roll with the carry over the last unit"
    assert digit_pos(129.5, 1, 0.3) == 2.0, "roll_time 0.3: the tens wait for the last 30 % of the step"
    assert digit_pos(199.9, 2, 1) == pytest.approx(1.9)


def test_chart_publishes_anchors():
    c = comp([bg("#000000"), lay("chart", [tr(x=0.5, y=0.5)], chart="bar", data=Q, width=0.8, height=0.8,
                                 highlight=2, highlight_series=1, highlight_at=0, font="Inter")], duration=1.0)
    s, _ = session(c)
    st = states(s, 29)[1].st
    a = st.anchors
    assert {"bar0_0", "bar1_3", "tip1_2", "tooltip"} <= set(a)
    bar, tip = a["bar1_2"], a["tip1_2"]
    assert tip["y"] == pytest.approx(bar["y"] - bar["h"] / 2, abs=0.01), "the tip sits on the bar top"
    assert a["tooltip"]["y"] < tip["y"] and a["tooltip"]["w"] > 0
    assert a["bar1_3"]["h"] > a["bar0_3"]["h"] > 0
    line = comp([lay("chart", chart="line", data=Q, width=0.8, height=0.8)], duration=1.0)
    s, _ = session(line)
    assert {"point0_0", "point1_3", "tip0_1"} <= set(states(s, 29)[0].st.anchors)


def test_device_children_get_the_screen_as_canvas():
    from code2video.render.native.kinds.device import geometry_of
    kid = shape([tr(x=0.5, y=0.5)], shape="rect", width=1, height=1, fill="#ff0000")
    c = comp([bg("#ffffff"), lay("device", [tr(x=0.5, y=0.5)], device="tablet", width=0.4, shadow=0, children=[kid])],
             duration=0.5)
    s, render = session(c)
    g = geometry_of({"device": "tablet", "width": 0.4, "screen_aspect": 0}, 640, 360)
    node = s.roots[1].children[0]
    assert (node.scope.W, node.scope.H) == (round(g["screen"]["w"]), round(g["screen"]["h"]))
    img = render(0).astype(int)
    red = (img[..., 0] > 200) & (img[..., 1] < 60)
    ys, xs = np.nonzero(red)
    sx0 = 320 - g["w"] / 2 + g["screen"]["x"]
    assert abs(xs.min() - sx0) <= 1.5 and abs(xs.max() + 1 - (sx0 + g["screen"]["w"])) <= 1.5, (xs.min(), xs.max())
    assert np.ptp(ys) + 1 == pytest.approx(g["screen"]["h"], abs=2)


def test_callout_shows_children_only_in_the_lens():
    kid = shape([tr(x=0.5, y=0.5)], shape="rect", width=0.1, height=0.1, fill="#ff0000")

    def red(style):
        c = comp([bg("#000000"), lay("callout", style=style, target=[0.5, 0.5], elbow=[0.75, 0.5], lens_size=0.2,
                                     zoom=2, text="", fill="", children=[kid])], duration=2.0)
        img = session(c)[1](30).astype(int)
        return (img[..., 0] > 200) & (img[..., 1] < 60)
    assert not red("line").any()
    m = red("lens")
    ys, xs = np.nonzero(m)
    assert abs(xs.mean() - 0.75 * 640) < 1 and abs(ys.mean() - 180) < 1, "the target is shown at the lens centre"
    assert np.ptp(xs) + 1 == pytest.approx(0.1 * 640 * 2, abs=2), "magnified by zoom"


def test_cursor_path_overshoot_and_clicks():
    from code2video.render.native.kinds.annotate import clicks_of, cursor_at
    p = {"path": [[0, 0.1, 0.1], [1, [0.5, 0.5]], {"t": 2, "at": [0.9, 0.1]}], "easing": "linear", "overshoot": 0,
         "clicks": [0.5, {"t": 2, "x": 0.2}]}
    assert cursor_at(p, -1) == (0.1, 0.1) and cursor_at(p, 0.5) == pytest.approx((0.3, 0.3))
    assert cursor_at(p, 5) == (0.9, 0.1)
    over = max(cursor_at({**p, "overshoot": 1}, t / 100)[0] for t in range(0, 100))
    assert over > 0.5, "runs past the waypoint"
    assert clicks_of(p) == [{"t": 0.5, "x": pytest.approx(0.3), "y": pytest.approx(0.3)},
                            {"t": 2, "x": 0.2, "y": 0.1}]


def test_route_head_follows_progress(media):
    def head(progress):
        c = comp([lay("route", points=[[-10, 40], [10, 40]], bounds=[-20, 30, 20, 50], progress=progress,
                      smooth=False, map=IMG)], duration=0.5)
        s, _ = session(c, media)
        return states(s, 0)[0].st.anchors["head"]
    assert head(0)["x"] == pytest.approx(160) and head(0.5)["x"] == pytest.approx(320)
    assert head(1)["x"] == pytest.approx(480) and head(1)["angle"] == pytest.approx(0)


@pytest.mark.parametrize("given, share", [({}, 1.0), ({"max": 800}, 0.5), ({"min": 200, "max": 600}, 0.5)])
def test_race_bars_follow_the_given_axis(given, share):
    data = {"labels": ["a", "b"], "series": [{"name": "A", "values": [400, 400]}, {"name": "B", "values": [250, 250]}]}
    c = comp([lay("chart", chart="race", data=data, width=1, height=1, values=False, labels=False, axis=False, bar_radius=0,
                  colors=["#ff0000", "#0000ff"], entrance="none", period_position="none", **given)], w=640, h=360, duration=2)
    _, frame = session(c)
    red = (frame(0)[..., 0] > 200).any(0).nonzero()[0]
    assert (red.max() - red.min() + 1) / 616 == pytest.approx(share, abs=0.03)


@pytest.mark.parametrize("elbow, ring, source_ring", [([0.5, 0.5], False, False), ([0.5, 0.5], True, False),
                                                      ([0.8, 0.5], False, False), ([0.8, 0.5], True, True)])
def test_the_lens_marks_its_source_only_when_asked_and_never_over_the_picture(elbow, ring, source_ring):
    c = comp([bg("#000000"), lay("callout", style="lens", target=[0.5, 0.5], elbow=elbow, text="", lens_size=0.3, zoom=2, fill="",
                                 line_color="#ffffff", line_width=0.01, ring=ring, children=[shape(shape="rect", width=0.001, height=0.001, fill="#000000")])],
             w=640, h=360, duration=3)
    _, frame = session(c)
    img = frame(80)
    assert bool(img[180 - 54 - 4:180 - 54 + 5, 320].max() > 100) == source_ring


@pytest.mark.parametrize("backend", ["native", pytest.param("chrome", marks=pytest.mark.chrome_only)])
def test_the_source_ring_stops_at_a_lens_that_partly_covers_it(backend):
    from code2video.render import render_frames
    c = comp([bg("#000000"), lay("callout", style="lens", target=[0.4, 0.5], elbow=[0.5, 0.5], text="", lens_size=0.2, zoom=2, fill="",
                                 line_color="#ffffff", line_width=0.01, ring=True, children=[shape(shape="rect", width=0.001, height=0.001, fill="#000000")])],
             w=640, h=360, duration=3)
    img = render_frames(c, [2.5], backend=backend).images[0][..., 0]
    assert img[180, 256 - 36 - 3:256 - 36 + 4].max() > 150 and img[180 - 36 - 3:180 - 36 + 4, 256].max() > 150
    assert img[180, 256 + 36 - 4:256 + 36 + 5].max() < 30
