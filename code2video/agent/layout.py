from __future__ import annotations

import math

COL_GAP, ROW_GAP, BAND_GAP, PAD, TITLE, NODE_TITLE = 90, 30, 60, 20, 46, 30
GROUP_COLORS = ["#3f789e", "#8a6d3b", "#4b7a4b", "#7a4b7a", "#a1309b", "#3b7a73", "#8a3b3b", "#5b5b9e"]


def is_autogrow(oi: dict, cls: str, name: str) -> bool:
    i = oi[cls]["input"]
    spec = i.get("required", {}).get(name) or i.get("optional", {}).get(name)
    return bool(spec) and spec[0] == "COMFY_AUTOGROW_V3"


def chain_title(prompt: dict, oi: dict, types: dict, nid: str, slot: str) -> str:
    want, seen = types[(nid, 0)], set()
    while nid not in seen:
        seen.add(nid)
        node = prompt[nid]
        if title := (node.get("_meta") or {}).get("title"):
            return title
        if any(is_autogrow(oi, node["class_type"], k.split(".")[0]) for k in node["inputs"] if "." in k):
            break
        nxt = [str(v[0]) for v in node["inputs"].values()
               if isinstance(v, list) and types.get((str(v[0]), v[1])) == want]
        if not nxt:
            break
        nid = nxt[0]
    return f'{slot}: {oi[prompt[nid]["class_type"]].get("display_name") or prompt[nid]["class_type"]}'


