from __future__ import annotations

import asyncio
import hashlib
import json
import time

import pytest

from code2video.agent.client import Stopped
from code2video.catalogue import _comfy_on_path

_comfy_on_path()
from code2video import apps3d  # noqa: E402
from code2video.apps3d import results  # noqa: E402
from code2video.apps3d.app import App, Made  # noqa: E402
from code2video.mcp import editing, films, guide, jobs, modelling, models, publishing, rendering, server, tools  # noqa: E402
from code2video.render.blender import find  # noqa: E402
from code2video.vendor.agentkit import shared_tools  # noqa: E402

pytestmark = pytest.mark.neutral
BLENDER = pytest.mark.skipif(not find.candidates(), reason="no Blender here")
BOX = {"name": "stand_leg", "type": "mesh", "box": [[0, 0, 0], [1, 2, 3]], "triangles": 12, "instances": 0, "instance_triangles": 0, "hidden": False}
FOUND = {"objects": [BOX], "cameras": [], "lamps": [], "needs_python": [], "animation": None, "caches": [], "fps": 24, "missing_files": []}


class Paper(App):
    name, language, makes = "paper", "one word a line", (".blend",)

    def __init__(self):
        self.stopped, self.ran = [], []

    def found(self):
        return {"version": "1"}

    def run(self, script, modules, shared, folder, facts, job):
        text = script.read_text(encoding="utf-8")
        self.ran.append(text)
        try:
            for line in text.splitlines():
                job.beat(line)
                if line == "wait":
                    while True:
                        job.beat()
                        time.sleep(0.01)
                if line == "fail":
                    return Made("said", {"problem": "Oops: no", "at": [[str(script), 2, "fail"], ["elsewhere.py", 9, "x"]]})
            (folder / "made.blend").write_text(text, encoding="utf-8")
            return Made(text, None, folder / "made.blend")
        except Stopped:
            self.stop(job)
            raise

    def stop(self, job):
        self.stopped.append(job.text)


@pytest.fixture
def home(tmp_path, monkeypatch):
    import folder_paths
    for name in ("user", "input", "output"):
        monkeypatch.setattr(folder_paths, f"{name}_directory", str(tmp_path / name))
    monkeypatch.setattr(jobs, "_jobs", {})
    monkeypatch.setattr(modelling, "_facts", lambda film, part: {"fps": 24, "frames": 48})
    films.save(films.Film("stall"), {"comp": {"class_type": "C2V_Composition", "inputs": {"duration": 2}}}, None)
    yield tmp_path
    for j in jobs.stop("stall"):
        j.done.exception(5)


@pytest.fixture
def paper(home, monkeypatch):
    app = Paper()
    monkeypatch.setattr(apps3d, "APPS", (app,))
    monkeypatch.setattr(results, "READERS", {".blend": lambda file, job: FOUND})
    return app


def call(**a) -> dict:
    return asyncio.run(modelling.run({"film": "stall", "part": "Market/Stall", **a}))


def test_a_script_is_kept_changed_and_taken_back(home, paper):
    r = call(name="stand", script="legs\r\ntop", modules={"cloth": "red"})
    assert r["ok"] and r["src"] == "input:code2video/stall/models/Market/Stall/stand.blend" and r["run"] == 1
    assert (home / "input/code2video/stall/models/Market/Stall/stand.blend").read_text() == "legs\ntop"
    assert r["box_in_the_film"] == [[0, 0, -2], [1, 3, 0]] and [o["name"] for o in r["objects"]] == ["stand_leg"]
    assert call(replace=[{"old": "top", "new": "roof"}, {"old": "red", "new": "blue"}])["printed"] == "legs\nroof"
    with pytest.raises(ValueError, match="there once; nothing was changed"):
        call(replace=[{"old": "roof", "new": "lid"}, {"old": "gone", "new": ""}])
    kept = call(read=True)
    assert kept["script"] == "legs\nroof" and kept["modules"] == {"cloth.py": "blue"} and [h["run"] for h in kept["history"]] == [1, 2]
    assert call(back=1)["run"] == 3 and call(read=True)["modules"] == {"cloth.py": "red"}
    assert call()["run"] == 4 and paper.ran[-1] == "legs\ntop"
    with pytest.raises(ValueError, match="has no run 9"):
        call(back=9)


