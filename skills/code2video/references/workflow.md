# Writing a film as JSON

A film is an API-format ComfyUI workflow: `{"<id>": {"class_type": "<node>", "inputs": {...}}}`. `c2v_film` op `write` takes it
whole; op `edit` changes it. Every `c2v_film` answer lists wrong input names, options, ranges and links with close matches, so
write, read the findings, fix.

```json
{
  "params": {"class_type": "C2V_CompositionParams", "inputs": {"params": {
    "speed": {"type": "string", "default": "104 km/h", "label": "Speed of the shot"},
    "ball": {"type": "color", "default": "#ffffff", "label": "Colour of the ball"}}}},
  "pitch": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#007a3d"}},
  "ball": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "ellipse", "width": 0.1, "height": 0.08, "fill": "{{ball}}"}},
  "ball_at": {"class_type": "C2V_Transform", "inputs": {"target": ["ball", 0], "y": 0.3}},
  "ball_in": {"class_type": "C2V_Enter", "inputs": {"layer": ["ball_at", 0], "preset": "fade", "duration": 0.3}},
  "shot": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0.8: 0.12 easeOutCubic\n1.3: 0.85"}},
  "ball_go": {"class_type": "C2V_Animate", "inputs": {"target": ["ball_in", 0], "property": "x", "value": ["shot", 0]}},
  "text": {"class_type": "C2V_TextLayer", "inputs": {"text": "{{speed}}", "size": 0.07, "color": "#ffffff", "start": 1.3}},
  "text_at": {"class_type": "C2V_Transform", "inputs": {"target": ["text", 0], "x": 0.12, "y": 0.6, "anchor_x": 0}},
  "comp": {"class_type": "C2V_Composition", "inputs": {
    "width": 1080, "height": 1350, "fps": 30, "duration": 3, "background": "#007a3d", "params": ["params", 0],
    "layers.layer0": ["pitch", 0], "layers.layer1": ["ball_go", 0], "layers.layer2": ["text_at", 0]}}
}
```

- **Ids** are yours: letters, digits and `_`. Name them by scene and part (`s1_ball`, `s1_ball_in`).
- **A link** is `["<id>", <output>]`, output 0 nearly always. A modifier returns a changed copy, so the next node links to the
  modifier, not to the layer: `ball` -> `ball_at` -> `ball_in` -> `ball_go` -> the composition.
- **Flush left**: `x` of a Transform is the layer's centre, so two lines of different length with the same `x` start at different
  places. With `"anchor_x": 0`, `x` is the left edge (1: the right edge).
  `align` of a Text Layer sets the lines inside one text.
- **Lists of links** are numbered keys: `layers.layer0` (the bottom), `layers.layer1`...; `scenes.scene0` in a Sequence,
  `objects.object0` in a 3D Scene, `audio.track0` in a Composition. `c2v_nodes` shows the `key` of each.
- **JSON inside an input** (`fill`, `params`, `data`, `steps`) may be written as an object or list, as above.
- **Keyframes**: `keys` is one key per line, `time: value [easing]`, seconds from the layer's start. An Animate node gives
  them to a property: `x`, `y`, `scale`, `rotation`, `opacity`, or `params.<input>` of the layer.
- **Params**: `{{name}}` in a text or colour input takes the value of Composition Params, `{name: {type, default, label, doc, options, min, max, step}}`
  with type `string`, `color`, `number`, `int`, `bool` or `json`. The user sees them as a form: `label` names the field, `doc` is its
  tooltip, `bool` is a switch, `options` a list to choose from (`"options": ["A", "B"]`, the default one of them), `min`, `max` and `step` the range of a number; a value outside them is refused. `c2v_film` returns them as `fields`; op `edit` with `values {"speed": "98 km/h"}` changes them, and
  `null` takes a tried value back: the field has what it had before `values` set it, counted from the last delivery.
  A field changed through `values` or by the user keeps its value when an edit writes the whole `params` again with the earlier one in it.
  A form with headings, or two fields of the same name: A form in sections, below.
- **Rendering**: a Render Composition node is added for the composition when the film has none.
- **Over other video**: a film that will lie on a shot in an edit is rendered with
  `transparent` true on its Render Composition: a WebM with alpha that holds the layers and leaves the canvas clear. Give such a film no
  background layer; the Composition's `background` is then only what the checks and frames draw behind it, so set it close to the
  shot. Such a film is one composition; several scenes go into a `C2V_Sequence`.
