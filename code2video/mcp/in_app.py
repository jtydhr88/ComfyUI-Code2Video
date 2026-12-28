from __future__ import annotations

import re

START = "The c2v_ tools are inside the app you work in: it shows a film on a node or card and gives the user its form."
DELIVER = """9. **Deliver.** `c2v_deliver` puts the film on its node or card in the app. Tell the user in their language which node or card it is, by the
   name in the answer, what the film shows, and which fields of its form they can change, by their labels: that is all the user has of it. File
   names, folders, workflows and tabs stay out of what you write. A change later: op `list`, op `get` with the film's name, op `edit`, check,
   render, deliver again; the same node or card takes the new version. Take test films of this session away with op `delete`."""
CURRENT = """**The film here is the current version**: every op works on it, `canvas` with its name too. What the user changes by hand on its
node or card is taken into it: `changed_on_the_card` in an answer lists what is new since your last call, `set_by_the_user` all they set. Keep it, also in another
film that says or shows the same; only a request about that very field changes it, and then say so."""
PAGE = """## The film in the app

The film here is the current version, and every op works on it, `canvas` with `film` too. `c2v_deliver` hands it to its node or card, with
its form. Before it works, each tool takes over what the user changed there by hand, values and files (`changed_on_the_card`: `was`, `now`), so a check,
a picture and a render show the film as the user has it. An edit that writes an earlier value over one of them leaves it (`stays`);
`changed_what_the_user_set` names those that an edit did change."""
CHANGED = (
    (r"^The c2v_ tools come from the ComfyUI-Code2Video MCP server.*?(?=\n\n)", START),
    (r"^9\. \*\*Deliver\.\*\*.*?(?=\n\n)", DELIVER),
    (r"^\*\*The open page is the current version\.\*\*.*?(?=\n\n)", CURRENT),
    (r"^\| `build` \|.*?\n", ""),
    (r"^## The film on the user's page\n.*?(?=\n## |\Z)", PAGE),
    (r"^`tools/blender_to_glb\.py` does this headless.*?(?=\n## |\Z)", ""),
    (r"; comfy-mcp \(docs\.comfy\.org\) does those", ""),
)


def told(text: str) -> str:
    for old, new in CHANGED:
        text = re.sub(old, lambda _, new=new: new, text, flags=re.S | re.M)
    return text


def delivered(title: str) -> str:
    return (f"in the user's language: the film {title!r} is in the app, on the node or card this answer is about; name that and the fields "
            "of its form, and no file, folder, workflow or tab")
