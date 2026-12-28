import copy
import os
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pytest

from code2video.media import MediaResolver
from code2video.render import prepare, render_frames, render_range, render_video, reuse
from code2video.render.native import NativeSession, thread
from code2video.render.native.code import client
from code2video.render.native.code.store import Store, linked
from code2video.schema.build import append, composition, layer

pytestmark = pytest.mark.native_only
REPLY = {"notes": ["a note"], "texts": [["字", [0, 0, 5, 5], 1.0, 20.0]], "drawn": [0, 0, 5, 5]}
HEAD = "const g = document.getElementById('stage').getContext('2d'); "
BALL = "function renderAt(t, p) { " + HEAD + "g.fillStyle = p.color; g.beginPath(); g.arc(40 + 60 * t, 90, 30, 0, 7); g.fill(); }"
FALL = "let x = 10, v = 0; function renderAt() { " + HEAD + "v += 2; x += v; g.fillStyle = '#fff'; g.fillRect(x, 80, 20, 20); }"
DOTS = "let n = 0; const dots = []; function renderAt() { " + HEAD + "if (++n % 30 === 0) dots.push(n); g.fillStyle = '#fff'; " \
    "for (const d of dots) g.fillRect(d, 80, 20, 20); }"
COUNT = "let n = 0; function renderAt() { " + HEAD + "n++; g.fillStyle = '#fff'; g.fillRect(n > 50 ? 200 : 20, 80, 20, 20); }"
MIDDLE = "let x = 10; function renderAt(t) { " + HEAD + "if (t > 1.1 && t < 1.9) x += 5; g.fillStyle = '#fff'; g.fillRect(x, 80, 20, 20); }"
LATE = {"ball": FALL, "emitter": DOTS, "counter": COUNT, "middle": MIDDLE}
SKY = "function renderAt(t, p) { " + HEAD + "g.fillStyle = '#13233f'; g.fillRect(0, 0, 320, 90 + 20 * t); }"


def picture(i, side=64):
    return np.random.default_rng(i).integers(0, 255, (side, side, 4), np.uint8)


def files(folder):
    return sorted(p for p in folder.rglob("*") if p.is_file())


def pictures(folder):
    return [p for p in files(folder) if len(p.name) == 64]


def weight(folder):
    return sum(e.stat().st_size for d in os.scandir(folder) for e in os.scandir(d))


def film(title="One", color="#e07a5f", **canvas):
    return composition([layer("code", {"code": SKY}, name="sky"),
                        layer("code", {"code": BALL, "params": {"color": "{{color}}"}}, name="ball"),
                        layer("text", {"text": title, "size": 0.2})],
                       width=320, height=180, fps=10, duration=1.0,
                       params={"color": {"type": "color", "default": color}}, **canvas)


@pytest.fixture
def drawn(monkeypatch):
    calls, call = [], client.call

    def counted(op, args, *a, **k):
        calls.append(op)
        return call(op, args, *a, **k)
    monkeypatch.setattr(client, "call", counted)
    return calls


def images(comp, store=None, **kw):
    return render_range(comp, list(range(10)), transparent=False, store=store, **kw).images


def check(comp, folder, **kw):
    def run():
        s = NativeSession(prepare(comp, resolver=MediaResolver(allow_files=True), **kw), store=Store(folder))
        try:
            return s.check_determinism()
        finally:
            s.close()
    return thread.call(run)


def same(a, b):
    return len(a) == len(b) and all(np.array_equal(x, y) for x, y in zip(a, b))


def fill(s, group, n=100, first=0):
    hits = 0
    for i in range(first, first + n):
        if s.get(s.key(group), s.key(group, i), 64, 64).result():
            hits += 1
        else:
            s.put(s.key(group), s.key(group, i), REPLY, picture(i))
    return hits


def one(tmp_path):
    s = Store(tmp_path / "one")
    fill(s, "one", 1)
    s.close()
    return weight(tmp_path / "one")


