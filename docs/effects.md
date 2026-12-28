# Effects, masks, adjustment layers, transitions, motion blur

The effects family adds pixel work to a composition that is otherwise plain DOM: effect chain entries, masks,
adjustment layers, WebGL transitions between the scenes of a sequence, and motion blur by sub-frame sampling.

| Node | Category | In | Out |
|---|---|---|---|
| `C2V_Effect` (Effect) | Code2Video/Effects | layer, effect (catalogue name), params (JSON), custom_effect (STRING), values (Autogrow of `C2V_ANIM_VALUE`) and value_params (the params they drive, in order) | C2V_LAYER |
| `C2V_CustomEffect` (Custom Effect) | Code2Video/Effects | glsl, params (JSON declarations), pad (JSON) | STRING (connect to Effect) |
| `C2V_Mask` (Mask) | Code2Video/Effects | layer, mode (shape / layer / image), shape, x, y, width, height, rotation, radius, feather, invert, matte (alpha / luma), path, source (C2V_LAYER), mask (MASK), id | C2V_LAYER |
| `C2V_AdjustmentLayer` (Adjustment Layer) | Code2Video/Effects | start, duration | C2V_LAYER |
| `C2V_LensAndFilm` (Lens and Film) | Code2Video/Effects | layer (a 3D Scene, a Group, a Sequence), the settings below, values and value_params | C2V_LAYER |
| `C2V_MotionBlur` (Motion Blur) | Code2Video/Effects | composition, samples, shutter, phase (per-layer switch: Transform `motion_blur`) | C2V_COMPOSITION |
| `C2V_Sequence` (Sequence) | Code2Video/Composition | scenes.scene0..N (C2V_LAYER), transition, transition_duration, easing, transition_params (JSON), transitions (JSON, one per seam), start | C2V_LAYER |

Example workflows: `examples/api/effects_stack.json`, `custom_effect.json`, `masks.json`, `adjustment_grade.json`,
`motion_blur.json`, `sequence_transitions.json`, `three_scenes_grade.json` (three scenes, a preset and a WebGL
transition, an adjustment layer grade over everything).

## How effects reach the pixels

A layer is a DOM element. Some effects are CSS filters on that element; others need the layer's pixels in a shader.

### Tier 1: CSS and SVG filters

`blur`, `brightness`, `contrast`, `saturate`, `hueRotate`, `grayscale`, `sepia`, `invert`, `dropShadow` are CSS
`filter` functions; `colorMatrix` (`feColorMatrix`) and `turbulentDisplace` (`feTurbulence` + `feDisplacementMap`) are
SVG filters referenced with `filter: url(#...)`, one `<filter>` per chain entry, updated every frame. Chromium
renders them exactly in the normal paint; they cost nothing measurable.

### Tier 2: WebGL on the layer's pixels

Three routes reach those pixels:

| Route | How | Cost per effected layer and frame | Determinism (frames forward, then reverse) |
|---|---|---|---|
| **In-page, `drawElementImage`** (chosen) | The layer element is a child of a `<canvas layoutsubtree>`; in the canvas `paint` event (after `requestPaint()`) `ctx.drawElementImage(el, x, y)` draws it, the canvas goes to WebGL as a texture, the passes run, the result is drawn back into the canvas, which is what is shown | one copy of the layer's pixels and the passes, inside the seek; grows with the layer's size | identical in every case |
| Python pre-pass | Render the layer alone on a transparent page, `Page.captureScreenshot`, send the PNG back into the page as a texture | a second capture, a round trip through Python and an upload, before any shader | identical, but `c2v.solo` only isolates top-level layers |
| `<foreignObject>` SVG of the subtree | 53 % of pixels off on text edges; an SVG image loads no external resources, so image and video layers would need inlining | | |

The in-page route is about 4 to 13 times cheaper, needs no Python round trip per layer, works for any layer at any
depth (inside groups, precomps, sequences), and works in a preview host as well: `drawElementImage` is available in
Chrome 159 without flags. Hosts without it get the error `drawElementImage is not a function` from the page.

What `drawElementImage` does, measured: it draws the element at the given point ignoring its own `left` / `top`,
`transform` and `filter`, but applying its `opacity`; descendants are painted normally (their transforms, filters,
blend modes); the canvas needs `layoutsubtree` and `content="drawable"`, the drawn child `drawable`. A transform on
the drawn element offset its positioned descendants, so the runtime gives the drawn element no transform. A
`<canvas>` inside the drawn element (shader, spectrum, the 3D scene) is drawn scaled by
layer size / drawn element size when the drawn element is larger than the layer (a 40 px shader under a glow with a
17 px pad came out 23 px), so the drawn element is only as large as the layer plus what CSS filters before a WebGL
effect draw outside it, and is drawn at the rest of the pad. Open: a canvas layer with such a CSS filter (blur,
dropShadow) before a WebGL effect is still scaled.

### WebGL backend

With ANGLE's default D3D11 backend the same shader, input texture and uniforms gave different pixels after the first
few captured frames of a page: 1 level on 1-3 pixels for `spinBlur`, `crtScanlines`, `halftone`, `fractalNoise`, and
up to 207 levels on 3-71 pixels for `undulatingBurnOut`, whose output thresholds. The input texture hash stayed the
same; only screenshots counted (seeks and in-page redraws did not), and extra warm-up draws did not help. The
renderer's determinism check would refuse such renders. ANGLE on D3D11-on-12, OpenGL and Vulkan gave the same pixels
for every capture; `code2video/render/chrome.py` now starts Chrome with `--use-angle=d3d11on12` on Windows (about
3 % slower per frame than D3D11; the OpenGL backend timed out capturing at 1080p). With it every catalogue effect and WebGL transition renders forward and reverse identically.

## Effect entries

```json
{"v": 1, "kind": "effect", "id": "optional", "params": {"name": "glow", "radius": 0.02, "color": "#00e5ff"}}
```

- `name` is a catalogue name (`web/runtime/effects.json`, listed below) or `custom`. The other params are that
  effect's; left out, they take the catalogue default. Every number or colour can be animated (keyframes, any
  `C2V_ANIM_VALUE`, `{"$param": name}`); enums cannot. Unknown params are errors with a suggestion.
