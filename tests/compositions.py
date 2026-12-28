from __future__ import annotations

from code2video.schema.build import composition, entry, keyframes, layer as _layer


def kf(*keys) -> dict:
    return keyframes(*keys)


def layer(kind: str, params: dict, transform: dict | None = None, start: float = 0, duration: float | None = None) -> dict:
    return _layer(kind, params, start=start, duration=duration,
                  chain=[entry("transform", transform)] if transform else [])


def demo(width: int = 1920, height: int = 1080, fps: float = 30, duration: float = 5.0, background: bool = True) -> dict:
    d = duration
    layers = []
    if background:
        layers.append(layer("background", {"fill": {"type": "linear", "angle": kf((0, 0), (d, 360)), "stops": [
            [0, kf((0, "#10142c"), (d, "#2c1030"))], [0.55, "#1d3b6b"], [1, kf((0, "#0b6e6e"), (d, "#d0602a"))]]}}))
    layers += [
        layer("shape", {"shape": "rect", "width": 0.18, "height": 0.32, "radius": 0.02,
                        "fill": {"type": "linear", "angle": 135, "stops": [[0, "#ff6b6b"], [1, "#ffd166"]]}},
              {"x": kf((0, 0.2, "easeInOut"), (d, 0.8)), "y": 0.62, "rotation": kf((0, 0), (d, 540))}),
        layer("shape", {"shape": "ellipse", "width": 0.12, "height": 0.2133,
                        "fill": {"type": "radial", "cx": 0.35, "cy": 0.35, "stops": [[0, "#ffffff"], [1, "#3a86ff"]]},
                        "stroke_width": 0.004, "stroke_color": "#ffffffaa"},
              {"x": 0.75, "y": kf((0, 0.25), (d / 2, 0.75), (d, 0.25)), "scale": kf((0, 0.6), (d, 1.4))}),
        layer("shape", {"shape": "rect", "width": 0.5, "height": 0.01, "fill": "#7fe9ff"},
              {"x": 0.5, "y": 0.36, "scale": [kf((0, 0, "easeOut"), (1, 1)), 1], "opacity": 0.9}),
        layer("text", {"text": "Hello Code 你好", "font": "Segoe UI, Microsoft YaHei, sans-serif", "size": 0.11,
                       "weight": 700, "color": kf((0, "#7fe9ff"), (d, "#ffffff")),
                       "letter_spacing": kf((0, 0.3), (d, 0.02))},
              {"x": 0.5, "y": kf((0, 0.3, "easeOut"), (1.2, 0.24)), "opacity": kf((0, 0), (0.8, 1))}),
        layer("text", {"text": "frame {frame} / t={time}s", "font": "Consolas, monospace", "size": 0.04,
                       "color": "#e0e0e0"}, {"x": 0.04, "y": 0.94, "anchor": [0, 1]}),
    ]
    return composition(layers, width=width, height=height, fps=fps, duration=duration)
