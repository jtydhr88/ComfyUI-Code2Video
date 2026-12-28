# The Python builder

For a film too large to type, when you have a shell. A short script named as the film, `radar.py`, writes the workflow file; `c2v_film` reads it.
Every node is a method without the `C2V_` prefix (`wf.TextLayer(...)`, `wf.ShapeLayer(...)`); `wf.node("<name>", ...)` makes the nodes whose name is
no Python name, the 3D ones, and those of ComfyUI and other packs. A call returns a node reference, and passing it as an input links it. `ref.Transform(...)`, `ref.Enter(...)`, `ref.animate("x", keys)` chain onto a layer. Inputs
are checked as you add them: a wrong input name, option, range or link type stops the script with the line number and the close
matches. `url` names the ComfyUI the film is for: the fonts and checkpoints the script may use are those of that ComfyUI, the
font files in its input folder included.

```python
from code2video.agent.build import Workflow

wf = Workflow(1080, 1080, fps=30, url="http://127.0.0.1:8188")
with wf.scope("s1_"), wf.part("Screen"):                # node ids s1_shape1, s1_repeater1, ...; one part on the canvas
    ring = wf.ShapeLayer(shape="ellipse", width=0.2, height=0.2, fill="", stroke_width=0.003, stroke_color="#ff8a00")
    rings = ring.Repeater(copies=4, x=0, y=0, scale=1.59)
    hand = wf.ShapeLayer(width=0.006, height=0.4, fill="#ff8a00").Transform(anchor_y=1)
    hand = hand.animate("rotation", [(0, 0, "linear"), (8, 720)])
wf.composition([rings, hand], duration=8, background="#101010")
wf.save("input:code2video/radar/workflow.json")  # sent to the input folder of that ComfyUI
```

`c2v_guide` without a topic gives the facts you need under `large_films_with_a_shell`: the `url`, the Python to run the script with and
the `PYTHONPATH` that finds the builder. Python is all it takes, `wf.save("input:...")` sends the file itself, from another computer too
(with a copy of the pack there). Then hand the file over: `c2v_film` op `write`, `src` `input:code2video/radar/workflow.json`.

**The script stays with the film.** `wf.save(...)` puts a copy of the script beside the workflow (`workflow.json.py`), and op `write`
takes it into the film's folder on the server, one file per version (`radar_rev3.py`); `c2v_deliver` puts it beside the video. Every
answer about the film names it under `script`: `file`, and `wrote_rev`, the `rev` it wrote. To change the film by script, in this session or
another, start from that file, run it, and `write` again with the film's `rev`. When the film's `rev` is higher than `wrote_rev`, changes
were made after the script ran: bring them into the script first (op `get`), or use op `edit`. The text of an `@file:` input is in the workflow.

`with wf.part("Screen"):` puts the nodes made inside into that part of the film (topic `workflow`, Parts); parts nest.

**3D**: the objects, the lights and the camera go into one list, the `objects` of a 3D Scene, which is a layer. `animate` works on them as on layers.

```python
post = wf.node("3DPrimitive", shape="cylinder", width=0.2, height=1.2, color="#8899aa", position_y=0.6, name="post")
vane = wf.node("3DPrimitive", shape="box", width=1.1, height=0.3, depth=0.04, color="#d0402b", position_y=1.3, name="vane")
vane = vane.animate("rotation_y", [(0, 0), (2, 140, "easeOutBack"), (5, 95)])
eye = wf.node("3DCamera", position_z=5, target_y=0.7).animate("params.position_x", [(0, -2), (5, 2)], "easeInOutSine")
yard = wf.node("3DScene", objects=[wf.node("3DGroup", objects=[post, vane], name="weathervane"), wf.node("3DLights", light="directional"), eye])
```

Helpers: `wf.keyframes([(t, v), (t, v, "easeOutCubic")])` (a Keyframes node), `wf.animate(layer, "params.trim_end",
keys, easing)`, where `keys` is such a list or the value another node makes (`wf.Spring(to=1)`, a Keyframes, an Audio Feature), `wf.group([...], layout="row")`, `wf.scene([...], duration=3)` and `wf.sequence([s1, s2],
transition="crossfade")`, `wf.composition([...], duration=...)`. Autogrow inputs take lists (`layers=[a, b]`); a second
output is `ref[1]` or `ref.out("name")`; core loaders are `wf.LoadImage(image="x.png")`, `wf.LoadAudio(audio=...)`; `_title="Your photo"` in any
call is the name the node has on the canvas.
String inputs may be `"@file:skyline.path"`: the text of that file beside the script, written into the workflow when it is saved.

**A film of sections** (topic `long-film`): one `wf.part` with a Composition and a render per section, `wf.film` joins them.

```python
film_layers = wf.group([...], duration=total)       # layers keyed in film seconds
renders, start = [], 0.0
for k, part in enumerate(PARTS):
    dur = wf.frames(part.seconds)                    # whole frames, so the joined film does not drift
    with wf.part(f"{k + 1} {part.title}"):         # one subgraph on the canvas
        seq = ...                                    # the section's scenes: a Sequence of Groups
        comp = wf.composition([seq, film_layers.TimeRemap(offset=start, fit_duration=False)], duration=dur)
        renders.append(wf.RenderComposition(composition=comp))
    start = round(start + dur, 6)
voice = wf.AudioTrack(src="narration.wav")
music = wf.AudioDuck(main=voice, ducked=wf.AudioTrack(src="bed.wav", loop=True, duration=start))
wf.film(renders, audio=wf.MixAudio(tracks=[voice, music], duration=start))   # ConcatenateVideo + SaveVideo
```

**Sections of thousands of nodes** are slow to check and render in ComfyUI and unreadable on the canvas. One
Composition per section; in it, hundreds of objects on their own paths are one `C2V_3DInstances` with keyframes on `params.list`
(`3d.md`; a globe of 216 tiles went from 3,833 nodes to 616), copies of one layer a Repeater, a crowd of dots
Particles, and a long computed track one Animate with the keyframes in its `value_json` instead of an Animate and a Keyframes node:
`layer.Animate(property="x", value_json="keys: 0: 0.2; 1.5: 0.8 easeOutCubic; 3: 0.5")`, `time: value [easing]` as in Keyframes; a key without an easing
runs linear to the next. For computed ones `value_json="keys: " + "; ".join(f"{t:.3f}: {v:.4f}" for t, v in track)`.
