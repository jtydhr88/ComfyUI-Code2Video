from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import bpy
import numpy as np
import OpenImageIO as oiio

RANKS = 6


def turn_on(sc, ranks: int = RANKS) -> None:
    layer, out = sc.view_layers[0], sc.render.image_settings
    layer.use_pass_cryptomatte_object, layer.pass_cryptomatte_depth = True, ranks
    if hasattr(out, "media_type"):
        out.media_type = "MULTI_LAYER_IMAGE"
    out.file_format, out.color_depth, out.exr_codec = "OPEN_EXR_MULTILAYER", "32", "NONE"


@contextmanager
def titled(names: list):
    own = [(ob, ob.name) for ob, _ in names]
    for each in (names, own):
        for ob, _ in each:
            ob.name = "c2v_untitled"
        for ob, name in each:
            ob.name = name
        if each is names:
            yield


def write(sc, path: Path, w: int, h: int, samples: int) -> None:
    r = sc.render
    r.resolution_x, r.resolution_y, r.filepath, sc.cycles.samples = w, h, str(path), samples
    bpy.ops.render.render(write_still=True, scene=sc.name)


def number(code: int) -> np.float32:
    return np.array([code ^ (code >> 23 & 255 in (0, 255)) << 23], np.uint32).view(np.float32)[0]


def read(path: Path) -> tuple[dict[str, np.ndarray], dict[str, np.float32]]:
    f, planes, ids, i = oiio.ImageInput.open(str(path)), {}, {}, 0
    while f.seek_subimage(i, 0):
        spec, pixels = f.spec(), f.read_image(oiio.FLOAT)
        planes |= {".".join((*name.split(".")[1:-1], name[-1].upper())): pixels[..., k] for k, name in enumerate(spec.channelnames)}
        for a in spec.extra_attribs:
            if a.name.endswith("/manifest"):
                ids |= {name: number(int(code, 16)) for name, code in json.loads("{" + a.value.removeprefix("{")).items()}
        i += 1
    f.close()
    return planes, ids


def ranked(planes: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    at = sorted({k[:-2] for k in planes if k.startswith("CryptoObject")} - {"CryptoObject"})
    who, share = (np.stack([planes[f"{k}.{c}"] for k in at for c in pair], -1) for pair in ("RB", "GA"))
    return who, share
