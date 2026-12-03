# cad

CAD models written as Python, imported as `cad`: the library a model script imports, which builds each model into
a document (its `.xbf`) and the files the model declares (STEP, GLB, STL, 3MF, DXF); and the `cad` command, which
runs them, shows them in the viewer, and serves the CAD app an agent app starts (`cad mcp`). The viewer's client
and the CAD app's page ship built inside the package (their JavaScript source never ships). Snapshots are drawn in
software, never in a browser.

Install it as a uv tool, which gives the computer its one `cad`:

```bash
uv tool install cad
```

It runs on Python 3.11 and newer. `cad server start` starts the server; cad then updates itself to each
new release (`cad update auto off` stops that); `cad update` updates it now; `cad doctor` reports what is
installed. `cad-server`, `cad-mcp` and `cadgen`
are empty aliases of this distribution, kept so older installs keep working.

A **document** is what a person reviews: one instance of a **document type**, either a file read on
its own or one built from code -- a model, built by the engine. Documents exist so that a person can review the
subjective output of an agent, a design, and answer it through the viewer's tools: annotate, select, quick edit.
The design laws say how they are made, named, kept and served.

```python
from cad import xbf, step
import build123d as bd

@xbf                    # each run saves it as arm.xbf beside the script (@xbf("XBF/arm.xbf") elsewhere)
@step("STEP/arm.step")    # and its STEP, a translation of that document (bare @step: arm.step)
def arm():
    return bd.Box(10, 20, 30)


if __name__ == "__main__":
    arm()
```

```bash
cad run arm.py                              # builds it in the engine's warm worker, printing what it wrote and its id
cad export arm.xbf arm.3mf --tolerance 0.01 # a translation of the document it wrote: the format is the suffix's
cad export arm.xbf arm.glb                  # one destination a command, as cp takes one
cad snapshot arm.xbf arm.png                # a still of it, drawn in software
cad viewer arm.xbf                          # the document on the running server's page
cad inspect arm.xbf                         # what it holds, then its build closure
```

Every command is a verb, then a file, and the file's suffix says its type; a verb a type lacks is refused
in one line naming the types that have it. The verbs are the library's too: `cad.export("arm.xbf",
"arm.glb")`, `cad.snapshot("arm.xbf", "arm.png")`, `cad.inspect("arm.xbf")`; `cad.export(arm(), "arm.glb")`
exports the model a call returns, `cad.save(shape, "part.xbf")` hands a shape over as a model, and
`step.read("vendor.step")` and `xbf.read("vendor.xbf")` read a file into a model.

## Compatibility

cad updates itself to each new release, a new major version too; below 1.0 a break bumps the minor, and a breaking
release comes with its migration guide. A command or an option the skills used is replaced, not kept: its old
spelling answers in one line with the new one. A public import keeps working for at least one minor release after
it is renamed, warning once per name (`CadDeprecationWarning`). A release reads what the previous release wrote: a
document, the library of models, the settings. Nothing another program calls -- an installer, an earlier release's
updater, an agent app's launch -- is removed before its replacement ships.

## More

The design laws, the words they use and a page per mechanism are in the repository, under
[docs/design](https://github.com/earthtojake/text-to-cad/tree/main/docs/design).
