# Media: pictures, video, frames round a layer, pointers, maps, particles

`c2v_media` gives the reference for `src`, the size, the length and the frame rate of every file; a sound named alone in `folder` is measured (topic `speech-audio`).

## Pictures and video

- Images: `C2V_ImageLayer` `src` (input folder) or an `IMAGE` link from any ComfyUI node (a generator, Load Image).
  Video: `C2V_VideoLayer` `src` or `VIDEO`; `trim_start` skips its beginning, `loop` repeats it, `audio` true keeps
  its sound (it is mixed into the render), `duration` 0 = the clip's length.
- The box and the picture are two things: `width`, `height` are the box, `fit` says how the picture fills it: contain shows all of it, cover fills the
  box and cuts what is over, fill stretches. `radius` rounds the corners of an image; `C2V_Mask` cuts any region out of either.
- Video Layers are for footage. Scenes made here are joined as sections of one graph, not as their rendered MP4s (`long-film`).
- Something between a person and the wall behind them: the clip, then the layer, then the same clip again with a matte of the person (`mask` from a segmentation
  node, or `mask_video`).
- Parallax from one image: `C2V_DepthSplit` cuts an image into depth layers (needs a depth map), then `C2V_Camera`
  with `parallax` true moves them at different speeds. `plate` takes the picture without the near things, for what comes to light behind them.
- Elements rendered elsewhere with alpha (from After Effects, Blender, a simulation): a ProRes 4444
  `.mov` or VP8 / VP9 `.webm` with alpha in a `C2V_VideoLayer`; its transparent parts show the layers below. A
  numbered RGBA PNG sequence needs no encoding: `src` `plates/frame_%04d.png`, `fps` its frame rate, `alpha`
  premultiplied only when the renderer wrote premultiplied colour.
- Lottie (Bodymovin JSON from After Effects): `C2V_LottieLayer` `src`; `segment_start` and `segment_end` pick frames of it, `speed`, `loop`.

## A frame round a layer

`C2V_DeviceMockup` puts a `screen` (a LAYER, an IMAGE or a VIDEO; a Group for several layers) into a generic frame: `device` phone / tablet / laptop /
browser / monitor / window; `width` (fraction of canvas width), `theme` dark / light,
`title`, `url`, `shadow`, `reflection`. The `screen` layer counts the screen as its canvas.

- The address of a browser is about 1.3 % of the height by default; `url_size` sets another size and the bar grows with it.
- Tilt it with Transform `rotation_y` / `rotation_x` + `perspective`, animated like any property.
- Output 1, `object3d`, is the same generic frame as a 3D slab for a `C2V_3DScene`: a rounded box with the `screen` input,
  layers included, playing on its front under glass. It is built from 3D primitives, so call it a generic frame to the user; a real device
  comes from its own model file (`C2V_3DModel`). `tone_mapping` `none` on the 3D Scene keeps the screen's colours as they are in 2D.

## Pointing at something

- `C2V_CalloutLayer` ties a label to a spot: styles line / bubble / bracket / box / spotlight / lens / ring; `target` (point), `elbow`
  (label position), `text`, `subtext`, `text_reveal`; the text of a bubble comes together with its box, that of line and ring stands on the picture without one; spotlight dims everything but `region`; lens magnifies the layer in `source`;
  ring draws a thin ring round the target (`lens_size` = radius) and a leader. `target_anchor` takes an Anchor in place of `target`, so the label
  follows what it names.
- `C2V_CursorLayer`: `path` = timed waypoints `t: x, y` per line, `clicks` = times, `overshoot`, `trail`, `size`; `style` arrow, hand, ibeam or touch.
- `C2V_Camera` over a Group flies to a detail: keyframed `x_anim`, `y_anim`, `zoom_anim`.

A bank statement in a browser, one line of it explained outside the frame:

```python
page = wf.ImageLayer(src="input:statement.png", fit="cover")
frame = wf.DeviceMockup(device="browser", screen=page, url="bank.example", url_size=0.024, width=0.55, theme="dark")
frame = frame.Transform(x=0.36, y=0.5).Enter(preset="fade", duration=0.4)
note = wf.CalloutLayer(style="line", text="Standing order", subtext="leaves on the same day every month", target="0.41, 0.63",
                       elbow="0.72, 0.4", start=1.5)
```

## Maps

- `C2V_RegionsLayer` draws regions with a colour each: `src` empty = the countries of today (Natural Earth; ids ISO alpha-3, in `countries` and `steps` also alpha-2 or
  English names), or your own GeoJSON / SVG for other borders. `bounds` is the part of the world in the box, `countries` limits which are drawn. `steps` changes colours
  over time; a first step `{"at": 0, "duration": 0, "fill": {...}}` sets the starting ones.
- `C2V_RouteLayer` draws a way through lon / lat `points` over a map picture (`map`, `map_src`) or over a Regions Layer with the same `bounds` and `projection`;
  `draw_start` and `draw_duration` time it, `marker` travels at its head, `stops` are named pins.

## Particles and grounds

- `C2V_ParticlesLayer`: `preset` gives starting values (`c2v_nodes` names `["particles"]`), every input you send wins over it, also one at its usual value: leave out what the preset
  should decide. A connected `emitter_image` or `sprite_image` is used without setting `emitter` or `sprite`. `emitter` says where they are
  born (point, line, box, circle, ring, the opaque pixels of an image, the outline of a shape), `rate` how many a second, `bursts` how many at once and when, `lifetime`,
  `speed`, `direction`, `spread`, `gravity`, `drag` and `turbulence` how they go, `size`, `colors`, `sprite` how they look. `emit_end` stops the birth, `prewarm`
  starts with the air already full.
- `C2V_ShaderLayer` fills a box with GLSL or a built-in `preset` (topic `3d`, Shader Layer); a Code Layer draws a ground in JavaScript.

## Layers to and from other ComfyUI nodes

- `C2V_LayersImport` takes core `LAYERS` (Add Layer, Layers From Bounding Boxes) as a Group of image layers, their places, masks and blend modes kept.
- `C2V_RenderLayer` gives a layer or a composition as `IMAGE` frames and a `MASK`, for any node that works on pictures; `C2V_RenderFrames` single moments of
  a composition; `C2V_3DPasses` depth, normals and masks of a 3D Scene for image models.
- `C2V_CompositionToJSON` writes a composition as text, `C2V_JSONToComposition` reads and checks it: for another program, or to keep it in a file.