- Effects run in chain order, in the layer's own space, before its transform (as in After Effects): a glow on a
  rotating title rotates with it.
- On a layer with WebGL effects, tier-1 effects before the first WebGL effect are CSS filters on the content before
  it is drawn, tier-1 effects after the last one are CSS filters on the result, and tier-1 effects between WebGL
  effects run their WebGL version (same params). On an adjustment layer with WebGL effects every effect runs its
  WebGL version.
- Units: `unit: "h"` params are fractions of the canvas height (the parent canvas inside a precomp), as elsewhere in
  the schema; ported VideoFlow `em` values (1 % of the width) were converted for 16:9. `center_x` / `center_y` and
  other position params are fractions of the layer box, `y` from the top.
- The drawn area is the layer box grown by the effect's `pad` (from its params, e.g. 1.5 x the glow radius), so
  glows and shadows are not cut at the box edge. A group, sequence or precomp box is the canvas.
- A layer with WebGL effects is drawn into a canvas that sits on whole pixels; the layer is drawn into it at its
  sub-pixel offset, but the canvas raster path places glyphs at fractional positions differently from the page: a
  title at a fractional position differs from the same title without effects by up to about 100 levels on glyph
  edges (measured 97 at x + 0.3 px, y + 0.6 px), and matches exactly on whole pixels. Place a title that must match
  its plain version on whole pixels (B09 does: anchor 0, x and y on pixel boundaries).
- Composition time is `u_time`; animated effects (grain, glitch) change per frame and repeat exactly per frame.
- `hold` (frames, 0 = off), on any entry: a WebGL effect reads its clock (`u_time`, `u_frame`) and its own animated
  params at the start of the current `hold`-frame step, counted from the layer start, so the frames inside a step are
  identical and it jumps every `hold` frames (glitch steps that change every 3-4 frames, B09). CSS effects ignore it.

### Custom effects

The Custom Effect node's `glsl` is a GLSL ES 1.00 function with the same contract as the built-in tier-2 effects:

```glsl
vec4 effect(sampler2D tex, vec2 uv, vec2 resolution) { ... }
```

- `tex` is the layer (premultiplied alpha), `uv` 0-1 with v up, `resolution` the drawn size in pixels.
- Uniforms: `u_<param>` for each declared param (number -> float, int, bool, enum -> int index, color -> vec4 0-1 not
  premultiplied, vec2, vec3; `unit: "h"` values arrive in pixels), `u_time` (seconds), `u_frame`, `u_resolution`,
  `u_texture`; a pass after the line `// @pass original` also gets `u_originalTexture`, the effect's input.
- Helpers: `luminance`, `sampleEdge(tex, uv, mode)` (0 clamp, 1 transparent, 2 mirror), `hash21`, `hash22` (the same
  values on every GPU for whole-number arguments: `hash21(floor(uv * resolution))`),
  `valueNoise`, `fbm`, `rotate2d`, `srgbToLinear`, `linearToSrgb`, `premul`, `unpremul`.
- Several passes: separate them with a line `// @pass`. `pad` ({param: k} or {h: k}) grows the drawn area.
- A param `{"type": "image"}` is a picture: `sampler2D u_<name>` (v up, premultiplied) and `vec2 u_<name>Size` (its
  size in pixels), its value a media reference; the Effect node's `image` input sets the param named by `image_param`
  (a depth map for a displacement, a texture).
- Effect stacks: named lists of catalogue effects in `presets.json` `effect_stacks`, appended by the Effect Stack node
  (`docs/layer-details.md`).
- A shader that does not compile stops the render with the compiler's message.

## Masks

```json
{"v": 1, "kind": "mask", "params": {"mode": "shape", "shape": "ellipse", "width": 0.6, "feather": 0.02}}
```

| mode | what | space |
|---|---|---|
| `shape` | `rect`, `roundedRect` (`radius`), `ellipse`, `path` (SVG path data in the 0-1 shape box); `x`, `y`, `width`, `height`, `rotation` place it as fractions of the layer box | layer, in chain order with the effects |
| `image` | `src`: a picture stretched over the layer box; `matte` alpha or luma. The Mask node turns a core MASK into white with alpha = mask; for a picture's brightness put Image To Mask before it | layer, in chain order |
| `layer` | track matte: `source` is a layer whose alpha or luma (`matte`) masks this one | the parent's space, after the layer's transform and all its effects (as in After Effects) |

`feather` (fraction of the canvas height) blurs the mask edge; `invert` keeps the outside. Every number may be
animated: connect it to the Mask node's `values` and name it in `value_params` (`width`). The matte layer is a sibling of
the masked layer on the same clock, as a track matte in After Effects: its `start` counts from the start of the
masked layer's parent, like the masked layer's own `start` (the layer connected to a Callout's lens is kept on the
composition clock the same way), so a matte and a layer that both start at 2.4 s line up; a matte is clipped to the
masked layer's span. Its media is served like any other layer's. A track matte sees the masked
layer alone, so that layer's blend mode does not mix with the layers below.

## Adjustment layers

A layer of kind `adjustment` with effects in its chain. While it is on screen its effects apply to every layer below
it in the same parent (composition, group, precomp, sequence scene); layers above it are untouched; when it is off
the layers below show unchanged. With CSS effects only, the layers below are wrapped in a div with the filters; with
any WebGL effect they are drawn into a canvas each frame and run through the passes. Its transform and opacity do
nothing (animate effect params to fade a grade in). It takes effects and masks only: enter / exit and children are
validation errors. With a Mask in its chain (a shape, a picture, or another layer as track matte, in canvas
coordinates) its effects show only inside the mask and the layers below stay unchanged outside it: a frosted card is
an adjustment layer with a blur, masked by the card's shape, under the card layer.

## Lens and Film

Chain entry `lensFilm`. The layer's content is drawn on half-float surfaces. A 3D Scene in it hands over its picture from before tone mapping (its `exposure` applied), on
pygfx, raycast and Blender alike; everything else is decoded from its display values to light. On that light, in this order:

