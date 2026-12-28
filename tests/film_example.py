from __future__ import annotations

from pathlib import Path

import numpy as np

from code2video.agent.build import Workflow
from tests.audio_fixtures import SR, tone, write

W, H, FPS = 1280, 720, 30
VOICE, MUSIC = "c2v_film_voice.wav", "c2v_film_music.wav"
PALETTE = ["#10213a", "#1f3b2d", "#3a1f2f", "#2b2a12"]
TITLES = ["Where the water goes", "How much we use", "What it costs", "What changes next"]
YEARS = [1990, 2000, 2010, 2020, 2030]


def build(seconds: float = 30.0, section_audio: bool = False) -> Workflow:
    wf = Workflow(W, H, fps=FPS)
    secs = [wf.frames(seconds)] * len(TITLES)
    film = round(sum(secs), 6)
    logo = wf.TextLayer(text="WATER LEDGER", size=0.03, color="#ffffffcc", weight=700).Transform(x=0.86, y=0.07)
    track = wf.ShapeLayer(shape="rect", fill="#ffffff33", width=0.8, height=0.006).Transform(x=0.5, y=0.94)
    bar = wf.ShapeLayer(shape="rect", fill="#4cc9f0", width=0.8, height=0.006).Transform(x=0.1, y=0.94, anchor_x=0.0)
    bar = wf.animate(bar, "scale_x", [(0, 0.0), (film, 1.0, "linear")])
    year = wf.TextLayer(text=str(YEARS[0]), size=0.045, color="#ffffff", weight=800).Transform(x=0.1, y=0.08,
                                                                                            anchor_x=0.0)
    year = wf.animate(year, "params.text", [(i * film / len(YEARS), str(y)) for i, y in enumerate(YEARS)])
    persistent = wf.group([track, bar, year], duration=film)
    renders, start = [], 0.0
    for k, (title, dur) in enumerate(zip(TITLES, secs)):
        with wf.part(f"{k + 1} {title}"):
            bg = wf.BackgroundLayer(fill=PALETTE[k])
            head = wf.TextLayer(text=f"{k + 1:02d}  {title}", size=0.08, color="#ffffff", weight=800)
            head = head.Transform(y=0.3).Enter(preset="slideUp", duration=0.6).Exit(preset="fade", duration=0.4)
            if k == 1:
                body = wf.ChartLayer(
                    data="use,litres\nHomes,120\nFarms,700\nIndustry,180", chart="bar", width=0.6, height=0.45,
                    entrance="grow",
                    steps='[{"at": 12, "duration": 1.5, "data": "use,litres\\nHomes,140\\nFarms,520\\nIndustry,260"}]')
            elif k == 2:
                body = wf.CounterLayer(**{"from": 0.0, "to": 2400000.0}, decimals=0, prefix="$", size=0.14,
                                       count_duration=8.0)
            else:
                body = wf.TextLayer(text="A ledger for every drop, year by year.", size=0.05, color="#e0fbfc")
            body = body.Transform(y=0.62).Enter(preset="fade", duration=0.6, delay=0.4).Exit(preset="fade",
                                                                                              duration=0.4)
            shared = persistent.TimeRemap(offset=start, fit_duration=False)
            audio = [wf.AudioTrack(src=VOICE, trim_start=start, duration=dur)] if section_audio else None
            comp = wf.composition([bg, head, body, shared, logo], duration=dur, background=PALETTE[k], audio=audio)
            renders.append(wf.RenderComposition(composition=comp, filename_prefix=f"code2video/film_s{k + 1}"))
        start = round(start + dur, 6)
    voice = wf.AudioTrack(src=VOICE)
    music = wf.AudioTrack(src=MUSIC, loop=True, gain_db=-8.0, fade_out=2.0, duration=film)
    music = wf.AudioDuck(main=voice, ducked=music, depth=10.0, threshold=-35.0, attack=0.05, release=0.4)
    sound = wf.MixAudio(tracks=[voice, music], duration=film)
    wf.film(renders, audio=None if section_audio else sound)
    return wf


def save(path: Path) -> Path:
    return build().save(path, render=False)


def write_media(folder: Path, seconds: float = 120.0) -> None:
    write(folder / VOICE, tone(330.0, seconds, amp=0.3))
    t = np.arange(int(SR * 8)) / SR
    write(folder / MUSIC, (sum(np.sin(2 * np.pi * f * t) for f in (220.0, 275.0, 330.0)) * 0.1).astype(np.float32))
