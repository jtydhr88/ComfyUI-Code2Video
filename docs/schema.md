# Composition schema, version 1

Everything that flows between Code2Video nodes is plain JSON. A workflow runs from the API-format prompt alone:
every value that changes the picture sits in a node input (number, string, JSON string) or in these objects.
Nothing lives in node `properties`, `extra_pnginfo` or server-side state.

The machine-checkable form is the registry in `code2video/kinds/*.py` (kinds and their params) plus the
structural rules in `code2video/schema/validate.py`. `web/runtime/schema.json` is the registry exported for the
browser runtime (`python -m code2video.schema.export`; a test fails when it is stale).

## Data types

| ComfyUI type | Python value | What it is |
|---|---|---|
| `C2V_COMPOSITION` | dict, `kind: "composition"` | A whole composition: canvas, params, layer tree, audio |
| `C2V_LAYER` | dict, a layer entry | One layer, or a group / sequence / precomp holding others |
| `C2V_ANIM_VALUE` | dict, an anim entry | A value that changes over time (keyframes, oscillator, spring, math, audio envelope) |
| `C2V_OBJECT3D` | dict, an object3d entry | A model, primitive, camera or lights for a `scene3d` layer (`docs/3d.md`) |
| `C2V_AUDIO_TRACK` | dict, an audio entry | One audio track for the Composition's `audio` inputs |
| `C2V_PARAMS` | dict `{name: declaration}` | Composition param declarations |

Core types are used where they exist: `IMAGE`, `MASK`, `VIDEO`, `AUDIO`, `CURVE` (keyframe easing).

### Entries

Layers, chain entries, anim values, 3D objects and audio tracks share one shape (the pattern of ComfyTV's
`fx_spec.py`):

```json
{"v": 1, "kind": "<kind name>", "params": {...}}
```

- `v` is required and must be a supported version (1).
- `kind` must be registered for that family. An unknown kind is an error.
- `params` holds only the params the kind declares. An unknown param is an error and the message suggests the
  closest names. Params left out take the registry default (the runtime applies the defaults from
  `schema.json`).
- Allowed keys per family:

| Family | Keys |
|---|---|
| layer | `v kind id name params start duration chain children` |
| chain | `v kind id params` |
| anim | `v kind params` |
| object3d | `v kind id name params chain` |
| audio | `v kind id params` |

Any other key is an error. Modifier nodes never change their input: they return a copy with one chain entry
appended (`code2video.schema.build.append`).

## Composition

```json
{
  "v": 1, "kind": "composition", "name": "optional",
  "canvas": {"width": 1920, "height": 1080, "fps": 30, "duration": 5.0, "background": "#000000"},
  "params": {"title": {"type": "string", "default": "Hello", "doc": "headline"}},
  "layers": [ LAYER, ... ],
  "audio": [ AUDIO_TRACK, ... ],
  "meta": {}
}
```

- `width`, `height`: integer pixels. Render Composition needs both even (H.264 4:2:0); validation warns.
- `fps`: number > 0. `duration`: seconds > 0. The frame count is `round(duration * fps)`.
- `background`: colour drawn behind all layers. A composition used as a precomp does not draw it (as in After
  Effects); put a background layer inside it for a fill.
- `motion_blur` (optional): `{samples (1-64), shutter (degrees, >= 0), phase (degrees)}`; every frame is the mean of
  `samples` sub-frame renders over the open shutter (`docs/effects.md`). With a layer's transform `motion_blur: true`
  only the switched-on layers blur (shutter from here, else 8 samples at 180 / -90).
- `layers`: drawing order, first = bottom.
- `meta`: free-form, ignored by validation and rendering.
- Unknown top-level or canvas keys are errors.

The Composition node accepts 0 for width / height / fps / duration and fills them in from the content before it
outputs the dict: width / height from the first image or video layer (else 1920 x 1080), fps from the first video
layer (else 30), duration from the last layer with a known end (else 5 s). The stored composition always has
plain numbers.

## Time

Seconds everywhere. The renderer converts to integer frames: a layer covering `[start, end)` seconds is drawn on
frames `round(start * fps)` to `round(end * fps) - 1`. Keyframe times and enter / exit timing are seconds from the
layer start (layer-local time).

- `start` (default 0): seconds after the start of the parent (composition, group or precomp).
- `duration` (optional, > 0): seconds on screen. Without it a layer lasts until its parent ends, except kinds
  with an intrinsic length:
  - `precomp`: the nested composition's duration;
  - `video`: the source length after `trim_start` (Python writes it in before rendering;
    the Video Layer node writes it at once);
  - `sequence`: the sum of its children minus the transition overlaps;
  - `group`: the end of its last child when every child has a known end.
- A layer is clipped to its parent's span.
- `code2video/schema/timing.py` and `core/tree.js` (`intrinsic`, `sequenceStarts`, `buildLayers`) implement the
  same rules.
