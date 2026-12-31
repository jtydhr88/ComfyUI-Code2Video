# Native renderer

The native backend draws compositions in Python: Skia for vectors, images and glyphs, HarfBuzz for shaping, ANGLE
(comfy-angle) for the GLSL effects and transitions, no browser. It reads the same `Prepared` composition the Chrome
page gets (params substituted, media resolved, video frames extracted by `prepare()`), so schema, nodes, examples,
audio and encoding are shared.

Pixel-exact parity with Chrome is not a goal; frames must look right (tolerances below), be the same in any seek
order, and not flicker.

## Using it

```python
render_video(comp, "out.mp4", backend="native")        # auto / chrome / native; raster: auto / gpu / cpu
render_frames(comp, [0, 1.5], backend="native")
render_range(comp, frames, backend="native", transparent=True)   # straight alpha
check_determinism(comp, backend="native")
```

The render nodes (Render Composition, Render Frames, Render Layer) use `auto`: the native backend when its packages
import and it draws every layer of the composition, else Chrome when Chrome is installed. In Python an
explicit `native` refuses a composition with anything it does not draw and names each layer:

```
the native backend cannot draw this composition:
  layers[0] (code 'Total'): code that uses three.js (the native backend runs JavaScript that draws on a 2D canvas, with pictures as assets)
The render nodes draw it with Chrome. To draw it without Chrome, remove these layers.
```

`auto` falls back to Chrome for such a composition (and when the native packages are missing) and says so in the
warnings; when Chrome is not installed either, the error says that nothing can draw it and what is missing. Check
Composition lists what the native backend would refuse as `info:` lines.

Install: `pip install -r requirements.txt` (the native packages are marked for Python 3.11 and newer). Without these
packages the pack imports and the Chrome backend works (`tests/test_no_native.py` blocks the imports and checks it); without Chrome the pack imports and renders
natively (`tests/test_no_chrome.py` hides Chrome from the lookup and checks it).

## Module layout

```
code2video/render/
  backend.py          auto / chrome / native, fallback rules
  workers.py          worker processes: launch, shared-memory frames, timeouts, reaping (see below)
  worker_host.py      the side inside the worker process: protocol, serve loop (standard library and numpy only)
  tree.py             a process that ends together with its children (workers, scripts of c2v_model)
  blender/            find.py (which Blender), pool.py (the kept Blender process); the rest runs inside Blender: worker.py
                      (start), handler.py (operations), stage.py (one scene, one frame), build.py (meshes, materials),
                      apply.py (placement, camera), lights.py, post.py (compositor), nodes.py (node helpers)
  renderer.py         render_video / render_frames / render_range / check_determinism, native branches
  native/
    __init__.py       available(), missing(); NativeSession imported lazily (no skia needed to import the package)
    registry.py       LayerKind, ChainKind (base classes with every hook), native_layer / native_chain / native_anim
    check.py          uncovered(comp): what a composition uses that the native backend does not draw (no skia)
    session.py        NativeSession: tree, frames, static underlay, motion blur, determinism check
    thread.py         the render thread (c2v-render): Skia and ANGLE contexts live there
    tree.py           Node, Scope, build(): times, frame spans, seam enter / exit entries, precomp scopes
    evaluate.py       State, Ctx, evaluate(): chain hooks in seek.js order; REF_PASS (refs)
    chain.py          transform, animate (@id), enter / exit presets
    compositor.py     matrix, isolation, opacity, clip, blur, the 26 blend modes, effects / pixel-op hooks
    surfaces.py       Raster: GPU (Ganesh on a moderngl GL context) or CPU, surfaces, readback
    cache.py          LRU budget: decoded media (512 MB)
    values.py         colours, lerp, param refs, ANIM_VALUE samplers, registry defaults
    paint.py          colours, fills, linear / radial gradients
    paths.py          SVG path parser, polygon / star points
    text/             fontbook, shape (HarfBuzz), breaker, layout; public API in text/__init__.py
    gl/               context (ANGLE EGL / GLES), fx (effects/compositor.js pass chain), transition (gl-transitions)
    kinds/            one module per family: shape, text, media, group, effects
```

## What it draws

Every kind of the schema has a native implementation (`tests/native/test_coverage.py`); what is refused is a feature
inside a kind, found by `check.py`.

| Native | Drawn by Chrome or refused |
|---|---|
| every layer kind: background, shape (every shape, trim, dashes, caps, joins, morphs, shape text, conic gradients, head / tail anchors), text (every param, text on a path, caret, variation, font features, auto_fit, bidi, UAX #14), captions, image, video, group (with `layout`), precomp, sequence, adjustment, shader, lottie, chart, counter, cursor, callout, device, route, particles, spectrum, scene3d and the 3D objects (model, primitive, camera, lights); every chain entry: transform, animate, enter, exit, effect (all, custom, hold), mask (in chain order among effects), videoMatte, timeRemap, motionPath, camera, textAnimator, repeater, echo; every value kind: keyframes, oscillator, spring, math, audio, ref; audio tracks (mixed by Python for both backends) | `code` layers that use three.js, WebGL, an HTML document, pixel readback or timers; Lottie files using text on a path, text baseline shift or right-to-left / complex-script text; in a native render Check Composition also refuses FBX models in scene3d (convert to GLB) and explicit bidi controls (U+202A-202E, U+2066-2069) in a text |

## Code layers

A Code Layer's JavaScript runs in QuickJS, compiled to WebAssembly (`code2video/vendor/quickjs/`) and executed by wasmtime,
in a worker process of its own (`code/worker.py`; `code/client.py` is the ComfyUI side). `code/shim.js` is the page it
sees (a 2D canvas, `Path2D`, `OffscreenCanvas`, `Image`, `assets`, `document.getElementById('stage')`), and turns canvas
calls into a flat list of drawing commands; `code/player.py` replays them with Skia on the layer's own surface, still in
the worker. The finished picture comes back through shared memory and goes through transforms, effects, masks and
blending like any other layer.

- **Contract** (the same script runs on both backends): `renderAt(t, params)`, optional `ready()`, both may be async.
  `t` is the layer's time in seconds. The canvas and its state are clear before every call; `Math.random` is seeded by
  the frame and `Date.now()` / `performance.now()` read `t`. `params` are fresh on every call. `layer` holds `width`,
  `height`, `fps`, `duration`, `frame`. `assets[i]` is `{name, type, url, width, height}` and goes into `drawImage`
  directly or through an `Image` with `src = assets[i].url`.
- **Canvas**: paths (`Path2D` with SVG data and `addPath` with a matrix included), transforms, clip, dashes, linear /
  radial / conic gradients, patterns, shadows, the 26 composite modes, the CSS filter functions, images and other
  canvases, `fillText` / `strokeText` / `measureText` / `letterSpacing` with the pack's fonts, then system fonts. (In the
  Chrome backend a script sees system fonts only.)
