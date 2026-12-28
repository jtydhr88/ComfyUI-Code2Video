# Browser runtime

`web/runtime/` turns a composition into DOM and shows any frame on request: the page the Chrome backend renders. It has no dependency on the ComfyUI front end and no build step: plain scripts, two JSON files.

| File | Role |
|---|---|
| `index.html` | The page: a `#stage` div, CSP that only allows the page's own origin |
| `core/*.js` | `easing.js`, `colors.js` (colours, interpolation), `registry.js` (kinds, schema, state), `values.js` (property evaluation, presets, `c2v.util`), `compositing.js`, `tree.js` (timing, layer tree, refs), `seek.js` (chain evaluation, seek) |
| `runtime.js` | `c2v`: loads the data files and the kind scripts, `load` |
| `schema.json` | Generated from the Python registry: kinds with params and defaults, easing names, blend map, the list of kind scripts to load |
| `presets.json` | Enter / exit presets and sequence transitions |
| `kinds/*.js` | Kind implementations, loaded in the order of `schema.json` `scripts`; `index.html` loads the modules they share (`numbers.js`, `effects/*.js`, `scene3d/*.js`) |
| `effects.json`, `fx/` | Effect catalogue and the WebGL shaders of effects and transitions (`docs/effects.md`) |

The renderer gives the page its files itself (`code2video/render/page.py`).

## Model

- Seek only. The runtime never plays; `seek(n)` sets every layer to frame `n` from scratch. Anything a layer keeps
  between frames is a bug, and the renderer's determinism check (frames rendered forward, then backward) reports
  the layer.
- `Math.random` is replaced by a generator reseeded for every frame and layer (`hash(layer path)` and the frame
  number), so random-looking code is repeatable.
- Every layer is an absolutely positioned `div.c2v-layer` (`data-path`, `data-kind`), children inside their parent's
  element, precomp contents inside a scaled `div.c2v-precomp`. Text is laid out by Chromium.
- Which layers get their own compositor layer (`will-change: transform`) is decided in one place, at load; see
  "Compositor layers" below.
- A frame is evaluated per layer in tree order: chain entries resolved at the layer's local time, `remap` hooks
  run (content time), params resolved at the content time (defaults from `schema.json`, then param references,
  then ANIM_VALUEs), `pre` hooks run, entries applied in order to a state `{tr, mod, params, filters, byId,
  childHooks}`, `late` hooks run, the parent's `childHooks` run, the kind's `update` called (with `ctx.t` = content
  time), `post` hooks run, then the transform, opacity, blur, clip and blend mode written to the element style.
  Children of a layer with a time remap are evaluated at the remapped time (a fractional frame on their clock).

## Page API (same window)

```js
await c2v.ready                      // schema.json, presets.json and kind scripts loaded
const r = await c2v.load(composition, options)
// r = {frames, width, height, fps, duration, layers, warnings}
await c2v.seek(frame)                // resolves when every image / video frame needed is decoded
c2v.read([[path, value, t], ...])      // values as the frame on the page gives them: refs measured in the composition at the precomp path ("" = the film)
c2v.solo(i | null)                   // show only top-level layer i (determinism diagnosis)
c2v.state                            // {frame, frames, width, height, fps, duration}
```

`options`:

| key | meaning |
|---|---|
| `transparent` | no canvas background (for alpha renders; the page background must be transparent too) |
| `values` | `{name: value}` param values over the composition's defaults |
| `media` | `{reference: url}` for every media reference used; without an entry a reference that is not already a URL (`http(s):`, `/`, `./`, `blob:`, `data:`) throws |
| `videoFrames` | `{layer path or reference: {url, fps, count, t0}}`: extracted frames, `url` contains `{i}`. Without it a video layer uses a `<video>` element |

The canvas size is the composition's; the renderer sizes the viewport to it.

## Registering kinds

Kind scripts run after `runtime.js` and register implementations; the names must match the Python registry.

