# Scenes and transitions

## Structure

- **Several scenes and 20 s or more: a section per scene** (`workflow`, Films of sections; `long-film`). Each scene is a Composition
  with its own render, core `ConcatenateVideo` joins them, and a change renders its own section. Two scenes that overlap in
  a transition share a section. The Sequence below is for shorter films and for the scenes inside one section.
- One scene = one `C2V_Group` with an explicit `duration`; its children's `start` / `duration` are relative to the
  group. Put the scene's background inside the group so transitions carry it.
- `C2V_Sequence` plays scenes in order (`scenes.scene0`, `scenes.scene1`, ...). A transition overlaps two scenes by
  its duration: total = sum of scene durations - sum of transition durations. Plan the arithmetic before you build:
  three scenes of 4.4 s with two 0.6 s transitions = 12.0 s.
- Per-seam choice: `transitions` = `[{"preset": "slideLeft", "duration": 0.5}, {"preset": "cut"}]` (one entry per seam)
  overrides `transition`.
- A slideshow from an IMAGE batch is one node: `C2V_BatchToLayers` with `mode` sequence, `image_duration`, `transition`,
  `transition_duration`, `easing` and `transition_params`, the last two as in the Sequence.
- Things that live across scenes (a clock, a frame, spoken words, a background texture, music) go in the
  Composition beside the Sequence, not inside a scene.

## What a transition does

The Sequence draws both scenes during the overlap and the transition mixes the two pictures. `transition_duration` is the overlap, `easing` how the change
runs through it, `transition_params` what this transition takes. In `transitions` an entry has `preset`, `duration`, `easing` and `params`.
In brackets are the params that change a transition most; `c2v_nodes` names `["wipeReveal"]` gives all of one, with defaults, ranges, units and directions.

| How the scenes change | Transitions |
|---|---|
| At once | `cut` |
| Through each other | `crossfade`, `dissolve` (the old one stays under the new), `fadeColor` (`color`, `color_phase` 0.4), `fadeGrayscale` (`intensity`), `overexposure` (`strength`), `colorPhase` (`from_step`, `to_step`), `morph` (`strength`), `dreamy`, `blurResolve` (`amount`) |
| Moving over | `slideLeft`, `slideRight`, `slideUp`, `slideDown` (a short way, with a fade), `directional` (one pushes the other out; `direction` `[1, 0]` moves both left, `[0, 1]` down), `leftRight`, `topBottom`, `bounce` (`bounces`), `whipPan` (`direction`, `blur`), `tangentMotionBlur`, `directionalWarp` (`direction`, `smoothness`) |
| By size | `zoom`, `simpleZoom` (`zoom_quickness`), `crossZoom` (`strength`), `zoomInOut`, `dreamyZoom` (`rotation`, `scale`), `zoomInCircles`, `crossWarp`, `squeeze` |
| Behind an edge that travels | `wipeReveal` (`angle`, `softness`, `edge_width`, `edge_color`), `scanReveal` (`angle`, `edge_glow`), `lightSweepReveal` (`angle`, `band_width`), `clockWipe` (`starting_angle`, `smoothness`), `spiralWipe` (`turns`), `wind` (`size`), `windowBlinds`, `bowTieHorizontal` |
| Out of a form that grows | `circleOpen` (`smoothness`, `opening`), `circleIris` and `rectangleIris` (close to a colour and open again), `diamondWipe`, `starWipe`, `heartWipe` (`center`), `pinwheel` (`speed`), `polkaDotsCurtain` (`dots`), `liquidBlob` (`color_a`, `color_b`), `undulatingBurnOut` |
| In pieces | `randomSquares` (`size`), `mosaic`, `gridFlip` (`size`), `gridTiles` (`columns`), `pixelize`, `hexagonalize`, `flyEye`, `shatter` (`center`, `shards`), `crosshatch` |
| As a thing in space | `cube`, `swap`, `doorway`, `bookFlip`, `cardSwipe` (`direction`), `paperFold` (`paper`) |
| As matter | `noiseDissolve`, `perlinDissolve` (`scale`, `seed`), `burnDissolve`, `burnThrough` (`burn_color`), `filmBurn`, `inkBleed` (`drops`, `seed`), `waterDrop` (`center`), `ripple`, `swirl` (`strength`, `radius`), `butterflyWaveScrawler`, `kaleidoscope`, `crazyParametricFun` |
| As a fault in the signal | `glitchResolve` (`intensity`), `glitchDisplace`, `glitchMemories`, `rgbSplitSnap` (`amount`) |

Two seams of one film: a cinema poster is pushed up by the next, which breaks like glass and shows a still of the film.

```json
{
  "thriller": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["thriller_ground", 0], "duration": 2}},
  "thriller_ground": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#6a00ff"}},
  "comedy": {"class_type": "C2V_Group", "inputs": {"layers.layer0": ["comedy_ground", 0], "duration": 2.5}},
  "comedy_ground": {"class_type": "C2V_BackgroundLayer", "inputs": {"fill": "#ffd400"}},
  "still": {"class_type": "C2V_ImageLayer", "inputs": {"src": "input:comedy-still.jpg", "fit": "cover", "duration": 6}},
  "week": {"class_type": "C2V_Sequence", "inputs": {"scenes.scene0": ["thriller", 0], "scenes.scene1": ["comedy", 0], "scenes.scene2": ["still", 0],
            "transition": "cut", "transition_duration": 0,
            "transitions": [{"preset": "directional", "duration": 0.7, "easing": "easeInOutQuad", "params": {"direction": [0, -1]}},
                            {"preset": "shatter", "duration": 1.6, "params": {"center": [0.3, 0.7], "shards": 5}}]}}
}
```

## A change of scene without a transition

- One thing goes on: a layer stands beside the Sequence, above both scenes, and moves from its place in the first to its place in the second while the
  scenes change under it.
- A form of the first scene grows until it fills the frame and is the ground of the second: `scale` keys on it, the next scene starts under the same colour.
- The camera leaves: one Group larger than the frame holds both places, and a `C2V_Camera` travels from one to the other.

## Looking at a seam

`c2v_frames` with `moves`, the first and last second of every seam, shows eight frames of each: what is on screen half way, and whether a frame is empty (topic `looking`).
