import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from code2video.schema import keyframes  # noqa: E402

out = []
for text in json.load(sys.stdin):
    try:
        keys = keyframes.parse_text(text)
        out.append({"keys": keys, "formatted": keyframes.format_text(keys)})
    except Exception as e:
        out.append({"error": str(e)})
json.dump(out, sys.stdout)
