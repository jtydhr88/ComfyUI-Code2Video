from __future__ import annotations

import skia

from ..check import message
from ..code.engine import CodeError, NeedsBrowser
from ..errors import NotCovered
from ..registry import LayerKind, native_layer
from ..values import js_round, pixel_size

_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear)
_SMALLER = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
MAX_NOTES = 20


@native_layer("code")
class CodeLayer(LayerKind):
    def layout(self, node, st, ctx):
        p = st.params
        return max(1, js_round(p["width"] * node.scope.W)), max(1, js_round(p["height"] * node.scope.H))

    def draw(self, canvas, node, st, ctx):
        s = ctx.session
        try:
            reply, img = s.code.frame(node, st, ctx, pixel_size(st.params, node.scope))
        except NeedsBrowser as e:
            item = {"path": node.path, "label": node.label(), "what": f"code that uses {e.what}",
                    "reason": "it exists only in a browser"}
            raise NotCovered(message([item]), [item]) from None
        except CodeError as e:
            raise ValueError(f"code layer {node.label()} at {max(st.ct, 0):.3f} s: {e}") from None
        for note in reply["notes"]:
            text = f"{node.label()}: console: {note}"
            if text not in s.warnings and sum("console: " in w for w in s.warnings) < MAX_NOTES:
                s.warnings.append(text)
        st.data["texts"], st.data["drawn"] = reply["texts"], reply["drawn"]
        pic = skia.Image.fromarray(img, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType, copy=False)
        if node.scope.px == 1:
            canvas.drawImage(pic, 0, 0, _SAMPLING)
        else:
            canvas.drawImageRect(pic, skia.Rect.MakeWH(st.w, st.h), _SMALLER)