def test_an_error_names_the_line_and_leaves_the_last_model(paper):
    call(name="stand", script="legs")
    r = call(script="legs\nfail")
    assert not r["ok"] and r["error"] == {"problem": "Oops: no", "file": "script.py", "line": 2, "code": "fail"} and r["still_there"].endswith("of run 1")
    assert call(read=True)["state"] == "failed"


@pytest.mark.parametrize(("a", "said"), [
    ({"name": "stand"}, "has no script yet"), ({"script": "x"}, "give the new one a name"), ({"name": "a b", "script": "x"}, "letters, digits"),
    ({"name": "stand", "script": "x", "back": 1}, "give one of them"), ({"name": "stand", "script": "x", "modules": {"random": "x"}}, "a module of its own"),
    ({"name": "stand", "script": "x", "modules": {"../x": "x"}}, "as Python imports it"), ({"name": "stand", "script": "x", "app": "chisel"}, "found: paper"),
    ({"part": "", "script": "x"}, "nothing runs there"), ({"part": ""}, "give modules"), ({"part": "Attic", "read": True}, "no part 'Attic'")])
def test_what_is_asked_wrongly_is_told(paper, a, said):
    with pytest.raises(ValueError, match=said):
        call(**a)


def test_shared_modules_name_the_models_that_ran_before_them(paper):
    assert call(part="", modules={"measures": "W = 1"}) == {"film": "stall", "part": "", "shared": ["measures.py"]}
    call(name="stand", script="legs")
    r = call(part="", replace=[{"old": "1", "new": "2"}])
    assert r["ran_with_other_shared_modules"] == [{"name": "stand", "part": "Market/Stall"}]
    r = call(part="", read=True)
    assert r["modules"] == {"measures.py": "W = 2"} and [m["name"] for m in r["models"]] == ["stand"]


def test_a_model_is_its_part_and_its_name(home, paper):
    parts = {"Market/Stall": "legs", "Port/Stall": "crates", "第一场/桌: 旧": "wood"}
    made = {part: call(part=part, name="stand", script=text) for part, text in parts.items()}
    assert [r["run"] for r in made.values()] == [1, 1, 1] and len({r["src"] for r in made.values()}) == 3
    for part, text in parts.items():
        assert (home / "input" / made[part]["src"].removeprefix("input:")).read_text(encoding="utf-8") == call(part=part, read=True)["script"] == text
    assert {m["part"] for m in call(part="Market", read=True)["models"]} == {"Market/Stall"}
    r = call(part="Port/Stall", name="stand", script="wait", wait=0.2)
    assert r["state"] == "running" and call(name="stand")["run"] == 2


def test_a_film_goes_on_with_the_versions_it_began_with(paper, monkeypatch):
    assert "notes" not in call(name="stand", script="legs")
    monkeypatch.setattr(paper, "found", lambda: {"version": "2"})
    r = call(name="stand")
    assert "used paper 2, and the film is pinned to paper 1" in r["notes"][0]
    assert [h["app_version"] for h in call(read=True)["history"]] == ["1", "2"]
    assert call(part="", pin=True)["pinned"]["paper"] == "2" and "notes" not in call(name="stand")


def written(file, to, files_before, files, job):
    to.write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    return []


class Asked(list):
    status = 503


