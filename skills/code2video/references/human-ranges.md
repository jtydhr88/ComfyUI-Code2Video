# Measured human pieces, by category

Read this only when the request is itself for one of the kinds below; then the brief may name it as `category`, and `c2v_check` and `c2v_render` compare the film with
the pieces of that kind. A request that asks for something outside a range is right, and a film of any other kind has nothing here to be measured against.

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

The values the tools compare with are in the pack, `code2video/agent/review.py` (up to a minute) and `code2video/agent/longform.py` (5 minutes and more).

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

## Five minutes and more

| Kind (films) | Hard cuts / min | Time with visible change | Longest still | Time in stills over 1.5 s | English narration |
|---|---|---|---|---|---|
| explainer (10) | 0.05 - 10.5 | 0.10 - 0.98 | up to 25.8 s | 0.01 - 0.68 | 152 - 223 words / min (7 films) |
| data (6) | 0 - 5.8 | 0.15 - 0.81 | up to 34.6 s | 0.11 - 0.81 | too few films |

Cuts and shares of the running time are compared from 5 minutes on, the longest still
in every film longer than the figure in the table, the narration at any length.

What recurs in 27 films of 6.4 to 66 minutes (explainers, data documentaries, map histories, tours of a program), counted on 48 frames of each film, so the numbers of returns
are approximate. No tool compares these.

| Seen | Films | How much |
|---|---|---|
| One object that comes back and has changed | 6 | 3 to about 20 returns in a film: about 20 in one of 21 minutes, about 15 in one of 19, 7 in one of 8.5 |
| One large picture under a moving camera | 3 | 0 - 0.4 hard cuts a minute over 18.5 to 24 minutes, longest still 27 - 38 s |
| A layer on screen the whole time (a name, a date, a year, a time line) | 10 | - |
| Chapters announced by a name, a number or a list | 7 | - |

## Reading the comparison

`human_pieces` has the measures that were compared, `outside_what_human_pieces_do` those of the film that lie beyond every human piece of the kind,
`not_compared` the rest with the reason, `category_for_this_length` which kinds have pieces as long as the film. A measure outside is a question to put to
the request: did it ask for that? When it did, leave it.
