# Extending Code2Video

Read `schema.md` (the data) and `runtime.md` (the browser side) first. This file says where things go.

## Nodes

`docs/agent/catalogue.md` lists every node with its inputs, defaults, options and outputs, and every kind and param;
`catalogue.json` next to it has the tooltips as well. `python -m code2video.catalogue` writes both from the node
definitions and the registry; run it after a node or kind changes.

Text Layer and Shape Layer also take the trim / dash / outline-text params and the caret / variable font / text on a
path / auto-fit params (`docs/shapes-text.md`). Text, Captions, Counter and Chart take `font` (bundled fonts, then `system: sans-serif`, `serif` and `monospace`) and an advanced `font_css` (any
CSS font-family list, also of installed fonts, wins over `font`).

## Layout

```
__init__.py                      ComfyUI entry: comfy_entrypoint(), the preview and agent routes
code2video/
  kinds/                         kind declarations; every module is imported (pkgutil), one register() per kind
    core_layers.py core_chain.py core_anim.py core_audio.py core_3d.py
    core_3d_checks.py core_3d_prepare.py   checks of scene3d objects; their media and drawn layers before a render
    motion.py                      math, textAnimator, timeRemap, motionPath, camera; hash01 / ranks
    captions_charts.py             captions, chart, counter
    lottie_shader_code.py          lottie, shader, code
    effects.py                     adjustment layer; effect, mask and GL transition param checks
    shapes_text.py                 repeater, echo, ref; checks for trim, text, layout, refs; text outlines (fontTools)
  schema/
    registry.py                  Param, Kind, REGISTRY, register()
    constants.py                 type names, version, blend modes, easing names, enums
    presets.py                   reads web/runtime/presets.json
    validate.py                  validate() -> Report; per-kind checks in _V.layer / chain_entry / animate, or
                                   register_check(family, kind, fn) from a kinds module
    value_checks.py              checks of a param value: type, range, keys, gradient
    report.py                    Issue, Report, ValidationError
    easing.py                    the easing table: names, steps() / spring() / bezier() forms, checks
    timing.py                    start / duration / intrinsic length rules (mirrored in core/tree.js)
    values.py                    param references, Python-side substitution
    keyframes.py                 compact keyframe text <-> keys
    build.py                     helpers that build entries; append() for modifier nodes
    export.py                    writes web/runtime/schema.json
  media.py                       media references, media store, video probing and frame extraction
  modelcache.py                  size limit of the converted 3D models, least recently used first
  animeval.py                    every anim kind sampled in Python (the runtime's functions), for audio automation
  audiofeatures.py               envelopes, bands, waveform peaks, beat tracking
  speech.py                      word lookup, sentence / phrase starts, Whisper transcription
  render/
    prepare.py                   composition -> page inputs; register_preparer() for python-engine kinds
    renderer.py                  render_video / render_frames / render_range / check_determinism, Session
    audio.py                     audio mix: placement by layer clocks, automation, ducking, limiter, decoding
    follow.py                    gain and pan that follow a layer, measured at every frame before the mix
    room.py limiter.py           reverb, low and high cut; the peak limiter
    master.py cues.py            ProRes and PNG masters; captions as a .vtt file
    page.py chrome.py cdp.py capture.py encode.py
  nodes/                         every module with NODES = [...] is registered (pkgutil)
    common.py                    custom io types, param_input(), media helpers
    composition.py layers.py animation.py render.py
web/runtime/
  runtime.js index.html runtime.css schema.json presets.json
  core/*.js                      easing, colours, values, compositing, layer tree, seek
  kinds/*.js                     kind implementations (kinds/code-frame.html: the code layer's sandbox page)
  fonts/                         bundled fonts, fonts.json, fonts.js
  shaders/*.frag                 shader layer presets (the file names are the preset options)
  vendor/<name>/                 third-party browser libraries with their licences (THIRD_PARTY.md)
examples/api/*.json              API-format workflows, run by tests/test_api_workflows.py
```

Parallel work stays conflict-free when each family adds its own files: `code2video/kinds/<family>.py`,
`web/runtime/kinds/<family>.js`, `code2video/nodes/<family>.py`, `tests/test_<family>.py`. The shared files that
change are `web/runtime/schema.json` (generated: on a merge conflict, take either side and run the export again)
and, for presets, `web/runtime/presets.json`.

## Add a layer kind

1. Declare it in a module under `code2video/kinds/`:

   ```python
   from ..schema.registry import Param as P, register

   register("layer", "counter", [
       P("from", "number", 0.0, "Start value."),
       P("to", "number", 100.0, "End value."),
       P("format", "string", "{value}", "Python-style format; {value} is replaced."),
       P("size", "number", 0.1, "Font size, fraction of the canvas height.", min=0, unit="font"),
   ], "A number that counts from one value to another.", script="kinds/counter.js")
   ```

   Param types are listed in `registry.PARAM_TYPES`. Use `min` / `max` / `options`, a `doc` line (it becomes the
   widget tooltip), `unit` for a number (`code2video/schema/units.py`: the step of its field, its range and the unit in its name on the node) and `animatable=False` for things that cannot change per frame. `children=True` for kinds that
   hold layers.
