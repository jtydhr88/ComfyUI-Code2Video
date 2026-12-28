from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

import numpy as np

CHUNK = 30


class LayerFrames:
    def __init__(self, prep, root: Path):
        from . import reuse
        self.prep, self.session, self.lock = prep, None, threading.Lock()
        c = prep.composition["canvas"]
        self.count = max(round(c["duration"] * c["fps"]), 1)
        files = [reuse.content(p) for p in prep.files.values()]
        made_from = [reuse.by_content(prep.composition, reuse.known(prep)), prep.options["videoFrames"], files, reuse.digest("film"),
                     reuse.blender(prep.composition)]
        self.folder = root / hashlib.sha256(json.dumps(made_from, sort_keys=True, default=str).encode()).hexdigest()[:20]
        self.folder.mkdir(parents=True, exist_ok=True)

    def draw(self, i: int) -> None:
        if (self.folder / f"{i}.png").is_file():
            return
        from .native import thread
        if thread.on_render_thread():
            self._native(i)
            return
        from .backend import choose
        from .native.check import media_of
        if choose("auto", self.prep.composition, None, media_of(self.prep)) == "native":
            thread.call(self._native, i)
            return
        from .renderer import _render_frames, _run
        with self.lock:
            if not (self.folder / f"{i}.png").is_file():
                frames = list(range(i, min(i + CHUNK, self.count)))
                made = _run(_render_frames(self.prep, frames, None, False))
                if made.page_errors:
                    raise RuntimeError(f"a layer on a 3D screen: {made.page_errors[0].get('text')}")
                for n, img in zip(frames, made.images):
                    self._keep(n, img)

    def _native(self, i: int) -> None:
        from .native import NativeSession
        if self.session is None:
            self.session = NativeSession(self.prep)
        self._keep(i, self.session.frame(i))

    def _keep(self, i: int, img: np.ndarray) -> None:
        from PIL import Image
        file = self.folder / f"{i}.png"
        part = file.with_suffix(f".{os.getpid()}-{threading.get_ident()}")
        Image.fromarray(img[..., :3]).save(part, "PNG", compress_level=1)
        os.replace(part, file)

    def close(self) -> None:
        if self.session is not None:
            from .native import thread
            session, self.session = self.session, None
            thread.call(session.close)