- **A master** for a festival, grading or sound work, when the user asks for one: `c2v_render` with `master` `prores` (a 10-bit `.mov`; with `transparent`
  it has alpha) or `png` (numbered 16-bit pictures and a WAV). It is saved beside the video, with the captions as `.vtt`, and `c2v_deliver` hands it over
  too. A film of sections gets a master of every section; for one file of the whole film, one composition with the scenes in a `C2V_Sequence`.

Some topics show nodes as calls, which is shorter. Read `wf.TextLayer(text="Hi", size=0.1)` as a node
`{"class_type": "C2V_TextLayer", "inputs": {"text": "Hi", "size": 0.1}}`, and `layer.Transform(y=0.4).Enter(preset="pop")` as a
Transform whose `target` links to the layer, then an Enter whose `layer` links to the Transform. `wf.scene([a, b], duration=3)`
is a `C2V_Group` with `duration`, `wf.sequence([...])` a `C2V_Sequence`, `wf.composition([...])` the `C2V_Composition`.

## Scenes

Each scene is a `C2V_Group` with its layers and a `duration`; a `C2V_Sequence` plays them one after the other. Times inside a
group count from the group's start.

```json
{
  "s1_text": {"class_type": "C2V_TextLayer", "inputs": {"text": "ein Schuh", "size": 0.1, "color": "#000000"}},
  "s1": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["s1_text", 0], "duration": 2}},
  "s2_text": {"class_type": "C2V_TextLayer", "inputs": {"text": "zwei Schuhe", "size": 0.1, "color": "#000000"}},
  "s2": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["s2_text", 0], "duration": 4}},
  "scenes": {"class_type": "C2V_Sequence", "inputs": {
    "scenes.scene0": ["s1", 0], "scenes.scene1": ["s2", 0], "transition": "crossfade", "transition_duration": 0.6}},
  "comp": {"class_type": "C2V_Composition", "inputs": {
    "width": 1080, "height": 1080, "fps": 30, "duration": 5.4, "background": "#9a9a9a", "layers.layer0": ["scenes", 0]}}
}
```

## Parts

The user opens the film on a canvas. A **part** is one thing a viewer would name (one drum of a drum kit, the wires, the 3D model, a
scene), with every node that makes it and moves it: on the canvas it is one subgraph node, and its nodes are inside. Name the part of
a node in its `_meta`:

```json
{
  "d1_skin": {"class_type": "C2V_ShapeLayer", "_meta": {"part": "Drum 1 Snare"},
              "inputs": {"shape": "ellipse", "width": 0.1, "height": 0.237, "fill": "#1ec8c8"}},
  "d1_name": {"class_type": "C2V_TextLayer", "_meta": {"part": "Drum 1 Snare"}, "inputs": {"text": "Snare", "size": 0.04, "color": "#000000"}},
  "d1": {"class_type": "C2V_Group", "_meta": {"part": "Drum 1 Snare"}, "inputs": {"layers.layer0": ["d1_skin", 0], "layers.layer1": ["d1_name", 0]}},
  "d1_at": {"class_type": "C2V_Transform", "_meta": {"part": "Drum 1 Snare"}, "inputs": {"target": ["d1", 0], "x": 0.3}},
  "comp": {"class_type": "C2V_Composition", "inputs": {
    "width": 2560, "height": 1080, "fps": 30, "duration": 12, "background": "#0d0f1a", "layers.layer0": ["d1_at", 0]}}
}
```

- **A node's own name** is `_meta.title` (`{"part": "Drum 1 Snare", "title": "Snare head"}`): it stands on the node instead of the node type. Give it to
  what the user is to find: a picker for their file, a text they change.
- **Names** are what the user reads: in the film's language, with a number where there are several of a kind ("鼓 1 军鼓").
- **On the outer canvas** stay the nodes of the whole film: Composition Params, the background, the camera, audio, the Composition and Render
  Composition; for a film of sections the shared layers and the join.
