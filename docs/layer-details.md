# Cursor, callout, particles, devices, routes, counter and chart styles, hand-off nodes

A param has one name everywhere: the node input `line_width`, the key `line_width` in the composition JSON, and `params.line_width` in
Animate.

| Node | Category | In | Out |
|---|---|---|---|
| `C2V_CursorLayer` (Cursor Layer) | Code2Video/Layers | style, path (`t: x, y` or `t: @N` lines, or JSON), anchors (Autogrow of C2V_ANIM_VALUE), clicks, size, color, easing, overshoot, ripple*, trail*, press* | C2V_LAYER |
| `C2V_CalloutLayer` (Callout Layer) | Code2Video/Layers | style, text, target (`x, y`) or target_anchor (C2V_ANIM_VALUE), elbow (`x, y`), elbow_offset, font, subtext, side, shoulder, line / dot / ring, dash, arrow, region, zoom, lens_size, dim, text_reveal, enter / exit, source (C2V_LAYER for the lens) | C2V_LAYER |
| `C2V_ParticlesLayer` (Particles Layer) | Code2Video/Layers | preset, seed, emitter, x, y, rate, bursts, colors, every param below, emitter_image, sprite_image + sprite_mask | C2V_LAYER |
| `C2V_DeviceMockup` (Device Mockup) | Code2Video/Layers | device, screen (C2V_LAYER, IMAGE or VIDEO), screen_fit, width, screen_aspect, theme, colours, title, url, shadow, reflection | C2V_LAYER |
| `C2V_RouteLayer` (Route Layer) | Code2Video/Layers | points (`lon, lat` lines), bounds (`west, south, east, north`), projection, map (IMAGE) or map_src, stops (`lon, lat, label`), drawing and marker params | C2V_LAYER |
| `C2V_BatchToLayers` (Batch To Layers) | Code2Video/Composition | images, masks, mode (sequence / stack / stagger), image_duration, transition, transition_duration, interval, times, fit, width, height, start, easing, transition_params | C2V_LAYER |
| `C2V_DepthSplit` (Depth Split) | Code2Video/Composition | image, depth, layers, near, split, softness, max_depth, fit, overscan | C2V_LAYER (group), IMAGE, MASK |
| `C2V_EffectStack` (Effect Stack) | Code2Video/Effects | layer, stack, time_offset, time_scale, hold | C2V_LAYER |

Changed nodes: Video Layer has `mask` (MASK batch, 1 = shown), `mask_video` (VIDEO) and `mask_invert`; Counter Layer has
`style`, `digits`, `roll_time`, `card_color` (a colour or a gradient over the card), `card_gap`, `card_radius`; Chart Layer has the chart kinds `stacked`, `segments`, `gauge`,
`radar` and the highlight / tooltip, cell and gauge params; Effect has `image` and `image_param`; Render Layer has
`alpha` (straight / premultiplied).

Examples: `examples/api/cursor_callout.json`, `particles.json`, `device_mockup.json`, `route_map.json`,
`counter_chart_extras.json`, `handoff.json`; benchmark pieces in `examples/api/bench/` (B03, B04, B06, B08, B09 of
the benchmark).

## Cursor

