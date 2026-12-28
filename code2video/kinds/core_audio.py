from ..schema.registry import Param as P, register
from ..schema.validate import register_check

DUCK_KEYS = {"track", "depth", "attack", "release", "threshold", "lookahead"}

register("audio", "track", [
    P("src", "media", None, "Audio (or video) media reference.", required=True, animatable=False),
    P("start", "number", 0.0, "When the sound starts, in seconds of the film.", min=0, animatable=False, unit="s"),
    P("trim_start", "number", 0.0, "Skip this many seconds at the beginning of the file.", min=0, animatable=False, unit="s"),
    P("trim_end", "number", 0.0, "The second of the file where the played part ends (a loop starts again there); 0 "
      "= the end of the file.", min=0, animatable=False, unit="s"),
    P("duration", "number", 0.0, "Seconds the sound plays; 0 = to its end, or to the end of the film when it loops.", min=0, animatable=False, unit="s"),
    P("volume", "number", 1.0, "Linear gain, 1 = unchanged; multiplies with gain.", min=0, animatable=False, unit="times"),
    P("gain", "number", 0.0, "Gain in dB; an ANIM_VALUE in track seconds (0 = the track start) automates it.", unit="db"),
    P("pan", "number", 0.0, "Balance -1 (left) to 1 (right); 0 leaves both channels as they are.", min=-1, max=1, unit="share"),
    P("fade_in", "number", 0.0, "Seconds the sound takes to swell up at its start.", min=0, animatable=False, unit="s"),
    P("fade_out", "number", 0.0, "Seconds the sound takes to die away at its end.", min=0, animatable=False, unit="s"),
    P("loop", "bool", False, "Play the sound again and again until duration, or to the end of the film.", animatable=False),
    P("duck", "json", None, "Sidechain ducks: [{track, depth, attack, release, threshold, lookahead}]; this track "
      "is lowered by depth dB while the given track is above threshold dBFS (Audio Duck node).", animatable=False),
    P("low_cut", "number", 0.0, "Takes away what is lower than this, in Hz: 80 clears the rumble under a voice, 300 sounds like a small "
      "speaker. 0 = nothing.", min=0, animatable=False, unit="hz"),
    P("high_cut", "number", 0.0, "Takes away what is higher than this, in Hz: 5000 sounds farther away, 800 like behind a wall. 0 = nothing.",
      min=0, animatable=False, unit="hz"),
    P("reverb", "number", 0.0, "How much of the room is heard: 0 = the sound alone, 0.2 = in the room, 1 = only the room. The room rings on "
      "after the sound ends.", min=0, max=1, animatable=False, unit="share"),
    P("reverb_size", "number", 0.5, "How large the room of the reverb is: 0 = a small room (rings for about 0.3 s), 0.5 = a hall (about 1 s), "
      "1 = a cathedral (about 3.5 s).", min=0, max=1, animatable=False, unit="share"),
], "An audio track mixed by Python into the rendered file (48 kHz stereo, sample-accurate, peak-limited).",
    engine="python")


def _check_track(v, obj, path, layer):
    ducks = (obj.get("params") or {}).get("duck")
    if ducks is None:
        return
    if not isinstance(ducks, list):
        return v.err(f"{path}.params.duck", "duck must be a list of {track, depth, attack, release, threshold}")
    for i, d in enumerate(ducks):
        dp = f"{path}.params.duck[{i}]"
        if not isinstance(d, dict):
            v.err(dp, "a duck is {track, depth, attack, release, threshold, lookahead}")
            continue
        for k in d:
            if k not in DUCK_KEYS:
                v.err(f"{dp}.{k}", f"unknown duck field {k!r}; known: {', '.join(sorted(DUCK_KEYS))}")
        if "track" not in d:
            v.err(dp, "duck needs the track that drives it")
        else:
            v.entry(d["track"], "audio", f"{dp}.track")
        for k in ("depth", "attack", "release", "lookahead"):
            x = d.get(k, 0)
            if not isinstance(x, (int, float)) or isinstance(x, bool) or x < 0:
                v.err(f"{dp}.{k}", f"{k} must be a number >= 0, got {x!r}")
        thr = d.get("threshold", -30)
        if not isinstance(thr, (int, float)) or isinstance(thr, bool):
            v.err(f"{dp}.threshold", f"threshold must be dBFS, got {thr!r}")


def _check_audio_anim(v, obj, path, layer):
    vals = (obj.get("params") or {}).get("values")
    if vals is None:
        return
    ok = isinstance(vals, list) and all(
        (isinstance(x, (int, float)) and not isinstance(x, bool))
        or (isinstance(x, list) and all(isinstance(y, (int, float)) and not isinstance(y, bool) for y in x))
        for x in vals)
    if not ok:
        v.err(f"{path}.params.values", "values must be a list of numbers or of number lists (bands)")


register_check("audio", "track", _check_track)
register_check("anim", "audio", _check_audio_anim)
