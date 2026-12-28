---
name: code2video
description: "Make video from code with ComfyUI-Code2Video and its c2v_ tools: layers, keyframes, text, shapes, masks, effects, scenes, sound, and 3D scenes drawn in real time or path traced by Blender Cycles from glTF, script-built and `.blend` models; check it, look at frames, render an MP4 and deliver it with its editable ComfyUI workflow. Use for any request to make or change a video with Code2Video."
---

# Code2Video

The c2v_ tools come from the ComfyUI-Code2Video MCP server, inside a running ComfyUI. If you do not have them, connect it and
start a new session: `claude mcp add --transport http --scope user code2video http://127.0.0.1:8188/api/code2video/mcp`
(ComfyUI's log names the address). On the ComfyUI page the pack is built for Nodes 2.0 (Vue nodes) mode.

**A film** is a named workflow on the server: `{"<id>": {"class_type": "C2V_TextLayer", "inputs": {...}}}`. Layer nodes make
layers, modifier nodes (Transform, Enter, Animate, Effect, Mask...) take a layer and return a changed copy, and
`C2V_Composition` stacks them (`layers.layer0` at the bottom) on a canvas of fixed size, fps and duration. Every frame is a
pure function of time. Positions and sizes are fractions of the canvas (`x`, `y` = the layer's centre, 0..1; text `size` =
share of the height); times are seconds, relative to the parent (composition, group, precomp, sequence scene).

It is a general instrument, as After Effects is: the topics say what each part does and how to look at a result. What the film shows, how it
looks and moves is decided by the request, and what it leaves open, by you. The examples in the topics show a
mechanism on some subject; their colours, sizes and times mean nothing for yours.

## Topics

`c2v_guide` with the topic returns its text, also in `references/`.

| Topic | Read it |
|---|---|
| `workflow` | **Always, before writing the film.** The JSON form, chains, keyframes, scenes, parts, sections, edits |
| `brief` | **Always.** What the request fixes, and the `brief` object the checks hold the film to |
| `looking` | **Always, before the first check.** What check, frames and render answer, how to look, symptoms and causes |
| `plan` | The table of the film in time; what code draws well and badly |
| `code-layer` | Nodes or code for an element; the Code Layer's contract |
| `motion` | Anything that moves: enter / exit, keyframes, easing, springs, Value Math, Time Remap, stagger, repeater, paths, camera, motion blur |
| `layout-colour` | Placing, measuring one layer for another, masks and track mattes, blend modes, effects, adjustment layers, colour |
| `text` | Fonts, text styles, text animation, source code, formulas |
| `shapes` | Drawing with shapes and paths: trims, morphs, copies, hand-drawn lines |
| `scenes` | More than one scene: Sequence, transitions |
| `long-film` | **Several scenes and 20 s or more, before the first write**: a section per scene, revising one section, shared layers, one soundtrack |
| `numbers` | Tables, charts, counters |
| `speech-audio` | Words and their times, captions, text over footage, music, voice, sound and beats that move the picture |
| `media` | Supplied pictures and video, alpha, frames round a layer, pointers, maps, particles, layers to and from other nodes |
| `3d` | 3D scenes: shots and cuts between cameras, focus, light, engines, models, particles, placement, Blender, shaders |
| `shot-design-beta` | Any film whose shots are left to you, also in a Shader Layer or Code Layer: each one's purpose, camera place, move and cut |
| `lighting-beta` | Any lit scene whose light is left to you, also in a Shader Layer or Code Layer: order of work, hardness, direction, contrast |
| `sculta` | Any `C2V_3DScriptModel`, before its first script: the language of its models |
| `human-ranges` | The request is for one of eight measured kinds: what human pieces of it do |
| `build` | A film too large to type, when you have a shell: the Python builder |

## Work loop

Every sentence outside a tool call reaches the user, short notes between two calls too: write them in the user's language and
script (检查, not the Japanese 検).

1. **Read the brief.** Note what is fixed: format, the exact words, the media, the data. `c2v_media` gives the size, length
   and frame rate of supplied files. **Sound follows the brief**: no music, voice or effects unless it asks for them, for a finished film
   with sound, or supplies a sound file. A silent film is complete (`speech-audio`).
2. **Brief as data.** Write the `brief` object: the fixed parts, nothing else.
3. **Plan.** Several scenes and 20 s or more: each scene is a section with its own Composition and render in one graph
   (`workflow`, Films of sections; `long-film`), so a changed word renders one section. Shorter: one Composition, its scenes in a
   Sequence. A film is joined from sections, never from its rendered MP4s. Then a table: seconds, what is new on screen, what keeps moving or
   holds, which node, and for each element nodes or code with the reason (`plan`). A pasted table, a form value that several nodes need, or layers that
   wait for a spoken word have their own nodes, `C2V_Table`, `C2V_FormValue`, `C2V_WordTimings` (`workflow`, Form values): plan with them.
4. **Find the mechanism.** `c2v_nodes` with `search` and a phrase ("reveal through a matte") finds nodes, effects, transitions and example films; names
   `["ValueMath", "clockWipe"]` gives exact inputs and params, names `["example:Value Math"]` a whole example. Take from it how the nodes are linked.
5. **Write.** `c2v_film` op `write` with `title`, `workflow` and `brief`. Put the words and colours a person will want to change into
   `C2V_CompositionParams` with a `label`. Fix every error in the answer with op `edit` and the `rev` you got.
6. **Check.** `c2v_check`. Fix every error and warning, check again. A warning stays only when the request explains it (letters that leave the
   frame because it asks for a ticker, an empty frame it wants as a pause): tell the user which and why. `info` states facts.
7. **Look, before any render.** `c2v_frames` with `moves`, `[first second, last second]` of every movement you planned, the camera's and every
   seam included, and `times` for the ending. Write what is wrong as time, place, problem, change;
   fix it. Frames cost seconds, a render minutes.
8. **Render.** `c2v_render` with quality `final` (`draft` is lower, `high` higher, for large gradients and soft glows). `running` is no result
   yet: make the call its `next` names. Look at its sheet and `checks`.
9. **Deliver.** `c2v_deliver`, then tell the user the video file and where the workflow is from its answer: a tab of the open
   ComfyUI page, and the Workflows list. A change later: op `list`, op `canvas` with the film's name (op `get` when no page is
   open), op `edit`, check, render, deliver again; it becomes the next version and earlier ones stay. The `title` names the tab, the
   workflow and the video. When you explain the workflow: a part opens with the **Enter subgraph** button at the bottom of its node
   (进入子图 on a Chinese page). Take test films of this session away with op `delete`.