| Setting | What happens |
|---|---|
| `distortion`, `chromatic_aberration` | the picture is sampled again through the lens: `r (1 + 0.35 d r^2)`, scaled so that the frame stays filled; red and blue at other scales, `chromatic_aberration` layer heights apart in the corners |
| `softness` | a gaussian of that radius |
| `glare`, `glare_size` | that share of all light spread over gaussians at 1/16, 1/8, 1/4 and 1/2 of the reach; light is moved, not added |
| `exposure` | stops |
| `vignette` | `1 / (1 + v r^2)^2`, two stops in the corners at 1 |
| `halation`, `halation_size`, `halation_color` | `L^2 / (1 + L)` of the light spread and added in that colour, so it grows with what is brighter than white |
| `contrast`, `shadows`, `highlights` | a curve over stops from middle grey (0.18): slope `contrast`, plus up to that many stops towards the dark and the bright end |
| `grain`, `grain_size` | noise in stops, a quarter of it per colour; the frame number is its seed |
| `tone_mapping` | `scene`: as the first 3D Scene in the layer says, `none` where there is no 3D Scene; or one way for all |

Then the sRGB curve. With nothing set the picture is the one without the node. A layer with 3D Scenes in it is drawn twice, as the finished picture and as light: the settings are worked
out on the light, and the change they make is put on the finished picture. Where the two differ, at the antialiased edge of a lamp far brighter than white, the change is worked out for
the light on either side of the edge and mixed by the share each side has in the finished picture, so the edge stays as smooth as without the node. A title that has to keep its exact colour goes above the node. Effects before it in the chain work
on both, effects after it on the result. One node after the Group or Sequence that holds all scenes is one description for the film. It needs the native renderer.

## Motion blur

`canvas.motion_blur = {"samples": 8, "shutter": 180, "phase": -90}` (the Motion Blur node writes it; samples 1 turns
motion blur off). Each output frame is the mean of `samples` samples at frame offsets `(phase + (k + 0.5) / samples *
shutter) / 360`, as After Effects' shutter angle and phase: 180 / -90 opens a quarter frame before the frame and closes a
quarter after. Render Composition, Render Frames, Render Layer and the determinism check all go through
`Session.frame`, which averages; the runtime seeks the fractional frames (`c2v.seek(frame, true, subframe)`), keeping
`ctx.frame` and the random seed on the whole frame.

Two modes, as After Effects' per-layer switch:

- No layer switched on: the whole frame blurs. Each sample is a full seek and capture: 8 samples take about 8 times as
  long.
- Per layer: a transform entry with `"motion_blur": true` (Transform node: `motion_blur`) switches it on for that layer.
  Then only the switched-on layers blur, by the motion they make over the open shutter: their own transform and chain
  (keyframes, Motion Path, enter / exit, Camera), the groups and precomps that hold them, and everything inside them.
  Layers that are not switched on stay on the frame time, so a still title is the same pixels as without motion blur.
  The shutter comes from `canvas.motion_blur`; without it 8 samples, 180 degrees, phase -90. A group that holds a
  switched-on layer moves over the shutter too, so its other layers pick up the group's own motion (not their own);
  put sharp layers outside a moving group.

Per layer, the native backend evaluates the frame once per sample and draws only the switched-on top-level layers once
per sample into a float16 accumulator, then composites the average in their place in the stack; every other layer is
drawn once. The Chrome backend seeks each sample with the switched-on layers on the sub-frame and the rest on the frame
(`c2v.seek(frame, true, subframe)`) and averages the captures. A layer that starts or ends inside the shutter shows for
the samples where it is on, as in whole-frame motion blur. A cut stays between two output frames in both modes and on both
backends: a 3D Scene keeps the camera of the frame, a Sequence the scene of the frame, inside time remaps and mattes too. A Lottie file's own layer motion blur is not drawn
(both backends); switching the Lottie layer on blurs its whole picture over the shutter, its animation included.

## Sequence and transitions

Children play one after another; each needs a duration (its own, a video's or a precomp's). A transition at seam i
overlaps scene i and scene i+1 by its `duration`: scene i+1 starts `duration` seconds before scene i ends, so the
sequence lasts the sum of the scenes minus the transitions, and a scene's own time runs on through the overlap. A
missing seam or `cut` has no overlap. Seam objects: `{preset, duration, easing?, params?}`.

- Preset transitions (`cut crossfade dissolve slideLeft slideRight slideUp slideDown zoom`) are
  pairs of enter / exit presets on the two scenes.
- WebGL transitions (`glsl` in `presets.json`) draw both scenes, each on its own with its transforms, every frame of
  the overlap and mix them with the transition shader; `progress` runs 0-1 over the overlap through `easing` (default
  linear). `params` are the transition's uniforms (listed below; colours as CSS strings). A sequence with a WebGL seam
  draws its scenes into a canvas all the time, so a scene's blend mode does not mix with the layers below the sequence.
- Both kinds can be mixed in one sequence.

Transition shaders keep the gl-transitions contract: `vec4 transition(vec2 uv)` with `getFromColor`, `getToColor`,
`progress`, `ratio`, and their own uniforms.

## Catalogue

