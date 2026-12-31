English | [中文](README.zh-CN.md)

# ComfyUI-Code2Video

**Generated footage and code-drawn motion graphics in one graph.** A film here is ComfyUI nodes, so it sits in the
same workflow as your diffusion models. The image or video a sampler just made, the voice a TTS node spoke and the
depth map a model estimated connect straight into the film as layers, audio and 3D; the film's frames, masks and 3D
passes connect on to the next model. One run generates the footage, sets the titles, captions, charts and 3D over
it and renders the finished video.

https://github.com/user-attachments/assets/fad36fe3-2560-4caf-95b8-64781429467e

Every frame of this film was composed by the pack's nodes, and it was built by agents. Two minutes, with sound; the Chinese
version is in the [Chinese README](README.zh-CN.md).

Motion graphics and short videos built from ComfyUI nodes. A composition is a tree of layers (text, shapes, images,
video, charts, captions, particles, 3D scenes, Lottie animations, shaders) with transforms, keyframes, effects,
masks, transitions and audio. A Code Layer draws one layer with your own JavaScript. Render Composition turns it into an H.264 MP4 with the audio mixed in, or into a transparent WebM to lay over other video; Render Frames
and Render Layer give IMAGE / MASK outputs for the rest of your workflow.

Rendering runs in Python by default (the native renderer: Skia, HarfBuzz, ANGLE for the GLSL effects, pygfx for 3D,
ThorVG for Lottie). Headless Chrome is the second backend: it draws three.js code layers and serves as a reference.
With Blender on the same computer, 3D scenes can be path traced by Cycles.

## What you can build

- **Layers**: background, text (any font, styled spans in one layer: colour, weight, italic, font, size, highlight,
  underline; text on a path, variable fonts, gradients, typewriter caret, right-to-left scripts), code panels with
  syntax colours (Source Code node, Pygments themes), LaTeX formulas as vector outlines (Math Layer: draw-on,
  coloured terms, one layer per term, hand-drawn strokes and hatch fills), shapes (paths, trim, dashes, morphs, gradients,
  pencil / crayon / chalk strokes and hatch fills for sketch explainers), image, video,
  captions (SRT / VTT, karaoke highlight, key words bigger and in a colour of their own),
  chart (bar, line, area, pie, donut and more, with highlights and tooltips; the data can change shape over time
  inside one chart), counter, cursor, callout, device mockup, route map, map regions (the world's countries come
  with the pack from Natural Earth, or your own GeoJSON or SVG; territories filling and changing colour over time), particles, spectrum / waveform, shader, Lottie, code (JavaScript on a 2D canvas), 3D scene,
  groups, precomps and sequences.
- **Animation**: transform, keyframes with easing curves, oscillators, springs, math, values driven by audio, enter and
  exit presets, Text Animator (per character, word or line, also in 3D), motion paths, camera with parallax, time
  remapping, repeater and echo, anchors that measure other layers, group layouts.
- **Effects**: 74 effects (blur, glow, colour and LUTs, distortion, glitch, light), custom GLSL effects, effect stacks,
  adjustment layers, masks and track mattes, motion blur per layer or for the whole frame, 26 blend modes, 70 GL transitions between sequence scenes.
