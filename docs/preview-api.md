# Preview API

Routes the pack adds to ComfyUI's server for editors and previews: the composition an API prompt describes (without
queueing it), frames of it drawn by the native renderer (the renderer of Render
Composition), playback, the audio mix, thumbnails, and the catalogue of what the pack offers. A workflow never needs
them: it runs from the API prompt alone. The Composition node's preview and timeline are a client of these routes
(`src/core/previewClient.ts` and `src/vue/` in the repository).

All paths start with `/api/code2video`; the front end's `api.fetchApi` and `api.apiURL` add the `/api` themselves. JSON bodies are UTF-8 objects. Times are composition seconds; frame `f` is
`round(t * fps)`, clamped to `0 .. frames - 1`.

## Errors

Every error is JSON with an HTTP status. In `message` the errors of describe name nodes by their titles (`_meta.title` of the prompt):

```json
{"error": "not_covered", "message": "the native backend cannot draw this composition yet: ...", "layers": [...]}
```

| status | error | when |
|---|---|---|
| 400 | `bad_json`, `bad_request`, `bad_param`, `bad_format`, `bad_quality`, `bad_size`, `bad_solo`, `bad_composition`, `bad_values`, `bad_prompt`, `no_target`, `cycle`, `unknown_node`, `not_a_composition`, `too_many` | the request itself |
| 404 | `unknown_composition` | the id is not registered (evicted, or the server restarted): POST the composition again |
| 404 | `no_audio` | audio of a composition without sound |
| 409 | `superseded` | a newer request on the same `channel` replaced this one before it was drawn |
| 413 | `too_large`, `too_long` | over a limit (below) |
| 422 | `invalid` (+ `issues`) | the composition does not validate; `issues` is the validator's list `{level, path, message, fix}` |
| 422 | `nothing_yet` (+ `node`) | describe: nothing is wrong, a node is still empty: a Composition without a layer, a Captions Layer without words, a Lottie Layer without a file |
| 422 | `invalid_inputs` (+ `node_errors`) | describe: a pack node has inputs `/prompt` would reject (range, option) |
| 422 | `node_failed` (+ `node`, `class_type`, `stale`) | describe: a node raised; `stale` lists the nodes that were not run |
| 422 | `needs_run` (+ `node`, `class_type`, `stale`) | describe: a node has to have the real output of a node that runs with the workflow (Captions Layer after Transcribe); after a run the preview is there |
| 422 | `not_covered` (+ `layers`) | the native backend does not draw a kind in this composition; each item names the layer (`label`, `what`, `reason`) |
| 503 | `native_missing` | the native renderer's packages are not installed (`pip install -r requirements.txt`); describe, sessions, audio and the catalogue still work |

## Describe

`POST /api/code2video/describe`

```json
{"prompt": {"1": {"class_type": "C2V_TextLayer", "inputs": {...}}, ...}, "node": "20", "values": {}, "canvas": {}}
```

- `prompt`: the API-format workflow (what `/prompt` takes). Only the subgraph feeding `node` is looked at.
- `node` (optional): a node with a `COMPOSITION` or `LAYER` output, or a consumer (Render Composition, Render
  Frames, Render Layer, Check Composition, Composition to JSON: its composition input is used). Default: the
  composition input of the first consumer, else a Composition node nothing else uses.
