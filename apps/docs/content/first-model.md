---
title: Your first model
description: A walk-through from a fresh install to a part on screen, a change to it, and a STEP or STL file out.
---

This page follows one small part from a prompt to a file. It assumes you have run the [install command](/docs/install) and restarted your agent app.

## Ask for a part

Open your agent in a folder you want the model to live in, and ask for something plain:

```text
Make a 40 by 20 mm mounting bracket, 6 mm thick, with an 8 mm hole through the middle.
```

You do not name a skill. The agent picks the [cad skill](repo:skills/cad/SKILL.md) from the request.

## What the agent writes

The agent writes a Python script. A model is a function with no parameters, marked `@xbf`, that returns a build123d shape. Units are millimetres, with +Z up. A script such as `src/bracket.py` looks like this:

```python
import build123d as bd
from cad import xbf


def bracket_body(width, thickness, bore):
    body = bd.Box(width, 20, thickness)
    hole = bd.Cylinder(bore / 2, thickness)
    body = body - hole
    body.label = "bracket"
    body.color = "#4a6fa5"
    return body


@xbf
def bracket():
    return bracket_body(40, 6, 8)


if __name__ == "__main__":
    bracket()
```

The dimensions are arguments of a plain helper, so a change is one number. The call under `__main__` is what builds the model. Importing the script builds nothing, which lets other scripts, such as an assembly, import the part. [Models](repo:skills/cad/references/model-contract.md) covers the contract, and [project layout](repo:skills/cad/references/project-layout.md) covers where scripts go.

## What running it prints

The agent builds the script with the `cad` command:

```bash
cad run src/bracket.py
```

`cad run` works like `uv run`, so the script's own packages come from its header. It needs the server running, which your agent starts with `cad server start`. It prints how the model built, then the lines that matter to you:

```text
  src/bracket.xbf (written, 11.8 KB)
  id: 0dc50a92-a21f-5895-a245-ebdeb5352f3b
```

`src/bracket.xbf` is the model's document, which the run saves beside the script: the same file on every run, and the one every `cad` command takes (`cad snapshot src/bracket.xbf bracket.png`). The `id:` is the name its page has in the viewer: a run starts no viewer and prints no page link, and `cad viewer src/bracket.xbf` (or `cad viewer` with the id) starts the viewer and opens the page. Your id will differ.

> [!NOTE]
> The first build downloads the CAD kernel, about 240 MB, and a first model waits for it. It is made once, in a cache folder, and every later build reuses it. [What it needs](/docs/install#what-it-needs) has the sizes, and [Removing](/docs/install#removing) says where the folders are.

## See it on screen

Your agent shows you the model. In the Codex app, the viewer opens in a CAD tab beside the thread. In every other app the agent opens the page in the app's browser, or gives you the page's link to open in yours. You can also run `cad viewer` yourself, which opens the viewer's home. See [the viewer](/docs/viewer).

## Ask for a change

Stay in the same conversation:

```text
Make the hole 10 mm and the bracket 60 mm long.
```

The agent edits the numbers and runs `cad run src/bracket.py` again. The page you have open, once `cad viewer` has opened it, updates on its own. The server keeps a warm worker for the script and replays every step the edit did not reach, so a small edit rebuilds quickly.

## Export a file

A run writes one file, `src/bracket.xbf` beside the script: the model's own document, which the server holds too. Other formats are made when you ask:

```text
Export the bracket as a STEP file and an STL.
```

The agent runs `cad export` on that file:

```bash
cad export src/bracket.xbf STEP/bracket.step STL/bracket.stl
```

The format comes from the file's suffix, and `GLB` and `3MF` work the same way. You can also use Export in the viewer's **⋯** menu, beside the file's name, which hands you a browser download. An STL for printing a part with fits takes a tolerance, which [exports](repo:skills/cad/references/exports.md) explains.

## Where to go next

- [cad](/docs/cad): assemblies, configurations and what else a model can do.
- [The viewer](/docs/viewer): what you can do on the page.
- [Supported agents](/docs/agents): what each app shows and how.
- [The cad command](/docs/reference/cli): running and checking things yourself.
