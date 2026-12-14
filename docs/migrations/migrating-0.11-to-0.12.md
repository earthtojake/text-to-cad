# Migrating from 0.11 to 0.12

This guide covers what changes for a person and for a program that talks to cad when the cad server gives
way to a worker per script, a reader per document file and a viewer that only serves pages; when cad stops
keeping a record of each document; when every command becomes a verb, then a file; and when the library keeps
what writes a model and leaves every operation on a file to the command. A document is its file: cad keeps one small library file (the project folders, the files you
opened or pinned) and nothing else about a document. Nothing needs doing by hand: the first start of the new
release carries what it can and removes the rest; a command line of 0.11 says what to type now, and a script
of 0.11 that writes models keeps running, with a warning for each spelling it should change. The library's
functions for a file end, each naming its command, with the few other changes that end
([How long an earlier spelling lasts](#how-long-an-earlier-spelling-lasts) names them). Three cases
need a step of yours: [a project that pins cad in its own environment](#a-project-that-pins-cad), [a plugin cad
does not keep up to date](#the-skills-and-the-cad-app-of-011), and [going back to 0.11](#going-back-to-011).
0.12 also moves models to build123d 0.15, on the nanocct kernel binding, and to Python 3.12 or later: a model that
imports `OCP` itself needs the edits in [Migrating model code to build123d 0.15](migrating-to-build123d-0.15.md).

Each change names its tier of the compatibility law ([law 14](../design/laws.md#the-design-laws),
"Compatibility, by who pays for a break"), which says what a change of its kind keeps working.

## Your data (tier 3)

The first process of 0.12 that reads the library (the viewer as it starts, or a command) reads the records
0.11 kept in the state folder (`documents/`, `recents/`) once, writes `library.json` there, and removes them.
Where the viewer carried them, `cad status` says what it did in one line while it runs.

| 0.11 | Now |
| --- | --- |
| A CAD file you opened, with its pin | Carried: it is in Recents as before, pinned as before |
| A model a script built | Listed again, as its `.xbf`, the next time its script runs. Its pin and its opened time are not carried: 0.11's record of a model named no file |
| A model's id (from its script and function) | Its `.xbf`, which a command takes, and which running the script prints; its page's link holds the id of that file. A bare id is not a command's argument any more, and an old page link names nothing: `... is a page of no file this computer holds` |
| A model's page, `<viewer>/<id>` | `<viewer>/p/<id>`: a page's link of 0.11 (a tab left open across the update, a link kept) is sent on to it, its query kept |
| A card's picture | Taken again the next time its page is open |
| A file that was already gone | Not carried |
| An `.xbf` written by cadgen 0.8.0 or earlier (format `xbf/8` or older) | Refused in one line, which names its format and what to do: run its model's script again. An `xbf/8` without its script can be converted once with 0.11, the last release that reads it: `cad xbf export OLD.xbf NEW.xbf`. Every `.xbf` written since 0.8.1 (`xbf/9`) is read as the next row says |
| An `.xbf` written by cadgen 0.8.1 to 0.11 (format `xbf/9`) | Opens, shows, is inspected and exports as before, with no source and no rebuild: `cad export` to STEP, STL, 3MF, GLB, a DXF, MJCF, URDF, another `.xbf`, or a mesh at another tolerance or angle, and `xbf.read` in a model. What needs the CAD kernel converts it to `xbf/10`, its parts keyed by a rule no read moves, and the first time it does, writes the converted document over the file, in place, its original build closure kept and the conversion recorded beside it, and says so in one line: `cad: converted old.xbf from xbf/9 to xbf/10 in place`. Every read after opens it as an `xbf/10`. A file that cannot be written (read-only, another user's, on a read-only volume) is left as it is and converted in memory on each read; `cad export old.xbf new.xbf` saves the converted document elsewhere. An earlier release does not read the converted file, nor any `.xbf` 0.12 writes ([Going back to 0.11](#going-back-to-011)): keep a copy of one you may need in 0.11 and cannot build again. Running its model's script builds it once more and writes it in `xbf/10` |

## Documents, workers and the viewer (tier 1)

- **A document lives while its file does.** With a model's `.xbf` gone, its page names nothing, and
  running its script writes the file again. The states `unsaved` and `detached` are gone, and no
  message names a command that builds a document again.
- **Builds need no server.** A script's library starts its own worker, or joins the one alive, and builds in its own
  process where none can run. `cad server start` starts the viewer alone and says so; the viewer builds, reads and
  meshes no document.
- **The viewer makes no environment.** `cad run` and every command make the kernel's and an integration's
  environment themselves. A 0.11 library run by a Python of its own that lacks `cad[coacd]`, decomposing a mesh
  (`cad.mujoco.decompose`), no longer has the viewer make coacd's environment: it says `cad[coacd]` is not in that
  environment and to run the script with `cad run` or install `cad[coacd]` there.
- **A run starts no viewer and prints no page link**: it builds, writes each model's `.xbf` and prints its path.
  `cad viewer FILE` starts the viewer where none runs and opens that model's page. A model's
  handle has no page either: its `url` is `None`.
- **`cad delete` deletes your file.** 0.11's `cad delete <id>` deleted cad's own copy of a document. cad has no copy
  of a document now: a document is its file, so `cad delete PATH` deletes that file from the disk -- the one file,
  where it really is, not moved to the trash; a model's `.xbf` alone, its script stays -- with what this computer
  keeps of it (its place in Recents and Starred, what the cache kept of it), and only a file the home lists. It
  says exactly which file goes and asks first; where nobody can be asked it does nothing without `--yes`. A
  project's folder is never deleted: `cad delete` of it un-lists the project and changes nothing in it. It takes a
  path, never an id, and `--dry-run` is gone. (`cad delete LINK` is new and another thing: it deletes a document
  of the signed-in account's on `cad.fun`, by its link, asked first the same way.)
- **A run takes a model from its `.xbf` whenever the file holds the model's key**, whoever wrote
  the file last. 0.11 built again when the file was not the one the server had written.
- **A script moved to another folder is a new document**, its `.xbf` there, with that file's page. Moved
  together with its `.xbf`, it is taken from that file; moved alone, it is built.
- **The first run in a new worker says no "was ..." line** under its report: what it compares
  against is kept in the worker's memory.
- **`made_by` is read from the `.xbf`.** A build writes what made each element in the file, so `cad inspect DOC
  REF` answers `made_by` with no worker running, after a restart and on another computer the file and its source
  were shared to. Its `file` is where that source is beside the `.xbf` now, its `line` where the call is in that
  source now (`null` where the source is not there), and the new `changed` says the source is not the one the
  file was built from. A `.xbf` written before 0.12 holds none, and answers `made_by: null` until its model is
  built again; running an unchanged script takes the file as it is, so change the model (or delete the `.xbf`)
  to have it written. A worker no longer answers `{"op": "where"}`.
- **`CAD_ENGINE_MEMORY_MB` and `CAD_ENGINE_MESH` are read by nothing.** The viewer holds no document and meshes no
  part, so it has no memory budget to set and no meshing to choose: a document's reader meshes its parts. The
  viewer's status keeps `serving.memory` and its keys, with `budget` null and every count 0. Nor are
  `CAD_ENGINE_STANDBY` (no worker is kept waiting for a script), `CAD_ENGINE_CHECKS` (a manufacturing or
  interference check is measured in a process the asking command starts, not in a pool) and `CAD_VIEWER_WARM`
  (`cad viewer` warms nothing).
- **`CAD_WORKER_RSS_MB` (and its earlier spelling `CAD_ENGINE_WORKER_RSS_MB`) is read by nothing.** The workers'
  memory is no longer held to a cap together: each worker is held to its own ceiling alone (`CAD_WORKER_CEILING_MB`,
  as before), goes after a build that leaves it holding more than three quarters of it, and otherwise stays warm until
  it has been idle 20 minutes or a start at the cap on workers (`CAD_WORKERS`) needs its place. No worker goes for
  what the others hold, and a build's report no longer says `retired: the workers held more than their ... cap
  together`. A manufacturing check's memory limit, which that variable set where `CAD_CHECK_RSS_MB` did not, is
  `CAD_CHECK_RSS_MB` alone (default: a quarter of the memory the process may use, at least 2 GiB but at most half
  of it). It and the worker's default ceiling (half, at least 4 GiB but at most three quarters) are shares of a Linux
  control group's memory limit -- a container's -- where that is less than the machine's memory.
- **`cad status`** (`cad server status` runs it) lists the viewer, each script's worker with what it is doing, and
  each document's reader; nothing running is a line, never a failure. With `--json` it is `{"viewer", "workers",
  "cap", "readers", "readerCap", "account", "sharing"}`, where `viewer` is the viewer's own answer (its `identity`
  gone, its `library` saying what it carried) or `null`, `account` the cad.fun remote and who is signed in to it,
  and `sharing` whether sharing is on and agreed to; 0.11's answer of the server, with its documents, is gone. **`cad stop`**
  (`cad server stop` runs it) asks every worker and reader to stop and stops the viewer; `--workers` leaves the
  viewer running. It ends by force only a process it knows by its id and its start, which each worker and reader
  records as it starts; one it could not end is a line saying why and what to do, and exit 1.

## A project that pins cad

A model script run with a Python of its own (a project's `.venv`, `uv run python model.py`, a plain
`python model.py`) builds with the cad installed in that environment, which a project set up under 0.11 pins to
what `cad requirement` printed then: `cad==0.11.22` (`cad[build123d]==0.11.22`). That library builds nothing in its
own process: it asks the running viewer to build, and joins whichever one answers, a newer one included, rather
than start its own. So once a 0.12 viewer runs on the computer, every run of the script stops at its first model:

```
cad: this cad (0.12.0) builds in the script's own process, and reads a document in the command that asks; the cad that asked ('build') is an earlier release, which builds in the viewer: update its cad to 0.12 or later (`cad requirement` prints this cad's requirement), then run it again
```

With no viewer running it stops too, with 0.11's ``cad: the cad server is not running: run `cad server start` ``,
and the viewer that command starts now is 0.12's. Raise the pin to 0.12 or later, which builds in the script's own
process whatever release the computer runs; `cad requirement` prints the computer's:

```bash
cad requirement build123d    # cad[build123d]==0.12.0; plain `cad requirement` prints cad==0.12.0
```

Put that requirement where the project names cad (its `pyproject.toml`, a requirements file, a script's header),
then sync the environment (`uv sync`, or `pip install -r requirements.txt`). To build it with `cad build` or `cad
run` too, pin it with `==`, as printed: they make the environment of a project whose lock or header pins cad to the
computer's release, and refuse any other pin of cad in one line naming that release.

## A document's reader (tier 1)

- **A still, an inspection and an export at the default mesh of an `.xbf` or a STEP are read by that file's reader**: one process per document
  file, which holds it between its versions, takes a new version by meshing only the parts that changed, and loads
  no kernel. A handle's document is read from its file the same way. No command asks a build's worker for a still, an inspection or an export any more. The
  answers are the same bytes as before.
- **cad installs on five systems, from a wheel of each**: Linux x86_64 and aarch64 (glibc 2.28 or later),
  macOS 11 or later on arm64 and x86_64, and Windows x86_64. Each wheel carries the reader's native library, and
  cad publishes no source distribution, so an install on any other system finds no cad to install and fails
  ([What it needs](../install.md#what-it-needs)).
- **`cad status` lists the readers** where any runs (`readers   N of M`, a line each: its file, process, state,
  memory, idle time); with `--json`, `readers` and `readerCap`. `cad stop` (and `--workers`) stops them, and cad's update stops
  them before it switches. A reader exits after 20 idle minutes (`CAD_READER_IDLE_SECONDS`), at most
  `CAD_ENGINE_READERS` run at once (the processor count), and `CAD_READER=0` reads every file in the command's own
  process instead.
- **A run starts the reader of each `.xbf` it wrote**, where fewer than `CAD_ENGINE_READERS` run (it never asks
  another to stop for it), and from then on hands it each version the run writes, so the still or inspection asked
  next reads no file. `CAD_READER=0` in the run's environment starts and hands nothing.
- **The stills' cache keeps each part's mesh by its geometry, not each file's read.** `documents/<id>/stills/` is
  no longer written: `cad cache prune` removes it (kind `parts`, beside the parts' meshes of another mesher and
  this one's past 1 GiB, those used longest ago first), and the cache's `parts/` folder holds them now. Every
  install of cad on a computer whose mesher makes the same bytes -- a project's environment and the one
  `uvx --isolated` makes, a release that left the mesher alone -- shares those meshes, the page's too.

## The command line (tier 1)

Every command is a verb, then a file, and the file's suffix says its type: `cad export SRC DST`, `cad inspect
FILE`, `cad snapshot FILE OUT.png`, `cad dfm FILE`, `cad fea FILE`. A verb a type lacks is refused in one line
naming the types that have it. A tool's own checks are its integration's: `cad kicad drc BOARD`, `cad kicad erc
SCHEMATIC`, `cad mujoco check MODEL.xml`. A model builds by `cad build MODEL.py::model`, and is given by its `.xbf`,
which its build writes and prints. Wherever a
command takes a document it takes a file or a link, never a bare id, and no text asks for one. A path is on this
computer and a document's link is on cad.fun: a link to a page of this computer's viewer is the file that page
shows, and a document's link (`https://cad.fun/p/<id>`) is the document there, where `cad inspect`, `cad snapshot`,
`cad export` and `cad dfm` given one then run, as the signed-in account, and answer here; it never stands for a file
of this computer's, and `cad clone LINK` writes its files here. `cad build --remote FILE.py` builds a script
there.

A spelling 0.11 had runs nothing now: it answers in one line with the one that does it, and exits 2
(`'cad xbf export' is 'cad export SRC DST' now; 'cad export --help' says its options`).

| 0.11 | 0.12 |
| --- | --- |
| `cad run MODEL.py` | `cad build MODEL.py::model`: one model a call, in the environment `cad run` makes, the script imported as a module (its `__main__` block does not run); `cad build MODEL.py` builds a script's one model, and of a script with several prints each one's address and builds nothing. `cad run MODEL.py` still works, and runs the program as before |
| `cad xbf export arm.xbf arm.step arm.stl`, `cad step export ...`, any `cad <type> export` | `cad export arm.xbf arm.step`, then `cad export arm.xbf arm.stl`: one destination a command, its format by its suffix |
| `cad <type> snapshot FILE OUT.png` | `cad snapshot FILE OUT.png` |
| `cad <type> inspect FILE [REF]` | `cad inspect FILE [REF]` |
| `cad <type> dfm FILE` | `cad dfm FILE` |
| `cad xbf interference FILE`, `cad step interference FILE` | `cad inspect FILE --interference` |
| `cad xbf ranges FILE`, `cad step ranges FILE` | `cad inspect FILE --ranges` |
| `cad xbf solve FILE`, `cad step solve FILE` | `cad fea FILE` |
| `cad urdf validate ROBOT.urdf`, `cad srdf validate ROBOT.srdf` | `cad inspect ROBOT.urdf`, `cad inspect ROBOT.srdf`: the same check, options and exit status |
| `cad kicad_pcb drc BOARD`, `cad kicad_sch erc SCHEMATIC` | `cad kicad drc BOARD`, `cad kicad erc SCHEMATIC` |
| `cad gsl validate MODEL.gsl`, `cad gsl export MODEL.gsl OUT`, `cad gsl snapshot MODEL.gsl OUT.png` (0.11.24) | `cad inspect MODEL.gsl`, `cad export MODEL.gsl OUT` (`.glb`, `.stl` or `.3mf`), `cad snapshot MODEL.gsl OUT.png`: the same mesh, check and still, with the same `--define`, `--depth` and `--strict` (`--mesh STL` is `inspect`'s). `cad run gsl ...` is omega's `gsl` as before |
| `cad kicad_pcb export BOARD --to KIND -o DIR`, a schematic's the same | `cad export BOARD DST [--as KIND]`: DST a file by its suffix (`board.step`, `board.glb`, `outline.dxf`, `board.xml` for the IPC-2581, `pos.csv --as pos`), or a folder (ending in `/`) or a `.zip` for the Gerbers, drill files, ODB++ or PDF (`fab/gerbers/ --as gerbers`); a schematic's `.pdf`, `.net`, `.csv`, or its SVGs into a folder or a `.zip` |
| `cad model <operation> ...` | the verb above |
| `cad server status`, `cad server stop` | `cad status`, `cad stop`: the old spellings still run them, saying the new one in a line on stderr |
| `cad server start` | `cad viewer` to open a page; `cad server start` is kept, and starts the viewer alone (`--foreground` runs it in that process) |
| bare `cad server` | `cad viewer`, `cad status` or `cad stop`, which its one line names |
| `python -m cad_server.cli.<type> <operation> ...` | `python -m cad._cli.export ...`, `python -m cad._cli.inspect_ ...`, `python -m cad._cli.snapshot ...`, `python -m cad._cli.dfm ...`, `python -m cad._cli.fea ...`, as `cad <verb>`; there is no module of a type's. The 0.11 spelling runs nothing: it says its module is gone, then the one line above that `cad` gives the same spelling, and exits 2 |
| `cad orcaslicer presets\|complete` | none: OrcaSlicer's own command line slices a project saved from its app as it is; `cad orcaslicer` keeps one operation, `thumbnails` |
| `cad serve DOC` | `cad viewer DOC`; `cad serve` is answered as any unknown command is |
| `cad delete <id> [--yes] [--dry-run]`: cad's own copy of a document deleted, asked first | `cad delete PATH [--yes]`: the file the home lists deleted from the disk, asked first by its real path, with what this computer keeps of it; a project's own folder un-listed and nothing in it changed. An id is no path, and is refused as a path the home lists nothing of; `--dry-run` is an unrecognized argument (`cad delete LINK` deletes an account's document on `cad.fun`, asked first the same way) |
| none: the home's lists were the page's alone | `cad list [recents\|starred\|projects\|FOLDER] [-q WORDS] [--json]`: what the viewer's home lists, read with no viewer running; `--remote`: the signed-in account's documents on `cad.fun` |
| none: every build and every read ran on this computer | `cad build --remote FILE.py[::MODEL] [--name NAME] [--out NAME]`: one script built on `cad.fun`, its document (named as the script or as `::MODEL`, or `--out`'s) committed to the signed-in account and its link printed; and `cad inspect\|snapshot\|export\|dfm LINK ...`: the command run on `cad.fun` for the document the link names, its answer and its files here. Ctrl-C cancels either there |
| `cad export <id> arm.step` | `cad export arm.xbf arm.step`: a bare id is refused as any word that is no file is |
| `cad snapshot BOARD.kicad_pcb OUT.png` (`--display MODE`, `--window X0,Y0,X1,Y1`), `cad snapshot SCHEMATIC.kicad_sch OUT.png` (`--sheet PATH`, `--border`), and `cad snapshot --job` of a board's Quick Edit packet | none in cad: KiCad's own plot, `cad run kicad-cli pcb export png ...` (a schematic's `sch export png ...`), which the line names ([What cad drew and read of a board or a schematic](#what-cad-drew-and-read-of-a-board-or-a-schematic)) |
| `cad inspect BOARD.kicad_pcb`, `cad inspect SCHEMATIC.kicad_sch [REF]` | none in cad: KiCad's own summary of a board, `cad run kicad-cli pcb export stats ...`, and KiPy, which reads a board or a schematic inside its edit, which the line names |

`cad export a.xbf b.xbf`, refused in 0.11, writes a copy of the document, its build closure with it.
`cad dfm` of a KiCad board or schematic is refused, naming `cad kicad drc` or `cad kicad erc`; `cad snapshot` of one,
naming KiCad's own plot of it; and `cad inspect` of one, naming what reads it now. `cad kicad_pcb snapshot`, `cad
kicad_pcb inspect` and the schematic's name the same, not the verb.

## The library (tier 2)

The library is for writing models, and the `cad` command is the one home of every operation on a file
([law 20](../design/laws.md#the-design-laws)). `import cad` holds the document types, each its decorator
(`@xbf`, `@step("arm.step")`), its reader and its edit, and two functions on what a program holds:
`cad.save(shape, "plate.xbf")`, a shape saved as a model, and `cad.export(source, dst, as_=None)`, a shape or the
handle a model's call returns written to one file. A source with no destination is refused in one line, as are a
`.xbf` given to `cad.export` with a shape (`cad.save`'s), any other file given to `cad.save` (`cad.export`'s), and
a file's path or a model not yet called given to `cad.export` as its source. A model's file is its `.xbf`, and the
document type is `xbf`.

Every function the library had for a file is removed in 0.12, with no release of warning
([How long an earlier spelling lasts](#how-long-an-earlier-spelling-lasts)): each name raises `ImportError` in
one line that names the command, which does what the function did, with the same options as flags. A script that
read a function's result runs the command with `--json` and reads the same fields as keys:
`json.loads(subprocess.run(["cad", "inspect", "arm.xbf", "--json"], capture_output=True, text=True).stdout)`.

| Removed | 0.12 |
| --- | --- |
| `cad.inspect(source)`, which answered the file's closure | `cad inspect FILE --query closure` (without `--query`, a summary and the closure) |
| `cad.inspect(source, ref)`, `cad.inspect(source, query=...)`, and 0.11's `cad.<type>.inspect(...)` | `cad inspect FILE [REF] [--query QUERY]` |
| `cad.inspect(source, interference=True, poses=[...], fits=[...])`, `cad.xbf.interference(...)`, `cad.step.interference(...)` | `cad inspect FILE --interference`, a `--pose POSE` and a `--fit A B` for each |
| `cad.inspect(source, ranges=True)`, `cad.xbf.ranges(...)`, `cad.step.ranges(...)` | `cad inspect FILE --ranges` |
| `cad.inspect("robot.urdf")`, `cad.inspect("robot.srdf", urdf=...)`, `cad.urdf.validate(...)`, `cad.srdf.validate(...)` | `cad inspect robot.urdf`, `cad inspect robot.srdf --urdf robot.urdf` |
| `cad.snapshot(source, "arm.png", ...)`, a handle's `handle.snapshot("arm.png", ...)`, `cad.<type>.snapshot(...)` | `cad snapshot FILE arm.png` |
| `cad.dfm(source, process="cnc", ...)`, `cad.<type>.dfm(...)` | `cad dfm FILE --process cnc` |
| `cad.dfm(shape, ...)`, `cad.build123d.dfm(shape, ...)`, `cad.build123d.cnc(shape)`, `cad.build123d.sheet_metal(shape)`, `cad.build123d.molding(shape)`, `cad.build123d.printing(shape)`: a live shape checked in the script's process | the check of a file: a model's `.xbf` (`cad dfm part.xbf --process cnc`, `sheet`, `molding` or `printing`), or the shape written first (`cad.export(shape, "part.step")`, then `cad dfm part.step ...`) |
| `cad.fea(source)`, `cad.fea(source, study=..., out=...)`, `cad.xbf.solve(...)`, `cad.step.solve(...)` | `cad fea FILE`, `cad fea FILE --study STUDY --out DIR` |
| `cad.export("arm.xbf", "arm.glb")`, a file's path as the source, and `cad.xbf.export(...)`, `cad.step.export(...)`, every `cad.<type>.export` | `cad export arm.xbf arm.glb`; in the script that calls the model, `cad.export(arm(), "arm.glb")` |
| `cad.export(arm, "arm.glb")`, the model itself as the source | `cad.export(arm(), "arm.glb")`: the handle its call returns |
| `cad.export(board, "fab/gerbers/", as_="gerbers")`, `cad.export(schematic, "board.net")`, `cad.kicad_pcb.export(board, to="gerbers", out="fab/gerbers")`, a schematic's the same, and the result's `.written` and `.warnings` | `cad export BOARD fab/gerbers/ --as gerbers`, `cad export SCHEMATIC board.net` (`--json`: `written`, `warnings`) |
| `cad.kicad.drc(board)`, `cad.kicad.erc(schematic)`, `cad.kicad_pcb.drc(...)`, `cad.kicad_sch.erc(...)` | `cad kicad drc BOARD`, `cad kicad erc SCHEMATIC` |
| `cad.mujoco.check(path)` | `cad mujoco check FILE` |
| `cad.gsl.validate(path, ...)`, `cad.gsl.export(path, out, ...)`, `cad.gsl.snapshot(path, out, ...)` (0.11.24) | `cad inspect MODEL.gsl`, `cad export MODEL.gsl OUT`, `cad snapshot MODEL.gsl OUT.png`, the keyword arguments as flags (`--define r=6`, `--depth 7`) |
| `cad.dxf.check(path)`, and the engine's own `validate_dxf_file(path)` | `cad inspect plate.dxf`, new in 0.12: the drawing checks a DXF export runs, on any DXF on disk, answered as every check is |
| `cad.build123d.leaves(tree)` | build123d's own: `[leaf.located(leaf.global_location) for leaf in tree.leaves]`, each leaf placed where it stands, out of the tree, on the same B-rep |
| `cad.build123d.leaves(tree, paths=True)` | the same, with `[node.label for node in leaf.path]` for a leaf's path: a tree `step.read` or `xbf.read` returns has one unlabelled node above its root, so the path begins with `""` |
| a handle's `.url` | none: it was `None` |
| a `cad.results.CheckResult`, `FeaResult` or `ExportResult` returned to a script | the command's `--json`, the same fields as keys (`ok`, `status`, `findings`, `measurements`, `written`) |

A script run with `cad run` gets an integration by importing its tool or its `cad.<integration>` module, as
before; it no longer gets one by calling a function for a file, since there is none to call.

Each other spelling of 0.11 still works, says once a process that it is deprecated and which spelling to use
(`CadDeprecationWarning`, at the line that spelled it), and keeps working for at least one minor release:

| 0.12 writes | Still works, with a warning |
| --- | --- |
| `cad.save(shape, "plate.xbf")` | `xbf(shape, "plate.xbf")`, `xbf(shape, name="plate")`, `model(shape, ...)` |
| `cad.export(shape, "plate.step")` | `step(shape, "plate.step")`, and `glb`, `stl`, `threemf` and `dxf` given a shape |
| `from cad import xbf`, `@xbf`, `@xbf("XBF/arm.xbf")` | `from cad import model` and `@model` (`cad.model is deprecated; use cad.xbf`) |
| `xbf.param(...)`, `xbf.read(path)` | the same on `model` |
| `sheet, _, t = bd.sheet_shells(solid)`, `flat, face_map = bd.unfold(sheet, bd.SheetMetalParameters(thickness=t, k_factor=K))`, `flat.clean()`: build123d 0.14's own ([Sheet metal](migrating-to-build123d-0.14.md#sheet-metal)) | `cad.build123d.unfold(solid, k_factor=K)` |

The earlier names that nothing of cad's used are removed, and each now fails as a name the library never had does
(`ModuleNotFoundError`, `ImportError`, `AttributeError`):

- the eight modules, `cad.read_xbf`, `cad.read_mesh`, `cad.results.ValidationResult` and `ValidationIssue`, which
  0.11.0 deprecated and which warned through every release of 0.11;
- the six flattening helpers on `cad.build123d` and `cad.mujoco.compile_model` and `compile_findings`, which warned
  from 0.11.16 alone;
- `CheckResult.issues` and `CheckFinding.element`, the names a check's findings and a finding's place had before the
  checks shared one shape, `cad.orcaslicer.presets` and `complete` (below), and `cad.engine.places.earlier_cache_dir()`,
  which never warned.


| 0.12 writes | Removed |
| --- | --- |
| `from cad.build123d import overlap_volume, closest_points, mass_properties, ...` | `cad.geometry` (its `Matrix3` has no public name) |
| build123d's own calls: `bd.Plane(face).to_local_coords(face)` lays a face into XY, `bd.offset(profile, amount=kerf)` | `cad.flatten` |
| `cad.inspect("robot.urdf")` and `cad.inspect("robot.srdf", urdf=...)`, a `cad.results.CheckResult` | `cad.findings` (private: nothing of a model's needs it) |
| the same | `cad.xml_common` (private) |
| the same | `cad.urdf_source` (private) |
| the same | `cad.srdf_source` (private) |
| the same | `cad.srdf_validation` (private) |
| nothing: cad hides a font file that breaks `import build123d` itself | `cad.check_fonts`, `python -m cad.check_fonts` |
| `from cad import xbf`, `xbf.read(path)` | `cad.read_xbf(path)` |
| `from cad import stl`, `stl.read(path)` | `cad.read_mesh(path)` |
| `cad.results.CheckResult(ok, path, findings, summary)`, read as `.findings` | `cad.results.ValidationResult(ok, path, issues=, summary=)` |
| `cad.results.CheckFinding(severity, code, message, location, hint)`, its place read as `.location` | `cad.results.ValidationIssue(severity, message, element=, code=, hint=)` |
| `result.findings` | `result.issues`, of a `CheckResult` |
| `finding.location` | `finding.element`, of a `CheckFinding` |
| build123d's own: `bd.Plane(face).to_local_coords(face)` on the part's face, then `bd.offset(profile, amount=kerf)` | `cad.build123d.flat_pattern(...)` |
| build123d's own selectors: `shape.faces().filter_by(bd.GeomType.PLANE)`, then `.filter_by(bd.Axis.Z)` and `.sort_by(bd.Axis.Z)` | `cad.build123d.planar_faces(...)` |
| `bd.Plane(face).to_local_coords(face)`, build123d's own | `cad.build123d.flatten_face(face)` |
| `bd.Plane(face).to_local_coords(face)` for each face | `cad.build123d.flatten_faces(faces)` |
| `a + b`, or `a.fuse(b).clean()`, build123d's own | `cad.build123d.union_faces(...)` |
| `bd.offset(profile, amount=...)`, build123d's own | `cad.build123d.offset_profile(profile, ...)` |
| `mujoco.MjModel.from_xml_path(path)`, MuJoCo's own | `cad.mujoco.compile_model(path)` |
| `cad.mujoco.check(path)`, whose result holds the compile's findings | `cad.mujoco.compile_findings(path)` |
| nothing: the folder it named, `cadgen` in the cache folder (`~/.cache/cadgen`, on Windows `%LOCALAPPDATA%\cadgen`), is what the releases before 0.10 cached, which no release reads; delete it by hand | `cad.engine.places.earlier_cache_dir()` |
| OrcaSlicer's own command line on a project saved from its app (File > Save Project), which slices as it is | `cad.orcaslicer.presets(kind)` |
| the same | `cad.orcaslicer.complete(...)` |

`cad.orcaslicer.presets` and `complete`, the library behind `cad orcaslicer presets` and `complete`, warned of
nothing: those commands said from 0.11.16 that they were deprecated, and the library's names go with them, for from
OrcaSlicer 2.5 the built-in presets they completed are binary caches they cannot read. `cad.orcaslicer` itself stays,
with no name of its own: its one operation is the command's, `cad orcaslicer thumbnails`.

The drawing checks a DXF export runs are `cad inspect plate.dxf` on any DXF on disk, whoever wrote it: its findings
(each a `severity`, `code` and `message`), none for a clean drawing. The engine's own
`cad.engine.export.dxf.validate_dxf_file(path)` is gone with `cad.dxf.check`.

The decorators, `xbf.read` and `xbf.param` are as they were, and warn of nothing. A model's `.xbf` is written by
every run that declares a model, at the decorator's path or, with none, `<name>.xbf` beside the script.

## KiCad's checks and edits (tiers 1 and 2)

What `cad kicad drc`, `cad kicad erc` and a board's edit say:

- **`cad kicad drc` says KiCad's report as KiCad wrote it.** Each item of a finding (its `items`, and
  `measurements["drc"]`'s) is KiCad's `uuid`, `description` and `pos`: `kind`, `layers`, `net`, `ref` and `part`
  are gone, and so are a finding's `layer`, `at_source` and `note` in `measurements["drc"]`. KiCad's words name the
  part, the pad and the net (`Pad 2 [GND] of R1 on F.Cu`). A copper sliver, which KiCad reports with no item and no
  position, has none: cad no longer looks for it in the saved copper.
- **`cad kicad erc` lists KiCad's ERC alone.** The two warnings cad added from its own reading of the sheets,
  `pin_on_wire_span` and `wire_end_on_wire_span` (a pin, or a wire's end, on another wire's span with no junction,
  which KiCad joins and its ERC passes), are gone, and the summary's count of warnings with them. The check still
  runs on the project's root sheet, whichever sheet it is given.
- **A board edit's `net_changes` are asked of KiCad's open board, and no file is read.** Each item is held to the
  net the block gave it, else the one KiCad held for it as the block began, where 0.11 took the one the file had.
  Copper the block places or moves onto another net's pad is said as before, with the same fields (`kind`, `id`,
  `ref`, `was`, `now`, `pad`, `joined`). Copper KiCad moved as it loaded the board (a via the file saves on `GND`
  through a `VBUS` pad) is on the pad's net when the block begins, so it is no longer said, and the save writes it
  on that net. `pad` is a pad of the new net that KiCad connects the item to and finds under its copper; `joined`,
  for an item over no such pad, another moved item KiCad connects it to, not only one it touches.

### The router is no longer part of cad

| 0.11 | 0.12 |
| --- | --- |
| `from cad.kicad import route`, `route(b, plan)` inside a `kicad_pcb.edit` block, and its answer `cad.kicad.Routed` | Gone: either name raises `ImportError` in one line saying so. cad routes no board: make the tracks and vias with KiPy inside the edit (`Track`, `ArcTrack`, `Via`, written with `b.create_items([...])` in a commit) and check them with `cad kicad drc` |

A script that called `route` stops at that line; nothing it saved before changes, and a board it routed keeps its
copper.

### What cad drew and read of a board or a schematic

cad no longer draws a still of a KiCad board or schematic, says what one holds, or reads one for a script. A board and
a schematic are looked at with KiCad's own plots and reports, run by its own command line through `cad run
kicad-cli`, and read through KiPy inside their edit; the viewer shows them as before.

| 0.11 | 0.12 |
| --- | --- |
| `cad.snapshot(board, "board.png")`, `cad.snapshot(schematic, ...)` | Gone with every function the library had for a file ([The library](#the-library-tier-2)); the command, `cad snapshot BOARD board.png`, is refused in one line naming KiCad's own plot: `cad run kicad-cli pcb export png ...` (a schematic's `sch export png ...`) |
| `cad.kicad_pcb.snapshot(...)`, `cad.kicad_sch.snapshot(...)` (0.11's spellings of the line above) | Gone: either name raises `ImportError` in one line naming the same plot |
| `cad.inspect(board)`, `cad.inspect(schematic, ref)`: a board's format, thickness, size, layers, parts and nets; a schematic's sheets, parts and nets, and what a reference names | Gone the same way; the command, `cad inspect BOARD`, is refused in one line naming what reads it now: KiCad's own summary of a board, `cad run kicad-cli pcb export stats ...`, and KiPy inside the file's edit (`with kicad_pcb.edit(path) as board:` `board.get_footprints()`, `board.get_nets()`; a schematic's `schematic.get_symbols()`) |
| `cad.kicad_pcb.inspect(board)`, `cad.kicad_sch.inspect(schematic, ref)` (0.11's spellings of the line above) | Gone: either name raises `ImportError` in one line naming the same |
| `cad.kicad_pcb.read(board)` (the board's index: its parts, pads, nets, tracks, vias, zones and outline, and `resolve(ref)`), `cad.kicad_pcb.inside(...)` (the even-odd test of its shapes), `cad.kicad_sch.read(schematic)` (the hierarchy's sheets, symbols, pins and nets, and `resolve(ref)`) | Gone: each name raises `ImportError` in one line saying so, and that a board or a schematic is read through KiPy inside its edit: `with kicad_pcb.edit(path) as board:` then `board.get_footprints()`, `board.get_nets()`, `board.get_tracks()`; a schematic's `schematic.get_symbols()`. A block that changes nothing saves nothing, and KiCad's netlist of a schematic is `cad export SCHEMATIC design.net` |

## The CAD app's tools (tier 1)

The CAD app (the CAD tabs in Codex) offers the agent `cad_open` and `cad_show`, and the verb tools again: `cad_build`,
`cad_inspect`, `cad_snapshot`, `cad_export`, `cad_dfm`, `cad_list` and `cad_delete`, each its `cad` command run with `--json`, answering at once
with that command's JSON (its arguments are the command's positionals and options, `--min-volume` as `min_volume`).
It never signs in. `cad_view` and `cad_screenshot` are gone.

| 0.11 | 0.12 |
| --- | --- |
| `cad_inspect`, `cad_snapshot`, `cad_export` (to 0.11.9; 0.11.10 to 0.11.22 answered each with its command): each started an operation (`requestId`), then `action: "status"` with its `operationId` and `epoch` (and `afterSequence`, `waitMs`) answered `{"state", "result"}`, or `action: "cancel"` | Each call answers at once, with what `cad <verb> ... --json` prints; no `requestId`, `action`, `operationId`, `epoch`, `afterSequence` or `waitMs`. A refusal of the command's (`{"ok": false, "error", "reason"}`) is an error result |
| `cad_inspect {"source", "ref"?, "query"?}`, its answer `{"inspection": ...}` with the summary's `text` | The same three, and every other option of `cad inspect` (`interference`, `pose`, `sweep`, `fit`, `min_volume`, `ranges`, `step`, `clearance`, `joint`, `verbose`, `strict`, `packages`, `urdf`); its answer is `cad inspect --json`'s object, no `text` |
| `cad_snapshot {"source", "output"}` or `{"packet"}` (an object or its path), with `display`, `camera` and `pose` an object or a string, `annotation` and `measurements` an object, a list or a path | `{"source", "dst"}` (`output` is `dst`) or `{"job"}` (`packet` is `job`, its JSON or its path; `out` the folder its outputs go to), with `cad snapshot`'s options, each a string as the command takes it (an object as its JSON); `preview` is new |
| `cad_export {"source", "destinations": [...]}`, up to 32 at once | `{"source", "dst"}`: one destination a call, as `cad export`; `as`, `tolerance`, `angle` and `zero` as its options |
| No build tool | `cad_build {"source": "/abs/arm.py::arm"}`, which is `cad build`; with `remote` (and `name`, `out`), `cad build --remote` |
| No tool ran CAD work anywhere but on this computer | `cad_inspect`, `cad_snapshot`, `cad_export` and `cad_dfm` given a document's link as `source` run on `cad.fun`, as their commands do; `dst` stays a path of this computer's |
| No manufacturing check | `cad_dfm {"source"}` with `cad dfm`'s options (`process`, `material`, `strict` and each process's) |
| No tool listed what the home shows | `cad_list {"place"?, "search"?, "remote"?}`, which is `cad list`: Recents, Starred, the projects or a project's folder, as the home reads it; with `remote`, the signed-in account's documents |
| No tool deleted a file | `cad_delete {"source", "yes"}`, which is `cad delete`: the file the home lists removed from the disk, with what this computer keeps of it, or a project un-listed. Without `yes` true it changes nothing and is refused (`confirmation_required`), naming the path that would go, so the agent asks the person first. Given a document's link, it deletes that document of the account's instead, asked the same way; its annotations say the most it does (`destructiveHint` true) |
| No tool reached an account | `cad_push {"source", "name"?, "share"?, "no_source"?, "yes"?}` and `cad_clone {"link", "dst"}`, which are `cad push` and `cad clone`: a file uploaded to the signed-in account, and a document's files written into a new folder |
| `cad_view`: the models open in the thread's CAD views, what the person had selected and the camera | What the person means comes with their message: the references they copy from the view or send with Quick Edit, each read with `cad_inspect` or `cad inspect FILE '<ref>'` |
| `cad_screenshot`: a PNG of what a CAD view showed | `cad_snapshot` or `cad snapshot FILE OUT.png`, of a model (its `.xbf`) or any CAD file, and `cad snapshot --job '<packet>'`, each view of a Quick Edit's snapshot packet with what the person drew on it |

`source` and `dst` are absolute paths, as before; a path another option names (a `job` file, an `annotation`) is read
from the agent's folder. A session that started before the update may still list `cad_view` and `cad_screenshot`: a
call by either name answers in one line with the command that does its work now. The view's own call (`cad_sync`) no longer says what it shows to an agent or answers
a capture; its page and its server ship together. A CAD view a chat kept from 0.11 no longer says it was opened before
CAD restarted: drawn again, it loads 0.12's app, which asks for its launch again (`cad_resume`) and shows the same
model, at rest. Views keep connecting after a restart from then on, for their capability is the user's, kept in cad's
state folder, not each `cad mcp` process's own.

## The skills and the CAD app of 0.11

The plugin (the skills and the CAD app's entry in each agent app) is a release's too, and 0.11's spells what 0.12
answers without doing:

- **Each command of 0.11's skills** (`cad xbf export`, `cad step snapshot`, any `cad <type> <operation>`) exits 2 with
  the one line naming the command that does it now ([The command line](#the-command-line-tier-1)).
  `python -m cad_server.cli.<type> <operation>` answers the same line, after `'python -m cad_server.cli.<type>' is
  gone, and`. Where cad's record says the plugin is up to date for an earlier cad than the one running, the line
  ends ``; cad 0.12.0 is newer than the one the plugin is up to date for: run `cad plugin install` ``.
- **0.11's skills read a model's page from the `view:` line of its run**, which 0.12 no longer prints
  ([Documents, workers and the viewer](#documents-workers-and-the-viewer-tier-1)): `cad viewer FILE` opens it.
- **0.11's CAD app entry runs `cad@0.11.22 mcp`**, pinned to its release, whose tools ask a 0.12 viewer for what
  it no longer does.

The viewer brings the plugin up to date by itself, with `cad plugin install` run once in the background about a
minute after it starts on a newer cad, only where the plugin's automatic updates are on (`cad plugin update auto`
says; the install command turns them on). They are off where cad and the plugin were installed by hand
(`uv tool install cad`, then `cad plugin install`): there the plugin stays 0.11's, its skills and its pinned entry
with it, until you run

```bash
cad plugin install           # the newest plugin in each agent app, its CAD app entry at cad@0.12.0
cad plugin update auto on    # optional: the viewer keeps it up to date from now on
```

An agent session that started before keeps the entry it started with: start a new one.

## How long an earlier spelling lasts

A `cad` command or option the skills used is replaced, not kept: its old spelling answers in one line with the
new one. A library spelling keeps working, with a warning, for at least one minor release: the spellings of 0.10
that warned through 0.11 have had theirs, and those no file of cad's used are removed ([The library](#the-library-tier-2)
lists them). These changes of 0.12 end without that release, because what they answered is no longer in cad to answer it:

- `cad.kicad.route` and `cad.kicad.Routed` ([The router is no longer part of cad](#the-router-is-no-longer-part-of-cad)):
  the router left the product, and cad refers to no code outside itself that could take the call;
- the fields `cad kicad drc` and `cad kicad erc` no longer report ([KiCad's checks and edits](#kicads-checks-and-edits-tiers-1-and-2)):
  cad worked them out from its own reading of the saved files, which it no longer does; KiCad's own report is
  what is left;
- `cad.kicad_pcb.snapshot` and `cad.kicad_sch.snapshot`, `cad.kicad_pcb.inspect` and `cad.kicad_sch.inspect`
  ([What cad drew and read of a board or a schematic](#what-cad-drew-and-read-of-a-board-or-a-schematic)): the
  painters that drew a board and a schematic, and the summaries that said what one holds, left the product, and
  KiCad's own plots and reports and KiPy are what is left;
- `cad.kicad_pcb.read`, `cad.kicad_pcb.inside` and `cad.kicad_sch.read` (the same section): the reader they answered
  with is the viewer's alone now, and leaves cad when the page reads the files itself; a release that kept them working
  would keep it in the library a script imports, and KiPy, inside the file's edit, is what is left;
- every function the library had for a file ([The library](#the-library-tier-2) lists each with its command): the
  work is still cad's, as the command, and the library keeps no second entry to it; a release that kept the names
  warning would keep the mirror of the command this change removes, with its own dispatch and its own refusals, so
  each name says its command in one line from 0.12.0 on;
- `cad.build123d.leaves` (the same table): build123d 0.14 places a tree's leaf itself, on the tree's own B-rep;
- the names [The library](#the-library-tier-2) removes that warned for less than a minor release or not at all: the
  six flattening helpers on `cad.build123d` and `cad.mujoco.compile_model` and `compile_findings`, which warned from
  0.11.16, and `CheckResult.issues`, `CheckFinding.element`, `cad.orcaslicer.presets` and `complete` and
  `cad.engine.places.earlier_cache_dir()`, which never did: nothing of cad's used them, and each is the tool's own
  call, a name cad has kept, or, for `cad.orcaslicer`'s and `earlier_cache_dir`, nothing cad can still do.

Nothing another program calls (an installer, an earlier release's updater, an agent app's launch) is removed
before its replacement ships: `cad setup --engine-update`, `cad plugin update` and `cad plugin --refresh` run as they did.

## The viewer

- **Recents lists a model as its file** (`arm.xbf`, labelled `arm`), with the file's size and time, and a file that
  is gone is on no list.
- **A KiCad board and a schematic are plotted in the page**, from the files of their project, on the viewer's page,
  the CAD app's and a share's alike: the view is drawn again when the `.kicad_pro` or any sheet is saved, and a Quick
  Edit of either carries no snapshot packet. A sheet outside the schematic's folder (`../common/power.kicad_sch`) is
  drawn as before where the viewer opens it (a KiCad sheet the hierarchy names); files opened in the page itself
  hold none past their folder, and draw such a sheet as not there.
- **A board is drawn flat; its 3D view is gone.** Display has no 2D/3D Mode and the key 3 does nothing; a board's
  Preview is the bare board, lit, its faces the 2D pictures. To see the board with its parts' 3D models, export it
  (`cad export BOARD board.glb`, or `board.step`) and open that file.
- **The Params tab has no Save; it hands the values to the agent.** Values tried in a model's Params tab are still
  previewed at once, and nothing writes the model's script: Quick Edit's Params chip puts the values chosen in the
  prompt, and the agent sets them in the code and runs the script. A notice dismissed in a CAD view is kept in the
  person's settings, so it stays dismissed in every view of both apps.
- **A board's pours are drawn as the file saved them.** 0.11 had KiCad refill a copy's zones before it drew a board
  (fetching kicode to do it); nothing refills them now, so a pour KiCad has not filled since the copper last moved is
  drawn as it was saved, or not at all. Fill the zones in KiCad (`B`) and save, or refill and save them with KiCad's
  own command line: `cad run kicad-cli pcb drc --refill-zones --save-board BOARD.kicad_pcb` (which writes its DRC
  report too). `CAD_KICAD_REFILL`, which turned 0.11's refill off, is gone and read by nothing.
- **Export is the page's own, written in the page from the file.** A model's, an `.xbf`'s or a STEP's offers
  STEP, STL, 3MF, GLB and XBF, with no DXF; a GLB's, an STL's or a 3MF's the other two mesh kinds. A board, a
  schematic, a drawing and a robot have no Export in the menu: `cad export` writes theirs (a board's, KiCad's of the
  board as saved: its pours the file's, which no export refills).

## cad's own update

0.11 updated itself only at a person's ask or as its viewer next started, and nothing was done in the background. 0.12
updates itself in the background, once nothing of it is in use:

- **The hourly check.** Any `cad` command (but help, `cad doctor`, `cad mcp`, `cad update` and `cad setup`), and
  the viewer as it starts and every hour it stays up, starts the check for a newer release where the last was an hour
  ago or more: in a process of its own, never waited on, once across processes. Inside an agent app's sandbox nothing
  is started or said. With automatic updates on, a newer release found begins the update; off (`cad update auto off`),
  the check only notes it, for the button and `cad update`.
- **It waits for nothing to be in use, with no deadline.** No page of the viewer in view (a hidden tab, a closed one or
  one whose connection dropped is not), then no `cad` command running: every command holds a lock while it runs (a
  file in the runtime folder, `commands.lock`), and the update takes it for the switch. A command that starts during the
  switch waits for it, then runs on the new release (on Windows it is ended by the switch, as before). Build workers
  are not waited for, and not stopped. `cad run` holds the lock while it makes its environment, and on Windows for
  the program's whole run; on macOS and Linux the program it runs holds nothing.
- **A viewer's start is never an update**, and a `cad server start` that fails begins none. `cad update` and the
  viewer's button update at once, waiting only for the commands running; asked while an automatic update waits, they
  join it. The button keeps offering the update while one waits.
- **The CAD app shows no update button**; it follows an update and says a failed one as before.
- The viewer's `status` answers `visible` (the pages in view), and the update's record has the phase `waiting` and
  the keys `quiet` and `switched`. `--starter`, which 0.11's clients pass a viewer they start, is still taken, and
  read by nothing.

The first update from 0.11 waits on no 0.11 command or page: 0.11 holds no lock and says no `visible`.

## Platforms

0.12 installs only where it has a wheel: Linux x86_64 and aarch64 with glibc 2.28 or later, macOS 11 or later and
Windows x86_64 ([A document's reader](#a-documents-reader-tier-1)). 0.11.22 was one wheel for every system, but the
CAD kernel it fetched to build a model or open a STEP or DXF (`cadquery-ocp-novtk` 8.0, the only kernel it takes)
has wheels for the same five systems and no source distribution, so 0.11 built nothing anywhere else either.
Where 0.11.22 is installed on another system all the same (Linux with musl, as on Alpine; glibc older than 2.28;
Windows on Arm), its update finds 0.12 on PyPI and asks uv for it, and uv has no wheel of it for that system: the
attempt fails and changes nothing, "the release has no build for this computer", with "nothing to do: this computer
cannot take the release, and cad tries each newer one by itself". 0.11.22 tries again by itself an hour later, then
2, 4, 8 and 16 hours later, then once a day, each try one run of uv that restarts nothing; `cad update` and
`cad doctor` say the same, and after three days a `cad` command says it once a day. The plugin, which follows the
newest release, is 0.12's and asks for `cad update`, which cannot bring 0.12. Run cad on one of the five systems (on
Windows, under WSL, whose Linux is one of them).

## The HTTP API (tier 4)

The viewer service's HTTP API is the release's own: the page, the CAD app and the viewer service ship together, and the API changes
with them, unnumbered, under `/api` ([Wire format](../design/wire-format.md)).
Every route under `/api/v1` is gone -- a 404 naming the API's routes -- but one: `GET /api/v1/server` answers
`{"release", "instance", "identityToken"}` and nothing else, so a page of 0.11 open while cad updated sees the new
release and reloads into its page. A program that read the viewer service's routes reads these instead:

| 0.11 | 0.12 |
| --- | --- |
| `GET /api/v1/server` | `GET /api/server`: `instance`, `identityToken`, `release`, `update` (0.11's `cadUpdate`), `notices` (0.11's `cadNotices`), `platform` and `features` (one key for each feature the service has: `computer` with `pick`, `pickAny`, `reveal` and `link`, `openIn`, `projects`, `previews`, `update`, `usage`). No `app`, `user`, `port`, `pid` or `kinds`: what a document exports is its read's `exports`. The engine's facts are said again on the event socket (`engine`) as they change |
| `GET /api/v1/documents` (Recents), `GET /api/v1/projects`, `GET /api/v1/projects/<id>?path=&q=` | `GET /api/home?place=recents`, `starred`, `projects`, `project/<id>[/<path>]` (`&q=` a search): one read of a place, its rows, the projects and its `revision`, which the event socket's `home` event says again as it moves. A row is starred (0.11's `pinned`), and a file that is gone is listed `gone` |
| `PATCH /api/v1/documents` | `POST /api/home` with `{"action", "id"}`: `star`, `unstar` (0.11's `pin`, `unpin`), `opened`, `picture` (0.11's `thumbnail`, with the `version` it was read at) and `count`. `remove` is gone: nothing a page asks forgets a file that is there |
| `POST /api/v1/documents`, `GET /api/v1/documents?path=`, `GET /api/v1/documents/<id>` | `GET /api/documents?path=<absolute path>`, `GET /api/documents/<id>`: a document's one read for every type -- its files, each with its size and version, its build, a model's parameters with whether a preview may set them, its `exports` and what this computer knows of it -- in place of the envelope. A 404 is `{"error", "hint", "path"?}` |
| `/api/v1/documents/<kind>/<id>/source`, `.../project`, `.../source?name=`, a DXF's `drawing` | `GET /api/documents/<id>/file?name=`: each file its read lists, by that name, its version in `x-cad-version`. A KiCad board's files are the board and the `.kicad_pro` beside it, a schematic's every sheet and its root's project file, read and plotted by the page itself |
| `GET /api/v1/documents/<id>/version?after=` | `GET /api/events`, upgraded to a WebSocket: the page says what it watches and its cursor (`{"watch": {"documents": [<id>], "places": [...]}, "cursor"}`) and is answered with the document's `document` events as they change, beside the home's places, the viewer service's facts and the settings, in batches (`{"events", "cursor"}`), on one socket a page. A proxy in front of the viewer must pass the upgrade on |
| `GET /api/v1/documents/<id>/thumbnail` | `GET /api/documents/<id>/thumbnail` |
| `POST /api/v1/documents/xbf/<id>/preview` | `POST /api/documents/<id>/preview`, answered with the preview's read; the preview's file is read by `file?name=` under its own id. 0.11's `POST /api/v1/documents/model/<id>/parameters` is gone with the Params tab's Save: no route writes a model's code |
| `POST /api/v1/documents/<id>/exports`, `GET /api/v1/exports[/<job>[/file]]` | Gone: a document's export is one read, `GET /api/documents/<id>/export?format=&version=`, the bytes `cad export` writes, which the viewer service writes and keeps; the viewer runs no export job, and the event socket watches none |
| `POST /api/v1/projects`, `DELETE /api/v1/projects/<id>` | `POST /api/projects`, `DELETE /api/projects/<id>` |
| `GET\|PUT /api/v1/settings` | `GET\|PUT /api/settings`, which gains `notices`, `{"dismissed": [<notice id>, ...]}`: the notices the person dismissed, added to by `PUT` and never taken from |
| `/api/v1/local/reveal`, `clipboard`, `pick`, `activity`, `link`, `open-in`, `open` | The same under `/api/local`. Open in offers the operating system's own handler only for the kinds listed for it (text, PDF, images, other CAD tools' files, cad's own formats but KiCad's), never for code, a model's script included (`default: false`), and on Linux only where `xdg-open` is installed; `POST /api/local/open` refuses what is not offered, and an app that cannot be started, with 400 (it was 500). `folder` and `files` are gone |
| `POST /api/v1/local/update` | `POST /api/local/update`, answered with the viewer service's facts as the `engine` event says them |
| `GET /api/v1/look/environment` | `GET /api/look/environment` |
| `GET /api/v1/documents/gsl/<id>/field`, `.../field/textures/<name>` (0.11.24) | `GET /api/derived?kind=field&id=<version>&doc=<id>&version=<version>` and `kind=texture&id=<version>/<name>`, the version the document's read says: the same field and texels, as pieces (left for the next read while gsl writes it, none of a version the files left; a model gsl refuses a 422 in gsl's words, with `"code": "gsl_unavailable"` where gsl cannot run). No `etag`: a version names its field, and the field's `key` says two versions are one |
| Kind `model` and every kind's reads: a kernel document's `structure`, `parts/...`, `measure`, `kinematics`, `pose`, `mesh`; a board's and a schematic's `plot`, a board's `models` and `drc` | Gone. A model's document is its `.xbf`, kind `xbf`, whoever made it, exporting what an `.xbf` exports (its own bytes as `original`). The page reads what it draws of an `.xbf` or a STEP from the viewer service (`GET /api/derived`), which has the document's reader make what its store lacks; a board's 3D with its parts' models is `cad export BOARD board.glb`, and KiCad's design rule check `cad kicad drc BOARD` |

## Going back to 0.11

To go back to 0.11.22 after trying 0.12, in this order:

1. **Stop 0.12 while it is still installed**: `cad stop`, which stops its viewer, every worker and every reader.
   Do it first: 0.11's commands that find a 0.12 viewer running stop at `cad here is 0.11.22; the running server is
   0.12.0: install cad 0.12.0`, and say no other way on. Already gone back? `uvx cad@0.12.0 stop` runs 0.12's stop
   without installing it, or restart the computer.
2. **Install 0.11.22, pinned**: `uv tool install --force cad==0.11.22`. A pinned cad does not update itself, so it
   stays there until you run `uv tool install --force cad`.
3. **The plugin cannot go back with it.** `cad plugin install`, of either release, installs the newest plugin, so
   the agent apps keep 0.12's skills and CAD app entry: its skills spell commands 0.11 does not have and ask for
   `cad update`, which a pinned cad answers by saying it is pinned. Leave the agent on the plugin it has only while
   you are back on 0.11 for a short while; take the plugin out of the agent app (its own plugin command) for longer.

What 0.11 comes back to:

- **No Recents, no pins, no projects.** 0.12 removed 0.11's records of them as it carried them into
  `library.json`, which 0.11 does not read ([Your data](#your-data-tier-3)). A file opened again, and each model's
  script run again, is listed again; pins and project folders are set again by hand. `library.json` stays, and is
  0.12's again when you return.
- **No `.xbf` 0.12 wrote or converted opens**: 0.12 writes `xbf/10`, which 0.11 refuses
  (`unsupported document format xbf/10; expected xbf/9`). Run the model's script again under 0.11, which builds it
  and writes the file in `xbf/9`. An `.xbf` with no script, converted in place by 0.12, cannot go back: no release
  writes `xbf/9` from it. Keep a copy of such a file before you upgrade if you may need it in 0.11, or, with 0.12
  still installed, export what it holds to a format 0.11 opens (`cad export part.xbf part.step`), losing what only an
  `.xbf` keeps.
