# Measured human pieces, by category

Read this only when the request is itself for one of the kinds below; then the brief may name it as `category`, and `c2v_check` and `c2v_render` compare the film with
the pieces of that kind. A request that asks for something outside a range is right, and a film of any other kind has nothing here to be measured against.
Features have a section too, without a `category`: it is there to read beside the film's own table of scenes and shots.

These are descriptions of finished films, with their smallest and largest values. Pieces of one kind differ widely; none of the numbers is a target.

## What was measured

| `category` | Kind | Pieces | Their length |
|---|---|---|---|
| `title` | title | 11 | 5-30 s |
| `lower-third` | lower third / callout | 4 | 4-12 s |
| `chart` | chart; a short piece about numbers | 9 | 5-43 s |
| `kinetic` | kinetic type | 7 | 3.5-16 s |
| `promo` | promo | 11 | 12-21 s |
| `captions` | captions | 5 | 8-15 s |
| `explainer` | long explainer | 10 | 8.5-21 minutes |
| `data` | long data documentary | 6 | 6.4-24 minutes |
| `3d-short` | 3D short | 15 | 0.8-12.3 minutes |

The values the tools compare with are in the pack, `code2video/agent/review.py` (up to a minute) and `code2video/agent/longform.py` (the last three).

## Up to a minute: change, stillness, cuts

Measured from 47 pieces (frames at 10 fps; a visible change = at least 0.5 % of the pixels change clearly between
0.1 s steps).

| Kind (n) | Share of time with visible change: median (min-max) | Longest still stretch: median (max) | Hold after the last change: median (max) | Hard cuts or full wipes per 10 s: median (max) |
|---|---|---|---|---|
| title (11) | 0.71 (0.28-0.98) | 1.5 s (4.4 s) | 0.3 s (4.4 s) | 0.8 (26.7) |
| lower third / callout (4) | 0.51 (0-1.0) | 2.3 s (11.8 s) | 0 s (11.8 s) | 0 (0) |
| chart (9) | 0.67 (0.01-0.96) | 1.6 s (10.8 s) | 1.6 s (10.8 s) | 0 (6) |
| kinetic type (7) | 0.95 (0.50-0.99) | 0.4 s (1.6 s) | 0 s (1.6 s) | 0 (5.6) |
| promo (11) | 0.88 (0.11-1.0) | 0.7 s (6.1 s) | 0 s (3.4 s) | 2.7 (5) |
| captions (5) | 0.86 (0.15-1.0) | 0.2 s (1.2 s) | 0 s (0.6 s) | 0 (4.7) |

## Up to a minute: type size and colour

Largest text in each piece, as a share of the frame height (measured by OCR on the same 47 pieces and
converted to the size `c2v_check` reports; approximate, about ±30 %).

| Kind (n) | Largest text: min - max | Median |
|---|---|---|
| title (11) | 4.5 % - full frame | 13 % |
| lower third / callout (4) | 1.4 - 7 % | 2.6 % |
| chart (9) | 2 - 25 % | 5 % |
| kinetic type (7) | 4 - 56 % | 7 % (single words far larger) |
| promo (11) | 1.2 - 36 % | 5 % |
| captions (5) | 3 - 19 % | 5 % |

Median saturation, 0-1: titles 0.06, kinetic type 0.21, promos 0.22, captions 0.40.

The smallest text in 59 human pieces, the long films included, is 0.84 % of the frame's shorter side (9 px at 1920x1080): a label in a tilted
website page. The smallest chart legends, source lines and country labels are 0.95 - 1.15 %. This one holds for every film: `c2v_film`, `c2v_check` and
Check Composition warn about any text below 0.84 %.

## Five minutes and more, and 3D shorts

| Kind (films) | Hard cuts / min | Time with visible change | Longest still | Time in stills over 1.5 s | English narration |
|---|---|---|---|---|---|
| explainer (10) | 0 - 10.3 | 0.10 - 0.98 | up to 25.8 s | 0.01 - 0.68 | 152 - 223 words / min (7 films) |
| data (6) | 0 - 6.2 | 0.15 - 0.81 | up to 34.6 s | 0.11 - 0.81 | too few films |
| 3d-short (15) | 0 - 25.8 | 0.70 - 0.93 | up to 7.9 s | 0.00 - 0.17 | - |

Cuts and shares of the running time are compared from 5 minutes on, for a 3D short from 48 s on, the longest still
in every film longer than the figure in the table, the narration at any length.
The cuts are the hard cuts `c2v_render` counts, the same way in the human films and in yours; a dissolve, a fade or a flash is none, a whip pan can count as one:
in the 15 3D shorts it counted 1212 where their files have 1228.

What recurs in 27 films of 6.4 to 66 minutes (explainers, data documentaries, map histories, tours of a program), counted on 48 frames of each film, so the numbers of returns
are approximate. No tool compares these.

| Seen | Films | How much |
|---|---|---|
| One object that comes back and has changed | 6 | 3 to about 20 returns in a film: about 20 in one of 21 minutes, about 15 in one of 19, 7 in one of 8.5 |
| One large picture under a moving camera | 3 | 0 - 0.4 hard cuts a minute over 18.5 to 24 minutes, longest still 27 - 38 s |
| A layer on screen the whole time (a name, a date, a year, a time line) | 10 | - |
| Chapters announced by a name, a number or a list | 7 | - |