The layer covers the canvas. `path` lists waypoints `[t, x, y]` (seconds from the layer start, canvas fractions of the
pointer tip); between two waypoints the tip moves with `easing` (a waypoint's own `easing` wins), before the first and
after the last it holds. `overshoot` (0-3) runs each move past the waypoint and back (1 is about 10 % of the move).
`clicks` are times (or `{t, x, y}`); at each one the pointer sinks to `press_scale` over 40 % of `press_duration` and comes
back, and a ring (`ripple_width` 0: a disc) grows to `ripple_size` over `ripple_duration` while fading. `trail` draws the
path of the last seconds behind the tip. A waypoint may be an anchor: `[t, ref]` / `{t, at: ref}` with a ref of
measure `point` (node: a path line `seconds: @0` and an Anchor on `anchor0`); the pointer goes to where the anchor is
on the current frame. Styles: `arrow`, `hand` (pointing finger), `ibeam`, `touch` (a dot); the
shapes are drawn here, no system cursor artwork.

## Callout

The layer covers the canvas. `target` is the point it refers to, `elbow` where the leader bends and the label sits
(canvas fractions; both animatable). `target` may be an Anchor of measure `point` (the node's `target_anchor`): the
callout then points at a chart bar, a shape's head or a text's last letter wherever it is; `elbow_offset` makes
`elbow` an offset from the target so the label travels with it. Styles:

| style | draws |
|---|---|
| `line` | a dot (and a ring) on the target, the leader to the elbow, a shoulder as long as the title (or `shoulder`), the title above it and the subtext below. `arrow` turns it round: the shoulder under the text first, then from its far end a leader that grows into an arrowhead on the target. `dash` makes the lines dashed |
| `bubble` | a box (`fill`, `radius`, `padding`) centred on the elbow with a tail to the target |
| `bracket` | a bracket the height of `region` beside the target, a tick, the text |
| `box` | a frame round `region` (rect or ellipse) that draws itself, the label above it on `fill` |
| `spotlight` | the canvas outside `region` dimmed by `dim` in `dim_color` |
| `lens` | a circle on the elbow showing the callout's children `zoom` times enlarged round the target, a small circle on the target and a leader between them |

Timing: over `enter_duration` the dot pops (0-20 %), the leader draws (15-50 %), the shoulder (45-70 %), the title
appears (55-90 %) and the subtext (70-100 %); `text_reveal` is `words` (one after another, grey to the colour),
`wipe`, `fade` or `none`. The exit runs the same backwards over `exit_duration` before the layer ends; `progress`
overrides both. The lens shows the callout's children (the node's `source`: usually a copy of the layer below). The
node adds a time remap with `offset` = the callout's start to that copy, so it shows the same moment as the layer below.

## Particles

Every particle is a closed-form function of its birth time, the seed and its age, so any frame renders alone (forward
and reverse identical, tested).

- Births: steady `rate` per second from `emit_start` to `emit_end` (-1 = layer end), started `prewarm` seconds before
  the layer; `bursts` `[[t, count]]`. Particle i of the steady stream is born at `emit_start - prewarm + i / rate`.
  An animated rate (keyframes, an Audio Feature, through the param or Animate on `params.rate`) gives birth i where
  the integral of the rate reaches i, from a table of the integral on a quarter-frame grid: still a closed form of
  the time, so any frame renders alone.
- Lifetime `lifetime x (1 +- lifetime_var)`. Alive count is constant (`rate x lifetime`) once warmed up when
  `lifetime_var` is 0; a particle at age 0 with `fade_in` > 0 is invisible.
- Birth place: `point`, `line` (`emitter_width` long), `box`, `circle` (filled), `ring` (outline), `image` (opaque
  pixels of `emitter_image`, sampled on a 256 x 256 grid, over the emitter box or the canvas), turned by `emitter_angle`
  round (`x`, `y`); `layer`: 600 points spaced along the drawn outline of the Shape layer `emitter_layer` (an id),
  where that outline is on the current frame (shape `text`: the letters; a trimmed outline emits only where drawn).
  The particles layer is evaluated after that shape (the ref order). `x` and `y` may be animated: a particle is born where the emitter was at its birth time.
- Motion: speed (fraction of the canvas height per second) in `direction` +- `spread` / 2 (or away from the emitter
  centre with `radial`); `gravity` [x, y]; linear `drag` k in closed form, `v = v0 e^-kt + g/k (1 - e^-kt)`,
  negative k accelerates (starfield). Turbulence adds a seeded 2D noise field displacement (`turbulence` amplitude,
  `turbulence_scale` feature size, `turbulence_speed` evolution), ramped in from birth.
- Look: `size` -> `size_end` (an animated `size`, by keyframes or an Audio Feature, is followed by every living particle at once: dots that
  pulse with the bass), `opacity` -> `opacity_end` over life, `fade_in` / `fade_out`, `colors` picked per particle
  or run through over life (`color_mode`), `rotation`, `spin`, `flip` (flutter round an in-plane axis), sprites `dot`,
  `square` (`aspect`), `glow` (`softness`), `streak` (oriented along the velocity, `streak_length` seconds of motion),
  `image` (tinted); `blend` `add` adds the particles' light inside the layer (set the layer's Transform blend to
  `linear-dodge` to add it to the layers below as well); `max_particles` keeps the youngest; `opacity_scale` fades the
  whole system; `twinkle` (0-1) dips each particle's opacity `twinkle_speed` times a second at its own phase.
