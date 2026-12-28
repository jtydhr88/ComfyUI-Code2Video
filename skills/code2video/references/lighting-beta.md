# Beta: lighting a 3D scene

Beta: craft from books on film and CG lighting, put into the terms of the 3D Lights and the 3D Scene. It is for a 3D scene whose light the request leaves to you; a 2D film and light the
request dictates do without it. Topic `3d`, Light, says what the lamps and tools do; here are the questions that decide where lamps go. Where authors disagree their views
stand side by side: choose for this film and be able to say why.

## An order of work

1. **Say in one sentence how the subject should look** in this film, or in each shot where shots differ: hard or gentle, bright or dark, which side matters.
2. **Start from black**: `fill` 0, `env_intensity` 0, every lamp's `intensity` 0. Even light from all sides lifts the darkest places first and takes the form away with them (Birn); what the
   shadows need comes in step 4. One frame with only a medium `fill` first shows the surfaces themselves: what is too dark or too light there is a colour to change, not
   something to light away (Katatikarn).
3. **One lamp, the main one.** Its kind follows from how hard its shadow should be. It is right when the brightness changes across the form and nothing is at
   white yet, for every later lamp adds to it (`c2v_check` `scene` `light` tells the share of pixels at white). To choose its angle draw one moment with the lamp at several places round the subject and compare.
4. **The shadows**: a second, weaker lamp, a little `fill`, or nothing.
5. **The subject against what is behind it** (below): the background gets light of its own, or darkness of its own.
6. **Numbers, then pictures.** After a change `c2v_check` `scene` `light`, then `c2v_frames`; on the engine that draws the film.
7. **A reason for every lamp**: it models the form, separates, or fills (Burum). Put each at `intensity` 0 once and look: one whose absence you cannot find goes.

Two other orders are taught: main lamp, fill, bounce, sky, rim, one at a time (Katatikarn); or the surroundings first, to an even balance that the main lamp then breaks (Uesato), which starts
from `fill` and `env_preset` instead of black.

## Hard and soft

- No lamp is hard or soft by itself: the size of the source as the subject sees it decides. A large `rectArea` near the subject wraps round it, the same one far away is nearly as hard
  as a small lamp. `radius` is that size for the shadows of the other lamps.
- A soft source brought close gets softer, and its light falls off quickly behind the subject: the subject stands in a pool of light, the background goes dark.
- The fall with distance is a tool: a weak lamp close by lights the subject and little behind it, a strong one far away lights the whole depth evenly. Size and distance decide how deep
  the lit space is; `intensity` then sets how bright the subject is.
- Hard or soft is an open dispute among cinematographers. Hard light makes a clear statement, a shadow and texture (Hora); soft light forgives, and turns dull when nothing in it has
  contrast (Wexler, Zsigmond).

## Direction

- Front, side and back are angles to the camera, not properties of the lamp: another camera makes another light of it. With several shots, look at the light from every camera; a shot
  that needs its own is a scene of its own (topic `3d`, Shots).
- From the camera's side a lamp flattens the form; from the side it brings out relief and texture; from behind it draws the outline.
- A lamp exactly behind a CG object often shows nothing: raise it, bring it round towards the camera and make it large (Birn).
- Of several lamps one leads. Two that are equal in strength, distance and angle give two sets of shadows and no form (Lowell). `cast_shadow` off takes a second lamp's shadow away.

## How deep the shadows are

- Fill sets the mood; it is not there to wipe shadows out (Burum). A test: with the main lamp at 0 the picture should no longer be well lit; if it is, there is too much fill
  (Millerson).
- The less fill, the more the direction of the main lamp shows and the more dramatic the picture; the more fill, the brighter and flatter. The ratio in `scene` `light` tells which way a change went.
- `fill` reaches the background as much as the subject. A weak lamp close to the subject reaches the subject alone.
- A dark picture reads as dark when something in it is bright; with everything dim it reads as murky (Malkiewicz, Burum). Leaving out every bright thing, to
  oppress, is a choice too.

## Subject and background

They melt together where they are equally bright. Five ways to part them; the light from behind is one, and the one used out of habit:

1. brightness: dark against light, or light against dark;
2. a patch of light on the background behind the subject's shaded side;
3. colour: another colour of light on each; warm in front and cool behind is common, the reverse works too;
4. an outline from behind, where something in the scene can explain it;
5. light that shows in the air: `volume` of a spot, `fog` of the scene.

A background lit evenly looks small and flat; patches and dark places make it large and deep (Katatikarn). The eye goes to the bright spot alone in the dark, to the strongest
contrast between neighbours, to the saturated colour, to the sharp detail: see whether that is where the subject is.

## Surfaces and colour

- Relief and grain show in hard light that grazes the surface; a smooth sheen shows in a large soft source.
- Glossy surfaces, metal, glass and liquids are lit through what they mirror: `env_preset`, `environment`, a `rectArea`, and on Blender bright planes outside the frame. Where they face
  nothing they are black.
- White is what a lamp has until somebody decides; most real sources have a colour (Katatikarn). Warm and cool work when each has its own place; both at their extreme, or two lamps of one colour on
  one surface, turn the whole frame that colour.
- Under a pure red, green or blue light different colours look alike or go black: leave a little of the other two in it (Birn).

## Reading a lit frame

| Seen | Often comes from | Change |
|---|---|---|
| the lit side at white, no gradation left | a main lamp that is too strong or too near | lower it or move it away; `exposure` darkens everything alike and keeps the fault |
| the background an even grey | nothing lights it for itself | one of the five ways above |
| hardly a shadow on the subject | `fill`, surroundings or a second lamp nearly as strong as the first | less of it |
| lamps that do the same thing | one added for every idea | each to 0 in turn |
| a dark frame that is only murky | everything lowered together | one thing at normal brightness |
| an outline round everything, from nowhere | a lamp behind out of habit | another of the five ways |