- **One output.** Let a part end in one node: several layers go through a `C2V_Group` inside it.
- **Parts inside parts**: `"Section 2/Chart"` is the part Chart inside Section 2. A name holds no `/`.
- A node without `part` goes where the nodes that use it are; `"part": ""` keeps it on the outer canvas. `get` shows the part of every node.
- Look-alike things (five drums) are a part each. Ids stay flat and hold no `:`; a node keeps its id when it changes parts.
- A film of a few layers reads well without parts. `canvas` in every answer counts the nodes on each level, and above 86
  on one level a warning names the Groups there that can become parts.

## Form values, tables and spoken words in other nodes

- **A form value in several places.** Layers take it directly, as often as needed: `{{name}}` in a text, colour or formula,
  `{"$param": "name"}` in a JSON input (`keys`, `value_json`, `params`). A node that works before the film is laid out (Word Timings, Transcribe,
  Table, any core node) gets it from `C2V_FormValue`: link `params` to the Composition Params, write the `name`, and use its output `text`,
  `number` or `integer`.
- **The film's length in the form.** All layers go into one `C2V_Group` whose `duration` is the seconds the film is made for. A `C2V_TimeRemap` on it
  and the Composition both take their `duration` from the Form Value `number` of a `number` param: the whole film plays in that time, everything
  faster or slower in proportion.
  `"length": {"class_type": "C2V_FormValue", "inputs": {"params": ["params", 0], "name": "length"}}`,
  `"timed": {"class_type": "C2V_TimeRemap", "inputs": {"layer": ["all", 0], "duration": ["length", 1]}}`, and in the Composition
  `"duration": ["length", 1], "layers.layer0": ["timed", 0]`. A soundtrack on the Composition keeps its own speed.
- **A pasted table in the form** is one `string` param with a line per item (`Oslo 4 7 2`). Form Value `text` goes into
  `C2V_Table`, whose outputs drive everything made from it: `data` a Chart Layer with one series per item, `running` a `race` chart,
  `totals` a donut or bar chart, `total` a Counter's `to`, and `name` / `value` of one `row` a label or anything repeated per row.
- **Word times.** `C2V_Transcribe` gives the words, one `C2V_WordTimings` per keyword gives its `time`, linked to the `start` of the layer or
  Group that answers it. The keyword from the form comes through Form Value into `word`; `missing` `never` leaves the layer out when the
  keyword is empty or is not said.

These take one or two nodes each. Core text, regex and maths nodes for the same purpose make a canvas nobody can read.

## A form in sections

The form shows its fields under headings when they lie in different parts: the heading is the name of the part (`_meta.part`) the Composition Params
is in. Each section has its own Composition Params, linked to a Composition in the same part that holds the layers using its values; a
`C2V_Precomp` places that Composition as a layer of the film. The inner Compositions have the size, fps and duration of the film; their `background`
is not drawn. The sections stand in the order of the film's layers, `layers.layer0` first. Two sections may have a field of the same `label`; within
a section every label is there once.

```json
{
  "l_params": {"class_type": "C2V_CompositionParams", "_meta": {"part": "Lamp"}, "inputs": {"params": {
         "color": {"type": "color", "default": "#ffe600", "label": "Colour"}}}},
  "l_disc": {"class_type": "C2V_ShapeLayer", "_meta": {"part": "Lamp"}, "inputs": {"shape": "ellipse", "width": 0.4, "height": 0.225, "fill": "{{color}}"}},
  "l_at": {"class_type": "C2V_Transform", "_meta": {"part": "Lamp"}, "inputs": {"target": ["l_disc", 0], "y": 0.3}},
  "l": {"class_type": "C2V_Composition", "_meta": {"part": "Lamp"}, "inputs": {"width": 1080, "height": 1920, "fps": 30, "duration": 7,
         "background": "#b00020", "params": ["l_params", 0], "layers.layer0": ["l_at", 0]}},
  "l_in": {"class_type": "C2V_Precomp", "_meta": {"part": "Lamp"}, "inputs": {"composition": ["l", 0]}},
  "m_params": {"class_type": "C2V_CompositionParams", "_meta": {"part": "Message"}, "inputs": {"params": {
         "line": {"type": "string", "default": "Leave by the stairs", "label": "Line"}, "color": {"type": "color", "default": "#ffffff", "label": "Colour"}}}},
  "m_text": {"class_type": "C2V_TextLayer", "_meta": {"part": "Message"}, "inputs": {"text": "{{line}}", "size": 0.05, "color": "{{color}}"}},
  "m_at": {"class_type": "C2V_Transform", "_meta": {"part": "Message"}, "inputs": {"target": ["m_text", 0], "y": 0.6}},
  "m": {"class_type": "C2V_Composition", "_meta": {"part": "Message"}, "inputs": {"width": 1080, "height": 1920, "fps": 30, "duration": 7,
         "background": "#b00020", "params": ["m_params", 0], "layers.layer0": ["m_at", 0]}},
  "m_in": {"class_type": "C2V_Precomp", "_meta": {"part": "Message"}, "inputs": {"composition": ["m", 0]}},
  "comp": {"class_type": "C2V_Composition", "inputs": {"width": 1080, "height": 1920, "fps": 30, "duration": 7, "background": "#b00020",
         "layers.layer0": ["l_in", 0], "layers.layer1": ["m_in", 0]}}
}
```