```js
c2v.registerLayer('name', {
  raw: ['paramName'],                    // params passed through unresolved (e.g. a nested composition)
  transform: {x: 0.5},                   // optional transform defaults for this kind
  create(el, params, ctx) {},            // once at load; params resolved at t = 0
  async load(el, params, ctx) {},        // once at load, awaited (decode media here)
  update(el, params, ctx) {},            // every frame; may return a promise (awaited by seek)
});
c2v.registerChain('name', {
  sparse: true,                          // do not fill registry defaults into this entry's params
  moves: true,                           // the entry moves the layer every frame: give it a compositor layer
  slides: true,                          // the entry changes the layer's own x / y with time
  scales: params => false,               // the entry animates the scale of the layer and its contents: no compositor layer
  keepsLayer: params => false,           // the entry needs a compositor layer even then (SVG filter effects)
  raw: ['paramName'],                    // params passed through unresolved (e.g. ANIM_VALUEs sampled on another clock)
  remap(params, t, ctx) { return t2; },  // optional: content seconds for layer seconds t (time remap)
  pre(state, params, ctx, entry) {},     // optional, before any entry; return true to skip apply
  apply(state, params, ctx, entry) {},   // in chain order
  late(state, params, ctx, entry) {},    // optional, after every entry was applied, before update
  post(state, params, ctx, entry) {},    // optional, after the kind's update (the element holds this frame's content)
});
c2v.registerAnim('name', {sample(params, t, scope) { return value; }});
```

Hooks for kinds that work on pixels (the effects family, `docs/effects.md`):

```js
c2v.registerChain('effect', {
  setup(node, entry, ctx) {},            // once at load, after the layer and its children are built; may wrap the
                                         // element: set node.el to the element that gets the transform and keep the
                                         // kind's own element as node.content (create / load / update get that one);
                                         // a chain hook that edits the kind's DOM uses ctx.node.content || ctx.node.el
  apply(st, p, ctx, entry) {},
});
// a layer kind with children may hold them in its own element and canvas: in create set ctx.node.childEl (where
// they are built) and ctx.node.childScope = ctx.makeScope(w, h, ctx.scope.values) (their W, H; the device mockup's
// screen)
c2v.afterSeek(async frame => {});        // after every seek, once all layers are updated and media decoded
c2v.waitFor(promise);                    // c2v.ready waits for it (a data file a kind script fetches)
await c2v.seek(12.25, true);             // a sub-frame (motion blur); ctx.frame and the random seed stay on 12
await c2v.seek(12, true, 12.25);         // layer motion blur: switched-on layers (and their groups) on 12.25, the rest on 12
```

