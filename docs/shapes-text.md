# Shapes and text: trim paths, morphs, gradients, text on a path, layout, anchors, repeater, echo

A param has one name everywhere: the node input `stroke_width`, the key `stroke_width` in the composition JSON, and `params.stroke_width` in
Animate.

These extend the Shape, Text and Group layers and add three chain kinds (`repeater`, `echo`) and one value source
(`ref`). They close the gaps the benchmark found in standard After
Effects work and code-to-video showcases: stroke draw-on, dashes, shape morphing, gradients on text, the typing caret,
text on a path, variable fonts, per-character 3D, write-on outlines, grids and stacks, values that follow another
layer, repeaters and echoes.

| Node | Category | In | Out |
|---|---|---|---|
| `C2V_ShapeLayer` | Code2Video/Layers | new: trim_start, trim_end, trim_offset, trim_mode, dash (JSON), dash_offset, line_cap, line_join; shape `text` with text, font, font_size, weight, letter_spacing; `stroke_color` takes a gradient | C2V_LAYER |
| `C2V_TextLayer` | Code2Video/Layers | new: `color` takes a gradient; caret, caret_color, caret_blink; variation (JSON), font_features; path, path_offset, path_loop, path_shift; auto_fit, fit_width | C2V_LAYER |
| `C2V_TextAnimator` | Code2Video/Animation | new channels `z`, `fill_opacity`; perspective, space | C2V_LAYER |
| `C2V_Group` | Code2Video/Composition | new: layout, columns, rows, gap, area (JSON), align, justify, fill, reflow | C2V_LAYER |
| `C2V_LayerId` (Layer ID) | Code2Video/Composition | layer, id | C2V_LAYER |
| `C2V_Anchor` (Anchor) | Code2Video/Animation | layer (or layer_id), measure, anchor, scale, offset, default | C2V_ANIM_VALUE |
| `C2V_Repeater` (Repeater) | Code2Video/Animation | layer, copies, mode, x, y, rotation, scale, delay, start_opacity, end_opacity, center_x, center_y, angle, orient, columns, vary (JSON), stack, id | C2V_LAYER |
| `C2V_TileSplit` (Tile Split) | Code2Video/Animation | layer, columns, rows, width, height, duration, delay, order, seed, easing, vary (JSON), gap, delay_start, exit_at, exit_vary, exit_easing | C2V_LAYER |
| `C2V_Echo` (Echo) | Code2Video/Animation | layer, count, time, intensity, decay, blend, stack, id | C2V_LAYER |

Example workflows: `examples/api/shapes_trim_draw.json`, `shapes_morph_gooey.json`, `shapes_text_style.json`,
`shapes_text_path_3d.json`, `shapes_layout.json`, `shapes_anchor.json`, `shapes_repeater_echo.json`; benchmark pieces
in `examples/api/bench/` (B01, B02, B10).

## Path geometry

`web/runtime/kinds/geometry.js` turns every outline into cubic Bezier segments (lines, quadratics and arcs are
converted exactly; arcs in pieces of at most 90 degrees) and measures arc length with a 48-step table per segment.
Every shape is drawn as one SVG `<path>` built from that: `rect` starts at its top-left corner (after the corner radius),
`ellipse`, `polygon` and `star` at the top; all run clockwise; `line` runs left to right; `path` keeps its own order.

## Trim paths and dashes

| param | meaning |
|---|---|
| `trim_start`, `trim_end` | drawn part of the outline, 0-1 of its length (swapped when start > end, as in After Effects) |
| `trim_offset` | shifts the drawn part along the outline, in turns; it wraps round, so an offset of 1 changes nothing |
| `trim_mode` | several subpaths: `sequential` trims them end to end as one path (a letter after the other), `simultaneous` trims each by the same fractions |
| `dash`, `dash_offset` | dash pattern `[dash, gap, ...]` and its shift, fractions of the canvas height; applied to the trimmed outline |
| `taper_start`, `taper_end`, `taper_profile` | tapered stroke: the width at the start and end of the drawn (trimmed) outline as multiples of `stroke_width`, with optional stops `[[position 0-1, width], ...]` between them; drawn as a filled ribbon in both renderers (round caps follow the end widths, joins and dashes do not apply). A brush swoosh: `taper_start` 0.05, `taper_end` 0.1, `taper_profile` `[[0.4, 1]]` |
| `line_cap`, `line_join` | `butt` / `round` / `square`; `miter` / `round` / `bevel` |

