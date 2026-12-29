# Front-end editors

Editors for Code2Video workflows on the ComfyUI canvas: a preview player, a timeline, and keyframe, easing, gradient,
path and GLSL widgets. They only edit plain node inputs (numbers, strings, JSON strings); the backend draws
every preview frame (`docs/preview-api.md`), and a workflow runs from its API prompt with or without them.

The build is `web/js/main.js`, the ComfyUI extension (`WEB_DIRECTORY = "./web/js"`). Source layout: `src/core/` is
pure TypeScript without the DOM (keyframe text, easing table, gradient fills, timeline maths, write-back, the preview
client); `src/vue/` are the Vue widgets; `src/comfy/` is the thin ComfyUI layer. Build with `npm install` and
`npm run build`; test with `npm test` (vitest, includes a round trip of the keyframe text against
`code2video/schema/keyframes.py`).

## Settings

Each large editor has a boolean setting, off by default, in ComfyUI's Settings under Code2Video > Editors:
`Code2Video.Editors.Composition`, `.Keyframes`, `.Easing`, `.Fill`, `.Path`, `.Code` (`src/comfy/settings.ts`, texts in
`locales/<lang>/settings.json`). The widget constructor reads the setting when a node is created: off, it hands the
input to the core `STRING` or `COMBO` widget (`native` in `VUE_WIDGETS`; a fill input keeps its colour picker) and the Composition panel adds no widget; on,
it mounts the editor. A change applies to nodes added and workflows opened after it; a page reload updates the open
workflow. Values, `widgets_values` and the API prompt are the same in both states. The forms, lists, number fields, name
lists, colour pickers and file pickers below are always there.

`Code2Video.ModelScripts` (Code2Video > 3D applications, on by default) lets agents run scripts in Blender through `c2v_model`; the server reads it from
`comfy.settings.json`. `Code2Video.ModelCache` (same group, a number of GB, 10 by default) is the size `code2video/modelcache.py` holds converted models to.

## In ComfyUI

Vue nodes mode (Node 2.0). With its setting on, each editor reads and writes the node's own widgets, so undo / redo, saving and the API
prompt are ComfyUI's.