`web/runtime/effects.json` is the one table for effects: names (the Effect node's list), docs, params with types,
defaults and ranges (validation and the runtime defaults), and how each renders (`css`, `svg`, `file` of the shader
in `web/runtime/fx/effects/`). WebGL transitions sit in `web/runtime/presets.json` `transitions` next to the preset
pairs, with `glsl` (the shader in `web/runtime/fx/transitions/`) and `params`.

### Effects (74)

Ported from VideoFlow (`src/renderer-browser/effects/presets.ts` at d6d01b8, Apache-2.0): 41 of its 42 effects (`blur` is its Gaussian blur), shaders
copied per file, params converted (em to fractions of the height, y from the top); its `motionBlur` is renamed
`directionalBlur` (the Motion Blur node is a different thing) and `invert` is the WebGL version of the CSS `invert`.

From OpenKatana's seven effect packs (`openkatana/fx_*.py`, `web/fx_*.js` at 3f82379, Apache-2.0, 39 effects): their
effects are CPU per-pixel JavaScript, so names, fields, ranges and choices were ported and the shaders written here
from their documented algorithms (22 effects). The others:

| OpenKatana effect | Here |
|---|---|
| `local_gaussian_blur`, `local_directional_blur`, `local_radial_blur` (spin / zoom), `local_rgb_split`, `local_wave_warp`, `local_ripple`, `local_shockwave`, `local_mosaic`, `local_light_rays`, `local_light_sweep`, `local_deep_glow` | `blur` and the VideoFlow equivalents `directionalBlur`, `spinBlur` / `zoomBlur`, `chromaticAberration` / `rgbSplit`, `waveWarp`, `liquidRipple`, `shockwave`, `pixelate`, `lightRays`, `lightSweep`, `glow` / `bloom` |
| `local_echo`, `local_time_displacement`, `local_posterize_time`, `local_frame_blend` | left out: they read the layer at other times, which a seek-only effect cannot (time remapping belongs to the timing family; frame blending is close to Motion Blur) |
| `local_lut` | `lut` (written here, below) |
| `local_lightning` | left out: a branching bolt generator is a CPU path algorithm, better as a Code Layer |
| partly ported | `channelBlur`, `unsharpMask` (no region / edge repeat), `tiltShift` (centre as a y fraction), `cameraLensBlur` (disc kernel and highlights; iris shape, blur map, focal distance left out), `bulge` (no pin), `fractalNoise` (no cycle / tint / sub-rotation), `radioWaves` (waves timed from the composition start), `lensFlare` (one flare type), `curves` (straight segments) |

Written here: the ten tier-1 effects, their WebGL versions, the mask pass and `lut`.

#### blur

| name | tier | from | what | params |
|---|---|---|---|---|
| `blur` | 1, CSS | Code2Video | Gaussian blur as a CSS filter (exact and cheap). | radius |
| `directionalBlur` | 2 | VideoFlow | Directional Motion Blur: sample along an angle, with center bias. | amount, angle, center_bias, edge_mode |
| `zoomBlur` | 2 | VideoFlow | Radial Zoom Blur: samples between current UV and a center. | amount, center_x, center_y, falloff, mode |
| `streakBlur` | 2 | VideoFlow | Linear Blur / Streak: bidirectional with highlight bias. | amount, angle, samples, highlight_bias, falloff, edge_mode |
| `spinBlur` | 2 | VideoFlow | Spin Blur: rotational sample averaging. | amount, center_x, center_y, samples, radius_falloff, direction |
| `frostedGlass` | 2 | VideoFlow | Frosted Glass: separable blur + distortion + tint + highlight. | blur_radius, distortion, frost_amount, tint_amount, highlight_amount, tint_color |
| `channelBlur` | 2 | OpenKatana | Blurs red, green and blue on their own. | red, green, blue, dimensions |
| `unsharpMask` | 2 | OpenKatana | Sharpens: adds amount % of the difference to a blurred copy where it exceeds threshold. | amount, radius, threshold |
| `tiltShift` | 2 | OpenKatana | The miniature look: a sharp band through center, blur growing beyond it. | center, angle, band, feather, radius, saturation |
| `cameraLensBlur` | 2 | OpenKatana | Lens (bokeh) blur: a disc kernel that makes bright points into discs, brightened by highlight gain above the threshold. | radius, highlight_gain, highlight_threshold |

#### color

| name | tier | from | what | params |
|---|---|---|---|---|
| `brightness` | 1, CSS | Code2Video | Multiplies the colours (CSS brightness): 0 black, 1 unchanged, 2 twice as bright. | amount |
| `contrast` | 1, CSS | Code2Video | Contrast round mid grey (CSS contrast): 0 grey, 1 unchanged. | amount |
| `saturate` | 1, CSS | Code2Video | Colour saturation (CSS saturate): 0 grey, 1 unchanged, above 1 more colourful. | amount |
| `hueRotate` | 1, CSS | Code2Video | Turns the hue (CSS hue-rotate). | angle |
| `grayscale` | 1, CSS | Code2Video | Removes colour (CSS grayscale); amount 0-1. | amount |
| `sepia` | 1, CSS | Code2Video | Sepia tone (CSS sepia); amount 0-1. | amount |
| `colorMatrix` | 1, SVG | Code2Video | A 4x5 colour matrix (SVG feColorMatrix): 20 numbers, rows R G B A, columns R G B A and offset. | matrix |
| `invert` | 1, CSS | Code2Video (CSS), VideoFlow (WebGL) | Inverts the colours (CSS invert); amount 0-1. | amount |
| `colorCorrection` | 2 | VideoFlow | Color Correction: exposure / contrast / saturation / temperature / tint / gamma. | exposure, contrast, saturation, temperature, tint, gamma |
| `vignette` | 2 | VideoFlow | Vignette: circle / ellipse / rectangle falloff. | intensity, radius, softness, center_x, center_y, color, shape |
| `duotone` | 2 | VideoFlow | Duotone: luminance mapped to two colors. | shadow_color, highlight_color, contrast, brightness, midtone_bias, mix |
| `liftGammaGain` | 2 | OpenKatana | Colour grade: lift raises the blacks, gain scales the whites, gamma bends the mids, then saturation. | lift, gamma, gain, saturation, mix |
| `curves` | 2 | OpenKatana | Tone curves: master and per channel, 2-8 points [x, y] (0-1) each, joined by straight segments. | master, red, green, blue, mix |
| `lut` | 2 | Code2Video | 3D colour lookup table: a LUT picture (or a .cube file) maps every colour, trilinear between its entries. | image, intensity, space, exposure |

#### LUT

`lut` maps each colour through a 3D lookup table, trilinear between its entries. `image` is the table:

- A picture, laid out by its size: a strip of N slices of N x N side by side (N*N x N: 1024 x 32, 1089 x 33, 256 x
  16), the same slices stacked (N x N*N), or a square grid of k x k slices of k*k x k*k (k^3 x k^3: 512 x 512 holds 64
  slices of 64 x 64, 4096 x 4096 holds 256). In a slice red grows to the right and green downwards; blue is the slice
  index, left to right, then top to bottom. Unreal's 256 x 16 LUTs, ReShade's `lut.png` and the 512 x 512 lookup
  pictures of GPUImage use this layout. A strip with green growing upwards needs flipping vertically first. Any other
  size is read as a grid.
- A `.cube` file (`LUT_3D_SIZE`, rows with red fastest, `DOMAIN_MIN 0 0 0` / `DOMAIN_MAX 1 1 1`): read in Python
  before the render and drawn as a strip. 1D `.cube` files and other domains are errors. Stored values are 8-bit in
  both forms.

The lookup takes display values: the layer's sRGB-encoded colours (unpremultiplied), the input of look LUTs made for
display-referred footage. `space: logc` first decodes them to linear light and encodes them as ARRI LogC (EI 800,
`0.244161 log10(5.555556 x + 0.047996) + 0.386036`), the input of the grading LUTs Unity's URP and HDRP build
(`LutBuilderHdr`). In both spaces the table's entries are the output as display (sRGB-encoded) values, so a URP LUT is
used as exported to an 8-bit picture. `exposure` (stops) scales linear light before the lookup, as the post exposure a
game applies before its grading LUT. `intensity` mixes the result with the input. Without `image` the table is the
identity.

In the Effect node connect the LUT picture to `image` (its `image_param` is `image`), upload or pick a picture or `.cube`
file in `image_src`, or write `{"image": "input:look.cube"}` in `params`. On a layer it grades that layer; on an Adjustment Layer it grades
everything below it, the usual place for a whole-film grade.

#### light

| name | tier | from | what | params |
|---|---|---|---|---|
| `dropShadow` | 1, CSS | Code2Video | A soft shadow of the layer's shape (CSS drop-shadow). | x, y, blur, color |
| `glow` | 2 | VideoFlow | Glow: extract mask (alpha or brightness), blur, composite. | intensity, radius, threshold, color, source, blend_mode |
| `bloom` | 2 | VideoFlow | Bloom: knee-soft threshold extract, blur, composite. | threshold, intensity, radius, knee, blend_mode |
| `lightSweep` | 2 | VideoFlow | Light Sweep: gloss band that travels across. | progress, angle, width, softness, intensity, color, blend_mode |
| `lightRays` | 2 | VideoFlow | Light Rays: directional bright-pixel streaks toward a center. | intensity, length, center_x, center_y, threshold, samples, color |
| `volumetricLight` | 2 | VideoFlow | Volumetric Light: Crytek-style radial accumulation toward a light center. | intensity, decay, density, weight, center_x, center_y, samples |
| `edgeGlow` | 2 | VideoFlow | Edge Glow: Sobel edge mask, blurred and composited. | strength, threshold, radius, sample_distance, color, blend_mode |
| `lightLeak` | 2 | VideoFlow | Light Leak: soft colored gradient blob blended over the layer. | amount, scale, softness, angle, position_x, position_y, color_a, color_b, blend_mode, shape |
| `lensFlare` | 2 | OpenKatana | A lens flare: a bright core with a halo and ghosts along the line through the centre of the box. | position_x, position_y, brightness, tint, streak, ghosts |

#### distort

| name | tier | from | what | params |
|---|---|---|---|---|
| `turbulentDisplace` | 1, SVG | Code2Video | Moves pixels by turbulent noise (SVG feTurbulence + feDisplacementMap). | amount, frequency, octaves, seed, noise |
| `displacement` | 2 | VideoFlow | Displacement: noise / waves / swirl UV displacement. | amount, scale, angle, noise_strength, mode, axis |
| `lensDistortion` | 2 | VideoFlow | Lens Distortion: radial barrel/pincushion based on distance. | distortion, center_x, center_y, zoom, curve, edge_mode |
| `fisheye` | 2 | VideoFlow | Fisheye: strong radial remap; strength above 0 shrinks the middle, below 0 bulges it. | strength, center_x, center_y, radius, zoom, edge_mode |
| `waveWarp` | 2 | VideoFlow | Wave Warp: sine-wave UV offsets with axis filter and edge falloff. | amplitude, frequency, angle, phase, falloff, axis |
| `liquidRipple` | 2 | VideoFlow | Liquid Ripple: radial sine wave from a point with decay. | center_x, center_y, amplitude, frequency, decay, radius, phase |
| `shockwave` | 2 | VideoFlow | Shockwave: narrow distortion band radiating from a center. | progress, center_x, center_y, strength, width, softness, invert |
| `heatHaze` | 2 | VideoFlow | Heat Haze: layered waves + noise, stronger near bottom. | intensity, wave_scale, wave_angle, noise_amount, vertical_falloff |
| `glassRefraction` | 2 | VideoFlow | Glass Refraction: procedural normal-driven UV warp + highlights. | refraction_amount, roughness, highlight_amount, edge_strength, ior |
| `twirl` | 2 | OpenKatana | Rotates the picture round center by angle, easing to none at radius. | angle, radius, center_x, center_y |
| `bulge` | 2 | OpenKatana | Magnifies (height > 0) or pinches (height < 0) an ellipse round center. | height, horizontal_radius, vertical_radius, taper, center_x, center_y |
| `polarCoordinates` | 2 | OpenKatana | Wraps the picture round the centre (rectToPolar) or unrolls a circle into rows (polarToRect); interpolation mixes from the original. | interpolation, conversion |
| `kaleidoscope` | 2 | OpenKatana | Folds the picture round center into segments wedges and rings of size. | segments, rotation, size, mirroring, center_x, center_y |
| `mirror` | 2 | OpenKatana | Reflects the picture across the line through the reflection center at angle: 0 mirrors the left half onto the right. | angle, center_x, center_y |

#### glitch

| name | tier | from | what | params |
|---|---|---|---|---|
| `chromaticAberration` | 2 | VideoFlow | Chromatic Aberration: directional or radial RGB channel offset. | intensity, angle, center_x, center_y, edge_falloff, radial |
| `rgbSplit` | 2 | VideoFlow | RGB Split Glitch: banded directional channel offsets. | amount, band_size, band_offset, randomness, axis, preserve_luminance |
| `prismSplit` | 2 | VideoFlow | Prism Split: angled spectral channel separation. | amount, angle, spectrum_width, center_x, center_y, falloff |
| `sliceGlitch` | 2 | VideoFlow | Slice Glitch: banded slice offsets along axis with optional gaps. | slice_count, offset_amount, gap, randomness, axis, edge_mode |
| `digitalBlocks` | 2 | VideoFlow | Digital Blocks: random per-block offset / hide / color shift. | block_size, block_amount, offset_amount, color_shift, randomness, hide_blocks |
| `datamoshSmear` | 2 | VideoFlow | Datamosh Smear: UV smearing in soft / blocky / streak modes. | amount, block_size, angle, smear_length, randomness, mode |
| `vhsDistortion` | 2 | VideoFlow | VHS Distortion: per-row jitter, tear bands, color bleed, scanlines, noise. | tracking_amount, tear_amount, tear_size, color_bleed, noise_amount, scanline_intensity |

#### reveal

| name | tier | from | what | params |
|---|---|---|---|---|
| `wipeMask` | 2 | VideoFlow | Wipe Mask: linear reveal along an angle. | progress, angle, softness, edge_width, edge_color, invert |
| `noiseDissolve` | 2 | VideoFlow | Noise Dissolve: fbm-thresholded reveal with edge band. | progress, noise_scale, softness, edge_width, edge_color, invert |
| `scanReveal` | 2 | VideoFlow | Scan Reveal: directional scanner with edge glow + distortion. | progress, angle, band_width, softness, edge_glow, edge_distortion, invert |
| `radialReveal` | 2 | VideoFlow | Radial Reveal: circular point reveal. | progress, center_x, center_y, softness, edge_glow, invert |
| `mosaicReveal` | 2 | VideoFlow | Mosaic Reveal: per-cell reveal driven by direction/random. | progress, cell_size, randomness, softness, direction, invert |
| `burnDissolve` | 2 | VideoFlow | Burn Dissolve: noise dissolve with hot edges and ash residue. | progress, noise_scale, edge_width, softness, ash_amount, burn_color, hot_color |

#### stylize

| name | tier | from | what | params |
|---|---|---|---|---|
| `pixelate` | 2 | VideoFlow | Pixelate: snap UV to a coarse grid, with mix back to original. | pixel_size, pixel_aspect, mix, snap_to_integer_pixels |
| `filmGrain` | 2 | VideoFlow | Film Grain: additive / overlay / soft-light noise tied to luminance. | amount, grain_size, luminance_response, blend_mode, monochrome |
| `crtScanlines` | 2 | VideoFlow | CRT Scanlines: scanlines + RGB mask + curvature + brightness rolloff. | scanline_count, scanline_intensity, rgb_mask_amount, curvature, brightness_roll_off, flicker |
| `halftone` | 2 | VideoFlow | Halftone: luminance-driven dot grid at an angle. | dot_size, spacing, angle, threshold, softness, color_mode |
| `motionTile` | 2 | OpenKatana | Repeats the picture as tiles; mirror edges flips every other tile. | tile_center_x, tile_center_y, tile_width, tile_height, output_width, output_height, mirror_edges, phase, horizontal_phase_shift |
| `findEdges` | 2 | OpenKatana | Sobel edges drawn dark on white (invert: bright on black); blend mixes the original back. | invert, blend |
| `emboss` | 2 | OpenKatana | Lights the picture's luma as a height map from direction. | direction, relief, contrast, blend |
| `scatter` | 2 | OpenKatana | Each pixel shows a random pixel up to amount away. | amount, grain, seed, randomize_every_frame |

#### generate

| name | tier | from | what | params |
|---|---|---|---|---|
| `fractalNoise` | 2 | OpenKatana | Fractal noise that fills the layer box: octaves of value noise, basic or turbulent, evolving over time. | fractal_type, noise_type, scale, rotation, complexity, sub_influence, sub_scaling, evolution, speed, offset_x, offset_y, invert, contrast, brightness, overflow, keep_alpha |
| `cellPattern` | 2 | OpenKatana | Cells (Voronoi) that fill the layer box: bubbles, crystals, plates or tubular, evolving over time. | pattern, size, disperse, evolution, speed, seed, invert, contrast, brightness, overflow, keep_alpha |
| `gradientRamp` | 2 | OpenKatana | A linear or radial gradient from start to end that fills the box. | start_x, start_y, end_x, end_y, start_color, end_color, shape, scatter, keep_alpha |
| `fourColorGradient` | 2 | OpenKatana | Four colours at four points mixed by inverse distance. | point1_x, point2_x, point3_x, point4_x, point1_y, point2_y, point3_y, point4_y, color1, color2, color3, color4, blend, jitter, keep_alpha |
| `grid` | 2 | OpenKatana | Grid lines over the layer (or the cells with invert). | anchor_x, anchor_y, width, height, border, feather, invert, color |
| `radioWaves` | 2 | OpenKatana | Rings born at the producer frequency times a second that grow and fade, drawn over the layer. | producer_x, producer_y, frequency, expansion, lifespan, shape, sides, color, start_width, end_width, fade_in, fade_out |

### WebGL transitions (70)

60 from gl-transitions (`transitions/*.glsl` at fb93ad3), copied with their headers, verbatim except
`clockWipe` (its `smoothness` is the soft edge of RadialWipe by Xaychru, MIT); each file's header says
`License: MIT` (checked per file; `InvertedPageCurl` and `StereoViewer` are BSD and not taken). `Fade` is left out
(it is `crossfade`); `DisplacementMap` and `LumaWipe` need an extra texture and are left out. The other ~400 files of
the collection can be added the same way: copy the file, add an entry with its params.

8 from VideoFlow's effect-driven transition presets (`noiseDissolve`, `burnDissolve`, `wipeReveal`, `scanReveal`,
`lightSweepReveal`, `glitchResolve`, `blurResolve`, `rgbSplitSnap`): VideoFlow plays them on one layer entering;
here they are two-scene shaders built from the masks of the matching VideoFlow effect shaders.