The trimmed outline is computed exactly (each cubic is split at the parameter where the wanted length falls), so the
drawn end is where the length says on every frame, and caps sit at the trimmed ends. A closed subpath shown across its
start point is drawn as one piece. The fill follows the trimmed outline, as in After Effects; draw the outline first and
fade the fill in with Animate on `params.fill` (colours interpolate, `#00000000` to a colour).

The enter / exit preset `draw` (shapes only) drives the same trim: `enter` draws from the start, `exit` takes the
outline back from its end. Its channel is `reveal`, which on text layers is the typewriter's fraction of graphemes.

### Hand-drawn strokes and hatch fills

For whiteboard, sketch and chalkboard explainers (RSA Animate, the pencil and chalk write-ons of ae10):

| param | meaning |
|---|---|
| `stroke_style` | `solid` (one clean line, the default), `pencil` (two thin grainy lines a little apart that overshoot where a closed outline meets itself), `crayon` (three waxy broken lines), `chalk` (two speckled lines). Each line wobbles along the outline and is broken by a grain pattern; the outline colour, `stroke_width` and joins apply, `dash` and taper do not |
| `fill_style` | `solid` (default), `hatch` (parallel ruled lines in the fill colour, clipped to the shape, each a little longer or shorter than the shape and slightly tilted), `crosshatch` (a second set at +90 degrees). With a textured `stroke_style` the hatch lines get its grain |
| `hatch_angle`, `hatch_gap`, `hatch_width` | angle of the hatch lines (degrees), distance between them and their width (fractions of the canvas height) |
| `seed` | the wobble, grain and hatch jitter come from it: the same seed draws the same lines in both backends |
| `boil` | redraws per second with a new seed (seed + the number of redraws so far): the line boil of frame-by-frame drawn animation; 0 keeps the lines still |

Trim and the `draw` preset draw both on: the textured lines follow the outline from its start, and the hatch lines are
laid one after another across the shape (crosshatch: the second set after the first). The wobble is computed once on
the whole outline, so it stays put while the outline draws on. Both backends compute the same lines from the same
seeded generator (`rand` in `shape.py` / `shape.js`); a hand-written label is a shape `text` in Kaushan Script (Chinese: Long Cang) with
`stroke_style` pencil, or a Text Layer in it.

Every shape publishes two named anchors for refs: `head`, the drawn end of the outline, and `tail`, its start. A dot
that rides the tip of a growing line is two refs (see Anchors below).

A shape whose params change over time gets a compositor layer (`docs/runtime.md` in the repository, "Compositor layers", rule 4): a
gradient stroke repainted for a longer or shorter outline came out 1 level different on up to 1000 pixels depending
on the frame painted before it; with its own layer forward and reverse renders match.

## Shape morphing

Keyframes on a Shape's `path` (in its 0-1 box) interpolate between the paths. Both are turned into cubics; subpaths
pair up in order (the shorter list gets extra subpaths collapsed to a point at the end of its last one); inside a pair
the side with fewer segments has its longest segments split in half until both have as many; for two closed subpaths
the start segment of the second is rotated to the one with the least squared distance to the first. Control points
then move in straight lines.

Limits: subpaths are matched by order, not by position or area, so a path with holes should list them in the same
order in every key. Segment matching works on the outline's structure, not its shape, so two very different shapes pass
through in-between forms that are not the shapes a designer would draw (a circle to a star bulges at the star's
inner points half way). There is no self-intersection fix. Paths that are not data strings (`{{param}}` values) do
not morph; they switch at the next key.

The "gooey" look of the references (two blobs that fuse as they meet) is the classic blur plus alpha threshold, with
existing effects on a group: `blur` (radius 0.02-0.03) followed by `colorMatrix` with the alpha row `0 0 0 k -m`
(e.g. 24, -11), which turns the blurred edge back into a hard one. `examples/api/shapes_morph_gooey.json` does it.

## Gradient fills