| node | editor |
|---|---|
| Composition | preview player and timeline in the `editor` input, a panel that is neither saved in the workflow nor sent in the prompt, so changing it never makes the node run again. The panel fills the node: resize the node to make it larger. A draggable bar splits the player and the timeline. The graph is described through `/api/code2video/describe` when an input changes (60 ms debounce); dragging a bar writes the inputs named by the write-back mapping into the layer nodes' widgets, as one undo step. The audio mix and each audio track show their waveform. A text layer's bar shows the words on screen, params filled in. The player opens at the film's cover moment. |
| Composition Params (`params`) | the form, the input's own widget (`C2V_PARAMS_FORM`), with Form and JSON tabs. Form: one field per declared param, named by its `label`, or its `labels` entry in ComfyUI's language (the tooltip is its `doc`, or its `docs` entry in that language): text, colour picker, scrub number (with `min`, `max` and `step`), switch, list (`options`), JSON text. An edit writes the param's `default`, as one undo step, and the preview follows while typing. JSON: the declarations as text, where params are added, renamed and removed. |
| every file input: `src` of Image, Video, Lottie and Regions Layer, Audio Track and 3D Model, `map_src` (Route Layer), `environment_src` (3D Lights), `texture_src` (3D Primitive), `image_src` (Effect), `files` (Code Layer), `font` of the layers with text | the file widget, the input's own widget (`C2V_FILE`, declared with `file_widget(kind)` in `code2video/input_files.py`, which holds the extensions of each kind). The value as text, typed freely (a `font` is picked from its options), a searchable list of the matching files in the input folder (for a font also the bundled fonts and those installed on the machine that renders, stored as `system: <name>`; Shape Layer and 3D Primitive store the name itself) (`GET /code2video/files?kind=...`, newest first, pictures with a thumbnail) and an upload button that sends the picked file through ComfyUI's `/upload/image` and selects it. Models go to `3d`, fonts to `fonts`; several files picked for one model go to a folder of their own; `files` takes several, comma separated. The input stays a STRING (`font` a COMBO), so every media reference keeps its meaning and the prompt is the same. Promoted to a subgraph's node, an input shows its widget there too (`src/comfy/promotedWidgets.ts`). |
| Effect (`params`), Shader Layer (`uniforms`), Sequence and Batch To Layers (`transition_params`), Text Animator (`properties`), Precomp (`values`), Render / Check nodes (`param_values`), Code Layer (`params`) | the form widget (`C2V_FORM`): one labelled control per parameter of the chosen effect, preset, transition or composition, with its range, default and unit, and a button that goes back to the default. The parameters come from `GET /code2video/forms` (`code2video/forms.py`, read from `effects.json`, `presets.json`, the shader files and the registry), a Custom Effect's from its own declaration, a written shader's from its `uniform` lines. The text holds only what was set. JSON tab: the text itself. |
| every list input: Cursor (`path`, `clicks`), Particles (`bursts`, `colors`), Route (`points`, `stops`), Regions and Chart (`steps`), 3D Model (`parts_json`, `markers_json`), 3D Lights (`lights_json`), 3D Camera (`keys_json`, `times`), 3D Instances (`list_json`, `colors`), Repeater and Tile Split (`vary`), Sequence (`transitions`), dashes, tapers, times, font axes and features | the list widget (`C2V_ROWS`): one line or card per entry, add, remove, move up and down, a Text / JSON tab. `src/core/rows.ts` reads and writes each format (`seconds: x, y` lines, comma lists, JSON arrays and objects) and keeps the one the text is in. |
| Chart (`data`) | the table widget (`C2V_TABLE`): headings, names and values as cells, add, remove and move rows and columns, Enter goes down and adds a row at the end. Cells copied from a spreadsheet, or lines with commas, paste into any cell; pasted into the top left cell they replace the table. `src/core/chartTable.ts` reads every form `code2video/chartdata.py` reads (comma, semicolon or tab text, `{labels, series}`, `{label: value}`, lists of records, lists or numbers, and period, name, value lists) and writes back the one the text is in; a table that form cannot hold becomes `{labels, series}`. Text / JSON tab: the text itself. |
| every point and vector: Callout (`target`, `elbow`, `region`), Particles (`gravity`), 3D emitter and instances, map `bounds`, Group (`area`), texture region and tiling | number fields (`C2V_VECTOR`). With the Composition editor on, a canvas point also has a crosshair button: click the point in the Composition's preview (Esc cancels); so do the lines of the Cursor's and the Motion Path's lists. |
| every input that names something: Animate (`property`), `value_params`, Anchor (`layer_id`, `anchor`), Particles (`emitter_layer`), Form Value (`name`), 3D Model (`animation`), 3D Passes (`layer`), Effect (`image_param`), Regions (`id_key`, `countries`), Math Layer (`part`), Word Timings (`word`), and every easing that is a text (Callout, Chart, Counter, Cursor, Route, `easing_custom` of the Text Animator) while the Easing editor is off | the name list (`C2V_PICK`): what exists in this graph or in the chosen file (`GET /code2video/names`), searchable; a typed value is kept as it is. `value_params` has one list per connected value. |
| Keyframes (`keys`) | the keyframe widget, the input's own widget (`C2V_KEYFRAMES`), with Table and Graph tabs; the `easing` widget is the default easing. Table: time, value (number, x y z w, colour or text) and easing per key as scrub fields, colour picker and easing editor (Use default removes a key's own easing); with `time_unit` beats the times read as beats; swap with the key above / below, delete, Add key after the selected one. Graph: one chip per channel (click edits it, Shift+click shows / hides), click / Shift+click / box select, drag keys (Shift locks the axis), drag the handles of the segments next to the selected keys (every easing has them: bezier handles are solid, other easings show dashed handles at their nearest bezier and become a bezier once dragged), double-click adds a key, right-click sets the easing of the selected segments or deletes keys, Delete removes, F frames all, Ctrl+A selects all, Alt-drag or the middle button pans, the wheel zooms (Shift: values only, Ctrl: time only). Comment lines and `# comments` after a key stay where they are when the editor rewrites the text. |
| every easing combo: Enter, Exit, Keyframes, Text Animator, Stagger, Motion Path, Camera (`preset_easing`), Sequence, 3D Camera Path | the easing widget, the combo's own widget (`C2V_EASING`, declared with `easing_widget()` in `code2video/nodes/common.py`; the combo keeps its name and options). One row: ‹ › step through the options, the curve and the name open the easing editor: an animated curve preview, the presets of the combo (In / Out / In-Out grid), and where the node has `easing_custom` (named by the spec key `easingCustom`) Bezier with draggable handles (Shift snaps) or typed numbers, Steps (n, jump at start / end) and Spring (stiffness, damping, mass). A text input that holds an easing (Callout, Chart, Counter, Cursor, Route) has the same widget; it takes a name, `bezier(x1, y1, x2, y2)`, `steps(n[, start|end])` or `spring(stiffness, damping[, mass])`. Names go into the combo and clear `easing_custom`; bezier, steps and spring go into `easing_custom`. |
| every colour and fill input | the fill widget, the input's own widget (`C2V_FILL`; `solid` for an input that takes one colour): a swatch plus the colour as text (a gradient shows its type and stop count). The swatch opens a colour picker; with the setting on, an input that takes a gradient opens the gradient editor: Solid / Linear / Radial / Conic; a colour picker (saturation and brightness, hue, opacity, hex) for the colour or the selected stop; the gradient bar (double-click adds a stop, drag moves one, drag it down off the bar or press Delete to remove it, ← → nudge a focused stop); stop position, angle, cx, cy as scrub fields (drag sideways, Shift ×10, Alt ×0.1, click to type); Reverse. Each finished edit is one undo step. |
| Motion Path (`path`, with `points` / `smooth` / `closed`), Text and Shape Layer (`path`), Mask (`path`) | the path editor, the input's own widget: click adds a point, drag moves, a click on the line inserts, Delete removes, double-click toggles corner / smooth; Points mode (through the points, writes `points`) and Bezier mode (anchors with handles, writes `path`); the composition's frame behind it with a time slider and, on Motion Path, a marker where the layer is; Paste SVG converts pixel path data (view_box or typed artboard) to fractions. Shape and Mask edit the 0-1 box of the shape. |
| Shader Layer (`code`), Custom Effect (`glsl`) | the code widget, the input's own widget (`C2V_CODE`): GLSL highlighting and line numbers; typing previews the composition, Tab indents, Ctrl+S, Ctrl+Enter or leaving the field applies the edit as one undo step. |

