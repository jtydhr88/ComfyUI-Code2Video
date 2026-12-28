from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest

from code2video.catalogue import _comfy_on_path

_comfy_on_path()
from code2video.mcp import args, editing, films, papers, tools  # noqa: E402
from tests.test_mcp_page import opened  # noqa: E402
from tests.test_mcp_scope import edit, page, parted, text, whole  # noqa: E402, F401

pytestmark = pytest.mark.neutral


def get(name: str, **a) -> dict:
    return editing.film({"op": "get", "film": name, **a})


def write(name: str, part: str | None = None, **given) -> dict:
    return editing.film({"op": "edit", "film": name, **({} if part is None else {"part": part}), **given})


def test_papers_have_versions_of_their_own(parted):  # noqa: F811
    assert "papers" not in get(parted)
    out = write(parted, papers={"plan": "One\r\ntwo", "contract/One": "三个部分"})
    assert out == {"film": "f", "title": "F", "rev": 1, "papers": {"plan": {"rev": 1, "length": 7}, "contract/One": {"rev": 1, "length": 4}}}
    assert write(parted, "One", papers={"One/report": "done"})["part"] == {"name": "One", "rev": 1}
    assert write(parted, "", papers={"plan": "New"})["papers"] == {"plan": {"rev": 2, "length": 3}}
    assert get(parted)["papers"] == {"One/report": {"rev": 1, "length": 4}, "contract/One": {"rev": 1, "length": 4}, "plan": {"rev": 2, "length": 3}}
    assert get(parted)["part_revs"] == {"": 1, "One": 1, "Two": 1} and get(parted, part="One")["part_revs"] == {"One/Inner": 1}
    assert "part_revs" not in get(parted, part="Two", papers=[])
    read = get(parted, part="Two", papers=["plan", "One/report"])
    assert read["papers"] == {"plan": {"rev": 2, "length": 3, "text": "New"}, "One/report": {"rev": 1, "length": 4, "text": "done"}} and "workflow" not in read
    assert get(parted, papers=[])["papers"] == get(parted)["papers"] and films.open_film(parted).rev == 1
    assert write(parted, papers={"plan": None})["papers"] == {"plan": None} and set(get(parted)["papers"]) == {"One/report", "contract/One"}
    assert set(get(parted, part="One")["papers"]) == {"One/report"} and set(get(parted, part="", papers=[])["papers"]) == {"contract/One"}


def test_every_version_of_a_paper_stays(parted):  # noqa: F811
    for k in range(1, 6):
        assert write(parted, papers={"bible": f"第 {k} 版"})["papers"]["bible"]["rev"] == k
    for k in range(1, 6):
        assert get(parted, papers={"bible": {"rev": k}})["papers"] == {"bible": {"rev": k, "length": 5, "text": f"第 {k} 版"}}
    assert get(parted, papers={"bible": {}})["papers"]["bible"]["rev"] == 5 and get(parted, papers=[])["papers"] == {"bible": {"rev": 5, "length": 5}}
    write(parted, papers={"bible": None})
    assert get(parted, papers=[])["papers"] == {} and get(parted, papers={"bible": {"rev": 5}})["papers"]["bible"]["text"] == "第 5 版"
    for asked, said in ((["bible"], "'bible' was taken away at rev 6; the text of before is rev 5"), ({"bible": {"rev": 9}}, "'bible': it is at rev 6, there is no rev 9"),
                        ({"bible": 3}, "to read, give the names"), ({"bible": {"rev": 0}}, "to read, give"), ({"bible": {"version": 1}}, "to read, give"), ({"bible": {"last": 0}}, "to read, give")):
        with pytest.raises(ValueError, match=said):
            get(parted, papers=asked)
    with pytest.raises(ValueError, match="taken away at rev 6"):
        write(parted, papers={"bible": None})
    assert write(parted, papers={"bible": "Again"})["papers"] == {"bible": {"rev": 7, "length": 5}}