In the answers of `c2v_film` each of these fields has its section as `part`. The sections of a film of sections (below) are headings in the same way.

## Films of sections

A film of several scenes that lasts 20 s or more (`long-film`): each scene, or chapter, is a section with its own Composition, Composition Params and
Render Composition, and core nodes join the videos. A change renders its own section; the others are reused and the join takes seconds. A section is a
part that holds its render; its name is the part's path (`"2 Vote"`, `"Act 1/Vote"`). Layers every section uses stay on the outer canvas.
Between sections the film cuts; scenes that overlap in a transition are a Sequence inside one section.

```json
{
  "bill": {"class_type": "C2V_TextLayer", "inputs": {"text": "Bill 27", "size": 0.04, "color": "#111111"}},
  "bill_at": {"class_type": "C2V_Transform", "inputs": {"target": ["bill", 0], "x": 0.92, "y": 0.08, "anchor_x": 1}},
  "s1_params": {"class_type": "C2V_CompositionParams", "_meta": {"part": "1 Committee"}, "inputs": {"params": {
         "words": {"type": "string", "default": "Eleven members read every line", "label": "Words"}}}},
  "s1_words": {"class_type": "C2V_TextLayer", "_meta": {"part": "1 Committee"}, "inputs": {"text": "{{words}}", "size": 0.07, "color": "#111111"}},
  "s1": {"class_type": "C2V_Composition", "_meta": {"part": "1 Committee"}, "inputs": {"width": 1280, "height": 720, "fps": 25, "duration": 24,
         "background": "#ffffff", "params": ["s1_params", 0], "layers.layer0": ["s1_words", 0], "layers.layer1": ["bill_at", 0]}},
  "s1_render": {"class_type": "C2V_RenderComposition", "_meta": {"part": "1 Committee"}, "inputs": {"composition": ["s1", 0]}},
  "s2_words": {"class_type": "C2V_TextLayer", "_meta": {"part": "2 Vote"}, "inputs": {"text": "Half the house and one more", "size": 0.07, "color": "#111111"}},
  "s2": {"class_type": "C2V_Composition", "_meta": {"part": "2 Vote"}, "inputs": {"width": 1280, "height": 720, "fps": 25, "duration": 16,
         "background": "#ffffff", "layers.layer0": ["s2_words", 0], "layers.layer1": ["bill_at", 0]}},
  "s2_render": {"class_type": "C2V_RenderComposition", "_meta": {"part": "2 Vote"}, "inputs": {"composition": ["s2", 0]}},
  "voice": {"class_type": "C2V_AudioTrack", "inputs": {"src": "input:narration.wav"}},
  "sound": {"class_type": "C2V_MixAudio", "inputs": {"tracks.track0": ["voice", 0], "duration": 40}},
  "join": {"class_type": "ConcatenateVideo", "inputs": {
           "videos.video0": ["s1_render", 0], "videos.video1": ["s2_render", 0], "complete_audio": ["sound", 0], "codec": "auto"}},
  "save": {"class_type": "SaveVideo", "inputs": {
           "video": ["join", 0], "format": "mp4", "format.codec": "auto"}}
}
```

