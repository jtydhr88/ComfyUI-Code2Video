from __future__ import annotations

from tests.native.scenes import GRAD, Scene, bg, comp, tr

ROWS = [[round(0.15 + 0.85 * abs(((i * 7 + k * 5) % 23) / 22 - 0.5) * 2, 3) for k in range(16)] for i in range(60)]
LEVELS = {"v": 1, "kind": "audio", "params": {"values": ROWS, "rate": 30, "start": 0.0}}
WAVE = [round(0.1 + 0.9 * abs(((k * 13) % 37) / 36 - 0.5) * 2, 3) for k in range(120)]


def spec(chain, **p):
    return {"v": 1, "kind": "spectrum", "params": p, "chain": list(chain)}


def spectrum_styles(media):
    return comp([
        bg("#0b0f1a"),
        spec([tr(x=0.27, y=0.27)], levels=LEVELS, width=0.42, height=0.4, fill=GRAD, peak_hold=0.3, peak_fall=1.2,
             peak_color="#ffd166"),
        spec([tr(x=0.75, y=0.27)], levels=LEVELS, style="mirror", bands=24, smoothing=0.4, width=0.42, height=0.4,
             fill={"type": "radial", "cx": 0.5, "cy": 0.5, "stops": [[0, "#ffffff"], [1, "#3a86ff"]]},
             peak_hold=0.2, peak_color="#ff006e"),
        spec([tr(x=0.27, y=0.75)], levels=LEVELS, style="line", bands=32, smoothing=0.3, width=0.42, height=0.36,
             fill="#06d6a0", line_width=0.008),
        spec([tr(x=0.75, y=0.75)], levels=LEVELS, style="circle", bands=40, width=0.3, height=0.44, fill="#ffbe0b",
             inner_radius=0.45, rounded=False, gap=0.25, peak_hold=0.25, peak_color="#ffffff"),
    ], duration=2.0)


def spectrum_waveform(media):
    return comp([
        bg("#101010"),
        spec([tr(x=0.5, y=0.3)], mode="waveform", style="mirror", waveform=WAVE, wave_start=0.0, wave_duration=2.0,
             width=0.9, height=0.35, fill="#4cc9f0", dim_color="rgba(255,255,255,0.25)", playhead_color="#ff006e",
             bands=60),
        spec([tr(x=0.27, y=0.75)], mode="waveform", style="bars", waveform=WAVE, wave_duration=2.0, width=0.42,
             height=0.35, fill=GRAD, rounded=False, playhead_color="", bands=40),
        spec([tr(x=0.75, y=0.75)], mode="waveform", style="circle", waveform=WAVE, wave_duration=2.0, width=0.3,
             height=0.4222, bands=48, fill="#ff006e"),
    ], duration=2.0)


def spectrum_half_pixel(media):
    return comp([
        bg("#101010"),
        spec([tr(x=0.3, y=0.5)], levels=LEVELS, width=0.3016, height=0.5028, fill="#ffbe0b", rounded=False, gap=0.3,
             bands=12),
        spec([tr(x=0.72, y=0.5)], mode="waveform", style="mirror", waveform=WAVE, wave_duration=2.0, width=0.4016,
             height=0.3028, fill="#4cc9f0", bands=30, rounded=False),
    ], duration=2.0)


def spectrum_loop(media):
    return comp([
        bg("#0b0f1a"),
        spec([tr(x=0.27, y=0.5)], levels=LEVELS, style="loop", bands=24, smoothing=0.3, width=0.42, height=0.8,
             fill="#ffffff", inner_radius=0.62, line_width=0.006),
        spec([tr(x=0.73, y=0.5)], levels=LEVELS, style="loop", width=0.42, height=0.6, fill=GRAD, inner_radius=0.3,
             line_width=0.012, min_height=0.1),
    ], duration=2.0)


SCENES = {
    "j_spectrum_styles": Scene(spectrum_styles, [0.1, 0.5, 1.2], "geometry"),
    "j_spectrum_loop": Scene(spectrum_loop, [0.1, 0.5, 1.2], "geometry"),
    "j_spectrum_waveform": Scene(spectrum_waveform, [0.3, 1.0, 1.7], "geometry"),
    "j_spectrum_half_pixel": Scene(spectrum_half_pixel, [0.3, 1.1], "geometry", parity=False,
                                   why="odd-sized boxes: bar edges antialiased differently (see the comment)"),
}
