from __future__ import annotations

import asyncio
from typing import Any

from .. import speech
from . import sound
from ..plain import mistakes
from .placeholders import _Missing, _from_core, _input_type, _output_types, _placeholder_for
from ..schema import NothingYet
from .prompt import DRAWN, DescribeError, MATCHED, _ancestry, _validate, called, is_link
from .tags import Tags, _objects, copied

VALUES = {"IMAGE", "MASK", "VIDEO", "AUDIO", "LAYERS", "LOAD3D_CAMERA", "CURVE", "INT", "FLOAT", "STRING", "BOOLEAN",
          "COMBO"}
MEMO_MAX = 512
MEMO_BYTES = 1 << 30
_memo: dict = {}
_memo_bytes: dict = {}


class NotRun(DescribeError):
    pass


def _executor():
    from server import PromptServer
    running = getattr(PromptServer, "instance", None)
    return running and getattr(running.prompt_queue.interrupt_prompt, "__self__", None)


def _cached(sig) -> Any:
    e = _executor()
    if e is None:
        return None
    try:
        return e.caches.outputs.cache.get(sig)
    except TypeError:
        return None


class _Results:
    def __init__(self):
        self.out: dict[str, list] = {}

    def get_cache(self, node_id, _from=None):
        o = self.out.get(node_id)
        return None if o is None else _Entry(o)


class _Entry:
    def __init__(self, outputs):
        self.outputs, self.ui = outputs, None


async def _run_node(class_def, ct: str, nid: str, inputs: dict, results: _Results, dynprompt) -> list:
    import execution
    input_data_all, missing, v3_data = execution.get_input_data(inputs, class_def, nid, results, dynprompt, {})
    obj = class_def()
    rv = await execution._async_map_node_over_list("c2v-describe", nid, obj, input_data_all, class_def.FUNCTION,
                                                   allow_interrupt=False, v3_data=v3_data)
    rv = await execution.resolve_map_node_over_list_results(rv)
    output, _ui, has_subgraph = execution.get_output_from_returns(rv, class_def)
    if has_subgraph:
        raise DescribeError("unsupported_node", f"node {nid} ({ct}) expands into a subgraph; describe does not run "
                            "node expansion", node=nid)
    return output


async def _signatures(prompt: dict, ids: list[str]):
    import execution
    from comfy_execution.caching import CacheKeySetInputSignature
    from comfy_execution.graph import DynamicPrompt
    dyn = DynamicPrompt(prompt)
    e = _executor()
    changed = execution.IsChangedCache("c2v-describe", dyn, e and e.caches.outputs)
    keys = CacheKeySetInputSignature(dyn, ids, changed)
    await keys.add_keys(ids)
    return dyn, {i: keys.get_data_key(i) for i in ids}


async def _evaluate(prompt: dict, root: str, placeholders: bool = True, checked: bool = False) -> dict:
    import nodes as comfy_nodes
    ids = _ancestry(prompt, root)
    missing = sorted({prompt[i]["class_type"] for i in ids} - set(comfy_nodes.NODE_CLASS_MAPPINGS))
    if missing:
        raise DescribeError("unknown_node", f"node types not installed here: {', '.join(missing)}", missing=missing)
    sub = {i: prompt[i] for i in ids}
    errors = await _validate(sub, root, checked)
    dyn, sigs = await _signatures(sub, ids)
    results = _Results()
    tags = Tags()
    report = {"executed": [], "cached": [], "memo": [], "stale": [], "first": {}, "derived": {}, "tags": tags,
              "node_errors": errors, "mistakes": {} if checked else None}
    stale: set[str] = set()
    made: dict[str, list[set]] = {}
    for nid in ids:
        n = sub[nid]
        ct = n["class_type"]
        class_def = comfy_nodes.NODE_CLASS_MAPPINGS[ct]
        types = _output_types(class_def)
        linked = set().union(*(made[v[0]][v[1]] for v in (n.get("inputs") or {}).values() if is_link(v)))
        made[nid] = [linked | {t} if t == MATCHED else {t} for t in types]
        sig = sigs.get(nid)
        quick = sound.only(nid, sub)
        mkey = (nid, sig, quick)
        pack = ct.startswith("C2V_")
        queue_only = getattr(class_def, "QUEUE_ONLY", False) if pack else \
            not _from_core(class_def) or not all(t in VALUES or t == MATCHED or t.startswith("C2V_") for t in {*types} | linked)
        out = places = None
        try:
            out, places = _memo.get(mkey) or (None, None)
        except TypeError:
            mkey = None
        if out is not None:
            report["memo"].append(nid)
        elif pack and not queue_only and (linked & DRAWN or any(t.startswith("C2V_") for t in linked & {*types})):
            out = await _execute(class_def, nid, n, results, dyn, sub, report)
        else:
            hit = _cached(sig) if sig is not None else None
            if hit is not None and hit.outputs is not None:
                out = copied(list(hit.outputs)) if pack else list(hit.outputs)
                report["cached"].append(nid)
            elif quick and (video := results.out[n["inputs"]["video"][0]]) and hasattr(video[n["inputs"]["video"][1]][0], "get_stream_source"):
                out = await asyncio.to_thread(sound.components, video[n["inputs"]["video"][1]][0])
                report["executed"].append(nid)
            elif getattr(class_def, "KEEPS_OUTPUT", False) and (out := await _heard(class_def, nid, n, results, dyn, sub, report)) is not None:
                pass
            elif queue_only:
                if not placeholders:
                    raise NotRun("not_run", f"node {nid} ({ct}) runs in ComfyUI's queue only", node=nid, class_type=ct)
                out = [[_Missing(nid, t)] for t in types]
                stale.add(nid)
                report["stale"].append({"node": nid, "class_type": ct, "outputs": types,
                                        "reason": "not run yet: no cached output, placeholder used"})
            else:
                out = await _execute(class_def, nid, n, results, dyn, sub, report)
        if nid not in report["memo"] and any(is_link(v) and v[0] in stale for v in (n.get("inputs") or {}).values()):
            stale.add(nid)
        if pack and out is not None:
            links = sorted((n.get("inputs") or {}).items(), key=lambda kv: (len(kv[0]), kv[0]))
            places = tags.mark(out, nid, [results.out.get(v[0]) for _, v in links if is_link(v)], places)
            for o in _objects(out):
                m = tags.get(o)
                timing = (o.get("start"), o.get("duration"))
                first = report["first"].setdefault(m, timing)
                if first != timing and not m.startswith(f"{nid}#") and nid not in report["derived"].get(m, []):
                    report["derived"].setdefault(m, []).append(nid)
        if mkey is not None and out is not None and nid not in stale and nid not in report["cached"] \
                and nid not in (report["mistakes"] or {}) and mkey not in _memo:
            _remember(mkey, out, places)
        results.out[nid] = out
    report["results"] = results
    report["prompt"] = sub
    report["stale_nodes"] = stale
    return report


