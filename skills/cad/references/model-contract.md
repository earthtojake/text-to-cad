# Models

Read this file when writing or editing a model script, declaring or setting its
parameters, composing models into assemblies, choosing what to mark `@memo`, reading
files into a model, or working out why a run ran what it ran.

## Contents

- [A model is a function](#a-model-is-a-function)
- [Parameters a person tunes](#parameters-a-person-tunes)
- [Assemblies call their parts](#assemblies-call-their-parts)
- [What a run runs](#what-a-run-runs)
- [`@memo` marks stages](#memo-marks-stages)
- [Inputs](#inputs)
- [Documents and workers](#documents-and-workers)

## A model is a function

- **Only a call builds.** Decorating a function and importing its script build nothing,
  so a script's `__main__` chooses, in plain Python (an argument, a loop), which models
  its run builds.
- **The handle a call returns** has `.name` and `.report` (how it built) beside its id,
  page, shape and export. `.shape` is brought into the calling process, and the kernel
  loaded there, when it is first read and never before, so a script that only builds
  pays nothing for it. In a plain script (a check, a drawing) it is the tree a calling
  body reads, every part placed, named, coloured and given its material, without its
  joints. Verbs take the handle (`cad.export(handle, ...)`, `posed(handle, state)`).
- **Kernel objects belong in bodies.** `import build123d as bd` loads no kernel until an
  attribute is read from `bd`, which in a body happens in the worker. Read at module
  level (`from build123d import Box`, an `Axis`, a `Location`, a colour palette, a
  shape, a `bd.Align.CENTER` default argument) it loads the kernel in the script's own
  process, 2 to 3 s on every run, a run that rebuilds nothing included. Keep numbers and
  tuples at module level.
- **A body that raises fails its model**: the run prints the model's frames and exits 1,
  and the model's page says the run failed.
- How a script's imports resolve is in
  [imports and shared code](project-layout.md#imports-and-shared-code).

## Parameters a person tunes

A number a person will tune is declared at the top level of the model's own script, and the code
goes on with the plain number `xbf.param` returns:

```python
WALL = xbf.param("wall", 2.0, min=1, max=5, unit="mm")   # unit "mm" or "deg"; step= too
HOLES = xbf.param("holes", 4, min=2, max=8)              # an int default: whole numbers
BORE = xbf.param("bore", 3 + CLEARANCE)                  # CLEARANCE declared in spec.py
```

`cad inspect model.xbf` lists them. The viewer previews one only where its default is a plain number in
the model's own script; any other is listed read-only, and changes where it is declared:

```text
parameters
  clearance  0.2 mm  float, 0 to 1, in spec.py, read-only: declared in another file
  wall  2.0 mm  float, 1 to 5, in bracket.py
  holes  4  int, 2 to 8, in bracket.py
  bore  3.2  float, in bracket.py, read-only: no plain number of its own in the code
```

To change a value, edit its number in the script and run it. The viewer never writes a script: a person
who tries other values there sends them to you with Quick Edit (its Params chip), and you set them in the
code and run it.

A copy of a model's xbf lists each parameter at the value it was built with, read-only.

## Assemblies call their parts

```python
# src/assembly.py
import build123d as bd
from cad import xbf

from plate import THICKNESS, plate      # src/plate.py: a part model and a constant of its script
from standoff import standoff_m3        # src/standoff.py: one configuration of a part

PITCH = 30.0


@xbf
def assembly():
    base = plate().shape
    post = standoff_m3().shape
    z = (THICKNESS + post.bounding_box().size.Z) / 2
    left = bd.Pos(-PITCH / 2, 0, z) * post
    right = bd.Pos(PITCH / 2, 0, z) * post
    left.label, right.label = "standoff_left", "standoff_right"
    return bd.Compound(children=[base, left, right], label="assembly")


if __name__ == "__main__":
    assembly()
```

- **A child builds in the same run** and keeps its own document and id, which every
  command answers. Its `.shape` is what its body returned, before the caller placed or
  labelled it. Called twice it is built once, each call a new placement of the one
  result; called only to save its `.xbf`, it is a bare call.
- **A jointed child brings its mechanism**: its joints, states and sequences are in the
  assembly's document too. The joints between children are written in the assembly's
  body ([kinematics](kinematics.md#joints-place-parts-and-make-the-mechanism)).
- Placing a part and what a placement shares are in [positioning](positioning.md); how
  labels name occurrences, in [references](inspection-and-validation.md#references).

## What a run runs

A run replays what an edit did not reach, at two levels. Each kernel operation is kept
by its inputs and the body that ran it, so after an edit only what is downstream of the
change runs. Above that a whole body (a model's, or a `@memo` call's) is replayed, not
run, while what it is made of is unchanged: the code it reaches through every
first-party module it imports (functions by their code, not their lines, comments or
docstrings; the constants and defaults they read) and every file it reads, by its bytes
([inputs](#inputs)). The run's lines say which:

```text
built src/assembly.py::assembly warm in 0.07s: bodies 2 run, 1 replayed; 3 misses, 2 hits; body 0.01s, names 0.00s, document 0.00s, xbf 0.00s
  parts 3 · bounds 60 × 44 × 16 mm (was 60 × 40 × 16) · joints 0 · sequences 0 · changed 1
  rebuilt: plate.py: DEPTH changed
  src/assembly.xbf (written, 14.3 KB)
  src/plate.py::plate, a child
    src/plate.xbf (written, 8.5 KB)
  src/standoff.py::standoff_m3, a child
    src/standoff_m3.xbf (kept, 6.9 KB)
```

That run followed an edit of the plate's depth: the plate's body and the assembly's ran,
the standoff's replayed, and of the kernel's five operations two were hits. `warm` is a
worker that built the script before. `cold` is a fresh one with nothing kept, so what it
builds it builds whole: after `cad stop`, once the script's worker ended when idle, or
after a run whose `retired: ...` line says its worker went near its memory ceiling. A run
of an unchanged model says `took ...: nothing ran`.

What makes a body run on every build is counted on the run's line (`2 misses, 0 hits, 2
uncached`) and named under it (`not retained: ...`):

- **A shape made past build123d.** One made by calling `OCP` directly (a
  `BRepOffsetAPI_MakeFilling`, a sewing) has no key, so every operation downstream of it
  runs on every build and its body is never replayed. Reach for `OCP` to ask a question;
  to make a shape, use build123d's operation (`Face.make_surface_patch` for a filled
  cap), or make it in a `@memo` function of values that returns it as made.
- **An attribute of your own on a shape** (`shape._stood = location`) is part of that
  shape's key while its value is plain data: a number, a string, a `Location`, a tuple or
  a dict of them. A function or an object of your own cannot be compared, so every
  operation on that shape runs on every build (the line says `uncached`, and blames a
  shape no keyed call made): keep such data beside the shape, in a dict by label.
- **A file read past the engine's readers**: [inputs](#inputs).
- **A program the body runs** (`subprocess.run`, `os.system`, a `multiprocessing` pool)
  or a server it connects to: what comes back is in no file, so the body runs on every
  build, and so does one made of what the script's load asked a program. Read the files
  the program would read in the body itself.
- **A file a thread reads** (a `ThreadPoolExecutor`, `threading.Thread`,
  `asyncio.to_thread`): the engine cannot tell which body it went to, so the body runs on
  every build, and so does one made of what a thread read as the script loaded. Read the
  files in the body itself; a pool that only computes keeps the body's key.

What the engine cannot see is yours to keep out of a body. Beside the clock, environment
variables and randomness, that is a file only tested for (`Path.exists`) and state one
body leaves in a module for another.
`bracket.build(verify=True)` tests it: it runs every body the engine would replay and
compares each fresh result with the kept one (`.models[0]["verify"]`).

`bracket.build()` returns the run's report as data, a dict per model in `.models`: `id`,
`memo`, `bodies` (each `run`, `replayed` or `loaded`), `retention` (each body's
`fallbacks`, the reasons it runs on every build, and the files it `reads`), `timings` and
`children`; `build(profile=True)` adds function timings. `-c` imports from the working
directory, so run it in the script's folder:

```bash
cd src && cad run -c "import bracket; print(bracket.bracket.build().models[0]['retention'])"
```

## `@memo` marks stages

`@memo` (`from cad.build123d import memo`) marks a function the engine may replay whole
instead of running. A call of it in a run is keyed by its code and its arguments, and a
second call with the same arguments in one run is a new placement of the first one's
result. Outside a run it is its function.

- **Mark rarely.** The engine already replays every kernel operation of any model, so a
  memo hit saves only the Python cost of those calls (0.1 to 0.4 ms each). Mark a function
  that holds seconds of kernel work an edit elsewhere leaves alone, roughly a thousand
  kernel calls or more: whole sub-assembly stages (measured: 1.3 to 3 s each, twice as
  fast on an edit). Never mark per part, or a helper called many times: those measured
  under 0.1 s.
- **Mark the body several models share.** A kernel operation is kept for the body that ran
  it (a model's, or a `@memo` call's), never shared between two models, so nine models
  that pose one robot each build the robot again (each run's line says `0 hits`) unless
  its builder is marked: then it runs once and the others replay it
  (`bodies 1 run, 1 replayed`).
- **Arguments by value**: numbers, strings, bools, `None`, tuples, lists and dicts of
  them, enums and paths; build123d's `Location`, `Vector`, `Axis`, `Plane`, `Color`
  and `Rotation`; a `Material`; a shape this run made. A call given anything else (a
  callable, an arbitrary object) runs every time.
- **Geometry back**: a shape, or a tuple, list or dict of shapes. A call returning
  anything else runs every time. Shapes it made with OCCT's own makers, returned as made,
  are keyed by the call: the way to keep a construction build123d has no operation for.
- **No methods**, and **pure**: it reads only what its key holds and changes nothing
  outside itself. A global it sets for another function, or an argument it mutates, is
  not seen, and a replay leaves it undone.
- **Return an assigned name.** A `@memo` function names what its `return` statement makes
  in itself, so marking a helper that returns `body - holes` renames those elements
  once; marking one that returns `body` renames nothing.

A run's progress (a bar on a terminal, the same on the model's page) names each `@memo`
call and each child model as it begins, so a long body split into stages shows where its
time goes.

## Inputs

What a body reads is an input of its run, by the file's bytes, and a changed file
re-runs the body that read it. Anchor paths on the script, so a run reads the same file
from any working folder:

```python
from pathlib import Path

import build123d as bd
from cad import xbf, stl

HERE = Path(__file__).resolve().parent


@xbf
def rig():
    motor = xbf.read(HERE / "../vendor/motor.xbf")
    motor.label = "motor"
    pcb = stl.read(HERE / "../scans/pcb.stl").bounding_box()   # an input, by the scan's bytes
    tray = bd.Box(pcb.size.X + 6, pcb.size.Y + 6, 6)
    tray.label = "tray"
    return bd.Compound(children=[tray, bd.Pos(0, 0, 20) * motor], label="rig")
```

- **`step.read(path)` and `xbf.read(path)`** copy a document's geometry into the model as
  a build123d compound tree: each assembly a `Compound`, each part named, coloured and
  given its material as the file has them, each element keeping the name the file gives
  it. An xbf's joints, mechanism states, sequences and animations are not imported: a
  part is a part. Take the tree's parts placed with `leaves(tree)` (`cad.build123d`),
  never `located` or `moved` on a node of it, which copies the whole assembly
  ([opening geometry](inspection-and-validation.md#opening-geometry)).
- **A vendor STEP is converted once**: `cad export vendor.step vendor.xbf` writes an
  xbf of it, which `xbf.read` reads many times faster than `step.read` parses the STEP
  (seconds against most of a minute for a large assembly), with the same names. Keep the
  xbf beside the STEP and read the xbf.
- **A STEP that names other files as its parts** (an external reference, written by a
  CAD tool's multi-file export) is refused by name, here and in the viewer and
  `cad export`: export it again from its CAD tool as one file.
- **`stl.read(path)`** reads an `.stl` as data, never a shape: `vertices`, `triangles`,
  `name` and `bounding_box()`. A document holds B-rep alone, so a mesh is measured and
  built from, never placed in a model.
- **Every file the body's Python opens** for reading is an input too: `open`,
  `json.load`, `Path.read_text`, `np.loadtxt`. A file opened only for writing is not.
- **Every folder the body lists** is an input by its names: `glob`, `os.listdir`,
  `os.walk`, `Path.iterdir`. A file added, removed or renamed there re-runs the body,
  whatever the pattern it listed with, so list a folder of the inputs alone (`parts/`),
  not the script's own, where the run writes its files.
- **build123d's `import_step`, `import_brep` and `import_stl`** are inputs by the file's
  bytes as the engine's readers are. Prefer `step.read` (names, colours, materials, the
  assembly tree) and `xbf.read` (fastest); `import_stl` makes a mesh, which no model
  holds.
- **A read past the engine runs the body on every run**: OCCT's readers driven directly
  (`BRepTools.Read_s`, `STEPControl_Reader`, ...) read files where the engine cannot hear
  them.

## Documents and workers

- **The id names the model, not a state of it.** It is that of the model's `.xbf`
  (`bracket.id`, without a call), which is named for the function or for
  `@xbf(name="bracket")`. A renamed function is a new document, and two models of one
  name in a folder, in one script or two, save one file and are one document, the last
  one built: nothing refuses it.
- **What names the state** is the key of the code and inputs the document was built
  from, `handle.report["closure"]["key"]` (`cad inspect model.xbf --query closure`
  prints the closure). A file derived from a document (a simulator's description, a GLB
  beside a film) that records the key can tell whether the document has been built from
  other sources since. The key is `None` where the model's code cannot be keyed.
- **A document is its `.xbf`**, across restarts: its id answers every command as
  last built while the file is there, and with the file gone the id names nothing: run its
  script again. cad keeps no other copy of it, so to be rid of a document is to delete its
  file. Delete only what the person asked to delete.
- **A shape with no script** (a notebook cell, a REPL, a script that only holds a
  shape) is saved: `cad.save(shape, "plate.xbf")` makes a document of it, served on
  its page and exported like any other, and returns its handle. Joints, mechanism states
  and sequences on the shape go with it; a GLB's animations are passed as
  `animations=[...]`. Any other file of a shape is `cad.export(shape, "plate.step")`. Nothing builds it again but the program that saved it. A
  decorated function in no saved file is refused, with these words.
- `cad status` lists each script's worker and what it is doing, and each document's reader.
  Every command reads a model's `.xbf` as the file it is, its worker running or not.
- **A build that runs away on memory is stopped.** A worker past
  `CAD_WORKER_CEILING_MB` (default: half the memory it may use, a container's limit
  counted, at least 4 GiB but at most three quarters; `0` for none) at two
  looks, a second apart, is stopped, and the build's error says so. The worker reads
  the setting when it starts.