def test_lines_are_added_at_the_end_of_a_paper(parted):  # noqa: F811
    for rev, length, given in ((1, 4, "一 行"), (2, 14, "two\r\nthree\n"), (3, 15, "")):
        assert write(parted, "One", papers={"One/run": {"append": given}})["papers"] == {"One/run": {"rev": rev, "length": length}}
    texts = ["一 行\n", "一 行\ntwo\nthree\n", "一 行\ntwo\nthree\n\n", "Whole", "Whole\nmore\n", None, "New\n"]
    for given in ("Whole", {"append": "more"}, None, {"append": "New"}):
        write(parted, papers={"One/run": given})
    for rev, want in enumerate(texts, 1):
        if want is not None:
            assert get(parted, papers={"One/run": {"rev": rev}})["papers"]["One/run"] == {"rev": rev, "length": len(want), "text": want}


def test_the_end_of_a_long_journal_is_read_in_one_call(parted):  # noqa: F811
    lines = [f"{k} 任务：区域 {k % 14}" for k in range(20000)]
    write(parted, papers={"run": {"append": "\n".join(lines)}, "short": "a\nb"})
    write(parted, papers={"run": {"append": "after"}})
    whole_text = "\n".join([*lines, "after"]) + "\n"
    r = get(parted, papers={"run": {"last": 40}, "short": {"last": 9}})
    assert r["papers"]["run"] == {"rev": 2, "length": len(whole_text), "from": len(whole_text) - len(r["papers"]["run"]["text"]),
                                  "text": "\n".join([*lines[-39:], "after"]) + "\n"}
    assert "next_offset" not in r and r["papers"]["short"] == {"rev": 1, "length": 3, "text": "a\nb"}
    assert get(parted, papers={"run": {"rev": 1, "last": 1}})["papers"]["run"]["text"] == lines[-1] + "\n"
    got, at = "", 0
    while at is not None:
        r = get(parted, papers={"run": {"rev": 2, "last": 9000}}, offset=at)
        assert r["papers"]["run"]["from"] == whole_text.index(lines[-8999] + "\n") + len(got)
        got, at = got + r["papers"]["run"]["text"], r.get("next_offset")
    assert got.splitlines() == [*lines[-8999:], "after"]


def test_lines_cut_off_by_a_crash_are_written_over(parted):  # noqa: F811
    write(parted, papers={"run": {"append": "one"}})
    folder = next((films.open_film(parted).folder / "papers").iterdir())
    for file in ("1.md", papers.VERSIONS):
        with open(folder / file, "ab") as f:
            f.write(b"1 9")
    assert get(parted, papers=["run"])["papers"]["run"] == {"rev": 1, "length": 4, "text": "one\n"}
    write(parted, papers={"run": {"append": "two"}})
    assert get(parted, papers=["run"])["papers"]["run"] == {"rev": 2, "length": 8, "text": "one\ntwo\n"}


def test_an_edit_of_nodes_carries_papers_or_neither_lands(parted):  # noqa: F811
    out = edit(parted, "One", 1, set={"a.text": "New"}, papers={"One/report": "with it"})
    assert out["part"]["rev"] == 2 and out["papers"] == {"One/report": {"rev": 1, "length": 7}}
    for rev, change in ((1, {"One/report": "late"}), (2, {"plan": "not mine"})):
        with pytest.raises(ValueError):
            edit(parted, "One", rev, set={"a.text": "Late"}, papers=change)
    assert get(parted, papers=["One/report"])["papers"]["One/report"]["text"] == "with it" and films.open_film(parted).rev_of("One") == 2
    assert edit(parted, "Four", 0, add={"d": text()}, papers={"Four/report": "first"})["part"] == {"name": "Four", "rev": 1}
    editing.film({"op": "write", "film": "new", "workflow": whole(), "papers": {"plan": "From the start"}})
    assert get("new", papers=["plan"])["papers"]["plan"]["text"] == "From the start"