- Presets (`presets.json` `particles`): confetti, confettiBurst, burst (small pieces thrown out of the emitter area
  once: put the layer's start, or `bursts`, where a count lands), twinkle (small twinkling points over the canvas), snow, dust, sparks, bokeh, embers, starfield. A preset
  fills the params the layer does not set. The node writes every input it is given, so an API prompt leaves out what the preset decides, and on the
  canvas the fields hold the preset's values (`agent/api_to_workflow.py` `preset_values`). A connected `emitter_image` or `sprite_image` sets
  `emitter` or `sprite` to `image`.

Renderer: WebGL2 instanced quads on the layer's own canvas. Drawing tens of thousands of particles this way takes a
small part of the seek, many times less than canvas 2D would; the simulation (JS) takes most of it.
`c2v.util.particlesAt(params, ctx)` returns the particle list for tests.

## Device mockups

A `device` layer holds its children on the screen: `node.childScope` (a runtime hook added for this) gives them a
canvas the size of the screen in pixels, so a child at `x 0.5, width 1` fills the screen whatever the device. The
screen clips them with its corner radius. Frames are generic shapes drawn with SVG and DOM: phone (side buttons, a
camera pill), tablet, laptop (lid and base), browser window (traffic-light dots, a tab with `title`, an address bar
with `url`), monitor (on a stand), app window (title bar). `width` 0 sizes a phone or tablet to 80 % of the canvas
height and the others to 60 % of its width; `screen_aspect` overrides the screen's aspect. `shadow`, `reflection`
(a glare across the screen), `theme`, `color`, `accent`, `screen_color`. Tilt it in 2.5D with Transform
(`perspective`, `rotation_x`, `rotation_y`). The node makes an IMAGE or VIDEO into a layer that covers the screen
(`screen_fit`).

## Routes

`points` are lon / lat; `bounds` the lon / lat of the map box edges (west, south, east, north); `projection`
`equirectangular` (x and y linear in lon and lat) or `mercator` (Web Mercator y). `map` is drawn stretched over the box
(`fit` fill keeps the bounds on the box edges; with the other fits the route follows the image's displayed rect).
`code2video.kinds.route.project()` places a point the same way. The route draws over
`draw_duration` (or by `progress`) along its length, smooth (Catmull-Rom) or straight; `glow`, `dash`, `ghost_color`
(the whole route faint underneath); the `marker` (dot, arrow, plane) sits on the head and turns along the route; each
stop gets a pin and its label when the head reaches it. No tiles, no network.

## Map regions

The `regions` layer (Regions Layer node) fills polygons: the countries of the world that come with the pack, or your
own geometry: a GeoJSON file (FeatureCollection,
Feature, Polygon or MultiPolygon) projected with `bounds` and `projection` exactly as a route (same `project()`), so a
route and regions with the same bounds and box line up; or an SVG file whose `<path>` elements fill the box through
its `view_box`. The geometry is read once by the node and stored in the layer as `shapes` [{id, d, name?}] (path data
in `view_box` units, 0-1 of the box for GeoJSON). A region's id is the GeoJSON property `id_key`, else the feature id,
else `iso_a3` / `name` / ...; an SVG path's `id`.

Every region starts with `fill` (a step at 0 with duration 0 sets colours per id) and keeps its border
(`stroke_color`, `stroke_width`). `steps` change regions over time: `[{at, fill?: {id: colour}, opacity?: {id: 0-1},
duration?, easing?}]` in time order; from `at` the listed regions move from what they showed to these values over
`duration` (default 0.5 s; 0 = a cut), the others keep theirs, and a step that starts while an earlier one is still
moving takes over from the value reached. Each region publishes the anchor `region_<id>` (its bounding-box centre) for
labels and refs. Nothing is fetched.

With `src` empty the node uses the bundled countries: Natural Earth Admin 0 countries
(v5.1.2, 246 countries, simplified and rounded to 0.01 degrees,
`code2video/data/ne_admin_0_countries.geojson.gz`, 421 KB; how it is simplified: `THIRD_PARTY.md`). Region ids are ISO 3166 alpha-3 codes (`FRA`, `JPN`; the few without one use Natural Earth's ADM0_A3, such as
`IOA`, `ATC`, `BRT` Bir Tawil). `countries` picks the countries to draw (ISO alpha-3
or alpha-2 codes or English names, comma separated; empty = all); in `steps` the countries can be named
the same way, and the node turns them into the alpha-3 id. A world map with five countries lit one after another is
the default `bounds` and five `steps`. The map is cut at its box (`width`, `height`). Zoom with Transform `scale` and `anchor` on the layer, or draw only a region
with tighter `bounds` (with `mercator`, keep the bounds inside latitude -85..85).

The borders are Natural Earth's data. When a film needs other borders, give your own GeoJSON or SVG in `src`; it is
read exactly as before.

Both backends draw the same paths. The scene `lf_regions_world` (the whole world, five countries lit, a zoom to
East Asia) matches Chrome at 1920x1080 within the geometry thresholds (SSIM 0.992-0.998, mean 0.27-0.97); at the
480x270 reference size the 245 sub-pixel borders anti-alias differently (SSIM 0.974, mean 2.5 on the whole world), so
it is compared in the text class.

## Chart data over time

`steps` on a chart (Chart Layer `steps` input) changes its data inside the same chart: `[{at, data, duration?,
easing?}]` in time order, `data` as the `data` input (CSV or JSON in the node). From `at` every value moves from the
data shown before to the step's data over `duration` (default 1 s; 0 = a cut) with `easing` (default
easeInOutCubic). Marks present on one side only grow from 0 or shrink to 0; labels and series names switch at the
halfway point; the value axis follows the moving values unless `min` / `max` are set. Every chart kind takes steps
(bars change height, lines change shape, slices resize).

## Counter styles

`style: roll` draws each digit in its own clipped cell as a strip 0-9 that moves (an odometer: a digit moves while the
digits below it carry), `flap` as a split-flap card whose top leaf flips down onto the next digit. `roll_time` < 1
squeezes each one-unit move into the end of its step (snappier). `digits` pads the integer part with zeros (also for
`plain`). Separators, the decimal mark, prefix and suffix stay fixed between the cells; leading zeros beyond `digits`
are blank.

`text` turns a roll or flap counter into a letter board (a split-flap departures board): one cell per character,
each stepping through `characters` (wrapping round) from its `from_text` character (default the first of
`characters`) to its own, one step every `step_time` seconds, cell i starting `delay + i x stagger` after the layer
start. A cell whose character is already right does not move, so a second counter with `from_text` set to the first
one's text flips only the characters that change. `from` / `to` are ignored.

## Chart extras

- `highlight` (label index), `highlight_series`, `highlight_at`: from that time the mark turns `highlight_color` and the
  others fade to `dim_others`; a tooltip (`tooltip` template with `{label}`, `{value}`, `{series}`, `tooltip_fill`,
  `tooltip_color`) pops with its arrow tip on the top centre of the bar (horizontal bars: its end; lines: the point;
  pie: the slice's outer middle). `node.chartTip` holds the anchor for this frame.
- `stacked`: the series stacked in one bar per label.
- `segments`: one row per label, `cells` cells lit `round(value / max x cells)` with the value counting up beside
  (`max` defaults to the largest value; set 100 for percentages). The draw entrance staggers the rows.
- `gauge`: the first value as an arc from `start_angle` over `sweep` (360 = a ring), `inner_radius` sets the thickness,
  `max` (default 100), the value in the middle.
- `radar`: labels are axes, one translucent polygon per series growing from the centre, four grid rings.
- Anchors (`docs/shapes-text.md`, Anchors): every mark publishes `tip<s>_<i>`, the point its tooltip points at (top
  centre of a bar, a line or radar point, the outer middle of a slice, the lit end of a segments row), plus `bar<s>_<i>`
  and `point<s>_<i>`; the tooltip itself is `tooltip`. The highlight tooltip is drawn on the highlighted mark's
  `tip` anchor, and a Callout (`target_anchor`) or a Cursor waypoint (`t: @0` with `anchor0`) points at the same
  anchor through an Anchor node with the chart's Layer ID.

## Hand-off from generative models

- **Video with alpha.** A file with an alpha channel (ProRes 4444 `.mov`, VP8 / VP9 `.webm` with alpha, PNG or
  Animation `.mov`) keeps it: its frames are extracted as PNG (others as JPEG) and the layers below show through. A
  VIDEO input that is trimmed or cropped is written to an H.264 MP4 first and loses its alpha; give the file itself.
  A VIDEO made from RGBA images (core Join Image with Alpha, then Create Video) is written to a ProRes 4444 `.mov`
  and keeps its alpha.
- **Image sequences.** Video Layer `src` with a printf number, `plates/frame_%04d.png`, plays the numbered files in
  that folder from the lowest number at `fps` (frame i at i / fps, then frame-exact like any video); a gap in the
  numbering is an error naming the missing frame. `alpha` straight (PNG) or premultiplied (colours already
  multiplied by alpha, divided once on load). The node copies the PNG data into a PNG `.mov` in the media store
  without decoding (300 RGBA frames at 1080 x 2016: 0.3 s, +21 MB peak, as large on disk as the PNGs);
  premultiplied decodes, divides and re-encodes one frame at a time (44 s, +139 MB). The render extracts one frame
  at a time into the frame cache (19 s, +163 MB), so the length of a sequence costs disk, not memory. The other way,
  an IMAGE batch with a MASK (core Create Video at a frame rate into `video`, the MASK into `mask` with
  `mask_invert` for Load Image masks, or Join Image with Alpha before Create Video), holds the whole batch in memory
  as float32: 300 frames at 1080 x 2016 are 7.3 GB of IMAGE and 2.4 GB of MASK.

- **Video mattes.** The `videoMatte` chain entry (Video Layer `mask` / `mask_video`) multiplies the video by the luma of
  a matte video, frame i of the matte on frame i of the source; trim_start, speed, loop and time remaps apply to both. A
  MASK batch is encoded (H.264, CRF 1, grey) at the source's frame rate first. Python extracts the matte frames like
  the video's (`/vf/...`); without that step the runtime seeks a `<video>`. The matted frame is composited in the
  video layer's update, before the seek resolves, so effects on the layer see it. For "text behind the subject": the
  video, then the text, then the same video with the subject matte on top.
- **Batch To Layers**: one image layer per image of the batch: `sequence` (a slideshow with `transition`, its
  `easing` and `transition_params` at every seam), `stack` or `stagger` (a group), `times` for per-image start and duration.
- **Depth Split**: K layers far to near. Band edges are depth quantiles (`split: even`: equal ranges). Layer i is opaque
  where the depth is at or nearer than its band's far edge, ramped over `softness`; the farthest is opaque everywhere.
  What a nearer layer covers is filled on the layers behind by pull-push: the visible colours are averaged down an
  image pyramid and pushed back into the hole, so holes take their edge colours, smoothly stretched. This is not
  inpainting; for clean reveals inpaint upstream and connect the inpainted picture as `plate` with the inpainted area
  as `plate_mask`: where a pixel is nearer than a layer's band and the mask is 1, that layer shows the plate, so the
  layers behind a subject hold the background instead of the subject's edge. Each layer gets a transform `depth`
  (nearest 0, farthest `max_depth`) for the Camera's parallax and `overscan` scale. Stacking the layers gives back the
  image (tested).
- **Render Layer alpha** is straight (unpremultiplied), measured: a white rect at 50 % opacity comes out RGB 255,
  MASK 0.5. That is what Image Composite Masked and Join Image with Alpha expect. `alpha: premultiplied` multiplies
  the colours by the alpha.
- **Effect image inputs**: Custom Effect params may be `{"type": "image"}`: the shader gets `sampler2D u_<name>`, the
  value is a media reference (the Effect node's `image` input sets the param named by `image_param`). The picture is
  sent to the page inline (a data URL, written by a preparer) and uploaded once per picture.

## Effect stacks

`presets.json` `effect_stacks` are named lists of effect entries built from the catalogue: `glitchTitle` (slices, RGB
bands and blocks that jump every 3-4 frames and settle clean after 0.9 s), `glitchLoop` (steady RGB split and
scanlines), `lightLeakWarm`, `lightLeakCool` (1.6 s leaks), `filmLook`, `oldFilm` (sepia, grain, flicker), `vhs`.
The Effect Stack node appends them as ordinary effect entries; keyframe times are shifted by `time_offset` and
stretched by `time_scale`; `hold` (frames) sets every entry's `hold`, so the whole stack keeps one state for that
many frames and jumps together (glitch steps: B09). A new stack is a JSON entry, no code.
