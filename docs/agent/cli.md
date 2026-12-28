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

`code2video/mcp/` holds the MCP endpoint: `tools.py` is the table of the nine tools (name, title, description, input schema,
handler), `guide.py` the guide and the node catalogue, `films.py` the films on disk
(`<user>/default/code2video/films/<film>/`, with the build scripts of each version in `scripts/`), `editing.py` the writing and structural findings, `looking.py` check and frames,
`rendering.py` render, deliver and cancel, `jobs.py` the work that outlives a call, `scope.py` what belongs to a part and what a call on it reads,
`papers.py` the texts kept with a film, `allowance.py` the seconds a part may use,
`changes.py` the difference of two versions as steps for the canvas, `edit_route.py` an edited workflow and those steps over HTTP. The same table is registered with
`shared_tools` for the bots of other packs. The protocol comes from comfy-agent-kit, copied into
`code2video/vendor/agentkit/`:

```
python <comfy-agent-kit>/sync.py <pack> --bot-dir code2video/vendor/agentkit --only command_relay mcp_server shared_tools
```

Several agents can work on one film, each on its own part (`part` in `c2v_film`, `c2v_check`, `c2v_frames` and `c2v_cancel`). `side_by_side` in the
`server` facts of `c2v_guide` says how many of them this server takes at once. Two arguments of `c2v_film` are for such work:

| argument | op | value |
|---|---|---|
| `papers` | `write`, `edit` | `{"<name>": "<text>"}` writes the whole text, `{"<name>": {"append": "<lines>"}}` adds lines at the end and makes the paper when there is none, `null` takes a paper away. A name is one name or several joined by `/`. With `part` an edit writes the papers under `<part>/`, those of the parts inside it included; with `part` `""` those of the whole film; without `part` any |
| | `get` | `["<name>", ...]`: `{"<name>": {"rev", "length", "text"}}` in place of the nodes; `{"<name>": {"rev": 3}}`: that version; `{"<name>": {"last": 40}}`: its last 40 lines, together with `rev` those of that version. `[]`: the papers with `rev` and `length`, with `part` those an edit with that part writes. A long text or list goes on at `next_offset`; `from` is the first character of a text on that page |
| `allowance` | `edit` without `part` or with `""` | `{"<part>": seconds}`, `null` takes the limit away |

An edit with nothing but papers or an allowance takes no `rev`, answers without describing the film and leaves the film, the revs of its parts and the open page as they
are. The papers of a part are named by its path: `<sequence>/<scene>/contract`, `<sequence>/<scene>/<region>/report`; `bible`, `timeline` and `facts` are of the whole
film. A lead keeps its journal in `run` under its own part, the film's lead in `run`. A part writes its papers as soon as it has a node or a paper is kept under its path.

Each paper has its own `rev`, one more with every write, append and taking away, and every version can be read. `papers.json` in the film's folder has the names, each with the
part that writes it; the texts are in `papers/<name>-<hash>/`: `<rev>.md` is the text written whole at that rev with the lines added since, and line n of `versions.txt` says for
rev n which file it is in, up to which byte, and its length (0 0 0: taken away). Deleting the film deletes them.

An allowance counts the time of every job asked for with that part or a part inside it, from its start to its end, whatever the tool; the count is in `allowance.json`. The
answers for the part have `left`, the seconds that remain. At 0 the next call that would start work is refused; a call that joins running work gets its answer.
A part without an allowance has no limit and no `left`.

`get` answers with what a session needs to take up a film or a part of it: `part_revs`, the rev of every part one level below (without `part` the parts at the top and the outer
canvas, `""`; a part's rev moves with those of the parts inside it), the list of papers and `allowance` (`seconds`, `used`, `left`). With `papers` `{"<part>/run": {"last": 40}}`
it has the end of that part's journal in place of the nodes.

The texts the agent reads are `skills/code2video/SKILL.md` and `skills/code2video/references/*.md`; a file there is a topic.