def test_pictures_come_back_byte_for_byte(tmp_path):
    s = Store(tmp_path / "layers")
    group, keys = s.key("set"), [s.key("picture", i) for i in range(100)]
    for i, k in enumerate(keys):
        s.put(group, k, {**REPLY, "drawn": [i, 0, 5, 5]}, picture(i))
    s.close()
    s = Store(tmp_path / "layers")
    for i, f in enumerate([s.get(group, k, 64, 64) for k in keys]):
        reply, img = f.result()
        assert reply == {**REPLY, "drawn": [i, 0, 5, 5]} and np.array_equal(img, picture(i))
    assert s.get(group, s.key("another"), 64, 64).result() is None
    s.close()
    assert len(files(tmp_path)) == 100


def test_a_damaged_file_is_drawn_again(tmp_path):
    s = Store(tmp_path)
    key = s.key(1)
    s.put(key, key, REPLY, picture(1))
    s.close()
    f = files(tmp_path)[0]
    whole = f.read_bytes()
    for bad in (b"", whole[:200], whole[:-20], b"\xff" * 300):
        f.write_bytes(bad)
        s = Store(tmp_path)
        assert s.get(key, key, 64, 64).result() is None
        s.put(key, key, REPLY, picture(1))
        s.close()
        assert f.read_bytes() == whole


def test_the_least_recently_used_sets_go_whole(tmp_path):
    folder, size = tmp_path / "layers", one(tmp_path)
    s = Store(folder)
    for n in range(5):
        fill(s, n, 10)
    s.close()
    for n in range(5):
        os.utime(folder / s.key(n), (1_000_000 + n, 1_000_000 + n))
    s = Store(folder, budget=int(40.5 * size))
    assert s.get(s.key(0), s.key(0, 3), 64, 64).result()
    s.close()
    assert len(files(folder)) == 50
    s = Store(folder, budget=int(40.5 * size))
    fill(s, "new", 10)
    s.close()
    assert {p.name: len(files(p)) for p in folder.iterdir()} == {s.key(n): 10 for n in (0, 3, 4, "new")}


@pytest.mark.parametrize("sections, limit, settled", [(3, 200, 200), (4, 250, 200), (4, 150, 100), (3, 320, 300)])
def test_the_sections_of_one_run_do_not_evict_each_other(tmp_path, sections, limit, settled):
    folder, budget = tmp_path / "layers", int((limit + 0.5) * one(tmp_path))
    old = Store(folder)
    fill(old, "another film", 50)
    old.close()
    hits = []
    for _ in range(4):
        held, found = set(), 0
        for n in range(sections):
            s = Store(folder, budget, held)
            found += fill(s, n)
            s.close()
            assert weight(folder) <= budget
        hits.append(found)
    assert hits == [0, settled, settled, settled]
    assert {len(files(p)) for p in folder.iterdir()} <= {50, 100}


def test_a_set_larger_than_the_limit_leaves_nothing_and_takes_nothing(tmp_path):
    folder, budget = tmp_path / "layers", int(200.5 * one(tmp_path))
    s = Store(folder)
    fill(s, "a"), fill(s, "b", 90)
    s.close()
    before = files(folder)
    for _ in range(2):
        s = Store(folder, budget)
        assert fill(s, "large", 300) == 0
        s.close()
        assert files(folder) == before and not (folder / s.key("large")).exists()


def test_the_largest_of_the_sets_being_written_makes_room(tmp_path):
    folder, budget = tmp_path / "layers", int(200.5 * one(tmp_path))
    for hits in (0, 100):
        s, found = Store(folder, budget), 0
        for i in range(300):
            found += fill(s, "small", 1, i) if i < 100 else 0
            fill(s, "large", 1, i)
        s.close()
        assert found == hits and [(p.name, len(files(p))) for p in folder.iterdir()] == [(s.key("small"), 100)]


def test_two_stores_write_read_and_trim_one_folder_at_once(tmp_path):
    def work(seed):
        s = Store(tmp_path, budget=30 * 64 * 64 * 4)
        wrong = 0
        for n in range(200):
            i = int(np.random.default_rng([seed, n]).integers(0, 40))
            kept = s.get(s.key(i % 4), s.key(i), 64, 64).result()
            wrong += kept is not None and not np.array_equal(kept[1], picture(i))
            s.put(s.key(i % 4), s.key(i), REPLY, picture(i))
        s.close()
        return wrong
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(work, range(4))) == [0, 0, 0, 0]
    assert all(len(p.name) == 64 for p in files(tmp_path))