`fill` everywhere it exists (Shape `fill` and now `stroke_color`, Text `color` and `background`, Background `fill`)
takes a colour or a gradient object: `linear` (`angle`, CSS degrees, 0 = up), `radial` (`cx`, `cy`), or `conic`
(`angle` = start angle, `cx`, `cy`) with `stops` `[[position 0-1, colour], ...]`. Any number or colour inside can be
animated (Animate on `params.color.angle`, `params.fill.stops.1.1`, ...).

- Shapes: linear and radial are SVG gradients in the shape box; conic (no SVG equivalent) is a CSS `conic-gradient`
  in a `foreignObject` masked by the outline (fill) or by its stroke.
- Text: the gradient spans the text box (padding included) and is clipped to the glyphs (`background-clip: text`); the
  outline and the box `background` still work. A text shadow on gradient text is drawn as a `drop-shadow` filter
  (a `text-shadow` would cover the gradient). With a Text Animator each character carries the part of the gradient
  where it ends up, so the colour travels with the character (B08 criterion 6).

## Text

| param | meaning |
|---|---|
| `caret`, `caret_color`, `caret_blink` | a caret (`bar`, `underscore`, `block`) after the last shown character: with the `typewriter` enter / exit preset, with a Text Animator `typewriter` (or any animator that hides characters), or alone at the end of the text. Steady while typing, otherwise it blinks with period `caret_blink` seconds (0 = steady). It is a zero-width box, so the layout does not move when it appears |
| `variation` | variable font axes `{"wght": 650}`; animate the object with keyframes (`0: {"wght": 100}` / `2: {"wght": 900}`) |
| `font_features` | OpenType features: `"tnum"`, `"tnum, ss01"`, `"liga 0"` |
| `path`, `path_offset`, `path_loop`, `path_shift` | text on a path (below) |
| `auto_fit`, `fit_width` | `shrink`: the font size goes down until the box is `fit_width` wide (never up); `scale`: the box is exactly `fit_width` wide. Off for wrapped text (`max_width` > 0) |
| `markup` | the text is markup with styled spans (below) |

### Styled spans (`markup`)

With `markup: true` one text layer holds several styles, written as Pango / Manim `MarkupText`-style tags:

```
Make <span color="#ffd166" weight="900">every</span> frame <i>count</i>, <u>always</u>
```

