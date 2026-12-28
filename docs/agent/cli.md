# The command line of the agent tools

For people working on the pack: `python -m code2video.agent <command>` runs the functions behind the tools of
`/api/code2video/mcp` (`code2video/agent/work.py`) on workflow files, plus commands for development.
`<command> --help` lists every option.

| Command | Does |
|---|---|
| `check wf.json [--node ID] [--range 120-135] [--section 3]` | Schema, rendered look, motion, collision, label, empty-frame and brief checks; findings with fixes |
| `frames wf.json [--times 0,1.5] [--strip 3.2] [--each]` | Contact sheet `c2v-out/frames.png` |
| `scene wf.json check` / `support NAME` / `view NAME@face` | Placement and camera findings, and facts from the real geometry of the 3D scenes |
| `render wf.json [--quality final]` | `c2v-out/render.mp4`, a 16-frame sheet beside it, mechanical checks; of a film of sections only the changed ones |
| `review wf.json --reviewer CMD [--section n]` | The render before a fresh reviewer model: the errors any viewer sees, the measures outside what human pieces of the brief's `category` do, verdict PASS or FIX |
| `deliver wf.json [--out name.mp4]` | Copies `c2v-out/render.mp4` to the next free `final_v<n>.mp4` |
| `cancel ID` | Stops a prompt that a killed command left in ComfyUI |
| `sheet video.mp4 --out s.jpg`, `inspect video.mp4` | Contact sheet, mechanical checks |

`check`, `frames`, `scene` and `render` send the workflow to your running ComfyUI with the pack installed:
`http://127.0.0.1:8188`, or the one `--url` names. The same ComfyUI has the MCP endpoint, `/api/code2video/mcp`. `check` and `scene`
read the film's media from the folders of the ComfyUI the pack is installed in (`--base` and `--input-dir` name others).

A build script (`code2video.agent.build`, topic `build`) is a plain Python file: run it with `python <film>.py` and the pack's
folder in `PYTHONPATH`; `wf.save(...)` writes the workflow file these commands take, and a copy of the script beside it, `<file>.py`.

A command stopped with Ctrl+C or SIGTERM cancels its prompt in ComfyUI. One that was killed leaves it running, and the next
command prints `note: waiting for prompt <id> ...`: `cancel <id>` stops it.

## The endpoint

`code2video/mcp/` holds the MCP endpoint: `tools.py` is the table of the ten tools (name, title, description, input schema,
handler), `guide.py` the guide and the node catalogue, `films.py` the films on disk
(`<user>/default/code2video/films/<film>/`, with the build scripts of each version in `scripts/`), `modelling.py`, `models.py` and `publishing.py` the 3D models built with scripts (below), `editing.py` the writing and structural findings, `looking.py` check and frames,
`rendering.py` render, deliver and cancel, `jobs.py` the work that outlives a call, `scope.py` what belongs to a part and what a call on it reads,
`changes.py` the difference of two versions as steps for the canvas, `edit_route.py` an edited workflow and those steps over HTTP. The same table is registered with
`shared_tools` for the bots of other packs. The protocol comes from comfy-agent-kit, copied into
`code2video/vendor/agentkit/`:

```
python <comfy-agent-kit>/sync.py <pack> --bot-dir code2video/vendor/agentkit --only command_relay mcp_server shared_tools
```

### Models built with scripts

`c2v_model` runs a script in a 3D application. `code2video/apps3d/` holds the interface (`app.py`: `App` with `name`, `language`, `makes`,
`found()`, `run()`, `stop()`) and `blender/`, its implementation: every run is a Blender process of its own, 8 threads, two at once, with
`before.py` (an empty scene, the film's frame rate and length, the module folders on `sys.path`), the agent's script and `after.py` (packs painted
images and saves the scene). `results.py` reads the file that came out (`blender/look.py`, in another process, with Python in the file switched off as
when a film is drawn) and makes the answer. `render/tree.py` starts a process that ends together with its children.

| Where | What |
|---|---|
| `films/<film>/models/<part>/<name>/script.py`, `<module>.py` | the script and its modules as they are now |
| `films/<film>/models/<part>/<name>/runs.json`, `runs/<n>.py`, `runs/<n>.<module>.py` | every run: its state, time and version of the application, and the texts it ran, which `back` takes |
| `films/<film>/models/<part>/<name>/result.json` | the answer of the last run that made a file |
| `films/<film>/shared/<module>.py` | modules every script of the film can import (`part` `""`) |
| `input/code2video/<film>/models/<part>/<name>.blend` | the model, `src` of a 3D Model node |
| `input/code2video/<film>/models/<part>/<name>.files/<n>/` | what the script of run `n` wrote: baked caches, pictures. It goes when a later run makes the model |
| `input/code2video/assets/<asset>/<asset>.v<n>.blend`, `.glb`, `.json`, `.files/` | a published version |

A model is its part and its name, so every scene can have its `table`. `<part>` is the path of the part, one folder per level; a level with characters a
folder cannot have gets a short hash.

A run is a job of the kind `model` in the scope of its part (`jobs.py`): a call with `film`, `part` and `name` joins it, another script for the part stops
it, and so does `c2v_cancel`. When the film has a paper `contract` or `contract/<scene>` with a JSON block
`{"<part>": {"box": [[x, y, z], [x, y, z]], "prefix": "<prefix>"}}` (the box in the film's axes, y up), the answer names the objects outside the box and those
without the prefix. A film that is deleted takes its scripts and models along; the models of a delivered film stay, because its workflow shows them. The
setting `Code2Video.ModelScripts` turns the tool off.

**Assets.** A thing that many scenes show is a part `assets/<kind>/<name>`; it is in no section, so its scripts get no length (`frames` is None).
`publish` copies the model of the last good run, with pictures packed and its caches beside it, to the next version of an asset, and writes the GLB and the facts (box, triangles,
objects, the film, part, run and script it came from). A version is never written again, and it stays when the film is deleted. A scene that names
the working file of an asset part gets an error from `c2v_film`. When ComfyUI's assets are on (`--enable-assets`), the files are tagged there with `code2video`,
`asset:<asset>`, `kind:<kind>` and `v:<n>`.

**Versions.** The first run pins the film in `film.json` to the version of the application and to a digest of the pack's render code (`reuse.digest`). A run with
others says so in `notes`; `part` `""` with `pin` moves the film to the versions of today.

The texts the agent reads are `skills/code2video/SKILL.md` and `skills/code2video/references/*.md`; a file there is a topic.
