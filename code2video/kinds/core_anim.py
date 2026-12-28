from ..schema.registry import Param as P, register

register("anim", "keyframes", [
    P("keys", "keys", None, "[{t, value, easing}], t in seconds from the layer start, sorted. easing shapes the "
      "segment that starts at this key.", required=True),
    P("clock", "enum", "layer", "What t counts from: the layer's start, or the film's, for keys on the beats of its music; "
      "Python turns film seconds into layer seconds before rendering.", options=("layer", "film"), animatable=False),
], "A keyframe track. Before the first key it holds the first value, after the last key the last value.",
    script="kinds/anim.js")

register("anim", "oscillator", [
    P("wave", "enum", "sine", "How the value moves: sine glides to and fro, triangle at even speed, square jumps, "
      "saw rises and drops, noise wanders at random, wiggle wanders with finer shakes on top.", options=("sine", "triangle", "square", "saw", "noise", "wiggle")),
    P("frequency", "number", 1.0, "How many times a second it goes to and fro (noise and wiggle: how many new "
      "places a second).", min=0, unit="freq"),
    P("amplitude", "number", 1.0, "How far the value goes from offset, up and down."),
    P("offset", "number", 0.0, "The value it swings around."),
    P("phase", "number", 0.0, "Where in the movement it starts: 0.5 = half a turn further on.", unit="share"),
    P("seed", "int", 0, "noise and wiggle: another number gives another random movement; the same number always "
      "gives the same one.", min=0),
    P("octaves", "int", 2, "wiggle: how many finer shakes are laid over the movement.",
      min=1, max=8),
], "A periodic or noise value in layer time, for loops and wiggle. A pure function of time: any frame can be "
   "computed alone.", script="kinds/sources.js")

register("anim", "spring", [
    P("from", "number", 0.0, "Value before the spring is released."),
    P("to", "number", 1.0, "Value the spring settles at."),
    P("start", "number", 0.0, "Seconds from the layer start when the spring is released.", unit="s"),
    P("stiffness", "number", 100.0, "How hard the spring pulls: a higher number moves faster.", min=0, unit="whole"),
    P("damping", "number", 10.0, "How soon it comes to rest: a low number swings past the target several times, a "
      "high one stops without a swing (from 2 x the square root of stiffness).", min=0, unit="whole"),
    P("velocity", "number", 0.0, "Speed it already has when it is released, in units of the value per second."),
    P("targets", "json", None, "Later targets: [[seconds, value], ...] sorted by time; at each time the spring "
      "heads for the new value from where it is, keeping its velocity.", animatable=False),
], "A damped spring from one value to another, solved in closed form per segment: any frame can be computed "
   "without history.", script="kinds/sources.js")

register("anim", "audio", [
    P("values", "json", None, "Envelope samples: numbers, or lists of numbers (one per band). Python resamples "
      "them to one per composition frame before rendering.", required=True, animatable=False),
    P("rate", "number", 100.0, "Samples per second of values.", min=0.001, animatable=False, unit="rate"),
    P("start", "number", 0.0, "Composition seconds of values[0].", animatable=False, unit="s"),
    P("rest", "json", None, "Value outside the analysed range (silence); unset holds the first / last value.",
      animatable=False),
    P("layer_start", "number", 0.0, "Composition seconds where the layer using this value starts; filled in by "
      "Python before rendering.", animatable=False, unit="s"),
], "An audio envelope computed by Python (Audio Feature, Audio Bands); the runtime only looks values up, so every "
   "frame is the same in any seek order.", engine="python", script="kinds/audio.js")
