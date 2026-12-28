# Space and colour: placement, measuring, mattes, blend, effects

## Placement

- Transform `x`, `y` are the layer's centre (fractions of W, H); `anchor_x` / `anchor_y` move the pivot: with `anchor_x` 0, `x` is the left edge,
  and scale and rotation turn about that point too.
- A left-aligned column: every layer with `anchor_x` 0 and the same `x`.
- `C2V_Group` `layout` row / column / grid / split2 / split2v / split3 / split4 with `gap`, `area` [x, y, w, h], `align`,
  `justify` lays children out for you; without `layout` the children stay where their Transforms put them, and a Transform on the Group moves them all.
- Tilt in space: Transform `rotation_x`, `rotation_y` with `perspective`, the distance of the eye in canvas widths (small is strong, 0 is flat).
- `radius` is a fraction of H; `width` is of W and `height` of H, so a square on a 16:9 canvas has `height` = `width` x 1.78.

## Measuring another layer: Layer ID and Anchor

`C2V_LayerId` gives a layer a name. `C2V_Anchor` with that `layer_id` measures it in every frame, after its size and place are known, and the value
goes into Animate like any other: a rule as wide as a word whatever the word is, a label that stays on a part of a 3D model, a frame that grows with
its content.

- `measure`: left, right, top, bottom, x, y (the centre), width, height, as canvas fractions; `point` for an input that takes both; `visible` 1 or 0.
  `scale` multiplies it, `offset` is added.
- `anchor` picks a point the layer publishes in place of its box: `head` / `tail` of a drawn line, `char3`, `line0` or `last` of a text, `bar0_2` or
  `point0_2` of a chart (series, item), `<name>/<part>` of a 3D Scene.
- The Layer ID sits anywhere in the chain of the measured layer, which is in the same Composition as the layer that uses the value.

A pen that rides the end of a signature while it is written:

```json
{
  "name": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "path", "path": "M0 0.6 C0.1 -0.2 0.2 0 0.15 0.9 C0.3 0.1 0.35 0.3 0.35 0.7 S0.5 0.1 0.55 0.6 S0.7 0.8 1 0.4",
           "width": 0.4, "height": 0.25, "fill": "", "stroke_width": 0.008, "stroke_color": "#1b3fa8"}},
  "name_id": {"class_type": "C2V_LayerId", "inputs": {"layer": ["name", 0], "id": "name"}},
  "name_in": {"class_type": "C2V_Enter", "inputs": {"layer": ["name_id", 0], "preset": "draw", "duration": 3, "easing": "linear"}},
  "tip_x": {"class_type": "C2V_Anchor", "inputs": {"layer_id": "name", "anchor": "head", "measure": "x"}},
  "tip_y": {"class_type": "C2V_Anchor", "inputs": {"layer_id": "name", "anchor": "head", "measure": "y"}},
  "pen": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "path", "path": "M0 1 L0.1 0.7 L0.8 0 L1 0.2 L0.3 0.9 Z", "width": 0.08, "height": 0.142, "fill": "#777777"}},
  "pen_at": {"class_type": "C2V_Transform", "inputs": {"target": ["pen", 0], "anchor_x": 0, "anchor_y": 1}},
  "pen_x": {"class_type": "C2V_Animate", "inputs": {"target": ["pen_at", 0], "property": "x", "value": ["tip_x", 0]}},
  "pen_y": {"class_type": "C2V_Animate", "inputs": {"target": ["pen_x", 0], "property": "y", "value": ["tip_y", 0]}}
}
```

Both chains, `name_in` and `pen_y`, go into the Composition.

## Masks and track mattes

`C2V_Mask` shows a part of a layer.

| `mode` | The layer shows | Space |
|---|---|---|
| `shape` | inside a rect, roundedRect, ellipse or SVG `path` | the layer's own box, 0..1: the mask moves with the layer |
| `layer` | where the layer linked to `source` is (a track matte), by its alpha or, with `matte` `luma`, its brightness | the parent (the canvas, or the Group): matte and layer move on their own |
| `image` | where a core `MASK` is white | stretched over the layer's box |

