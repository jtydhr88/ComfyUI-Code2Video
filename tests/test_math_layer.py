import json

import numpy as np
import pytest

from code2video.schema.build import layer
from tests.shapes_text_fixtures import H, box, comp_of, errors, ink, shots, tr

BOTH_BACKENDS = True

FORMULAS = [r"\frac{a}{b} + \frac{1}{1+\frac{1}{x}}", r"\sqrt[3]{x^2+y^2}", r"\sum_{n=1}^{\infty} \frac{1}{n^2} = \frac{\pi^2}{6}",
            r"\int_0^1 x^2\,dx", r"\oint_C \mathbf{F}\cdot d\mathbf{r}", r"\lim_{h\to 0} \frac{f(x+h)-f(x)}{h}",
            r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}", r"\begin{bmatrix} 1 & 0 \\ 0 & 1 \end{bmatrix}",
            r"\begin{vmatrix} a & b \\ c & d \end{vmatrix}", r"\begin{aligned} (a+b)^2 &= a^2 + 2ab + b^2 \\ &\ge 4ab \end{aligned}",
            r"f(x) = \begin{cases} x^2 & x \ge 0 \\ -x & x < 0 \end{cases}", r"\alpha\beta\Gamma\Omega",
            r"\hat{x} \bar{y} \vec{v} \dot{x} \tilde{n} \overline{AB}", r"\binom{n}{k}", r"\mathbb{R}^n \mathcal{L}",
            r"\left( \frac{x}{2} \right)^n", r"\nabla \times \mathbf{B} = \mu_0 \frac{\partial \mathbf{E}}{\partial t}",
            r"\boxed{E=mc^2}", r"\cancel{x}", r"\text{area} = \pi r^2"]


@pytest.mark.neutral
def test_math_typesets_the_usual_formulas():
    from code2video.maths import typeset
    for f in FORMULAS:
        m = typeset(f)
        assert m["w"] > 0.3 and m["h"] > 0.3 and m["parts"] and not m["skipped"], f
    frac, flat = typeset(r"\frac{a}{b}"), typeset("a/b")
    assert frac["h"] > 1.3 * flat["h"] and frac["w"] < flat["w"]
    m = typeset(r"\class{lhs}{a^2} + \textcolor{#ff0000}{b^2} = c^2")
    assert [(q["class"], q["color"]) for q in m["parts"]] == [("lhs", None), (None, None), (None, "#ff0000"), (None, None)]
    s = lambda **p: layer("shape", {"shape": "math", **p})  # noqa: E731
    assert any("needs a formula" in e for e in errors(comp_of(s())))
    assert any("does not typeset" in e for e in errors(comp_of(s(text=r"\frac{a}{"))))
    assert errors(comp_of(s(text=r"\frac{a}{b}"))) == []


def test_math_draws_colours_parts_and_draw_on():
    eq = r"\class{l}{x^2} + \textcolor{#ff0000}{y^2} = 1"
    m = lambda **p: layer("shape", {"shape": "math", "text": eq, "font_size": 0.25, "fill": "#ffffff", **p},  # noqa: E731
                          chain=[tr(x=0.5, y=0.5)])
    full = shots(comp_of(m()), [0])[0]
    red = (full[..., 0] > 150) & (full[..., 1] < 80)
    white = full.min(-1) > 150
    assert red.sum() > 100 and white.sum() > 300
    assert box(red)[0] > box(white)[0] and box(red)[2] < box(white)[2], "the coloured term sits inside the formula"
    lhs = ink(shots(comp_of(m(part="l")), [0])[0])
    rest = ink(shots(comp_of(m(part="rest")), [0])[0])
    assert lhs.sum() > 50 and rest.sum() > lhs.sum() and box(lhs)[2] < box(rest)[2]
    assert (lhs & rest).sum() < 0.05 * lhs.sum(), "a part and the rest do not overlap"
    one = shots(comp_of(m(text=r"\class{r}{\textcolor{#ff0000}{y^2}} = 1", part="r")), [0])[0]
    assert ((one[..., 0] > 150) & (one[..., 1] < 80)).sum() > 100, "a part with one colour keeps it"
    half = shots(comp_of(m(fill="", stroke_width=0.004, stroke_color="#ffffff", trim_end=0.4)), [0])[0]
    xs = np.nonzero(ink(half).any(0))[0]
    assert xs.max() < box(white)[0] + 0.6 * (box(white)[2] - box(white)[0]), "the outline is drawn left to right"