- **Language and text**: ECMAScript 2025, `structuredClone`, `btoa` / `atob`, local time in the machine's time zone.
  `toLocaleString` and `Intl.NumberFormat` write what Chrome writes for `en`, `zh-CN`, `ja` and `ko` (decimal, percent, and in `en`
  currency; `minimumFractionDigits`, `maximumFractionDigits`, `useGrouping`), `toLocaleDateString` and `Intl.DateTimeFormat` for
  `en-US` with `weekday`, `month`, `day`, `year`; without a locale it is `en-US` on every machine, on both backends (`code/compat.js`, Chrome's `--lang`).
- **Everything else a browser has** (`code/browser.json`: every name on Chrome's window, document, canvas and built-in
  objects) stops the script when it is touched, also inside `try` or `typeof`,
  so a script never draws something other than Chrome would. `auto` then renders the composition in Chrome and says
  so in the warnings; `native` names the API. `check.py` finds the common ones (three.js, WebGL, `getImageData`, timers, the
  DOM) in the source before anything is drawn.
- **Boundary**: the engine is linked with one function of ours (text sizes, colours, the time zone) and five WASI calls
  answered with constants (a clock at 0, no files). A layer's script has 256 MB of memory and 5 s per frame, its drawing
  another 5 s: the worker stops by itself between commands, and is killed 1 s later when a single Skia call does not
  return (a self-crossing path of 3000 points can take 2 s, one of 400,000 a minute, so no limit on the size of a command
  keeps to a time). ComfyUI's interrupt kills it too. The worker is also killed past 2 GB; all code layers of a
  composition share 128 million pixels of canvases and patterns, and a layer has at most 8192 pixels on a side; a text holds 2000 characters, a colour 200, a font or
  filter 500, a `Path2D` string 1,000,000, a frame 4 million words of drawing commands. An error stops the render with
  the layer's name, the time, the limit or the script's line.
- **Memory**: nothing a script makes reaches ComfyUI's process but its picture, console notes and text boxes. When the render
  ends the worker drops the scripts, canvases and caches; it leaves when it kept more than 300 MB, else after
  30 s without work.
- **Order**: the determinism check draws its frames forward, in reverse, and each once with a fresh script. The
  pictures of a frame have to be equal to the last bit.
- **Kept pictures** (`code/store.py`): Render Composition, Render Frames and Render Layer read the pictures of Code Layers
  back from `<user folder>/__code2video/layers/`. A set there holds all pictures of one Code Layer in one film. Its folder
  and its files are named by a SHA-256 over the renderer, the script, fonts and assets and over everything the script was
  called with from the layer's first frame on: size, frame rate, length, content time, frame and `params`. So after a
  change to a text the Code Layers of the film are read, and a change to what a script is given draws that layer again.
  - A picture is written by a render that draws the layer in order from its first frame with one script: Render
    Composition, and Render Layer over a range that starts at or before the layer's first frame.
  - Such a render reads a layer whose set is whole and draws any other layer from its first frame. When a file of a whole
    set turns out damaged, the script is taken through the frames before it, then goes on drawing.
  - Render Frames, and Render Layer from the middle of a layer, read the pictures that are there and draw the others.
  - The folder is trimmed to a twentieth of the free disk space, at least 4 GB, when a render ends, whole sets at a time, least recently used first. The sets of the
    current queue run stay, so the sections of one film keep each other's. When the sets of the run come to more than that,
    the largest one being written is removed and its layer is drawn on every render.
  - A file is the script's notes and text boxes and the premultiplied RGBA under zlib. Four threads read and write; the
    worker starts when a picture has to be drawn. The determinism check always draws. In Python the folder is `store=` of
    `render_video`, `render_frames` and `render_range`, and `held=` the sets that stay.
- **Checks**: Check Composition compiles the script and reports a syntax error with its line. The look checks see the
  text a script draws and the box its drawing covers.
- **GLSL** of a Shader Layer or a Custom Effect is compiled by ANGLE and sees only its textures and uniforms (no files, no
  network), as in ComfyUI's own GLSL Shader node; it runs on the GPU in ComfyUI's process, where the driver's watchdog
  ends an endless loop. It is compiled before the drawing starts, in a process of its own (`render/shaders.py`,
  `gl/compiler.py`), and handed over as a program binary: other films are drawn meanwhile, and an interrupt or
  `c2v_cancel` ends it at once. A shader that takes the driver longer than 60 s of work is stopped; the message names the
  functions of which the compiler writes the most copies and the longest loops. Chrome compiles for itself after that; a
  page that does not answer is closed on an interrupt, or after 120 s while it loads and 60 s for a frame.
- `console.warn` and `console.error` show up in the render's warnings.

The worker starts in about a second with the first code layer; the compiled engine is kept in wasmtime's own user cache
directory (140 ms to compile once per machine, about 10 ms afterwards).

## Implementing a kind

1. Write `code2video/render/native/kinds/<family>.py` (it is imported by `kinds.load_all()`):

```python
from ..registry import native_layer, native_chain

@native_layer("chart", raw=("data",))          # raw: params passed through unresolved
class Chart:
    def layout(self, node, st, ctx):           # -> (w, h) of the box in px; publish anchors in st.anchors,
        ...                                    #    keep results for draw in st.data
    def draw(self, canvas, node, st, ctx):     # draw in box coordinates, (0, 0) = top-left of the box
        ...
    def static(self, node):                    # optional: True if the content never changes with time
        ...
    def draw_children(self, canvas, item, session, ctx):   # optional: draw item.children yourself, return True
        ...

@native_chain("camera")                        # sparse=True: no registry defaults filled into the entry's params
class Camera:
    def remap(self, p, t, ctx): ...            # content time for layer time t (time remap)
    def pre(self, st, p, ctx, r): ...          # before any entry; return True to skip apply
    def apply(self, st, p, ctx, r): ...        # in chain order
    def late(self, st, p, ctx, r): ...
    def post(self, st, p, ctx, r): ...         # after the kind's layout
```

2. Add a scene to `tests/native/scenes.py`, store its Chrome references (`harness.save_refs` writes the frames of
   `render_frames(..., backend="chrome")` at the scene's times to `tests/refs/chrome/<scene>/`), run `pytest tests/native -k <scene>` once to write the golden
   frames, look at them (`tests/golden/native/<scene>/`), commit both.
3. Run the examples that use the kind through `/prompt` (`tests/native/test_native_api.py`
   shows how) and look at the frames next to Chrome's (`C2V_HARNESS_OUT=DIR`).

Raise `NotCovered` (from `..errors`) naming `node.label()` for a param value you do not draw yet, and add the static
case to `check.py` so the error comes before the render.

### State and hooks

A frame has three steps (`session.draw`): evaluate every visible layer into a `State` (`evaluate.evaluate_frame`),
re-evaluate the layers that hold refs (`evaluate.REF_PASS`), then draw
(`compositor.draw_children`). Evaluation follows seek.js `updateNode`: chain params resolved at the layer time,
`remap`, layer params at the content time, `pre`, `apply`, `late`, the parent's `child_hooks`, the kind's `layout`,
`post`.

`State` fields: `tr` (transform fields), `mod` (enter / exit channels: opacity scale dx dy rotation blur reveal
clip*), `params` (resolved, writable), `frame`, `time` (composition s), `t` (layer s), `ct` (content s), `effects`,
`image_filters` (Skia image filters applied to the layer as one picture), `pixel_ops` (functions
`(img, pad, item, session) -> (img, pad)` on the layer's content image, after effects: masks and mattes go here),
`by_id`, `entries`, `child_hooks` (`fn(child_state, child_ctx, child_node)`, e.g. parallax), `w`, `h`, `anchors`,
`data`.

`Ctx`: `session`, `node`, `frame`, `time`, `t`, `state`, `parent_state`, `W`, `H`, `fps`, `duration`, `rng` (numpy
generator seeded by the layer path and the frame: the same in any seek order).

`Node` (tree): `layer`, `kind`, `path`, `scope` (W, H, values, fps, ids), `start`, `end`, `startF`, `endF`, `chain`,
`children`, `parent`, `remapped`, `content_end`, `label()`.

### Compositor

Surfaces are RGBA8, premultiplied, sRGB-encoded; blending works on encoded values. A layer is drawn straight into its
parent under its matrix (the CSS transform as a 4x4 matrix, flattened per level like CSS without preserve-3d) unless
it needs isolation: opacity < 1, a blend mode, blur, clip, image filters (saveLayer), effects or pixel ops (an
offscreen content image from `compositor.content_image(item, session, pad)`). Siblings are isolated as a group when
one of them blends. The 17 CSS blend modes are Skia blend modes; the other 9 (linear-burn, vivid-light, pin-light,
linear-light, hard-mix, subtract, divide, grain-extract, grain-merge) blend with an explicit backdrop surface in a
Skia runtime shader using the formulas of core's `comfy_extras/compositor_blend.py` (skia-python 144.1 has
`RuntimeEffect.MakeForBlender` but no `Paint.setBlender`, so a blender cannot be attached to a paint). Chrome mixes
those 9 in a WebGL shader with the same formulas (`BLEND_GLSL` in `schema/constants.py`).

### Text, paths, paint, GL

- Text: `text.layout(str, Style(font, size_px, weight, italic, letter_spacing_em, line_height, max_width_px, align,
  padding_px, variation=(), features="")) -> Layout` (cached; more in "Text" below); `Layout.lines[i].runs[j]` hold glyph ids, x positions, the grapheme index of each
  glyph and the Skia font; `text.draw(canvas, layout, paint, reveal_n=None, per_glyph=None)`. Generic families and
  the fallback list are named in `web/runtime/fonts/fonts.json`, for both backends, and are bundled fonts: sans-serif and
  system-ui Noto Sans SC, serif EB Garamond with Noto Serif SC for Chinese, monospace JetBrains Mono, cursive Kaushan Script with
  Long Cang, fantasy Bebas Neue, ui-rounded Nunito, fangsong Noto Serif SC. For characters they lack comes the list from Noto Sans
  SC to the system's CJK, Hangul and symbol fonts, so output does not follow the system language. Check Composition names a
  family that is not on the machine, its layer and the font drawn instead (`families.py`).
- Paths: `paths.svg_path(d)`, `paths.star_points(...)`; trim, lengths, points along a path and morphs in
  `geometry.py` (see "Shapes and path geometry" below).
- Paint: `paint.fill_paint(fill, w, h)`, `paint.color4f(css)`, `paint.gradient_shader(...)` (linear, radial, conic).
- GL: `gl.fx.run_chain(rgba_premul, steps, time, frame)`, `gl.transition.transition(...)`, `gl.context.context()`,
  on the render thread only. Pixels cross between Skia and ANGLE as numpy arrays.
- Media: `cache.image_file(path)` (decoded, LRU), `session.media_path(ref)`, `session.video_frames(path, src)`.

### Effects, transitions, adjustment and shader layers

Native: all 74 catalogue effects, `custom` effects (multi-pass `// @pass` / `// @pass original`, CRLF sources, `image`
params, `pad`), `hold`, effect stacks (the node expands them into plain entries), adjustment layers, shader layers
(GLSL ES 3.00, core GLSL Shader names, Shadertoy `mainImage`, `images`, animated `uniforms`, `// default`
comments, the four presets) and the 70 GL transitions plus the preset pairs of a sequence.

- `kinds/effects.py`: CSS effects alone are Skia image filters; `colorMatrix` is `ColorFilters.Matrix` and
  `turbulentDisplace` Skia's Perlin turbulence (a Picture image filter) into `DisplacementMap`, both cropped to the SVG
  filter region (-20 % / 140 % of the box) as Chrome builds them. With a GL effect the chain splits as effects/layers.js
  does (CSS before = filters on the content, after = filters on the result, between = their GLSL version); the drawn
  area is the box grown by the GL pads plus the pads of the CSS filters before them. A GL adjustment layer runs every
  effect as GLSL on a canvas-sized image of the layers below it.
- `st.effects` holds the resolved entries in chain order; with `hold` an entry carries `_held` (clock and animated
  params at the start of the step). A package can put its own GL pass into the chain in chain order (a mask) as
  `{"_step": fn(w, h, H) -> step}`, the step format of `gl/fx.py`.
- Adjustment layers: `compositor.HOOKS["siblings"]` regroups siblings before drawing, so the topmost adjustment
  layer gets the layers below it as its children (recursively for several); its transform and opacity are reset. A
  composition with a top-level adjustment layer has no static underlay.
- `gl/context.py`: one OpenGL ES 3 context (ES 2 shaders run on it), program cache (LRU 256, keyed by source),
  picture textures (LRU 64), uniform arrays and int vectors, `put` / `take` upload and read back with the vertical
  flip done on the GPU. Compile errors of custom effects and shader layers name the line in the user's source.
- Shader layer output is straight alpha (Chrome's WebGL2 canvas has `premultipliedAlpha: false`); its pictures are
  uploaded straight. Every active uniform is set on every frame (unset ones to their default or 0), so a frame does
  not depend on the frame drawn before it.

Pixels cross between Skia (its own GL context) and ANGLE through numpy once per effected layer: Skia readback,
upload, all GL passes and effects of the layer on the GPU, one readback, one Skia upload. Sharing the textures would
need Skia on ANGLE's context, which skia-python 144.1 cannot do (see In-process GPU contexts).

Tests: `tests/native/test_effects.py` (scenes in `scenes_effects.py`: one per catalogue effect `fx_<name>`, one per
GL transition `tr_<name>`, eight feature scenes; all rendered forward / reverse / shuffled / new session; all against
Chrome references; golden frames of the feature scenes; hold steps, adjustment on / off and above / below, compile
errors, straight alpha, pad), `tests/native/test_effects_api.py` (the family's examples and B09 through `/prompt` with
the Chrome tests' own checks, every render node set to native). Effects driven by hashed noise are compared by
channel statistics (`effects-noise`).

Differences from Chrome seen side by side (none visible at normal size):

| What | Where | Cause |
|---|---|---|
| single noise cells / random blocks flip | `glitchResolve` | thresholds on hashed noise differ between GPUs |
| raster layers (images, shader layers, effected layers) at a fractional position sit up to 1 px apart | any | Blink snaps them by its paint-offset rules; native draws them at the fraction. On whole pixels the shader scene matches to SSIM 1.0 |

Headless Linux: the GL part (seven effects, three transitions, a shader preset) runs on Linux aarch64 through ANGLE's Vulkan platform with no
display and matches Windows within 1 level (cube 89 on edge pixels, the noise shader 14; mean <= 0.21).

## Raster per platform

`auto` is Skia's GPU raster on Windows (the MSVC-built skia-python CPU raster is 15-25x slower there) and the CPU
raster elsewhere; without a GL context it falls back to the CPU and the warnings say so.
Everything native runs on the render thread (`native.thread.call`).

## Media, masks, time

`kinds/media.py`, `kinds/mask.py`, `kinds/motion.py`; tests `tests/native/test_media.py`, `test_motion.py`,
`test_media_api.py`; scenes `tests/native/scenes_media.py` (the `c_*` scenes, merged into `scenes.SCENES`).

- Image and video: fit, radius, trim_start (applied by the frame extraction), speed, loop; the frame index rule of
  media.js on the content clock, so speed, reverse, offset and curve remaps, remapped parents and motion blur
  sub-frames all pick the source frame Chrome picks (`test_time_remap_video_frame_exact` reads the frame code of every
  output frame). Image alpha (a MASK on the Image Layer node) comes in the PNG. A video with an alpha channel (a
  pixel format with alpha, or VP8 / VP9 WebM with `alpha_mode` 1, decoded with libvpx) is extracted as PNG frames
  instead of JPEG; both backends draw the same frames (`test_video_alpha_shows_the_layers_below`).
- `mask` shape / image: drawn in the layer's padded box (feather = Gaussian blur, sigma feather x H), applied with
  alpha or luma (luminance of the premultiplied colour, as MASK_GLSL) and invert. With effects in the chain it is a
  step of the effect chain in chain order (effects/layers.js MASK_GLSL on the GL pass chain, `{"_step", "_op"}` in
  `st.effects`), so mask-then-blur blurs the mask's edge and blur-then-mask keeps it sharp; a chain with masks only
  runs them as Skia pixel ops (no GL round trip). Track matte (mode
  `layer`): the source is built as a node of its own (`<path>/m0`), evaluated with the layer on its clock and the
  parent's child hooks (a parallax camera moves it), and drawn into the layer's box through the inverse of the layer's
  matrix: it masks where the layer lands on screen. `check.py` walks matte sources.
- `videoMatte` (Video Layer `mask` / `mask_video` / `mask_invert`): the matte frame with the video's frame index, its
  luma (0.299 / 0.587 / 0.114) as alpha, DstIn over the fitted video.
- `timeRemap`: the `remap` hook (evaluate.py moves children onto the content clock). `motionPath`: the path in canvas
  fractions scaled per coordinate (motion.js `scalePath`), Catmull-Rom points, a 1024-step arc-length table over all
  contours with Skia's PathMeasure, the same tangent rule. `camera`: presets, seeded fractal shake, parallax through
  `child_hooks`; `st.data["camera"]` holds the view for group layouts.

Masks and effects keep their chain order (`c_mask_effect_order` against Chrome: SSIM 0.999).

Layer motion blur (`docs/effects.md`): `Node.blur` marks the switched-on layers, what is inside them and the layers
holding them; `session.draw` evaluates the frame once per sample with those nodes on the sub-frame
(`evaluate_frame(..., sub=)`), and `compositor.draw_blurred` draws each marked top-level layer once per sample into a
float16 surface (plus blending, 1 / samples each) and composites it in its place; the other layers are evaluated and
drawn once. A marked layer that is off at the frame but on in some samples is drawn in its place too.
A cut falls between two output frames, with either kind of blur: a 3D scene keeps the camera of the frame's own time in every sample
(`LayerKind.steady`), and the scenes of a Sequence are on or off by that time, their samples kept inside the scene (`evaluate_list`).
The children of a remapped layer and the matte of a mask get both times, the frame's and the sample's, on the layer's content clock (`Ctx.shot`).
`c_layer_motion_blur` (motion path, a turning child of a moving group, a layer starting inside the shutter) against
Chrome: SSIM 0.9995-0.9997. A small blurred layer in a
still frame costs little more than the frame without blur; blurring the whole frame costs all its samples.

`test_media_api.py` also runs the media parts of three examples by themselves: anim_logo_path_spring without the Text
Animator, handoff without the custom effect and the effect stack, bench B03 without the Text Animator, the anchor ref
and the callout.
## Shapes and path geometry

`geometry.py` is a port of the Chrome runtime's `c2v.paths` (`web/runtime/kinds/geometry.js`): SVG path data becomes
subpaths of absolute cubics, lengths come from a 48-step polyline per cubic, computed with the same floating-point
operations as V8 (its `Math.hypot` included), so trims, points along a path and morph pairings give the same numbers
as Chrome (`tests/native/test_shape.py::test_geometry_matches_geometry_js` runs geometry.js in node and compares).

```python
from code2video.render.native import geometry as G
subs = G.scale(G.parse(d), w, h)                  # [Sub(segs: (n, 8) array, closed)]
shown = G.trim(subs, start, end, offset, "sequential")   # or "simultaneous"; returns subs itself when all shows
path = G.to_skia(shown)
x, y, angle = G.at(subs, G.length(subs) * 0.5)    # point and tangent (degrees) at a length
head, tail = G.trim_ends(subs, start, end, offset)
G.morph(a, b, k)                                  # path data in between, 3 decimals like geometry.js toD
```

Routes (E) and shape emitters (G) should use these. `values.LERPERS` holds string interpolators (values.js
`registerLerp`): the shape module adds `geometry.lerp_path`, so keyframes between two path strings morph.

Shapes publish `st.anchors["head"]` and `st.anchors["tail"]` as `{"x", "y", "angle"}` in box pixels (before the
layer's transform): the drawn end of the trimmed outline and its start, as shape.js does (the ref pass
maps them through the layer matrix). The untrimmed, undashed outline of rect, ellipse, polygon, star and line is drawn
as Skia's own primitive (Chrome draws the SVG element); trimmed or dashed outlines, paths and shape text are drawn
from the cubics. Shape text places the prepared glyph outlines (fontTools, `params.glyphs`) at the positions of the
native text layout of the same string (left-aligned, unwrapped, line height 1.2: what shape.js measures in the page);
its outline is a double-width stroke clipped to the outside of the glyphs. Shape math draws the outlines the Python
step typeset (ziamath, `params.glyphs.math`, em units) in both backends; coloured terms are separate runs trimmed as
one path. Pencil, crayon and chalk outlines and hatch fills are the same seeded polylines in both backends, stroked
with the same dash arrays (Skia DashPathEffect / SVG stroke-dasharray); `shapes_sketch` matches Chrome at SSIM 0.97-0.98
and mean 0.9-1.6 at 480x270 and SSIM 0.982-0.985, mean 0.89-1.05 at 1920x1080 (antialiasing of many sub-pixel lines,
the line positions agree), so it is compared in the text class. Conic gradients are Skia sweep gradients
rotated so 0 degrees points up; like Chrome's CSS conic-gradient they interpolate premultiplied, linear and radial
shape gradients unpremultiplied (SVG).

Scenes: `tests/native/scenes_shape.py`. Against Chrome at 480x270 they reach SSIM 0.994-0.999 and mean 0.04-0.5 (geometry), shape
text SSIM 0.988-0.995 and mean 0.6-1.0; the differences are antialiasing at stroke edges. Shape text inherits the
text engine's advances, which drift up to 0.5 px from Blink's over a word, so `shapes_trim_draw` is
compared in the text class (its 1.4 px outline gives px>32 1.3 %). `shapes_math` (a coloured sum drawn on, an integral
outline drawn on, a matrix and a vector as two parts) reaches SSIM 0.990-0.998, mean 0.19-0.88 (text class).

Examples: `shapes_trim_draw` renders natively through `/prompt` (`test_shape.py`). Scene `gooey_shapes` is
`shapes_morph_gooey` without its colorMatrix effect, `b01_shapes` the shape part of B01.

## 3D: scene3d on pygfx

`kinds/scene3d.py` (the layer), `three_d/scene.py` (the description on the parent side: object values with their
chains, `place()`, camera keys / slerp / roll / zoom / ortho, lights in world space), `three_d/geometry.py`
(three.js generators: box, plane, sphere, cylinder, cone, torus, TextGeometry from the typeface JSON,
ExtrudeGeometry of SVG paths, bevel), `three_d/outlines.py` (typeface glyphs and SVG paths as polygons),
`three_d/worker.py` (the handler run in a worker process), `three_d/pygfx_scene.py` (the pygfx scene; its methods are in
`pygfx_build.py`, `pygfx_looks.py`, `pygfx_state.py` and `pygfx_draw.py`), `three_d/gpu.py` (the adapter, and pygfx with
the pack's additions of `pygfx_engine.py`, `pygfx_materials.py` and `pygfx_passes.py`; their shaders are in
`mesh_wgsl.py` and `pass_wgsl.py`), `three_d/environment.py` (environment maps),
`three_d/rig.py` (a glTF rig's clips and bone matrices, all bones at once on arrays, the values of pygfx's mixer),
`three_d/client.py` (the worker pool and the per-layer handle), `three_d/anchors.py` (where objects are on screen). Tests `tests/native/test_3d_pygfx.py` and `test_3d_pygfx_models.py`, scenes
`tests/native/scenes_3d.py` (the `i1_*` scenes), the examples through `/prompt` in `test_3d_pygfx_api.py`.

How a frame is drawn: the layer's box is `width x height` of the canvas (rounded as scene3d.js). The first frame
builds a description (primitive meshes made here, model / texture / video / environment file paths, materials) and
sends it once; the worker keeps up to 4 scenes by a content key (description + file sizes and times), so later
renders of the same layer reuse it; scenes that show the same GLB share its parsed file, and a
picture is on the GPU once however many cards, models and scenes show it (`three_d/pictures.py`, by its bytes). Every frame the parent evaluates every object at the layer's content time
(`st.ct`, so time remaps and motion blur sub-frames reach clips, camera keys and video textures) and sends only
numbers: matrices, material values, clip times, video frame indices, camera, lights. The worker applies them to its
pygfx objects (no geometry upload), renders at k x k (k = 2 with `antialias`, x `supersample`) into a float16 linear
buffer, runs depth of field (three's BokehPass on the depth buffer with an even disc of up to 128 taps, premultiplied, alpha kept), the particles of
emitters (`three_d/emitter.py` computes every live particle's screen disc, view distance and light in numpy in the
parent, the worker draws them as one instanced quad draw that tests each pixel against the depth buffer), bloom (a
2 x 2 box pyramid, separable gaussians at five scales, all `textureLoad`, the same arithmetic as the GLSL in
scene3d.js; `docs/3d.md` "Particles and bloom"; tests `tests/native/test_3d_glow.py`, scenes
`tests/native/scenes_3d_glow.py`) and the tone pass
(three's none / linear / reinhard / cineon / aces / agx / neutral with exposure, sRGB or linear output, per sample;
samples at the far plane, i.e. an environment background, are not tone mapped, as three skips sRGB backgrounds),
averages k x k into a premultiplied RGBA8 coverage alpha with the layer's background colour under it (with depth of
field, emitters or bloom the background is tone mapped with the scene, as three's composer path does), and returns it through the
worker's shared memory. The compositor draws it like an image: transform, effects, masks, transitions, blend, motion
blur work on it (`i1_layered`).

What the pack adds to pygfx 0.18 (all visible at normal size; anchors are checked and raise with the pinned
version): three's camera projection; the fisheye lens (`three_d/lens.py`, `docs/3d.md`); ambient + hemisphere lights as one term `a + M n` in the standard and Phong
shaders (pygfx has no hemisphere light; the sum is exact for any number of ambient and hemisphere lights); rect area
lights (diffuse from the polygon's vector form factor with three's horizon approximation, specular towards the
representative point; up to 4); the environment map as a cube map from the equirect image (`env_rotation`,
`env_intensity`, `env_background`) with its diffuse part from order-1 spherical harmonics of the image (pygfx reads
its 1 x 1 mip); shadow map size; spot / point shadow cameras with three's near plane 0.5 (pygfx's far / 1e6 loses
every shadow to the bias); wireframe 1.5 px wide.
Models: GLB / GLTF through pygfx's loader (materials, embedded clips by name or index with speed / offset / loop /
hold, skinning, morph targets in the main pass), OBJ (white Phong, as OBJLoader without MTL) / STL / PLY (grey
standard, PLY vertex colours) through trimesh. FBX goes to Chrome; the 3D Passes node and an explicit `native` refuse it: "convert it to GLB".

Warnings in the render report: `shadows` basic / vsm drawn as pcf, a software adapter, a point light's `radius`
(hard on the pygfx engine). Skinned and morphed meshes
cast their shadows through the ray-traced shadow pass (section "3D: the ray caster").

### Passes for generative models

```python
from code2video.render.native.three_d.client import Scene3DLayer
lay = node.cache["scene3d"]              # or Scene3DLayer(params, label, media_path, video_frames, values, path)
out = lay.passes(t, w, h, names=("depth", "normal", "object_id"), normal_space="world")   # or "view"
```

One sample per pixel at layer time t, the same camera, poses and visibility as the colour frame:

| Name | Array | Content |
|---|---|---|
| `depth` | float32 [h, w] | distance along the view axis in scene units (perspective and orthographic), distance from the lens (fisheye), `inf` where nothing is drawn |
| `normal` | float32 [h, w, 3] | unit shading normal without normal maps, world space (or the camera's: x right, y up, z towards the viewer), 0 where empty |
| `object_id` | int32 [h, w] | index into the layer's `objects`, -1 where empty |

In the worker: depth from pygfx's depth buffer (copied by a full-screen pass), object ids from its pick buffer
(per-pixel pygfx object id mapped to the object; the same buffer holds face index and barycentrics),
normals from a second render with `MeshNormalMaterial`. Frames of any size cross through the shared memory as raw
bytes (`passes` asks for an h x (w x units) frame). Also `lay.frame(t, w, h, shadows_off=[i, ...])`
(the colour frame with those lights' shadow maps off) and `lay.light(t, w, h, i)` (light i's direct contribution,
linear premultiplied float32 RGB). The exact passes of the ray caster (`RaycastLayer.passes`, the 3D Passes node) have
the same interface and add `ao` and `shadow`.

### The worker

One worker process (`c2v-3d`) for every 3D layer of the process, started on first use (a few seconds: Python,
the pack's imports, pygfx, the device; the first frame of a new scene compiles shaders), reused across frames
and renders, restarted if it died (a scene missing in a new worker is loaded again), closed after 30 s
without a call (`workers.IDLE`). A call that leaves the worker without any CPU time for 120 s counts as hung: the
worker is killed and the render says so; a slow frame or a large model takes the time it needs. Reaping is `workers.py`'s (job object / process group).
Startup refuses: pygfx / wgpu other than 0.18.x / 0.33.x ("pip install pygfx==0.18.0 wgpu==0.33.0"), no adapter ("no Vulkan / Direct3D 12 / Metal GPU adapter found"; on Linux the text points at
Mesa's lavapipe, which draws on the CPU), Windows' WARP (it draws 3D wrong). Each message ends with
the way that works without an adapter: `engine` raycast on the 3D Scene node, which draws with PyTorch. `test_startup_errors` runs all three in real workers.

### Compared with Chrome

Scenes (`tests/native/scenes_3d.py`, 480 x 270, class 3d: SSIM >= 0.97, IoU >= 0.98): primitives with text bevel and
SVG extrusion and pcf shadows 0.995-0.996, models (animated GLB, product GLB, GLTF with a .bin, OBJ / STL / PLY)
0.999, cameras (keys, quaternion key, roll, zoom, near / far, orthographic) 0.998, lights (spot with animated
intensity and shadows, point, hemisphere, ambient, rect area, env map, aces) 0.996, environment background + agx
0.986, textures (masked image, video, half-transparent plane over a 2D layer, emissive, wireframe, flat shading)
0.994, depth of field 0.992, skinned tube with shadows 0.990-0.998, the 3D layer under glow, mask, a GL transition,
a time remap and motion blur 0.9995-0.9999. Examples through `/prompt`: 3d_model 0.999, 3d_primitive 0.999,
3d_camera 0.998-0.999, 3d_lights 0.993-0.997, 3d_turntable 0.997-0.998, 3d_cards 0.999.

Visible at normal size: none. Seen only in
the diff: shadow edges (pygfx's 17-tap PCF vs three's 5-tap), a 1 px horizon shift
of an environment background, the mirror ball's reflection of the floor a few levels lighter, wireframe line weight,
specular glints. Not drawn natively: FBX (error), more than 4 rect area lights per scene (the rest are left out).

## Preview

`code2video/preview/`: `describe.py` (the composition an API prompt's node would output, without queueing a job) with
`prompt.py` (the target node and its ancestry), `evaluate.py` (runs the nodes, keeps their results), `placeholders.py`
(stand-ins for outputs that have not run), `tags.py` (which node made which object) and `timeline.py` (clips and tracks),
`engine.py` (compositions by content id, warm native sessions per preview size, encoded-frame cache, scrub channels,
the audio mix), `routes.py` (aiohttp routes on ComfyUI's server, registered by the pack's `__init__`), `ident.py`
(content ids). The client contract is `docs/preview-api.md`. Tests `tests/native/test_preview.py` and `test_preview_describe.py`.

The preview is the render: a frame at canvas size is the frame Render Frames draws (tested byte for byte, through its
IMAGE round trip, on title_intro, effects_stack, media_mix and 3d_primitive). A smaller preview renders the
composition with its canvas set to the preview size (every size is a fraction of the canvas), not a scaled-down full
frame; videos are extracted at that size. Describe gives exactly what Composition to JSON outputs (Transcribe, a model,
is left to a queued run), with each layer's source node and the
input to write to move it.

Sharing the render thread: preview frames are urgent jobs of `thread.py`; they run when the thread is idle, while a
running render waits for its encoder (`thread.wait`), and at one per render frame at `thread.yield_point()`
(`renderer.py` calls both in the native render loop and in render_frames). A render's frames do not depend on preview
frames drawn in between (test_preview_while_rendering decodes both MP4s).

Kinds the native backend does not draw: the composition registers, its frames answer 422 `not_covered` naming each
layer; `fallback=chrome` on the frame route draws that one frame with the Chrome backend (Chrome starts per request,
1-3 s), for stills only.

The WebSocket carries frame numbers (audio sync), acknowledgements (back-pressure, dropping in time), alpha and seeks
on the same connection. WebP costs
3-4x the encoding of JPEG (libwebp method 0 against libjpeg-turbo) for half the bytes: JPEG on the same machine or
LAN, WebP for remote viewers. Describe results are memoised per node; the first call of a composition with Beat Grid
runs its librosa analysis, one with video frames as tensors decodes them.

## 3D: the ray caster

ComfyUI core's 3D renderer (Render Mesh: triangle BVH, ray queries, three.js r186 MeshStandardMaterial shading, its
lights and ray-traced shadows, glTF reading and posing; PRs #18468 / #18534) does three jobs in the pack:

| Job | Where | When |
|---|---|---|
| Shadows of skinned and morphed meshes on the pygfx engine | the 3D worker (`three_d/skin_shadow.py`) | a visible skinned / morphed mesh casts shadows and the scene has shadows on |
| `engine: raycast`: the whole scene3d layer | the ComfyUI process (`three_d/raycast_engine.py`) | the layer's `engine` param (3D Scene node: advanced input `engine`) is `raycast` |
| Exact passes: depth, normal, object id, ambient occlusion, shadow | the ComfyUI process (`RaycastLayer.passes`) | the 3D Passes node, whatever the layer's engine |

Files: `raycast/` (the vendored copy and the probe, `VENDORED.md`), `three_d/rc_gltf.py` (glTF read once for every object and layer that shows the file, posed per
frame: clips incl. morph weights, skins and morph targets blended in torch), `three_d/textures.py` (one texture per
picture, read when first sampled; its full size stays 8-bit on the GPU and is decoded where it is sampled, the smaller mips are floats), `three_d/rc_scene.py` (the description
of `client.Scene3DLayer` as one world-space triangle soup per frame, per-face object, material slot and cast /
receive / double-sided / wireframe flags, core's BVH, the casters' BVH), `three_d/raycast_engine.py`
(with `rc_env.py`, the environment map, `rc_post.py`, tone mapping and depth of field, and `rc_vectors.py`),
`three_d/skin_shadow.py`, `three_d/passes.py` and `nodes/three_d_passes.py`. Tests `tests/native/test_3d_raycast.py`
and `test_3d_raycast_api.py`, scenes `tests/native/scenes_3d_raycast.py` (`i2_*`), fixtures
`tests/native/fixtures_raycast.py` (a morphed column with a `weights` clip, a cut-out card).

### Choosing the engine

| | `pygfx` (default) | `raycast` |
|---|---|---|
| What draws | pygfx (wgpu) in the 3D worker | core's ray caster with torch in the ComfyUI process |
| Looks like | three.js in Chrome, matched by the pack's shader patches | Load 3D's Render Mesh by construction (core's code); three.js within the 3D thresholds |
| Time per frame, small scene, pcf, k = 2 | the shorter | about 5 times as long |
| Shadows | shadow maps (PCF) that hold every face, each tap compared with the receiver's plane, so a shadow starts at the foot of its object; skinned / morphed casters ray traced; a light's `radius` softens directional and spot shadows (PCSS on the maps, 16 rays on the ray-traced casters) | exact ray-traced, all casters; hard, or 16 rays to points on the light with a `radius` |
| Ambient occlusion (`ambient_occlusion`) | from the depth buffer, as Chrome (`docs/3d.md`) | 16 rays per sample within `ao_radius` |
| Refraction (glass `thickness`, glTF `KHR_materials_volume`) | three.js's transmission method: the frame drawn without the refracting glass, then the refracting glass over a mip-mapped copy of it, sampled where the ray bent at the front surface leaves after `thickness` (other refracting glass is not in the copy; the refracting glass takes no shadows from other objects) | rays bend at every glass surface (entry, exit, total internal reflection) through the mesh's real depth; glass without thickness and glTF transmission without volume stay plain transparency as before |
| Needs | a Vulkan / D3D12 / Metal adapter | torch; comfy-kitchen's CUDA kernels for speed (without them about 20x slower, warned) |

Use `raycast` to match what ComfyUI's own 3D nodes render, or where exact shadows of every caster matter; `pygfx`
for speed. Both engines take every scene3d param and object; with `raycast` the shadow settings `basic`, `pcf`,
`vsm` and `shadow_map_size` all give the exact shadows of the rays (soft with a light `radius`).

### Shadows of skinned and morphed meshes (pygfx engine)

pygfx's shadow pass draws skinned and morphed meshes in their bind pose. When a visible deforming mesh casts shadows,
every shadow-casting light of the frame gets its shadow from rays instead:

1. pygfx renders the frame with those lights' shadow maps off (k x k samples) and a full-screen pass copies its depth buffer as view-axis depth (r32float, k x k).
2. In the worker, `skin_shadow.SkinShadow` poses the casting objects at the frame's clip times with
   `rc_gltf.GltfModel` (the same reading and posing as the raycast engine: core's `sample_channel` and
   `_node_world_matrices`, morph targets then linear blend skinning in torch), builds core's BVH, rebuilds each depth
   sample's world point and casts one shadow ray per light from it (continuing through cut-out texels and blended
   casters, transmittance 1 - alpha). Visibility s_L per sample, uploaded as one layer per light of an r8 texture.
3. pygfx renders the frame again: the materials multiply each light by its s_L at their sample, where the shadow map's
   value goes otherwise, so any number of overlapping shadows, tone mapping and blending come out as with shadow maps.

Silhouettes come from pygfx alone (the rays start from its own depth), so no rim appears at object edges; the rays
start 1e-3 x depth towards the camera, which keeps acne off flat and curved receivers (`i2_*` frames, the forced
case below). The shadow edges are hard (one ray per sample, k x k samples per pixel) where three's PCF is a little
soft; a light with a `radius` gets 16 rays per sample to points on its disc (a cone of its angle for directional). The 3D Scene's `ray_traced_shadows`: `auto` (default), `on` (ray-traced shadows for every scene with shadows: a rigid scene
then matches pygfx's shadow maps to SSIM 0.998, mean 0.11, the difference being shadow edges), `off` (bind-pose
shadows, warned). The worker imports torch on the first such frame (about 3 s once). Without comfy-kitchen the rays
use core's pure-torch BVH: the same pixels, slower, with a warning.

The extra cost per frame grows with lights (rays) and pixels (one more render, the depth copy and its readback),
not with triangles.

### The raycast engine

`RaycastLayer` (a `Scene3DLayer` that draws without the worker; same description, same per-frame state) traces
k x k rays per pixel (k as pygfx: 2 with `antialias`, x `supersample`) from the camera's near plane, 4M rays per batch:

- Core's pieces as they are: BVH build and nearest hits (comfy-kitchen when present), barycentrics, quad-neighbour
  rays for texture LOD and r186's geometryRoughness, material slots with mip-mapped textures (`_MipTextures`),
  `PhysicalSurface`, `light_contribution` with its shadow rays (directional, point, spot with range and cones), the
  derivative tangent frame for normal maps.
- Added in the pack on top of them: near / far planes (rays start on the near plane, hits past the far plane are
  misses); back faces of single-sided objects skipped (per object; core's flag is global); alpha cutout (alphaMode
  MASK below its cutoff skipped, from the base colour texture's alpha that core drops) and blended transparency
  (opacity x base colour alpha, front to back, up to 8 surfaces, a warning when a ray meets more; each surface tone mapped and encoded before blending,
  as three blends fragments on its canvas); per-object cast_shadow (the shadow rays query a BVH of the casters) and
  receive_shadow (shadows skipped on those hits); shadow rays continue through cut-out texels and blended casters;
  wireframe (hits farther than 1.5 px from a triangle edge in barycentric distance are skipped); flat shading (face
  normals); morph targets and clips posed from arrays kept in memory (`rc_gltf.py`); the ambient + hemisphere term
  `a + M n` (exact for any number of them, as on the pygfx path); rect area lights (diffuse from a 4 x 4 sampling of the rectangle,
  specular towards the representative point with the roughness widened by the light's size, no shadows as three);
  the environment map (diffuse irradiance from its order-1 spherical harmonics, specular from a box-filtered mip of
  the equirect image at log2(roughness^2 x width) with core's DFG term, background for missed rays); depth of field
  (three's BokehPass on the k x k depth, then the tone pass as three's composer path); three's seven tone mappings and
  exposure, sRGB or linear output; the k x k average as coverage alpha with the layer background under it.
- Not drawn: FBX (the same error as pygfx). Approximations: OBJ's Phong material is a standard material (roughness
  0.55); vertex tangents of glTF normal maps give way to the derivative frame; a single-sided plane facing a light
  casts a shadow (three's shadow pass draws back faces of single-sided materials, so it casts none there).

Against the Chrome references (class 3d), every pygfx scene with `engine: raycast` passes: primitives 0.993-0.995,
model 0.997-0.998, cameras 0.9985, lights 0.995-0.996, environment 0.989, textures 0.994, depth of field 0.992,
skinned tube 0.997-0.998 (closer than pygfx's 0.990: exact skinned shadows), layered 0.997-0.9998; `i2_rc_alpha`
(cut-out card with its holed shadow, half-transparent plane, cast_shadow / receive_shadow off) 0.990. The six 3D
examples through `/prompt` with every 3D Scene set to raycast pass the Chrome API tests' own checks and the 3d class
against their Chrome frames. Order independence (forward, reverse, shuffled, new session) is exact on six scenes.

Shading is launch-bound torch (per material slot, per light); with comfy-kitchen the BVH build and the casts are a
small part of a frame.

### The 3D Passes node

Inputs, outputs and conventions: `docs/3d.md`, "The 3D Passes node". A composition with layers only Chrome draws works too: the
passes come from the 3D Scene layer alone then. Example: `examples/api/3d_passes.json` (five objects, three times, every
output saved); `test_3d_raycast_api.py::test_passes_example` runs it through `/prompt`. Depth against analytic values
(`test_passes_against_analytic_values`): a sphere within 2e-3 of the ray-sphere intersection, a box's front face at
its plane within 1e-3.

### The Blender engine

`BlenderLayer` (`three_d/blender_engine.py`, a `Scene3DLayer` with the same description and per-frame state) sends the state to the
kept Blender process and gets a scene-linear float frame back, premultiplied, through shared memory; tone mapping, encoding and the
background are `rc_post.py`'s, the raycast engine's. `passes()` stays with the pygfx worker. In Blender a `Stage` holds one
`bpy` scene per description. The last 4 are kept while the process holds less than a sixteenth of the machine's memory (4 GB at least,
`pool.make_room`); above that a scene not drawn before starts in a new process, because Blender gives freed memory back only when it closes.
Blender's own cache of volume files is held to 1 GB (`blender/worker.py`). Conventions:

- The pack's Y-up space turns by +90 degrees about X: vertices as `C v`, objects as `C M C^-1`, cameras and lamps as `C M`.
  What location, rotation and scale cannot hold of a matrix (the shear of a stretched group with turned children) goes to the parent inverse.
- Light, for the same brightness as three.js: sun `intensity`; point and spot `4 pi intensity`; area `pi intensity width height`;
  ambient, hemisphere and `environment` a sky of `1 / pi` times their irradiance, sky and ground colours meeting in a narrow band at the
  horizon; the environment map one to one. A spot's inner cone gives the blend `(cos inner - cos outer) / (1 - cos outer)`, its
  falloff in Cycles being three's smoothstep of the cosine. `range` does not cut lamps off.
- `volume` fills the spot's cone with a scattering volume of that density. A second lamp, linked to that volume alone, brings its light to
  the strength of the other engines, which leave out the phase function's `1 / 4 pi`.
- `material: shadow` is a Cycles shadow catcher; its opacity is applied in the compositor from the Shadow Catcher pass (with several
  catchers the highest opacity counts). A single-sided plane is clear to camera rays from behind.
- Glass is Principled transmission, refracted by the mesh itself. A plane with `thickness` 0 is a thin pane: clear, with Fresnel reflections, no bending.
- Fog takes the Mist pass (distance to the camera) without the share of the empty pixels; bloom is the Glare node's Bloom. Blender 5
  has the compositor in `scene.compositing_node_group`, 4.5 in `scene.node_tree`.
- `env_background` is a second render, of the sky alone; the layer puts it behind the scene, outside tone mapping and fog, as the
  other engines do. With a volume in the open air (`haze` `open` in the state) the sky is in the scene's own render (`sky_inside`), except beside `fog` or a shadow
  catcher, where the two are blended in linear light.
- Volumes: the conversion notes in the `.time` file whether the file has one (`air`: `open`, or `inside` a surface such as milky glass; `moving.misty`) and gives a mesh of nothing but
  volume a clear material in the GLB. `Post.keep` adds Volume Direct and Volume Indirect, denoises them with the albedo and normal passes and writes them through a File Output node;
  `Stage.frame` hands them out as a second picture. A scene without a volume keeps `volume_bounces` 0 and renders as before.
- Surroundings over time (`env_maps`): the state carries the two maps in use and the share of the second (`scene.shown_maps`). Blender mixes two environment textures in the world and swaps their
  pictures, raycast mixes its two lookups (`rc_env.Between`), pygfx mixes two cube maps as light every frame, Chrome draws the mix into an equirectangular target.
- Depth of field: a lens opening of `0.8 growth aspect focus^2 tan(fov / 2)`, from the disc the other engines' blur pass draws. A lens
  blurs by `growth focus |depth - focus| / depth` where that pass blurs by `min(aperture |depth - focus|, max_blur)`: `growth` is
  `aperture`, at most `2 max_blur / focus`, so the largest blur is met at twice the focus distance and a perspective lens goes to
  twice of it at infinity (`FULL_BLUR`; an orthographic camera, whose blur grows evenly, takes `max_blur / focus`).
- Instances (`instances.py`) are a point cloud with a matrix, a colour and a picture region per copy, and geometry nodes that put the
  template on it; the layout stays the client's. Particles (`sprites.py`) are discs facing the camera, rebuilt every frame, that
  add their light: hidden by what is in front, in the depth of field, lighting what is near. Their fog is taken off on the client by their own
  distance, and an AOV pass keeps the compositor's fog off them.
- Motion blur is Cycles' own, one render per output frame. `NativeSession._open_shutter` evaluates the layers where the shutter opens and
  closes, `exposed` (`kinds/scene3d.py`) draws the first sub-frame and gives the others the same picture. The worker keys both states
  on frames 1 and 2 (`apply.moved`): objects, bones, shape keys, the camera. Everything else is the closing state's.
  Changing primitives, particles and the layout of instances are sharp, and Cycles holds a moving lamp at the middle of the shutter. The shapes of a model that changes over time
  are blurred between their two states (a shape key), or by their `velocity` attribute when the number of points changes.
- **Kept frames.** The light of a frame (scene-linear half float, before tone mapping, the sky of `env_background` as a second picture and the light of volumes as another) goes into the folder of the Code
  Layers' pictures (`code/store.py`) when the session has a `store`. A set is one scene: the digest of the files that draw in Blender (`reuse.digest("blender")`), the Blender
  version, the description without its labels, the content of its files and `samples`; a picture's name is the size and the state, with motion blur also the state where the
  shutter opens. The maps of `env_maps` are left out of the set, and a picture's name has the contents of the two that light it and their share. Tone mapping, exposure and background are left out. So a change to a title, a sound, a 2D layer, the tone mapping or Lens and Film draws no 3D frame, and a change to
  a stretch of a camera move draws that stretch. The layer also holds its last frame, which draws a scene that stands still once. The determinism check compares the states: an
  equal state gives the kept picture.
- **Keys hold content only** (`reuse.py`). `digest(part)` hashes the text of the source files of that part (line ends evened out), `by_content` puts the hash of a file in the
  place of its path, a file made from a `.blend` is known by its source (`convert.identity`). No path, date or node id is in a key, so the same film has the same keys in
  another folder and on another computer, and a frame drawn there works when its file is put into the folder of its set.
- **Frames of a finished shot** (`render/shots.py`). Render Composition at quality `final` or `high`, with a `filename_prefix` `code2video/<film>/<name>`, keeps the light of Blender's
  frames in `output/code2video/<film>/shots/<part path>/v<n>/` (`<name>` where the node belongs to no part), one file per picture named by its key, and nothing removes them. `shot.json`
  lists the names for every frame, `layers` says what each file is (`frame`, `surroundings`, `volume`); `kept_in` says which other version or shot holds a file. `code2video.render.native.code.store.unpacked(file, width, height)`
  gives a file's head and its picture as half floats, premultiplied, red, green, blue, alpha. A render that changes the picture writes the next version with its new files
  only. A frame is looked for in the shot, then in the film's other shots, then among the kept working pictures. Drafts, Render Frames and checks use the working pictures alone.
- **Cancel, hang, faults.** `watched` (`workers.py`) serves this worker as it does the 3D worker: ComfyUI's interrupt ends the Blender process
  once a call has taken 2 s, 120 s without processor time end it as hung, and the next frame starts a new one. A full
  graphics card and a machine without Blender are named with the scene (`BlenderLayer.fault`).
- **One engine for a render.** `engine_3d` of Render Composition and Render Frames puts one engine into every `scene3d` of a copy of the
  composition (`drawn_with`, `render/backend.py`) before anything else reads it, so media, motion blur and cache keys go by the engine in effect.
  `reuse.key` has the Blender version when a film has a Blender scene or a `.blend` model.
- Models (`blender/models.py`). A GLB goes through Blender's own importer after `gltf_file.py` has named its nodes and materials by
  number, taken out its clips, cameras and lamps and set its material factors to 1. The state brings the world matrix of every
  node (`Scene3DLayer.pose`: clips, `parts`, `explode`) and the shape key weights. An object of a node takes the node's matrix;
  anything else (a skinned mesh, which goes with its armature, an object the file hides, the operand of a modifier) keeps its
  place relative to a node: `node now * node at rest^-1 * itself at rest`. Bones do the same, whatever axes the
  importer gave them: `P = armature^-1 * joint now * joint at rest^-1 * bone at rest`, set as `matrix_basis = (P_parent * R_parent^-1 * R)^-1 * P`.
- What a file moves by itself (`blender/moving.py`, `living.py`). The conversion opens the file (`source.py`; `.abc`, `.usd*` and `.vdb` through Blender's importers), turns off
  what has no bake, and steps through the scene's frames. An object whose evaluated shape changes for another reason than its skeleton or shape keys, a material with keyframes,
  drivers or picture sequences, and a keyed `hide_render` go into a `.time` file beside the GLB (`timed_file.py`: every array once, per frame which ones; positions as
  float32, normals as int16, copies made by geometry nodes and particles written out). The GLB gets a clip `file time` with everything the scene plays from its first
  frame to its last; a model with an empty `animation` plays it. The state carries `time`, the frame in that file: pygfx and raycast put its shapes on the nodes and its
  material values among the part changes, `bounds`, Anchor and the scene queries measure them, with positions interpolated between frames while the
  number of points stays. In Blender the scene of the file is loaded a second time, evaluated at that moment, and its evaluated meshes, curves, points and volumes are
  copied onto objects of the pack's scene, with the file's materials following their keyframes; a baked smoke domain becomes a volume object on its OpenVDB cache.
- `convert.py` asks the worker (`convert`, `export.py`) for a GLB of a `.blend`, and a copy of the file with collection instances
  made real, linked data brought in and every object's world matrix written on it, which the worker appends from. The worker drops its
  scenes for it and loads them again when they are next drawn. Blender also lists the files the `.blend` uses (pictures, libraries, libraries
  of libraries); the list is kept beside the conversion, and their contents are in its name, in `reuse.keep` and in the fingerprints of the nodes and the preview.
  The one copy of each conversion is in `<user folder>/__code2video/models/`, which outlives ComfyUI's start, with the GLBs `surface3d.model` makes; a prepared composition names it by its hash
  (`MediaResolver.refer`). Films and pages that need the same new model at once wait for one conversion. When a model is added and when ComfyUI starts, `modelcache.trim` deletes the conversions used longest ago (access time, set at each use)
  until the folder fits the setting `Code2Video.ModelCache`. A `.hold` file per user, named with its process, keeps a conversion for as long as the resolver that
  asked for it lives, which a prepared composition and its session hold. At the start `modelcache.tidy` also deletes what a killed ComfyUI left half made.
- `looks.py` sets tint, metalness, roughness, emission and part colours on the Principled nodes, as a factor on whatever is linked there;
  opacity mixes the whole surface with a transparent one, and so are the backs of a GLB's single-sided materials to camera rays. OBJ, STL and PLY get the raycast engine's materials.

Tests: `tests/native/test_blender_scene.py`, scene from the nodes `tests/native/fixtures_blender.py`; `tests/native/test_blender_models.py`
compares the vertices Blender evaluates (`blender_points.py`) with the pack's own for GLBs and for a `.blend` built by `blender_case.py`.
`test_blender_copies.py` and `test_blender_lens.py` hold instances, particles, motion blur and depth of field against the pygfx
engine; `test_blender_reuse.py` counts the frames Blender is asked for; `test_blender_time.py` plays files made by `blender_timed.py` on the three engines;
`test_shot_frames.py` holds the keys and the shot folders. They skip without a Blender.

### Vendoring core's code

Core's code is copied into `code2video/render/native/raycast/` (GPL-3.0 both): `raycast.py`, `lighting.py`,
`gltf_read.py`, `gltf_pose.py` whole, and 40 functions and constants of `nodes_mesh_postprocess.py`, `qem_decimate.py`
and `nodes_images.py` in `mesh.py`, from a ComfyUI checkout at `cc014b538a12637ed663c49939536cce9ffeb5be` (branch
`feat/render-mesh-specular`). Every file starts with its source and commit; `raycast/VENDORED.md` lists every function
and the local changes (relative imports, no `comfy` imports: an interrupt shim, comfy-kitchen imported directly,
a shadow-ray hook `bvh["occlusion"]` in `lighting._shadow_fraction`);
`raycast/sources.json` holds the SHA-256 of each source. The copy imports nothing of ComfyUI, so it runs in the 3D worker, in plain scripts and on a ComfyUI
without Render Mesh (`test_runs_without_core_render_mesh` blocks every `comfy*` import and renders).

The torch device is ComfyUI's (`comfy.model_management.get_torch_device()`), in the 3D worker too: the pack passes it
on when it starts the worker. In a plain script it is CUDA when there is one, else the CPU.

### Differences from Chrome

Visible at normal size: none in the scenes and examples. Seen in the diff: shadow edges (hard rays vs three's PCF, on
both engines' ray-traced shadows), specular glints of normal maps, the env-map reflection's blur (a mip by roughness
vs three's PMREM), anti-aliasing (k x k supersampling vs MSAA), AO grain in the ao pass (16 rays).

On the pygfx path a double-sided plane, or a double-sided cut-out card, casts no shadow from
pygfx's shadow maps (its shadow pass culls the faces turned to the light, three draws both sides of DoubleSide
materials); with `ray_traced_shadows` on or engine raycast they cast it. Double-sided meshes now draw both sides
into the shadow maps (section "Fixes across packages"); cut-out cards keep the ray-traced pass.
## Chart, counter, cursor, callout, device mockup, route

`kinds/chart.py` (with `chart_axes.py`, `chart_round.py`, `chart_parts.py`), `counter.py`, `annotate.py` (cursor,
callout), `device.py`, `route.py`, shared drawing in
`kinds/datadraw.py`; scenes `tests/native/scenes_data.py` (the `e_*` scenes, merged into `scenes.SCENES`, and `PARITY`
for the examples); tests `tests/native/test_data.py`,
`test_data_api.py`.

- Every param of the six kinds is drawn. chart: the eleven kinds, axes, grid, labels, legend, number formats, colours,
  the grow / draw / count entrances with the item-by-item stagger, `progress`, highlight with dimming and the tooltip
  (scaled in with easeOutBack). counter: plain, roll and flap (the leaf turns in perspective about the card's middle),
  digits, roll_time, locales, separators. cursor: four pointers, waypoints with per-waypoint easing and overshoot,
  clicks with press and ripple, trail, drop shadow. callout: the six styles, dash, arrow, ring, draw-on order, the
  four text reveals, exit; the lens draws the callout's children enlarged (`draw_children`). device: six frames and
  themes, shadow, glare, title / url, screen radius. route: both projections, map image with fit, Catmull-Rom,
  progress, glow, dash, ghost, the three markers, pins and labels.
- Number formats follow numbers.js `formatNumber`: without a locale the digits are `Number.toFixed` (rounded on the
  exact double), with one they are Intl.NumberFormat's (rounded on the shortest decimal, as ICU does) from Babel's
  CLDR data (`babel`, BSD; already in ComfyUI's env), plus ICU's minimum grouping
  digits (es, it, pl, pt-PT, ... print 1234) and the native digits of arab / arabext / beng / deva / mymr locales.
- Anchors (box px before the layer's transform; x / y the centre, w / h the size, 0 for a point, as the ref pass
  reads them): chart `bar<s>_<i>` (the bar's box), `point<s>_<i>`, `tip<s>_<i>` (where a tooltip points)
  and `tooltip` (its box at its current scale); route `head` (with `angle`); device `screen`. Waypoints and targets
  given as refs (cursor `path`, callout `target` / `elbow`) resolve through `ref`; the kinds read
  `[t, [x, y]]` / `{t, at: [x, y]}` as runtime.js does.
- Text: chart labels are SVG text (baseline at y, text-anchor); widths for layout are measured as numbers.js measures
  them (canvas `measureText`: weight 400, proportional digits), the drawn digits are tabular (`Style(features="tnum")`
  through the text engine). Counter cells, callout and
  device text are the divs the runtime builds (line-height 1.15 / 1.1 / the bar height; route labels line-height
  normal). The roll / flap row sits on its div's line box as Blink puts an inline-flex box on the baseline, so a
  counter's box (and so its anchor centring) is Chrome's.
- Placement: these kinds are composited layers in Chrome (`composite: true`); Blink puts them at
  `round(position - anchor x offsetWidth)` with offsetWidth rounded, so `datadraw.snap` moves a layer drawn
  unrotated and unscaled onto that pixel (on 1/64 px first: Skia's float32 matrix turned 470.5 into 470.49).
  device (not composited) rounds its position only, as text does.
- Under a perspective matrix (a tilted device, a turned chart) a layer of these kinds is drawn flat into an image at
  the scale it shows at and that image is put in perspective (`datadraw.flat`), as the browser rasterises a
  3D-transformed layer. Drawn straight, small glyphs and paths in perspective came out 1 level apart depending on
  the frames drawn before (GPU raster; device_mockup failed the determinism check by 1-4 pixels).

Shared code touched: `tree.build` asks a kind for its children's scope (`child_scope(layer, scope)`, the device's
screen as the children's canvas, runtime `makeScope(round(sw), round(sh))`); the compositor's isolation bound takes
`st.data["overflow"]` (radar labels, tooltips, shadows reach outside the box); `test_native.py`'s two refusal tests use a three.js code layer instead of a counter.

Against Chrome (480x270): every e_* scene (e_chart_highlight included) and every example (counter_chart_extras
included) passes its class. Children: the device's screen is its children's canvas (`child_matrix` = the screen offset); a callout's children
are measured where the lens shows them (`child_matrix` = the lens's translate / scale, as annotate.js's transformed
lens element).

Examples through `/prompt` with backend native (`test_data_api.py`, the Chrome tests' checks): chart_bars, counter,
counter_chart_extras, cursor_callout, device_mockup, route_map, data_explainer (whole). Bench B04 and B06
(without its Lottie layer, which stays Chrome-only) run every criterion of test_bench_api.py in
`test_bench_native.py`.

Differences from Chrome seen side by side: none visible at normal size. In diffs: glyph antialiasing; the device
drop shadow (`drop-shadow` in an SVG filter attribute is drawn with sigma = the blur length, which matches Chrome
within ~5 levels); grid lines at fractional y spread over two rows where Chrome's look crisper.

## Refs, layout, repeater, echo, particles

`kinds/refs.py`, `kinds/layout.py`, `kinds/repeat.py`, `kinds/particles.py` (drawing), `kinds/particles_sim.py`
(emission and motion); tests `tests/native/test_structure.py`,
`test_structure_api.py`; scenes `tests/native/scenes_structure.py` (the `h_*` scenes, merged into `scenes.SCENES`);
particle data dumped from the JS runtime in `tests/native/data/` (`node tests/native/data/particles_js_dump.js`
writes `particles_js.json` for the cases in `particles_cases.json`).

- Refs (`ref` values, the Anchor and Layer ID nodes): ids per composition are `Scope.ids` (the first layer with an id
  wins; copies have none). A frame is evaluated in tree order; a ref reads its target only when the target is final
  (evaluated this frame and holding no ref, itself or through a parent), else `default`. `evaluate.REF_PASS` then
  evaluates the layers holding refs again, with their children, in dependency order (tree.js planRefs / seek.js refPass);
  a re-evaluated layer is final and its parent's layout runs again. Unknown ids, a layer measuring itself or a layer
  inside it and cycles raise errors that start with the layer's label and carry validation's words. Measures come
  from the evaluated States: the target's box (its four corners) or a named anchor through its matrix and its parents'
  up to the canvas, then into the frame of the layer holding the ref (its parent's content: a moved, scaled or turned
  group, a precomp's canvas), as fractions of that canvas. Static bottom layers drawn into the session's underlay are
  evaluated on demand when a ref measures them.
- Group layout: grid, row, column, split2 / split2v / split3 / split4, gap, area, align, justify, fill, reflow, with
  group.js's rules (box kinds take the cell, groups and precomps scale into it; a child that sets x or y itself keeps
  that axis). The layout is planned in the group's layout() and placed by `after_children` once the children are
  evaluated, so text is measured after shaping; a parallax Camera on the group (`st.data["camera"]`) moves each place
  by the child's depth.
- Repeater (linear, radial, grid, per-copy offsets, delay, opacity ramp, `vary` linear / pingpong / random, stack)
  and Echo (count, time, intensity x decay^k, blend, stack): every copy is a node of its own built from the layer's
  description when the tree is built, its start shifted by its delay, evaluated on the original's clock and parent
  only while the original is on, so it is the original at t - delay in any seek order. Copies of groups, precomps,
  video (the frames of the original's path) and particles work the same way; they share the process caches (decoded
  media, text layouts, GL programs and targets).
- Particles: particles.js simulate() in numpy, float64, the same expressions in the same order; the integer hash is
  bit-exact, so particles match the JS runtime to 1e-13 px on 14 dumped cases (presets, emitters, drag, gravity,
  turbulence, streaks, flutter, colour over life, max_particles). What depends only on a particle's id is kept across
  frames for the steady emission (`node.cache["sim"]`, valid in any seek order); turbulence hashes each lattice cell
  once. Drawn with particles.js's shaders as instanced quads on the ANGLE context (own vertex array, target
  `particles`) into the particles' bounding box, read back once, drawn into the layer. Emitter image: its opaque pixels
  after a resize to at most 256 px (PIL, not Chrome's canvas, so the birth places differ near the edges: the
  `h_particle_image` scene is checked against golden frames only); emitter layer: 600 points along the shape's drawn
  outline mapped into the particles' box (the particles layer then holds a ref to it); animated rate: births where the
  integral of the rate crosses whole numbers.

Interfaces for kinds of other packages:

| What | How | Who |
|---|---|---|
| Named anchors | `st.anchors[name]` in box px, set in layout(); a point / box `{"x", "y"[, "w", "h"]}` (centre and size) or a box `(left, top, right, bottom)`; `st.anchors` may be any Mapping (computed on first use) | A: `head` / `tail` (already published in port-shapes as points); B: `char<N>`, `line<N>`, `last` (already published as boxes); E: `bar<s>_<i>`, `point<s>_<i>`, `tip<s>_<i>`, `tooltip` (already published as centre + size) |
| Drawn outline (particles emitting from a layer) | `st.data["outline"]`: a skia.Path in box px, or a callable returning one | A: the trimmed outline (`G.to_skia(shown)`, as shape.js's `_c2vOutline`) |
| Children in a frame of their own | `child_matrix(st) -> 3x3` on the kind (precomp: its fit scale) | E: device (the screen offset), callout (the lens) |
| A kind that refs other layers outside its params | `refs(layer) -> [ids]` on the kind (particles' emitter_layer) | any |

A kind's own `st.anchors` win; refs.py falls back to `char<N>` / `line<N>` / `last` from the text layout
(`text_rects`) and `head` / `tail` from the outline only for kinds that publish nothing. `test_structure.py`
checks refs on every package's anchors (cursor waypoints and a callout target on a button, a rule taking a title's
width, a label on a chart bar's `tip` anchor, refs inside a device screen and into a callout lens).

Shared code changed (each minimal): `evaluate.py` (State `vf`, `parent`, `epoch`; `node.cache["st"]` = the latest
State; `CURRENT` = the node being evaluated, restored after each call so no session outlives it; `EPOCH`;
`evaluate_item` runs a kind's `after_children(item, session)`; `evaluate_list` evaluates `node.copies` after the
node, in `node.order`), `tree.py` (Node `copies` / `order`, `BUILT` hooks run per built node), `session.py` (video
frames of a copy are those of the original's path), `kinds/group.py` (layout hooks, precomp `child_matrix`),
`tests/native/scenes.py` (imports the h_*
scenes), `tests/native/api_frames.py` (three examples in PARITY).

Differences from Chrome seen side by side (none visible at normal size):

| What | Where | Cause |
|---|---|---|
| a laid-out child that moves (an enter, keyframes) sits at its fraction; Chrome composites it there too. A still child is drawn at the rounded offset as Blink paints it (`st.data["paint_snap"]`, in the matrix only; refs measure the exact place) | group layouts | integration: bench B04's rows were 2 px uneven before |
| named anchors measured by their four transformed corners | a ref on a named anchor inside a turned layer | Chrome takes the anchor's screen box |
| emitter image birth places differ near the image edges | particles with emitter image | the 256 px resize (PIL vs canvas) |

Parity (480x270 against Chrome): h_particles SSIM 0.9998 (max difference 1 level), particles example 0.9997,
h_particle_emitters 1.0, h_repeater 0.997, h_echo 0.999, h_anchors 0.998, h_layout_stack 0.994, h_layout_grid 0.9965,
shapes_layout 0.998, shapes_repeater_echo 0.997.

Copies cost Python time each (resolving params, the matrix, the kind's path); particles are drawn as instances, so
tens of thousands of them take less than hundreds of copies. `compositor.matrix` builds a 2D layer's matrix with plain
floats (the 4x4 only with perspective, z or rotation_x / rotation_y) and `values.kind_defaults` copies only the list / dict
defaults with a plain recursive copy.

## Spectrum

`kinds/spectrum.py`: audio.js's spectrum layer in both modes (spectrum: levels per frame, usually the Audio Bands
value; waveform: the static peaks with the played part in the fill colour and a playhead) and the four styles (bars,
mirror, line, circle), with the peak markers Python prepares from `peak_hold` / `peak_fall`, `bands` resampling,
smoothing, gaps, rounded caps, `min_height`. Paths are built in the order and geometry of the Canvas 2D calls;
gradients as Canvas 2D makes them (linear along the angle over the box, radial a circle to the farthest corner,
colours interpolated unpremultiplied). An unrotated, unscaled layer lands on whole pixels (the canvas bitmap).
The `audio` value, Beat Grid keyframes and Audio Bands values were already native (values.py).

Tests: scenes `tests/native/scenes_audio.py` (`j_spectrum_styles`: gradient bars with peaks, mirrored bars with a
radial gradient, line, ring with peaks; `j_spectrum_waveform`: mirror with playhead, gradient bars, ring) against
Chrome: SSIM 0.997-1.0; `tests/native/test_audio_native.py` runs test_spectrum.py and test_audio.py: spectrum, waveform, audio-value and
A/V sync checks with the native backend, and the eight audio examples (audio_track, audio_duck, audio_feature,
beat_grid, spectrum, word_timings, music_video, narrated_explainer) through `/prompt` with test_audio_api.py's checks
(sound decoded from the MP4 against the picture: within one frame).

Difference from Chrome (only in a diff): a spectrum box whose top or left falls on half a pixel (an odd height or width
under the default centred anchor) is drawn on whole pixels natively; Chrome's canvas is composited at the fractional
offset and blended over two rows (j_spectrum_waveform uses an even height); very thin bars (under 2 px) differ by
antialiasing only.

## Integration of B, E, H and J

- One loader: `tests/native/scenes.py` merges `SCENES` of every `tests/native/scenes_<name>.py` (names must be unique;
  `SOURCE[name]` is the file) and `api_frames.PARITY` merges every module's `PARITY` (examples through `/prompt`,
  compared in `test_native_api.py`). `test_native.py` (golden frames) and `test_parity.py` cover every merged scene
  except modules flagged `OWN_TESTS = True` (shape, effects, 3d: their own test files hold those checks).
- GPU raster and interpreter exit: GPU surfaces still alive at exit (an open `NativeSession`, the frames of a
  traceback) were freed after the render thread had ended, with no GL context current, and hung in the driver.
  `surfaces.py` abandons every Skia GPU context at exit (`atexit`; abandoning makes no GL call), so those frees are
  no-ops; `test_script_exits_with_gpu_surfaces_alive` runs both cases in a subprocess (exit within 20 s).
- Bench pieces B01, B02, B03, B04, B08, B10 run every criterion of test_bench_api.py on the native backend, B06
  without its Lottie layer (`test_bench_native.py`); B05 / B07 hold the code layer and spectrum / audio examples.
  B03 found that the native `math` value resolved its operands with animeval (no refs): `values.py` now samples
  math natively (an Anchor times keyframes) and resolves nested values of oscillator / spring first.

## Lottie, `auto` native first, integration

### Lottie (ThorVG)

skia-python 144.1 has no Skottie binding (`skia.skottie` and any `Animation` class are absent from the wheel, and
the PyPI wheels are the only practical way to ship Skia to users), so `kinds/lottie.py` draws Lottie with ThorVG's
Lottie player through `thorvg-python` (wheels for Windows x64, Linux x64 / aarch64, macOS). Every param of
lottie.js: the frame rule (speed, loop, segment_start / segment_end, `frame` override), fit (contain, cover, fill;
`none` is contain, as lottie.js maps it), clipped to the box. The animation is rendered at the layer's device scale
(the canvas matrix, up to 4096 px a side), so a scaled-up Lottie stays sharp. `lottie_doc.py` (no heavy imports,
used by Check Composition) reads a file once per path / size / mtime and makes it behave like the Chrome backend's
lottie-web light build: fill and stroke colours of files older than Bodymovin 4.1.9 are rescaled from 0..255, as
lottie-web's dataManager does; expressions are removed (the light build runs none, and nothing from a workflow is
evaluated). Text layers get fonts from the font book: the family (bundled, then system) or, when the file's text has
characters the family lacks, the first fallback face that has them all; the face is registered in ThorVG under the
file's font names (`fName`, `fFamily`), rebuilt from Skia's tables. A frame depends only on its time (ThorVG seeks
the animation per draw; the canvas is drawn in full, without partial rendering).

Features found by rendering 62 files (lottie-web demos and test animations,
lottie-android snapshot tests, Skia's skottie resources, three crafted modifiers) with both backends:

| Feature | Native (ThorVG) | Chrome (lottie-web light) | What the pack does |
|---|---|---|---|
| shapes, trims, repeater, rounded corners, zig zag, twist, pucker & bloat, offset path, gradients, masks (all modes, feather), mattes (alpha, luma, inverted), precomps, time remap / stretch, nulls and parenting, embedded images, text with glyphs or fonts, text animators | drawn | drawn | native |
| merge paths | drawn as a plain union | drawn as a plain union | native |
| mask modes lighten / darken / difference, inverted masks combined with add / subtract | drawn as After Effects does | drawn as add (lottie-web) | native; the two differ, Chrome's result is the wrong one |
| layer effects (fill, tint, tritone, gaussian blur, drop shadow, ...) | drawn | ignored by the light build | native; the two differ |
| text on a path | text left out | drawn | refused natively, `auto` uses Chrome |
| text baseline shift (`ls`) | ignored | drawn | refused natively, `auto` uses Chrome |
| right-to-left or complex-script text (Hebrew, Arabic, Indic, Thai, ...) | no bidi / shaping | drawn by the browser | refused natively, `auto` uses Chrome |
| 3D layers | turned without perspective | with perspective; with a camera layer nothing is drawn | native, listed by Check Composition |
| expressions | off | off | the same on both, listed by Check Composition |
| layer motion blur | not drawn | not drawn | listed by Check Composition |
| image assets in separate files | not loaded | a broken-image icon | listed (embed them as data URIs) |

Refusals come from `check.uncovered(comp, media)`: for a lottie layer it reads the file (when `media` resolves the
ref: renders, Check Composition) and names the feature, e.g. `layers[0] (lottie): Lottie text on a path in
input:tp.json (the native backend does not draw this Lottie feature)`, followed by "The render nodes draw it
with Chrome". A file that is not a Lottie animation is an error that names it.

Parity (`tests/native/scenes_lottie.py`, 480x270, class `lottie`: SSIM >= 0.97, mean <= 1.5): the params scene
(the fixture box in six layers: fits, loop, speed, segments, frame keys, a scaled and turned layer) 0.998-0.999;
real files: gatin (Bodymovin 4.0 colours) 0.996, adrock (masks, precomps) 0.980-0.989, starfish and lights
(expressions) 0.9998-0.9999, dalek 0.992-0.9996, Laugh4 (mattes) 0.9997, RadialGradent 0.999, Heart (embedded PNG)
0.997; text tracking (class `lottie-text`) 0.949, the difference being ThorVG's narrower tracking; the lottie
example through `/prompt` 0.999-1.0. Bench B06 runs every criterion of test_bench_api.py natively with its Lottie
layer. Visible at normal size: tracking of Lottie text; mask modes and effects where lottie-web's light build is
incomplete (above). Seen in the diff: antialiasing, adrock's eye highlight.

### `auto`

`backend.choose`: `auto` is native when the native packages import and `uncovered()` is
empty, else Chrome when `find_chrome()` finds it; when neither can draw the composition the error says so and what
is missing. A code layer that needs a browser (three.js, WebGL, HTML) goes to Chrome. `tests/test_no_native.py` blocks the native imports;
`tests/test_no_chrome.py` hides Chrome from the lookup (the install folders inside the process on Windows, PATH
elsewhere): `auto` renders natively (frames and an MP4), a three.js code layer is refused with "Chrome, which draws them, is
not installed", backend chrome fails with "Chrome not found".

### Fixes across packages

- 3D shadows (pygfx engine): pygfx's shadow pass culls faces turned to the light and ignores alpha tests, so
  double-sided planes and cut-out cards cast no shadow. A visible casting mesh whose material is double-sided or
  alpha-tested now routes the frame's shadow-casting lights through the ray-traced shadow pass, as skinned
  meshes do (`worker.ray_caster`); OBJ / STL / PLY materials are front-sided, as three's loaders make them. Scene
  `z_3d_cutout_shadows` against Chrome: SSIM 0.988 (shadow maps only: 0.959, the card's and the planes' shadows
  missing).
- 3D shadow memory (pygfx engine): double-sided casters draw both sides into the shadow maps (shadow pipeline cull
  mode none per mesh, three's DoubleSide shadow side) instead of switching every shadow-casting light of the frame to
  the ray-traced pass; glTF primitives without a material are front-sided, as three's default material (pygfx made
  them double-sided, so every STL converted to GLB took the ray-traced pass). The worker clears pygfx's glTF loader
  caches after a model is built and its bind group cache when a scene is dropped, and returns torch's cached blocks
  after each ray-traced shadow pass. GPU memory stays flat
  over many scenes in a row. Scene `i3_labels`
  (a ring of double-sided cards) now draws its shadows from the maps, as a scene without such cards does; its golden
  frames were remade and sit closer to Chrome (mean 0.96 -> 0.88 at 1.9 s).
- 3D texture memory (pygfx engine): a picture is decoded when a mesh with it is first drawn, sent in 16 MB strips
  (`three_d/pygfx_textures.py`) and kept on the GPU alone. A GLB of 16 JPEGs of 4096 x 4096 (1.07 GB decoded) takes the
  worker 1.5 GB above an untextured scene at its peak. When memory runs out, the error lists the scene's textures with their
  sizes, the largest first, and the next render starts a fresh worker. Tests `tests/native/test_3d_texture_memory.py`.
- Particles: the turbulence offset runs in the vertex shader (float32 port of particles.js vnoise / fbm with the
  same integer hash); `simulate()` gives the positions without it and each particle's age, and the tests add the
  offset in float64 to compare with the JS dumps.
  GPU vs numpy path: mean difference 0.001 levels.
- Text on a path (shapes_text_path_3d): the check is now that the glyphs sit on the orange band (dark pixels inside
  the closed stroke, 3-50 % of it) and move along it between frames 10 and 40, on both backends; it no longer
  counts dark pixels against a Chrome-tuned number (native 1252 / 1255 px inside the band, 1699 changed).
- Spectrum on half pixels: five placements were compared with Chrome on three scenes (snap x, y, both, vectors at
  the fractional offset, the bitmap filtered at the fractional offset). Snapping both axes to whole pixels is the
  closest everywhere (SSIM 0.998-1.0 on the existing scenes); the new odd-sized scene `j_spectrum_half_pixel` stays
  at SSIM 0.988-0.989 (bar edges, a diff-only difference) and is checked against golden frames only.
- Bench B09: the title is gone for the last 0.7 s on both backends: its `fall`
  keys (6.0 to 7.6 s) move the strips off screen, the exit the benchmark asks for ("6-8 s the title falls apart in
  strips"); native and Chrome frames differ by 0.02-0.4 mean there.
- Precomp with a time remap (`tree.py`): its children were cut at the layer's end in parent time; they now run to
  its content end, as groups did (found by `test_av_sync_tracks_video_sound_and_remapped_precomp[native]`: a flash
  at inner 1.2 s in a precomp starting at 0.8 s with speed 2 never showed; Chrome showed it at 1.4 s, now both do).
- Errors that differ only in type between the backends (a shader compile error is a `ValueError` natively, a
  `PageError` in Chrome; a missing 3D clip a worker error) are accepted by type in the tests; the messages are
  checked as before.
- `tests/native/api_frames.py` imports `tests.native.scenes` before the scene modules (importing a scenes module
  first broke scenes_3d_raycast's import of scenes_3d).

## Worker processes

`code2video/render/workers.py` runs work that must not share the ComfyUI process (pygfx / wgpu):

```python
w = Worker("package.module:Handler", start_timeout=20, call_timeout=5, exit_timeout=2).start()
result, rgba = w.call("frame", {"t": 0.5}, frame=(1080, 1920))   # the handler writes ctx.frame() (H x W x 4)
w.close()

kept = KeptWorker("package.module:Handler", "info", name="c2v-3d")   # one worker kept between renders
kept.start(device="cuda:0")      # started on first use, again when it died or an argument changed; reply in kept.info
kept.call("frame", {"t": 0.5}, 60, (1080, 1920))
```

The handler class has `handle(op, args, ctx) -> dict` and optionally `close()`. Requests and replies are
length-prefixed JSON on the worker's stdin and its original stdout, where they begin after a start marker (`START` in
`worker_host.py`), so anything printed before `serve` is skipped; its own output goes to a log file (never a pipe),
whose tail comes back with errors, in `code2video/workers` of ComfyUI's temp folder. Frames travel through one
shared-memory block per worker, reserved in full before the call; a frame that shared memory cannot hold (Docker gives a
container 64 MB in `/dev/shm`) follows its reply through the pipe instead. A `KeptWorker` closes after 30 s without a call;
after `start` it waits for the first call.

`command` is a function that returns another launch command; the log path and the parent PID are appended to it. The
Blender worker (`blender/pool.py`) uses it: `blender --background --python blender/worker.py -- <log> <parent>` serves the
same protocol with Blender's own Python. `code2video/render` is on that Python's path, so handler names start at
`blender.` and modules under `blender/` import each other relatively. Blender comes from `C2V_BLENDER`, then `PATH`, then
the installed ones, newest first (on Windows those the official installer registered under `Uninstall`, on any drive, and
those in `Program Files\Blender Foundation`; on macOS the one in `/Applications`): the first that is 4.5 or newer.

Reaping: on Windows the worker starts suspended, joins a Job Object with KILL_ON_JOB_CLOSE, then resumes, so it and
anything it starts are in the job before its first instruction; `close()` asks it to exit, waits `exit_timeout`, and
terminates the job (the whole tree); a timeout or error kills the job at once; if the parent dies, Windows closes
the job handle and kills the tree. On Linux the worker leads its own process group (killpg) and gets SIGKILL when the
spawning thread dies (PR_SET_PDEATHSIG, set by the worker as its first step: a `preexec_fn` deadlocked the forked
child of the threaded parent); a watchdog thread exits when the parent pid changes. The worker leaves with
`os._exit` after `close`, skipping interpreter teardown (where a pygfx process can hang).

`tests/native/test_workers.py` checks:

| Check | Result |
|---|---|
| worker whose `close()` spins forever | reaped after `exit_timeout` |
| grandchild started by the worker, after `close()` | gone |
| call over its timeout | worker killed, `WorkerTimeout` with the log tail |
| parent killed hard (kill, no cleanup) | worker and grandchild gone (Windows: job closed; Linux: reaper) |
| pygfx worker rendering a frame, then spinning in `close()` | frame correct, reaped |

## In-process GPU contexts

Question: can Skia's GPU raster (Ganesh on a moderngl WGL context), ANGLE and pygfx (wgpu) share one process, so 3D
does not need a worker? Each variant, run on Windows in a worker of its own with a 120 s timeout: 1000 frames, each a
Skia GPU draw + `flushAndSubmit` and a pygfx render + readback.

| Variant | Result |
|---|---|
| Baseline: Skia GPU context first, then pygfx (Vulkan) | hangs (killed at 120 s) |
| Baseline + ANGLE context | hangs |
| A: Skia on ANGLE's EGL context | not possible with skia-python 144.1: `GrDirectContext.MakeGL()` with the ANGLE context current returns None (Skia's native interface on Windows is WGL), and `GrGLInterface` has no constructor from a proc-address function in the binding |
| B: wgpu on D3D12 (`WGPU_BACKEND_TYPE=D3D12`), Skia first | hangs, with and without ANGLE |
| C: pygfx on its own thread, Skia first | hangs |
| C: pygfx (wgpu device) created first, then Skia's GL context | passes, with and without ANGLE |

So the hang depends on the order: a wgpu device made after Skia's OpenGL context hangs the first frame; made before,
the three run together. In ComfyUI a 2D render usually makes Skia's context before any 3D layer exists, so pygfx runs
in a worker process. On Linux Skia uses the CPU raster and the conflict does not arise.

## Testing

| What | Where |
|---|---|
| Coverage of the registry | `tests/native/test_coverage.py` |
| Golden frames per scene, exact checks (order independence, hold without flicker, static layer unchanged), outputs, errors | `tests/native/test_native.py`, scenes in `tests/native/scenes.py`, frames in `tests/golden/native/` |
| Parity with stored Chrome frames (no Chrome started) | `tests/native/test_parity.py`, refs in `tests/refs/chrome/` |
| Package scenes and their example lists | `tests/native/scenes_<name>.py` (`SCENES`, `PARITY`), merged by `scenes.py` / `api_frames.py` |
| Family, API and bench tests on both backends | the Chrome test modules with `BOTH_BACKENDS = True` (`tests/test_*.py`): each test runs as `[native]` and `[chrome]` |
| Examples' frames through `/prompt` against the Chrome references | `tests/native/test_native_api.py` (`api_frames.PARITY`), `test_text_api.py` (kerning examples) |
| Lottie, cross-package fixes | `tests/native/test_lottie.py`, `test_integration_z.py`, scenes `scenes_lottie.py`, `scenes_integration.py` |
| Graph-format workflows of the examples | `tests/test_api_to_workflow.py` (`code2video/agent/api_to_workflow.py`) |
| Values and easing vs the Chrome runtime (1e-12) | `tests/native/test_values.py` |
| Workers | `tests/native/test_workers.py` |
| The pack without the native packages | `tests/test_no_native.py` |
| The pack without Chrome (native only) | `tests/test_no_chrome.py` |
| Preview and describe routes, the render thread's queueing | `tests/native/test_preview.py`, `tests/native/test_preview_describe.py` |

Thresholds (`tests/native/harness.py`), compared at 480x270:

| Class | Kinds | Thresholds |
|---|---|---|
| geometry | shapes, images, video, transforms, groups | SSIM >= 0.985, mean <= 1.0, px > 32 <= 1 %, content box shift <= 1 px |
| text | text | SSIM >= 0.97, mean <= 3.5, content box shift <= 1 px |
| effects | deterministic shaders | SSIM >= 0.98, mean <= 2.0 |
| effects-noise | grain, glitch, scatter | channel mean / std within 2 levels, SSIM at 1/8 size >= 0.97 |
| transition | GL and preset transitions | SSIM >= 0.99 |
| 3d | scene3d | SSIM >= 0.97, alpha mean <= 1.0, silhouette IoU >= 0.98 |
| lottie | lottie (ThorVG against lottie-web) | SSIM >= 0.97, mean <= 1.5, content box shift <= 2 px |
| lottie-text | Lottie text layers | SSIM >= 0.94, mean <= 3.5, content box shift <= 2 px |

Golden frames (320x180): mean <= 0.1 on the same machine and raster. On another platform or raster the golden and
parity limits are the cross-machine ones (section "Linux aarch64"). Exact: forward, reverse, shuffled and new-session
renders of a frame are identical; a hold has zero difference between neighbouring frames; a layer that does not
change stays identical while others move.

A scene that cannot meet its class for a deliberate reason has `parity=False` and the reason in `why`
(`text_basic`: Chrome's LCD antialiasing on static small text
and Blink's paint-offset rounding give SSIM 0.968).

Backends of a run (`tests/conftest.py`): a Chrome test module that sets `BOTH_BACKENDS = True` runs each of its
tests twice, `[native]` and `[chrome]`, except tests marked `chrome_only` (the Chrome page, CDP, three.js code layers,
the JS runtime) or `neutral` (renders nothing: validation, schema, audio maths). The backend reaches `render_*`
as what `auto` gives during the test; prompts of a chrome run go to a second test ComfyUI whose `auto` is Chrome
(`tests/comfy_server.py` `BACKEND`), so the test bodies are the same for both. The native per-package API modules that re-ran the Chrome
tests' checks with a native server (test_media_api, test_data_api, test_structure_api, test_3d_pygfx_api,
test_effects_api, test_audio_native, test_bench_native, the wrappers in test_text_api / test_native_api) are gone:
those checks are the `[native]` runs now.

```
pytest                                      # native first: native tests, [native] runs, Chrome-only tests
pytest --backend both                       # everything, also the [chrome] runs
pytest --backend chrome                     # Chrome only (the default when the native packages are missing)
pytest -m native_only                       # the native tests and the [native] runs
pytest -m "chrome_only and not api"         # Chrome tests that do not start ComfyUI
C2V_HARNESS_OUT=dir pytest tests/native     # write native | chrome | diff side by sides
```

The API modules share one test ComfyUI per session (`comfy_session`); its startup wait runs as long as its log grows
(no progress for `C2V_COMFY_TIMEOUT`, default 240 s, fails it).

## Linux aarch64

| Piece | On Linux aarch64 |
|---|---|
| Skia | CPU raster (`auto`); `GrDirectContext.MakeGL()` returns None even with a desktop GL 4.6 context current through NVIDIA's EGL (the Linux wheel looks up GLX), so `raster="gpu"` stops with an error that says to use `cpu` |
| GL effects, transitions, particles, shader layers | comfy-angle's EGL: ANGLE on Vulkan, OpenGL ES 3.2 |
| 3D (pygfx) | wgpu adapters: the GPU on Vulkan (used), llvmpipe, OpenGL |
| Lottie | thorvg-python 1.1.4 |
| Chrome backend | started with ANGLE on Vulkan (`--use-angle=vulkan`), also on lavapipe (`--ignore-gpu-blocklist`), and SwiftShader where there is no Vulkan driver. Chrome's own `Vulkan` feature stays off: headless it finds no Vulkan surface, its compositor falls back to software and shows every canvas blank. Each Chrome is asked once to show a 2D and a WebGL canvas, and a render stops with an error when they come out blank. `--password-store=basic` keeps it from waiting 25 s for a locked desktop keyring; an unpackaged Chromium on Ubuntu 24.04 also needs `--no-sandbox` (AppArmor), e.g. through a wrapper script named `chromium` on PATH |

Golden frames and Chrome references record the platform and raster their limits were set on
(`harness.GOLDEN_MADE_ON`, `harness.REFS_MADE_ON`, both `win32 gpu`); on another machine `golden()` and `compare()`
use `GOLDEN_CROSS` and `CROSS`, set from a Linux aarch64 run (worst measured value, 480x270 unless noted):

| Class | Cross-machine limits | Measured worst on aarch64 | What differs |
|---|---|---|---|
| geometry | SSIM >= 0.985, mean <= 2.0, px > 32 <= 1.5 %, box 1 px | mean 1.84, px 1.2 % | video decoders' colour (channel mean 2.7), edge antialiasing |
| text | SSIM at 1/4 >= 0.98, mean <= 3.5, px > 32 at 1/4 <= 2 %, box 3 px | SSIM/4 0.988, px/4 1.4 %, box 3 | CPU against GPU antialiasing of glyphs (full-size px > 32 up to 4 %) |
| effects | SSIM at 1/4 >= 0.99, mean <= 2.0, px > 32 at 1/4 <= 1 % | SSIM/4 0.995, px/4 0.75 % | antialiasing under the effect |
| transition | SSIM at 1/4 >= 0.99, px > 32 at 1/4 <= 0.8 % | SSIM/4 0.993, px/4 0.55 % | as above |
| effects-noise, 3d, lottie | as on Windows | | |
| golden | mean <= 1.8, px > 32 at 1/4 size <= 0.25 % | 1.73, 0.17 % | text antialiasing (full-size px > 32 up to 1.4 %) |

Noise, dissolves and random tiles come from one hash (`HASH_GLSL` in `schema/constants.py`, in the preamble of every effect and
transition on both backends). It computes with whole numbers below 2^24 in 32-bit floats, so every GPU, driver and compiler gets
the same bits (`tests/test_hash.py` compares them with integers); shader code hashes cells and pixels, not coordinates.

Kerning comparisons (`KERNING_CROSS`, `EXAMPLE_KERNING_CROSS`) use SSIM at 1/4 size the same way. Skipped off
`win32 gpu` with the reason (`Scene.cross_skip`): text_scripts, text_rtl and z_lottie_sk_text_tracking (Windows
system fonts: Arial Black, Segoe UI and its Arabic and Hebrew, Arial Bold). The examples name bundled fonts only, so they look the same on
every machine. Chromium 161 on Linux: two tests are xfail there (`test_text_animator_on_text_on_a_path`, one turned
glyph 36 levels off on 20 px; `test_motion_blur_with_motion_path`, the sharp dot has 38 half-lit px against 32 on
Windows).

## Dependencies

The native block of `requirements.txt` says what each package is for. The renderer starts with skia-python, uharfbuzz,
regex and fonttools (and moderngl on Windows); the others serve text, 3D and Lottie. ComfyUI brings comfy-angle and
PyOpenGL. ThorVG (Lottie) is MIT; the thorvg-python ctypes binding that ships its library is LGPL-2.1, used as a
library (compatible with GPL-3.0). Without it the pack imports and a Lottie layer is reported as needing it (`auto` uses Chrome).

## Text

Native now: the `text` layer with every param, the `textAnimator` chain entry, the `captions` layer. Files:
`render/native/text/` (fontbook, shape, bidi, breaker, layout, units), `kinds/text.py`, `kinds/text_place.py` (text on a path,
snapping), `kinds/text_paint.py` (fills, underlines, caret), `kinds/textanim.py`,
`kinds/captions.py`; tests `tests/native/test_text.py`, `test_text_api.py`, scenes `tests/native/scenes_text.py`.

### The text engine

| Step | What it does |
|---|---|
| Fonts | CSS family lists: bundled fonts (woff2 converted once), system fonts through Skia's font manager, GDI-style names that are a family's face (`Arial Black`, `Segoe UI Semibold`); per grapheme the first face that covers it, else the system's fallback for the character; characters with Unicode's emoji presentation, keycaps, flags, skin tones, ZWJ sequences and anything followed by VS16 go to the emoji font (`und-Zsye`), drawn in colour; VS15 asks for the text form |
| Axes and features | The CSS weight sets `wght`; `variation` sets any axis the face has (clamped; values rounded to 0.001 for the cache); `font_features` as CSS writes them (`"tnum, ss01"`, `"liga 0"`, `"salt 2"`); `kern` on; ligatures off under letter spacing (as Blink) and when Text Animator units are characters |
| Shaping | Runs of the same face, bidi level and complex script, HarfBuzz with the axes and features; glyphs keep their grapheme, x and y offsets |
| Bidi | `text/bidi.py`, UAX #9 for a left-to-right paragraph (a text layer is one in Chrome): W1-W7, N0 with the common bracket pairs, N1-N2, I1-I2, L1, L2. Explicit embeddings, overrides and isolates (U+202A-202E, U+2066-2069) are refused by `check.py` before the render. python-bidi is not used: its wheel is LGPL-3.0 |
| Breaking | UAX #14 (uniseg) at grapheme boundaries, plus kinsoku (no line starts with closing punctuation or small kana, none ends with opening punctuation) and ICU's "no break after `/` before a letter" (URLs stay together, as in Chrome). Scripts that need a dictionary (Thai, Lao, Khmer) break at spaces only. A word longer than the line overflows (`overflow-wrap: normal`) |
| Lines | Blink's line box: per font on the line, rounded ascent / descent and the half-leading floored to whole pixels; the line covers every font's box and the primary font's strut (mixed fonts can make a line taller, as in Chrome); spaces at a wrap hang; a trailing newline adds no line |
| Placement | Skia puts the baseline of unrotated text on a whole pixel and x on a quarter pixel. A text layer whose own chain does not move it (no animated transform, no moving enter / exit) gets its position (x, y, not the anchor offset) rounded to whole pixels when drawn unrotated and unscaled: that is where Blink paints a layer it does not composite, so static text lands on Chrome's pixel rows (text_basic went from SSIM 0.968 to 0.9925). Moving text keeps its fractional place; its baseline steps by whole pixels like Chrome's painted text (measured: mean second difference of a slow rise 0.241 native, 0.224 Chrome). Backgrounds and the caret are pixel-snapped |
| Large and perspective glyphs | `put(canvas, blob, paint, size, x, y)` draws every text blob. Ganesh draws glyphs of 162 px and up, and all glyphs in perspective, from distance fields whose edge pixels move by a level with the glyph's slot in the atlas, so with the frames drawn before; `put` gives these an identity mask filter, which makes Skia rasterise the glyph itself. A frame drawn alone equals the frame drawn in sequence (`tests/native/test_frame_order.py`) |
| Caches | `layout()` is an LRU of 2000 by (text, Style); each Layout keeps its Skia text blobs (whole text, reveal prefixes, animator units) and its word segmentation; typefaces per axis position and HarfBuzz fonts are LRUs of 96 per face |

Additions to the interface (`text/__init__.py`, all additive): `Style.variation` (`(("wght", 650.0),)`, sorted),
`Style.features` (CSS string); `Run.ys` (y offsets), `Run.level` (bidi level); `Line.top`, `Line.height`;
`Layout.style`, `Layout.gx0 / gx1 / gline` (per grapheme: left, right in box coordinates, line index),
`Layout.grapheme_box(i)`, `Layout.cache`; `blob(layout, key, pick)` (a cached text blob of the graphemes `pick`
keeps, in box coordinates); `words(layout)` (word index per grapheme, -1 for whitespace, counted as textanim.js does);
`skfont(..., variation=())`. `text.bidi.levels / visual_order` and `text.breaker.breaks` are usable on their own.

Anchors: a text layer's `st.anchors` is a mapping computed on first use: `char<N>`, `line<N>`, `last` -> `(left, top,
right, bottom)` in the layer's box (before the layer's transform), of the shown graphemes (whitespace skipped; under a
Text Animator or on a path, the units' transformed bounds). The ref pass converts them to the measuring layer's frame.

### Text params

Caret (bar / underscore / block, zero width in the layout, steady while typing, blinking with `caret_blink`),
`variation` (animatable), `font_features`, `auto_fit` (`scale`, `shrink`; size from the rounded box width as Chrome's
`offsetWidth`), gradient `color` (spans the box with padding; with a shadow the shadow is a drop-shadow filter on the
layer, as in Chrome), text on a path (`path`, `path_offset`, `path_loop`, `path_shift`, alignment; one RSXform blob),
stroke with paint order stroke-then-fill, shadow, background, padding, italic (synthetic oblique when the face has
none), the typewriter reveal.

Styled spans (`markup`, `docs/shapes-text.md`): `kinds/text.py` parses the markup (`schema/markup.py`, the same grammar
as text.js `markup`), puts the spans that change font, size, weight or italic into `Style.spans` as grapheme ranges
(shaping splits runs there; each span's font gives its line box as Blink's inline boxes do: `line_height` x its own
size, rounded ascent and descent) and keeps colour, background and underline per grapheme in `st.data["marks"]`.
Fills are drawn per colour group, backgrounds and underlines as unsnapped rects (Chrome paints inline backgrounds and
decorations at fractional positions), merged per run and line, or per Text Animator unit. Scene `text_markup` (a
sentence with a bold yellow word, italic, underline; a word animator over a highlighted word and a bigger serif word;
a three-line Source Code panel revealed by line) against Chrome: SSIM 0.988-0.994, mean 0.57-0.84. Seen in the diff: Chrome's
line-split units sit 0.7 px lower (also without markup); Chrome draws an underline under word units in pieces per
character.

### Text Animator

Units are graphemes, words (UAX #29 words, punctuation joined to the word before it) or lines as the layout broke
them; timing, orders (seeded random), presets, `properties` (pairs, `[lo, hi]` seeded ranges, ANIM_VALUEs in unit
seconds), typewriter, scramble (replacement glyph centred in the original advance), `fill_opacity`, 3D. Each unit is
drawn under its own matrix round its box centre, lines > words > characters nesting as the runtime's elements do;
opacity multiplies down the nest, a blur is a layer on the unit, a unit with opacity and a stroke or shadow is drawn
as a group. `space: unit` flattens each unit with its own perspective; `space: layer` composes the units' 4x4
matrices under one perspective at the layer centre. A gradient travels with each character. Units without 3D use
Skia matrices directly (numpy only for 3D units).

### Captions

Paging (max_chars in UTF-16 units, max_width, max_lines, pauses, `new_page`, linger), uppercase, the block at top /
centre / bottom with margin, background box with padding and radius, colour / karaoke / pop highlight (pop margins
push the neighbours as in the DOM), stroke, shadow. Words arrive normalised by the nodes, so every input format the
nodes accept renders the same in both backends.

### Differences from Chrome

| Difference | Visible at normal size? |
|---|---|
| Kerning between Text Animator character units is kept; Chrome lays each character out as its own inline block and loses it, so animated words are a few pixels narrower (text_animator: SSIM 0.958 at 640x360; with kerning off it would be 0.991) | yes, side by side: "ROTATE ANIM" 174 px native, 180 px Chrome |
| No LCD (coloured) antialiasing on static text | only in a diff |
| UAX #29 words: a Chinese word is one character here; Chrome's dictionary groups several (word-split animators on CJK) | yes, on CJK with split word |
| Gradient on text on a path: Chrome draws stray unturned glyphs (the element's own `background-clip: text` clips to the turned spans' text at their unturned places; clearing it makes Chrome drop glyphs instead), native colours each glyph by its place | yes (Chrome's side; scene `text_path_gradient` keeps it native-only) |

Fixed on the Chrome side: with `space: layer` the shared perspective never reached the characters, because the
animator's root element between the text element and the lines was flat; it is `preserve-3d` now (textanim.js, one
line), so letters in a shared space shrink when they move away (`shapes_text_path_3d`, B02 scene 4) as the docs say.

### Parity and checks

| Scene / example | Class | Worst frame |
|---|---|---|
| text_basic | text | SSIM 0.9925, mean 1.80 |
| text_scripts (Latin 11-72 px, CJK, mixed, emoji, tnum, Arial Black, wrapped) | text | SSIM 0.9913, mean 2.26 |
| text_rtl (Arabic, Hebrew, mixed with numbers and brackets) | text | SSIM 0.9992, mean 0.72 |
| text_style (gradients, hollow, shadow, variable weight, carets, auto_fit) | text | SSIM 0.9932, mean 1.26 |
| text_path | text | SSIM 0.9955, mean 0.38 |
| text_animator_units (words, lines, fill_opacity, random ranges, gradient) | text | SSIM 0.9893, mean 0.87 |
| captions_modes (karaoke, pop, colour, paging, positions) | text | SSIM 0.9978, mean 0.71 |
| text_animator, text_animator_3d (character units: kerning allowance in test_text.py) | text, relaxed | SSIM 0.958 / 0.976 |
| captions_karaoke, shapes_text_style (examples, test_native_api.py) | text | SSIM 0.9772, mean 1.28 |
| anim_text_animator (example, kerning allowance in test_text_api.py) | text, relaxed | SSIM 0.9688, mean 2.25 |

Crops at 100 % and 400 % (Chrome left, native right) for Latin, CJK, mixed, small and display sizes, RTL, paths, 3D
and captions were compared by eye. References of the relaxed scenes and examples are written by
`python -m tests.native.scenes_text`.

Examples through `/prompt` with backend native and the Chrome API tests' own checks (`test_text_api.py`):
anim_text_animator, captions_karaoke, shapes_text_style, anim_kinetic_typography and shapes_morph_gooey pass in
full; shapes_text_path_3d renders in full and its text flows, but its check (dark glyph pixels on the orange band
after H.264) is xfail: native dark-on-light text is thinner than Chrome's, which boosts text contrast and gamma
(lossless 909 vs 1346 px; skia-python 144 has no SurfaceProps contrast / gamma to match it); B02 runs in `test_bench_native.py`, word_timings in `test_audio_native.py`.

Text in perspective (a `rotation_x` / `rotation_y` with `perspective` on a text layer without a Text Animator) is drawn
flat into an image at the scale it shows at and that image put in perspective (`datadraw.flat`, as the chart and device kinds
and the browser do): scene `text_perspective` (SSIM 0.988-0.997 against Chrome, order-independent). Character units
of a Text Animator keep their kerning, so a word has the same width animating and at rest (no jump when an animator
starts or ends; `test_animated_word_keeps_its_width`); Chrome's units lose the kerning, which is the allowance above.