Render Composition and Render Frames show their result with ComfyUI's own video / image preview.

Keys in the timeline (click it first): Space play / pause, ← → one frame (Shift: ten), Home / End, Alt+← → nudge
the selected bars, I / O set the play range, F show all, + / − zoom, Ctrl+Z / Ctrl+Shift+Z or Ctrl+Y undo / redo, Esc
clear the selection. Once the timeline or the player has focus, Alt + wheel zooms it, Shift + wheel scrolls in time and
the wheel scrolls the rows (or zooms when every row fits); Ctrl + wheel zooms the canvas as everywhere in ComfyUI.
Alt while dragging suspends snapping. Double-click a bar to select its node in the graph; right-click for move / trim
to the playhead, solo and the play range. Drag a layer's name up or down to reorder layers. In the player: Space or K
play / pause, ← → step, Home / End, drag to pan when zoomed.

## Inputs that follow the choice

`src/nodes/shown.ts` lists, per node, the inputs that belong to a choice (`shape`, `style`, `mode`, `emitter`, a switch, a connection). The
page hides the others: a widget keeps its value and stays in the prompt, an unconnected socket is taken off the node and comes
back with the choice (`src/comfy/shownInputs.ts`). A connected input is always shown, and a choice that is itself connected
hides nothing. A new node is as high as what it shows (`src/comfy/nodeSize.ts`). A workflow opens with every
node and group where and as large as it was saved.

## Messages in the preview

The preview says what `/api/code2video/describe` answers: `nothing_yet` as a quiet line, a mistake as its sentence with a button that goes
to the node, which is outlined together with the input at fault (`src/comfy/faults.ts`), and the notes of a drawn film behind a count.

## Films of an agent on the page

