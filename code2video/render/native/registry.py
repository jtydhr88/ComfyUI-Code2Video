from __future__ import annotations

from typing import Any, Callable


class LayerKind:
    raw: tuple = ()
    ends = True

    def reads_end(self, layer: dict) -> bool:
        return self.ends

    def steady(self, layer: dict) -> tuple:
        return ()

    def layout(self, node, st, ctx) -> tuple[float, float]:
        raise NotImplementedError

    def draw(self, canvas, node, st, ctx) -> None:
        pass

    def static(self, node) -> bool:
        return False

    def refs(self, layer: dict) -> list:
        return []

    def child_scope(self, layer: dict, scope):
        return scope

    def child_matrix(self, st):
        return [[1, 0, 0], [0, 1, 0], [0, 0, 1]]

    def draw_children(self, canvas, item, session, ctx) -> bool:
        return False

    def after_children(self, item, session) -> None:
        pass

    def anchor_visible(self, st, name: str) -> float:
        return 1.0

    def anchor_distance(self, st, name: str) -> float | None:
        return None


class ChainKind:
    sparse = False
    remaps = False
    raw: tuple = ()
    ends = True

    def remap(self, p, t, ctx) -> float:
        return t

    def pre(self, st, p, ctx, r) -> bool:
        return False

    def apply(self, st, p, ctx, r) -> None:
        pass

    def late(self, st, p, ctx, r) -> None:
        pass

    def post(self, st, p, ctx, r) -> None:
        pass


LAYERS: dict[str, LayerKind] = {}
CHAINS: dict[str, ChainKind] = {}
ANIMS: dict[str, Callable[[dict, float, dict], Any]] = {}


def native_layer(name: str, *, raw: tuple = (), ends: bool = True):
    def deco(cls):
        cls.raw, cls.ends = raw, ends
        LAYERS[name] = cls()
        return cls
    return deco


def native_chain(name: str, *, sparse: bool = False, raw: tuple = (), ends: bool = True):
    def deco(cls):
        cls.sparse, cls.raw, cls.ends = sparse, raw, ends
        CHAINS[name] = cls()
        return cls
    return deco


def native_anim(name: str):
    def deco(fn):
        ANIMS[name] = fn
        return fn
    return deco