If the user says stop: `c2v_cancel` first, before any edit. Tell them what its answer says: what ended early, or that the work had
finished before the stop reached it and the video is written.

**The open page is the current version.** While a film is in front on the user's ComfyUI page, every tool works on what is there,
the user's changes included, and `edit` changes that tab in place; each `edit` is one undo step. `changed_on_the_page` in an answer lists
what the user did: keep it. "Continue with what is on my canvas" is op `canvas` without a film name (topic `workflow`).

## Hard rules

Errors any viewer sees, or departures from the brief; `c2v_check` looks for them.

- Only nodes, options and preset names that `c2v_nodes` returns.
- What the request dictates is exact: its words with their casing and punctuation, files it wants seen as they are, time windows, order, chart
  type, numbers, duration, size, fps.
- No text is smaller than 0.84 % of the frame's shorter side (9 px at 1920x1080), the smallest measured on 59 human pieces of all kinds. Readable text
  has a contrast of at least 4.5:1, large text 3:1 (WCAG 2), and stays 0.4 s + 0.3 s per word, the reading time the check counts with.
- Nothing collides with text by accident: no text over text, nothing drawn over it, no edge of a shape through it. A number that follows something
  growing shows the value reached. A transition may wipe across text.
- Nothing left over from an earlier scene; when captions are asked, every spoken phrase has one.
- Supplied files are named in `src` as `c2v_media` returns them.

## Keep it editable

- User-facing text and colours live in `C2V_CompositionParams` (`{{name}}` in a text or colour input), each with a `label`:
  the user sees a form with one field per parameter, as declared: `bool` is a switch, `options` a list to choose
  from (`"options": ["A", "B"]`, the default one of them), `min`, `max` and `step` the range of a number: a number that only fits its place up to a point, or a share, has them. A
  picture, clip or sound the user will exchange comes from a core `LoadImage`, `LoadVideo` or `LoadAudio` node linked to the layer: the
  user changes it in its file picker. A picture or clip that may be missing is an Image or Video Layer without one, named in
  `_meta.title`: it draws nothing until the user uploads a file on its `src`. A Code Layer's colours, words and amounts are its `params`, fed from the same composition params.
- One Group per scene, node ids named by scene (`s1_sky`, `s1_words`).
- Name the part of the film each node belongs to in `_meta.part`: one subgraph on the canvas, so the user
  sees a dozen named things, not hundreds of nodes (topic `workflow`, Parts).
- Change a film with `edit`; write it again only when the user wants another film.

Any other ComfyUI workflow, model download or ComfyUI setting is outside these tools; comfy-mcp (docs.comfy.org) does those.
