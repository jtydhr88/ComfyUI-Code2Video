from __future__ import annotations

import base64

from .context import Context, ShaderError


class Compiler:
    def handle(self, op: str, args: dict, ctx) -> dict:
        if op == "warm":
            self.gl = Context()
            return {}
        try:
            made = self.gl.compile("own", args["frag"], args["vert"])
        except ShaderError as e:
            return {"error": str(e), "log": e.log, "stage": e.stage}
        try:
            form, binary = self.gl.binary(made)
        finally:
            self.gl.gl.glDeleteProgram(made)
        return {"format": form, "binary": base64.b64encode(binary).decode()}
