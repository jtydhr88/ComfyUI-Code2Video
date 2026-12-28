from __future__ import annotations

import base64

import bpy
import numpy as np


def decode(a: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(a["b64"]), a["dtype"]).reshape(a["shape"])


def node(tree, kind: str, *inputs, **props):
    n = tree.nodes.new(kind)
    for k, v in props.items():
        setattr(n, k, v)
    for socket, v in zip(n.inputs, inputs):
        if isinstance(v, bpy.types.NodeSocket):
            tree.links.new(v, socket)
        elif v is not None:
            socket.default_value = v
    return n


def math(tree, operation: str, *values, clamp: bool = False):
    return node(tree, "ShaderNodeMath", *values, operation=operation, use_clamp=clamp).outputs[0]


def put(socket, value) -> None:
    now = socket.default_value
    if hasattr(now, "__len__"):
        value = np.array([*value, 1.0][:len(now)], np.float32)
        if not np.array_equal(value, np.array(now, np.float32)):
            socket.default_value = value.tolist()
    elif np.float32(value) != np.float32(now):
        socket.default_value = value


def picture(path: str, data: bool = False):
    img = bpy.data.images.load(path)
    img.alpha_mode = "CHANNEL_PACKED"
    if data:
        img.colorspace_settings.name = "Non-Color"
    return img