@pytest.fixture
def library(paper, monkeypatch, tmp_path):
    glb = tmp_path / "x.glb"
    glb.write_text("glb")
    asked = Asked()

    def ask(path, method="GET", body=None):
        asked.append((method, path.split("?")[0], body))
        return asked.status, {"assets": [{"id": "7", "name": "x", "loader_path": f"code2video/assets/lamp/{path.split('name_contains=')[-1].split('&')[0]}", "user_metadata": {"own": 1}}]}
    monkeypatch.setattr(results, "PUBLISHERS", {".blend": written})
    monkeypatch.setattr(publishing.convert, "converted", lambda src, folder, media: (glb, glb))
    monkeypatch.setattr(publishing, "_ask", ask)
    return asked


def test_a_published_version_never_changes_and_outlives_the_film(home, library, monkeypatch):
    monkeypatch.setattr(server, "session", lambda: "me")
    films.save(films.Film("cast"), {"comp": {"class_type": "C2V_Composition", "inputs": {}}}, None, made_by="me")
    hero = {"film": "cast", "part": "assets/character/hero"}
    call(**hero, name="body", script="thin")
    one = call(**hero, name="body", publish="hero")
    assert one["version"] == 1 and one["src"] == "input:code2video/assets/hero/hero.v1.blend" and "tagged" not in one and len(library) == 1
    assert call(**hero, publish="hero")["already"]
    call(**hero, script="stout")
    assert call(**hero, publish="hero")["version"] == 2
    at = home / "input/code2video/assets/hero"
    assert [(at / f"hero.v{n}.blend").read_text() for n in (1, 2)] == ["thin", "stout"]
    facts = json.loads((at / "hero.v2.json").read_text(encoding="utf-8"))
    assert facts["made_from"] | {"run": 2, "part": "assets/character/hero", "app": "paper", "app_version": "1"} == facts["made_from"] and facts["triangles"] == 12
    call(**hero, name="body", script="fail")
    assert call(**hero, publish="hero")["made_from_run"] == 2
    call(**hero, name="never", script="fail")
    with pytest.raises(ValueError, match="nothing to publish"):
        call(**hero, name="never", publish="hero")
    editing._delete(films.Film("cast"))
    assert not films.produced("cast").exists() and sorted(p.name for p in at.iterdir()) == [f"hero.v{n}.{x}" for n in (1, 2) for x in ("blend", "glb", "json")]


def test_comfyuis_assets_are_told_of_a_version(library):
    library.status = 200
    call(part="assets/prop/lamp", name="lamp", script="x")
    assert call(part="assets/prop/lamp", publish="lamp")["tagged"]
    tags = [body["tags"] for method, path, body in library if path.endswith("/tags")]
    assert tags == [["code2video", "asset:lamp", "kind:prop", "v:1"]] * 3
    assert all(body["user_metadata"].keys() == {"own", "code2video"} for method, path, body in library if method == "PUT")


@pytest.mark.parametrize(("a", "said"), [({"publish": "../x"}, "an asset's name"), ({"publish": "hero", "script": "x"}, "give it without script"), ({"pin": True}, "for the whole film")])
def test_a_publish_asked_wrongly_is_told(library, a, said):
    call(name="stand", script="legs")
    with pytest.raises(ValueError, match=said):
        call(**a)


def test_a_scene_names_a_version_of_an_asset_and_not_its_working_file():
    def shown(part, src):
        return [f.where for f in models.loose_assets({"m": {"class_type": "C2V_3DModel", "_meta": {"part": part}, "inputs": {"src": src}}})]
    work = "input:code2video/cast/models/assets/character/hero/body.blend"
    assert shown("One/Bench", work) == ["node m (C2V_3DModel)"] and shown("assets/character/hero", work) == []
    assert shown("One/Bench", "code2video/assets/hero/hero.v1.blend [input]") == shown("One/Bench", "input:code2video/cast/models/Two/Bench/body.blend") == []


