# Motion: values over time

Everything that moves is a value over time put on a property. A preset does it for an entrance or an exit; Keyframes, Spring, Oscillator, Audio
Feature and Anchor make values; Animate puts a value on a property; Value Math combines values; Time Remap changes the clock itself.

## Entrances and exits

- `C2V_Enter` plays at the layer's start, `C2V_Exit` ends at the layer's end. Presets: fade, slideUp / Down / Left / Right (a short way, with a fade),
  scale (from 60 % of the size), pop (springs out of nothing), blurIn, morph, typewriter (text), draw (outlines), wipeRight / Left / Up / Down.
- `duration` is the preset's length in seconds; `delay` of Enter waits after the layer's start. `easing` `auto` is the preset's own, for most of
  them easeOutCubic in and easeInCubic out.
- How far a slide goes is fixed by the preset. For another distance animate `x` or `y` with Keyframes.
- Exit counts back from the layer's end: its own `duration`, or the end of the Group, scene or film it is in.

## Keyframes

- `C2V_Keyframes` `keys`: one per line, `time: value [easing]`, time from the layer start; values numbers, `[x, y]`,
  colours, JSON. Wire into `C2V_Animate` (`property` = x, y, scale (a number or `[sx, sy]`), rotation, opacity, rotation_x,
  rotation_y, or `params.<input>` for an input of the node that makes the layer or 3D object: `params.trim_end`, `params.stroke_width`,
  `params.position_x` of a 3D Camera). `c2v_nodes` lists them for each node under `animate`.
- Motion on the music: `times` linked to Beat Grid `beats`, `time_unit` `beats`, and the keys count beats of the track
  (`4: 0.15`, `4.5: 0.33 easeInQuad`, `5: 0.39`), fractions between them. The keys hit the beats wherever the layer
  starts, also inside a Group, a Sequence shot or a part, and one node can drive several layers. With `time_unit` `seconds` the
  keys are one short pattern repeated at every time in `times`, counted from the layer's start.
- A key's easing shapes the segment that starts at that key (`0: 0 easeOutQuart` then `0.5: 1` eases the move from 0 to 0.5 s); keys without one use the node's `easing`.

## Easing: how a move spends its time

`c2v_nodes` names `["easings"]` lists them. The name has two parts.

| Part | What it does to the move |
|---|---|
| `easeIn...` | starts slowly and is fastest at the end: something set off, or leaving |
| `easeOut...` | is fastest at the start and comes to rest: something arriving |
| `easeInOut...` | does both: something that goes from one rest to another |
| `Sine`, `Quad`, `Cubic`, `Quart`, `Quint`, `Expo`, `Circ` | how strong the difference is, from hardly any to nearly a jump with a long settling |
| `Back`, `Elastic`, `Bounce` | goes past the target and returns, swings round it, or bounces off it |
| `linear` | constant speed: a turning wheel, a ticker, a clock hand, a crossfade |
| `hold` | stays at the value until the next key: a switch |

A key also takes `bezier(x1, y1, x2, y2)`, `steps(n)` and `spring(stiffness, damping, mass)`.

## Values that make themselves

- `C2V_Spring` goes from `from` to `to`, released at `start`, as a weight on a spring does. `damping` below 2 x sqrt(`stiffness`) overshoots, at
  that value it lands without; `targets` (`1.4: 0.6`, one per line) sends it to new values later, with the speed it has then.
- `C2V_Oscillator` repeats: `offset` + `amplitude` x wave, `frequency` times a second. `sine` and `triangle` go to and fro, `saw` runs round (a
  rotation: amplitude 180), `square` switches; `noise` and `wiggle` wander, the same on every render for the same `seed`.
- `C2V_AudioFeature` gives the loudness of a band of a sound (topic `speech-audio`), `C2V_Anchor` a place or size measured on another layer (topic
  `layout-colour`). Both go into the same inputs as Keyframes.

## Value Math: values from values

`C2V_ValueMath` does what expressions do in After Effects. `op` picks the operation; `a` and `b` take links, `a_value` and `b_value` are the numbers
used when nothing is linked.

| `op` | Gives | For example |
|---|---|---|
| `add`, `subtract`, `multiply` | a and b together | a planned move plus a wiggle; a flicker times a fade |
| `remap` | `in_min`..`in_max` turned into `out_min`..`out_max` | loudness 0..1 as the angle of a needle, -60..60 |
| `clamp` | a, kept between `min` and `max` | a value that must not leave its track |
| `delay` | a, `delay` seconds later | one thing following another |
| `loop` | the `period` seconds from `loop_start` again and again | one step of a walk, repeated |

Two dancers: the first crosses the floor on a planned way and sways, the second makes the same way 0.4 s later.