2. Implement it in `web/runtime/kinds/counter.js` with `c2v.registerLayer('counter', {...})` (see `runtime.md`).
   Defaults come from the registry; `update` gets resolved params. Size the element yourself; position, rotation,
   opacity and so on are done by the core. Keep no state between frames other than caches keyed by the input.
3. Run `python -m code2video.schema.export` (adds the script to `schema.json`).
4. Write the node (below) and tests.
5. If the kind needs Python before rendering (analysis, generated files), call
   `code2video.render.prepare.register_preparer("layer", "counter", fn)` in your kinds module: `fn(layer, ctx)`
   gets the layer in the resolved copy and may change it (`ctx.resolver`, `ctx.fps`, `ctx.span`,
   `ctx.warnings`). Params of type `media` need no code: `prepare()` resolves and serves them and passes their
   URLs in `options.media`.
6. Kind-specific validation beyond types: `register_check("layer", "counter", fn)` in your kinds module
   (`fn(v, obj, path, layer)`, report with `v.err` / `v.warn`; see `kinds/captions_charts.py`), or `_V.layer` in
   `validate.py` (keep it short).

## Add a chain entry kind (effects, masks, ...)

1. `register("chain", "effect", [...], doc, script="kinds/effects.js")`. For effect families with their own
   catalogue, one chain kind with a `name` param plus `extra={"open_params": True}` lets validation accept the
   effect's own params; then validate them against your catalogue with `register_check("chain", kind, fn)`.
2. `c2v.registerChain('effect', {apply(st, p, ctx, entry) {...}})`. Write to `st.filters` (CSS filters),
   `st.mod`, `st.tr`, `st.params`, or the element via `ctx.node.el`. Use `pre` for entries that modify other
   entries. `sparse: true` if missing params must not be filled with defaults.
3. Export the schema, add a node, add tests.

`effect` and `mask` are declared in `core_chain.py`, implemented in `web/runtime/kinds/effects.js`. A new effect is
an entry in `web/runtime/effects.json` (params, and `css` or a shader `file` in `web/runtime/fx/effects/`); a new
WebGL transition an entry in `presets.json` `transitions` with `glsl` and `params`; `docs/effects.md` has the
conventions. Kind-specific validation that lives in a family module: `register_check(family, kind, fn)` from
`code2video.schema.validate`.

## Add an anim kind

Declare it in a family module (`core_anim.py` has keyframes, oscillator, spring, math, audio), implement
`c2v.registerAnim(name, {sample(p, t, scope) {...}})` with `script=...`, export, and add a node that outputs
`C2V_ANIM_VALUE`. A Python-computed source (the audio envelope) keeps `engine="python"`, writes per-frame `values`
in a preparer (`register_preparer("anim", name, fn)`, called once per object with `ctx.span` = the layer's
absolute `[start, end)`), and has a runtime `sample` that only looks the values up.

## Add a preset or a transition

Edit `web/runtime/presets.json`: under `enter_exit`, a `hidden` state (or separate `enter` / `exit` states) over the
channels listed in its `doc`; optional `easing` (a name or `{enter, exit}`), per-channel `{value, easing, span}`,
and `layers` to restrict it to layer kinds. Under `transitions`, `in` and `out` name enter / exit presets. Then
`python -m code2video.schema.export` (preset names are node options) and run `tests/test_runtime.py`: the
parametrized preset test picks the new preset up and checks that it changes the start and end and leaves the
middle untouched.

## Add a node

ComfyUI V3 schema API (`comfy_api.latest.io`), category `Code2Video/<Family>`, `node_id` `C2V_<Name>`.

```python
from comfy_api.latest import io
from .common import CAT, Layer, layer_out, param_input, timing_inputs

class CounterLayer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="C2V_CounterLayer", display_name="Counter Layer", category=f"{CAT}/Layers",
                         description="...",
                         inputs=[param_input("layer", "counter", "to"),
                                 param_input("layer", "counter", "from", optional=True), *timing_inputs()],
                         outputs=[Layer.Output("layer")])

    @classmethod
    def execute(cls, to, start=0.0, duration=0.0, **kw):
        return io.NodeOutput(layer_out("counter", {"to": to, **kw}, start, duration))

NODES = [CounterLayer]
```

Rules:

- Everything that affects the result is an input value. No `properties`, `extra_pnginfo`, hidden server state, or
  front-end work at queue time.
- Take widget defaults, ranges, options and tooltips from the registry with `param_input`. Mark secondary inputs
  `optional=True`: an API prompt can then leave them out, and `layer_out`, `chain_out` and `anim_out` of `common.py`
  write the registry default, so the description is the one the editor makes, which sends every widget. A kind where
  a missing param has a meaning of its own (`transform`: as an earlier entry set it; `particles`: as the preset sets
  it) leaves out the params at their default. Give `execute` matching keyword defaults
  (`tests/test_node_defaults.py`).
