# Looking at a film: what the answers mean

Three tools look. `c2v_check` measures the film without rendering it, `c2v_frames` shows moments of it, `c2v_render` makes the video and checks the file. The
check finds faults that can be measured; whether the film says what it should, you see only in the pictures.

## Pictures

- **Every movement and every seam**: `c2v_frames` with `moves`, `[[3.1, 4.6], ...]`: eight frames of each, from its first second to its last. A move
  that is right at one moment can cut a corner, stop, or lose its subject at another. `strip` is eight frames over half a second round one time. At a seam: are both scenes there, is a frame empty, does the ground of the composition
  flash through.
- **Text over footage**: 8 or more `times` from the first to the last second it is up; the picture under it changes.
- **Where things touch, and small things**: `times` with `each` gives up to 3 moments at full size. Letters against an edge, a label at its point, hands, faces, the
  contact of an object with the ground.
- **The whole**: `n` moments spread evenly, to see the film as a row of pictures. The last frame belongs to it.

Write down what is wrong as time, place, problem, change. Then change it, and look at the same moments again.

**One part**: `c2v_check` and `c2v_frames` with `part` draw the section the part is in, on that section's clock, or the whole film when the part is
outside the sections. The check then tells the findings on the nodes of the part, on the 3D scenes it stands in and on the picture as a whole, and
every `error`. A look at one `part` or `section` goes on while others are changed and looked at, and `c2v_cancel` with `part` stops the work
on that part alone.

## Findings of `c2v_check`

`error`: the film cannot be drawn, or its size or length is not the one asked for. `warning`: a fault a viewer sees. `info`: a fact. A warning about something the request asks for stays; tell the user which
and why. The same finding on many layers is one entry: its place and time are those of the first, `also` names the others with the numbers that differ.
`still_there` lists what you were told before in this session and has not changed; `c2v_film` op `canvas` gives all of them in full again.

| Finding | What a viewer sees | Ways to fix it |
|---|---|---|
| `nothing enters, leaves or moves visibly after the first frame` | a still picture | give the film a change |
| `its plate shows empty from ...` | the box of a text or a callout stands without its words | let both come in together: an Enter on the layer moves box and text, a Text Animator only the text |
| `text runs off the canvas` | cut letters | `max_width` or `auto_fit`, a smaller size, another place |
| `fully readable for about ... s, reading it needs about ... s` | the text is gone before it is read | a longer stay, an earlier start, fewer words |
| `two texts overlap`, `is drawn over the text`, `its plate covers`, `a bar runs through the letters` | letters hidden by something | another place, another order of layers, one leaves before the other comes |
| `the text sits across the edge of the ...` | half the word on, half off a shape | all of it inside or outside |
| `contrast ...:1 against what is behind it` | letters that fade into the ground | another colour, or a ground behind the text (topic `speech-audio`) |
| `text too small to read` | nothing legible | a larger size |
| `no caption on screen ... while words are spoken` | a gap in the captions | `page_gap`, `linger`, the missing words |
| `value labels show their final numbers while the bars rise`, a label ahead of or behind its bar | a number that does not fit its mark | topic `numbers` |
| `frames ... hold almost nothing` | an empty picture between two scenes or at the end | if that is not meant, let the next thing arrive before the last one has left; an empty ending that is meant is `bare_end` in the brief |
| `not in the brief`, `changes the casing`, `is not on screen`, `readable ... the brief asks for`, a file not used, changed, drawn over or cut | something else than was asked for | the film, or the brief when it was read wrongly |
| `the film's sound: it is silent`, `this track is silent` | a film that seems to have no sound | `gain_db` of the Audio Track; `c2v_media` measures its file (topic `speech-audio`) |
| `the film's sound clips` | crackling at the loudest moments | a lower `gain_db`, or a file within full scale |
| `depth of field is on; the largest blur in view is ... px` | everything sharp | a larger `aperture` and `max_blur` of the 3D Camera, a focus plane farther from what should blur, or its `dof` off (topic `3d`, Shots) |
| `camera ... is connected and never shown` | a shot that is missing | a `hold` key with its number on the scene's `params.camera`, or take the camera out |
| `shadows are on and no lamp casts one` | objects without a shadow | a lamp whose kind casts one on this engine, with `cast_shadow` on in its 3D Lights (topic `3d`, Light) |
| an object floating, sunk, overhanging, two intersecting, the camera inside one | a scene that does not hold | topic `3d`, Placement |

## Numbers that describe

`looked_at` has `motion` (`events`: how often something new happens and `event_times`; `scenes`, `entrances`, `stills`: stretches without change, `max_gap`, `last_event`, `early_share`,
`camera`) and `measures` (`largest_text`, `longest_still`, `final_hold`...). They describe the film and ask for nothing. Hold them against your own
plan: a still where the plan has a movement is a mistake, a still where it has a pause is not.

`three_d` describes every 3D Scene: `engine`, `shots`, `lamps`, `fill`, `surroundings`, `motion_blur`; `[a, b]` is a range over time (topic `3d`, Shots and Light, reads them).

## After the render

`checks` of `c2v_render` measures the file: duration, size, frames, black or frozen stretches, the loudness of its sound, `flicker_s`
and `jumps_s`. `flicker_s` lists `[start, end, level]` where a 3D Scene drawn by `blender` is on screen and noise changes from frame to frame in still parts:
`level` is the size of the noise in steps of brightness out of 255. `jumps_s` lists single wrong frames, unlike the frames before and after them, which match
each other: look at them with `c2v_frames` `strip`. `c2v_deliver` refuses while `problems` stand there; when the request asks for exactly that,
a long hold or a black opening, `accept` with its words. The sheet of 16 frames is the last look before the user sees the film.

## When something does not work

| Symptom | Cause | Fix |
|---|---|---|
| `required input ... is missing` | a required input not set | take the snippet from `c2v_nodes` and fill every required input |
| `... is not an option` | an option that does not exist | copy the exact name from the finding or from `c2v_nodes` (case matters) |
| `is outside the picture all the time` / `times as wide` in check | pixels where a fraction of the canvas belongs, or a position beyond the edge | sizes and positions are fractions: `C2V_TextLayer` `size` 0.08, `C2V_Transform` `x` 0 to 1 |
| `is ... but` an amount `is 0` in check | an outline style or colour without a thickness | `C2V_ShapeLayer` and `C2V_TextLayer` `stroke_width`, about 0.004 |
| `unknown field` / `unknown param` in check | a param name from another node or another tool's vocabulary | look the node up with `c2v_nodes` |
| `node X ... failed: ... not valid JSON` | a JSON string input (fill, data, params, transitions) is malformed | write the input as an object instead of a string |
| A layer never shows | its `start` is past its parent's end, or a Group / scene has no duration and ends at 0, or it sits below an opaque background | check the layer order (layer0 is the bottom) and times relative to the parent |
| Sequence is shorter than expected | transitions overlap scenes | total = sum(scenes) - sum(transitions) |
| Everything starts at once | no delays | `delay` on Enter, layer `start`, `C2V_Stagger`, or a Text Animator |
| `film ... is at rev 4, not 3` | the film changed since you read it | `c2v_film` op `get`, then send your change with that `rev` |
| A page error in `c2v_frames` | a shader or effect failed in the browser | read the error text; fix GLSL; remove the effect to confirm |
| Render fails with a determinism error | a layer draws differently when seeked backwards (shaders reading previous frames, random without seed) | use the seed inputs; derive everything from time |

When you lose track of the graph, read it back: `c2v_film` op `get` with the `section` or the `nodes` in question.
