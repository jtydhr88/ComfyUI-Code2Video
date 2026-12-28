from __future__ import annotations

import asyncio
import threading
import time

import pytest

from code2video.catalogue import _comfy_on_path

_comfy_on_path()
from code2video.mcp import allowance, editing, films, guide, jobs  # noqa: E402
from tests.test_mcp_page import opened  # noqa: E402
from tests.test_mcp_papers import get, write  # noqa: E402
from tests.test_mcp_scope import page, parted, whole  # noqa: E402, F401

pytestmark = pytest.mark.neutral


def spend(film: str, part: str | None, seconds: float, kind: str = "check", version: str = "v") -> dict:
    ask = {} if part is None else {"part": part}
    return asyncio.run(jobs.settle(film, kind, version, ask, 10, lambda job: time.sleep(seconds) or {"ok": True}, part or "One"))


def test_an_allowance_counts_every_kind_of_work_of_its_part(parted):  # noqa: F811
    assert "left" not in spend(parted, "One", 0) and not (films.open_film(parted).folder / allowance.FILE).exists()
    out = write(parted, "", allowance={"One": 1, "Two": 60})
    assert out["allowance"] == {"One": {"seconds": 1, "used": 0, "left": 1}, "Two": {"seconds": 60, "used": 0, "left": 60}} and out["rev"] == 1
    assert 0.4 <= spend(parted, "One/Inner", 0.3)["left"] <= 0.7
    assert "left" not in spend(parted, None, 0.3) and get(parted, part="One")["allowance"]["One"]["left"] >= 0.4
    assert spend(parted, "One", 0.8, "model")["left"] == 0
    for part, kind in (("One", "frames"), ("One/Inner", "model")):
        with pytest.raises(ValueError, match="part 'One' of film f has used up its allowance of 1 s: hand back what you have now"):
            spend(parted, part, 0, kind)
    assert spend(parted, "Two", 0)["left"] > 59 and "left" not in spend(parted, "", 0) and spend(parted, None, 0)["ok"]
    assert write(parted, allowance={"One": 100})["allowance"]["One"]["used"] >= 1.1 and spend(parted, "One", 0)["left"] < 99
    write(parted, allowance={"One": None})
    assert "left" not in spend(parted, "One", 0) and list(get(parted)["allowance"]) == ["Two"]


def test_work_that_runs_is_counted_and_can_be_joined_when_the_allowance_is_gone(parted):  # noqa: F811
    write(parted, allowance={"One": 0.4})
    go = threading.Event()

    def work(job):
        go.wait(10)
        return {"ok": True}

    async def turns():
        first = await jobs.settle(parted, "check", "v1", {"part": "One"}, 0.2, work, "One")
        assert first["state"] == "running" and 0 < first["left"] < 0.4
        await asyncio.sleep(0.3)
        with pytest.raises(ValueError, match="used up"):
            await jobs.settle(parted, "frames", "v1", {"part": "One"}, 1, work, "One")
        with pytest.raises(ValueError, match="used up"):
            await jobs.settle(parted, "check", "v2", {"part": "One"}, 1, work, "One")
        go.set()
        return await jobs.settle(parted, "check", "v1", {"part": "One"}, 5, work, "One")
    done = asyncio.run(turns())
    assert done["ok"] and done["left"] == 0


def test_work_that_fails_is_counted(parted):  # noqa: F811
    write(parted, allowance={"One": 9})

    def work(job):
        time.sleep(0.2)
        raise RuntimeError("broken")
    with pytest.raises(RuntimeError, match="broken"):
        asyncio.run(jobs.settle(parted, "check", "v", {"part": "One"}, 5, work, "One"))
    assert get(parted)["allowance"]["One"]["used"] >= 0.2


@pytest.mark.parametrize("part, given, said", [("One", {"One": 5}, "allowance: of the whole film"), ("", {"Tow": 5}, "no part 'Tow'"),
                                              ("", {"One": -1}, "seconds, 0 or more"), ("", {"One": "5"}, "seconds, 0 or more"), ("", {"One": True}, "seconds")])
def test_an_allowance_asked_for_wrongly_is_told(parted, part, given, said):  # noqa: F811
    with pytest.raises(ValueError, match=said):
        write(parted, part, allowance=given)
    assert allowance.of(parted) == {}


def test_a_part_of_papers_alone_takes_an_allowance(parted):  # noqa: F811
    write(parted, papers={"assets/prop/lamp/scene": "A lamp"})
    assert write(parted, "", allowance={"assets/prop/lamp": 5})["allowance"]["assets/prop/lamp"]["left"] == 5
    assert spend(parted, "assets/prop/lamp", 0, "model")["left"] <= 5


def test_an_allowance_leaves_the_open_page_alone(page):  # noqa: F811
    f = opened(page, films.placed(whole()))
    page.log.clear()
    asyncio.run(editing.run({"op": "edit", "film": "one", "part": "", "allowance": {"One": 5}}))
    assert page.log == [] and films.open_film("one").rev == f.rev


def test_an_allowance_goes_with_op_edit():
    for op in ("write", "get"):
        with pytest.raises(ValueError, match=f"op {op} takes no allowance: allowance goes with op edit"):
            editing.film({"op": op, "allowance": {}})


def test_the_guide_says_how_many_work_side_by_side(parted, monkeypatch):  # noqa: F811
    import folder_paths
    monkeypatch.setattr(folder_paths, "input_directory", str(guide.PACK))
    assert guide.guide()["server"]["side_by_side"] == 6