Op `write` names the files of every render node after the film's title and its section.
`c2v_check`, `c2v_frames` and `c2v_render` take `section` (its number or name). Write a film of many sections a section at a time: `write` the
shared nodes and the first section, then `edit` with `add` for the next section and its `videos.video<n>` link. The things in a section
are parts inside it (`"2 Vote/Hands"`). The join takes the renders of the sections, never a Video Layer with an MP4 made earlier: topic `long-film`
says why.

## Editing

Op `edit` takes the `rev` of the answer you last got, and any of:

- `set`: `{"s1_words.text": "Read twice", "comp.layers.layer3": ["seal", 0]}`; `null` takes an input away.
- `add`: new nodes, or whole nodes that replace the ones with the same id. `_meta.part` puts a new node into a part.
- `remove`: ids. Point the links at something else in the same edit.
- `parts`: `{"d1_name": "Drum 1 Snare/Name"}` moves nodes to another part, `""` to the outer canvas. A new name makes the part; to rename a
  part, give all its nodes the new name.
- `titles`: `{"d1_skin": "Snare head"}` gives nodes their own names (`_meta.title`), `""` the name of the node type again.
- `values`, `title`, `brief`, `poster`.

To put a node between two others, `add` it linked to the first and `set` the second's link to it. When the answer says the film
is at another `rev`, somebody changed it: `get` it, then send your change again. A node that `add` replaces keeps its part and its name
when the new one says nothing of them.

Numbered slots close up: take `layers.layer1` away and `layers.layer2` becomes `layers.layer1`.

`get` returns the film, one `section`, one `part` or the `nodes` you name; a long answer comes in pages (`next_offset`).

**One part.** Every part has a version of its own, which a change of its nodes, or of the parts inside it, moves. `get` with `part` (`"2 Vote"`,
`"2 Vote/Hands"`, `""` for the outer canvas) answers with the nodes of the part and `part.rev`; `edit` with the same `part` takes that number as
`rev` and lands whatever was changed in other parts since. Such an edit changes the nodes of its part, and may link them to any node of the film; new
nodes go into the part. A change of a node elsewhere, or a new node with an id that is taken elsewhere, is refused with the part that holds
the node. `rev` 0 makes a new part. `title`, `brief`, `poster` and moves between parts go in an `edit` without `part`.

## The film on the user's page

`c2v_deliver` opens the film in a tab of the ComfyUI page, laid out, its parts as subgraphs (the user opens one with the Enter subgraph button on its node). From then on the tab is the current version:

- op `canvas` with `film` reads it and answers like `get` plus the findings. `changed_on_the_page` lists what the user changed
  (`fields` of the form, `set`, `added`, `removed`, `parts` for nodes that are in another part now, `titles` for nodes with a new name, `renamed` for a
  part with a new name, `inside`: the part each changed or added node is in), and the film takes it over as a new `rev`. Your node ids stay, also when the user unpacks a
  part or makes one from nodes; a node the user added has the number it has on the page. A muted or bypassed node is left out of the film.
- op `canvas` without `film` takes the workflow in front, whatever it is: a film, a template, the user's own Code2Video workflow, or one
  that makes pictures and has no Composition yet. It becomes a film with a name of its own, and your edits then go to that tab. When it has
  no Composition, the answer says so: add one with `edit`, linked to the nodes that are there, in the same tab, instead of writing another film.
- op `edit` changes the tab in place: fields in the nodes, new nodes beside the ones they belong to, parts made, moved into and renamed, as one undo step for the user, who stays in the part they are looking at. Send what belongs together in one `edit`; a change of the Render Composition alone and the delivery join the step before them. `page` in
  the answer says so. When the user changed the film, or with `part` that part, since your `rev`, `edit` names the changes and asks you to
  send yours again with the new `rev`. What the user changes while the `edit` is being made stays, also over a value the `edit` has for
  the same input; `page` names it.
- `c2v_check`, `c2v_frames`, `c2v_render` and `c2v_deliver` also work on what is on the page.
- In an app that shows the film itself (`c2v_deliver` answers with the app's own words), the film is the current version and every op works on
  it alone, `canvas` with `film` too.
- With several pages open, the one the user used last answers. When another workflow is in front, or no page is open, the answer says what
  to ask the user; `get` and `edit` keep working on the film itself.
