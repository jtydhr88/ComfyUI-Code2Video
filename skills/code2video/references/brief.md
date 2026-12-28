# The brief: what the request fixes, as data

A request fixes some things and leaves the rest open. What it fixes, the film has exactly so: the words it dictates, the files it hands over, the times, the order, the
numbers, the size and the length. What it leaves open is yours to decide. The `brief` object writes the fixed part down, so that `c2v_check` can hold the
film to it; it says nothing about how the film looks or how lively it is.

## What counts as fixed

1. **Words.** Two cases. The request dictates them, in quotes or as a list of what is to stand on screen: they go into `copy` and appear verbatim, same
   words, same casing, same punctuation, nothing dropped, nothing beside them; splitting a sentence over several text layers is fine. Or it leaves the
   wording to you ("explain", "with labels", a subject and no text): the words are yours; leave `copy` out, or put the few dictated ones in and set `extra_text`.
   When you cannot tell which it is, dictated words stay as they are and what you add you tell the user.
2. **Files.** A file the request shows as evidence or as the thing itself, to be seen whole and unchanged (a document, a drawing under discussion, a picture
   somebody made), is `as_given`: no effect or mask on it, nothing drawn over it, not cut by the frame. Every other supplied file is material: crop it,
   grade it, draw over it as the film needs.
3. **Timing and order as asked.** A text the brief gives a window ("from 1 s to 6 s") is fully readable over the
   whole window; sections come in the brief's order, one after the other.
4. **Charts are the chart asked for.** "Bar chart" = bars on one baseline that a viewer can read values from:
   `C2V_ChartLayer` with the brief's labels and values, or bars drawn from shapes on one baseline with their values.
5. **Captions cover the speech.** When captions are asked, every spoken phrase has its caption on screen; no gaps
   between pages while someone speaks.
6. **Numbers in step.** A value label shows the value its bar or fill has reached: a Counter counting over the bar's
   grow time, or the final value only after the bar lands (`c2v_check` reports labels ahead of or behind their bars). A number next to a year or a name
   is that year's in every frame, also while it counts (topic `numbers`).

## The brief as data

Parse the request once into the `brief` object of `c2v_film`; it stays with the film, and `c2v_check` compares the piece with it and names each difference
("readable 2.4-7.3 s; the brief asks for 2-8 s", "the supplied x-ray.png is not used").
Write what the brief says, not what would be convenient: the check is only as honest as this object.

*"45 seconds, square, for the screen in our dentist's waiting room. Show our X-ray, whole. Three steps with these sentences: 'The old filling comes out.' 'The tooth is
cleaned.' 'The crown goes on.' The last one stays from 36 s to the end."*

```json
{
 "format": {"width": 1080, "height": 1080, "duration": 45},
 "copy": ["The old filling comes out.", "The tooth is cleaned.", "The crown goes on."],
 "media": [{"file": "x-ray.png", "as_given": true}],
 "timing": [{"text": "The crown goes on.", "from": 36, "to": 45}],
 "sections": [{"name": "filling", "copy": ["The old filling comes out."], "media": ["x-ray.png"]},
              {"name": "cleaning", "copy": ["The tooth is cleaned."]},
              {"name": "crown", "copy": ["The crown goes on."]}]
}
```

*"Something short about why ice floats, for my class."* fixes no word and no file: `{}` with a `format` if a size was named.

Leave a key out when the request says nothing about it.

| Key | What to put |
|---|---|
| `format` | size, fps, duration as asked |
| `copy` | every text the brief wants on screen, verbatim. With it, a text that is in neither `copy`, `allow` nor the chart data is reported |
| `allow` | other strings the brief implies on screen: labels, units, a name it uses |
| `extra_text` | `true` when words of your own may stand beside the dictated ones; `copy` is still held verbatim |
| `media` | supplied files: `{"file", "as_given"}`. Each is checked for being used; one with `as_given` `true` also for being whole and unchanged |
| `timing` | `{"text", "from", "to"}` for every time window the brief gives |
| `sections` | ordered scenes: the copy and media that belong to each |
| `chart` | `{"type", "labels", "values"}` exactly as given |
| `code_layers` | the number of layers that may be drawn by code, when the brief limits them |
| `captions` | `{"words": "input:words.json"}` when captions are asked: a JSON file `[{"text", "start", "end"}]` in the input folder, or that list itself |
| `bare_end` | `true` when the film is meant to end on an empty or nearly empty frame |
| `category` | only when the request is itself for one of the kinds in topic `human-ranges`: it adds a comparison with the measured human pieces of that kind |