- **3D**: glTF / GLB (with animation clips, skinning and morph targets), OBJ, STL, PLY, primitives, extruded text and
  SVG, lights with shadows (soft contact shadows from a light's size), ambient occlusion in creases and contacts,
  built-in surroundings for metal and glass to reflect (a photo studio, a room with a window, overcast, sunny and sunset skies, a street at
  night, a room with lamps) or your own environment maps, HDR files with their full brightness and skies that change over the scene's time, a fisheye lens with a field
  of view up to 360 degrees, depth of field, bloom (emissive materials and particles glow), tone mapping; the 3D Passes node
  gives depth, normals, object ids, ambient occlusion and shadow passes for generative models. With Blender installed,
  Cycles can path trace the same scene: objects mirrored in each other, bounced light, glass and liquids that refract, soft
  shadows of area lights; `.blend` models keep their shader nodes and modifiers. Baked cloth, liquid, smoke, rigid bodies and geometry nodes
  play in time with the film, from `.blend`, Alembic, USD and OpenVDB files.
- **One lens and film stock**: Lens and Film gives a whole film the same glare, softness, colour fringes, distortion, vignette, halation, tone
  curve and grain, worked out on the light of the 3D scenes.
- **3D particles**: 3D Particle Emitter fills a scene with sparks, embers, fireflies or dust: each particle is born in a
  volume, rises or falls, swirls in turbulence, changes size and colour and fades over its life, flickers, and is
  hidden behind the scene's objects; any frame renders on its own.
- **3D assemblies and labels**: 3D Group moves an assembly as a whole while its parts keep their own animation; a glTF's
  named parts can be recoloured, hidden, moved and exploded; 2D labels and brackets follow a point or part through
  the Anchor node and hide when it goes behind something; 3D Instances draws thousands of tiles or particles from one
  primitive (grids, rings, waves, staggered reveals); extrusion depth, bevel and text animate.
- **3D models from a script**: 3D Script Model builds a model from a short Sculta script (revolve, sweep, loft,
  booleans, bevel, threads, gears) with the Sculta engine that comes with the pack; its named parts, groups, pivots
  and materials work with parts_json, explode and Anchor like any glTF. Language: `skills/code2video/references/sculta.md`.
- **3D materials**: roughness, metalness and normal maps with tiling, generated brushed / scratched metal and concrete
  surfaces, clearcoat, cloth sheen and brushed highlights, glass, rounded screens and device bodies (Device Mockup's 3D output), a shadow catcher floor over a 2D
  background, distance fog and visible light shafts from spot lights. Toon shading for anime-style characters: a
  light / shade step lit by the scene's lights, shadows tinted to the shade colour, rim light, matcap and outlines,
  set per material; VRM MToon and unlit glTF materials are read from the file; straight or premultiplied blending
  that keeps layered hair cards solid with soft edges.
- **Audio**: audio tracks with gain, fades, ducking, low and high cut, reverb and a limiter; a sound can follow a layer or a 3D object from left to
  right and into the distance; Beat Grid, Word Timings and audio bands drive any
  animatable value; Beat Time gives the time of beat N and the length of a span of beats to a layer's start and
  duration, so a film cuts on the beat; Keyframes can count their times in beats of the track.

## Made with Code2Video

Each film was made by one fresh agent session from a single written request, with nobody answering questions. Beside each film is the
part of its request that describes the picture, word for word. The time is the whole session, rendering included.
Each film plays here in the page.

To use a prompt, open **Full prompt**, give the text to an agent connected to the pack (see [Use your own agent](#use-your-own-agent)),
and change it to suit your film.

<table>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/85004ed9-1700-45f0-9fa7-c619647d24f0

<b>Perfume bottle product shot</b><br>0:08 film · one request · 4 min 16 s
</td>
<td valign="top">
<p>One perfume bottle standing on a turntable: a clear glass bottle holding a coloured liquid, closed with a metal cap. The bottle turns on the turntable. During the shot the camera pushes in once, from a view of the whole bottle to a closer view. The background is soft, diffuse light. The bottle carries no real brand name or logo.</p>
<p><a href="docs/comparison/R1.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/a90ec688-c134-4ff0-963f-c60ec9eff775

<b>Domino run in one take</b><br>0:15 film · one request · 24 min 26 s
</td>
<td valign="top">
<p>A long line of about a hundred dominoes in three colours set up on a workbench. The first domino is tipped by a small steel ball that rolls down a short ramp. The line then falls in a wave: along the front edge of the bench, in a curve around a stack of three books, up and over a low wooden ramp, through a tight spiral, and on to the last domino, which falls against a small brass desk bell and makes its striker move.</p>
<p>The whole film must be a single continuous shot from the moment the ball starts to roll until the bell is struck: no cuts, no dissolves, no jumps in time. We want the viewer to travel with the falling wave all the way and never lose sight of where it is.</p>
<p><a href="docs/prompts/domino-run.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/3cbf90d6-91e2-4fa3-8873-36988c35a86a

<b>Data film, one week of bike-share rides</b><br>0:45 film · one request · 7 min 23 s
</td>
<td valign="top">
<p>The story of the week as the data tells it: how rides rise and fall through a day, how weekdays differ from the weekend, which hours and days stand out. The film uses at least three different kinds of chart. Every number that appears on screen agrees with the CSV file (as a value in it or a value computed from it); rounded numbers are correct roundings. On-screen text is in English.</p>
<p><a href="docs/comparison/R3.md">Full prompt</a> · Supplied with it: <a href="docs/comparison/R3-bike-share-hourly.csv">the CSV file</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/9cf0fd5a-fcff-4326-bb9c-99f7b9b8f479

<b>Ferris wheel at night</b><br>0:12 film · one request · 17 min 14 s
</td>
<td valign="top">
<p>A large Ferris wheel on an empty fairground after dark. The wheel has a steel A-frame support, a rim with spokes, and sixteen closed cabins in alternating colours that hang level as the wheel turns. Rows of small bulbs run along the rim and the spokes and change colour in a pattern that travels around the wheel. Below it are a ticket booth, a few closed stalls with striped awnings and a string of pennants. The fairground is empty; nobody is in the picture. The film should feel festive and a little magical.</p>
<p><a href="docs/prompts/ferris-wheel.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/78f70c36-9c8f-4d48-951f-343f1718836e

<b>Opening animation for a kite day</b><br>0:10 film · one request · 5 min 56 s
</td>
<td valign="top">
<p>Flat two-dimensional graphics only, in five bright colours on a pale blue background, in the style of a cut-paper poster. A single diamond kite rises from the bottom of the frame on a thin string, its tail of small bows trailing behind it. More kites follow in different flat shapes (diamonds, deltas, a round one, a long streamer kite), each swaying on its own string, until the frame is full of them. A gust then pushes them all to one side, and as they swing back they settle around an open space in the middle, where the words "Kite Day" appear with the line "Harbour Field, first Sunday of May" under them. The movement should be light and bouncy.</p>
<p><a href="docs/prompts/kite-day.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/344b983a-ade0-43a7-aaab-c8c169d1b7f7

<b>Honey on toast</b><br>0:10 film · one request · 6 min 51 s
</td>
<td valign="top">
<p>A spoon held above a slice of toast. Honey runs off the spoon in a stream, lands on the toast and spreads out over its surface. The shot is close, as in a food commercial.</p>
<p><a href="docs/comparison/R6.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/f83bc73b-61d0-47c9-8eb7-2b5fdb66f062

<b>Narrated explainer, “Why does a compass point north?”</b><br>3:00 film · one request · 22 min 18 s
</td>
<td valign="top">
<p>The narration is supplied and is used as it is, uncut and in order. The picture explains what the narration says, section by section, in step with the voice: the compass needle as a small magnet, the Earth as a magnet and where its field comes from, the field as a shield against particles from the Sun, why the needle's north pole points north, why the needle dips at high latitudes, the difference between magnetic north and true north (including the quotation from Shen Kuo), the drift of the magnetic north pole, and field reversals as recorded in rock. On-screen text is in Chinese. Add background music under the narration; the narration stays clearly audible throughout.</p>
<p><a href="docs/comparison/R2.md">Full prompt</a> · Supplied with it: <a href="docs/comparison/R2-narration-script.md">the narration text</a> and a recording of it (record or synthesise the text to use this prompt)</p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/5773a4f8-de79-4dba-8e7f-aa45837a9682

<b>Music box</b><br>0:20 film · one request · 17 min 55 s · <a href="#3d-scenes-with-blender">Blender engine</a>
</td>
<td valign="top">
<p>The mechanism of a music box, close enough to see it work: a cylinder studded with pins turns, and the pins pluck the teeth of a metal comb. Each time a pin plucks a tooth, that tooth sounds its note. Picture and sound come from one and the same list of note events: every pluck seen is heard at that moment at that tooth's pitch, and every note heard has its visible pluck. The tune is your own choice of a short melody.</p>
<p>No audio is supplied and no recorded samples are used: you create the sound yourself.</p>
<p><a href="docs/comparison/R5.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/5f004bf1-58a8-4914-afad-a108a0ac54b7

<b>Kinetic typography of a short poem</b><br>0:30 film · one request · 6 min 42 s
</td>
<td valign="top">
<p>The poem in Chinese and in English, side by side. The Chinese text is set vertically (characters top to bottom, lines running right to left); the English text is set horizontally. The poem appears line by line: each Chinese line arrives together with its English line, and lines already shown stay on screen, so that the whole poem in both languages is readable at the end. Title and author appear in both languages. Text is the subject of the film; any imagery stays behind it.</p>
<p><a href="docs/comparison/R4.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/f6debee5-149e-46a3-93aa-243b781e61d8

<b>Steel wind sculpture</b><br>0:15 film · one request · 8 min 27 s
</td>
<td valign="top">
<p>A sculpture about five metres tall standing on a low stone plinth in a paved courtyard, with a plain building wall and two rows of clipped hedges behind it. The sculpture is made of mirror-polished stainless steel: a slender mast carrying two sets of curved blades, twelve in each set, arranged like the ribs of a sphere. The wind turns the two sets slowly in opposite directions, so the blades pass through each other's gaps and the outline of the sphere seems to open and close. The steel reflects the sky, the paving and the building. The film should feel calm and precise.</p>
<p><a href="docs/prompts/wind-sculpture.md">Full prompt</a></p>
</td>
</tr>
<tr>
<td width="420" valign="top">

https://github.com/user-attachments/assets/6b309860-5921-4047-94fd-41e9adf481ea

<b>Hourglass</b><br>0:08 film · one request · 31 min 30 s · <a href="#3d-scenes-with-blender">Blender engine</a>
</td>
<td valign="top">
<p>An hourglass standing on a wooden table: two clear glass bulbs joined by a narrow neck, held between two round brass end plates by three thin brass posts. The upper bulb is almost full of fine pale sand. The sand runs through the neck in a thin stream and builds a small cone in the lower bulb, while the surface of the sand above sinks into a dimple. The film should feel quiet and unhurried.</p>
<p><a href="docs/prompts/hourglass.md">Full prompt</a></p>
</td>
</tr>
</table>

The requests for the perfume bottle, the bike-share film, the honey, the compass, the music box and the poem come from the
[comparison](docs/comparison.md); the music box shown here is a later film, made with the Blender engine. The other requests are in
[docs/prompts](docs/prompts).

## Compared with other code-to-video projects

On 2026-12-27 we gave the same seven film requests to six projects with which an AI agent makes video by writing code, this pack
among them. Each film was made by one fresh Claude Code session with Claude Opus 5.6, within 60 minutes and 120 turns and with nobody answering
questions. We then checked the films against the requests: format, on-screen words and figures, notes, labels and the objects asked for.

| Project | Films delivered | Films with every checked item right | Cost of the seven sessions |
|---|---|---|---|
| [bloodshot](https://github.com/anomalyco/bloodshot) | 5 / 7 | 5 / 7 | $39.72 |
| [ComfyUI-Code2Video](https://github.com/jtydhr88/ComfyUI-Code2Video) | 7 / 7 | 7 / 7 | $18.07 |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | 6 / 7 | 6 / 7 | $22.02 |
| [nanolize skill](https://github.com/NVlabs/nanolize) | 7 / 7 | 6 / 7 | $10.33 |
| [OpenKatana](https://github.com/rk0neki/OpenKatana) | 7 / 7 | 7 / 7 | $21.16 |
| [Remotion](https://github.com/remotion-dev/remotion) | 7 / 7 | 7 / 7 | $15.90 |

The three films missing from the second column are sessions that reached the 60-minute limit; one of them had an earlier version of its film in
the folder. Cost is the model usage at list price and does not depend on the machine. Every film is one sample, made on one workstation with an
RTX 5090. Another model, other versions or other requests will give other results.

The requests, the versions tested and the result of every session: [docs/comparison.md](docs/comparison.md).

## Install

1. Put this folder into `ComfyUI/custom_nodes/` (for example `git clone https://github.com/jtydhr88/ComfyUI-Code2Video ComfyUI/custom_nodes/ComfyUI-Code2Video`).
2. In ComfyUI's Python environment:

   ```
   pip install -r requirements.txt
   ```

   ComfyUI Manager does this for you. It includes the native renderer, which needs Python 3.11 or newer: skia-python,
   uharfbuzz, uniseg, babel, shapely, pygfx / wgpu for 3D, thorvg-python for Lottie, and moderngl on Windows for Skia's
   GPU raster. On Python 3.10 Chrome draws everything, so install it (next step).
3. Optional: Google Chrome or Chromium for three.js code layers and the Chrome backend. The pack finds it in the usual
   install folders (Windows, macOS) and on PATH (Linux).
4. Optional, for the Transcribe (Whisper) node: `pip install openai-whisper` in ComfyUI's Python, and a Whisper
   checkpoint in `ComfyUI/models/whisper` or `~/.cache/whisper`. The node reads OpenAI Whisper's own `.pt` files
   placed directly in that folder and lists each by its file name: `small.pt` is the choice `small`.
   `python -c "import whisper; whisper.load_model('small')"` downloads one to `~/.cache/whisper`. The templates
   Captions from Speech use `base.pt`; Narrated Survey Explainer, Lyric Video and Captions for Vertical Video use
   `small.pt`. Restart ComfyUI after adding a file.
5. Restart ComfyUI. The nodes are under **Code2Video**.
6. In ComfyUI's **Settings > Comfy > Nodes 2.0**, turn on **Modern Node Design (Nodes 2.0)**. The forms, the preview and the
   editors on the pack's nodes are made for it.

| Platform | Native renderer |
|---|---|
| Windows x64 | 2D on the GPU raster, 3D on Direct3D 12 / Vulkan |
| Linux x64 / aarch64 | 2D on the CPU raster, 3D on Vulkan (Mesa's lavapipe works, slower) |
| macOS (Apple Silicon, Intel) | native packages for Python 3.11-3.14 |

On Linux the packages come as wheels for x64 and aarch64. The renderer loads `libGL.so.1`, `libEGL.so.1` and `libexpat.so.1`
from the system; a server or a container gets them on Debian and Ubuntu with

```
apt install libgl1 libegl1 libexpat1
```

3D takes the Vulkan driver of the GPU, or Mesa's lavapipe on a machine without one (`apt install mesa-vulkan-drivers`). For the
Chrome backend install Google Chrome from its own package. A Chromium that you unpacked yourself needs `--no-sandbox` on Ubuntu
24.04, where AppArmor closes the sandbox to it: put a script named `chromium` on PATH that starts it with this flag.

## Usage

1. Make layers (Text Layer, Shape Layer, Image Layer, ...), give them a Transform, Keyframes / Animate, Effect.
2. Connect the layers to a **Composition** node (size, frame rate, duration, background, audio tracks).
3. Add **Check Composition** to see problems with a fix for each, then **Render Composition**.

Ready workflows are in ComfyUI's template browser under **ComfyUI-Code2Video**, each with a cover: lower thirds, titles, captions,
charts, callouts, transitions, device frames, backgrounds, 3D shots and whole films. Pick one, change the words, colours and numbers in the form on its
**Composition Params** node, exchange the pictures, clips and sounds in its Load Image, Load Video and Load Audio nodes, press Run. The nodes are named
after what they are in the film, such as Headline or Photo 3. The same files are in the `example_workflows/`
folder (drag one onto the canvas). When an example opens, the pack copies the pictures, clips, sounds and models it loads from
`examples/media/` into ComfyUI's input folder under the same names, so it runs as it is; files already in the input
folder stay as they are. `examples/api/` holds the same workflows in API format, for scripts and agents; copy the
files of `examples/media/` into the input folder before you submit them. An agent with the `c2v_` tools gets an example by its
name from `c2v_nodes`, and the pack puts its files into the input folder. `docs/` describes every node, kind and param.

The render nodes draw with the native renderer, and with Chrome when a layer needs a browser.

### Your own files

Every input that takes a file has an upload button and a list. The button opens a file dialog, puts the file you pick into ComfyUI's input
folder and selects it; the arrow opens a searchable list of the matching files in the input folder. This works for pictures, clips
(Video Layer), sounds (Audio Track), fonts, 3D models, Lottie files, map files (GeoJSON, SVG), LUTs (Effect) and the files of a Code Layer.
Models go to `input/3d` and fonts to `input/fonts`. For a `.gltf`, pick the files beside it in the same dialog.
You can also type a value: a path in a subfolder, a numbered sequence such as `plates/frame_%04d.png`, or `output:...` for a file in the
output folder.

### The form on Composition Params

**Composition Params** holds what a film lets you change: words, colours, numbers, switches. The node shows them as a form, one field
per parameter, and layers use them as `{{name}}`. The **JSON** tab of the same node is where you add, rename or remove
parameters: `{"title": {"type": "string", "default": "Hello", "label": "Title"}}`; `label` is the name of the field and `doc` its tooltip;
`"labels": {"zh": "标题"}` and `"docs": {"zh": "第一行文字"}` add the two for other languages, and the form shows those of ComfyUI's language, as the templates do. A
formula in a Math Layer takes fields too: `2 \times {{angle}}^\circ`. **Form Value** gives one field to any other node, and **Table**
reads a table pasted into the form (a line per item, a name and its numbers) for charts, totals and labels. With the preview on the
Composition node turned on, the picture follows while you type, and the timeline names each text layer by the words on screen.

### Editors on the nodes

Nodes show their settings as controls: sliders and colours for the parameters of the effect you picked, lines you add and
reorder for lists, x and y fields for points, lists of the layers, clips, regions and properties you can name, and every font
installed on your machine. A node shows the inputs of the shape, style or mode you chose; the others come back when you
choose theirs.

The pack has larger visual editors too. They start switched off, and each of their inputs shows its value as a text field,
text box or list. Turn on the ones you want in ComfyUI's **Settings > Code2Video > Editors**:

| Setting | Adds |
|---|---|
| Show the preview and timeline on Composition | a player and a timeline inside the Composition node; dragging a bar changes the layer's start and duration, and a point (a callout's target, a cursor's path) can be picked in the picture |
| Show the keyframe table and graph | a table and a curve graph on the Keyframes node |
| Show the easing curve editor | a curve with presets, bezier handles, steps and spring on every easing input |
| Show the gradient editor | a gradient bar beside the colour picker on the fill inputs that take a gradient |
| Show the path editor | drawing and editing points on the path inputs of Motion Path, Text, Shape and Mask |
| Show the GLSL code editor | highlighting and line numbers on Shader Layer and Custom Effect |

A setting applies to nodes you add and workflows you open after changing it; reload the page to update the workflow that
is open. The values are the same either way, so a workflow opens and renders the same with the editors on or off.

### Long films

Build a long film as sections: each section is its own Composition and Render Composition (a subgraph on the
canvas), and core **Concatenate Video** joins the section videos, then **Save Video** writes the film. Give the
soundtrack to Concatenate Video's `complete_audio` from **Mix Audio**, so narration and music run across the joins.
When you change one section and queue again, ComfyUI renders only that section and joins the film again in seconds,
also after a restart, as long as the other sections' MP4 files are in the output folder. To render an unchanged section
afresh, move its MP4 out of there.
Layers that stay on screen (a logo, a date stamp, a progress bar) are made once and connected to every section; a
layer that changes over the whole film goes into a Group keyed in film seconds and reaches each section through Time
Remap with `offset` = the section's start. Make every section a whole number of frames long.
The template **Long Film in Sections** is a four-section film.

### 3D scenes with Blender

With [Blender](https://www.blender.org/) 4.5 LTS or 5.x on the same computer, a 3D scene can be rendered by Blender's path tracer, Cycles. Objects mirror each
other, light bounces between them and carries their colours, glass and liquids bend and reflect what is around them, and area lights cast soft shadows. A frame takes a
second or more.

- **Pointing the pack at Blender**: a Blender installed with the official installer is found automatically, on any drive (on macOS, in Applications). For one
  from an archive or a store, put `blender` on PATH, or set the environment variable `C2V_BLENDER` to the Blender executable before you start ComfyUI.
- **One scene**: set `engine` on the 3D Scene node to `blender`. `samples` sets the quality: more samples give a cleaner picture and take longer.
- **The whole film**: work with the fast engine, and set `engine_3d` on **Render Composition** to `blender` for the final render. Every 3D scene of the film is then drawn by
  Blender, and the scene nodes keep their own settings. **Render Frames** has the same input for a look beforehand.
- **Quick changes afterwards**: finished 3D frames are kept as light, so a new title, sound or 2D layer, another tone mapping or another setting of Lens and Film renders
  in the time of a 2D film. The frames of finished films that Blender drew are in `ComfyUI/output/code2video/<film>/shots/`, a folder for every shot and a version
  for every change of its picture; they stay until you delete them.
- **Light and glass**: a lamp can gather a bright patch behind glass (`caustics`), light only the objects you name (`only`), and a window frame or blinds can throw their
  shadow without being in the picture (`seen_by_camera`). `bounces` keeps stacked glass clear, `clamp` takes out stray white dots.
- **Fog, haze and smoke**: volumes in your `.blend` and OpenVDB files are lit by the lamps and the surroundings of the scene and dim what is behind them, the sky too. `volume_bounces` sets how far light
  goes on inside them, `noise_threshold` how clean they are drawn. The light of the volumes is kept beside every frame as a layer of its own, so a script can regrade the haze of a finished shot.
- **Surfaces for close-ups**: light that glows through skin or wax (`subsurface`), real relief (`displacement`), and signs of use on any object: worn edges, dust, fingerprints and
  scratches, uneven gloss.
- **Your `.blend` files**: 3D Model takes them like GLB files, with named parts and baked animation. With Blender as the engine they keep their own materials and modifiers; camera and
  lights come from the 3D Scene.
- **What moves inside a file**: baked cloth, soft bodies, liquids, smoke, rigid bodies and simulation nodes, geometry nodes that follow the scene time, and keyframes on modifiers
  and materials play in the film. The speed, offset and loop of the 3D Model apply to them. The fast engines draw the same shapes; smoke and other volumes are drawn by Blender.
- **Files from other 3D programs**: 3D Model opens Alembic (`.abc`), USD (`.usd`, `.usda`, `.usdc`, `.usdz`) and OpenVDB (`.vdb`) through the Blender on your computer. For a
  numbered VDB sequence choose its first file.

## Use your own agent

Tell an AI agent what film you want and it makes it: titles, lower thirds, charts, captions, promos, long films. The pack
serves an MCP endpoint inside ComfyUI with ten tools: a guide to the craft and the nodes, writing and changing films, building 3D models
with scripts in Blender, checks, frames to look at, rendering and delivery.

**Claude Code in the ComfyUI folder.** When ComfyUI starts with the pack for the first time, the pack writes a `.mcp.json` with
its address into the ComfyUI folder. Open a new Claude Code session there, approve the server `code2video` when it asks, and
say what you want: "a 6 second lower third for Ada Moreau, marine biologist, over clip.mp4". A `.mcp.json` that is already there
keeps its entries; use the command below then. After you remove the pack, its entry `code2video` stays in `.mcp.json`: delete it
by hand.

**Files outside the pack's folder.** In the ComfyUI folder the pack also writes these, and they stay when you remove it:

| Where | What |
|---|---|
| `input/c2v_*` | the pictures, clips, sounds and models of the examples you opened |
| `input/code2video/<film>/models/` | the `.blend` models your agent built for a film |
| `input/code2video/assets/` | published versions of models that several scenes or films use |
| `output/code2video/` | rendered videos, and the delivered films with their workflows |
| `user/default/code2video/` | the films your agent works on, and the note that `.mcp.json` was written |
| `user/default/workflows/Code2Video/` | the workflows of delivered films |
| `user/__code2video/` | caches: converted 3D models (`models/`, up to 10 GB; the size is in Settings > Code2Video > 3D applications), finished Code Layers, render records, transcripts, unpacked fonts, compiled beat tracking code |
| `temp/code2video/` | media and previews of the running session; ComfyUI empties `temp` when it starts |

**Claude Code in any folder**, once per computer:

```
claude mcp add --transport http --scope user code2video http://127.0.0.1:8188/api/code2video/mcp
```

**Codex**:

```
codex mcp add code2video --url http://127.0.0.1:8188/api/code2video/mcp
```

Codex asks before `c2v_film`, which can replace a film. To allow it for good, as `codex exec` needs, add to
`~/.codex/config.toml`:

```toml
[mcp_servers.code2video.tools.c2v_film]
approval_mode = "approve"
```

**Other clients** take the address in their own settings, usually as:

```json
{"mcpServers": {"code2video": {"type": "http", "url": "http://127.0.0.1:8188/api/code2video/mcp"}}}
```

ComfyUI has to be running, and the tools appear in the next session you open. The address is in ComfyUI's log at start
(`[Code2Video] agent endpoint: ...`); if you start ComfyUI on another port, use that one.

- **3D models**: with Blender on the same computer, the agent writes scripts that build the geometry, materials and animation of a 3D scene, and the
  pack runs them in the background and keeps the `.blend` files and every version of the scripts with the film. A character, set or prop can be
  published as a numbered version that other scenes, films and apps use. The switch is in ComfyUI's Settings under
  **Code2Video > 3D applications**; it is on.
- **Your files**: put clips, pictures and sound into ComfyUI's `input` folder and name them to the agent.
- **The result**: the video is in ComfyUI's output folder under `code2video/<film>/` as `<title>_v1.mp4`. The workflow opens in a new
  tab of your ComfyUI page with the same title, built from named parts: each card, chart or scene is one subgraph node, and its **Enter subgraph** button shows what it is
  made of. The words and colours are in the form on its Composition Params node; it is
  also in the Workflows list under `Code2Video`. Videos you render from it yourself have the title too.
- **Work on it together**: keep the ComfyUI page open. Change the film there by hand, then ask the agent for the next change: it reads the
  page first and keeps what you did, inside the subgraphs too. Its own changes appear in the same tab, and Ctrl+Z takes one back.
- **Continue from your own canvas**: open any Code2Video workflow, a template or your own, and say "continue with the workflow on my canvas".
  With several ComfyUI pages open, the agent uses the one you clicked last.
- **Changes**: ask in the same session or on another day. Each delivery is a new version (`_v2`, `_v3`), and in a long film only the
  changed sections are rendered again. A workflow you saved in the editor stays as you saved it; the next one is written beside
  it as `<title> (2)`. When the agent built the film with a script, the script is kept with the film and lies beside each delivered video
  as `<title>_v1.py`.
- **Tidying up**: the agent can take away the test films it made in its session, and films of a session that has ended once nobody has worked on them for an hour.
  Delivered videos stay.

An agent that reads skills finds the same guide in `skills/code2video/`.

## How to ask

In your own agent, ComfyTV, ComfyArt and ComfyReel, the agent makes the film with Code2Video when your request fits one of these:

- It says "code", "Code2Video" or "c2v", in any language: "make a 10 second opener with code".
- It needs what a video generation model cannot give: exact words, numbers and layout, charts from your data, motion on the beat of a track or on spoken words, motion graphics and animated titles over your own footage, or a film whose texts, colours and numbers you change later and render again.
- It is a 3D shot built from models and code (a product, a mechanism, a set with several cameras), drawn in real time or path traced by Blender Cycles.
- It asks for an effect that comes with Code2Video, such as type that animates letter by letter or shapes that melt into one another.

Other requests, such as "a video of a cat on the beach", may go to a video generation model. Add "with Code2Video" to choose it yourself.

## In ComfyTV

With [ComfyTV](https://github.com/jtydhr88/ComfyTV) installed, its bot has the pack's tools. Select a shot and ask for "a lower third: Ada Moreau, marine biologist": the film appears as a stage
card connected to the shot. Change it on the card, or tell the bot what to change. **Expand to nodes** on the card opens the whole workflow.

## In ComfyArt

With [ComfyArt](https://github.com/jtydhr88/ComfyArt) installed, its generator menu has **Motion Graphics**: describe a film to the Agent.
The film is a video card on the canvas. **Edit content** changes its texts and colours with a live preview and puts the result in a new card
beside it; the Agent changes everything else.

## In ComfyReel

With [ComfyReel](https://github.com/jtydhr88/ComfyReel) installed, its add menu has **Motion**: describe a piece to the
Agent and it lands in the node. Texts and colours change in a form on the node, and names come from a linked script. Transparent films, such as lower thirds, captions
and callouts, lie on a motion track over the shots of a smart edit.

## Tips

- **Smooth gradients**: Render Composition's `quality` is, from lowest to highest, `draft`, `final` or `high`. `high` dithers the colour conversion, so large gradients and
  soft glows stay smooth instead of showing bands; the files are about five times larger than `final`.
- **Masters for festivals, grading and sound work**: set `master` on **Render Composition** to `prores` for a 10-bit ProRes 422 HQ `.mov` with 24-bit sound
  (ProRes 4444 with alpha for a transparent film), or to `png` for numbered 16-bit pictures and a 24-bit WAV. They are saved beside the video, with the
  captions as a `.vtt` file.
- **Small changes render faster**: change a title and run again, and the Code Layers you left alone are taken from the
  previous render, also after a restart. Their pictures are in `ComfyUI/user/__code2video/layers/`, which takes up to a twentieth of the
  free disk space (at least 4 GB): the layers used longest ago go first, each with all its pictures.
- **Speed**: the native renderer draws a 1080p frame of a typical title in about 8 ms (Chrome: 30-90 ms). A 3D layer
  adds 5-10 ms at 1080p.
- **Lottie**: the native renderer draws Lottie files with ThorVG, including masks, mattes, precomps, gradients, text
  with system or embedded fonts, images and 3D layers (turned without perspective). Text on a path, text baseline shift
  and right-to-left or complex-script text in a Lottie file are drawn by Chrome: Check Composition names the feature,
  and the render nodes send such a composition to Chrome. Expressions in Lottie files stay off on both backends, so a
  Lottie looks the same on either.
- **Video with alpha**: Video Layer keeps the alpha channel of ProRes 4444 `.mov`, VP8 / VP9 `.webm` with alpha and
  PNG or Animation `.mov` files, so elements rendered in After Effects or Blender sit over your other layers. A
  numbered RGBA PNG sequence plays directly: set `src` to `folder/frame_%04d.png` and `fps`.
- **Code Layer**: write `function renderAt(t, params)` in JavaScript and draw on a 2D canvas, for free-form or
  procedural pictures. Put colours, words and amounts in `params`: they are ordinary values on the node, `keys:`
  values animate, and Composition Params can drive them. The bundled fonts work by name, and images connected to the
  node are `assets[0]`, `assets[1]`, ... for `drawImage`. Code that uses three.js, WebGL or an HTML document renders in
  Chrome.
- **Workflows from other people**: Code Layer scripts run in a sandbox with a time and a memory limit; they reach neither
  your files nor the network. GLSL written in a Shader Layer or Custom Effect sees only its textures and values, and runs
  on the graphics card, which has no time limit.
- **Fonts**: Inter, Bebas Neue, JetBrains Mono, EB Garamond (serif), Nunito (rounded), Montserrat (wide), Kaushan
  Script (brush script), Noto Sans SC (CJK), Noto Serif SC (CJK serif, Song style) and Long Cang (Chinese handwriting) come with the pack and look the
  same on every machine. Upload your own font files (.ttf, .otf, .woff, .woff2) with the button on the `font` input, or put them in ComfyUI's
  `input` folder or `input/fonts`; they appear in its list as `input:...` and render the same on both backends; any installed font works by name in
  `font_css`.
- **3D shadows**: skinned, morphed and cut-out objects cast exact ray-traced shadows; double-sided objects cast from
  both sides, as in three.js. Shadows of skinned and morphed models are computed with PyTorch and need its CUDA build:
  on another PyTorch a frame takes seconds; with `ray_traced_shadows` off, the 3D Scene node draws them in the bind
  pose at full speed.
  The 3D Scene node's `engine: raycast` draws a whole scene with ComfyUI's own ray caster, to match Load 3D's Render Mesh.
- **Memory**: a render keeps at most 512 MB of decoded media and 256 MB of finished layers.

## Licence

GPL-3.0. Third-party code, fonts and shaders: `THIRD_PARTY.md` and `licenses/`. Sample media, including
the machine-generated pictures, clips and sound: `licenses/sample-media.md`.