- `canvas` (optional, for a `LAYER` node): `{width, height, fps, duration}` of the composition built around it
  (default 1920 x 1080, 30 fps, the layer's length or 5 s).
- `values` (optional): param values `{name: value}`, laid over the ones the workflow has. The values of a film are its
  Render Composition node's `param_values`; describe, the poster and the preview session show the film with them. That
  holds for every node on the way to the Render node: the Composition, a Motion Blur after it, a JSON export read back.
  A composition that reaches several Render nodes shows the values of the nearest one (of equally near ones the first in
  the prompt); a Render node named in `node` shows its own, and so does another consumer that has `param_values`. A name sets the first of `fields` with that
  name; `"<node>.<name>"` (a field's `node` and `name`) sets that one.

How it evaluates, without queueing a job:

1. ComfyUI's own input validation of the subgraph (as `/prompt`: FLOAT widgets become floats, ranges and options
   are checked). Errors on pack nodes stop with `invalid_inputs`; errors on other nodes are reported in
   `node_errors` and those nodes get placeholders.
2. Nodes in dependency order:
   - pack nodes run directly (they build descriptions; the ones no layer, object or track passes through, such as
     Image Layer, Audio Feature, Batch to Layers, use ComfyUI's cached output when it has one);
   - any node whose output ComfyUI already holds in its execution cache (the same input signature `/prompt`
     computes) uses that output: a generated image, a loaded video, anything that ran before;
   - core nodes that need no model run directly: the ones with only pictures, masks, video, sound, layers, cameras,
     curves and plain values going in and out, such as Primitive nodes, Load Image / Video / Audio, crops, scaling and
     masks;
   - Transcribe gives the words it found for the same speech before (kept in ComfyUI's system user folder);
   - every other node (samplers, model loaders, VAE decode, other packs, the render nodes) is **not run**. Its consumer
     gets a placeholder of the type it expects: IMAGE a grey checker sized from the first `width` / `height` inputs
     found upstream (an Empty Latent Image), else 512 x 512; VIDEO 2 s of it at 8 fps; AUDIO 2 s of silence; STRING
     `""`; numbers 0; MASK and other types: the input is left out. These nodes are listed in `stale`, the layers
     made from them have `"stale": true`, and nothing made from a placeholder is memoised: once the workflow has run,
     the next describe picks up the cached real output.
3. Results are memoised per node and input signature, so after the first call only the changed nodes run
   (title_intro: about 10 ms cold, 3-5 ms warm).

Limits: node expansion (nodes that return a subgraph) is refused; lazy inputs are evaluated eagerly; a node that
raises fails the describe (`node_failed`), or `needs_run` when it read a placeholder it cannot work with (Captions Layer with no words),
until the real output is cached. Describe has no effect on `/prompt` or on renders.

Response (`200`):

```json
{
  "id": "f7ff66f21ae330be3e44d250", "hash": "f7ff66f21ae330be3e44d250",
  "node": "20", "composition_node": "20",
  "composition": {"v": 1, "kind": "composition", "canvas": {...}, "layers": [...]},
  "width": 1280, "height": 720, "fps": 30.0, "frames": 120, "duration": 4.0,
  "valid": true, "issues": [], "findings": ["info: no audio; the 4s video is silent.", "info: the native backend draws every layer of this composition."],
  "native": {"available": true, "covered": true, "uncovered": [], "message": ""},
  "checks": [{"level": "info", "t": null, "where": "audio", "problem": "no audio; the 4s video is silent", "fix": ""}],
  "params": {"title": {"type": "string", "default": "Hello", "label": "Headline"}},
  "fields": [{"name": "title", "type": "string", "label": "Headline", "value": "Hello", "node": "8", "input": "params"}],
  "poster": {"t": 1.5, "url": "/api/code2video/preview/f7ff66f21ae330be3e44d250/frame?t=1.5"},
  "audio": false, "audio_tracks": [{"index": 0, "node": "7", "src": "sha256:...", "start": 0.0, "duration": null,
                                     "loop": false, "start_input": {"node": "7", "input": "start", "value": 0.0}}],
  "layers": [{"path": "5", "parent": null, "depth": 0, "kind": "text", "id": null, "name": null, "text": "Hello",
              "start": 0.9, "end": 4.0, "local_start": 0.9, "duration": null, "stale": false,
              "chain": [{"kind": "transform", "node": "16"}, {"kind": "enter", "node": "17"}],
              "source": {"node": "15", "class_type": "C2V_TextLayer", "derived_by": [],
                         "start": {"node": "15", "input": "start", "value": 0.9, "offset": 0.0},
                         "duration": {"node": "15", "input": "duration", "value": null, "auto": true, "scale": null}}}],
  "stale": [], "cached": [], "executed": ["1", "2"], "memo": [], "node_errors": {},
  "warnings": [], "limits": {...}
}
```

- `id` / `hash`: the content id (composition, values, media file sizes and times, renderer code). The same content
  gives the same id; when `valid` is true the composition is registered and frames can be asked for at once.
  `id` is `null` for an invalid composition.
- `layers[i].text`: the words a layer with a `text` param shows, composition params filled in.
- `composition` is exactly what Composition to JSON would output for the same prompt (tested on every example).
- `layers`: every layer, children and precomp contents included, in tree order; `path` is the layer's index path
  (`"2/0"` = first child of the third top-level layer), `start` / `end` absolute seconds as the renderers compute
  them, `local_start` the layer's own `start` field (relative to its parent).
- `findings`: Check Composition's look checks and native-backend notes, as text lines.
- `checks`: everything Check Composition finds, `[{level, t, where, problem, fix}]`: the validator's issues, script
  errors of Code Layers, the look checks and the native-backend notes. `level` is `error`, `warning` or `info`; `t` is
  the composition second it starts at, or `null`.
- `told`: the same findings for a person, in the same order, `[{level, node, title, input, text}]`: `title` is the node's title, `input` the
  input that holds the mistake, `text` a sentence with both. `node` is `null` and `title` `""` for findings about the whole film.
- `fields`: the film's params for a form, `[{name, type, label, labels?, options?, min?, max?, step?, value, node, input, part?}]`, with the
  value the film shows and the limits its declaration sets; `part` is the section of the form the field belongs to, the section of the film its
  node is in or else its top-level part, given in a film of sections and when the fields lie in several parts: those of the composition and of every composition nested in it. To show a new value, send it in `values` as
  `"<node>.<name>"`. To keep it in the workflow, write it into the JSON text in `prompt[node].inputs[input]`: `params` of
  Composition Params and `json` of JSON to Composition (the param's `default`), or, where the default is overridden,
  `values` of the Precomp or `param_values` of Render Composition (the name's value). A nested value that is itself made
  from an outer param (`{{title}}`) is listed as the outer param.
- `poster`: `{t, url}`, the second a thumbnail is taken at and that frame's URL. The film is drawn at a few moments: the
  first one with every text layer fully on screen (with texts that are never on screen together: with the most of them)
  is taken when its picture is filled at least half as much as the fullest, else the first moment filled nearly as much
  as the fullest. `null` for an invalid composition.

### Write-back mapping

`layers[i].source` says which node input to write to move or stretch a layer on a timeline:

- `source.node`: the node that made the layer.
- `source.start`: `{node, input, value, offset}`. The layer's `local_start` = `value + offset` (`offset` is not 0 when
  a node downstream, e.g. Stagger, shifts it; it stays the same when the input changes). To move the layer to local
  start `s`, write `s - offset` into `prompt[node].inputs[input]`. When the input is linked to a Primitive node, the
  mapping points at that node's `value`. `editable: false` (with `why`) when the value comes from another node's
  output (`linked`) or a sequence places the layer.
- `source.duration`: `{node, input, value, auto, scale}`; `auto` when the input is 0 or absent (the layer runs to its
  parent's end, or a video / precomp's own length); `scale` is output / input when a node downstream changes it.
- `source.derived_by`: nodes after `source.node` that changed the layer's timing.
- `chain[j].node`: the node that added chain entry j (Transform, Enter, Effect...): its inputs are the entry's params.
- `audio_tracks[k].start_input`: the same for an audio track's start.

Write the new value into the prompt, then call describe again: the layer has moved.

## Sessions

`POST /api/code2video/preview/session` with `{composition, values?}` or `{prompt, node?, values?, canvas?}` (the latter
runs describe first and answers like it). Answer: `{id, width, height, fps, frames, duration, audio, params, native,
warnings, limits, layers}` (`layers` without `source` for a plain composition).

`GET /api/code2video/preview/{id}`: the same for a registered id.

The server keeps the last 32 compositions (JSON only) and up to 4 warm renderer sessions (one per composition and
preview size), each closed after 120 s unused. A new session of a composition whose layers did not change reuses the
process-wide caches (decoded media, text layout, static layer images, GL programs). An unknown id answers 404
`unknown_composition`: POST the composition again (the id will be the same).

## Frames

`GET /api/code2video/preview/{id}/frame?...` (or `POST /api/code2video/preview/frame` with `{id | composition, values?,
...the same parameters...}`; the POST answer is `no-store`)

| param | default | meaning |
|---|---|---|
| `f` or `t` | `f=0` | frame index, or seconds |
| `w`, `h`, `scale`, `max_side` | `max_side=1280` | preview size, aspect kept, never larger than the canvas; `scale=1` = canvas size. The renderer draws at that size, the same picture as a full frame scaled down: sizes that are fractions of the canvas follow it, sizes in pixels (`fit: none`, what a Code Layer or a shader of your own draws) are scaled with it |
| `fmt` | `jpeg` | `jpeg`, `webp` or `png` |
| `q` | `80` | JPEG / WebP quality 1-100 |
| `alpha` | `0` | `1`: transparent background, straight alpha (needs `png` or `webp`) |
| `solo` | | index of one top-level layer to draw alone (its path, e.g. `3`); a nested layer: solo its top-level parent |
| `draft` | `0` | `1`: motion blur with 2 sub-frames instead of the composition's samples |
| `channel` | | scrubbing over HTTP: a request waiting for the renderer is dropped (409 `superseded`) when a newer one with the same channel arrives |
| `fallback` | | `chrome`: for a composition the native backend does not draw yet, draw this one frame with the Chrome backend (starts Chrome per request, 1-3 s; for stills, not for scrubbing; answer `no-store`) |

Answer: the image, with `X-C2V-Id`, `X-C2V-Frame`, `X-C2V-Time`, and for GET `ETag` plus `Cache-Control: public, max-age=31536000, immutable` (an id
names its content, so a frame URL never changes); `If-None-Match` gives 304. Encoded frames are also cached on the
server (256 MB).

A frame at `scale=1` is the frame Render Frames / Render Composition draw for that time (tested byte for byte against
Render Frames, through its IMAGE round trip).

```
curl -s -X POST http://127.0.0.1:8188/api/code2video/describe -H "Content-Type: application/json" \
     -d "{\"prompt\": $(cat examples/api/title_intro.json)}" | jq -r .id
curl -o f30.jpg "http://127.0.0.1:8188/api/code2video/preview/<id>/frame?f=30&max_side=720"
curl -o layer.png "http://127.0.0.1:8188/api/code2video/preview/<id>/frame?t=2&alpha=1&fmt=png&solo=4"
```

## Scrubbing and playback: WebSocket

`GET /api/code2video/preview/ws` (WebSocket). One connection per viewer; keep it open (a new TCP connection per frame
costs about 30 ms on Windows). Client messages are JSON text:

| op | fields | |
|---|---|---|
| `seek` | `id`, `f` or `t`, frame params as above, `seq` | draw one frame. Latest wins: seeks that arrive while a frame is being drawn replace each other, only the newest is drawn. Send one per pointer move. |
| `play` | `id`, `from` (s), `to` (s, default end), `rate` (1), `ahead` (s, default 0.5), `window` (3), frame params, `seq` | push frames in order at the composition fps |
| `ack` | `seq` | one per received play frame |
| `stop` | | stop playing (a `seek` or a new `play` also stops it) |

Server messages: binary frames `[uint32 big-endian header length][header JSON][image bytes]`, header
`{type: "frame", mode: "seek" | "play", seq, id, f, t, w, h, fmt, dropped?}`; text
`{type: "ended", seq, dropped}` when a play reaches `to`; text `{type: "error", seq, error, message, ...}`.

Scrubbing protocol: on each pointer move send `seek` with an increasing `seq`; show a frame only if its `seq` is
newer than the one on screen (an old seek can finish after a newer one was sent); show the nearest frame you have
until the new one arrives.

Playback: the server draws frames in order, at most `ahead` seconds before its clock (started at the `play`), two
frames in flight so the renderer never waits for encoding. Back-pressure: at most `window` frames unacknowledged.
Drop policy: when drawing falls behind the clock, the next frame drawn is the one for the clock's time and the ones
in between are skipped (counted in `dropped`); a late frame is still sent unless a newer one is already done. So a
composition that draws slower than its fps plays in time at a lower frame rate instead of slowing down. The client keeps the frames it got and shows, on each animation frame, the
newest one whose time is not after its clock. Use the audio element as the clock (`audio.currentTime`), so the
picture follows the sound; without audio, a `performance.now()` clock. On seek or pause, `stop` and seek.

Why a WebSocket: it carries frame numbers and acknowledgements, so the client can sync to audio and the server can
drop frames under back-pressure, in every browser.

## Audio

`GET /api/code2video/preview/{id}/audio?fmt=wav|opus`: the composition's mix, made by the render's mixer
(`code2video/render/audio.py`: tracks, video sound, gains, fades, ducking, limiter), 48 kHz stereo; WAV 16-bit or
Ogg Opus 128 kb/s. Served as a file with Range support, so an `<audio>` element can seek; cached by id. `start` /
`end` (seconds) give that range as WAV (at most 600 s). `track=k`: audio track k alone as it sounds (gain, fades,
loop), from the track's start, as WAV (the timeline draws each track's waveform from it). 404 `no_audio` when the
composition has no sound.

## Thumbnails

- `GET /api/code2video/preview/{id}/filmstrip?n=10&h=90&from=&to=&q=75`: `n` frames evenly over `[from, to]` side by
  side in one JPEG, each `h` px high; `X-C2V-Frames` lists the frame indices, `X-C2V-Thumb` the size of one.
- `GET /api/code2video/preview/{id}/sheet?times=0,1.5,3&cols=&thumb=320&h=90` (or `n`, `from`, `to`): a labelled
  contact sheet (what Render Frames shows).
- A single thumbnail or a layer thumbnail: the frame route with a small `h` / `max_side` (and `solo` + `alpha`).

Thumbnails are drawn in draft quality.

## Catalogue

`GET /api/code2video/catalogue[?nodes=1]`: what an editor can offer without loading node definitions: `presets` (effects
with their param specs, enter / exit presets and defaults, transitions, effect stacks, particle presets, easings,
shapes, blend modes, bundled fonts and the font choices, every kind), `transitions`, `particles`,
`enter_exit`, `effect_stacks` (the full preset data). `nodes=1` adds the node catalogue (the
same data as `docs/agent/catalogue.json`). The data comes from the same registry and preset files the agent
catalogue is generated from.

## A film from an app

`POST /api/code2video/films` `{"film": ..., "title": ..., "workflow": ..., "poster": ..., "fields": [...]}` gives the agent tools a film that an
app shows, so the agent can change it by name: with a known `film` it answers `{"film": <that name>}`, otherwise it stores the
workflow as a new film under a free name and answers with that. `fields` (`{node, input, type, label, options?, min?, max?, step?}`) are plain inputs the app
shows beside the Composition Params; `c2v_deliver` lists them in the `fields` it hands over. In the film that comes back every node of
`workflow` has a number as id and its part in `_meta.part`; `graph` is the same film for the canvas with a subgraph per part, whose nodes
have the same numbers. A node keeps its number in later versions, also when it moves to another part.

## An edit of a workflow

`POST /api/code2video/edit` `{"prompt": <API-format workflow>, "edit": {...}}` makes an edit of a workflow and answers with
`{"prompt": <the edited workflow, API format>, "steps": {...}}`: the result, and the steps that carry it out on the canvas. `edit` takes
the arguments of `c2v_film` op `edit` that change nodes: `set`, `add`, `remove`, `parts`, `titles`, and `part` to hold the edit to one part. The
workflow comes with the request and the answer is computed from it alone. In `prompt` every node has its part in `_meta.part`. `steps`:

| key | value |
|---|---|
| `rename` | `[part, new name]` of parts that changed their name only |
| `title` | `[node, title]`, `""` for the name of the node type |
| `remove` | ids of nodes to take away |
| `blocks` | new and moved nodes, laid out, per part: `part`, `title`, `near`, `nodes`, `moved`, `parts`, `groups` |
| `unlink`, `set`, `links` | `[node, input]`, `[node, input, value]`, `[node, input, from node, output]` |
| `open` | `[node, shown, height]` of nodes whose advanced inputs open or close |

An edit that names a node or a node type that is not there answers 400 with `{"error": ...}`.

## Limits

| limit | value |
|---|---|
| preview frame side | 3840 px; default 1280 |
| canvas side | 8192 px (413 `too_large`) |
| frames per filmstrip / sheet | 64 |
| audio range | 600 s |
| registered compositions / warm sessions | 32 / 4, a session closes after 120 s unused |
| encoded frame cache | 256 MB |
| describe memo | 512 node outputs, 1 GB of tensors (outputs from ComfyUI's own cache are not kept) |

## Media and access

Media references resolve with the same resolver as rendering: `input:`, `output:`, `temp:` (inside those ComfyUI
folders) and `sha256:` (the media store). `file:` paths and anything outside the folders make the composition
invalid (422). The routes serve only frames and audio rendered from such compositions; they never return a file by
path.

The routes are ComfyUI routes with ComfyUI's access model: no authentication of their own. ComfyUI listens on
127.0.0.1 by default; started with `--listen 0.0.0.0`, everyone on the network who can reach the port can describe
prompts, render preview frames (GPU time) and read rendered frames of the files in its input / output / temp folders,
exactly as they can already queue workflows and read `/view`. Browsers on other sites are kept out by ComfyUI's
origin check unless `--enable-cors-header` is set. Put ComfyUI behind an authenticating proxy for untrusted
networks.

## Sharing the renderer with renders

The native renderer has one render thread (`code2video/render/native/thread.py`). Preview frames are urgent jobs:
when the thread is idle they run at once; while a render runs (Render Composition, Render Frames) they run while the
render waits for its video encoder (at 1080p the encoder, not drawing, sets the render's pace), and the render
yields between its frames to run one more. So a preview frame waits at most for one render frame, a render slows by
at most one preview frame per frame (less when the encoder is the slower part), and a render's frames do not depend
on preview frames drawn in between (tested). Preparing a composition (probing media, extracting video frames) and encoding images run
on their own threads.

## Not covered

A composition with a kind the native backend does not draw yet registers (its `native.covered` is false and
`native.uncovered` names each layer); its frames answer 422 `not_covered` with the same list, unless
`fallback=chrome`. WebSocket playback and thumbnails do not fall back.