@pytest.mark.parametrize("part, given, said", [
    ("One", {"plan": "x"}, "paper 'plan' belongs to the whole film, outside part 'One'"), ("One", {"Two/report": "x"}, "'Two/report' belongs to part 'Two'"),
    ("One", {"Two/report": None}, "belongs to part 'Two'"), ("One/Inner", {"One/report": "x"}, "belongs to part 'One', outside part 'One/Inner'"),
    ("One", {"One": "x"}, "belongs to the whole film"), ("", {"One/Inner/report": "x"}, "belongs to part 'One/Inner', outside the outer canvas"),
    ("Tow", {"Tow/report": "x"}, "no part 'Tow' .did you mean Two"), (None, {"a//b": "x"}, "a paper's name is"), (None, {"": "x"}, "a paper's name is"),
    (None, {"plan": 3}, "a paper is a text"),
    (None, {"plan": {"append": 3}}, "a paper is a text"), (None, {"plan": {"add": "x"}}, "a paper is a text"),
    ("One", {"Two/run": {"append": "x"}}, "'Two/run' belongs to part 'Two'"), (None, {"gone": None}, "no paper 'gone'"), (None, ["plan"], "to write, give")])
def test_a_paper_of_another_is_refused_with_its_owner(parted, part, given, said):  # noqa: F811
    with pytest.raises(ValueError, match=said):
        write(parted, part, papers=given)
    assert "papers" not in get(parted)


def test_a_part_that_has_papers_and_no_nodes_yet_writes_its_own(parted):  # noqa: F811
    with pytest.raises(ValueError, match="no part 'S/A'"):
        write(parted, "S/A", papers={"S/A/contract": "x"})
    write(parted, papers={"S/A/scene": "A place", "S/B/scene": "Another", "bible": "x"})
    for part in ("S/A", "S/B"):
        assert write(parted, part, papers={f"{part}/contract": part})["part"] == {"name": part, "rev": 0}
        assert set(get(parted, part=part, papers=[])["papers"]) == {f"{part}/contract", f"{part}/scene"}
    write(parted, "S", papers={"S/A/scene": "From the sequence"})
    for part, name, said in (("S/A", "S/B/contract", "'S/B/contract' belongs to part 'S/B', outside part 'S/A'"), ("", "S/A/scene", "belongs to part 'S/A'"),
                             ("S/A", "bible", "belongs to the whole film"), ("S/A", "S/run", "belongs to part 'S'")):
        with pytest.raises(ValueError, match=said):
            write(parted, part, papers={name: "x"})
    assert set(get(parted, part="", papers=[])["papers"]) == {"bible"}


def test_a_part_that_has_papers_and_no_nodes_yet_is_taken_up(parted):  # noqa: F811
    write(parted, papers={"S/brief": "x"})
    write(parted, "S", papers={"S/run": "x", "S/A/scene": "x"})
    write(parted, "S/A", papers={"S/A/run": "x"})
    full = get(parted, part="One")
    for part, below, own in (("S", {"S/A": 0}, {"S/A/run", "S/A/scene", "S/brief", "S/run"}), ("S/A", None, {"S/A/run", "S/A/scene"})):
        r = get(parted, part=part)
        assert r["part"] == {"name": part, "rev": 0} and r["workflow"] == {} and r.get("part_revs") == below and set(r["papers"]) == own
        assert r.keys() - {"papers", "part_revs"} == full.keys() - {"part_revs"} and r["nodes"] == full["nodes"]
    assert get(parted)["part_revs"] == {"": 1, "One": 1, "S": 0, "Two": 1} and get(parted, part="")["part_revs"] == {"One": 1, "S": 0, "Two": 1}
    for part in ("T", "S/B"):
        with pytest.raises(ValueError, match=f"no part '{part}'.*; the film's parts: One, One/Inner, S, S/A, Two"):
            get(parted, part=part)
    assert edit(parted, "S", 0, add={"s": text()})["part"] == {"name": "S", "rev": 1} and set(get(parted, part="S")["workflow"]) == {"s"}


def test_a_long_list_of_papers_comes_in_pages(parted):  # noqa: F811
    write(parted, papers={f"S {k:04}/report": "x" for k in range(1500)})
    for more in ({"papers": []}, {}):
        names, nodes, at = [], {}, 0
        while at is not None:
            r = get(parted, offset=at, **more)
            names, nodes, at = names + list(r.get("papers", {})), nodes | r.get("workflow", {}), r.get("next_offset")
        assert names == [f"S {k:04}/report" for k in range(1500)] and (more or set(nodes) == set(whole()))
    with pytest.raises(ValueError, match="and 1470 more, listed by op get with papers"):
        get(parted, papers=["gone"])


