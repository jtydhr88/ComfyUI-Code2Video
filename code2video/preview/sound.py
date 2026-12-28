from __future__ import annotations

from typing import Any

import av
import numpy as np


def only(nid: str, prompt: dict) -> bool:
    return prompt[nid]["class_type"] == "GetVideoComponents" and isinstance(prompt[nid]["inputs"].get("video"), list) \
        and not any(v == [nid, 0] for n in prompt.values() for v in (n.get("inputs") or {}).values())


def components(video: Any) -> list:
    begin, length = video.get_active_trim_window()
    source = video.get_stream_source()
    if hasattr(source, "seek"):
        source.seek(0)
    audio = None
    with av.open(source) as c:
        stream = next((s for s in reversed(c.streams.audio) if s.codec_context is not None), None)
        if stream is not None and (parts := _samples(c, stream, begin, length)):
            samples = np.concatenate(parts, axis=1)
            audio = _audio(samples[..., :int(length * stream.sample_rate)] if length else samples, stream.sample_rate)
    return [[None], [audio], [float(video.get_frame_rate())], [video.get_bit_depth()], [video.get_color_space()]]


def _samples(c, stream, begin: float, length: float) -> list:
    to_float = av.AudioResampler(format="fltp")
    parts: list = []
    for packet in c.demux(stream):
        for frame in (out for f in packet.decode() for out in to_float.resample(f)):
            if length and frame.time > begin + length:
                return parts
            skip = 0 if parts else max(0, int((begin - frame.pts * stream.time_base) * stream.sample_rate))
            if skip < frame.samples:
                parts.append(frame.to_ndarray()[..., skip:])
    return parts


def _audio(samples: np.ndarray, rate: int) -> dict:
    import torch
    return {"waveform": torch.from_numpy(samples.copy()).unsqueeze(0), "sample_rate": int(rate)}
