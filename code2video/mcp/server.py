from __future__ import annotations

import contextvars
import math
import time
from urllib.parse import urlencode

from ..agent.work import Place
from ..media import MediaResolver
from ..vendor.agentkit import mcp_server, shared_tools

ROUTE = "/code2video/mcp"
AWAY = 3600.0
STARTED = time.monotonic()
_seen: dict[str | None, float] = {}
_on: dict[str, dict[str | None, float]] = {}
_host: contextvars.ContextVar[str] = contextvars.ContextVar("code2video_mcp_host", default="")


def came_from(url: str) -> contextvars.Token:
    return _host.set(url)


def leave(token: contextvars.Token) -> None:
    _host.reset(token)


def address() -> str:
    from comfy.cli_args import args
    from server import PromptServer
    host = getattr(PromptServer.instance, "address", None) or args.listen.split(",")[0].strip()
    port = getattr(PromptServer.instance, "port", None) or args.port
    host = "127.0.0.1" if host in ("", "0.0.0.0", "::") else f"[{host}]" if ":" in host else host
    return f"{'https' if args.tls_keyfile and args.tls_certfile else 'http'}://{host}:{port}"


def public() -> str:
    return _host.get() or address()


def host():
    return (shared_tools.current() or {}).get("film")


def host_values():
    return (shared_tools.current() or {}).get("film_values")


def session() -> str | None:
    now = shared_tools.current() or {}
    return now.get("chat") or now.get("session") or mcp_server._SESSION.get() or None


def seen(film: str | None) -> None:
    _seen[session()] = now = time.monotonic()
    if film:
        _on.setdefault(film, {})[session()] = now


def ended(who: str) -> None:
    _seen[who] = -math.inf


def in_use(film: str, maker: str) -> bool:
    since = time.monotonic() - AWAY
    last = {who: min(at, _seen[who]) for who, at in _on.get(film, {}).copy().items()} | {maker: _seen.get(maker, STARTED)}
    return any(at >= since for who, at in last.items() if who != session())


def sent(wf: dict) -> dict:
    from ..agent.api_to_workflow import as_the_page_sends
    from .canvas import object_info
    return as_the_page_sends(wf, object_info(wf))


def place(film: str = "", job=None) -> Place:
    return Place(MediaResolver(allow_files=False), address(), True, f"film {film}", job.say if job else lambda text: None,
                 job.beat if job else None, sent)


def file_link(item: dict) -> dict:
    ref = {k: item[k] for k in ("filename", "type")} | {"subfolder": item["subfolder"].replace("\\", "/")}
    url = "/api/view?" + urlencode(ref)
    return {**ref, "url": url, "link": public() + url}