def test_a_long_paper_is_read_in_pages(parted):  # noqa: F811
    long = {"wide": "".join(f"第{i}行：一段话\n" for i in range(5000)), "short": "end", "plain": "".join(f"line {i}\n" for i in range(9000))}
    write(parted, papers=long)
    got, at, pages = dict.fromkeys(long, ""), 0, 0
    while at is not None:
        r = get(parted, papers=list(long), offset=at)
        for name, p in r["papers"].items():
            assert p.get("from", 0) == len(got[name]) and p["length"] == len(long[name])
            got[name] += p["text"]
        assert sum(len(p["text"].encode()) for p in r["papers"].values()) <= films.PAGE
        at, pages = r.get("next_offset"), pages + 1
    assert got == long and pages > 5


def test_names_that_a_folder_cannot_tell_apart_are_papers_of_their_own(parted):  # noqa: F811
    given = {k: k for k in ("Run", "run", "con", "a:b", "a?b", "a/b", "长" * 200, "x" * 300, "papers.json")}
    write(parted, papers=given)
    assert {k: p["text"] for k, p in get(parted, papers=list(given))["papers"].items()} == given


def test_sessions_write_papers_at_the_same_moment(parted):  # noqa: F811
    def turns(part):
        for k in range(20):
            write(parted, part, papers={f"{part}/report": f"{part} {k}"})
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(turns, ("One", "Two", "One/Inner")))
    assert {k: (p["rev"], p["text"]) for k, p in get(parted, papers=["One/report", "Two/report", "One/Inner/report"])["papers"].items()} == {
        "One/report": (20, "One 19"), "Two/report": (20, "Two 19"), "One/Inner/report": (20, "One/Inner 19")}


def test_sessions_add_to_their_own_and_to_one_paper_at_the_same_moment(parted):  # noqa: F811
    def turns(part):
        for k in range(60):
            write(parted, part, papers={f"{part}/run": {"append": f"{part} {k}"}})
            write(parted, papers={"run": {"append": f"{part} {k}"}})
    parts = ("One", "Two", "One/Inner")
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(turns, parts))
    read = {k: p["text"].splitlines() for k, p in get(parted, papers=["run", *(f"{p}/run" for p in parts)])["papers"].items()}
    for part in parts:
        own = [f"{part} {k}" for k in range(60)]
        assert read[f"{part}/run"] == own and [line for line in read["run"] if line.rpartition(" ")[0] == part] == own


def test_papers_leave_the_open_page_alone_and_go_with_the_film(page):  # noqa: F811
    f = opened(page, films.placed(whole()))
    page.log.clear()
    asyncio.run(editing.run({"op": "edit", "film": "one", "part": "One", "papers": {"One/report": "x"}}))
    asyncio.run(editing.run({"op": "get", "film": "one", "papers": ["One/report"]}))
    assert page.log == [] and films.open_film("one").rev == f.rev
    films.remove(f)
    assert not f.folder.exists()
    with pytest.raises(ValueError, match="no film 'one'"):
        papers.put(f, {"plan": "late"}, None)
    assert not f.folder.exists()


def test_the_arguments_take_both_forms():
    schema = tools.table()["c2v_film"]["inputSchema"]
    for given, want in (({"plan": None}, {"plan": None}), ('{"plan": "x"}', {"plan": "x"}), (["plan"], ["plan"]), ('["plan"]', ["plan"])):
        assert args.checked(schema, {"op": "edit", "papers": given})["papers"] == want
    for bad, said in ((3, "papers takes an object"), ("plan", "papers takes a JSON object or array"), ([1.5, {}], r"papers\[1\] takes a string")):
        with pytest.raises(ValueError, match=said):
            args.checked(schema, {"op": "edit", "papers": bad})
    for op, k in (("list", "papers"), ("canvas", "papers")):
        with pytest.raises(ValueError, match=f"op {op} takes no {k}: {k} goes with op"):
            editing.film({"op": op, k: {}})