- A `timeRemap` chain entry gives the layer's content its own clock: content seconds = f(layer seconds). It drives
  the layer's params, a video's frame (`floor(content s x speed x source fps)`, exact under any seek order; Python
  then extracts the whole source), and the children of a group, sequence or precomp (their times, enter / exit and
  clipping run on the content clock; the content is clipped by its own length and held at its last frame past it;
  a child that lasts until its parent ends has the parent's own duration for its length: layer seconds x `speed` + `offset`,
  or under a `curve` the layer's duration; a curve that shows a later moment keeps the child on past that moment).
  The layer's own transform, enter and exit stay on the layer clock. Reverse maps layer frame i to content frame
  n - 1 - i. The Time Remap node divides the layer duration by `speed` (`fit_duration`) so the content still ends
  with the layer; with a `duration` of its own and `speed` 1 it sets the speed that plays the whole content in that time.

## Positions, sizes, colours

- Positions are fractions of the canvas: `x` of the width, `y` of the height, `(0.5, 0.5)` is the centre.
- Box widths are fractions of the canvas width, heights of the canvas height, so `width: 0.1, height: 0.1` is not
  square on a 16:9 canvas. Font sizes, stroke widths, radii, blur and shadow offsets are fractions of the canvas
  height. Letter spacing is in em. Inside a precomp "canvas" means the nested canvas.
- Colours are CSS strings: `#rgb`, `#rgba`, `#rrggbb`, `#rrggbbaa`, `rgb()`, `rgba()`, `hsl()`, `hsla()`, or a
  CSS name. `none` paints nothing. Empty string means none where a param allows it.
- A fill is a colour or a gradient object:
  `{"type": "linear", "angle": 90, "stops": [[0, "#ff0000"], [1, "#0000ff"]]}` (angle in CSS degrees, 0 = up),
  `{"type": "radial", "cx": 0.5, "cy": 0.5, "stops": [...]}` (centre as fractions of the box, radius to the
  farthest corner; `"size": "closest-side"` makes it the ellipse touching the nearest sides, so on an ellipse shape it
  ends at the shape's edge), or `{"type": "conic", "angle": 0, "cx": 0.5, "cy": 0.5, "stops": [...]}` (start angle, centre).
  Stop positions are 0-1. A fully transparent stop on a shape fades the neighbouring colour out (as CSS does). Any number or colour inside may be animated. Fills are accepted by Shape `fill` and
  `stroke_color`, Text `color` and `background`, Background `fill` (`docs/shapes-text.md`).

## Property values

Wherever a param is animatable, its value may be:

1. a constant of the param's type;
2. an `ANIM_VALUE` (an object with `v` and a registered anim `kind`);
3. a param reference `{"$param": "name"}`, or inside a string `{{name}}` (a string that is only `{{name}}` takes
   the param's value with its type, so `"fill": "{{accent}}"` works for colours).

These nest: an array (`"scale": [ANIM_VALUE, 1]`), a gradient stop colour, or a keyframe value can itself be
animated or a reference. Params marked `animatable: false` in the registry (enums, media, timing-like params)
reject ANIM_VALUEs.

### Keyframes (`kind: "keyframes"`)

```json
{"v": 1, "kind": "keyframes", "params": {"keys": [
  {"t": 0, "value": 0, "easing": "easeOutCubic"},
  {"t": 1.2, "value": 1}
]}}
```

- `t`: seconds from the layer start, not decreasing.
- `value`: number, array (interpolated element-wise), colour string (interpolated in RGBA), object (per key),
  anything else holds until the next key.
- `easing` shapes the segment that starts at this key. Forms: a preset name; `[x1, y1, x2, y2]` (CSS
  cubic-bezier, x within 0-1); `{"lut": [y0, ..., yn]}` (evenly spaced samples of progress, from a core `CURVE`);
  `"steps(n)"` / `"steps(n, start)"` (CSS steps, `end` by default); `"spring(stiffness, damping, mass)"` (a damped
  spring from 0 to 1, mass 1 when left out, its settling time stretched over the segment, so it overshoots and lands
  exactly on the next key). Missing = linear.
- Before the first key the value is the first key's value; after the last key, the last.

Easing presets: `linear`, `hold` (alias `step`: jump at the next key), `ease`, `easeIn`, `easeOut`, `easeInOut`
(the CSS curves), and `easeIn|easeOut|easeInOut` x `Sine Quad Cubic Quart Quint Expo Circ Back Elastic Bounce`
(Penner). The table is `code2video/schema/easing.py` (names from `constants.EASINGS`, the parametric forms, the
checks); validation, the Keyframes node and every `easing` param use it, and the runtime refuses to start when a
name in `schema.json` has no implementation. The same forms are valid wherever an easing is accepted (enter / exit,
transitions, text animator, motion path, camera presets).

Compact text form (the Keyframes node, and what editors should write): one key per line or separated by `;`,
`time: value [easing]`:

```
0: 0 easeOutCubic
1.2s: 1
2: [0.2, 0.8] bezier(0.4, 0, 0.2, 1)
3: #ff8800
```

`value` is JSON or a bare colour / word; `easing` is a preset name, `bezier(x1, y1, x2, y2)`, `steps(n)` or
`spring(k, c, m)`; lines starting with
`#` followed by a space are comments. JSON forms are accepted as well: `[[t, value, easing?], ...]`,
`[{"t", "value", "easing"}]` or a whole keyframes object. Parser and formatter: `code2video/schema/keyframes.py`.
The node's `easing` input is applied to keys that name none; `curve` uses
the connected core `CURVE` (sampled to a 64-entry `lut`). Its `times` input takes a JSON list of seconds, and
`time_unit` says what the key times then count:

- `seconds`: the keys are a pattern repeated at every time, key times relative to it, each copy cut where the next
  one's first key starts. `times` counts from the layer's start.
- `beats`: `times` holds seconds of the film, such as Beat Grid `beats`, and a key's time is a place in the list, read as Beat Time reads `beat`: 0 is the first beat, 4.5 lies halfway
  from beat 4 to beat 5, before the first and after the last beat the nearest interval continues. A path through
  several beats is one track, and it follows a tempo that drifts (`examples/api/beat_path.json`). With `downbeats` in `times` the keys count bars.

Keys in beats land on the beats of the film wherever the layer starts. The composition holds them as keys in seconds with
`clock` `film`, and before rendering Python turns them into layer seconds for each layer that uses the value, through its
`start`, the groups, sequences and precomps around it, and time remaps. One Keyframes node can drive several layers with
different starts. On an audio track they are placed the same way.

### Other value sources

All are pure functions of layer time: any frame can be computed alone, in any order (tested forward, reverse and
alone). Params of these kinds may themselves be animated.

| kind | params (default) |
|---|---|
| `ref` | `layer` (required, a layer id in the same composition), `measure` (left, right, top, bottom, centerX / x, centerY / y, width, height, point = [centerX, centerY]), `anchor` ("" = the layer box; shape `head` / `tail`, text `char<N>` / `line<N>` / `last`, chart `bar<s>_<i>` / `point<s>_<i>`), `scale` (1), `offset` (0), `default` (0, while the layer is off screen). Measured on the canvas after the frame is laid out (`docs/shapes-text.md`, Anchors); cycles and unknown ids are errors |
| `oscillator` | `wave` (sine, triangle, square, saw, noise, wiggle), `frequency` (1 Hz), `amplitude` (1), `offset` (0), `phase` (0 cycles), `seed` (0), `octaves` (2, wiggle). Value = offset + amplitude x wave(t x frequency + phase), wave in [-1, 1]; noise is seeded gradient noise (0 at whole cycles), wiggle sums octaves of it (After Effects wiggle) |
| `spring` | `from` (0), `to` (1), `start` (0 s), `stiffness` (100), `damping` (10), `velocity` (0), `targets` (`[[t, value], ...]`: at each time the spring heads for the new value from where it is, keeping its velocity). Closed form per segment (under-, critically and over-damped); `from` before `start` |
| `math` | `op` (add, subtract, multiply: `a`, `b`; remap: `in_min in_max out_min out_max`; clamp: `min max`; delay: `delay` s; loop: `period` s from `loop_start` s), `a` (required), `b` (0). `a` / `b` are ANIM_VALUEs or numbers; add / subtract / multiply work element-wise on lists |
| `audio` | `values` (required: numbers, or one list of numbers per row for several bands), `rate` (100 values/s), `start` (composition s of `values[0]`), `rest` (value outside the analysed range; unset holds the ends), `layer_start` (filled in by Python). Made by Audio Feature / Audio Bands. Before rendering Python resamples `values` to one row per composition frame (each frame takes the sample farthest from `rest` within its 1 / fps, so a click is never missed) and writes the layer's absolute start into `layer_start`; the runtime returns `values[round((t + layer_start - start) * rate)]`. Python samples the same function for audio automation (`code2video/animeval.py` mirrors every anim kind) |

## Layers

Common fields: `v`, `kind`, `params`, `start`, `duration`, `chain`, optional `id`, `name`; `children` only on
`group` and `sequence`. `id` names a layer for `ref` values (Layer ID node); an id that a ref uses must be unique in
its composition.

A layer node takes these params as inputs of the same name. Param and field names are snake_case.

| kind | params (default) |
|---|---|
| `text` | `text` (""), `font` ("\"Inter\", sans-serif", bundled), `size` (0.08), `weight` (400), `italic`, `color` (fill, #ffffff), `align` (left/center/right), `line_height` (1.2), `letter_spacing` (0 em), `max_width` (0 = no wrap), `stroke_width`, `stroke_color`, `shadow_color` ("" = none), `shadow_blur`, `shadow_x`, `shadow_y`, `background` (fill, ""), `padding`, `caret` (none / bar / underscore / block), `caret_color`, `caret_blink` (1 s), `variation` ({axis: value}), `font_features` (""), `path` (text on a path, canvas fractions), `path_offset`, `path_loop`, `path_shift` (em), `auto_fit` (none / shrink / scale), `fit_width` |
| `image` | `src` (required), `width` (1), `height` (1), `fit` (contain/cover/fill/none), `radius` |
| `video` | `src`, `width`, `height`, `fit` as image, plus `trim_start` (0 s), `loop` (false), `audio` (false: mix its sound), `volume` (1) |
| `shape` | `shape` (rect, ellipse, polygon, star, line, path, text), `width` (0.2), `height` (0.2), `radius`, `sides` (6), `points` (5), `inner_radius` (0.5), `path` (SVG path in a 0-1 box; keyframes morph), `fill` (#ffffff), `stroke_width`, `stroke_color` (fill), `trim_start` (0), `trim_end` (1), `trim_offset` (0 turns), `trim_mode` (sequential / simultaneous), `dash` ([]), `dash_offset`, `taper_start` (1), `taper_end` (1), `taper_profile` ([], width stops `[[pos, width]]` over the drawn length), `line_cap` (butt), `line_join` (miter); shape `text`: `text`, `font` (Inter, bundled), `font_size` (0.2), `weight`, `letter_spacing`, `glyphs` (written by the render). `line` is drawn with the stroke only (`docs/shapes-text.md`) |
| `background` | `fill` (#000000): fills the canvas |
| `group` | `layout` (none, grid, row, column, split2, split2v, split3, split4), `columns`, `rows`, `gap` (0.02), `area` ([0, 0, 1, 1]), `align`, `justify`, `fill`, `reflow`; `children` are layers whose times are relative to the group start; the group box is the canvas; a wipe preset (Enter / Exit) on a group sweeps over the box of its visible children instead, except on the scenes of a sequence |
| `sequence` | `transitions`: one `{preset, duration, easing?, params?}` per seam (missing = cut); children play one after another, each needs a duration, a transition overlaps the two children by its duration. A child's `start` is ignored. `params` are a WebGL transition's uniforms |
| `adjustment` | none; its chain holds effects only, which apply to every layer below it in the same parent while it is on screen (`docs/effects.md`) |
| `precomp` | `composition` (required, a COMPOSITION), `values` ({} param values for it, may reference this composition's params), `fit` (contain/cover/fill/none: how the nested canvas is scaled into this canvas) |
| `scene3d` | `objects` (list of OBJECT3D: `model`, `primitive`, `camera`, `lights`), `width`, `height` (1), `background` ("" = transparent), `camera` (0), `antialias`, `supersample`, `tone_mapping` (neutral), `exposure`, `shadows` (off), `shadow_map_size`, `engine` (pygfx; raycast, blender), `samples` (128, engine blender), `bloom` (0), `bloom_threshold` (1), `bloom_radius` (0.04); objects also `group`, `instances` and `emitter` (particles). Params of the objects and the 3D meaning of Transform / Animate on them: `docs/3d.md` |
| `captions` | `words` (required, `[{text, start, end, new_page?, keep?}]`, seconds from the layer start), `font`, `size` (0.055), `weight` (700), `color`, `highlight` (none / color / karaoke / pop / marker: each word appears when spoken, wiped in over 0.2 s with a highlighter bar behind it), `highlight_color`, `key_words` (words or phrases to emphasise, separated by commas or lines; without case and punctuation, a CJK one also inside a longer word), `key_color`, `key_scale` (1.25: their size, multiple of `size`), `marker_colors` (marker bar colours cycled per word on a page), `pop_scale`, `pop_from` (pop: the scale the spoken word starts from; 1 grows from full size, below 1 scales in from small), `leave` (page / words: words fade out one by one, 0.12 s apart over 0.3 s each, the last gone at the page end; marker fades the letters, then the bar), `uppercase`, `max_chars` (32), `max_width` (0.8), `max_lines` (2), `page_gap` (0.8 s), `linger` (0.4 s), `position` (bottom / center / top), `margin` (0.1), `align`, `line_height`, `letter_spacing`, `stroke_width`, `stroke_color`, `shadow_color`, `shadow_blur`, `background` (fill), `padding`, `radius`. The layer box is the canvas |
| `chart` | `data` (required, `{labels, series: [{name, values, color?}]}`, or `{"$param": name}` of a json param), `chart` (bar / hbar / line / area / pie / donut / race), `width` (0.8), `height` (0.6), `colors`, `font`, `font_size`, `text_color`, `axis_color`, `grid_color`, `axis`, `labels`, `values`, `legend`, `min`, `max` (unset = auto), number format (`decimals`, `separator`, `decimal_mark`, `locale`, `prefix`, `suffix`), `entrance` (grow / draw / count / none), `entrance_duration`, `easing`, `progress` (0-1, overrides the timed entrance), `bar_radius`, `bar_gap`, `line_width`, `dots`, `inner_radius`, `top_n`, `period` (race: seconds per row), `period_position` (race: bottom / top / none), `background`; a race draws its value axis on top (rescaled to the current maximum) when `axis` is on, and `highlight` is a rank (0 = the leader) |
| `counter` | `from` (0), `to` (100), `value` (unset; shown instead of the count), `count_duration` (1.5 s, 0 = the layer), `delay`, `easing`, number format as chart, `tabular` (true), `font`, `size` (0.15), `weight`, `color`, `letter_spacing`, `shadow_color`, `shadow_blur` |
| `lottie` | `src` (required, media: a Lottie JSON), `width`, `height` (1), `fit`, `speed`, `loop` (true), `segment_start`, `segment_end` (Lottie frames, 0 = end), `frame` (unset; a Lottie frame shown instead of timed playback) |
| `shader` | `code` (GLSL ES 3.00 fragment source; empty = `preset`), `preset` (gradientFlow / grid / noise / starfield), `uniforms` ({name: value}, set as `u_<name>`), `width`, `height` (1), `images` (list of up to 16 media, `u_image0`, `u_image1`, ...) |
| `code` | `code` (required, HTML or JS defining `renderAt(t, params)`), `params` ({}), `width`, `height` (1), `three` (false), `assets` (list of media, `assets[i]` in the script) |
| `spectrum` | `mode` (spectrum / waveform), `style` (bars, mirror, line, circle, loop: a smooth closed outline round the ring whose radius follows the levels, mirrored left to right, stroked `line_width` wide), `levels` (list of 0-1 levels, usually the Audio Bands value), `bands` (0 = one bar per level, else resampled), `smoothing` (across bands), `width` (0.8), `height` (0.4), `fill` (colour or gradient over the box), `gap` (0.3), `rounded`, `min_height`, `line_width`, `inner_radius` (circle), `peak_hold` (s, 0 = no markers), `peak_fall` (levels/s), `peak_color`, `peaks` (filled in by Python), waveform mode: `waveform` (column peaks 0-1), `wave_start` (composition s), `wave_duration`, `dim_color` (part not played yet), `playhead_color`; `layer_start` (filled in by Python). Canvas 2D |
| `cursor` | `style` (arrow / hand / ibeam / touch), `path` (required, `[[t, x, y], ...]`; `[t, ref]` with a point ref goes to an anchor), `easing`, `overshoot`, `clicks` (`[t]` or `{t, x, y}`), `size` (0.045), `color`, `outline`, `shadow_color`, `press_scale`, `press_duration`, `ripple`, `ripple_color`, `ripple_size`, `ripple_width`, `ripple_duration`, `trail` (s), `trail_color`, `trail_width`. Covers the canvas (`docs/layer-details.md`) |
| `callout` | `style` (line / bubble / bracket / lens / box / spotlight), `target` (vec2 or a point ref), `elbow` (vec2), `elbow_offset`, `text`, `subtext`, `font`, `size`, `weight`, `color`, `sub_size`, `sub_color`, `side`, `shoulder` (0 = title width), `line_color`, `line_width`, `dot_size`, `dash`, `arrow`, `ring`, `region` ([w, h]), `radius`, `fill`, `padding`, `zoom`, `lens_size`, `dim`, `dim_color`, `shape`, `text_reveal`, `enter_duration`, `exit_duration`, `easing`, `progress`; `children` (shown by the lens) |
| `particles` | `preset`, `seed`, emitter (`emitter`, `x`, `y`, `emitter_width`, `emitter_height`, `emitter_angle`, `emitter_image`, `emitter_layer`), births (`rate` (animatable), `bursts`, `emit_start`, `emit_end`, `prewarm`), `lifetime`, `lifetime_var`, motion (`speed`, `speed_var`, `direction`, `spread`, `radial`, `gravity`, `drag`, `turbulence`, `turbulence_scale`, `turbulence_speed`), look (`size` (animatable), `size_end`, `size_var`, `opacity`, `opacity_end`, `fade_in`, `fade_out`, `colors`, `color_mode`, `sprite`, `sprite_image`, `softness`, `softness_var`, `streak_length`, `aspect`, `rotation`, `rotation_var`, `spin`, `spin_var`, `flip`, `blend`), `max_particles`, `opacity_scale`. Covers the canvas |
| `device` | `device` (phone / tablet / laptop / browser / monitor / window), `width` (0 = auto), `screen_aspect`, `theme`, `color`, `accent`, `screen_color`, `title`, `url`, `shadow`, `reflection`; `children` are laid out on the screen as their canvas |
| `route` | `points` (required, `[[lon, lat]]`), `bounds` (required, `[west, south, east, north]`), `projection` (equirectangular / mercator), `map` (media), `width`, `height` (1), `fit` (fill), `smooth`, `progress`, `draw_start`, `draw_duration`, `easing`, `line_color`, `line_width`, `glow`, `dash`, `ghost_color`, `marker` (none / dot / arrow / plane), `marker_size`, `marker_color`, `orient`, `stops` (`[[lon, lat, label]]`), `stop_color`, `stop_size`, `font`, `font_size`, `label_color` |

`counter` also takes `style` (plain / roll / flap), `digits` (zero padding), `rounding` (plain: nearest, or reached = the last value the count passed, as roll and flap show it), `roll_time`, `card_color` (flap: colour or gradient over the whole card), `card_gap` (flap: 0.06 em between cards), `card_radius`;
`chart` also the kinds `stacked`, `segments`, `gauge`, `radar` and `highlight`, `highlight_series`, `highlight_at`,
`highlight_color`, `dim_others`, `tooltip`, `tooltip_fill`, `tooltip_color`, `cells`, `cell_gap`, `cell_color`, `start_angle`,
`sweep`, `track_color` (`docs/layer-details.md`).

The text box is as large as its text (or `max_width` wide). Other boxes have the size given by their params.

Fonts: `font` params are CSS font-family lists. The runtime ships Inter, Bebas Neue, JetBrains Mono, EB Garamond (serif), Nunito (rounded), Montserrat (wide), Kaushan Script (brush script),
Noto Sans SC (GB2312 subset; CJK text in any bundled Latin face renders with it), Noto Serif SC (Song style, GB2312
and the 8105 general standard hanzi) and Long Cang (Chinese handwriting, GB2312), and loads every bundled family a composition names, including registry defaults, before the first
frame. A family that is a media reference to a font file (`"input:fonts/Brand.otf", sans-serif`; .ttf, .otf, .woff,
.woff2) is that file, served with the composition's media and drawn by both backends. Other names resolve to the fonts
installed where the page runs.

Values inside `uniforms` (shader) and `params` (code) may be keyframes; the nodes turn a string `"keys: 0: 0; 2: 1"`
into keyframes. Animate targets them as `params.uniforms.<name>` / `params.params.<name>`. `{{name}}` inside `code`
is replaced by the composition param like any other string.

## Chain entries

Applied in order; later entries win.

| kind | params |
|---|---|
| `transform` | on 3D objects see `docs/3d.md`; `x` (0.5), `y` (0.5), `anchor` ([0.5, 0.5], inside the layer box), `scale` (1 or [x, y]), `rotation` (deg, clockwise), `rotation_x`, `rotation_y` (deg), `perspective` (0 = flat; distance as a multiple of the canvas width), `opacity` (0-1), `blend`, `motion_blur` (false; true: this layer and what is inside it blur over the composition's shutter, the other layers stay sharp, `docs/effects.md`), `depth` (0; read only by a parent's camera with parallax: its pan and zoom change act at 1 / (1 + depth)). Only the fields given replace earlier values |
| `animate` | `property`, `value`. `property` is a transform field (`x`, `opacity`, ...; `transform.x` also works; `scale_x`, `scale_y`, `anchor_x`, `anchor_y` drive one axis of `scale` / `anchor`), `params.<name>[.<sub>...]` for a layer param (e.g. `params.fill.stops.1.1`), or `@<id>.<param>` for the chain entry with that `id` (applied before the chain runs). `value` is an ANIM_VALUE, a param reference or a constant |
| `enter` | `preset`, `duration` (0.6 s), `easing` ("auto" = the preset's), `delay` (0 s after the layer start) |
| `exit` | `preset`, `duration`, `easing`; ends when the layer ends |
| `textAnimator` | text layers: `split` (char = grapheme, word, line as Chromium broke the text), `preset` (none, rise, drop, fade, scale, blur, rotate, flip, wave, typewriter, scramble), `mode` (in from the layer start, out ending at the layer end, loop), `duration` (0.5 s per unit), `stagger` (0.05 s), `order` (forward, reverse, center, edges, random), `seed`, `delay`, `easing` (auto), `amount` (1, preset strength), `properties` ({channel: number, [hidden, shown], or ANIM_VALUE in unit seconds}; channels `opacity scale dx dy rotation rotation_x rotation_y blur`, `x` / `y` the same as `dx` / `dy`, distances in em), `characters` (scramble), `perspective` (4 em), `space` (unit / layer: one vanishing point per unit or shared). Channels also `z` (em) and `fill_opacity` (fades a solid fill, keeps the outline). See Text animator |
| `timeRemap` | `speed` (1), `reverse`, `offset` (content s), `curve` (content seconds as an ANIM_VALUE over layer time, one key holds that frame; wins over the rest), `posterize` (content frames per second: the content clock steps at that rate, e.g. 12 for animation on twos; 0 = off). See Time |
| `motionPath` | `path` (SVG path data in canvas fractions) or `points` ([[x, y], ...], `smooth` Catmull-Rom, `closed`), `progress` (0-1 of the arc length; left out = 0 to 1 over the layer with `easing`), `loop` (wrap), `auto_orient` (rotation += tangent angle, 0 = pointing right), `orient_offset` (deg). Sets the transform `x`, `y` |
| `camera` | on a group or precomp: `x`, `y` (content point at the view centre, 0.5), `zoom` (1), `lens` (1; focal length: scales every depth alike, so zoom z with lens 1 / z keeps depth 0 still), `rotation` (deg; the content turns the other way), `preset` (none, pushIn, pullOut, panLeft, panRight, panUp, panDown, kenBurns, dollyZoom over the layer duration; pans zoom in so the edges stay covered; dollyZoom changes zoom by amount and counters it with the lens, so under parallax depth 0 keeps its size and the depths behind it grow when amount < 0), `amount` (0.2), `preset_easing`, `shake` (fraction of height; keyframes make a hit that dies away), `shake_rotation` (deg), `shake_frequency` (3), `seed`, `parallax` (move each child by its transform `depth` instead of the group as one) |
| `effect` | `name` (from `web/runtime/effects.json`, or `custom` with `shader` {glsl, params, pad}) plus that effect's own params, `hold` (frames the WebGL effect keeps its state); runs in chain order in the layer's own space (`docs/effects.md`) |
| `lensFilm` | `exposure`, `glare`, `glare_size`, `softness`, `chromatic_aberration`, `distortion`, `vignette`, `halation`, `halation_size`, `halation_color`, `contrast`, `shadows`, `highlights`, `grain`, `grain_size`, `tone_mapping`; the lens and film stock on the light of the layer's content (`docs/effects.md`) |
| `repeater` | `copies` (3, the original included), `mode` (linear / radial / grid), `x` (0.1), `y`, `rotation`, `scale` (1, per copy), `start_opacity`, `end_opacity`, `delay` (s per copy), `center` ([0.5, 0.5]), `angle` (0 = even circle), `orient`, `columns` (3), `vary` ([{property, from, to, mode linear / pingpong / random, seed}]), `stack` (above / below). Each copy is the layer itself at its own time (`docs/shapes-text.md`) |
| `echo` | `count` (4), `time` (-0.05 s; negative = earlier), `intensity` (0.6), `decay` (0.7), `blend`, `stack` (below / above) |
| `videoMatte` | video layers: `src` (media, a matte video; luma = opacity, frame i on source frame i), `invert`, `fps` (0 = the matte's own) |
| `mask` | `mode` (shape / layer / image), `shape` (rect, roundedRect, ellipse, path), `x`, `y`, `width`, `height` (fractions of the layer box), `rotation`, `radius`, `path`, `feather`, `invert`, `source` (a LAYER, track matte), `matte` (alpha / luma), `src` (media, image mask) |

Blend modes are the core `LAYERS` list: `normal multiply screen overlay darken lighten color-dodge color-burn
hard-light soft-light difference exclusion linear-dodge linear-burn vivid-light pin-light linear-light hard-mix
subtract divide grain-extract grain-merge hue saturation color luminosity`, on both backends. `linear-dodge` is CSS
`plus-lighter`; `linear-burn vivid-light pin-light linear-light hard-mix subtract divide grain-extract grain-merge`
are mixed in a shader with the layers below in the same parent, within the canvas.

### Enter / exit presets and transitions

`web/runtime/presets.json` is the one table for both; Python reads it for node options and validation, the runtime
for rendering. A preset lists the hidden state of some channels; `enter` animates hidden to shown, `exit` shown to
hidden.

| channel | combines | meaning |
|---|---|---|
| `opacity`, `scale` | multiply | |
| `dx`, `dy` | add | offset, fraction of canvas width / height |
| `rotation` | add | degrees |
| `blur` | add | fraction of canvas height |
| `reveal` | minimum | text: fraction of graphemes shown (layout stays fixed); shape: fraction of the outline drawn (trim) |
| `clip_top`, `clip_right`, `clip_bottom`, `clip_left` | maximum | inset of the layer box, 0-1 |

Presets now: `fade`, `slideUp`, `slideDown`, `slideLeft`, `slideRight` (named by the direction of motion),
`scale`, `pop`, `blurIn`, `typewriter` (text), `draw` (shapes: trim paths), `wipeRight`, `wipeLeft`, `wipeUp`, `wipeDown`. Transitions (for
sequences) pair an `in` preset for the next child with an `out` preset for the previous one: `cut`, `crossfade`,
`dissolve`, `slideLeft`, `slideRight`, `slideUp`, `slideDown`, `zoom`; or they are WebGL
shaders over both children (`glsl` and `params` in the entry, 70 of them, listed in `docs/effects.md`).

## Audio tracks

```json
{"v": 1, "kind": "track", "params": {"src": "input:music.mp3", "start": 0, "trim_start": 0, "trim_end": 0,
 "duration": 0, "volume": 1, "gain": 0, "pan": 0, "fade_in": 0, "fade_out": 0, "loop": false, "duck": null,
 "low_cut": 0, "high_cut": 0, "reverb": 0, "reverb_size": 0.5}}
```

| param | meaning |
|---|---|
| `start` | composition seconds where the track starts (inside a precomp: seconds of the nested composition) |
| `trim_start`, `trim_end` | trim in / out in source seconds; `trim_end` 0 = the source end. A loop repeats `[trim_start, trim_end)` |
| `duration` | seconds played; 0 = to the trim out point once, or to the composition end when looping |
| `volume` | linear gain; `gain` dB, may be an ANIM_VALUE over track seconds (0 = the track start) |
| `pan` | balance -1 to 1 (the other channel is lowered; 0 leaves both as they are); may be animated |
| `fade_in`, `fade_out` | linear fades from the track start and before the track stops sounding |
| `duck` | `[{track, depth, threshold, attack, release, lookahead}]`: this track goes down by `depth` dB while `track` (a full track entry) is above `threshold` dBFS (RMS over 10 ms); `attack` / `release` are time constants in seconds, `lookahead` starts the dip early. The driving track is only analysed; connect it to the Composition to hear it |
| `low_cut`, `high_cut` | Hz; what lies below / above is taken away at 12 dB per octave (second-order Butterworth); 0 = nothing |
| `reverb`, `reverb_size` | share of the room in the sound, 0 to 1, and its size: 0 rings for about 0.3 s, 0.5 for 1 s, 1 for 3.5 s |

**A sound that follows the picture.** `gain` and `pan` take a `ref` value (Anchor node, `docs/shapes-text.md`): the Audio Track's `gain` and
`panning` inputs. `measure` `x` with `scale` 2 and `offset` -1 turns the place on the screen, 0 to 1, into the balance, -1 to 1;
`measure` `distance` with a negative `scale` makes a 3D object quieter the farther it is from the camera (`scale` -2: 2 dB for every
unit of the scene; `offset` puts 0 dB at the distance of your choice). The layer is measured at every frame of the film before the mix
(`code2video/render/follow.py`) and the values between frames are interpolated. The track is in the audio list of the Composition the
layer is in.

**The room** (`code2video/render/room.py`): four allpass filters spread the sound, eight delay lines of 10 to 104 ms feed each other through a
lossless mixing matrix, each with a gain that sets the decay and a lowpass that lets the highs die first. The left and right sides feed
different lines and come out of all of them, so the echo is wide. It works on the track as it plays (trimmed, panned, faded, ducked, its
lows and highs cut) and rings on to the end of the Composition the track is in.

The mix (`code2video/render/audio.py`) is done in Python before the frames are rendered and handed to the encoder as
an array (AAC 192 kb/s, 48 kHz stereo):

- Every track and every video layer with `audio: true` is placed sample-accurately: output sample n is composition
  time n / 48000; a source at its native speed is copied sample for sample (no interpolation), so placement is exact to
  the sample. Sources are resampled to 48 kHz by libswresample; mono is copied to both channels at full level.
- Timing follows the layer clocks: start offsets of groups, sequences and precomps, the clipping to the parent's span,
  and time remaps at a constant speed (`speed`, `offset`, `reverse`). A speed other than 1 (also a video's own
  `speed`) resamples the sound, so the pitch changes as on tape. Sound under a remap with a `curve` is
  not mixed (a warning says so).
- Gain and pan automation are sampled 200 times a second and interpolated per sample.
- A lookahead peak limiter keeps every sample of the sum at or below -1 dBFS: the gain ramps down over 5 ms before a
  peak, holds 60 ms, ramps back over 5 ms. A mix without overs passes unchanged (bit for bit); the render report warns
  how many dB were taken off.
- The same inputs give the same bytes (numpy and scipy, fixed order; tested). Two renders of the same composition decode
  to identical audio.
- Memory: the mix buffer (0.37 MB per second of composition), each source file's used range decoded once (0.37 MB per
  second of the range; a file is decoded from its start and only the needed part is kept, in one preallocated
  buffer), and for a ducked track one buffer over its span. Measured: a 10-minute composition with three placements
  of a 20-minute file, one of them ducked: 0.8 GB peak, 7-10 s. Hours-long compositions need a few GB.

A/V sync, measured on the rendered MP4 (clicks and one-frame flashes at the same times, placed by track start / trim,
loops, a precomp offset, beats found by Beat Grid): every sound within one frame of its flash; the remaining offset
is the frame grid (a sound at 2.15 s shows on frame 65 = 2.167 s).

## Files of a render

Render Composition writes the video, and with `master` a master beside it from the same frames and the same mix
(`code2video/render/master.py`), `<name>` being the name of the video without its ending:

| `master` | files |
|---|---|
| `none` | `<name>.mp4`: H.264 4:2:0, 8 bits, AAC 192 kb/s; with `transparent` `<name>.webm`: VP9 with alpha, Opus |
| `prores` | the video and `<name>.mov`: ProRes 422 HQ, 10 bits; with `transparent` ProRes 4444 with alpha. Sound: PCM 24 bits |
| `png` | the video, the folder `<name>` with `<name>000001.png`, `<name>000002.png`...: 16 bits a channel, RGB, or RGBA with `transparent` (straight alpha), and `<name>.wav`: PCM 24 bits |

Colours are Rec. 709, tagged so in the MP4 and the MOV; the pictures hold the same display values. Sound is 48 kHz stereo; its loudness is measured
(`checks` of `c2v_render`) and stays as the mix has it. A film with Captions Layers also gets `<name>.vtt` with a master: a cue for every caption page, with
the words and the line breaks on the screen and the times of the film.

The renderers draw 8 bits a channel. A film with `motion_blur` on its Composition averages its pictures of a frame in floats, and
the masters take that average with its fractions. The conversion from RGB to the 10 bits of the ProRes file is made from 16-bit values.

## Audio analysis

Done by the nodes in Python (`code2video/audiofeatures.py`, numpy + scipy) before anything renders; the results are
plain values in the composition. An audio input is a core `AUDIO` or a `VIDEO`, whose sound is read without its pictures (with a `start`: where it begins in the composition)
or a `C2V_AUDIO_TRACK`, which is analysed as it sounds (trim, gain, loop, ducks) with times from its start.

- **Audio Feature**: RMS over 10 ms every 5 ms of the band (full, low 20-250 Hz, mid 250-4000 Hz, high 4-16 kHz, or
  custom; zero-phase Butterworth, so the envelope does not lag the sound), divided by its loudest value (or not),
  optionally on a 48 dB scale, gated, then an attack / release follower, mapped to `min`-`max`; stored at `rate`
  values per second as an `audio` value with `rest` = `min`.
- **Audio Bands**: N log-spaced bands from a Hann STFT (2048 points) every 5 ms, normalised per band or globally, dB
  scale by default, the same follower; one row per `rate`. The Spectrum Layer draws it; `peak_hold` markers are
  computed in Python from the per-frame rows (a hold needs the past, so the runtime never keeps state).
- **Beat Grid**: tempo, beats, downbeats (the strongest beat of each group of `beats_per_bar`, by level and low end),
  onsets. `method` auto runs librosa in a child process with a numba cache of its own (kernels that another numba /
  numpy version cached in librosa's site-packages crash on load; a crash makes auto fall back) and else the built-in
  tracker; the two give different beats, so set `builtin` to keep a piece's cut times the same everywhere. Built-in: spectral flux (log
  magnitude, 10 ms hop), tempo by autocorrelation weighted toward `bpm_hint`, beats by dynamic programming (Ellis
  2007), moved to the half-period phase when the low end (< 200 Hz) hits there (kick on the beat, hats between). Every
  beat and onset is then moved to the attack in the signal: the steepest amplitude rise within 40 ms at 1 ms
  resolution, interpolated within the millisecond. `info` names the method that ran.

  Measured (20 s click tracks at 48 kHz starting at 0.3713 s, accented downbeats; built-in
  tracker): 90 BPM: 30 / 30 clicks, mean error 0.05 ms, max 0.19 ms; 120 BPM: 40 / 40, 0.07 ms, max 0.08 ms; 150 BPM:
  49 / 49, 0.06 ms, max 0.08 ms; tempo within 0.01 BPM; downbeats right. A synthetic drum loop (kick on the beat, hats
  between, a chord pad) at 128 BPM: 2.9 ms mean, 128.01 BPM.
- **Keyframes** with `time_unit` `beats` and a Beat Grid list in `times` places its keys on beats (Keyframes above).
- **Beat Time** turns a Beat Grid list into numbers for a layer's `start` and `duration`: `time` is beat `beat`
  (0 = the first in the list), `duration` the time from it to beat `beat + length`. A fractional beat lies on the line
  between its two beats (6.5 = halfway from beat 6 to beat 7, a half-beat cut); before the first and after the last
  beat the nearest interval continues. With the downbeats list the numbers count bars. `offset` is added to `time`.
  From beat A to beat B is `beat` A, `length` B - A; beat B less 0.25 s is `beat` B, `offset` -0.25. Other sums of
  the outputs go through ComfyUI's Math Expression node (`ComfyMathExpression`, `values.a` = Beat Time `duration`,
  `expression` `a - 0.25`): a hold that ends a quarter second before the exit layer starts.
- **Word Timings** reads any form the Captions Layer reads and gives the normalised word list, the time of one word
  (first occurrence of `word`, case and punctuation ignored, or the `index`-th), and sentence / phrase start times
  (after . ! ? or a new caption page; phrases also after , ; : and pauses of `pause` s); `offset` makes them
  composition seconds.
- **Transcribe (Whisper)** needs `openai-whisper` and a checkpoint in
  `~/.cache/whisper` or `models/whisper` (loaded by file path, so nothing is downloaded); it gives word timings with
  Whisper's word timestamps (alignment heads of the named model). With a `language` set,
  it also detects the spoken one, and `c2v_check` warns when the two differ.

## Composition params

```json
"params": {"title": {"type": "string", "default": "Hello", "label": "Headline", "doc": "the first line"},
           "accent": {"type": "color", "default": "#7fe9ff"}}
```

Types: `number`, `int`, `string`, `color`, `bool`, `json`; optional `min`, `max` and `step` (the limits of a number), `options` (the list of allowed
values, `["A", "B"]`; the default is one of them, and the form shows a list to choose from), `label` (the name
shown to people; without it, the param's name), `labels` (the label in other languages, `{"zh": "标题"}`: the form shows the one of
ComfyUI's language), `doc` (the tooltip of the field) and `docs` (the tooltip in other languages, written like `labels`). Names start with a
letter or `_`. A reference to an undeclared name is an error. Values come from, in order: the declaration's
`default`; for a nested composition, the precomp's `values`; `param_values` on the render nodes (or the
`values` argument of the Python API). The agent tools, describe and the film's poster read the Render Composition
node's `param_values` too, and lay the values they are given over them. Python substitutes them before rendering; the runtime substitutes them too
when a host loads an unresolved composition (both give the same frames, tested).

## Media references

A composition never embeds media. `src` (and every param of type `media`) is a reference string:

| reference | resolves to |
|---|---|
| `input:<path>` / `output:<path>` / `temp:<path>` | a file under that ComfyUI folder, forward slashes |
| `<path> [input]` / `<path> [output]` / `<path> [temp]` | the same, as ComfyUI annotates file names |
| `sha256:<hex>.<ext>` | a file in the media store, named by the SHA-256 of its bytes |
| `file:<absolute path>` | a file anywhere; only when the resolver allows it (Python API), never in nodes |

The media store is `<ComfyUI temp>/code2video/media/`. IMAGE and VIDEO inputs of the layer
nodes are written there (IMAGE as PNG, a non-file VIDEO as H.264 MP4) and referenced by hash; a VIDEO that is a
plain file under input / output is referenced in place. ComfyUI clears its temp folder at start, so a composition
exported as JSON stays portable only with `input:` / `output:` references. A bare file name is an error with the fix
`input:<name>`; the nodes accept bare names and convert them.

## Validation

`code2video.schema.validate(comp, values=None, media_exists=None)` returns a `Report` of issues, each with a path
(`layers[2].chain[0].params.x`), a message and, where possible, a fix. Errors stop the render nodes and JSON to
Composition; warnings are listed. Errors: unknown kinds, unknown fields and params (with "did you mean"),
missing required params, wrong types, out-of-range numbers, bad colours / easings / media references, missing
media, decreasing key times, undeclared params, sequence children without duration, precomp values for undeclared
params, param values that name no declared param or do not fit its type, `min`, `max` or `options`, animate paths
that name nothing. Warnings: odd canvas size, layers that start after the end or show for
under 0.25 s, presets on a layer kind they do not act on, extra transitions.

The runtime additionally refuses unknown or unimplemented kinds when loading and returns unknown params as
`warnings` from `c2v.load`.

## Versioning

Every object carries `v`. Version 1 is the only one. A change that old files cannot satisfy gets a new version
number, a migration function from the previous one, and both versions in `SUPPORTED_VERSIONS` until the old one is
dropped. Adding a kind, a param with a default, a preset or an easing does not change the version.

## Text animator

The text kind lays the whole text out first; the animator measures, on an untransformed copy, which line each
grapheme landed on, and rebuilds the text as one block per line (no wrapping inside, so Chromium's breaks are kept),
words as inline blocks, graphemes (Intl.Segmenter, so emoji with modifiers and combining marks stay whole) as spans.
Units are graphemes without whitespace, words (word-like segments with their punctuation, split where a line breaks
them) or lines. Unit i starts at `delay + rank_i x stagger` (`out`: so that the last unit ends `delay` before the
layer end); its progress over `duration` drives the preset between its hidden state and shown. `typewriter` shows a
unit once it starts (so `stagger = delay = d / n` matches the enter preset `typewriter` of duration d on text
without spaces), `scramble` draws seeded random characters while a unit runs (fixed width), `wave` moves units
along a sine. Several animators on one layer combine (opacity and scale multiply, the rest add); an enter / exit
`reveal` (the typewriter preset) still applies per grapheme. The structure is rebuilt only when the text or its
style changes; every frame rewrites all unit styles. Kerning across unit boundaries is lost, as in every per-letter
animator.