- `invert` keeps the outside, `feather` softens the edge. Any number is animated through `values` and `value_params`: a circle whose `width` and
  `height` grow uncovers what lies behind.
- A mask stays still while the content moves when the content is a layer inside a Group and the Mask is on the Group: a word that slides up from behind an
  edge that is not drawn, a strip that runs behind a window. The box of such a Group is the canvas.
- **Track matte.** The matte itself is not drawn, only its form is used: a photograph seen through letters (`source` a Text Layer), a drawing uncovered by a
  brush stroke that draws on, a level rising inside an outline. To see the outline too, draw it as a layer of its own above. The matte is a sibling:
  give it its own Transform and the same `start` as the masked layer. What it draws is what counts: a form with `fill` `""` is a matte of its outline only.
- **One thing in two pieces** that move apart: the same layer twice, each with a Mask of `shape` `path`, one half in each, and its own movement.

A battery that charges: the rectangle grows from its bottom edge and shows only inside the battery.

```json
{
  "cell": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "path", "path": "M0 0.1 H0.3 V0 H0.7 V0.1 H1 V1 H0 Z", "width": 0.12, "height": 0.5,
           "fill": "#ffffff"}},
  "rise": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0.4: 0\n2.9: 1 easeInOutQuad"}},
  "charge": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "rect", "width": 0.12, "height": 0.5, "fill": "#9be600"}},
  "charge_at": {"class_type": "C2V_Transform", "inputs": {"target": ["charge", 0], "y": 0.75, "anchor_y": 1}},
  "charge_up": {"class_type": "C2V_Animate", "inputs": {"target": ["charge_at", 0], "property": "scale_y", "value": ["rise", 0]}},
  "charge_in": {"class_type": "C2V_Mask", "inputs": {"layer": ["charge_up", 0], "mode": "layer", "source": ["cell", 0]}}
}
```

## Blend modes

`blend` of Transform says how a layer mixes with what lies below it; `c2v_nodes` names `["blend_modes"]` lists the 26.

| Modes | Do |
|---|---|
| `multiply`, `darken`, `color-burn`, `linear-burn` | only darken: white disappears; ink on ink, a shadow, a scanned drawing over a colour |
| `screen`, `lighten`, `color-dodge`, `linear-dodge` | only lighten; black disappears: light, fire or smoke filmed on black |
| `overlay`, `soft-light`, `hard-light`, `vivid-light`, `linear-light`, `pin-light`, `hard-mix` | darken the dark and lighten the light: more contrast, a texture that keeps the picture |
| `difference`, `exclusion`, `subtract`, `divide`, `grain-extract`, `grain-merge` | compute with both: a layer over itself in `difference` is black where nothing changed |
| `hue`, `saturation`, `color`, `luminosity` | take one property from the layer and the rest from below: `color` tints a grey picture |

Inside a Group a layer mixes with the Group's own layers; a blend on the Group mixes the whole with what is under it.

## Effects

`C2V_Effect` adds one effect to a layer; several in a chain run in that order. `effect` is the name, `params` a JSON of what differs from the
defaults. `c2v_nodes` names `["effects"]` says what each does, a single name (`["waveWarp"]`) gives its params with defaults, ranges, units and meaning.

| Family | Effects |
|---|---|
| Blur and focus | `blur`, `directionalBlur`, `zoomBlur`, `spinBlur`, `streakBlur`, `channelBlur`, `frostedGlass`, `cameraLensBlur` (bright points become discs), `tiltShift` (a sharp band), `unsharpMask` (sharpens) |
| Colour | `brightness`, `contrast`, `saturate`, `hueRotate`, `grayscale`, `sepia`, `invert`, `colorCorrection` (exposure, temperature, tint...), `liftGammaGain`, `curves`, `lut`, `duotone`, `colorMatrix`, `vignette` |
| Light | `dropShadow`, `glow`, `bloom`, `edgeGlow`, `lightSweep`, `lightRays`, `volumetricLight`, `lightLeak`, `lensFlare` |
| Distort | `displacement`, `turbulentDisplace`, `waveWarp`, `liquidRipple`, `shockwave`, `heatHaze`, `glassRefraction`, `twirl`, `bulge`, `fisheye`, `lensDistortion`, `polarCoordinates`, `kaleidoscope`, `mirror` |
| Signal faults | `chromaticAberration`, `rgbSplit`, `prismSplit`, `sliceGlitch`, `digitalBlocks`, `datamoshSmear`, `vhsDistortion` |
| Reveal, by `progress` 0..1 | `wipeMask`, `radialReveal`, `scanReveal`, `mosaicReveal`, `noiseDissolve`, `burnDissolve` |
| Stylize | `pixelate`, `halftone`, `findEdges`, `emboss`, `scatter`, `motionTile`, `crtScanlines`, `filmGrain` |
| Generate, filling the layer's box | `fractalNoise`, `cellPattern`, `gradientRamp`, `fourColorGradient`, `grid`, `radioWaves` |

