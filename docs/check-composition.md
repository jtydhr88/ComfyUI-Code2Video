# Check Composition

`C2V_CheckComposition` (`code2video/nodes/render.py`) outputs a text report and an `ok` boolean. It never renders. The
report names the node of each finding by its title and the input by its name; `findings` in the node's UI output keeps the layer paths.

## What it checks

- Structure: everything `code2video.schema.validate` reports (see `schema.md`, section Validation), media existence
  included. `param_values` are checked against the declared params: names, types, `min`, `max`, `options`.
- Look checks that need no pixels (`look_findings`), each with a fix, on the composition with `param_values` filled in:
  - nothing on screen in the first frame (info);
  - text smaller than 0.84 % of the canvas's shorter side, the smallest text measured on 59 human pieces (`code2video/legible.py`);
  - a layer shorter than its enter + exit animations;
  - a layer that is still empty (info, `code2video/unseen.py`): an Image or Video Layer without a picture or clip, a text without words, shape
    path without a path, a shape without fill and outline, particles without births. Render Composition prints the same lines and gives them in
    its UI output `told`;
  - a style that does not show because its amount is 0: `stroke_style`, `stroke_color` or `dash` with `stroke_width` 0, `shadow_color` without
    blur and offset, `peak_color` without `peak_hold`, `trail_color` without `trail`;
  - a layer whose box is outside the canvas, or more than 10 times as wide and 10 times as high as it, on every frame it is on
    (`code2video/placed.py`: the native renderer lays the frames out without drawing them);
  - no audio (info).

- Blender (`code2video/render/blender/needed.py`): a 3D Scene with `engine` blender, or a `.blend`, Alembic, USD or OpenVDB model on any engine, is an error when no
  Blender 4.5 or newer is found. `c2v_check` reads the engine from `engine_3d` of the film's Render Composition when that names one. With a Blender, a warning names what in
  such a file stands still (a simulation without a bake, a script, a driver written in Python) and, for the fast engines, what only Blender draws (volumes, keyframes inside
  shader nodes).

## Checks that look at the picture

Text cut off by the edge of the canvas, text over text, text made too small by an animated scale, low contrast and short holds show in rendered frames: look at Render Frames'
contact sheet, or run `python -m code2video.agent check`, which draws the frames and measures these.
