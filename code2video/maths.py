from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from functools import lru_cache

import ziamath as zm
from latex2mathml import commands as C
from latex2mathml.tokenizer import tokenize
from ziamath.tex import tex2mml
from ziamath.zmath import apply_mstyle, denamespace

SIZE = 100.0
_NUM = re.compile(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?")

_WHY = {
    "NumeratorNotFoundError": "a fraction has no numerator",
    "DenominatorNotFoundError": "a fraction has no denominator",
    "ExtraLeftOrMissingRightError": "\\left and \\right do not pair up",
    "MissingSuperScriptOrSubscriptError": "nothing follows a ^ or _",
    "DoubleSubscriptsError": "two subscripts on one term, group them with {}",
    "DoubleSuperscriptsError": "two superscripts on one term, group them with {}",
    "NoAvailableTokensError": "a command has no argument after it",
    "StopIteration": "a command has no argument after it",
    "InvalidStyleForGenfracError": "\\genfrac is written \\genfrac(){0pt}{1}{a}{b}: two bare delimiters, a line width, a style from 0 to 3",
    "MissingEndError": "a \\begin has no matching \\end",
    "InvalidAlignmentError": "a column alignment is not l, c or r",
    "InvalidWidthError": "the first argument of \\skew is not a whole number",
    "LimitsMustFollowMathOperatorError": "\\limits does not follow an operator",
    "ParseError": "an & stands outside a matrix, an & or < is inside \\text, or \\unicode has no hex code",
}
_TEXT = {C.CLAP, C.FBOX, C.LLAP, C.RLAP, *(c for c, (tag, _) in C.CONVERSION_MAP.items() if tag == "mtext")}
_DELIMITED = {C.MIDDLE, *C.BIG, *C.BIG_OPEN_CLOSE}
_OPTIONAL = {C.SQRT, C.SMASH, *C.EXTENSIBLE_ARROWS}
_DEFINITIONS = {C.NEWCOMMAND: 2, C.DEF: 2, C.DECLAREMATHOPERATOR: 2, C.NEWENVIRONMENT: 3}
_BARE = {C.COLOR: 1, C.TEXTCOLOR: 1, C.CLASS: 1, C.STYLE: 1, C.HREF: 1, C.GENFRAC: 2, C.ABOVEWITHDELIMS: 2, C.ATOPWITHDELIMS: 2,
         **dict.fromkeys(_TEXT | _DELIMITED, 1)}
_ARGS = {**dict.fromkeys((*C.COMMANDS_WITH_ONE_PARAMETER, *C.LOCAL_FONTS, *_OPTIONAL, C.SUBSCRIPT, C.SUPERSCRIPT, C.HSKIP, C.HSPACE,
                          C.KERN, C.MKERN, C.MSKIP, C.MSPACE, C.LEFTROOT, C.UPROOT, C.NOT, C.ROOT, C.TEXTCOLOR, C.CLASS, C.STYLE,
                          C.HREF, C.ABOVE, C.ABOVEWITHDELIMS, C.OPERATORNAME, C.OPERATORNAMEWITHLIMITS), 1),
         **dict.fromkeys((*C.COMMANDS_WITH_TWO_PARAMETERS, C.RULE, C.RAISE, C.LOWER, C.MOVELEFT, C.MOVERIGHT, C.COLORBOX, C.SKEW), 2),
         C.FCOLORBOX: 3, C.SIDESET: 3, C.MATHCHOICE: 4, C.GENFRAC: 4}
_FOLLOWED = {C.COLOR, C.OVER, C.ATOP, C.CHOOSE, C.ABOVE, C.BRACE, C.BRACK, C.ABOVEWITHDELIMS, C.ATOPWITHDELIMS, *C.MATRICES}
_COUNT = ("none", "one", "two", "three", "four", "five", "six")
_PARTS = {"mfrac": 2, "msub": 2, "msup": 2, "msubsup": 3, "mover": 2, "munder": 2, "munderover": 3, "mroot": 2}
_WIDTHS = {C.HSKIP, C.HSPACE, C.KERN, C.MKERN, C.MSKIP, C.MSPACE, C.RULE, C.RAISE, C.LOWER, C.MOVELEFT, C.MOVERIGHT, C.ABOVE,
           C.ABOVEWITHDELIMS}
_BREAKS = ("&", C.DOUBLEBACKSLASH, C.SUBSCRIPT, C.SUPERSCRIPT)


def _missing(command: str, given: int, wanted: int) -> ValueError:
    if command in "_^":
        return ValueError("nothing follows a ^ or _")
    if command in _DELIMITED or command in (C.LEFT, C.RIGHT):
        return ValueError(f"{command} needs a delimiter after it, such as ( or |")
    if wanted == 1:
        return ValueError(f"{command} needs an argument")
    return ValueError(f"{command} needs {_COUNT[wanted]} arguments, {_COUNT[given]} given")


def _run(toks: list, i: int, stop: str | None) -> int:
    while i < len(toks) and toks[i] != stop:
        i = _item(toks, i, stop)
    return i


def _define(toks: list, i: int, t: str) -> int:
    for k in range(_DEFINITIONS[t]):
        while k and i < len(toks) and (toks[i] not in C.BRACES if t == C.DEF else toks[i] == C.OPENING_BRACKET):
            i = i + 1 if t == C.DEF else _run(toks, i, C.CLOSING_BRACKET) + 1
        if i >= len(toks) or toks[i] in (C.CLOSING_BRACE, C.RIGHT, *_BREAKS):
            raise _missing(t, k, _DEFINITIONS[t])
        depth = 0
        while i < len(toks):
            depth += (toks[i] == C.OPENING_BRACE) - (toks[i] == C.CLOSING_BRACE)
            i += 1
            if not depth:
                break
    return i


def _item(toks: list, i: int, stop: str | None) -> int:
    t, n = toks[i], len(toks)
    i += 1

    def ends(*more):
        return i >= n or toks[i] in (C.CLOSING_BRACE, C.RIGHT, *more) or toks[i].startswith(C.END + "{")

    if t == C.OPENING_BRACE:
        return _run(toks, i, C.CLOSING_BRACE) + 1
    if t in (C.BEGIN, C.END):
        raise ValueError(f"{t} needs the name of an environment, as {t}{{matrix}}")
    if t == C.LIMITS and (i >= n or toks[i] not in (C.SUBSCRIPT, C.SUPERSCRIPT)):
        raise ValueError(r"\limits needs a _ or ^ after it")
    if t in _DEFINITIONS:
        return _define(toks, i, t)
    if t == C.LEFT:
        if ends():
            raise _missing(t, 0, 1)
        opened = toks[i]
        i = _run(toks, i + 1, C.RIGHT) + 1
        if i > n:
            raise ValueError(_WHY["ExtraLeftOrMissingRightError"])
        if ends() and not (i < n and opened == C.OPENING_BRACE and toks[i] == C.CLOSING_BRACE):
            raise _missing(C.RIGHT, 0, 1)
        return i + 1
    if t in _OPTIONAL and i < n and toks[i] == C.OPENING_BRACKET:
        i = _run(toks, i + 1, C.CLOSING_BRACKET) + 1
    if t == C.ROOT:
        i = _run(toks, i, r"\of") + 1
        if i > n:
            raise ValueError(r"\root needs \of, as \root 3 \of x")
    if t == C.NOT and i >= n:
        return i
    if t == C.GENFRAC and i < n and toks[i] == C.OPENING_BRACE:
        raise ValueError(_WHY["InvalidStyleForGenfracError"])
    bare = _BARE.get(t, 0)
    wanted = bare + _ARGS.get(t, 0)
    for k in range(wanted):
        if ends(*((stop, *_BREAKS) if k >= bare else (stop,) if t in _TEXT else
                  () if t in _DELIMITED else _BREAKS)):
            raise _missing(t, k, wanted)
        if t in _WIDTHS and (k == bare or t == C.RULE) and toks[i:i + 2] == [C.OPENING_BRACE, C.CLOSING_BRACE]:
            raise ValueError(f"{t} has an empty width")
        if k >= bare:
            i = _item(toks, i, stop)
        elif t in _TEXT and C.OPENING_BRACE in toks[i] and toks[i + 1:i + 2] == [C.CLOSING_BRACE]:
            i += 2
        else:
            i += 1
    if t in _FOLLOWED and i >= n:
        raise ValueError(f"nothing follows {t}")
    if t.startswith(C.BEGIN) and i >= n:
        raise ValueError(_WHY["MissingEndError"])
    return i


def _check_parts(mml: ET.Element) -> None:
    for e in mml.iter():
        n = _PARTS.get(e.tag, len(e))
        if len(e) < n:
            raise ValueError("a fraction, root, script or accent is missing a part")
        if len(e) > n and e.tag != "mroot":
            raise ValueError(r"a term made of several parts needs {} round it, as {\pmod{n}}^2")
        if e.tag == "mtable" and not len(e):
            raise ValueError("a matrix has no cells")
        if e.tag == "mtext" and not e.text:
            raise ValueError(r"a \text or \mbox is empty")
        if any(r.strip() and ":" not in r for r in e.attrib.get("style", "").split(";")):
            raise ValueError(r"the first argument of \style is not CSS, as \style{color:red}{x}")


def _mathml(latex: str) -> ET.Element:
    depth = 0
    for c in re.sub(r"\\.", "", latex, flags=re.S):
        depth += (c == "{") - (c == "}")
        if depth < 0:
            raise ValueError("a } has no { before it")
    if depth:
        raise ValueError("a { is not closed")
    if re.search(r"\\verb(?!([^a-zA-Z]).+?\1)", latex):
        raise ValueError(r"\verb needs its text between two equal marks, as \verb|x|")
    toks = list(tokenize(latex))
    if not toks:
        raise ValueError("the formula is empty")
    _run(toks, 0, None)
    try:
        mml = denamespace(ET.fromstring(tex2mml(latex)))
    except Exception as e:
        raise ValueError(_WHY.get(type(e).__name__, "an argument is empty or not of the kind its command takes")) from e
    unknown = [e.text for e in mml.iter("mi") if re.match(r"\\[a-zA-Z]", e.text or "")]
    if unknown:
        raise ValueError("unknown command " + ", ".join(dict.fromkeys(unknown)))
    mml = apply_mstyle(mml)
    _check_parts(mml)
    return mml


def _mark(e: ET.Element, color, cls, keys: list) -> None:
    color = e.attrib.get("mathcolor", color)
    cls = e.attrib.get("class", cls)
    k = (color, cls)
    if k not in keys:
        keys.append(k)
    e.attrib["mathcolor"] = f"c2v{keys.index(k)}"
    for c in e:
        _mark(c, color, cls, keys)


def _move(d: str, dx: float, dy: float) -> str:
    out, i = [], 0
    for tok in re.findall(r"[A-Za-z]|" + _NUM.pattern, d):
        if tok.isalpha():
            out.append(tok)
            i = 0
            continue
        v = float(tok) + (dx if i % 2 == 0 else dy)
        out.append(f"{v / SIZE:.5f}".rstrip("0").rstrip("."))
        i += 1
    return " ".join(out)


@lru_cache(maxsize=128)
def typeset(latex: str) -> dict:
    svg2 = zm.config.svg2
    zm.config.svg2 = False
    try:
        mml = _mathml(latex)
        keys: list = []
        _mark(mml, None, None, keys)
        m = zm.Math(mml, size=SIZE, margin=0)
        x0, x1, y0, y1 = m.node.bbox.xmin, m.node.bbox.xmax, m.node.bbox.ymin, m.node.bbox.ymax
        svg = ET.Element("svg")
        m.node.draw(0, 0, svg)
    finally:
        zm.config.svg2 = svg2
    parts, skipped = [], set()
    for e in svg.iter():
        a = e.attrib
        fill = a.get("stroke", "") if "stroke" in a else a.get("fill", "")
        if e.tag == "path" and "stroke" not in a:
            d = _move(a["d"], -x0, y1)
        elif e.tag == "rect":
            x, y = float(a["x"]) - x0, float(a["y"]) + y1
            w, h = float(a["width"]), float(a["height"])
            d = _move(f"M{x} {y}L{x + w} {y}L{x + w} {y + h}L{x} {y + h}Z", 0, 0)
            if "stroke" in a:
                k = float(a.get("stroke-width", 1)) / 2
                d = _move(f"M{x - k} {y - k}L{x + w + k} {y - k}L{x + w + k} {y + h + k}L{x - k} {y + h + k}Z"
                          f"M{x + k} {y + k}L{x + k} {y + h - k}L{x + w - k} {y + h - k}L{x + w - k} {y + k}Z", 0, 0)
        elif e.tag == "path":
            x, y, u, v = (float(n) for n in _NUM.findall(a["d"])[:4])
            k = float(a.get("stroke-width", 1)) / 2 / max(math.hypot(u - x, v - y), 1e-9)
            nx, ny = (v - y) * k, (x - u) * k
            d = _move(f"M{x + nx} {y + ny}L{u + nx} {v + ny}L{u - nx} {v - ny}L{x - nx} {y - ny}Z", -x0, y1)
        else:
            if e.tag not in ("svg", "g", "defs", "marker", "polygon"):
                skipped.add(e.tag)
            continue
        color, cls = keys[int(fill[3:])] if fill.startswith("c2v") else (None, None)
        if parts and parts[-1]["color"] == color and parts[-1]["class"] == cls:
            parts[-1]["d"] += " " + d
        else:
            parts.append({"d": d, "color": color, "class": cls})
    return {"w": (x1 - x0) / SIZE, "h": (y1 - y0) / SIZE, "parts": parts, "skipped": sorted(skipped)}
