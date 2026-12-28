# Text: fonts, styles, text animation, formulas, source code

## Fonts

The bundled fonts look the same on every machine:

| Font | What it is |
|---|---|
| Inter | grotesk, variable 100-900 |
| Montserrat | wide geometric sans, variable 100-900 |
| Nunito | sans with rounded terminals, variable 200-1000 |
| Bebas Neue | condensed capitals, one weight |
| EB Garamond | old-style serif, variable 400-800 |
| JetBrains Mono | monospaced, variable |
| Kaushan Script | brush script, one weight |
| Noto Sans SC | CJK sans, variable; CJK text in any bundled Latin face renders with it |
| Noto Serif SC | CJK serif in the Song / Ming style, variable 200-900 |
| Long Cang | Chinese handwriting with a pen, one weight, thin strokes |

A font that is not bundled: put the file (.ttf, .otf, .woff,
.woff2) in ComfyUI's `input/fonts` folder (a person uploads it with the button on the `font` input) and pick `input:fonts/<file>` there (in JSON:
`"font": "\"input:fonts/<file>\", sans-serif"`). A system font by name only looks right on machines that have it.

## Text Layer

- `size` = font size / H. Cap height = 0.72 x size (Inter), 0.70 x size (Bebas Neue). How large is the film's decision; `c2v_check` warns below 0.84 %
  of the frame's shorter side (9 px at 1920x1080), the smallest text in 59 human pieces.
- `weight`, `letter_spacing` (em), `line_height` (a multiple of the size), `align`, `max_width` (wraps), `color` (a colour, or a gradient JSON across
  the text box), `stroke_width` / `stroke_color`, `shadow_color` / `shadow_blur` / `shadow_x` / `shadow_y`, and `background` + `padding` + `radius` for
  a box that is always as large as its text.
- Text is centred on its Transform `x`, `y`; for a left edge use `anchor_x` 0, or put texts in a `C2V_Group` with `layout` column and `align` start.
- A text of unknown length, such as a form field: `auto_fit` shrink with `fit_width` makes it smaller only when it is too long.
- `path` (SVG path data in canvas fractions) sets the text along a line; `path_offset`, animated, lets it travel; `path_loop` repeats it without a seam.
- `font_features` `tnum` gives digits of one width, so a changing number does not shake.
- `{{name}}` in text inserts a Composition Param; `{frame}` / `{time}` print the clock.
- One sentence, several styles: one Text
  Layer with `markup` on, `Doors close <span color="#e5007d" weight="800">before</span> the whistle`; `<b>`, `<i>`, `<u>` and span
  attributes `color`, `background`, `weight`, `italic`, `font`, `size` (fraction of H), `underline`. Escape `<` `>`
  `&` as `&lt;` `&gt;` `&amp;`. Word Timings and Text Animators keep the span colours, so a line that comes in word by word stays one layer.

## Text animation

- `C2V_TextAnimator` on a text layer: `split` char / word / line, `preset` rise, drop, fade, scale, blur, rotate, flip,
  wave, typewriter, scramble; `duration` (per unit), `stagger` (seconds between units), `mode` in / out / loop, `order`
  forward / reverse / center / edges / random, `easing`, `amount` (distance scale), advanced `properties` JSON for custom
  per-unit channels.
- The whole animation lasts `duration` + `stagger` x (units - 1). Letters add up in a long sentence, and the time to read it starts when the last one is there.
- `properties` gives a unit its own channels as `[hidden, shown]`, with `preset` none when only they count: opacity, scale, dx, dy, rotation, rotation_x,
  rotation_y, blur, z, fill_opacity (dx, dy, z and blur in em).
- `caret` of the Text Layer (bar, underscore, block) follows the last letter of a typewriter.
- Masked reveal (text rises from behind an invisible line): the text with Enter `slideUp` in a Group, and a `C2V_Mask` shape rect on the Group where the line of
  text will stand; or a wipe preset (`wipeUp`, `wipeRight`) on the text alone.
- One text turning into another: Exit and Enter with `preset` morph on two texts that overlap in time, in a Group with the Effect Stack `gooey`. A
  switch without a passage: keyframes on `params.text`, `0: "Open"`, `2: "Closed"`.
- Letters as shapes: `C2V_ShapeLayer` `shape` text gives outlines that can be drawn on, trimmed and hatched.

Two lines of an announcement whose words settle from the middle outwards:

```json
{
  "call": {"class_type": "C2V_TextLayer", "inputs": {"text": "Flight 418 now leaves from gate 22.\nPlease keep your seat number at hand.", "size": 0.055,
           "color": "#ffffff", "line_height": 1.4}},
  "call_in": {"class_type": "C2V_TextAnimator", "inputs": {"layer": ["call", 0], "split": "word", "preset": "none", "order": "center",
              "duration": 0.7, "stagger": 0.09, "properties": {"dy": [-0.5, 0], "blur": [0.15, 0], "opacity": [0, 1]}}}
}
```

## Source code

`C2V_SourceCode` (code, `language`, `theme`, `line_numbers`) gives a coloured code panel as a Text Layer; a Text Animator with `split` line shows it
line by line, `char` + `typewriter` with `caret` bar types it.

## Formulas

- `C2V_MathLayer` (`latex`, `font_size`, `fill`) typesets LaTeX as outlines. The numbers of the problem
  go in as fields, as in a Text Layer: `2 \times {{angle}}^\circ = {{double}}^\circ` with `angle` and `double` declared in
  `C2V_CompositionParams`; the formula is typeset again when the form changes, and labels, problem text and formulas that read the same field stay
  the same number. A number that follows from another is a field of its own. `\textcolor{#0a84ff}{...}` colours
  a term, the `draw` enter preset writes it on. To build a formula term by term, mark
  the terms `\class{name}{...}` and stack one Math Layer per term with the same `latex` at the same position, `part`
  set to the name (`rest` for the glyphs outside the classes), each with its own entrance time.
- For a formula drawn by hand
  give it `stroke_style` pencil / crayon / chalk, `fill_style` hatch / crosshatch (`hatch_angle`, `hatch_gap`, `hatch_width`),
  `seed` and `boil`, as on a Shape Layer; `dash` and `taper_start` / `taper_end` / `taper_profile` shape its lines too.
- CJK inside `\text` does not typeset; put Chinese labels in a Text Layer beside the formula.