def test_a_long_script_is_joined_replaced_and_cancelled(paper, monkeypatch):
    a = {"name": "stand", "script": "legs\nwait"}
    r = call(**a, wait=0.3)
    assert r["state"] == "running" and r["progress"] == "wait" and '"name": "stand"' in r["next"] and "legs" not in r["next"]
    assert call(**a, wait=0)["state"] == call(name="stand", wait=0)["state"] == "running" and len(paper.ran) == 1
    assert call(name="stand", script="legs")["run"] == 2 and paper.stopped == ["wait"]
    call(name="stand", script="wait", wait=0.2)
    call(part="Market/Street", name="lamp", script="wait", wait=0.2)
    monkeypatch.setattr(server, "address", lambda: "http://here:8188")
    assert rendering.cancel({"film": "stall", "part": "Market/Stall"})["stopped"] == [{"what": "model", "at": "wait"}]
    assert call(name="stand", read=True)["state"] == "stopped" and call(part="Market/Street", read=True)["state"] == "running"


def test_an_allowance_counts_scripts_and_a_refused_one_is_not_kept(paper):
    films.save(films.open_film("stall"), {"leg": {"class_type": "C2V_3DPrimitive", "_meta": {"part": "Leg"}, "inputs": {}}}, 1)
    editing.film({"op": "edit", "film": "stall", "part": "", "allowance": {"Leg": 60}})
    assert 59 < call(part="Leg", name="leg", script="one")["left"] <= 60
    editing.film({"op": "edit", "film": "stall", "part": "", "allowance": {"Leg": 0}})
    for ask in ({"script": "two"}, {"replace": [{"old": "one", "new": "two"}]}, {"publish": "leg"}, {}):
        with pytest.raises(ValueError, match="part 'Leg' of film stall has used up its allowance"):
            call(part="Leg", name="leg", **ask)
    kept = call(part="Leg", name="leg", read=True)
    assert (kept["script"], kept["runs"], paper.ran) == ("one", 1, ["one"])


def test_two_scripts_run_at_once(paper):
    for i in range(3):
        call(part=f"P{i}", name=f"m{i}", script="wait", wait=0)
    end = time.monotonic() + 5
    while time.monotonic() < end and not (waits := [r["progress"] for i in range(3) if "scripts run at once" in (r := call(part=f"P{i}", wait=0))["progress"]]):
        time.sleep(0.05)
    assert len(waits) == 1 and len(paper.ran) == 2


def test_a_film_takes_its_models_along_and_a_delivered_one_leaves_them(home, paper, monkeypatch):
    monkeypatch.setattr(server, "session", lambda: "me")
    for name, delivered in (("one", None), ("two", "Two")):
        films.save(films.Film(name), {"comp": {"class_type": "C2V_Composition", "inputs": {}}}, None, made_by="me", delivered=delivered)
        call(film=name, name="stand", script="legs")
        r = editing._delete(films.Film(name))
        assert not (films.root() / name).exists() and films.produced(name).is_dir() == bool(delivered) and ("models" in r.get("stays", "")) == bool(delivered)


def left(home) -> list[str]:
    return sorted(p.relative_to(home).as_posix() for top in (films.root() / "stall" / "models", films.produced("stall")) for p in top.rglob("*") if p.is_file())


