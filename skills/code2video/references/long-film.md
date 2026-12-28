# Films of sections: several scenes, long films

A film with several scenes that lasts 20 s or more is built as below, from the first write on: people change a word, a number or a
colour of one scene after they have seen the film, and only that section renders again.

## Structure: sections joined by core nodes

Such a film is a graph of **sections**. Each section is its own `C2V_Composition` with its own
`C2V_RenderComposition`; core `ConcatenateVideo` joins the section videos in order (stream copy: the film's frames
are the sections' frames byte for byte) and core `SaveVideo` writes the film. On the canvas each section is a
subgraph; in the workflow it is a part, `_meta.part` on its nodes, and may lie in another (`"Act 1/Vote"`). Topic `workflow`, Films of sections, has such a film whole.

- **Never from rendered videos.** The MP4 of a section or of an earlier film is a result, not a layer: put into a Video Layer of a new
  Composition it is encoded a second time, its texts and colours are gone from the film's form, and each change renders the scene and
  then the whole film. When films made earlier are to become one, take their nodes (op `get`) into one graph, a section each.
- **The form of a section** is a Composition Params of its own, in its part, with the words, numbers and colours of that section. A value
  in one that several sections share belongs to each of them, and a change to it renders them all.
- **Revising one section.** `c2v_film` op `get` with `section`, `edit` its nodes, `c2v_check` and `c2v_frames` with the same
  `section`, then `c2v_render` the film: only the changed section renders and the join runs; the answer says which were rendered. A section is found again by its
  composition, the content of its media and its quality, so this holds after a restart of ComfyUI and on another day, as
  long as its MP4 is still in ComfyUI's output folder: leave the files there.
- **Batch changes every section reads.** A change to one shot re-renders its section only; a change to something
  shared re-renders the sections that draw it: a value of a shared Composition Params, exposure or lights of a shared 3D set, a layer made outside
  the sections. A shared layer that becomes longer, or gets something new at a time a section does not show, leaves that section as it is; it renders
  again when the longer layer holds a layer with a longer duration that is drawn from its end: an Exit, a Text Animator, a camera move or a path over the layer,
  a Counter over the whole layer, Particles, a Code or Shader Layer. In an 81 s 3D film of four sections: one shot changed, 46.5 s; the look changed,
  138-145 s each time. Collect such changes and render once. In a section that does render, the pictures of a Code Layer whose script,
  `params`, size and times are unchanged are read back from the last render; every other layer is drawn again.
- **Checking.** `c2v_check` goes through every section, or one with `section`. A section is held to the brief's caption words spoken and `timing` windows during it, on its own clock.
  The film's duration is not asked of a section, and its missing copy and media only when the brief's `sections`
  lists the film's sections one for one (it then holds each section to its own); compare the rest over the film.
  `range [120, 135]` looks at those seconds of the film, or of the section when `section` is given too.
- **Section lengths** are whole frames, seconds times fps a whole number, so the joined film does not drift; the soundtrack's duration is their sum.
- **Encode quality** is set per section (`quality` of its Render Composition); `c2v_render` with `quality` `high`, the highest, sets it on every
  section. ConcatenateVideo and SaveVideo copy the sections' stream, so a re-encode there
  cannot remove banding that the sections have.

## What several sections share

- **A layer in every section**: make it once outside the sections and link it into every section's Composition.
- **A layer that runs through the whole film** (a clock, a line that grows from the first second to the last) goes into one Group keyed in film seconds. Each section shows
  its stretch of it through a `C2V_TimeRemap` with `offset` = the second the section starts at and `fit_duration` false.
- **The same drawing in other states**: one Composition, a Precomp of it in every section, with other `values`.

### One composition, several visits

A `C2V_Precomp` shows a Composition as a layer, and `values` fills in that Composition's own params for this one place. A drawing of an eye whose parts each take their
colour from a param is made once and lit differently at every visit:

```json
{
  "eye_params": {"class_type": "C2V_CompositionParams", "inputs": {"params": {
    "lens": {"type": "color", "default": "#888888"}, "retina": {"type": "color", "default": "#888888"}}}},
  "lens": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "ellipse", "width": 0.08, "height": 0.36, "fill": "{{lens}}"}},
  "lens_at": {"class_type": "C2V_Transform", "inputs": {"target": ["lens", 0], "x": 0.34}},
  "retina": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "path", "path": "M0 0 C1.33 0.2 1.33 0.8 0 1", "width": 0.1, "height": 0.6, "fill": "",
             "stroke_width": 0.03, "stroke_color": "{{retina}}"}},
  "retina_at": {"class_type": "C2V_Transform", "inputs": {"target": ["retina", 0], "x": 0.64}},
  "eye": {"class_type": "C2V_Composition", "inputs": {"width": 1920, "height": 1080, "fps": 30, "duration": 9, "background": "#ffffff",
          "params": ["eye_params", 0], "layers.layer0": ["lens_at", 0], "layers.layer1": ["retina_at", 0]}},
  "visit_1": {"class_type": "C2V_Precomp", "inputs": {"composition": ["eye", 0], "values": {"lens": "#ff5cf0"}}},
  "visit_2": {"class_type": "C2V_Precomp", "inputs": {"composition": ["eye", 0], "values": {"retina": "#ff5cf0"}}}
}
```

Its canvas is scaled into the place (`fit`) and its background is not drawn; Transform, Enter, effects and Time Remap work on it as on any layer. The same
holds inside one short film: a form that appears several times with other words is one Composition and several Precomps.

## Joins between sections

`ConcatenateVideo` joins with a cut. A dissolve or a camera move that goes on needs frames of both sides, so scenes joined by one share a section.

## Sound

One soundtrack for the whole film: narration and music placed in film seconds, the music ducked under the narration,
mixed by `C2V_MixAudio` with the film's `duration` and linked to `complete_audio` of ConcatenateVideo. Nothing
happens to the sound at the joins. Audio carried inside each section's Composition and joined by ConcatenateVideo is
re-encoded per section and steps slightly at every join (measured: the sample-to-sample change at each join 2.5 times
the largest elsewhere), so give sections no audio of their own.
