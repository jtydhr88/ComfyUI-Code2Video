# The plan: a table of the film in time

Before the first node, write the film as a table. A row is a stretch of time in which something new appears or changes; a column answers one question.

| Column | What it says |
|---|---|
| s | from second to second, on the film's clock (in a film of sections, on the section's) |
| New on screen | what appears, changes or leaves |
| Keeps moving or holds | what goes on during that time, and what stands still on purpose |
| Nodes or code | the node that makes it and the value that moves it; for a Code Layer the reason |

It is done when four things can be read off it: every text, file and time the request fixes has its place (topic `brief`); the seconds add up to the length
asked for, transitions included; a text stays as long as reading it takes (`c2v_check` counts 0.4 s + 0.3 s per word,
or 1 s for seven Chinese characters); and the last row says what the final frame shows. Everything the request leaves open, pace, colours, type, how
much moves, is yours to decide for this film. A film in 3D has a second table, a row per shot (topic `3d`, The shot table).

Three films from the examples as rows of such a table. `c2v_nodes` names `["example:Map Regions over Time"]` returns the whole film with its nodes.

**Map Regions over Time** (10 s): areas change colour while a road is drawn across them.

| s | New on screen | Keeps moving or holds | Nodes or code |
|---|---|---|---|
| 0-1 | the map in one colour, the year 1750 | holds | Regions Layer; Text Layer with keyframes on `params.text` |
| 1-3 | the first area turns red, the year changes with it | from 2 s the road draws, to 6 s | `steps` of the Regions Layer; Route Layer `draw_start`, `draw_duration` |

**3D Assembly with a Label** (4 s): a small car drives in, a bottle comes apart, a word stays on its cap.

| s | New on screen | Keeps moving or holds | Nodes or code |
|---|---|---|---|
| 0-1.5 | the car from the left | wheels turn; the bottle stands | 3D Group with keyframes on `x`, two wheels in it with their own `rotation` |
| 1.5-3 | the bottle's parts move away from each other | the car slows down | 3D Model, `explode` 0 to 0.9; a Text Layer on an Anchor to the part |

**Code Layer on a 2D Canvas** (4 s): loose threads knot into a ring.

| s | New on screen | Keeps moving or holds | Nodes or code |
|---|---|---|---|
| 0-1.8 | threads swing in from everywhere | each on a path of its own | code: every thread follows its own rule, in nodes each would need its own keyframes |
| 1.8-4 | the words below | the ring is closed and holds | Text Layer with Enter `slideUp`, so the words stay text |

`c2v_nodes` names `["examples"]` lists every example with the mechanism it shows; `search` finds the ones for a word. An example can be written with
`c2v_film` as a test film and looked at; its files come along.

## Nodes or code

Decide it per element, in the last column; `code-layer.md` has the questions to ask and what a Code Layer costs the person who will edit the film.

**What code draws well** are subjects with clear, separable parts: diagrams, interfaces, products, tools, maps, buildings,
machines, food, plants, type. A person told by a head and a body, an icon person or a group of them, is one of these. A realistic
person, a hand, a face or an animal is not: drawn from shapes or code it looks wrong at once. When the film needs such a
precise figure, take an existing 3D model (`C2V_3DModel` with a GLB file) or a supplied image or video (`media.md`), or
tell the moment through the object: the door closes, the page turns, the bicycle leans on the wall.
