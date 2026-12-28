# Shapes: drawing with paths

`C2V_ShapeLayer` draws rect, ellipse, polygon, star, line, text outlines and any SVG path. With Group, Repeater, trims, morphs, gradients and mattes
that is a drawing kit. A drawing of many parts that each move by a rule of their own is a Code Layer (`code-layer.md`).

## Basics

`width` / `height` are fractions of the canvas (on 16:9, `height` = `width` × 1.78
for a circle), `fill` a colour, a gradient object or `""` for none, `stroke_width` / `stroke_color` for outlines,
`radius` for rounded rects, `path` an SVG path in the shape's own 0-1 box (x right, y down), `trim_start` /
`trim_end` to draw an outline on (animate `params.trim_end` with Keyframes, or Enter preset `draw`), `line_cap round`.
Place with `C2V_Transform` (`x`, `y` = centre); animate with `C2V_Animate` + `C2V_Keyframes` (`keys` one per line,
`time: value [easing]`).

A drawing is a Group of shapes: each part has its place and its movement, a Transform on the Group moves the whole. `anchor_x`, `anchor_y` of a part's
Transform are the point it turns about.

## Paths

`M` moves, `L`, `H`, `V` draw straight lines, `C`, `S` and `Q` curves, `A` arcs, `Z` closes; lower case counts from the current point.

- A guitar pick: `M0.5 1 C0.3 0.9 0 0.4 0.05 0.15 C0.1 0 0.9 0 0.95 0.15 C1 0.4 0.7 0.9 0.5 1 Z`.
- A skyline: `M0 1 V0.5 H0.25 V0.2 H0.5 V0.6 H0.7 V0 H0.9 V0.4 H1 V1 Z`.

Keep the points inside 0..1 and set the proportions with `width` and `height`. Several subpaths in one `path` (`M... M...`) are one shape; `trim_mode`
says whether they draw one after another or together.

## Lines

- **A line that draws itself**: `path` or `line` with `params.trim_end` keys and `line_cap` round. A layer rides its tip through `C2V_Anchor`, `anchor`
  `head` (topic `layout-colour`). `params.trim_start` keys that follow the `trim_end` keys send a short piece along the path; `trim_offset` turns the
  piece round a closed outline.
- `dash` `[0.01, 0.008]` with keys on `params.dash_offset` marches. `taper_start`, `taper_end` and `taper_profile` make a stroke thin and thick as a
  brush does.
- **Morphs.** Keyframes on `params.path` interpolate between two paths (both in the 0-1 box). Simple shapes with similar point counts morph cleanly;
  subpaths pair up in the order they are written.

A play button that becomes a stop button; the triangle has a point twice, so both have four:

```json
{
  "form": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0.5: \"M0 0 L1 0.5 L1 0.5 L0 1 Z\"\n0.8: \"M0 0 L1 0 L1 1 L0 1 Z\""}},
  "button": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "path", "path": "M0 0 L1 0.5 L1 0.5 L0 1 Z", "width": 0.1, "height": 0.178, "fill": "#ffffff"}},
  "button_form": {"class_type": "C2V_Animate", "inputs": {"target": ["button", 0], "property": "params.path", "value": ["form", 0]}}
}
```

## Sketch look

`stroke_style` pencil / crayon /
chalk gives a textured, wobbly outline; `fill_style` hatch / crosshatch fills with ruled lines in the fill colour
(`hatch_angle`, `hatch_gap`, `hatch_width`). Both draw on with Enter `draw`. `boil` 0 is a still drawing;
a number above 0 redraws the lines that many times a second, the jittery look of frame-by-frame drawn animation. One `seed`
per drawing keeps it the same between renders. The Math Layer takes the same inputs, so a formula matches the drawing.

## One shape, many copies

`C2V_Repeater` on a shape or a Group (topic `motion`): spokes in `mode` radial, stairs in linear, seats in grid. With `delay` each copy does its
movement later than the one before.

A hand of playing cards that opens, all turning about the same corner:

```json
{
  "card": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "rect", "width": 0.12, "height": 0.3, "radius": 0.015, "fill": "#ffffff",
           "stroke_width": 0.003, "stroke_color": "#222222"}},
  "card_at": {"class_type": "C2V_Transform", "inputs": {"target": ["card", 0], "y": 0.8, "anchor_y": 1, "rotation": -30}},
  "open": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0.3: 0\n1.1: 15 easeOutBack"}},
  "hand": {"class_type": "C2V_Repeater", "inputs": {"layer": ["card_at", 0], "copies": 5, "mode": "linear", "x": 0, "y": 0, "rotation": 0,
          "scale": 1, "delay": 0, "values.value0": ["open", 0], "value_params": "rotation"}}
}
```

## Where shapes stop

Schematic figures built from primitive shapes, a sign for a person or an animal, are within reach. Realistic hands, faces, bodies and animals come from an existing 3D
model (`C2V_3DModel`, GLB) or a supplied image or video (`media.md`), because a viewer knows them too well for shapes or code
to pass; a hand that holds, pours or points can be left out and its object shown moving.
