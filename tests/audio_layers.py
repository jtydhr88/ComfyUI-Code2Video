from __future__ import annotations

from code2video.schema.build import composition

FPS = 30


def comp(dur, layers=(), audio=(), fps=FPS, w=320, h=180):
    return composition(list(layers), width=w, height=h, fps=fps, duration=dur, audio=list(audio))