```json
{
  "way": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 0.15\n3.5: 0.8 easeInOutSine\n5: 0.7"}},
  "sway": {"class_type": "C2V_Oscillator", "inputs": {"wave": "wiggle", "amplitude": 0.02, "frequency": 0.7, "offset": 0, "seed": 5}},
  "way_1": {"class_type": "C2V_ValueMath", "inputs": {"op": "add", "a": ["way", 0], "b": ["sway", 0]}},
  "way_2": {"class_type": "C2V_ValueMath", "inputs": {"op": "delay", "a": ["way_1", 0], "delay": 0.4}},
  "ana": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "ellipse", "width": 0.05, "height": 0.3, "fill": "#ff3ea5"}},
  "ana_x": {"class_type": "C2V_Animate", "inputs": {"target": ["ana", 0], "property": "x", "value": ["way_1", 0]}},
  "ben": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "ellipse", "width": 0.05, "height": 0.3, "fill": "#3ec6ff"}},
  "ben_x": {"class_type": "C2V_Animate", "inputs": {"target": ["ben", 0], "property": "x", "value": ["way_2", 0]}},
  "ben_at": {"class_type": "C2V_Transform", "inputs": {"target": ["ben_x", 0], "y": 0.62}}
}
```

One value may drive any number of properties of any number of layers: link it to each Animate.

Effects, masks, the Repeater and the Echo take values on their own params: link the value to `values.value0` and write the param's name into
`value_params` (`"width"`; for several, in the order of the links, `"width, feather"`).

## Time Remap: the clock of a layer

`C2V_TimeRemap` changes how fast the content of a layer runs: a video, a Group, a Sequence, a Precomp. The layer's own Transform, Enter and Exit keep
their time.

- `speed` 0.5 plays at half speed and takes twice as long; `reverse` plays from the end; `offset` 12 shows the content from its 12th second on;
  `posterize` 8 lets it step eight times a second.
- `curve` (Keyframes: layer seconds to content seconds, `easing` linear) replaces `speed`, `reverse` and `offset`. `0: 1.5` holds one moment for good.
  With a curve the layer keeps the length it had: `duration` = the second of the curve's last key, or the layer is gone before the curve has ended.
- `duration` with `speed` 1 fits the whole content into that many seconds. `fit_duration` false keeps the layer's length as it is.

A clip of 4 s that runs, stands still for a second and runs on, 5 s in all:

```json
{
  "jump": {"class_type": "C2V_VideoLayer", "inputs": {"src": "input:high-jump.mp4", "duration": 4}},
  "clock": {"class_type": "C2V_Keyframes", "inputs": {"keys": "0: 0\n2: 2\n3: 2\n5: 4", "easing": "linear"}},
  "jump_held": {"class_type": "C2V_TimeRemap", "inputs": {"layer": ["jump", 0], "curve": ["clock", 0], "duration": 5}}
}
```

## Many layers from one, one after another

- `C2V_Stagger` takes several layers and starts each `interval` seconds after the one before; `order` forward / reverse / center / edges / random
  says who begins, `times` gives the starts as a list (beats), `preset` adds the same Enter to all.
- `C2V_Repeater` makes copies of one layer, moving ones and Groups too. `mode` `linear` steps by `x`, `y`; `radial` turns round `center_x`, `center_y`;
  `grid` fills `columns`, up to 20000 copies. `delay` runs each copy later, `rotation`, `scale` and `end_opacity` change from copy to copy, and `vary` gives a param a range
  over the copies: `[{"property": "opacity", "from": 1, "to": 0.3, "mode": "linear"}]`. Animate its `x` and `y` with
  `value_params` and the copies come together or spread.
- `C2V_TileSplit` cuts one layer into `columns` x `rows` tiles that fly in and make it whole; `vary` says where each comes from, `exit_at` sends them
  apart again. Place the tiles with a Transform after it.
- `C2V_Echo` draws the layer again at earlier moments, `time` -0.05 s apart, `count` times, each fainter by `decay`: a trail behind what moves.
- `C2V_MotionPath` moves a layer along an SVG `path` or through `points`, both in canvas fractions, at even speed. `easing` or a value on
  `progress` (0..1) sets the time, `auto_orient` turns the layer into the direction it goes.

The light of a drone on its way, with a trail:

```json
{
  "light": {"class_type": "C2V_ShapeLayer", "inputs": {"shape": "ellipse", "width": 0.02, "height": 0.036, "fill": "#ffffff"}},
  "light_way": {"class_type": "C2V_MotionPath", "inputs": {"layer": ["light", 0], "points": [[0.1, 0.8], [0.35, 0.3], [0.9, 0.55]], "easing": "easeInSine"}},
  "light_trail": {"class_type": "C2V_Echo", "inputs": {"layer": ["light_way", 0], "count": 14, "time": -0.03, "intensity": 0.7, "decay": 0.82}}
}
```

## Camera and motion blur

- `C2V_Camera` over a Group moves the view: `preset` pushIn / pullOut / panLeft... / kenBurns / dollyZoom with `amount`, or values on `x_anim`, `y_anim`
  (the point of the content in the middle of the view), `zoom_anim` and `rotation`. `shake` with `shake_anim` is a hand or a hit. With `parallax` each child moves by the
  `depth` of its Transform: 0 with the camera, 1 half as much, below 0 more.
- Motion blur on fast movers: Transform `motion_blur` on the moving layer (or the group that moves) blurs only it, as
  After Effects' layer switch. `C2V_MotionBlur` sets the shutter (180 degrees, 8
  samples by default); with no layer switched on it blurs the whole frame (whip moves, camera pushes), several renders
  per frame.