def test_a_text_edit_takes_the_code_layers_from_the_store(tmp_path, drawn):
    drawn.clear()
    first = images(film("One"), tmp_path)
    assert drawn.count("draw") == 20 and len(pictures(tmp_path)) == 20
    drawn.clear()
    client.HOST.stop()
    second = images(film("Two"), tmp_path)
    assert drawn == [] and client.HOST.worker is None
    assert same(second, images(film("Two"))) and not same(first, second)


def test_a_value_a_script_reads_redraws_that_layer_alone(tmp_path, drawn):
    images(film(), tmp_path)
    drawn.clear()
    changed = images(film(), tmp_path, values={"color": "#3a86ff"})
    assert drawn.count("draw") == 10
    assert same(changed, images(film(color="#3a86ff")))


def test_everything_that_changes_the_picture_draws_it_again(tmp_path, drawn):
    images(film(), tmp_path)
    bigger, faster, code = film(), film(), film()
    bigger["canvas"]["width"] = 640
    faster["canvas"]["fps"] = 20
    code["layers"][1]["params"]["code"] = BALL.replace("30, 0", "31, 0")
    for comp, n in ((bigger, 20), (faster, 20), (code, 10)):
        drawn.clear()
        images(comp, tmp_path)
        assert drawn.count("draw") == n


def test_an_asset_with_other_contents_draws_the_layer_again(tmp_path, drawn):
    from PIL import Image
    code = "function renderAt() { " + HEAD + "g.drawImage(assets[0], 0, 0); }"
    pic = tmp_path / "a.png"
    comp = composition([layer("code", {"code": code, "assets": [f"file:{pic}"]})], width=64, height=64, fps=10, duration=1.0)
    out = []
    for c in ("red", "blue", "red"):
        Image.new("RGB", (64, 64), c).save(pic)
        drawn.clear()
        out.append((images(comp, tmp_path / "layers", resolver=MediaResolver(allow_files=True))[0][30, 30].tolist(),
                    drawn.count("draw")))
    assert out == [([254, 0, 0], 10), ([0, 0, 254], 10), ([254, 0, 0], 0)] or \
        out == [([255, 0, 0], 10), ([0, 0, 255], 10), ([255, 0, 0], 0)]


SWING = {"v": 1, "kind": "oscillator", "params": {"amplitude": 0.2, "offset": 0.5}}
CHAINS = {"effects": [("effect", {"name": "glow"}), ("transform", {"x": 0.4, "rotation": 20, "opacity": 0.7})],
          "mask": [("mask", {"mode": "layer", "source": layer("code", {"code": SKY})})],
          "remap": [("timeRemap", {"speed": 0.5})],
          "echo": [("echo", {"count": 3})],
          "layer blur": [("transform", {"x": SWING, "motion_blur": True})]}


def changed(how):
    comp = film()
    if how == "frame blur":
        comp["canvas"]["motion_blur"] = {"samples": 4, "shutter": 180}
    elif how == "group":
        comp["layers"] = [append(layer("group", {}, children=comp["layers"]), "effect", {"name": "blur"})]
    else:
        for kind, params in CHAINS[how]:
            comp["layers"][1] = append(comp["layers"][1], kind, params)
    return comp


@pytest.mark.parametrize("how", ["effects", "mask", "remap", "echo", "layer blur", "frame blur", "group"])
def test_what_is_done_to_the_picture_needs_no_rule(tmp_path, drawn, how):
    comp = changed(how)
    plain = images(comp)
    first = images(comp, tmp_path)
    drawn.clear()
    edited = copy.deepcopy(comp)
    assert same(first, plain) and same(images(edited, tmp_path), plain)
    assert drawn == []


def test_the_determinism_check_draws_for_real(tmp_path, drawn):
    images(film(), tmp_path)
    drawn.clear()
    kept = files(tmp_path)
    assert check(film(), tmp_path)["mismatches"] == [] and drawn.count("draw") == 30
    assert files(tmp_path) == kept and len(pictures(tmp_path)) == 20


