from __future__ import annotations

import http.client
import io
import json
import urllib.parse

import numpy as np
import pytest
from PIL import Image

from tests.native.api_frames import EXAMPLES
from tests.native.preview_media import example_media


@pytest.fixture(scope="module")
def comfy(comfy_session):
    for f in example_media():
        comfy_session.upload(f)
    return comfy_session


def req(srv, method: str, path: str, body=None, headers: dict | None = None):
    u = urllib.parse.urlsplit(srv.url)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=300)
    data = json.dumps(body).encode() if body is not None and not isinstance(body, bytes) else body
    h = {"Content-Type": "application/json"} if data is not None else {}
    c.request(method, path, data, {**h, **(headers or {})})
    r = c.getresponse()
    out = r.read()
    c.close()
    return r.status, dict(r.getheaders()), out


def jreq(srv, method, path, body=None):
    st, h, out = req(srv, method, path, body)
    return st, json.loads(out)


def example(name: str) -> dict:
    return json.loads((EXAMPLES / f"{name}.json").read_text("utf-8"))


def describe(srv, prompt, **kw):
    st, d = jreq(srv, "POST", "/code2video/describe", {"prompt": prompt, **kw})
    assert st == 200, d
    return d


def png(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)))