- A saved workflow without `widgets_values_named` gets its widget values back by position, in the order required
  inputs then optional inputs. Add a new widget input to an existing node as an optional input after its last
  input, never between existing ones, and record it with `python -m tests.test_widget_order` (it refuses a change
  that moves an existing widget; `tests/test_widget_order.py` checks `tests/widget_order.json`). The stored
  graph-format examples of a node with new widgets then have too few widget values: write them again from their
  API prompts with `python -m code2video.agent.api_to_workflow examples/api/<example>.json --out <folder> --object-info
  http://127.0.0.1:<port>` (a running ComfyUI with your copy of the pack), then run `tests/test_api_to_workflow.py`
  and `tests/test_example_media.py`.
- A new example is an API prompt in `examples/api/` with its title in `tests/example_names.json`, and its title with one line on
  the mechanism it shows (`shows`) in `code2video/data/examples.json`, which `c2v_nodes` lists; an example with an empty `shows` is
  not listed. The template browser
  shows `example_workflows/<title>.json` (the graph workflow the command above writes) with its cover `<title>.jpg`, a frame with the
  short side at 180 to 360 pixels.
  Its Composition Params form holds its words, colours and main numbers, each with a `label` and a Chinese one in `labels`, a `doc` with its Chinese in `docs`; a value that
  a node needs before the film is laid out (chart data, a counter's end, a spoken word) goes through Form Value. Pictures, clips and sounds
  come from core Load nodes, and layers, groups and Load nodes say what they are in `_meta.title` (`tests/test_example_forms.py`).
- Every node, input, output, tooltip and category has its Chinese in `locales/zh/nodeDefs.json` and `main.json`. After a new or
  changed English text write the Chinese one, then run `python -m tests.zh_strings`, which records the English it was written for;
  `tests/test_locale_zh.py` names the entries that are missing or older than their English.
- Modifier nodes return `chain_out(target, kind, params)`; never change the input object.
- Inputs that accept LAYER or OBJECT3D use `io.MatchType` (see `animation.py`); LAYER or COMPOSITION, `io.MultiType`.
- Core IMAGE / VIDEO inputs become media references with `image_ref` / `video_ref` from `common.py`; a file
  name input goes through `norm_src`, and `fingerprint_inputs` returns the file's mtime so a changed file
  re-runs the node.
- Growing inputs: `io.Autogrow.Input(..., template=io.Autogrow.TemplatePrefix(Layer.Input("layer"),
  prefix="layer", min=1, max=100))`; read them in order with `ordered()`. In an API prompt they are keyed
  `layers.layer0`, `layers.layer1`, ...
- Nodes that only produce data (JSON, reports) and are run on their own are output nodes and return `ui=`.

## Checklist for a new kind

- [ ] `code2video/kinds/<family>.py`: `register(...)` with params, defaults, docs
- [ ] `web/runtime/kinds/<family>.js`: `c2v.register...`
- [ ] `python -m code2video.schema.export`
- [ ] `code2video/nodes/<family>.py` with `NODES = [...]`
- [ ] validation for kind-specific rules, if any
- [ ] `tests/test_<family>.py`: render frames and check pixels; validation errors for bad input
- [ ] an API workflow in `examples/api/` if it is a main feature, with checks in `tests/test_api_workflows.py`
- [ ] `docs/schema.md` table rows
- [ ] the native backend: `code2video/render/native/kinds/<family>.py`, a scene and
  golden frames (`docs/native.md`)

## Tests

Python: ComfyUI's own environment (its dependencies, PyAV, Pillow, numpy, psutil, aiohttp). Chrome must be installed. Run one suite at a time; they start
headless Chrome.

```
python -m pytest tests/test_schema.py          # registry, validation, keyframe text, timing (no browser)
python -m pytest tests/test_runtime.py         # runtime features through headless Chrome
python -m pytest tests/test_render.py          # renderer: encoding, audio, isolation, determinism, cleanup
python -m pytest tests/test_api_workflows.py   # examples/api/*.json through ComfyUI /prompt
python -m pytest tests/test_audio.py           # mixer, analysis, beats, A/V sync of renders
python -m pytest tests/test_spectrum.py        # spectrum layer, audio values driving a property
python -m pytest tests/test_audio_api.py       # the audio examples through /prompt, sound decoded from the MP4
python -m code2video.schema.export --check     # schema.json up to date
```

`test_api_workflows.py` starts its own ComfyUI from the ComfyUI checkout two folders up (`C2V_COMFY_DIR` to change)
on a free port in 8189-8288 with `--cpu --disable-all-custom-nodes --whitelist-custom-nodes ComfyUI-Code2Video` and
separate user / input / output / temp folders, uploads generated test media, submits each example, checks the
MP4 with PyAV (frame count, size, codec, no black frames, frames change, example-specific pixels, the video layer's
frame numbers), checks that a second identical submission is fully cached, and stops the server. Add
`--comfy-url http://host:port` to use a running instance instead. No browser page is opened by any test.