| tag | does |
|---|---|
| `<span ...>` | attributes `color` (CSS colour), `background` (CSS colour behind the span's glyphs, as an inline CSS background: the font's ascent to descent), `weight` (100-900, `normal`, `bold`), `italic` (`true` / `false`), `font` (CSS family list or a bundled name, e.g. `JetBrains Mono`), `size` (fraction of the canvas height, like the layer's `size`), `underline` (`true` / `false`) |
| `<b>`, `<i>`, `<u>` | weight 700, italic, underline |
| `&lt;` `&gt;` `&amp;` `&quot;` `&#NN;` | the characters themselves |

Tags nest; a closing tag must close the last open one (validation names the character where it does not). Other
`<...>` stays literal text. Spans with another font or size are shaped with it and lines grow to hold them, as inline
spans in CSS (each span's line height is `line_height` x its own size). An underline is 0.06 x the span's size thick,
0.1 x its size below the baseline, in the colour the text had where the underline started. Layer-wide params (stroke,
shadow, gradient `color` for the unstyled characters, alignment, wrapping, caret, reveal) work as before; spans with
their own `color` keep it over a gradient and under `fill_opacity`.

With a Text Animator the units are the same graphemes, words and lines; each keeps its span style while it moves
(line by line reveal of code, word by word reveal of a sentence with coloured keywords). Backgrounds and underlines
then belong to the characters (spaces between animated words have none). Not with text on a `path`: the text is drawn
plain there and validation warns.

**Source Code** (`C2V_SourceCode`): source code, `language` (or `auto`), `theme` (a Pygments style: `github-dark`,
`monokai`, `dracula`, `one-dark`, `nord`, `solarized-light`, ...), `size`, `line_numbers`, `line_height`, `padding`,
font (JetBrains Mono by default). It runs Pygments over the code and outputs a Text Layer in markup mode: one span per
token colour (bold and italic from the theme), dim right-aligned line numbers, the theme's text colour and background
as the layer's `color` and `background` (a code panel with `padding`), left aligned. Add a Text Animator with
`split: line` for a line-by-line reveal, `split: word` for tokens, `char` + `typewriter` (and `caret`) for typing.

Axes of the bundled fonts (read from the shipped files): Inter `wght` 100-900 (default 400), JetBrains Mono `wght`
100-800 (400), Noto Sans SC `wght` 100-900 (100), Noto Serif SC `wght` 200-900 (200), EB Garamond `wght` 400-800 (400),
Nunito `wght` 200-1000 (400), Montserrat `wght` 100-900 (400); Bebas Neue, Kaushan Script and Long Cang are not variable. CJK
characters in the Latin faces come from Noto Sans SC. None ships `opsz`, `slnt` or `wdth`.
Features in the bundled files: Inter `calt ccmp dnom frac locl numr pnum tnum` and `kern`; JetBrains Mono
`calt ccmp frac locl`; Noto Sans SC `aalt ccmp dlig fwid hist hwid liga locl pwid ruby vert vrt2` and `halt kern palt`.

### Text on a path

`path` is SVG path data in canvas fractions, like the motion path. The layer box becomes the canvas and each grapheme
is placed with its baseline on the path, turned to the tangent at its centre; the advances are Chromium's (kerning
included), measured once per text and style. `path_offset` (0-1 of the path length, animatable) is where the text sits;
`align` says which end: `left` starts there, `center` centres on it, `right` ends there. `path_loop` repeats the text
along the path with a period of the path length or, when the text is longer, of the text width, so a repeated phrase
runs as a seamless ticker and no glyph lands on another; without it glyphs disappear past the ends. `path_shift`
moves the baseline off the path in em (positive = up). Gradients colour each glyph by its place on the canvas. Text
on a path is one line (newlines become spaces). A Text Animator acts on the glyphs on the path: each grapheme is a
unit (words and lines group them); its offsets, turns and scale apply on top of the glyph's place and turn on the path,
round the glyph's own centre (a word or line therefore does not turn as one piece).

### Per-character 3D

Text Animator channels `rotation_x`, `rotation_y` (degrees) and the new `z` (em, positive comes closer) are 3D;
`perspective` (em, default 4) is the viewing distance. `space: unit` gives every unit its own vanishing point (each
letter turns as a card on its own); `space: layer` shares one at the layer centre (letters turn in one 3D space, as with
an After Effects camera). The new `fill_opacity` channel fades a solid fill and keeps the outline (solid to hollow).

### Write-on outlines (shape `text`)

A Shape with `shape: "text"` draws the glyph outlines of `text` (`font` a bundled family, `font_size`, `weight`,
`letter_spacing`) as one path, so trim, dashes, the `draw` preset, gradients and fills apply. The Python render step
reads the outlines from the bundled font files with fontTools at that weight (variable fonts at any `wght`); the
runtime places each glyph where Chromium lays out the same text, so a filled shape text matches a Text layer with the
same font, size and weight (`line_height` 1.2) to within anti-aliasing. Variable fonts keep overlapping contours inside
letters, so the outline is drawn as a stroke just outside the letter edge (a double-width stroke masked by the
letter's fill), which hides them; the letters look `stroke_width` bolder than the fill alone.

Contours are drawn in the font's order, letter after letter (`trim_mode` sequential). This is an outline that draws on,
not handwriting: a pen writing a letter is one stroke along its centre line, which needs a single-stroke (monoline)
font with the strokes in writing order. None is bundled; until one is, handwriting is approximated by this outline or
by a Mask that moves over a script font. Outlines exist only where the Python step ran (Render Composition, Render
Frames, the Python API); a preview host that loads the runtime alone draws nothing and logs a warning.

### Formulas (Math Layer)

The Math Layer writes a layer with `shape: "math"`, which typesets `text` as LaTeX maths and draws the result as outlines at `font_size` (the em,
fraction of the canvas height): fractions, roots, sums and integrals with limits, `pmatrix` / `bmatrix` / `vmatrix`,
`aligned`, `cases`, Greek, accents, `\mathbf`, `\mathbb`, `\mathcal`, `\boxed`, `\cancel`, `\text`. The formula
is the node's `latex` input. The Python render step typesets once with
[ziamath](https://github.com/cdelker/ziamath) (LaTeX to MathML with latex2mathml, laid out with the STIX Two Math font
it ships; no TeX installation) and writes the outlines into `params.glyphs`, so both backends draw the same paths and
the layer box is the formula's ink box. Fill, stroke, gradients, dashes, taper, hand-drawn
strokes and hatch fills, trim and the `draw` preset work as on any shape; outlines are drawn left to right in reading order.

```json
{"kind": "shape", "params": {"shape": "math", "font_size": 0.08, "fill": "#ffffff",
  "text": "\\class{lhs}{a^2 + b^2} = \\textcolor{#ffd166}{c^2}"}}
```

- `\textcolor{c}{...}` (or `\color{c}`, which colours the rest of its group as in TeX) fills those glyphs with `c`; the
  layer `fill` paints the rest. The stroke is the layer's.
- Parts: mark a term `\class{name}{...}` and set `part` to draw only that term (comma separated names; `rest` = the
  glyphs outside every class). Layers with the same `text` and different `part` share one box, so at the same
  position they assemble the formula: each part can then have its own fill, entrance, draw-on or animation (build a
  formula term by term, light one term up).
- What does not typeset: CJK inside `\text` (STIX has no CJK glyphs; they show as boxes), stretchy `\xrightarrow`
  (the arrow keeps its normal length), `\bmod` (no spaces around mod), two braces in a row (`\overbrace` next to
  `\underbrace` touch). A formula that cannot be
  parsed or uses an unknown command is a validation error that names the reason or the command.
- To turn one formula into another, put the parts on separate layers and move or fade them by hand.

## Layout on Group

| param | meaning |
|---|---|
| `layout` | `none`, `grid` (`columns` x `rows` cells), `row` / `column` (a stack sized by its children), `split2`, `split2v`, `split3`, `split4` (split-screen: 2 x 1, 1 x 2, 3 x 1, 2 x 2 cells the children fill) |
| `columns`, `rows` | grid size; 0 = from the other one, or square-ish |
| `gap` | space between cells or stacked children, fraction of the canvas height |
| `area` | `[left, top, width, height]` laid out, fractions of the canvas |
| `align` | row / column: cross-axis `start`, `center`, `end`; grid: placement inside the cell |
| `justify` | row / column: `start`, `center`, `end`, `spaceBetween`, `spaceAround`, `spaceEvenly` |
| `fill` | grid: children with width / height params (shape, image, video, chart, shader, code, Lottie) take the cell size; groups and precomps scale to fit it. Always on for the split layouts |
| `reflow` | grid: children that are not on screen give up their cell; row / column always reflow |

Children keep their own animation: the layout sets where each child's anchor sits, its Transform scale, rotation,
opacity, enter / exit offsets still apply. A child that sets `x` or `y` itself (Transform, Animate on `x` / `y`, a
motion path) keeps that axis. Sizes are the children's laid-out boxes after their update (text measured with its
final font; scale animations do not count, as in CSS layout); a group child counts as its canvas, so use precomps for
items with their own size. The layout writes positions after the children are updated; a parallax Camera on the
same group moves each laid-out place by the child's Transform `depth`, as it moves children placed by hand. A repeater or echo on a laid-out child copies the child from its own position, not its
cell.

## Anchors (layer refs)

A `ref` value (kind `ref`, made by the Anchor node) is a number measured on another layer once the frame is laid out:

```json
{"v": 1, "kind": "ref", "params": {"layer": "title", "measure": "width"}}
{"v": 1, "kind": "ref", "params": {"layer": "line", "anchor": "head", "measure": "x", "offset": 0.01}}
```

- `layer`: the `id` of a layer in the same composition (groups included; a precomp has its own ids). The Layer ID node
  sets one; ids that a ref uses must be unique.
- `measure`: `left`, `right`, `centerX` (= `x`), `width` as fractions of the canvas width; `top`, `bottom`, `centerY`
  (= `y`), `height` of the height. It is the axis-aligned box on the canvas, after the layer's transform and its parents'.
  `distance`: from the camera of a 3D Scene to the middle of the object named in `anchor`, in the units of the scene.
- `anchor`: a named point or box instead of the layer box: shape `head` / `tail`; text `char<N>`, `line<N>`, `last`
  (the last shown grapheme, so a dot can stop at the end of a sentence that types or rises in); chart `bar<s>_<i>` and
  `point<s>_<i>` (series s, item i). Any kind can publish more: an element inside the layer with `data-c2v-anchor="name"`,
  or `anchor(el, name)` in its implementation.
- `value = measure * scale + offset`; while the measured layer is not on screen the value is `default`.

Use it anywhere an animatable number goes: Animate on `x` / `y` (a label that follows a point), on `params.width` (a
rule as wide as a title), inside Value Math, on `gain` and `panning` of an Audio Track (`docs/schema.md`, Audio tracks). The value is measured in the frame of the layer that uses it: the
element that layer sits in (its parent group, moved, scaled or turned, or the composition) with that canvas's width and
height, so a label inside a transformed group lands on the measured point and a rule beside a plate in a turned group
gets the plate's own width. Without an anchor the measured layer's box is its four transformed corners (exact for a
turned sibling); a named anchor is its box on the screen. `measure: point` gives `[centerX, centerY]` for vec2 values
(Callout `target`, Cursor waypoints).

Evaluation is deterministic: a frame is first evaluated in tree order with every ref at its default, then the layers
that hold refs (with their children) are evaluated again in dependency order, each after the layers it measures. A
layer cannot measure itself or a layer inside it, and refs that form a cycle are errors in validation (with the cycle
listed) and when the page loads. Only the layers holding refs are evaluated twice.

## Repeater

Copies of the layer, the original included in `copies`. Each copy is the whole layer (any kind, a group with its
children, a precomp) built again from its description and evaluated on its own: with `delay` copy i runs i x delay
seconds behind the original (its keyframes, enter / exit, time remap), and is then offset:

| `mode` | copy i |
|---|---|
| `linear` | moves by i x (`x`, `y`) |
| `radial` | turns round `center` by i x `angle` (0 = 360 / copies); `orient` turns the copy with it |
| `grid` | column i mod `columns` by `x`, row i div `columns` by `y` |

and in every mode `rotation` is added i times, `scale` multiplied i times, opacity goes linearly from `start_opacity`
(the original) to `end_opacity` (the last copy). `vary` gives per-copy values without expressions:
`[{"property": "params.fill", "from": "#f4a261", "to": "#e76f51", "mode": "pingpong"}]`, property as in Animate,
mode `linear` (first to last), `pingpong` (to the middle and back) or `random` (seeded, `seed`). `stack` puts each
copy above (After Effects' default) or below the one before. The node's `values` drive its
params over time (`value_params`: `rotation`). Copies end with the original; layer ids are not copied.

## Echo

`count` copies of the layer at `time`, 2 x `time`, ... seconds away (negative = earlier: a trail), with opacity
`intensity` x `decay`^(k - 1) for echo k, drawn below the layer (`stack`) with `blend` (`normal`, `screen`,
`linear-dodge`, `lighten`, `multiply`, `difference`). An echo is the layer evaluated at the other time, the same way
the original is, so every frame is exact under any seek order and the render's determinism check holds; echoes do not
exist before the layer starts or after it ends. The node's `values` drive `intensity` and `decay` over time (`value_params`). Random values drawn with `Math.random` in a code layer use the
frame's seed, not the earlier frame's.

## Benchmark pieces

`examples/api/bench/` holds three pieces of the benchmark built
only from nodes, with the pass criteria measured on the MP4.

| piece | what it does | criteria checked |
|---|---|---|
| `b01_logo_sting` (1920 x 1080, 60 fps, 10 s) | a dot bounces three times with squash; it draws a closed loop with a red circle riding the line's head (two Anchor refs on `head`); the loop morphs into a rounded triangle, fills, morphs into a red dot that jumps to the end of a five-character slogan (refs inside keyframes); the slogan rises in character by character, holds, leaves; the dot returns, turns black and moves aside for a wordmark | 1 (length 0 at 1.2 s, all at 3.0 s, never shrinking, 67 % at 2.1 s), 2 (the line meets the circle from one side, 1.35-2.45 s), 3 (closed outline, enclosed area changing less than 15 % per frame over 3.0-3.8 s), 4 (starts 0.12 s apart, no overshoot), 5 (hold) |
| `b02_kinetic_type` (1920 x 1080, 30 fps, 12 s, four cut scenes) | letters turn from solid to hollow one by one (Text Animator `fill_opacity`); a canvas-wide hollow word (auto_fit) holds a small solid one; five hollow rows in a column layout, a solid copy placed on the middle row by refs and wiped across; a split screen with two columns scrolling for ever (Value Math loop); CJK characters scattered round a row layout turning about their vertical axis into place | 1 (switches 0.08 s apart, hollow inside = background), 2 (rows aligned, equal spacing), 3 (constant scroll; the rendered frames repeat exactly every second), 4 (different arrival times, one baseline) |
| `b10_lines` (1920 x 1080, 30 fps, 9 s) | three line icons in rings, each drawn subpath by subpath after its ring pops; two ribbons drawn along S curves with a repeated phrase running along them; a word written on as an outline and a scribble under it | 1 (the chart's axes are complete before its trend line starts), 4 (the phrase stays on its ribbon), 5 (written left to right, ends as the full outline) |

Where they fall short of the references:

- B01: the reference draws its line with a fountain-pen icon on the head and lets the pen write a cursive "le"; here
  the head is a plain circle (a pen would be an image or Lottie layer on the same two refs). The morph from the
  self-crossing loop to the triangle passes through soft intermediate shapes rather than the reference's clean
  closing of the line ends; morphing has no notion of which points belong together beyond segment order.
- B02: the reference's hollow letters use a static grotesk; the bundled variable fonts (Inter, Noto Sans SC) keep
  overlapping contours, which a CSS text outline draws as lines inside the letters, so the hollow text uses Bebas
  Neue (static). The reference's scattered characters also scale and blur; here they only move, turn and fade.
- B10: segment 2 (the map route) is left to the routes work, so the piece runs 9 s with segments 1 and 3. The
  references' ribbons are outlined bands over photos with several overlapping loops; these are two solid strokes on
  plain paper. The write-on is an outline drawn letter by letter, not a single pen stroke: true handwriting needs a
  single-stroke font, which is not bundled.
- Criteria that compare against the reference frames by eye (shared criterion 6) are in the contact sheets of the
  test run (`C2V_KEEP`), not automated. Criteria 2 of B10 (route icon), 3 (counter) and 6 (map projection) belong to
  the route segment.

## Runtime hooks added

Listed in `docs/runtime.md` in the repository: `node.copies` (nodes drawn beside a node, seeked with it), `impl.afterChildren`
(group layout), `impl.anchor(el, name)` and `data-c2v-anchor` (named anchors), `impl.composite` (ask for a
compositor layer; the same file, "Compositor layers"), `c2v.util.registerLerp(fn)` (interpolate other strings: path morphs), the `ref` pass.

## Tile Split

Tile Split cuts a layer into `columns` x `rows` tiles that fly in to make the layer (a Transform after it places it) and optionally fly
apart from `exit_at`. Each tile is a copy of the layer with a rect Mask on its cell and a Transform turning round the
cell's centre, so both renderers draw it with the existing kinds. `vary` gives each tile its starting values with the
Repeater's vocabulary: `[{property, from, to, mode, seed}]`, property `dx` / `dy` (offsets, fractions of the canvas),
`rotation`, `rotation_x`, `rotation_y` (degrees), `scale`, `opacity`; mode `linear`, `pingpong` or `random`. A
tile starts `delay` seconds after the one before it in `order` (Stagger's orders) and settles over `duration`.
`exit_vary` (empty = `vary`) is where tiles go when they leave. The layer's own `x` / `y`
are replaced; `width` / `height` 0 take the layer's own size params (image, video, shape).

## Text morph

The `morph` Enter / Exit preset blurs a line away while it fades (exit) or brings it out of a blur (enter), with the
steep part of the blur where the two lines overlap. Overlap one line's Exit with the next line's Enter (the next line
starts `duration` before the first ends) inside a Group and put the `gooey` Effect Stack (an alpha threshold) on the
Group: the blurred letters of both lines fuse into one hard-edged shape and settle into the new line.
