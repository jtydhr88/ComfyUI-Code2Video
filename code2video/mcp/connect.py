from __future__ import annotations

import json
import re
from pathlib import Path

UNPREFIXED = re.compile(rb"(\"https?://[^/\"]+)/code2video/mcp(\")")


def write(base: Path, mark: Path, url: str) -> bool:
    config = base / ".mcp.json"
    if config.exists():
        text = config.read_bytes()
        prefixed = UNPREFIXED.sub(rb"\1/api/code2video/mcp\2", text)
        if prefixed == text:
            return False
        config.write_bytes(prefixed)
        return True
    if mark.exists():
        return False
    with open(config, "x", encoding="utf-8", newline="\n") as f:
        json.dump({"mcpServers": {"code2video": {"type": "http", "url": url}}}, f, indent=2)
        f.write("\n")
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"written": str(config)}), encoding="utf-8")
    return True
