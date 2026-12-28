# Speech, sound and music

## Words and their times

- The speech of a clip goes into `C2V_Transcribe` `audio` from the same core `LoadVideo` that feeds its Video Layer: it reads the sound and not the
  pictures, and the user has one node to put another clip in. Beat Grid, Audio Feature, Audio Bands and Audio Track take a `VIDEO` in `audio` too.
- Leave Transcribe's `language` empty unless the user names the language that is spoken: Whisper detects it from the sound. The language of the
  chat says nothing about the clip, and a wrong `language` or a `prompt` in another language gives invented words.
- The words of `C2V_Transcribe`, `C2V_WordTimings` and the Captions Layer are whole words in Chinese too: dictionary words (`居民`), names and
  newer words recognised by how their characters are used (`张伟`, `抖音`), and what a transcription gives as one word. `keep` on an item
  marks one that belongs with the item before it (`大` + `模型`, `5` + `分钟`): the Captions Layer puts both on one line when they fit.
  Recognised words are a good guess: read the lines that hold names, and write a wrongly cut one as a single item of up to
  four characters in the `captions` JSON. A Code Layer that pages captions keeps each item whole, and an item with `keep` beside the one before it.
- `C2V_WordTimings` finds a keyword of several words (`去公园`); its `missing` `never` keeps the layers of an unsaid keyword out.
- **Times that belong to the speech come from the words**, by a link: `C2V_WordTimings` with `timings` from Transcribe and the `word`
  (`occurrence` 2 for its second time, `edge` `end`, `offset` in seconds; or `index`, the word's position) gives `time`. The film then follows another
  take or another clip. `time` goes into the `start` of a layer or Group.
- A property that switches at a word: `C2V_Keyframes` `keys` `0: 0 hold`, `0.01: 1`, into `a` of a `C2V_ValueMath` with `op` `delay` and `delay` linked to
  `time`, into an Animate of `opacity`: the layer appears at the word. Keys `0: 1 hold`, `0.01: 0` with the same `delay` take a layer away; one that shows between
  two words has both, joined by a Value Math `multiply`.

## The words on screen

- `C2V_CaptionsLayer` takes word timings as JSON `[{"text", "start", "end"}]` (or SRT / VTT / Whisper output) in
  `captions`, pages them by `max_chars` / `max_lines`, and highlights the spoken word: `highlight` = color (word
  recoloured), karaoke (fill sweeps), pop (word scales by `pop_scale`), marker (each word appears when spoken, wiped in with a bar), none.
  `position` bottom / center / top, `margin` from that edge; `background`, `stroke_width` and `shadow_color` set the words off from the picture.
- **Key words** bigger and in a colour of their own: `key_words` of the Captions Layer, `penalty, 点球` (words or
  phrases, by commas or lines; `{{key_words}}` puts them into the form), `key_color`, `key_scale`.
- The words of a page can also be layers of your own: Word Timings gives sentence and phrase starts, a Text Animator or `C2V_Stagger` with `times` follows them.
- Never let captions overlap other text: move one of them.

## Text over a moving picture

- Colour alone does not keep text readable over footage. What does: a box behind it (`background` of the Text Layer), a gradient shape
  between picture and text that fades to alpha 00, a shadow (`shadow_color`, `shadow_blur`), or an Adjustment Layer that darkens or blurs the region under it.
- **Look at text over the whole length of the shot under it.** The shot moves: a calm ground becomes a crowd, a bright window or a face a
  second later. `c2v_frames` with 8 or more `times` from the first to the last second the text is up; in every one it is readable and off
  faces, otherwise move it or give it a ground. For a `transparent` film write a test film with the shot in a `C2V_VideoLayer` at
  `layers.layer0` and the overlay's layers above it, look at that the same way, and take it away with op `delete`.
- A film made to lie over a clip that is edited elsewhere is a film without the video: `transparent` on the Render
  Composition (`workflow`). Give its Composition the clip's `width`, `height`, `fps` and `duration` exactly as `c2v_media` returns them: the
  render's `checks` then show the same number of `frames` as the clip.

## What is in a sound

`c2v_media` with `folder` `input:song.mp3` (a video with sound too) measures one file under `sound`, in seconds of the file:

- `lufs` its loudness (ITU-R BS.1770, pauses left out), `peak_db` its highest peak, `level` the loudness of every second (null: silent), `silent` the stretches without sound.
- `bpm`, `beats`, `downbeats`, `onsets` as Beat Grid finds them; `onset_db` is the peak in the 0.1 s after each onset: the notes and hits that stand out
  are the ones far above the others. `beat_drift` is how far the beats stray from an even step: near 0 a machine's beat. Speech gets
  beats too; they mean nothing there.
- `speech`: the lines Transcribe heard in this file, with their times, once it has run on it.
- `count` has how many beats, downbeats and onsets the whole file has. The lists and `level` cover `seconds` `[from, to]`: a long recording comes in
  pages, and `offset` = `next_offset` (a second of the file) gives the next one, or any second you want to start at.

`c2v_check` measures the film's mix and each track as it sounds in it (`sound` in `looked_at`), `c2v_render` the sound of the finished file (`checks`, `sound`). How loud a
film is is its author's choice: a mix under the loudness films and music are published at is told with its value, as `info`. `warning` is a mix or a track in which
nothing can be heard, and a mix whose peaks go over full scale.

## Sound

- **Sound follows the brief.** Generate or add music, voice or sound effects when the user asks for them, asks for a finished film with sound, or
  hands over a sound file; otherwise the film is silent, whatever tools for music are at hand. A track costs the user minutes of
  waiting in every round, and one of its own length again whenever the film's length changes. When the length changes, `loop`, `duration` and
  `fade_out` of the track fit what is there. Say in one short sentence that the film has no sound when the user may expect some.
- `C2V_AudioTrack` (`src` file, `start`, `gain_db`, `fade_in`, `fade_out`, `loop`) into the Composition's
  `audio.track<n>`; `C2V_AudioDuck` lowers music under voice.
- **Sounds in one place**: `reverb` (how much of the room is heard) and `reverb_size` of the Audio Track, the same `reverb_size` on every sound of a scene;
  `high_cut` makes a sound farther away or muffled, `low_cut` thins it.
- **A sound that follows a thing on the screen**: a `C2V_Anchor` on the layer, or on a 3D Scene with the object's name in `anchor`. `measure` `x`, `scale` 2,
  `offset` -1 goes into `panning` of the Audio Track; `measure` `distance`, `scale` -2 (2 dB for every unit of the scene) and `offset` = twice the distance
  that is to sound as recorded go into `gain`.
- `c2v_check` prints a film without sound as `info`: nothing to fix.

## Sound that moves the picture

- `C2V_AudioFeature` turns the loudness of a sound into a value, `min` at silence and `max` at its loudest; `band` low / mid / high listens to a part of
  it, `release` says how slowly it falls. Link it to an Animate of a layer's `scale`, to an effect's param, to `params.size` or `params.rate` of a Particles Layer
  (the size of its dots or how many are born). Value Math brings it into another range.
- `C2V_AudioBands` gives many bands at once for `C2V_SpectrumLayer`: `levels` drawn as `style` bars, mirror, line, circle or loop. With `mode` waveform and the sound in
  `audio` it draws the whole track with a moving playhead.

A voice as a ring that swells, and as a line of its whole length below:

```json
{
  "tape": {"class_type": "C2V_AudioTrack", "inputs": {"src": "input:interview.wav"}},
  "bands": {"class_type": "C2V_AudioBands", "inputs": {"audio": ["tape", 0], "bands": 24}},
  "ring": {"class_type": "C2V_SpectrumLayer", "inputs": {"mode": "spectrum", "levels": ["bands", 0], "style": "loop", "width": 0.3, "height": 0.53}},
  "line": {"class_type": "C2V_SpectrumLayer", "inputs": {"audio": ["tape", 0], "mode": "waveform", "style": "mirror", "width": 0.6, "height": 0.08}},
  "line_at": {"class_type": "C2V_Transform", "inputs": {"target": ["line", 0], "y": 0.9}}
}
```

The same `tape` goes into `audio.track0` of the Composition, so the sound is heard.

## Beats

- `C2V_BeatGrid` finds the tempo, `beats`, `downbeats` and `onsets` of music, in seconds of the film. A beat stands where its hit starts to rise. See what lands
  on it with `c2v_frames` `strip`, above all where a loud bass lies over the drum.
- Cut list on the beat inside the graph: one `C2V_BeatTime` per shot, its `beats` from Beat Grid `beats` (or
  `downbeats` to count bars), `beat` = the shot's first beat (6.5 for a half-beat cut), `length` = beats it lasts;
  `time` into the layer's `start`, `duration` into its `duration`. Set Beat Grid `method` builtin so the cuts are the
  same on every machine.
- A path or value that hits several beats: one `C2V_Keyframes` with `times` = Beat Grid `beats`, `time_unit` `beats` and keys
  written in beats (`motion`); it follows the track's real beats, also where the tempo drifts.
- Enter / hold / exit layers on the grid: from beat A to beat B is `beat` A, `length` B - A; beat B less x seconds is
  `beat` B, `offset` -x. A duration less x seconds goes through ComfyUI's Math Expression node:
  `hold = wf.BeatTime(beats=b, beat=2, length=3)`,
  `d = wf.node("ComfyMathExpression", expression="a - 0.25", **{"values.a": hold.out("duration")})`, then
  `duration=d[0]` on the layer. No constant hold lengths: they drift off the beat when the music changes.