def test_videos_and_single_frames_share_the_pictures(tmp_path, drawn):
    folder = tmp_path / "layers"
    render_video(film(), tmp_path / "a.mp4", store=folder)
    drawn.clear()
    render_frames(film("Two"), [0.0, 0.5], store=folder)
    render_video(film("Three"), tmp_path / "b.mp4", store=folder, determinism=False)
    assert drawn == []


def test_a_session_without_a_folder_keeps_nothing(tmp_path, drawn):
    images(film())
    images(film())
    assert drawn.count("draw") == 40 and files(tmp_path) == []


def test_the_folder_is_beside_the_kept_renders(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "folder_paths", SimpleNamespace(
        get_system_user_directory=lambda name: str(tmp_path / f"__{name}")))
    assert reuse.layers() == tmp_path / "__code2video" / "layers"


def test_a_note_of_a_script_is_said_again(tmp_path):
    code = SKY.replace("{ const", "{ console.warn('thin line'); const")
    comp = composition([layer("code", {"code": code})], width=320, height=180, fps=10, duration=1.0)
    said = [render_range(comp, [0, 1], transparent=False, store=tmp_path).warnings for _ in range(2)]
    assert said[0] == said[1] and any("thin line" in w for w in said[1])


def stateful(code, seconds=8.0):
    return composition([layer("code", {"code": LATE[code]}, name=code)], width=320, height=180, fps=10, duration=seconds)


def film_bytes(comp, path, **kw):
    render_video(comp, path, **kw)
    return path.read_bytes()


def stopped(comp, path, at, **kw):
    def stop(i, n):
        if i == at:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        render_video(comp, path, progress=stop, **kw)


@pytest.mark.parametrize("look", [False, True], ids=["", "look"])
@pytest.mark.parametrize("code", list(LATE))
def test_a_stopped_render_leaves_no_wrong_picture(tmp_path, drawn, code, look):
    folder, comp, kw = tmp_path / "layers", stateful(code), {"determinism": code != "ball"}
    plain = film_bytes(comp, tmp_path / "plain.mp4", **kw)
    stopped(comp, tmp_path / "stopped.mp4", 30, store=folder, **kw)
    assert len(pictures(folder)) in (30, 31)
    for n in range(3):
        if look:
            render_frames(comp, [6.0], store=folder)
        drawn.clear()
        assert film_bytes(comp, tmp_path / "a.mp4", store=folder, **kw) == plain
        assert drawn.count("draw") == (0 if n else 80) + (15 if kw["determinism"] else 0)
        assert len(pictures(folder)) == 80


@pytest.mark.parametrize("code", list(LATE))
def test_a_picture_lost_from_a_whole_set_is_drawn_in_order(tmp_path, drawn, code):
    comp = stateful(code)
    plain = render_range(comp, list(range(80)), transparent=False).images
    render_range(comp, list(range(80)), transparent=False, store=tmp_path)
    whole = {p: p.read_bytes() for p in pictures(tmp_path)}
    list(whole)[40].write_bytes(b"")
    drawn.clear()
    assert same(render_range(comp, list(range(80)), transparent=False, store=tmp_path).images, plain)
    assert drawn.count("draw") == 80 and {p: p.read_bytes() for p in pictures(tmp_path)} == whole


def test_a_worker_that_is_replaced_goes_on_in_order(tmp_path):
    comp = stateful("ball", 1.0)
    plain = render_range(comp, list(range(10)), transparent=False).images

    def run():
        s = NativeSession(prepare(comp, resolver=MediaResolver()), store=Store(tmp_path))
        s.code.first = 0
        try:
            return [(client.HOST.stop() if n == 5 else None, s.frame(n))[1] for n in range(10)]
        finally:
            s.close()
    assert same(thread.call(run), plain) and same(render_range(comp, list(range(10)), transparent=False, store=tmp_path).images, plain)