def test_models_are_removed_by_their_part_and_by_the_lead(home, paper):
    for part, name in (("rover/DIF", "a"), ("rover/DIF", "b"), ("rover/DIF/Bolt: 1", "a"), ("rover/DIFF", "a"), ("rover", "DIF"), ("rover/DIF/a.old", "a"), ("Port", "c")):
        call(part=part, name=name, script="legs", modules={"cloth": "red"})
    cache = films.produced("stall") / "rover/DIF/a.files/1"
    cache.mkdir(parents=True)
    (cache / "bake.vdb").write_text("x")
    before = left(home)
    with pytest.raises(ValueError, match="no model 'c' in part 'rover/DIF'; it has: "):
        call(part="rover/DIF", remove=["a", "c"])
    with pytest.raises(ValueError, match="give it without name"):
        call(part="rover/DIF", name="a", remove=["a"])
    assert left(home) == before
    call(part="rover", remove=["DIF"])
    assert left(home) == [p for p in before if "/rover/DIF.blend" not in p and not p.partition("/models/rover/DIF/")[2].startswith(("script", "cloth", "runs", "result"))]
    before = left(home)
    r = call(part="rover/DIF", remove=["a", "Bolt: 1/a"])
    assert r["removed"] == [{"name": "a", "part": "rover/DIF"}, {"name": "a", "part": "rover/DIF/Bolt: 1"}] and [(m["part"], m["name"]) for m in r["models"]] == [("rover/DIF/a.old", "a"), ("rover/DIF", "b")]
    assert left(home) == [p for p in before if "Bolt" not in p and not p.partition("/rover/DIF/")[2].startswith(("a/", "a.blend", "a.files"))]
    assert len(call(part="", remove=["rover/DIF/b", "rover/DIF/a.old/a", "rover/DIFF/a", "Port/c"])["removed"]) == 4
    assert left(home) == [] and not films.produced("stall").exists() and call(part="", read=True)["models"] == []
    assert call(part="Port", name="c", script="legs")["run"] == 1


def test_a_model_that_is_shown_is_not_removed(home, paper):
    for name in ("stand", "spare"):
        call(name=name, script="legs")
    film = films.Film("stall")
    node = {"class_type": "C2V_3DModel", "_meta": {"part": "Port"}, "inputs": {"src": "code2video\\stall\\models\\Market\\Stall\\stand.blend [input]"}}
    film = films.save(film, {**film.workflow(), "m": node}, film.rev)
    before = left(home)
    with pytest.raises(ValueError, match=r"stand is shown by node m \(C2V_3DModel\) in part 'Port'. Nothing was removed"):
        call(remove=["spare", "stand"])
    films._put(films.deliveries("stall") / "Stall_v1.json", json.dumps(film.workflow()))
    films.save(film, {k: n for k, n in film.workflow().items() if k != "m"}, film.rev)
    with pytest.raises(ValueError, match="stand is shown by the delivered Stall_v1.json"):
        call(remove=["stand"])
    assert left(home) == before and call(remove=["spare"])["removed"] == [{"name": "spare", "part": "Market/Stall"}]


def test_a_script_that_runs_is_stopped_before_its_model_is_removed(home, paper):
    assert call(name="stand", script="legs\nwait", wait=0.3)["state"] == "running"
    assert call(remove=["stand"])["removed"] == [{"name": "stand", "part": "Market/Stall", "stopped": "its script was running"}]
    assert len(paper.stopped) == 1 and left(home) == []


def test_a_published_version_stays_when_its_model_is_removed(home, library):
    call(name="stand", script="legs")
    call(name="stand", publish="stall")
    kept = sorted(publishing.folder("stall").rglob("*"))
    assert call(remove=["stand"])["removed"][0]["published_versions_stay"] == {"stall": 1}
    assert kept and sorted(publishing.folder("stall").rglob("*")) == kept


def test_a_render_is_old_when_a_model_was_built_again(paper):
    call(name="stand", script="legs")
    film = films.Film("stall")
    film = films.save(film, {**film.workflow(), "m": {"class_type": "C2V_3DModel", "inputs": {"src": "code2video/stall/models/Market/Stall/stand.blend [input]"}}}, film.rev)
    film.put("render.json", {"version": film.version(film.workflow())})
    assert film.of_now("render.json")
    call(name="stand", script="legs\nmore")
    assert film.of_now("render.json") is None