## 3D shorts

15 shorts of one studio, 2006 to 2023, without titles and credits; one of them has filmed actors in 3D sets. Lengths, lenses and camera heights
are read from the production files instead of estimated from the picture. Use them to see whether a film's shots lie where the shots of these films commonly lie; the tools
compare the row `3d-short` of the table above.

| Per shot | 5 % are below | A quarter is below | Median | A quarter is above | 5 % are above |
|---|---|---|---|---|---|
| Length of a shot (1282 shots) | 0.8 s | 1.6 s | 2.7 s | 4.4 s | 11.5 s |
| Lens, for a picture 36 mm wide (1278 shots) | 20 mm | 35 mm | 43 mm | 62 mm | 112 mm |
| The same lens as `fov` of a 3D Camera, 16:9 | 53 | 32 | 26 | 19 | 10 |
| Height of the camera (592 shots) | -0.5 | 0.4 | 0.7 | 0.9 | 4.5 |

Height of the camera is measured on the figure in the shot: 0 = the soles, 1 = the top of the head if it stood upright; a standing figure's eyes are at 0.95.
Counted are the shots in which the eyes of a figure on two legs are in the picture and the figure does not lie. Lens and height are those in the middle of the shot.
The two outer heights come from views from afar and from very small figures.

| Per film | Smallest | Median | Largest |
|---|---|---|---|
| Median length of its shots | 1.4 s | 3.0 s | 48.8 s |
| Changes of shot a minute | 0.0 | 14.3 | 27.8 |
| Median lens | 35 mm | 51 mm | 114 mm |

Three of the 15 are made of 1, 4 and 9 long shots.

How much changes and how much there is to see, measured on the picture of 7 of the films, 733 shots. A change is visible when at least 0.5 % of the pixels
change clearly between 0.1 s steps; a camera move counts as moving. Flat = no texture and no edge: an even surface, a smooth gradient, a background out of
focus, a black shadow. Edges are counted at 1920 px wide.

| Per shot | 5 % are below | Median | 5 % are above | Whole films |
|---|---|---|---|---|
| Share of time with visible change | 0.47 | 1.00 | 1.00 | 0.84 - 0.96 |
| Part of the picture that moves | 0.02 | 0.24 | 0.70 | 0.20 - 0.36 |
| Part of the picture that is flat | 0.01 | 0.27 | 0.67 | 0.12 - 0.45 |
| Pixels on an edge | 0.2 % | 1.4 % | 7.3 % | 1.2 % - 4.3 % |

These four tell amounts: a picture far busier, emptier or stiller than usual shows up in them. Plain and rich pictures both lie inside, so light, material,
modelling and staging are judged by looking at the frames (`looking`).

## The structure of features

20 whole films with actors, 1915 to 2002, 72 to 180 minutes long, without title and credit scenes. No tool compares these.

The cuts are the best checked column: on the 8 of these films that people have marked by hand, 98 % of the cuts most of them agree on are there, and 2 % of the
cuts here were marked by nobody. Where a scene begins and what happens in it was read by an agent, in some films more finely than in others: scenes, their
shots and their lengths are approximate, and so is the table of events.

| Per film | Smallest | Median | Largest |
|---|---|---|---|
| Average length of a shot | 2.8 s | 9.8 s | 16.3 s |
| Scenes | 25 | 43.5 | 136 |
| Median number of shots in a scene | 4 | 14.5 | 38 |
| Median length of a scene | 46 s | 129 s | 229 s |

18 of the 20 films have 25 to 59 scenes. Scenes of one film differ widely. Of all 967 scenes, half last 51 to 205 s and hold 4 to 25 shots; one in twenty is
shorter than 18 s, one in twenty longer than 376 s.

Share of a film's time, by what happens (read by an agent):

| What happens | Films that have it | Smallest | Median | Largest |
|---|---|---|---|---|
| People talk with each other | 20 | 5 % | 50 % | 94 % |
| Someone is on the way | 20 | 1 % | 11 % | 21 % |
| Someone is alone | 20 | 0 % | 4 % | 17 % |
| Someone watches or is watched | 20 | 1 % | 3 % | 12 % |
| One speaks to many | 16 | 0 % | 3 % | 12 % |
| A crowd | 15 | 0 % | 2 % | 26 % |
| Chase, fight, shooting, battle, armed threat | 16 | 0 % | 2 % | 28 % |
| The reader could not tell | 20 | 1 % | 7 % | 21 % |

## Decided without a number from here

There is no measured human figure for these, so the request and the film itself decide them:

- acts and sequences: their length, the scenes in one;
- features made after 2002, animated features and CG features: the two sections above describe the films they were measured on and do not carry over to these;
- sound, music and lighting;
- how finely the list of a place's regions is divided, how many frames of handle a shot keeps, how many rounds a film goes through, how many people work under one lead.

## Reading the comparison

`human_pieces` has the measures that were compared, `outside_what_human_pieces_do` those of the film that lie beyond every human piece of the kind,
`not_compared` the rest with the reason, `category_for_this_length` which kinds have pieces as long as the film. A measure outside is a question to put to
the request: did it ask for that? When it did, leave it.