2 written here for After Effects transitions the others do not cover: `gridTiles` (tiles of two sizes wipe in from
random sides until one gradient covers the frame, hold for `cover` of the duration, wipe away over the next scene)
and `liquidBlob` (a two-colour wobbling blob fills the frame from `center`, then breaks open from it).

| name | from | what | params |
|---|---|---|---|
| `bounce` | gl-transitions Bounce by Adrian Purser (MIT) | The outgoing image drops out of the frame with a few bounces, revealing the incoming one. | shadow_colour, shadow_height, bounces |
| `bowTieHorizontal` | gl-transitions BowTieHorizontal by huynx (MIT) | Two triangles grow from the left and right edges into a bow tie that reveals the incoming image. | - |
| `butterflyWaveScrawler` | gl-transitions ButterflyWaveScrawler by mandubian (MIT) | Wavy, color-separated ripples scramble the outgoing image into the incoming one. | amplitude, waves, color_separation |
| `circleOpen` | gl-transitions CircleOpen by gre (MIT) | A soft-edged circle opens from the center to reveal the incoming image. | smoothness, opening |
| `colorPhase` | gl-transitions ColorPhase by gre (MIT) | A crossfade in which each color channel changes at a different time. | from_step, to_step |
| `crosshatch` | gl-transitions Crosshatch by pthrasher (MIT) | The incoming image appears through a crosshatch of lines spreading from the center. | center, threshold, fade_edge |
| `crossWarp` | gl-transitions CrossWarp by Eke Péter <peterekepeter@gmail.com> (MIT) | The outgoing image zooms in while the incoming one zooms out into place, sweeping from right to left. | - |
| `crossZoom` | gl-transitions CrossZoom by rectalogic (MIT) | A crossfade through a strong zoom blur. | strength |
| `cube` | gl-transitions Cube by gre (MIT) | The two images are faces of a box that turns a quarter turn in perspective, the outgoing face darkening as it turns away, above a reflective floor. | persp, unzoom, reflection, floating, shading |
| `directional` | gl-transitions Directional by Gaëtan Renaudeau (MIT) | The incoming image pushes the outgoing one out in a given direction. | direction |
| `directionalWarp` | gl-transitions DirectionalWarp by pschroen (MIT) | A diagonal wipe with a warped, smeared edge. | smoothness, direction |
| `doorway` | gl-transitions Doorway by gre (MIT) | The outgoing image opens like double doors swinging toward the viewer, as the incoming one comes forward from the dark room behind, with a floor reflection. | reflection, perspective, depth |
| `dreamy` | gl-transitions Dreamy by mikolalysenko (MIT) | A crossfade with a gentle wavy distortion. | - |
| `dreamyZoom` | gl-transitions DreamyZoom by Zeh Fernando (MIT) | Zooms and rotates into a bright flash, then out to the incoming image. | rotation, scale |
| `fadeColor` | gl-transitions FadeColor by gre (MIT) | A fade through a solid color, black by default. | color, color_phase |
| `fadeGrayscale` | gl-transitions FadeGrayscale by gre (MIT) | A crossfade through grayscale. | intensity |
| `filmBurn` | gl-transitions FilmBurn by Anastasia Dunbar (MIT) | Glowing film-burn light leaks wash over the image and reveal the incoming one. | seed |
| `flyEye` | gl-transitions FlyEye by gre (MIT) | The image breaks into a fly's-eye grid of lenses with color separation. | size, zoom, color_separation |
| `glitchDisplace` | gl-transitions GlitchDisplace by Matt DesLauriers (MIT) | Blocks of the image are displaced in a glitch that flashes into the incoming image. | - |
| `glitchMemories` | gl-transitions GlitchMemories by Gunnar Roth (MIT) | A crossfade with glitchy, color-shifted blocks. | - |
| `gridFlip` | gl-transitions GridFlip by TimDonselaar (MIT) | The image splits into a grid of cards that lift apart and turn over in perspective one after another, each one showing its part of the incoming image on its back. | size, pause, divider_width, bgcolor, randomness |
| `hexagonalize` | gl-transitions Hexagonalize by Fernando Kuteken (MIT) | Both images turn into hexagons, crossfade, then sharpen again. | steps, horizontal_hexagons |
| `kaleidoscope` | gl-transitions Kaleidoscope by nwoeanhinnogaehr (MIT) | A crossfade through a spinning kaleidoscope. | speed, angle, power |
| `leftRight` | gl-transitions LeftRight by zhmy (MIT) | The outgoing image shrinks away to the left while the incoming one slides in from the right. | - |
| `morph` | gl-transitions Morph by paniq (MIT) | A crossfade in which each image is displaced by the other's colors, like a morph. | strength |
| `mosaic` | gl-transitions Mosaic by Xaychru (MIT) | The view pans across a mosaic of rotated tiles from both images and settles on the incoming one. | endx, endy |
| `pinwheel` | gl-transitions Pinwheel by Mr Speaker (MIT) | A spinning pinwheel reveals the incoming image. | speed |
| `pixelize` | gl-transitions Pixelize by gre (MIT) | Both images pixelate, crossfade, then sharpen again. | squares_min, steps |
| `polkaDotsCurtain` | gl-transitions PolkaDotsCurtain by bobylito (MIT) | The incoming image appears through growing polka dots. | dots, center |
| `randomSquares` | gl-transitions RandomSquares by gre (MIT) | The incoming image appears in random squares. | size, smoothness |
| `ripple` | gl-transitions Ripple by gre (MIT) | Ripples spread from the center while crossfading. | amplitude, speed |
| `simpleZoom` | gl-transitions SimpleZoom by 0gust1 (MIT) | Zooms into the outgoing image, then fades to the incoming one. | zoom_quickness |
| `squeeze` | gl-transitions Squeeze by gre (MIT) | The outgoing image is squeezed into a line with color separation, revealing the incoming one. | color_separation |
| `swap` | gl-transitions Swap by gre (MIT) | The two images swap places in 3D, with a floor reflection. | reflection, perspective, depth |
| `swirl` | gl-transitions Swirl by Sergey Kosarevsky (MIT) | The image twists into a round swirl around the center that peaks mid-way, where the outgoing image dissolves into the incoming one, then untwists. | strength, radius, center |
| `tangentMotionBlur` | gl-transitions TangentMotionBlur by chenkai (MIT) | The outgoing image is flung away along a curve with motion blur. | - |
| `topBottom` | gl-transitions TopBottom by zhmy (MIT) | The outgoing image shrinks away upward while the incoming one slides in from the bottom. | - |
| `undulatingBurnOut` | gl-transitions UndulatingBurnOut by pthrasher (MIT) | A circle with a wavy edge burns out from the center to reveal the incoming image. | smoothness, center, color |
| `waterDrop` | gl-transitions WaterDrop by Paweł Płóciennik (MIT) | A drop falls into the image like into still water: round ripples spread out from where it hits, bending the image with glints on their slopes, the incoming image shows up inside the leading ripple, and the water calms down. | amplitude, speed, center, refraction, highlight |
| `wind` | gl-transitions Wind by gre (MIT) | A ragged left-to-right wipe, as if the image was blown away by the wind. | size, reversed |
| `windowBlinds` | gl-transitions WindowBlinds by Fabien Benetou (MIT) | A crossfade through horizontal window blinds. | - |
| `zoomInCircles` | gl-transitions ZoomInCircles by dycm8009 (MIT) | Concentric rings of the outgoing image zoom at different speeds before revealing the incoming one. | - |
| `crazyParametricFun` | gl-transitions CrazyParametricFun by mandubian (MIT) | The outgoing image is pulled along a parametric curve into a psychedelic swirl. | a, b, amplitude, smoothness |
| `overexposure` | gl-transitions Overexposure by Ben Zhang (MIT) | A crossfade through a washed-out, overexposed white. | strength |
| `clockWipe` | gl-transitions ClockWipe by Fernando Kuteken (MIT) | A wipe that sweeps around the center from a starting angle, hard or soft-edged. | starting_angle, smoothness |
| `heartWipe` | gl-transitions HeartWipe by gre (MIT) | A heart grows from the center with a little heartbeat to reveal the incoming image. | center, smoothness, pulse, glow_color, glow |
| `starWipe` | gl-transitions StarWipe by Ben Lucas (MIT) | A growing star reveals the incoming image. | border_thickness, star_rotation, border_color, star_center |
| `spiralWipe` | gl-transitions SpiralWipe by gre (MIT) | A spiral arm winds out from the center and widens to reveal the incoming image. | turns, smoothness, clockwise |
| `circleIris` | gl-transitions CircleIris by Fernando Kuteken (MIT) | The outgoing image closes into a circle over a background color, then the incoming one opens from it. | center, back_color |
| `rectangleIris` | gl-transitions RectangleIris by martiniti (MIT) | The outgoing image shrinks into a small rectangle over a background color, then the incoming one grows from it. | bgcolor |
| `diamondWipe` | gl-transitions DiamondWipe by gre (MIT) | A soft-edged diamond grows from the center to reveal the incoming image. | center, smoothness |
| `bookFlip` | gl-transitions BookFlip by hong (MIT) | The right half of the outgoing image is a book page that turns over from right to left on the spine at the middle of the frame, curling near its free edge, its back bringing the left half of the incoming image. | perspective, shading, curl |
| `shatter` | gl-transitions Shatter by lbl (MIT) | The outgoing image cracks like a pane of glass from an impact point, then its shards break loose from the impact outward, tumbling in 3D and falling away with gravity to reveal the incoming image behind. | center, shards, gravity, seed |
| `burnThrough` | gl-transitions BurnThrough by liubailin2020@gmail.com (MIT) | The outgoing image burns away in noisy, glowing patches. | burn_color |
| `inkBleed` | gl-transitions InkBleed by gre (MIT) | The incoming image spreads over the outgoing one like drops of ink in water, blooming from a few points with curling, wispy edges and a darker rim, until it fills the frame. | drops, tendrils, rim, seed |
| `whipPan` | gl-transitions WhipPan by gre (MIT) | A fast camera pan that streaks both images with motion blur, the incoming one arriving from the opposite side. | direction, blur |
| `zoomInOut` | gl-transitions ZoomInOut by OllyOllyOlly (MIT) | Zooms fast into the outgoing image and out of the incoming one, crossfading at the closest point. | - |
| `perlinDissolve` | gl-transitions PerlinDissolve by Rich Harris (MIT) | The incoming image appears through blobs of Perlin noise. | scale, smoothness, seed |
| `cardSwipe` | gl-transitions CardSwipe by gre (MIT) | The outgoing image is flicked off like the top card of a stack, swinging around a point below it as it flies out, while the incoming card behind it grows to fill the frame. | direction, rotation, depth, back_color |
| `paperFold` | gl-transitions PaperFold by gre (MIT) | The outgoing image is a sheet of paper that folds in half in 3D along a vertical crease, then in half again along a horizontal one, its lit and shaded faces turning to show the back of the paper, and the small folded packet flies off the frame, leaving its shadow on the incoming image underneath. | direction, tilt, shading, paper |
| `noiseDissolve` | VideoFlow 'noiseDissolve' (Apache-2.0) | The next scene appears through noise, with a bright edge. | noise_scale, edge_width, softness, edge_color |
| `burnDissolve` | VideoFlow 'burnDissolve' (Apache-2.0) | The scene burns away with hot embers onto the next one. | noise_scale, edge_width, softness, burn_color, hot_color |
| `wipeReveal` | VideoFlow 'wipeReveal' (Apache-2.0) | A straight wipe at any angle with a soft, optionally glowing edge. | angle, softness, edge_width, edge_color |
| `scanReveal` | VideoFlow 'scanReveal' (Apache-2.0) | A glowing scan line sweeps across and leaves the next scene behind it. | angle, band_width, softness, edge_glow, edge_distortion |
| `lightSweepReveal` | VideoFlow 'lightSweepReveal' (Apache-2.0) | A soft wipe led by a glossy light band. | angle, band_width, sweep_color, intensity |
| `glitchResolve` | VideoFlow 'glitchResolve' (Apache-2.0) | Blocks and RGB bands glitch the cut, strongest in the middle. | intensity, block_size |
| `blurResolve` | VideoFlow 'blurResolve' (Apache-2.0) | The scene blurs out while the next one comes into focus. | amount |
| `rgbSplitSnap` | VideoFlow 'rgbSplitSnap' (Apache-2.0) | A strong RGB split that snaps the next scene into place. | amount, axis |
| `gridTiles` | Code2Video | Square tiles of mixed sizes wipe in from random sides in random order until they cover the frame in one gradient, hold, then wipe away in another random order over the next scene. | columns, split, cover, seed, color_a, color_b |
| `liquidBlob` | Code2Video | A round, wobbling blob of two colours swells from the centre until it fills the frame, then breaks open from the centre onto the next scene. | color_a, color_b, center, wobble, seed |

## Runtime hooks added for this family

`docs/runtime.md` in the repository lists them: chain kinds may restructure a layer in `setup(node, entry, ctx)` (the kind's element
becomes `node.content`, `node.el` the element that carries the transform); `c2v.afterSeek(fn)` runs pixel work after
every seek; `c2v.waitFor(promise)` holds `c2v.ready` for a kind's data file; `c2v.seek(frame, true)` seeks a
fractional frame.