- A film made of 3D scenes gets its lens and film look from `C2V_LensAndFilm` (topic `3d`), which works on the light of the scenes.
- An effect moves when its params do: link a value to `values.value0` and name the param in `value_params`.
- `image` takes a picture for an effect that needs one: the table of `lut`, a texture of a Custom Effect.
- `C2V_EffectStack` adds a named set in one node (`gooey`, `lightLeakWarm`, `oldFilm`, `vhs`...; `c2v_nodes` names `["effect_stacks"]`). `gooey`
  on a Group fuses blurred shapes that meet into one form. `C2V_CustomEffect` is an effect you write in GLSL (topic `3d`, Shader Layer).

A picture that comes out of a coarse grid into full detail:

```json
{
  "moon": {"class_type": "C2V_ImageLayer", "inputs": {"src": "input:moon-from-orbit.jpg", "fit": "cover"}},
  "grain": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 0.09\n1.8: 0.001 easeOutQuart"}},
  "moon_clear": {"class_type": "C2V_Effect", "inputs": {"layer": ["moon", 0], "effect": "pixelate", "values.value0": ["grain", 0],
                "value_params": "pixel_size"}}
}
```

## Adjustment Layers

The effects chained to a `C2V_AdjustmentLayer` act on every layer below it in the same Composition or Group, while it is on screen; what lies above stays as it
is. So one effect treats a whole stack, and the order decides what it reaches: a grade over footage and drawings with the text above it untouched,
a tremor through everything for half a second (`start`, `duration`), a scene that blurs when something comes in front of it.

A `C2V_Mask` after the effects limits them to a region: a blur masked by the shape of a panel, under that panel, is frosted glass. Transform and opacity do
nothing on it; animate the effect's params to bring it in.

```json
{
  "soft": {"class_type": "C2V_AdjustmentLayer", "inputs": {"start": 2}},
  "amount": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 0\n0.7: 0.02"}},
  "soft_blur": {"class_type": "C2V_Effect", "inputs": {"layer": ["soft", 0], "effect": "blur", "values.value0": ["amount", 0], "value_params": "radius"}}
}
```

An effect that darkens or tints the edges of the frame does the same to text under it: put its Adjustment Layer below the text.

## Colour

- Fills accept a colour or a gradient JSON (linear `angle` as in CSS: 180 top to bottom, 90 left to right; radial `cx` / `cy`, conic; `stops` [[pos, colour]]).
  Colours accept `#rrggbbaa` and `rgba()`; a stop with alpha 00 fades to nothing.
- Which colours is the film's decision: from the request, the supplied pictures, the subject. Colours used in more than one place are Composition
  Params, so they change together.
- **Contrast.** `c2v_check` measures text against what is drawn behind it in the rendered frame and names ratios below 4.5:1, and below 3:1 for large text (the
  limits of WCAG 2). Over a picture that moves the ratio changes from second to second.
- A ground is a layer like any other: `C2V_BackgroundLayer` (a colour or gradient; animate `params.fill`, or a stop, `params.fill.stops.1.1`), a picture,
  a clip, a `C2V_ShaderLayer`, `C2V_ParticlesLayer`, or a shape with a generating effect.
- Fine gradients show steps in 8-bit video: `c2v_render` quality `high`, the one above `final`, dithers them.