def test_single_frames_and_later_ranges_read_and_never_write(tmp_path, drawn):
    comp, times = stateful("ball", 1.0), [n / 10 for n in range(10)]
    plain = render_frames(comp, times).images
    late = render_range(comp, [4, 5, 6], transparent=False).images
    for _ in range(2):
        assert same(render_frames(comp, times, store=tmp_path).images, plain)
        assert same(render_range(comp, [4, 5, 6], transparent=False, store=tmp_path).images, late)
    assert files(tmp_path) == []
    assert same(images(comp, tmp_path), plain) and len(pictures(tmp_path)) == 10
    drawn.clear()
    assert same(render_frames(comp, [0.7, 0.2], store=tmp_path).images, [plain[7], plain[2]])
    assert same(render_range(comp, [4, 5, 6], transparent=False, store=tmp_path).images, plain[4:7])
    assert drawn == [] and len(pictures(tmp_path)) == 10


def test_a_range_over_a_whole_later_layer_keeps_it(tmp_path, drawn):
    comp = composition([layer("code", {"code": FALL}, start=1.0, duration=1.0)], width=320, height=180, fps=10, duration=3.0)
    plain = render_range(comp, list(range(30)), transparent=False).images
    assert same(render_range(comp, list(range(10, 25)), transparent=False, store=tmp_path).images, plain[10:25])
    assert len(pictures(tmp_path)) == 10
    drawn.clear()
    assert same(render_range(comp, list(range(30)), transparent=False, store=tmp_path).images, plain) and drawn == []


@pytest.mark.parametrize("chain", [("transform", {"opacity": {"v": 1, "kind": "keyframes", "params": {"keys": [
    {"t": 0, "value": 0, "easing": "hold"}, {"t": 0.5, "value": 1}]}}}), ("timeRemap", {"speed": 0.5})], ids=["hidden", "slow"])
def test_what_a_script_was_called_for_before_is_part_of_the_set(tmp_path, chain):
    comp, edited = stateful("ball", 1.0), stateful("ball", 1.0)
    edited["layers"][0] = append(edited["layers"][0], *chain)
    for c in (comp, edited, comp, edited):
        assert same(images(c, tmp_path), images(c))


def test_a_value_that_moves_is_read_back(tmp_path, drawn):
    comp = film()
    comp["layers"][1]["params"]["params"]["color"] = SWING
    comp["layers"][1]["params"]["code"] = BALL.replace("p.color", "'#fff'").replace("90, 30", "90, 90 * p.color")
    plain = images(comp)
    images(comp, tmp_path)
    drawn.clear()
    assert same(images(comp, tmp_path), plain) and drawn == []


def test_the_renders_of_one_prompt_share_what_stays(monkeypatch):
    now = [None]
    monkeypatch.setitem(sys.modules, "comfy_execution", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "comfy_execution.utils", SimpleNamespace(
        get_executing_context=lambda: now[0] and SimpleNamespace(prompt_id=now[0])))
    assert reuse.held() is not reuse.held()
    now[0] = "a"
    first = reuse.held()
    now[0] = "b"
    assert reuse.held() is not first
    now[0] = "a"
    assert reuse.held() is first


def test_only_the_files_of_the_store_are_cleaned_up(tmp_path):
    s = Store(tmp_path, budget=1)
    key = s.key(1)
    mine = [tmp_path / key / "notes.txt", tmp_path / key / f"{key}.txt", tmp_path / key / key.upper()[:-1] / key,
            tmp_path / "mydir" / key, tmp_path / key[:2] / key, tmp_path / s.key(2)]
    own = [tmp_path / key / s.key(3), tmp_path / key / f"{key}.12-34"]
    for f in (*mine, *own):
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_bytes(b"12")
    s.trim()
    s.close()
    assert files(tmp_path) == sorted(mine)

    def entry(mode, flags):
        return SimpleNamespace(stat=lambda follow_symlinks: SimpleNamespace(st_mode=mode, st_file_attributes=flags))
    assert linked(entry(stat.S_IFDIR, stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT))
    assert linked(entry(stat.S_IFLNK, 0)) and not linked(entry(stat.S_IFDIR, stat.FILE_ATTRIBUTE_DIRECTORY))
