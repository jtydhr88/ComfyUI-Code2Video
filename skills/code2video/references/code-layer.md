# Nodes or code

`C2V_CodeLayer` runs your JavaScript as one layer of the composition. It sits in the stack like a shape or an image:
Transform, Enter / Exit, Effects, Masks and `start` / `duration` work on it, and node layers go under and over it.

## Decide per element, in the plan

Go down this list for every element of the plan's table and stop at the first line that fits.

| The element | Build it from | Why |
|---|---|---|
| Text, captions, counters, charts, supplied images and video, device mockups, maps, 3D models and scenes, effects, scene transitions | Nodes | They exist and are checked. Rebuilding a 97 s code-only film from nodes, handwriting, blueprints, gauges, day-to-night light and closing text came out level with the code |
| Anything a person or a host app will want to change: wording, a colour, a picture, when it happens | Nodes; if it must live inside the drawing, a declared `params` value | Editors and ComfyArt / ComfyReel / ComfyTV show and edit node values. Nobody can retime or recolour what is written into a script without an agent |
| One or a few shapes that draw on, move, pulse or morph from one outline to another | Nodes (trim, path morph, Keyframes, Repeater, Particles) | Same picture, and every part stays selectable |
| Several things that follow one value and must agree (a pointer, a number, a row of marks) | Nodes: one Keyframes, turned by a Value Math into what each needs (topics `motion`, `numbers`) | One track to retime, and each thing can be moved, restyled or taken out |
| Many parts that each follow their own rule (a flock, a swarm that assembles into a form, threads, a field, cells), or a form that keeps turning into other forms with its parts travelling across | One Code Layer | From nodes you would compute every path in Python and store it as keyframes: one such section of that film took 3833 nodes and, rewritten, still 616 nodes and 17 MB of JSON. In code it is a loop. |
| A procedural ground or texture (contour lines, waves, generative pattern) with no shader preset that fits | One Code Layer under the text | It is one picture; the text above stays text |
| A surface that bends in 3D, lit and seen by a moving camera | 3D nodes (`3d.md`); in code only as a flat, self-projected drawing | The native Code Layer is a 2D canvas. three.js runs only where Chrome is installed |

Usually a film is mixed: nodes carry it, and a scene that needs it has one Code Layer for its illustration. Write the
choice and its reason in the plan (`code: 900 filings turn to a magnet`). Split code by scene, so each script stays
short and a changed scene renders alone.

**What code costs.** A person can no longer select, recolour, retime or reword a part of that picture; they have its
`params`, or they ask an agent. If you cannot name what makes the element hard for nodes, use nodes.

## Knobs

Everything a person may want to change goes into `params` with a plain name: colours, words, counts, speed, the moment
of a turn. Read them in the script; keep no such value as a constant there. Film-wide ones come from
`C2V_CompositionParams`, so one form changes text and drawing together:

```json
{"form": {"class_type": "C2V_CompositionParams", "inputs": {"params": {"iron": {"type": "color", "default": "#7a00cc"}}}},
 "art": {"class_type": "C2V_CodeLayer", "inputs": {"code": "function renderAt(t, p) { ... }",
         "params": {"iron": "{{iron}}", "filings": 900, "magnetAt": 1.2}}},
 "comp": {"class_type": "C2V_Composition", "inputs": {"width": 1440, "height": 1080, "fps": 30, "duration": 4,
          "background": "#e6e6e6", "params": ["form", 0], "layers.layer0": ["art", 0]}}}
```

A value written as `"keys: 0: 0; 2: 1 easeOutCubic"` arrives animated, and shows in the keyframe editor. A value made by a node (a track that other
layers follow too, the levels of `C2V_AudioBands`) comes in through an Animate on `params.params.<name>`: the script reads it as `params.<name>`, at its value of that
moment. A node
layer timed to a moment in the drawing (a word uncovered by a passing beam) does not follow when that `params` value
changes: tell the user which two values belong together.

## Contract