def test_the_contract_of_the_film_is_held_against_the_model(paper):
    film = films.Film("stall")
    text = 'Words.\n```json\n{"Market/Stall": {"box": [[0, 0, -3], [1, 2, 0]], "prefix": "stall_", "note": "x"}}\n```\n'
    folder = film.folder / "papers" / f"contract-{hashlib.sha256(b'Market/contract').hexdigest()[:16]}"
    films._put(folder / "1.md", "old")
    (folder / "2.md").write_bytes((text + "not yet told").encode())
    (folder / "versions.txt").write_bytes(b"".join(f"{n} {size} {size}".ljust(47).encode() + b"\n" for n, size in ((1, 3), (2, len(text)))))
    assert "contract" not in call(name="stand", script="legs")
    film.put("papers.json", {"Market/contract": "", "Port/contract": ""})
    r = call(name="stand")["contract"]
    assert r["outside_the_box"] == r["without_the_prefix"] == ["stand_leg"] and r["paper"] == "Market/contract"


def test_many_objects_are_paged_and_alike_ones_are_one_row(paper, monkeypatch):
    objects = [{**BOX, "name": f"peg_{i}", "box": [[i, 0, 0], [i + 1, 1, 1]]} for i in range(50)] + [{**BOX, "name": "x" * 200 + chr(97 + i % 26) * i} for i in range(1, 300)]
    monkeypatch.setattr(results, "READERS", {".blend": lambda file, job: {**FOUND, "objects": objects}})
    r = call(name="stand", script="legs")
    assert r["objects"][0] == {"name": "peg_#", "count": 50, "first": "peg_0", "last": "peg_49", "type": "mesh", "box": [[0, 0, 0], [50, 1, 1]], "triangles": 600}
    assert "offset" in r["more_objects"] and len(json.dumps(r)) < 45000
    at, names = 0, []
    while at is not None:
        page = call(read=True, offset=at)
        names += [o["name"] for o in page.get("objects", [])]
        at = page.get("next_offset")
    assert len(names) == 300
    rest = call(read=True, offset=int(r["more_objects"].split()[-1]))["objects"]
    assert rest[0]["name"] == names[len(r["objects"])]


def test_the_setting_turns_it_off(home, paper):
    films._put(films.user_folder() / "comfy.settings.json", '{"Code2Video.ModelScripts": false}')
    with pytest.raises(ValueError, match="turned off in ComfyUI's settings"):
        call(name="stand", script="legs")


def test_without_an_application_it_says_so(home, monkeypatch):
    monkeypatch.setattr(find, "candidates", lambda: [])
    with pytest.raises(ValueError, match="no 3D application was found"):
        call(name="stand", script="legs")
    monkeypatch.setattr(server, "address", lambda: "http://here:8188")
    (home / "input").mkdir()
    assert guide._server()["applications_3d"] == []


def test_the_apps_get_the_tool():
    shared_tools.register("code2video-test", tools.table)
    try:
        assert "c2v_model" in shared_tools.tools()
    finally:
        shared_tools.unregister("code2video-test")


SCRIPT = """import bpy
import measures
c = bpy.app.driver_namespace["c2v"]
print("fps", c["fps"], bpy.context.scene.render.fps, bpy.context.scene.frame_end)
bpy.ops.mesh.primitive_cube_add(size=measures.W, location=(0, 5, 1))
cube = bpy.context.object
cube.name = "stall_box"
cube.driver_add("location", 0).driver.expression = "__import__('math').sin(frame)"
bpy.ops.curve.primitive_bezier_circle_add()
bpy.context.object.name = "stall_ring"
bpy.context.object.data.bevel_depth = 0.1
bpy.ops.object.empty_add()
bpy.context.object.name = "stall_copies"
bpy.context.object.instance_type = "COLLECTION"
bpy.context.object.instance_collection = kept = bpy.data.collections.new("kept")
kept.objects.link(cube)
bpy.ops.object.camera_add()
image = bpy.data.images.new("painted", 4, 4)
image.pixels = [0.25] * 64
image.use_fake_user = True
bpy.app.handlers.frame_change_post.append(lambda *_: None)
"""


