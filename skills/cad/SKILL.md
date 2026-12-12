---
name: cad
description: Designs and edits 3D CAD - parametric parts, assemblies, mechanisms and 2D cut profiles, written as build123d Python and shown live in the text-to-cad viewer. Use for any request to model, change, measure, inspect, animate, export or convert a part or a CAD file (STEP, STL, 3MF, GLB, DXF, xbf), for references and Quick Edit prompts copied from the viewer, and to check whether a part can be machined, cut and bent, molded or printed. Not for robot descriptions, which the robot-simulation skill writes.
license: MIT
metadata:
  repository: earthtojake/text-to-cad
---

# CAD modeling and inspection

A model is a Python function that returns a build123d shape. `cad build` builds it in
a worker cad keeps warm for that script, into a document: the page the person has open follows
every build, and every command (inspect, snapshot, export, check) acts on that document by its `.xbf`.
Files are exports, written when asked.

## Start with the task

| Task | Start with | Reference |
| --- | --- | --- |
| Create or edit a part or assembly | A model script ([below](#write-a-model-and-run-it)) | [Models](references/model-contract.md), [build123d](references/build123d-modeling.md), [positioning](references/positioning.md) |
| Let the person tune a number (a wall, a fit, a count) | `xbf.param(...)` at the script's top level; change a value by editing its number and building again | [Parameters](references/model-contract.md#parameters-a-person-tunes) |
| Organize a project | Its existing layout | [Project layout](references/project-layout.md) |
| Export STEP, STL, 3MF or GLB | `cad export src/bracket.xbf <file>` | [Exports](references/exports.md) |
| A 2D profile, flat pattern or DXF | A model that returns 2D geometry on z=0, exported as `.dxf` | [2D profiles and DXF](references/2d-profiles-and-dxf.md) |
| Use a vendor STEP, an xbf or a scan | `step.read`, `xbf.read` or `stl.read` in the body | [Inputs](references/model-contract.md#inputs) |
| Resolve a reference or a Quick Edit prompt | `cad inspect src/bracket.xbf '<ref>'` | [References](references/inspection-and-validation.md#references) |
| Measure or check geometry | A check script that calls the model | [Inspection](references/inspection-and-validation.md) |
| See a model, a view or a pose | `cad snapshot src/bracket.xbf out.png` | [Snapshots](references/snapshot-review.md) |
| Articulate a mechanism, find joint limits | build123d joints in the body; `cad inspect src/arm.xbf --ranges` | [Kinematics](references/kinematics.md) |
| Explode, reveal or showcase a model | `animation()` in the body | [Animation](references/animation.md) |
| Can it be machined, bent, molded or printed? | `cad dfm src/bracket.xbf --process ...` | [Can it be made?](#can-it-be-made) |
| Open an existing CAD file | Show it | [Show the model](#show-the-model) |

Whether a part holds under load is the fea skill's; a robot description, the robot-simulation skill's.

## Setup

Written for `cad==0.11.25`. The `cad_*` tools, where your app offers them, need no install. Before your first
`cad` command in a chat, run `cad --version`. If it fails, or `cad` is missing or older than 0.11.12,
run `uv tool install --force cad`. If it is older than the release this skill was written for, run `cad update`.

If cad is a major or minor version newer than this skill, tell the person to update the text-to-cad plugin:
https://github.com/earthtojake/text-to-cad
A project written for an earlier version may need changes; the migration guides say what:
https://github.com/earthtojake/text-to-cad/tree/main/docs/migrations

Nothing needs starting first: a run starts its script's worker, and `cad viewer` the viewer (`cad status`
says what runs, `cad stop` stops it). `cad run script.py` is `uv run` with cad's library and the
integrations the script imports added, so a script header names only its own extra packages, never
cad ([environments](references/environments.md)). A
build outlives the shell's time limit: run the same command again and it joins the build in progress.
`cad <command> --help` is the complete, current interface. Paths are relative to the working
directory.

## Write a model and run it

`src/bracket.py`:

```python
import build123d as bd
from cad import xbf


def bracket_body(width, thickness, bore):
    body = bd.Box(width, 20, thickness) - bd.Cylinder(bore / 2, thickness)
    body.label = "bracket"
    body.color = "#4a6fa5"
    return body


@xbf
def bracket():
    return bracket_body(40, 6, 8)


@xbf
def bracket_wide():
    return bracket_body(60, 6, 8)


if __name__ == "__main__":
    bracket()
    bracket_wide()
```

```bash
cad build src/bracket.py::bracket
```

```text
built src/bracket.py::bracket cold in 2.76s: bodies 1 run; 6 misses, 0 hits; body 0.17s, names 0.01s, document 0.00s, xbf 0.00s
  parts 1 · bounds 40 × 20 × 6 mm · joints 0 · sequences 0
  /work/src/bracket.xbf (written, 11.8 KB)
```

Each call prints how its model built, what it holds and the `.xbf` the build saves it as. That `.xbf` is the model's document, the same file on every run: give it to every command,
and give the person the page once ([Show the model](#show-the-model)).

- **A model function takes no arguments.** Dimensions are arguments of a plain helper, and each
  configuration is a `@xbf` of its own. Calling one returns a handle: `.id`, `.shape`, `.export(...)`.
- **`cad build` is the rebuild**, and it saves the model as `<name>.xbf` beside it. Its
  worker replays whatever an edit did not reach, so rebuilds are cheap; `@memo` marks a stage of seconds of kernel work, or a body several models share
  ([what a run runs](references/model-contract.md#what-a-run-runs)). Keep the calls under
  `if __name__ == "__main__":` so other scripts can import the models.
- **An assembly calls its parts**: its body takes each part's shape (`plate().shape`), places and
  labels it, and returns a `Compound`. Each part keeps its own document. After editing a part, build the
  assembly.
- **Use `import build123d as bd`, attribute-style.** The import is lazy, so the kernel loads in the
  worker; `from build123d import Box` or a module-level `bd.Color(...)` loads it in the script.
- **Labels name parts** in every reference, check and export. Colours are sRGB hex
  (`part.color = "#4a6fa5"`); a material gives a part density and a look
  (`from bd_materials import metals`, `part.material = metals.aluminum()`:
  [colour and materials](references/build123d-modeling.md#colour-and-materials)).
- **A body is a function of its code and its inputs**: `step.read`, `xbf.read`, `stl.read` and any
  file it opens are tracked; the clock, environment variables and randomness are not. Compose project
  models by calling them, never by reading a file the project exported.
- Units are millimetres, +Z up.

## Commands

Each is a verb and a file, and acts on the document as the last build left it: a model by its `.xbf`,
any other CAD file by its path. The file's suffix says its type; a verb its type lacks is refused,
naming the types that take it.

| Command | Gives |
| --- | --- |
| `cad inspect src/bracket.xbf ['<ref>']` | The document's parts, bounds, volume, mass and joints; with a ref, one part, face or edge as JSON, with `made_by`: the function, file and line that made it |
| `cad snapshot src/bracket.xbf out.png` | A picture, drawn as the viewer draws it: `--camera top`, `--display hidden-line`, `--pose open`, `--preview` (lit, for a person) |
| `cad export src/bracket.xbf STEP/bracket.step` | One file, its format by its suffix, from the model's `.xbf`; nothing rebuilds ([exports](references/exports.md)) |
| `cad inspect src/arm.xbf --interference [--pose P]` | Every pair of parts that shares volume, exactly, as built and at each pose |
| `cad dfm src/bracket.xbf --process ...` | A manufacturing check ([Can it be made?](#can-it-be-made)) |
| `cad inspect src/arm.xbf --ranges` | Each joint's stops, swept from the parts ([joint stops](references/kinematics.md#joint-stops)) |
| `cad export vendor.step vendor.xbf` | A vendor STEP as an xbf, which `xbf.read` loads many times faster |

`--tolerance MM` and `--angle DEG` mesh an STL, a 3MF or a GLB finer (a print with fits, a close
render) and apply to nothing else: an export that takes them writes a mesh file.

```bash
cad export src/bracket.xbf STEP/bracket.step
cad export src/bracket.xbf STL/bracket.stl --tolerance 0.02
```

A reference such as `0dc50a92-...#bracket/face 7` is what the viewer copies when the person picks
something: a document, a part by its labels, then an element. Resolve it with `inspect`, then edit the
code `made_by` names. A Quick Edit prompt carries its document under `File:`, its picks under
`References:` and, but for a KiCad board's or schematic's, a snapshot packet, inline JSON. Where the
person drew on the view, look at what they drew before editing: `cad snapshot --job '<packet>'` draws
each view with their ink ([annotations](references/snapshot-review.md#annotations-and-quick-edit-views)).
A cad.fun link names a shared model: on the computer that shared it, the link is its file (`cad inspect LINK`
names its script); elsewhere `cad clone LINK` writes its files into a folder: its `.xbf`, to inspect,
snapshot and export, and its source where the share holds it, someone else's code to read before you run it.

## Check each change

Read each build's output first: a part count, bounds or joint count that contradicts the intent is the
first thing to fix. Then check the change the way it can be checked:

| The change | Check it with |
| --- | --- |
| A number the person gave (a size, a distance, a volume) | An assert in the model's body on what the geometry measures, or `cad inspect` |
| A number the design implies (a clearance, a fit, a mass) | A check script that calls the model and measures what it returns ([inspection](references/inspection-and-validation.md)) |
| An assembly's parts or a joint's travel | `cad inspect src/arm.xbf --interference`, with a `--pose` for each mechanism state |
| Shape, placement, colour, a mechanism | The snapshots it takes to judge it, posed where it moves |
| A 2D profile or DXF | The export, which runs the drawing checks, then `cad snapshot` of the file |
| A part made by a named process | Its manufacturing check ([below](#can-it-be-made)) |

- A snapshot shows arrangement and appearance; a number comes from the geometry, never from a picture.
- Review an assembly from the inside out: a part alone before it is placed, then the parts that move
  together, then a joint at both ends of its travel, and only then the whole, from behind as well as
  the front. A cover that half encloses what it covers is a few pixels of the whole model's picture
  and most of its own.
- A check that fails to run, or cannot decide, has shown nothing. Trust a check you wrote only once
  you have seen it fail on a planted fault of the kind it guards against. Boxes, mesh points and
  sampled distances pick the pairs worth measuring; the verdict is exact geometry.
- Say what a check cannot see beside what it passed: the poses it did not take, the pairs it could not
  measure, the path between two poses checked only at its ends.
- Dropping or shrinking a feature the person specified to get a build through is a different design:
  say so instead.
- A missing or conflicting dimension that changes the result is the person's to settle; a value
  chosen in its place is an assumption to report.

## Can it be made?

`cad dfm` says whether a part can be made by a process and what to change where it cannot. Run
it when the request names or implies a process (machined, sheet metal or laser cut, injection molded,
3D printed, or a printer, resin, filament or cutting service named), or the person asks. A material
alone names no process, but a thickness with a metal ("2 mm steel") is sheet. With none, build what was asked: no check, and no draft, reliefs or tool radii
added. A process you chose yourself (to give a strength check a material, say) is an assumption to
report, not one the request named: no check.

| Process | Check | Reference |
| --- | --- | --- |
| CNC milling and turning | `--process cnc --material M` (`--axes`, `--turning`, `--tools`) | [CNC](references/manufacturing-cnc.md) |
| Sheet cutting and bending | `--process sheet --material M --thickness T` (`--bend-radius`, `--k-factor`); a cut file, `cad dfm` | [Sheet metal](references/manufacturing-sheet-metal.md) |
| Injection molding | `--process molding --pull z --material M` (`--cavities`) | [Injection molding](references/manufacturing-injection-molding.md) |
| 3D printing | `--process printing --technology T` (`--material`, `--build-volume`, `--layer-height`) | [3D printing](references/manufacturing-printing.md) |

```bash
cad dfm src/bracket.xbf --process cnc --material aluminum --tools 3,6,10
```

A named process is part of the design, not a review at the end:

1. Read the process reference's *Design it* before modelling, and build its limits in.
2. Record the process in the model, so every later check is the same one: the material with its
   process on each part (`part.material = metals.aluminum(process=machined())`, with `machined` from
   `bd_materials.processes`), and the shop's flags in the module docstring
   (`Check: cad dfm src/bracket.xbf --tools 3,6,10`).
3. Run that check once the shape is settled, not after every build while it is still changing: on a
   detailed part one check takes a minute or more, and each edit measures it anew. Fix its findings
   together, check again, and check the last build before the hand-off. The last line and the
   exit status are the result: `OK` (0, though warnings may remain), `FAILED` (1: the part cannot be
   made as drawn), `NOT CHECKED` (3: something was not judged, never a pass) and 2 for a refused
   command. Fix errors from each finding's `refs`, `value` and `limit` (`--json`); fix a warning when
   that leaves the request intact, else report it.
4. In the hand-off, say the process, the material the check judged with, the findings left, and that
   the rules are general practice rather than a shop's own limits.

A STEP or mesh file is checked by its own type (`cad dfm part.step --process ...`); a mesh, for
printing only. For a review, a shop's own limits or the result in full, read
[manufacturing review](references/manufacturing-review.md). A SendCutSend order is the sendcutsend
skill's; slicing a print, the print3d skill's.

## Show the model

Show the person each model you create or change as soon as its first run succeeds, and any model
or file they ask to see. A page, a model's (by its `.xbf`) or a file's, is the `url` that
`cad viewer --json FILE [FILE ...]` prints for it (never guess the port). Once per project,
before the first page you show from it, run `cad viewer --json FOLDER` with the project's folder: it
opens that folder as a project, so the person reaches its other models and files from any one of
them. Show a page with the first of these you have:

1. `cad_show` among your tools (your host may prefix it): call it with the absolute path of the model's
   `.xbf` or of the file; its description says the rest. Where it answers that nothing was shown, use
   the next way.
2. A tool that opens a page in the app's own browser pane, not in the person's own browser (in the
   Claude desktop app, the Browser pane's `preview_start` with the page's `url`, or its `navigate`):
   open the page there yourself, and give the person the link as well.
3. Neither, and the person is at this computer: give them the link, to open in their browser.
4. They are not (you run in a cloud sandbox, or they are on a phone): share it, `cad push FILE --share`
   (a model's `.xbf`), and give them the view link it prints; share it
   again after each change. The first share on a computer is refused until the person agrees: pass on
   what it says, and run it again with `--yes` once they have. A board, a schematic, a robot
   description or a GSL model is not shared from `cad`: say so.

The page follows every run of the model. A file you export is a download: give its path. Showing is
for the person: to check your own work, review with `cad snapshot`, never a screenshot
of the page. If it fails to launch, say so.

## Hand off

Say what was made or changed, the files written, the checks run and what they showed, what no check
covered, and every assumption or departure from the request.