def layout(prompt: dict, sizes: dict[str, list[int]], oi: dict, types: dict,
           ids: dict[str, int]) -> tuple[dict[str, list[float]], list[dict]]:
    consumers: dict[str, list[str]] = {k: [] for k in prompt}
    for nid, node in prompt.items():
        for v in node["inputs"].values():
            if isinstance(v, list) and str(v[0]) in prompt:
                consumers[str(v[0])].append(nid)
    depth: dict[str, int] = {}

    def d(nid: str) -> int:
        if nid not in depth:
            depth[nid] = 0
            depth[nid] = 0 if not consumers[nid] else 1 + max(d(c) for c in consumers[nid])
        return depth[nid]

    for nid in prompt:
        d(nid)

    def ancestors(nid: str) -> set[str]:
        out, stack = set(), [nid]
        while stack:
            n = stack.pop()
            if n in out:
                continue
            out.add(n)
            stack += [str(v[0]) for v in prompt[n]["inputs"].values() if isinstance(v, list) and str(v[0]) in prompt]
        return out

    def branches_of(nid: str) -> list[tuple[str, str]]:
        return [(k.split(".", 1)[1], str(v[0])) for k, v in prompt[nid]["inputs"].items()
                if "." in k and isinstance(v, list) and is_autogrow(oi, prompt[nid]["class_type"], k.split(".")[0])]

    hubs = sorted((n for n in prompt if branches_of(n)), key=lambda n: depth[n])
    groups_src: list[tuple[str, set[str], str]] = []
    if hubs:
        hub = hubs[0]
        while True:
            br = branches_of(hub)
            if len(br) == 1:
                inner = [n for n in ancestors(br[0][1]) if branches_of(n) and n != hub]
                if inner:
                    hub = min(inner, key=lambda n: depth[n])
                    continue
            break
        sets = [(slot, ancestors(src), src) for slot, src in branches_of(hub)]
        for slot, s, src in sets:
            others = set().union(*(o for sl, o, _ in sets if sl != slot))
            own = s - others
            if len(own) >= 2:
                groups_src.append((slot, own, src))
    band_of = {n: 0 for n in prompt}
    for i, (_, own, _) in enumerate(groups_src):
        for n in own:
            band_of[n] = i + 1
    def band(members: list[str], top: float, limit: float) -> tuple[dict[str, list[float]], float, float]:
        rel: dict[str, list[float]] = {}
        cols: list[list[list[str]]] = []
        for c in sorted({depth[n] for n in members}):
            col = [n for n in members if depth[n] == c]
            col.sort(key=lambda n: (min((rel[k][1] for k in consumers[n] if k in rel), default=0), ids[n]))
            subs, y = [[]], 0.0
            for n in col:
                h = NODE_TITLE + sizes[n][1]
                if subs[-1] and y + h > limit:
                    subs.append([])
                    y = 0.0
                subs[-1].append(n)
                y += h + ROW_GAP
            for sub in subs:
                y = top
                for n in sub:
                    rel[n] = [0.0, y + NODE_TITLE]
                    y += NODE_TITLE + sizes[n][1] + ROW_GAP
            cols.append(subs)
        x = 0.0
        for subs in reversed(cols):
            for sub in reversed(subs):
                for n in sub:
                    rel[n][0] = x
                x += max(sizes[n][0] for n in sub) + COL_GAP
        return rel, x - COL_GAP, max(rel[n][1] + sizes[n][1] for n in members)

    bands = []
    for b in range(len(groups_src) + 1):
        members = [n for n in prompt if band_of[n] == b]
        if not members:
            bands.append(({}, 0.0, 0.0))
            continue
        tallest = max(NODE_TITLE + sizes[n][1] for n in members)
        tries = [band(members, TITLE if b else 0.0, tallest * m) for m in (1, 1.5, 2, 3, 4, 6, 8, 1e9)]
        bands.append(min(tries, key=lambda t: abs(math.log(max(t[1], 1) / max(t[2], 1) / (16 / 9)))))
    pos: dict[str, list[float]] = {}
    origin: dict[int, tuple[float, float, float]] = {}
    main_rel, main_w, main_h = bands[0]
    gb = list(range(1, len(bands)))
    main_right = bool(gb and main_rel and
                      max(depth[n] for n in main_rel) < min(depth[n] for n in prompt if band_of[n]))
    best = None
    for k in range(1, len(gb) + 1) if gb else [0]:
        per = -(-len(gb) // k) if k else 0
        grid = [gb[i:i + per] for i in range(0, len(gb), per)] if k else []
        widths = [max(bands[b][1] for b in col) for col in grid]
        heights = [sum(bands[b][2] + PAD for b in col) + BAND_GAP * (len(col) - 1) for col in grid]
        gw = sum(widths) + 2 * COL_GAP * max(0, len(grid) - 1)
        gh = max(heights, default=0.0)
        if main_right:
            w, h = gw + 2 * COL_GAP + main_w, max(gh, main_h)
        else:
            w, h = max(gw, main_w), gh + (main_h + BAND_GAP if main_rel else 0)
        score = abs(math.log(max(w, 1) / max(h, 1) / (16 / 9)))
        if best is None or score < best[0]:
            best = (score, grid, widths, gw, gh, w, h)
    _, grid, widths, gw, gh, w, h = best
    gy = 0.0 if main_right or not main_rel else main_h + BAND_GAP
    x = 0.0
    for col, cw in zip(grid, widths):
        y = gy
        for b in col:
            origin[b] = (x + cw - bands[b][1], y, bands[b][1])
            y += bands[b][2] + PAD + BAND_GAP
        x += cw + 2 * COL_GAP
    if main_rel:
        origin[0] = (gw + 2 * COL_GAP, max(0.0, (gh - main_h) / 2), main_w) if main_right else (w - main_w, 0.0, main_w)
    for b, (rel, _, _) in enumerate(bands):
        for n, (rx, ry) in rel.items():
            pos[n] = [origin[b][0] + rx, origin[b][1] + ry]
    groups = []
    for b, (slot, own, src) in enumerate(groups_src, 1):
        x0, y0, bw = origin[b]
        groups.append({"id": b, "title": chain_title(prompt, oi, types, src, slot),
                       "bounding": [x0 - PAD, y0, bw + 2 * PAD, bands[b][2] + PAD],
                       "color": GROUP_COLORS[(b - 1) % len(GROUP_COLORS)], "font_size": 24, "flags": {}})
    return pos, groups