- `code` defines `function renderAt(t, params)`; `t` is seconds from the layer's start. Draw on
  `document.getElementById('stage')` (`getContext('2d')`), sized to the layer in pixels and empty at every call; what you
  leave undrawn is transparent. Size everything from `c.width` / `c.height`: previews are smaller.
- **Every frame on its own.** Frames are drawn in any order, so work out each position from `t`; nothing may be added up
  from the last call. For stable randomness hash the index (`Math.sin(i * 127.1) * 43758.5 % 1`); `Math.random` starts
  again every frame. The render compares orders and stops when they differ.
- What the native renderer provides: the 2D context (paths, `Path2D`, gradients, patterns, shadows, CSS `filter` functions,
  composite modes, clip, text in the pack's fonts, `measureText`), off-screen canvases, `drawImage(assets[0], ...)` for
  images connected to the node, plain modern JavaScript, `structuredClone`, and `toLocaleString` / `Intl.NumberFormat` as
  Chrome writes them for `en`, `zh-CN`, `ja`, `ko` (decimal, percent; currency in `en`), `toLocaleDateString` for `en-US`. Give the locale:
  `n.toLocaleString('en-US')`.
- Anything else from a browser (`getImageData`, `toDataURL`, `TextEncoder`, `URL`, `crypto`, `navigator`, timers, `fetch`, the DOM, WebGL,
  three.js, `oklch()` colours, compact or other-locale numbers) sends the whole composition to Chrome: slower, and an error
  where Chrome is not installed.
- A frame that takes over 5 s to compute or 5 s to draw stops the render.
- Readable text belongs in Text Layers above the drawing. `c2v_check` reads what the script writes and sees the box it covers,
  but not single parts, so look at `c2v_frames` for collisions inside the drawing.
- Cost per frame follows the number of paths. Ordinary illustrations take a few milliseconds; a projected water surface of
  small tiles took 130 ms at 1080p. Build static parts once on an off-screen canvas and draw that.
- The script is the text of the `code` input. An error names the layer, the time and the line.

```js
// filings.js: iron filings turn into the field of a bar magnet
const h = i => { const v = Math.sin(i * 127.1) * 43758.5; return v - Math.floor(v); };
const ease = x => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
function renderAt(t, p) {
  const c = document.getElementById('stage'), g = c.getContext('2d'), W = c.width, H = c.height, L = H * 0.03;
  g.strokeStyle = p.iron; g.lineWidth = H * 0.003;
  for (let i = 0; i < p.filings; i++) {
    const x = W * h(i), y = H * h(i + 5000);
    const pull = (px, s) => { const dx = x - px, dy = y - H / 2, r = Math.hypot(dx, dy) + 1; return [s * dx / r ** 3, s * dy / r ** 3]; };
    const n = pull(W * 0.35, 1), s = pull(W * 0.65, -1), field = Math.atan2(n[1] + s[1], n[0] + s[0]);
    const lying = h(i + 9000) * Math.PI, turn = Math.atan2(Math.sin(2 * (field - lying)), Math.cos(2 * (field - lying))) / 2;
    const a = lying + turn * ease((t - p.magnetAt - h(i + 70) * 0.6) / 0.9);
    g.beginPath();
    g.moveTo(x - Math.cos(a) * L / 2, y - Math.sin(a) * L / 2);
    g.lineTo(x + Math.cos(a) * L / 2, y + Math.sin(a) * L / 2);
    g.stroke();
  }
}
```

## Three decisions

- *"Where the night buses go at one, two and three o'clock, on our city plan"*: nodes throughout. The plan is an Image Layer, each bus a Route Layer, the hour a
  Text Layer. Routes drawn in code would lose their stops, their checks and their editor.
- *"A sheet of dots rolls up into a globe, the globe unwinds into a fingerprint"*: one Code Layer. 4000 dots each on a path are
  one continuous drawing. The closing line of text is a Text Layer, placed over it.
- *"Cracks run over a phone screen while a repairer explains"*: both. The cracks branch by a rule: a Code Layer with `branches`, `speed` and `width` in `params`.
  The phone is a picture under it, the spoken lines are Text Layers timed by the words.
