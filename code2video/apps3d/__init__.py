from __future__ import annotations

from .app import App
from .blender import Blender

APPS: tuple[App, ...] = (Blender(),)


def pick(name: str | None) -> App:
    known = [app for app in APPS if app.found()]
    names = ", ".join(app.name for app in known)
    if not known:
        raise ValueError("no 3D application was found on this machine: build the model from the 3D nodes and Sculta (topics 3d, sculta)")
    if name is None and len(known) > 1:
        raise ValueError(f"say which application runs the script, app: {names}")
    app = known[0] if name is None else next((app for app in known if app.name == name), None)
    if app is None:
        raise ValueError(f"no application {name!r} was found on this machine; found: {names}")
    return app