def _nbytes(v) -> int:
    if hasattr(v, "nbytes") and hasattr(v, "shape"):
        return int(v.nbytes)
    if isinstance(v, dict):
        return sum(_nbytes(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return sum(_nbytes(x) for x in v)
    return 0


def _remember(key, out, places) -> None:
    size = _nbytes(out)
    if size > MEMO_BYTES // 4:
        return
    _memo[key], _memo_bytes[key] = (out, places), size
    while len(_memo) > MEMO_MAX or sum(_memo_bytes.values()) > MEMO_BYTES:
        k = next(iter(_memo))
        _memo.pop(k)
        _memo_bytes.pop(k, None)


async def _heard(*args) -> list | None:
    token = speech.known_only.set(True)
    try:
        return await _execute(*args)
    except DescribeError:
        return None
    finally:
        speech.known_only.reset(token)


async def _execute(class_def, nid: str, n: dict, results: _Results, dyn, sub: dict, report: dict) -> list:
    inputs = dict(n.get("inputs") or {})
    for k, v in list(inputs.items()):
        if is_link(v):
            o = results.out.get(v[0])
            if o is None or v[1] >= len(o):
                del inputs[k]
                continue
            miss = next((x for x in o[v[1]] if isinstance(x, _Missing)), None)
            if miss is not None:
                ph = _placeholder_for(miss, _input_type(class_def, k), sub)
                if ph is None:
                    del inputs[k]
                else:
                    fake = f"__placeholder_{nid}_{k}"
                    results.out[fake] = [[ph]]
                    inputs[k] = [fake, 0]
    wrong = None if report["mistakes"] is None else []
    token = mistakes.set(wrong)
    try:
        out = await _run_node(class_def, n["class_type"], nid, inputs, results, dyn)
    except DescribeError:
        raise
    except Exception as e:
        above = _ancestry(sub, nid)
        waits = [s for s in report["stale"] if s["node"] in above]
        if isinstance(e, NothingYet) and not waits:
            raise DescribeError("nothing_yet", f"node {nid} ({n['class_type']}) failed: {e}", 422,
                                f"Nothing to show yet. {called(sub, nid)}: {e}.", node=nid, class_type=n["class_type"], stale=report["stale"]) from e
        if waits:
            raise DescribeError("needs_run", f"node {nid} ({n['class_type']}) needs the output of " + ", ".join(
                f"node {s['node']} ({s['class_type']})" for s in waits) + ", which runs with the workflow", status=422,
                told=f"{called(sub, nid)} waits for {' and '.join(called(sub, s['node']) for s in waits)}, which has not run yet: press Run once",
                node=nid,
                class_type=n["class_type"], stale=report["stale"]) from e
        raise DescribeError("node_failed", f"node {nid} ({n['class_type']}) failed: {type(e).__name__}: {e}",
                            status=422, told=f"{called(sub, nid)}: {e}", node=nid, class_type=n["class_type"], stale=report["stale"]) from e
    finally:
        mistakes.reset(token)
    if wrong:
        report["mistakes"][nid] = wrong
    report["executed"].append(nid)
    return out