@BLENDER
def test_blender_builds_a_model_and_the_pack_reads_it(home):
    call(part="", modules={"measures": "W = 2.0"})
    r = call(name="stand", script=SCRIPT)
    assert r["ok"], r
    assert r["printed"] == "fps 24 24 47" and r["cameras"] == ["Camera"] and len(r["needs_python"]) == 2
    by = {o["name"]: o for o in r["objects"]}
    assert by["stall_box"]["box"] == [[-1, 4, 0], [1, 6, 2]] and by["stall_box"]["triangles"] == 12
    assert "instances" not in by["stall_ring"] and by["stall_ring"]["triangles"] > 0
    assert by["stall_copies"]["instances"] == 1 and by["stall_copies"]["box"] == [[-1, 4, 0], [1, 6, 2]] and r["instances"] == 1
    assert [p.name for p in (films.produced("stall") / "Market/Stall").iterdir()] == ["stand.blend"]
    r = call(replace=[{"old": "measures.W", "new": "measures.H"}])
    assert r["error"]["line"] == 5 and "AttributeError" in r["error"]["problem"] and "Traceback" in r["printed"]
    assert "ended before" in call(script="import sys\nsys.exit()")["error"]["problem"]


@BLENDER
def test_a_cancelled_script_takes_its_processes_along(home, tmp_path):
    import psutil
    call(name="stand", wait=0, script="import os, subprocess, sys, time\nexe = os.path.join(sys.prefix, 'bin', 'python' + ('.exe' if os.name == 'nt' else ''))\n"
         "p = subprocess.Popen([exe if os.path.exists(exe) else sys.executable, '-c', 'import time; time.sleep(60)'])\nprint('child', p.pid)\ntime.sleep(60)")
    end, child = time.monotonic() + 30, None
    while child is None and time.monotonic() < end:
        said = call(name="stand", wait=0.2)["progress"]
        child = int(said.split()[1]) if said.startswith("child") else None
    assert child and psutil.pid_exists(child)
    for j in jobs.stop("stall"):
        assert isinstance(j.done.exception(20), Stopped)
    assert not psutil.pid_exists(child) or psutil.Process(child).status() == psutil.STATUS_ZOMBIE


CACHED = """import os
import bpy
c = bpy.app.driver_namespace["c2v"]
print(c["frames"], os.listdir(c["cache"]))
im = bpy.data.images.new("strip", 4, 4)
im.source = "GENERATED"
im.filepath_raw = os.path.join(c["cache"], "strip.png")
im.file_format = "PNG"
im.save()
bpy.data.volumes.new("mist").filepath = os.path.join(c["cache"], "mist_01.vdb")
open(os.path.join(c["cache"], "mist_01.vdb"), "w").close()
bpy.data.volumes["mist"].use_fake_user = True
bpy.ops.mesh.primitive_cube_add()
"""


@BLENDER
def test_a_published_version_reads_its_own_copies(home, monkeypatch):
    monkeypatch.setattr(publishing, "_ask", lambda *a: (503, {}))
    hero = {"part": "assets/prop/lamp", "name": "lamp"}
    r = call(**hero, script=CACHED)
    assert r["ok"] and r["printed"].endswith("[]"), r
    call(**hero)
    kept = films.produced("stall") / "assets/prop/lamp/lamp.files"
    assert [p.name for p in kept.iterdir()] == ["2"]
    call(**hero, script="import sys\nopen(sys.modules['bpy'].app.driver_namespace['c2v']['cache'] + '/x', 'w').close()\nfail")
    assert [p.name for p in kept.iterdir()] == ["2"]
    one = call(**hero, publish="lamp")
    assert one["made_from_run"] == 2 and "reads_outside" not in one
    films.produced("stall").rename(home / "gone")
    at = home / "input/code2video/assets/lamp"
    found = results.read(at / "lamp.v1.blend", jobs.Job("stall", "model", ""))
    assert found["missing_files"] == [] and (at / "lamp.v1.files/mist_01.vdb").is_file() and (at / "lamp.v1.glb").read_bytes()[:4] == b"glTF"