`src/comfy/filmPage.ts` tells the server which page has the focus (`POST /api/code2video/page`) and answers the commands of the agent tools
(`code2video-page` event, answered at `/api/code2video/page/answer`; `code2video/mcp/pages.py`, on comfy-agent-kit's `CommandRelay`):
`read` exports the workflow in front as an API prompt, `show` brings a film's tab to the front, `open` opens a workflow in a new tab,
`apply` changes the tab in place as one undo step (`src/comfy/filmTab.ts`, `links.ts`). A film's tab carries `extra.code2video` in the
workflow: the film's name, the copy and step it is at, and the film's node id of each canvas node. `apply` refuses a tab without the
expected mark. `code2video/mcp/canvas.py` merges both directions from the last common step.

## Widget pattern

The editors target the ComfyUI canvas in Vue nodes mode. New editors (the path editor first; the others move to it)
are widgets of their own input, written like the core front end's `WidgetCurve.vue` / `WidgetPainter.vue`:

1. The input gets a widget type: from its registry type in `param_input` (colour, fill, easing), from the table of the front end
   (`src/nodes/widgets.ts`, which also holds the fields of forms and lists), or in Python: `param_input(..., widget={"widgetType": "C2V_PATH", ...})` or
   `io.String.Input(..., extra_dict={"widgetType": "C2V_PATH", ...})`. Extra keys in that dict reach the widget as
   its spec (`pathSpace`, `pathPoints` here). The value stays a plain string in the API prompt, the input keeps its
   name and socket, so old workflows load and an API prompt runs without the front end.
2. The front end maps the type to a Vue component in `VUE_WIDGETS` (`src/comfy/vueWidgets.ts`): one line plus one
   component under `src/vue/<editor>/`, for a large editor also the core widget type to use when it is off (`native`) and its
   setting in `src/comfy/settings.ts` and `locales/`. The component mounts when the widget is first shown. The extension's `getCustomWidgets` turns each entry into a DOM widget that
   hosts a Vue app (the core registry of Vue widget components is not open to extensions). The DOM widget's value is
   the component's `defineModel`, so serialisation, copy / paste and the API prompt are ComfyUI's. The component gets
   a `WidgetHost` through `useWidgetHost()`: `sibling(name)` reads and writes another widget of the node,
   `inputLinked(name)` / `linked` follow socket connections (a linked input is shown disabled), `commit()` ends an
   edit as one undo step, `describe()` / `frameUrl()` reach the preview API.
3. A panel that owns no value (the Composition's `editor`) is a socketless optional input whose `VUE_WIDGETS` entry
   has `serialize: false`: the widget is left out of `widgets_values` and of the API prompt, so old workflows load
   unchanged and the node's cache key does not move. `install(app, node)` provides what the panel needs beyond the
   `WidgetHost` (the Composition gets the preview client, the graph prompt, undo / redo and node selection).

Standard for these components: `<script setup lang="ts">` with destructured typed props and `defineModel`, logic in
`src/core/` (plain TypeScript, unit tests) and composables, reka-ui for controls, Tailwind with the `cv:` prefix
and the front end's semantic tokens (`src/vue/style.css`: `bg-input`, `text-node-foreground`, `border-node-border`,
`text-muted-foreground`, `bg-primary`...; no hard-coded colours), every string through vue-i18n
(`src/vue/locales/*.json`), aria labels and keyboard access, element-level pointer capture and vueuse instead of
window listeners or timers, no code comments. Component tests: `tests/frontend/*.vue.test.ts` (vitest,
@vue/test-utils, happy-dom). Type check with `npm run typecheck` (vue-tsc).

## Timeline write-back

The describe route returns, for every layer, the node input that sets its start and duration
(`layers[i].source`, `docs/preview-api.md`). The timeline turns a drag into edits of those inputs:

- move: `start input = new local start − offset` (local = relative to the parent; `offset` is what a node downstream
  adds, e.g. Stagger's per-layer delay, so a staggered layer moves exactly where it is dropped and the stagger
  stays);
- trim the end: `duration input = new duration / scale` (`scale` is what a node downstream multiplies it by, e.g.
  Time Remap with `fit_duration`); a layer whose duration was automatic gets an explicit one;
- trim the start: start as above and the duration so that the end stays;
- an input whose value comes from another node's output, and the scenes of a Sequence (the sequence places them),
  are locked: the bar shows a lock and its reason, and cannot be moved;
- bars whose timing a node downstream changes are drawn with a dashed outline and a link icon that names the node;
- audio tracks move through `audio_tracks[k].start_input`;
- dragging a layer row's name up or down reorders layers when the parent's layers come from an autogrow input
  (Composition, Group, Sequence, Stagger): the links into `layers.layerN` / `scenes.sceneN` are permuted.

Snapping: the playhead, 0 and the end, other bars' edges, markers (JSON `times` lists found on nodes, e.g. beats) and
whole frames. During a drag the preview is described from a copy of the prompt with the edit applied (latest wins);
the node widgets change once, on release.