`ctx`: `W`, `H` (the layer's canvas in px), `fps`, `frame`, `time` (composition seconds), `t` (layer seconds),
`duration` (layer seconds), `mod` (enter / exit channels: `opacity scale dx dy rotation blur reveal clip*`),
`params`, `state`, `parentState` (the parent layer's `state`, null at the top), `node`, `scope` (`{W, H, values, fps}`, also the third argument of `sample`), `media(ref)`, `videoFrames(ref)`, `random`, `util`,
`buildLayers`, `makeScope`.

`state` in chain kinds: `tr` (transform fields), `mod`, `params` (the layer's resolved params, writable),
`filters` (CSS filter strings appended to the element's filter: the hook for DOM effects), `byId`, `entries`,
`childHooks` (functions `(childState, childCtx, childNode)` every direct child runs after its own entries: how a
camera with parallax moves each child by its depth).

`c2v.util` exposes `easingFn springStep lerp parseColor cssColor fillCss resolve resolveParams setPath applyPreset
clamp01 isAnim hash kindDefaults presets epoch registerLerp`, and from `kinds/sources.js`
`hash01(seed, i)` (seeded value in [0, 1), the same in Python: `code2video.kinds.motion.hash01`) and
`fractal(seed, x, octaves)`. `kinds/geometry.js` adds `c2v.paths` (SVG path data to cubics, lengths, trim, point at a
length, morph) and `c2v.measureLayer(node, anchor, scope)`.

Hooks added with the shape and text extensions (`docs/shapes-text.md`):

```js
c2v.registerLayer('name', {
  composite: true,                       // or composite(layer): content follows time, promote it ("Compositor layers")
  afterChildren(node, st) {},            // after the children were updated this seek (group layout)
  anchor(el, name, node) { return rect; },  // a named anchor as a client DOMRect, for ref values; elements inside the
                                         // layer with data-c2v-anchor="name" are found without it
  refs(layer) { return ['id']; },        // ids of layers this kind reads while it updates (particles from a shape's
                                         // outline): evaluated after them, as a ref holder is
});
node.copies = [node, ...];               // nodes drawn beside this one (repeater, echo; built with ctx.buildLayers in a
                                         // chain setup): loaded, seeked with it on the same clock and parent, hidden
                                         // when it is off; a copy's video frames are the original's
c2v.util.current                         // the node being evaluated (refs measure in its parent's frame)
c2v.util.projectCamera(tr, cam, depth, W, H)  // a camera's projection of a point (group layout under a parallax camera)
c2v.util.registerLerp((a, b, k) => v);   // interpolate other strings (path morphs); return undefined to pass
```

Refs: `c2v.load` registers every layer with an `id` in its composition's scope (`scope.ids`, `scope.root` = the
element its layers sit in) and orders the layers that hold `ref` values by what they measure (an unknown id, a ref to
the layer itself or inside it, and cycles throw). A seek evaluates the tree as before with every ref at its default,
then evaluates the ref-holding layers again (children and the parent's layout included) in that order; a layer counts as
final for refs once it was evaluated in this seek (`node.finalEpoch === c2v.util.epoch`). A ref is measured in the frame
of the element the consuming layer sits in: three zero-size probes in that element give its screen frame (any 2D
transform of the parents), and the measured points are mapped back into it; the measured layer's own box is its four
corners through its computed transform.

## Video layers

Two ways to show a video frame, compared on a 30 fps H.264 source with B-frames by reading the frame number out of
every rendered frame:

| Case | frames: wrong | `<video>` seek: wrong |
|---|---|---|
| same fps (30), forward / reverse / random | 0 / 0 / 0 | 17 of 60 in each order |
| same, `<video>` seeked 1 ms past the frame start | | 0 / 0 / 0 |
| composition 24 fps on a 30 fps source | 0 of 48 | 0 of 48 (1 ms bias) |
| `trim_start` 0.5 s, `speed` 1.5 | 0 of 60 | 0 of 60 (1 ms bias) |

Forward, reverse and random orders gave the same pixels for both methods. Without the 1 ms bias a seek onto an exact
frame boundary showed the previous frame about a third of the time.

Decision: the Python render path extracts frames. `prepare()` decodes the source with PyAV onto a uniform grid
`t_i = trim_start + i / source_fps` (the frame on screen at `t_i`, so variable-rate sources come out constant-rate),
scales them to cover the canvas at most, writes JPEG q95 files into `<media store>/cache/frames/<key>/`, cached by
source path, file size, mtime, time range and output size, and passes `videoFrames` to the page. The runtime maps layer time to
`floor(t * speed * source_fps)` (modulo the count when looping) and swaps an `<img>`. It is exact by construction, about
twice as fast as `<video>` seeking, and covers codecs that Chrome cannot decode but FFmpeg can (HEVC, ProRes).
The `<video>` path (seeking to the wanted time + 1 ms and waiting for `seeked`) stays for hosts that load the
runtime without the Python step; it matched exactly on this H.264 source and depends on Chrome's decoder.

## Fonts

`fonts/fonts.json` lists the bundled fonts (OFL, licence files beside them): Inter, Bebas Neue, JetBrains Mono, EB Garamond (serif), Nunito (rounded), Montserrat (wide), Kaushan Script (brush script),
Noto Sans SC (GB2312 subset), Noto Serif SC (Song style) and Long Cang (Chinese handwriting). The Latin faces cover latin and latin-ext; their CJK and other characters come
from the family's fallback, `sans-serif`, which is Noto Sans SC. `generic` and `fallback` in `fonts.json` say which font
each generic family is and which fonts follow every `font` list; the native backend reads the same two. `fonts/fonts.js` (loaded by `index.html` after `runtime.js`) declares every face with the
FontFace API, so they shadow installed fonts of the same name, and exposes `c2v.fonts.{ready, css(list), forCode(text), load(css),
preload(comp), list()}`. `c2v.load` calls `preload` before building the layers: it loads every face of each bundled family named in
a `font` param anywhere in the composition, or in the registry default of a layer kind that has a `font` param the
layer does not set, with the bundled fonts of the fallback list. Measuring code (captions, chart) therefore measures with the final font on the first frame.

## Canvas layers: shader, Lottie, code

- Shader: one WebGL2 context per layer (`premultipliedAlpha: false`, `preserveDrawingBuffer: true`), a full-screen
  triangle, the fragment source compiled at load. Uniforms are set by their declared type (float, int, bool, vec2-4,
  sampler2D); colour strings become vec3 / vec4. Compile errors are thrown from `load` with the user's line numbers
  (the wrapper's header is subtracted) and the source line, and logged as a console error.
- Lottie: `vendor/lottie/lottie_light.min.js` is loaded on first use; each frame calls `goToAndStop(frame, true)`.
- Code: a hidden `<iframe sandbox="allow-scripts">` (opaque origin) loads `kinds/code-frame.html`, whose CSP allows
  only inline, `blob:` and `data:` sources (no `connect-src` to anything but `blob:` / `data:`, `frame-src 'none'`),
  and the parent page's CSP refuses framing anything but its own origin, so a navigation away fails too. Chrome
  resolves no host at all (`--host-resolver-rules`), so preconnect hints and navigations make no connection. The page
  sends the code, params, assets (as ArrayBuffers) and, with `three`, the three.js sources (run as an import map entry
  `three` plus `window.THREE`). Per frame it sends `{t, frame, params}`; the frame sets `Date.now` / `performance.now`
  to `t`, reseeds `Math.random`, clears the 2D canvas and its state, calls `renderAt`, and returns the `#stage` canvas as an ImageBitmap that the layer
  shows in its own canvas. A call without an answer in 10 s fails the render, and so does a Chrome process past 3 GB
  while a composition holds a code layer. The screenshot therefore never waits on the iframe's compositor. Errors, uncaught
  exceptions and CSP violations in the frame are forwarded as console errors of the page (`code layer <path>: ...`).
  A layer whose code keeps state between calls fails the determinism check, which names it (`layers[i] (code)`).

- 3D scene (`kinds/scene3d.js`, `docs/3d.md`): three.js imported as a module through the import map in `index.html`
  (its hash is in the CSP), one WebGL context per layer (`alpha`, `premultipliedAlpha`, `preserveDrawingBuffer`),
  objects built at load and set from their params every frame. Contexts of scenes that left the page are released at
  the next load.

## Compositor layers

`core/compositing.js` decides in one place (`compositing()`, once per layer when it is built, Repeater / Echo copies included)
whether a layer's element gets `will-change: transform`, and `applyStyle` writes promoted layers slightly
differently. Three Chrome behaviours drive it, each measured as pixels that differ when the same frame is reached
in another seek order (forward / reverse in one page, or a second page that saw the frames in another order):

- A promoted layer keeps the raster scale of an earlier frame when its scale changes: a spring on scale differed by
  up to 37 levels; a composited child of a zooming camera the same way.
- A promoted layer that turns (its own rotation, a parent's, a camera roll) keeps glyph rasters of an earlier frame:
  a name plate in a group tilting by 6 degrees (B03) differed by up to 54 levels between two pages. Under a camera
  that only pans at a fixed zoom, promoted charts and counters differed by up to 107 levels between two pages.
- A promoted layer keeps the sub-pixel raster offset of an earlier frame when a *transform* moves it: a counter
  anchored right or centred, whose `translate(-anchor %)` changes with the number's width, differed by up to 64
  levels. Moves through `left` / `top` (layout) are re-rastered and match.
- A gradient repainted in part (the region under a layer that moved or redrew) comes out 1 level different from a
  full repaint: 10-40 % of the pixels under a moving layer, 15,938 of 230,400 under a growing chart.

| Rule (first match wins) | Layer | will-change |
|---|---|---|
| 0. a chain kind keeps a layer | a chain kind whose `keepsLayer(params)` is true: an effect drawn as an SVG filter (`colorMatrix`, `turbulentDisplace`); on a flat turning layer such a filter differed by 164 levels between seek orders | `transform`, even where rule 1 or 2 applies (descendants are still marked) |
| 1. its raster changes with time | Transform `scale`, `rotation`, `rotation_x`, `rotation_y` or `perspective` holds an ANIM_VALUE; Animate on one of those; Enter / Exit (or a sequence transition) with a preset that animates `scale` or `rotation` (`scale`, `pop`, ...); a chain kind whose `scales(params)` is true: every Camera, a Motion Path with `auto_orient` | none; the element is marked `data-c2v-scaled` |
| 2. inside a layer of rule 1 | any descendant: children, precomp contents, device screen contents, Repeater / Echo copies built there | none (marked too) |
| 3. it moves | Transform with an ANIM_VALUE, Animate on anything, Enter / Exit, a chain kind with `moves` (text animator, motion path without auto_orient) | `transform` |
| 4. it repaints | an ANIM_VALUE anywhere in its own params (raw params such as a precomp's composition excluded); a kind with `composite: true` or `composite(layer)` true (chart, counter, cursor, callout, route: content that follows time) | `transform` |
| 5. it holds a gradient | a `fill`-type param set to a gradient object (background, shape fill / stroke, text colour / background, captions background) | `transform` |
| 6. otherwise | static layers | none |

How a promoted layer is placed: its anchor offset goes into `left` / `top` (`x * W - anchor_x * width`), and its
transform has no `translate(-anchor %)`; a layer that is not promoted keeps the translate. Group layout places
promoted children the same way.

Notes:

- Rules 1 and 2 win over everything: a gradient or a chart inside a camera group is not promoted. Under a camera every
  frame repaints the scaled subtree, so the partial-repaint difference of a gradient did not show there (matrix).
- Effects (`docs/effects.md`) wrap the layer in a host after the decision; the host takes the element's
  `will-change` and the element drops it; the anchor offset is computed from the kind's element (the host's size
  is set from it later in the frame). The effect canvas inside the host is always promoted: it is a texture layer,
  drawn at its own pixel size, so rule 1 does not apply to it.
- Chrome draws a promoted layer that does not move at whole pixels, and at its fraction when it is drawn into a canvas.
  An adjustment layer with a time range therefore draws the layers below through its canvas only while it is on, and
  the promoted layers below it that hold still are placed on whole pixels: outside its range the frame is the one
  without it, and nothing shifts where it starts and ends.
- Kinds do not set `will-change` themselves; they declare `composite`, `moves`, `scales` or `keepsLayer`.

`tests/test_compositing.py` renders every combination of background (gradient / flat) x layer (static / moving /
scale-animated / param-animated) x camera (none / pan at a fixed zoom / push-in) x effect (none / WebGL glow) x kind
(chart / counter / text / shape) on a 320 x 180 canvas: nine frames forward and in reverse in one page, and again in a
second page in another order, and checks the pixels and which elements were promoted. Everything matches exactly
except the edges of layers whose scale is animated (rule 1, not promoted): 1 level on one of 57,600 pixels, `noise` as
below. With every promotion switched off the gradient case differed by
up to 2 levels on 40,348 pixels, so the matrix sees the problem rules 3-5 solve. `test_turned_layers_are_not_promoted`
checks turning layers (own rotation, a parent's, a camera roll) across two pages, and
`test_scaling_enter_preset_is_not_promoted` Enter presets.

## Determinism

Every seek ends on a fresh raster: `freshRaster()` takes the stage out of the layout and puts it back, so Chrome
builds new compositor layers and a frame holds nothing of the frames drawn before it (raster scale and offset, a
partly repainted tile).

`render_video` renders 5 frames forward and backward first and refuses to render when they differ. What is left
between two draws of the same frame is rounding in Chrome's GPU raster: single pixels and runs one pixel wide along
rows, columns and edges, 1-3 levels (an enlarged picture: 1,607 px by 1 level), and now and then one lone pixel of a
thin stroke by more (43 levels). `edge_noise` (`renderer.py`) recognises that shape: differences above 4 levels on at
most 4 pixels that do not touch, and no solid 3 x 3 block of changed pixels anywhere. It is reported as `noise` and does
not stop the render. Anything else, an area or a line of any size, is a layer that keeps state, and is reported
per top-level layer.