def test_math_layer_draws_by_hand_dashed_and_tapered():
    from code2video.catalogue import _comfy_on_path
    _comfy_on_path()
    from code2video.nodes.layers import MathLayer, ShapeLayer
    widgets = lambda n: {i.id: i.default for i in n.define_schema().inputs}  # noqa: E731
    shape, maths = widgets(ShapeLayer), widgets(MathLayer)
    box_or_text = {"shape", "width", "height", "radius", "sides", "points", "inner_radius", "path", "text", "font", "weight",
                   "letter_spacing"}
    assert set(shape) - set(maths) == box_or_text
    assert {k: maths[k] for k in shape if k in maths and k != "font_size"} == \
           {k: shape[k] for k in shape if k in maths and k != "font_size"}
    line = {"fill": "", "stroke_width": 0.006, "stroke_color": "#ffd166"}
    cases = [({"fill": "#ffffff"}, {"fill_style": "hatch", "hatch_gap": 0.01, "hatch_angle": 20.0, "hatch_width": 0.003}),
             (line, {"stroke_style": "chalk", "seed": 3, "boil": 4.0}),
             (line, {"dash": [0.02, 0.01], "dash_offset": 0.01}),
             (line, {"taper_start": 0.1, "taper_end": 0.2, "taper_profile": [[0.5, 2.0]]}),
             ({**line, "trim_end": 0.5}, {"trim_offset": 0.3})]
    node = lambda p: MathLayer.execute("a + b = c", 0.18, **{  # noqa: E731
        k: json.dumps(v) if isinstance(v, list) else v for k, v in p.items()}).args[0]
    direct = lambda p: layer("shape", {"shape": "math", "text": "a + b = c", "font_size": 0.18, **p})  # noqa: E731
    rows = lambda make: [{**x, "chain": [tr(x=0.5, y=0.1 + 0.2 * i)]} for i, x in enumerate(make)]  # noqa: E731
    plain, styled, params = (shots(comp_of(*rows(ls)), [0.3])[0] for ls in (
        [node(b) for b, _ in cases], [node({**b, **k}) for b, k in cases], [direct({**b, **k}) for b, k in cases]))
    assert np.array_equal(styled, params)
    for i, (_, k) in enumerate(cases):
        row = slice(i * H // 5, (i + 1) * H // 5)
        assert (np.abs(styled[row] - plain[row]).max(-1) > 40).sum() > 50, k


@pytest.mark.neutral
@pytest.mark.parametrize("latex,why", [
    (r"\frac{a}{", "a { is not closed"), (r"a}", "a } has no {"), (r"\foo x + \bet", r"unknown command \foo, \bet"),
    (r"\frac", r"\frac needs two arguments"), (r"\left( a", r"\left and \right"), (r"\begin{matrix} a", r"no matching \end"),
    (r"a^b^c", "two superscripts"), (r"a_", "nothing follows"),
])
def test_math_errors_name_the_reason(latex, why):
    errs = errors(comp_of(layer("shape", {"shape": "math", "text": latex})))
    assert len(errs) == 1 and "does not typeset: " in errs[0] and why in errs[0], errs
    assert errors(comp_of(layer("shape", {"shape": "math", "text": r"\{a \setminus b\} \backslash \text{x}"}))) == []


@pytest.mark.neutral
def test_math_names_the_command_that_lacks_an_argument():
    from latex2mathml import commands as C
    from code2video import maths

    def reason(latex):
        errs = errors(comp_of(layer("shape", {"shape": "math", "text": latex})))
        assert len(errs) == 1 and "does not typeset: " in errs[0], (latex, errs)
        return errs[0].partition("does not typeset: ")[2]
    for latex, why in ((r"\frac{a}", r"\frac needs two arguments, one given"), (r"\binom{n}", r"\binom needs two arguments, one given"),
                       (r"\overset{a}", r"\overset needs two"), (r"\limits", r"\limits needs a _ or ^"), (r"\text", r"\text needs an argument"),
                       (r"\left", r"\left needs a delimiter"), (r"\left( a \right", r"\right needs a delimiter"), (r"\frac{a_}{b}", "nothing follows"),
                       (r"\sqrt{\frac{a}}", r"\frac needs two"), (r"\left( \frac{a} \right)", r"\frac needs two"), (r"\verb", r"\verb needs"),
                       (r"\begin", r"\begin needs the name"), (r"\begin{cases}", r"no matching \end"), (r"\begin{matrix}\end{matrix}", "no cells"),
                       (r"\begin{matrix} a & \hat \\ b & c \end{matrix}", r"\hat needs an argument"), (r"\text{}", "is empty"), (r"a & b", "outside a matrix"),
                       (r"\pmod{n}^2", "needs {} round it"), (r"\hspace{}", r"\hspace has an empty width")):
        assert why in reason(latex), latex
    for t in {*maths._BARE, *maths._ARGS, *maths._DEFINITIONS} - {"_", "^", C.NOT, C.VERB, C.TAGSTAR, C.ROOT, C.GENFRAC, C.ABOVEWITHDELIMS,
                                                                      C.ATOPWITHDELIMS}:
        for k in range(maths._DEFINITIONS.get(t) or maths._BARE.get(t, 0) + maths._ARGS.get(t, 0)):
            for frame in ("%s", r"\frac{%s}{b}", r"\left( %s \right)"):
                assert reason(frame % (t + "{a}" * k)).startswith(t + " needs "), (frame, t, k)
    whole = (r"\frac12", r"\frac\pi2", r"\sqrt[3]{x}", r"\hat\alpha", r"x^\frac12", r"\mathopen]0,1\mathclose[", r"\left{ x \right}", r"\left. x \right|",
             r"\sum\limits_a^b", r"\xrightarrow[a]{b}", r"\root 3 \of x", r"\newcommand{\h}[1]{\frac{#1}{2}} \h{a}", r"\pmatrix{a & b \cr c & d}",
             r"\genfrac(){0pt}{1}{a}{b}", r"\frac{\text{\{a\}}}{b}", r"\color{red}{x}", r"{a \over b}", r"\bigl( x \bigr)", r"\not=", r"\verb|x|")
    assert errors(comp_of(*(layer("shape", {"shape": "math", "text": f}) for f in whole))) == []
