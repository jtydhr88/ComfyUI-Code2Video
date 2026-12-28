import json
import sys
from pathlib import Path

from code2video.agent import api_to_workflow as a2w
from tests.comfy_server import COMFY

if str(COMFY) not in sys.path:
    sys.path.insert(0, str(COMFY))

from code2video.nodes import all_nodes  # noqa: E402

BASELINE = Path(__file__).with_name("widget_order.json")


def widget_order() -> dict[str, list[str]]:
    out = {}
    for n in all_nodes():
        info = json.loads(json.dumps(n.GET_NODE_INFO_V1(), default=str))
        out[info["name"]] = [s["name"] for s in a2w._slots(info, {}) if s["widget"] and a2w._saved(s["spec"])]
    return dict(sorted(out.items()))


def reordered(base: dict, cur: dict) -> dict[str, list[list[str]]]:
    return {k: [v, cur[k]] for k, v in base.items() if k in cur and cur[k][:len(v)] != v}


def test_widgets_are_only_appended():
    base, cur = json.loads(BASELINE.read_text(encoding="utf-8")), widget_order()
    moved = reordered(base, cur)
    assert not moved, ("saved workflows restore widget values by position: add new inputs after the last widget "
                       f"(old order, new order): {json.dumps(moved)}")
    changed = sorted(k for k in set(base) | set(cur) if base.get(k) != cur.get(k))
    assert not changed, f"widgets added or nodes added / removed in {changed}: python -m tests.test_widget_order"


if __name__ == "__main__":
    base = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    cur = widget_order()
    moved = reordered(base, cur)
    if moved:
        sys.exit(f"not append-only, nothing written: {json.dumps(moved)}")
    BASELINE.write_text(json.dumps(cur, indent=1) + "\n", encoding="utf-8")
    print(f"{len(cur)} nodes -> {BASELINE}")
