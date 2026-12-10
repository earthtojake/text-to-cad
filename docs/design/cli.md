# CLI

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

```
cad build FILE.py[::MODEL] [--json] [--with REQ] [--python PY] [--project DIR] [...]
                                             one model of a script built, in the environment cad run
                                             makes for it: the script imported as a module (its
                                             __main__ block does not run) and the model named called,
                                             its report the run's lines (--json: one object); with
                                             several models and none named, each one's address
                                             FILE.py::name a line, nothing built, exit 2
cad build --remote FILE.py[::MODEL] [--name NAME] [--out NAME] [--json]
                                             the same model built on cad.fun, as the signed-in account:
                                             the script's text sent, the build's report said here, then
                                             the document it committed and its link; one module, with no
                                             other file of its folder and the packages cad.fun holds, so
                                             none of the environment's options; it keeps the script's own
                                             document (named as the script or ::MODEL), another where
                                             --out names it; Ctrl-C cancels the build there (Work on the
                                             remote)
cad run [uv run's options] SCRIPT.py | -m MODULE | -c CODE | COMMAND [ARGS...]
                                             (unlisted)
                                             uv run, cad pinned at this release with the integrations
                                             the program's imports use: the models the script
                                             explicitly calls (and python SCRIPT.py in an environment
                                             of the library's, with its kernel); a command an
                                             integration declares (kicad-cli) with that integration,
                                             headless; a script that imports bpy with the blender
                                             integration, on Python 3.13, the one bpy is built for
cad run mujoco-studio --model scene.xml      MuJoCo Studio's web viewer on the model, reloaded as it
                                             changes: the person opens the URL it prints
cad requirement [INTEGRATION ...] [--json]   the exact requirement a Python of a program's own installs
                                             this release's cad by: cad[build123d]==<release>
cad export SRC DST [--as KIND] [--tolerance MM] [--angle DEG] [--zero STATE] [--json]
                                             one destination a command, as cp writes one, what is written
                                             what DST says: a file by its suffix, or of a KiCad file a
                                             folder or a .zip too; --as names the kind where DST cannot,
                                             and must agree with it where DST says it; no name is made up
                                             SRC a model's .xbf (the file, read as it is, never as the
                                             model the engine holds), a .step or a mesh: DST one file,
                                             .step, .glb, .stl, .3mf, .dxf, .xbf (a copy of the document),
                                             or .xml: an MJCF of the document (the robot description), its
                                             meshes in assets/ beside it, a scene.xml beside it where none
                                             is; .urdf: the same as ROS reads it, meshes/ beside it; --zero
                                             takes either at a mechanism state; what each holds said on
                                             stderr (--json: its row's robot); of a mesh, the other two
                                             mesh kinds; --tolerance and --angle (a model's, an xbf's, a
                                             STEP's) mesh a .glb, an .stl or a .3mf to MM and DEG (Mesh)
                                             SRC a KiCad board, by kicad-cli: DST a .step, .glb, .dxf (the
                                             outline), .xml (IPC-2581) or .csv (--as pos or bom); or a
                                             folder (ending in /: made when missing) or a .zip, --as
                                             gerbers, drill, odb (a .zip KiCad's compressed ODB++, a
                                             folder its tree) or pdf (a drawing of each side)
                                             SRC a KiCad schematic, run on the project's root sheet
                                             whichever sheet is named: DST a .pdf (every sheet), .net (the
                                             netlist) or .csv (the BOM), or a folder or a .zip of its SVGs
cad snapshot SRC OUT.png [--display MODE|exploded=A|JSON] [--grid] [--camera C|authored]
                [--preview] [--pose NAME|NAME@SECONDS|JSON] [--annotation FILE|JSON|-] [--measurements FILE]
                [--width W --height H | --size-profile P] [--json]
cad snapshot --job PACKET|JSON|- [SRC] [--out DIR] [the same flags, each over every job]
                                             every picture a Quick Edit packet (or a job file) names, one
                                             that names no path in DIR as <input's stem>-<label>.png
cad snapshot BOARD|SCHEMATIC ...             refused in one line naming KiCad's own plot of it: cad run
                                             kicad-cli pcb export png ... (sch export png for a schematic)
cad snapshot MODEL.gsl OUT.png [--define NAME=NUMBER]... [--depth N] [the flags above]
                                             a GSL model's checked mesh (the one cad export writes) drawn
                                             as a GLB's still, named for the model; a mesh that does not
                                             pass is drawn nowhere, its findings said as cad inspect says
                                             them
cad inspect FILE [REF] [--query Q] [--json]  a model's .xbf, a .step or a .glb: what the document holds,
                                             then its build closure; with REF (**References**): an
                                             element's facts and what made it, or a part's or an
                                             assembly's volume, mass and world bounds (a part's placement
                                             too); of a GLB, its nodes, meshes and animations (an STL or a
                                             3MF is refused as a type with no inspect, naming the types
                                             that have it; a ref into a GLB, saying cad viewer shows
                                             it); Q summary (the default without REF), structure (the
                                             summary with nothing measured), closure, geometry (the
                                             default with REF) or build
cad inspect FILE --interference [--pose NAME|NAME@SECONDS|JSON]... [--sweep JOINT FROM TO [--step STEP]]
                [--fit A B]... [--min-volume MM3] [--json]
                                             which parts share volume: every pair whose boxes meet
                                             answered, by the kernel wherever their meshes do not show
                                             air between them, as built, at each pose given and a pose
                                             each step of a sweep, each pair saying the runs of the sweep
                                             it shares volume over; a named fit listed apart; each pair
                                             not measured said, and never passed
cad inspect FILE --ranges [--step STEP] [--clearance MM] [--joint NAME]... [--verbose] [--json]
                                             each joint's stops, found from its parts' surfaces
cad inspect ROBOT.urdf|ROBOT.srdf [--strict] [--json] [the type's own options]
                                             a robot description's conformance check: its findings, each
                                             a severity, a code and a location
cad inspect BOARD|SCHEMATIC ...              refused in one line naming what reads it: KiCad's own
                                             summary of a board, cad run kicad-cli pcb export stats ...,
                                             and KiPy inside the file's edit
cad inspect MODEL.gsl [--mesh STL] [--define NAME=NUMBER]... [--depth N] [--strict] [--verbose] [--json]
                                             a GSL model meshed by omega's gsl over its @scene box at the
                                             values and depth given, and the mesh checked against the
                                             field: closed, manifold, outward, inside the box, its volume
                                             within the bracket gsl proves; kept by what made it; --mesh
                                             an STL of the model judged instead; in cad[omega]'s
                                             environment (made first) where this one holds no omega-core
cad export MODEL.gsl OUT.glb|.stl|.3mf [--define NAME=NUMBER]... [--depth N] [--strict] [--verbose] [--json]
                                             that checked mesh written once it passes, a node a body; an
                                             STL or a 3MF the engine's conversion of the GLB; another
                                             suffix refused, nothing meshed
cad dfm SRC [--process cnc] [--axes 3|4|5] [--turning] [--tools D,D] [--stock XxYxZ]
cad dfm SRC [--process sheet] [--thickness T] [--k-factor K] [--bend-radius R] [--kerf W]
                [--sheet-size XxY]
cad dfm SRC [--process molding] [--pull AXIS|X,Y,Z] [--wall-limit DEG] [--zero-tol DEG]
                [--cavities N] [--candidates]
cad dfm SRC [--process printing] [--technology fdm|sls|sla|mjf|pbf] [--build-volume XxYxZ]
                [--angle-limit DEG] [--layer-height H] [--nozzle D] [--samples N] [--candidates]
                [--printer FILE]
cad dfm FILE [--process printing] [printing's options as above] [--units U]
cad dfm FILE [--process sheet] [--thickness T] [--k-factor K] [--bend-radius R] [--kerf W]
                [--sheet-size XxY] [--units U]
      ... [--material M] [--strict] [--json]
                                             the manufacturing check: SRC a model's .xbf or a .step,
                                             FILE a mesh or a .dxf;
                                             --process, given none, the parts' declared one (a model,
                                             an xbf; a STEP keeps none) or a DXF's sheet; --units an
                                             STL's, and a DXF's that declares none (not checked
                                             without); exact geometry and a DXF the build123d
                                             integration's (findings at face refs, layers), a mesh the
                                             trimesh integration's (at x, y, z); the general
                                             rules' verdicts (no shop's limits) and
                                             every measurement; --printer a 3MF of a printer's settings
                                             (OrcaSlicer, Bambu Studio); --strict, a warning fails it too;
                                             a KiCad file is refused, naming its
                                             check (cad kicad drc, cad kicad erc)
cad inspect|snapshot|export|dfm LINK ...     a document's link (https://cad.fun/p/<id>) in place of the
                                             file: the command runs on cad.fun, on the document as the
                                             account holds it, with its own options, and answers here as
                                             it answers of a file; OUT.png, a job's pictures and DST are
                                             paths of this computer's, where the files are downloaded;
                                             Ctrl-C cancels it there (Work on the remote)
cad fea SRC [--occurrence PART] [--json]
                                             a stress study's setup, the kernel's: the parts, the pairs
                                             that touch and a part's faces by ref; writes nothing
cad fea SRC --study STUDY --out DIR [--deck] [--verbose] [--json]
                                             the solve, meshed by netgen and solved by CalculiX's ccx
                                             (cad[calculix]): result.json, result.glb, result.vtu and a
                                             picture of each field written into DIR, its findings and
                                             every number; exit 1 when a part yields or misses a check
cad kicad drc BOARD [--json]                 KiCad's DRC, by kicad-cli: errors and unconnected items
                                             fail it, warnings are said
cad kicad erc SCHEMATIC [--json]             KiCad's ERC, by kicad-cli, run on the project's root sheet
                                             whichever sheet is named
cad mujoco check FILE [--strict] [--verbose] [--json]
                                             a MuJoCo model's file (an MJCF: no document type, an
                                             integration's operation), compiled by MuJoCo: what it
                                             refuses or warns of, the model-health checks, what collides
                                             as what and the contact excludes; in cad[mujoco]'s
                                             environment (made first) where this one holds no mujoco
cad orcaslicer thumbnails FILE --image PNG [--size WxH/FORMAT ...] [--json]
                                             a picture written into an OrcaSlicer G-code as the
                                             thumbnails its printer's screen shows, at the sizes and
                                             formats (PNG, JPG, QOI) its own thumbnails setting names
                                             or --size gives, after the header block, in place of any
                                             it held; always in this process
cad viewer [FILE|FOLDER ...] [--port N] [--host HOST] [--json] [--no-open]
                                             the viewer's page, the viewer started where none runs: each
                                             file's, a folder opened as a project, or the home (The viewer
                                             and the snapshot); a document's link is its page on cad.fun,
                                             opened in the browser; --dist and --api-only, the web
                                             client's development seams
cad list [--remote] [PLACE] [-q WORDS] [--json]
                                             what the viewer's home lists of this computer, a place at a
                                             time: recents (the default), starred, projects or a project's
                                             folder by its path; read by the home's own read from the files
                                             it is read from, no viewer asked and none started; a row a line
                                             (its star, name, kind, when it changed, where it is), --json
                                             the read's own JSON, what GET /api/home answers; --remote: the
                                             signed-in account's documents on the remote, read and printed
                                             the same, each row's place its link (The home's commands)
cad delete PATH [--yes] [--json]             a file the home lists deleted from this computer's disk, the
                                             one file where it really is (a model's .xbf alone), with what
                                             cad keeps of it, asked first by that path: nothing without
                                             --yes where no one can be asked; a project by its own folder
                                             un-listed, no file and no folder touched; a path the home
                                             lists nothing of refused (The home's commands)
cad delete LINK [--yes] [--json]             the account's document the link names deleted on the remote,
                                             with its link, asked first: nothing without --yes where no one
                                             can be asked; no file of this computer's touched, and its
                                             record of a push as that document dropped (Listing and
                                             deleting)
cad status [--json]                          what runs: the viewer and each script's worker, read from
                                             the record; starts nothing (The workers and the viewer);
                                             then who is signed in to the remote, asked of it for 2 s at
                                             most (The account)
cad stop [--workers] [--json]                the viewer stopped and every worker and reader asked to retire,
                                             each still there after the grace period ended, the process its
                                             record names by its id and its start, never by its id alone;
                                             --workers: the workers and readers alone, the viewer left
                                             running; exit 1 where one could not be ended, or where the
                                             record's lock cannot be had, which it says (Stopping, A
                                             recorded process)
cad server start [--port N] [--foreground]; cad server --rotate-token [--yes]
                                             the earlier spelling of cad viewer's start, kept; the page
                                             token replaced, asked first
cad mcp                                      the CAD app, over MCP on stdio, for the agent app that
                                             starts it (cad mcp)
cad doctor [--check] [--json]                one read-only report of this cad, its folders, its kernel,
                                             the viewer and its own update
cad cache dir | prune [--json] | clean       the cache folder; what no file and no release needs removed;
                                             all of it but the documents' folders
cad update; cad update auto [status|on|off]  cad updated now to the newest release; whether it updates
                                             itself
cad plugin install; cad plugin update auto [status|on|off]
                                             the plugin installed in every agent app found; whether the
                                             viewer service installs it again once cad is newer
cad telemetry [status|on|off]                the person's answer about usage stats and crash reports
cad --version | -V                           this cad's release
cad login [URL] [--wait] [--json]            sign in to the remote (cad.fun, or URL's origin, kept as the
                                             remote) by a code allowed in a browser; at a terminal or with
                                             --wait it waits, elsewhere it says the page and code and the
                                             next cad login finishes it (The account)
cad logout [--json]                          the sign-in's refresh token revoked and the sign-in removed
                                             from this computer
cad push FILE... [--name NAME] [--share] [--no-source] [--yes] [--json]
                                             each file uploaded by this process to the account's remote,
                                             its document's next version where its name is there (its path
                                             under its project, or --name), else a new document: a model by
                                             its .xbf, with its source (what its build record names, inside
                                             its project, of the bytes it records, less what the project's
                                             ignore rules skip, each listed before upload) unless
                                             --no-source; a STEP, STL, 3MF, GLB or DXF; a script, a robot
                                             description, a KiCad file and a GSL model are refused; only
                                             the bytes the account lacks travel; it prints the document's
                                             link; --share makes it readable by anyone with that link, as
                                             each later push leaves it, the first share on a computer (and
                                             a push to a document shared already) refused without --yes,
                                             the person's yes; needs a sign-in, failing signin_required
                                             naming cad login without one (Sharing)
cad clone LINK [FOLDER] [--json]             the files and source of a document on the remote, the account's
                                             own or one shared by its link (LINK a link, never a bare id),
                                             downloaded by this process into FOLDER (./<its file's name, less
                                             its suffix>; one that holds files is refused), every entry kept
                                             inside it, the file it is of added to the library with its link
                                             (and, of a document the account owns, its name there, which a
                                             push of it commits to again); a model's source only where its
                                             .xbf's build record names it, byte for byte, else refused whole;
                                             runs and builds nothing, and says the cad build that builds it
                                             again and that it is its author's code (Cloning)
```

The rule: `cad <verb> <file>`, the file's type by its suffix as the registry names it (`cad.registry.type_of`):
`export`, `inspect`, `snapshot`, `dfm` and `fea` each run what the file's type does for them
(`cad.registry.VERBS`, `operation_for`; `inspect --interference` and `--ranges` are `MODES`), and a type that
lacks the verb is refused in one line naming the types that have it, before anything runs, exit 2
(`r.urdf is a URDF, which has no dfm: cad dfm takes xbf, step, stl, glb, threemf and dxf files`;
`wrong_type`), as is a file of no type (`x.dae is not a file cad export takes: it takes a file (.xbf, .step, ...) or a link`), and a
file of the type that is not there, by every verb alike (`no such file: part.stl`; `not_found`), as is a file an
option names that is not there (`--urdf robot.urdf: no such file`; `--annotation`, `--measurements`, `--job`; the
snapshot refuses one as `snapshot.NoSuchFile`, a `SnapshotRefused`). A verb that drew or read a KiCad file until
0.12 answers in one line with what does it now (`b.kicad_pcb is a kicad_pcb: cad snapshot no longer draws a board
(removed in 0.12); KiCad's own plot of a board is cad run kicad-cli pcb export png ...`; `wrong_type`,
`cad.registry.removed`), as `cad dfm` of one names KiCad's own check. `cad <verb>
FILE --help` gives that file's type's options, `cad <verb> --help` every form. An integration's own operations on
its tool's files are `cad <integration> <operation> <file>` (`cad kicad drc`, `cad kicad erc`, `cad mujoco check`,
`cad orcaslicer thumbnails`: `cad._cli.integrations`). A model's document is a type of its own, `xbf`, saved as its `.xbf`: a verb reads
the file, and `inspect` says the file's state, lists its parameters read-only and reads `made_by` from the file. An argument is that file where its suffix is `.xbf`, in
any case, which no document id ends in. The commands are the commands' side's (`cad._cli.verbs`, over each type's
runner, `cad._cli.document_types`), each verb's its own module (`python -m cad._cli.export ...`);
`python -m cad._cli.engine_verbs VERB ...` takes the engine's verbs, its own entry.

**The home's commands** (`cad._cli.list_`, `cad._cli.delete`, over `cad._viewer.home`). What the viewer's home shows
is read from files -- the library (`<state>/library.json`), the cache's notes of each file and the ids the builds
said (wire-format.md's **The home**) -- so a command reads it with no viewer: `cad list` calls the home's own read
(`home.read`, the function `GET /api/home?place=<place>` answers with) over the same three (`home.State`), and
prints its answer, unchanged with `--json` (`{"place", "q", "rows", "recent", "projects", "truncated", "revision"}`)
and else the place and a row a line. `cad list --remote` reads the same home of the signed-in account on the remote
(`GET <remote>/api/home`), by this process, and prints it the same, each row's place its link and then its name in
the account (**Sharing**: **Listing and deleting**):

```text
$ cad list
Recents: 2 files
*  plate.stl  stl  2026-03-02 10:41  /home/ada/loose/plate.stl
   arm.stl    stl  2026-03-02 10:38  /home/ada/work/parts/arm.stl
```

A star marks a starred file, a folder's name ends in `/` and its kind is `folder`, a file no page reads has `-` for
its kind, and a file the library keeps that is not there says `gone` for when it changed. `PLACE` is `recents`,
`starred`, `projects` (a project a line), a project's folder by its path (`cad list ~/arm/parts`: `home.place_of`)
or the home's own name for one (`project/<id>[/<path below its root>]`); one of the three names is the place, never
a folder of that name (`./starred` is the folder). A project's top folder then lists what it leads with (`recent
below it`), and a place that held more than it lists says so last. `-q WORDS` (`--search`) is the home's search of
the place. It asks no viewer and starts none, and a viewer that runs answers the same. A word that is no place and no
folder, a folder in no project, a project forgotten and a folder gone are `not_found`, a search of the projects
`invalid_argument` (exit 2).

`cad delete PATH` deletes a file the home lists (`home.named`, `home.remove`; document-lifetime.md's **Deleting**),
by the function the page's Delete runs (`home.delete`). Of a file the library knows, or one a project's folder
holds, that is there: the one file removed from the disk, where it really is (a file reached through a linked
folder is the file that folder holds) and not moved to the trash, and with it what cad keeps of it: the ids its
builds said (`record.ids_forget`), its entry (`Library.forget`: its star, when it was opened, this computer's record
of what it is on a remote and of the link a clone took it from) and the cache's folder of it (`Notes.forget`:
`documents/<id>/`, its picture and count, its kept checks, a board's kept exports, a page's kept downloads
(`exports/`)). No other file is touched: a model built from code is its `.xbf` alone, its script stays, and running
it writes the model again. What the cache keeps by a part's geometry or a file's bytes (`parts/`) is no one file's
and stays for `cad cache prune`. It cannot be undone, so it asks first, by **Consent**: the plan names the real path
that goes (`/home/ada/loose/plate.stl will be removed from this computer's disk. It is not moved to the trash, and
this cannot be undone.`; a path that reached it through a link is said beside it; a model, that its script stays; a
file that was pushed, that its document on the remote stays, with the `cad delete LINK` that deletes that), then the
question, and where no one can be asked nothing happens without `--yes`. A file that is gone already (a starred
one, which the home lists still) is forgotten, and nothing is asked. Of a project's own folder it is the home's
Remove from CAD (`Projects.remove`): the project un-listed, never deleted, nothing in its folder changed and its
files in Recents as before, and nothing asked. One line says what was done, the file by the path that was removed
(`deleted /home/ada/loose/plate.stl: the file is removed from this computer's disk, and off Recents and Starred,
what the cache kept of it dropped`; `un-listed the project work (/home/ada/work): a project's folder is never
deleted, nothing in it changed, and its files stay in Recents`); `--json`: `{"ok": true, "deleted": "file", "path":
<the path removed>, "row": <its row as the home listed it>, "cache": <whether the cache kept a folder of it>,
"remote"?, "origin"?}`, `{"ok": true, "forgot": "file", "row", "cache", ...}` for one that was gone, or `{"ok": true,
"forgot": "project", "project"}`. A file the home lists nowhere (the library has no entry of it and no project's
folder holds it) and a folder that is no project's own are not the command's to delete (`not_found`, exit 2,
nothing changed): such a file is deleted where it is. A file that cannot be removed fails (exit 1), nothing of it
forgotten. What the remote keeps of a pushed file stays: `cad delete LINK` deletes the account's document, the
command's other form (a document's link, `<origin>/p/<id>`: **Sharing**, **Listing and deleting**; it asks first
the same way). Which form a text is, is `locate`'s to say (`cad._cli.locate`, **Work on the remote**); any other
text with `://` in it is no link it takes (`invalid_argument`). The viewer that runs does a path's for the command
(the door's `{"op": "delete", "path"}`, with `"look": true` what it names and nothing changed; as it keeps a push
for `cad push`): a shell whose sandbox may not write cad's folders needs no permission, and that viewer's pages
hear every place again at once; where none answers, or one of a release before the request, the command does it
itself and starts none, and a viewer's pages hear it at their watcher's next look.

A spelling the command had runs nothing (law 14's first tier): `cad xbf export a.xbf a.step`, `cad model ...`,
`cad step solve`, `cad urdf validate`, `cad kicad_pcb drc`, `cad kicad_pcb export`, `cad gsl validate` (0.11.24's,
as its `export` and `snapshot`) and bare `cad server` are
each answered in one line with the spelling the command has now, exit 2 (`usage`): `'cad xbf export' is 'cad export SRC DST' now; 'cad export --help' says its options`; `cad kicad_pcb
snapshot` and `cad kicad_pcb inspect` with what does it now, KiCad's own plot and summary and KiPy
(`cad.registry.INSTEAD`); `cad orcaslicer presets` and `cad orcaslicer complete` with what to do instead,
OrcaSlicer's own command line. One table
holds them (`cad._cli._hint`: `_RENAMED`, `_BARE`, `_OPERATIONS_NOW`, `_KICAD_EXPORT`, the registry's `INSTEAD`,
and `_GONE`).

Every `SRC` and `FILE` is an on-disk CAD file's path, a model's its `.xbf`, which `cad build SCRIPT.py::MODEL` writes,
printing its id and the files it wrote. The id a document is named by (`ids`), which the viewer's pages and the CAD
app pass, is its file, found in the library, where a live worker lists it or where its build recorded it
(`api.LOCATE`), and read as it is, never built: one
that names no file is refused with the command that builds it again, `cad run <the script that defines it>`. A script is never a source: `x.py`
and `x.py::fn` are refused as any other file that is no document is.

Every build runs in its script's worker, or in its own process where none can run (**A script's worker**).
`snapshot`, `inspect` (`--interference` and `--ranges` too), `dfm` and `export` of an `.xbf` or a STEP ask the
file's reader, one process per document file that the command starts where none runs (**The workers and the
viewer**), else read it in the command's own process or one of the installation's base; `fea`, `push` and every
other read are the command's own (libcad), running what needs the kernel in a process of the installation's base,
and need nothing running. An `.xbf` an earlier release wrote in
`xbf/9` is read by libcad as it is, and by the kernel as its upgrade to `xbf/10`, which the kernel's first read
writes over the file, saying so in one line on stderr, and leaves in memory alone only where the file cannot be
written (**Document compatibility**). `cad viewer`, `cad mcp`
and the kept `cad server start` start the viewer where none runs, detached: `cad mcp` never waits on it and says
nothing where it cannot start. `cad build` and `cad run` start none: they are headless. `cad status`, `cad stop`, `cad list` and `cad delete` never start one, nor does an MCP host closing its
session.
`daemon=False` on the Python functions (`Model.build`, `snapshot`) is a seam for tests
and debugging only: it runs in this process, cold, in no worker.

**Help** -- `-h` or `--help` at any depth, or `cad help <command ...>` (`cad help export`) -- prints
the help on stdout and exits 0, and does nothing else: it moves no earlier release's state, writes nothing
and says no telemetry notice. Nor does a command whose answer is JSON say the notice: it waits for a run a
person reads, and nothing is sent by default until it is said.

**Consent.** A command that destroys -- `cad server --rotate-token`, `cad delete PATH` of a file, `cad delete LINK` -- says its plan first, what it removes, and then asks: at a terminal, `... (y/N)` on stderr, anything but `y` or `yes` changing
nothing (`declined`, exit 1); where no one can be asked (no terminal, or CI), it changes nothing
without `-y`/`--yes`, failing `confirmation_required` (exit 2) with the exact command with `--yes`
(`cad._cli.consent`). `--yes` answers that question and no other. `cad setup` asks nothing:
installing is what was asked. The first share on a computer (`cad push --share`, or a push to a
document that is shared already) asks for its own yes, once a computer, by the same `--yes` (**Sharing**).

**The account** (`cad._account`, imported by `cad login`, `cad logout`, `cad status`, `cad push`, `cad clone`,
`cad list --remote`, `cad delete LINK`, `cad build --remote` and a verb given a link alone). The remote is one origin, which serves the sign-in (`/oauth`), the
account (`/v1/account`) and the documents (`/api`), and is named in three places, the first that says one:
`CAD_REMOTE_URL` where it is an http(s) URL (one command's, or a shell's: a staging remote, a test's), else the
`remote` setting `cad login URL` keeps for every later command (`cad/_state/remote.py`), else `https://cad.fun`, the
one constant a release is built with (`cad._state.services.REMOTE`; `services.remote_url()` reads all three). A
sign-in is kept by its origin, so naming another remote signs no one out of the first. `cad login` signs in by the device flow (RFC 8628, client
`cad-cli`, scopes `cad:read cad:build`). Starting it, the command also tells the remote this computer's name
(`device_name`: `socket.gethostname()`, 64 characters at most, left out where the system gives none) and itself
(`client`: `cad <version>`), which the remote's page shows the person beside the code, so they can tell a sign-in
that is theirs, and keeps only while the code waits. It says the page and the code; where a person can wait (a terminal, not
`--json`, not CI; or `--wait`) it opens the page in a browser where there is a display and no SSH, and asks for the
tokens every interval the remote names, 5 s more after each `slow_down`, a 429 waited out by its `Retry-After`;
where no one can, it keeps the flow in `account.json` and answers `{"pending": true, "signin": {"url", "code",
"expires"}}` at once, and the next `cad login` finishes it. Denied is `declined`, an expired code `failed` naming
`cad login`. The tokens go to the system's keychain (`keyring`: macOS Keychain, Windows Credential Manager, the
Secret Service), else, where it has no working backend, into `account.json` in the state folder (mode 0600), and the
command says which; `account.json` holds who is signed in either way, so knowing it never opens the keychain. An
access token that expires within a minute, or that the remote refuses once, is refreshed under the state folder's
lock and the rotated pair written back; a refused refresh removes the sign-in. `CAD_TOKEN`, a personal token, is the
configured remote's credential alone: it wins over anything kept for that remote, is never written or refreshed, and
is never sent to another origin (a link `cad clone` is given to another host is cloned as anyone's). A sign-in is its
origin's alone. No credential goes over plain http but to this computer itself (`localhost`, `127.0.0.0/8`,
`[::1]`), and `cad login` refuses such a remote; a redirect to another origin is followed without it. A command that needs the account and has none fails
`signin_required` (exit 2, `"userActionRequired": true`, `"next": ["cad login"]`) and never signs in itself: only
`cad login` starts the device flow; a refused `CAD_TOKEN` names the
account page that makes a new one. `cad status` adds one line, `account   ada@example.com (GitHub) at
https://cad.fun`, or `not signed in to <remote> (cad login)`, with `· not confirmed by the remote (<why>)` after it
where the remote did not answer for the sign-in within 2 s; `--json` adds `"account": {"remote", "signedIn", "id"?,
"email"?, "via"?, "store": "keychain"|"file"|"env"|null, "confirmed": true|false}`. The remote keeps no plan, limit
or usage of an account, and none is said. A
second line says sharing's setting (`sharing   on; the first share asks the person's yes (--yes)`, `... agreed to on
this computer`, or `off on this computer`), and `--json` adds `"sharing": {"on", "agreed"}`.

**Work on the remote** (`cad._cli.remote`, over `cad._share.tasks`). A path is on this computer; a document's link
(`https://cad.fun/p/<id>`, or the configured remote's) is on the remote. One function says which an argument is,
for every command (`cad._cli.locate.locate`: `Here`, a file of this computer's, a link to a page of this computer's
viewer being the file it shows, or `There`, a document on the remote with the `#selector` after its link), so no
command reads a link for itself: one that works on a file alone (`cad fea`, `cad push`) refuses a `There` in one
line that names the clone. So `cad inspect`, `cad snapshot`, `cad
export` and `cad dfm` given a link run there, on the document as the account holds it now, and nothing of this
computer's is read in its place; `cad build --remote` sends one script's text and builds it there. Each is a task of
the signed-in account ([hosted.md](hosted.md), **Tasks**): `POST /api/tasks?wait=0`, which answers its id at once,
then `GET /api/tasks/<id>?wait=20` until it has ended: the remote holds each read for the task's end, a read it
answers sooner (an account that holds all the waits it may) is asked again a second later, and one refused for
asking too often (429) after the `Retry-After` it names. The command says once on stderr that it runs there, with the
task's id (`cad build: building parts/arm.py on cad.fun (task <id>); Ctrl-C cancels it`), and an interrupt cancels it
(`DELETE /api/tasks/<id>`) and says what became of it (`canceled`, exit 130): stopped before it began, asked to stop
(what it started is killed, and a build commits nothing), or ended already.

- **A verb on a link** takes the command's own options, read by its own parser and sent as the arguments of their
  names (the tools' one catalogue, `cad._mcp.catalog`), the document by its id. `--job`, `--annotation`,
  `--measurements` and a `--display` file are files of this computer's, read here and sent as their JSON; a job's
  outputs keep their paths here, and a job whose inputs are one document's link needs no SRC. An option only this
  computer's run takes is refused by name, with the `cad clone LINK` that writes the files here (`--printer`, a robot
  description's `--packages` and `--urdf`, `--strict` of `inspect`; `invalid_argument`). What the command writes is
  written here, where the same command on a file writes it: `OUT.png` or the folder it names, a job's pictures at
  their paths or in `--out`, an export's `DST`, its format the one `DST`'s suffix or `--as` says (step, glb, stl,
  3mf, dxf, xbf). Each is downloaded from the task's short link, at another origin, with no credential of the
  account's, and a file that arrives as other bytes is not written. `DST` and `OUT.png` are paths of this
  computer's, never a place of the account's: `cad push` puts a file there. The answer is the command's own, as the
  remote ran it with `--json`: printed as that JSON with each file's path the one it has here, or said in the
  command's own words; its exit status is the command's there (a check's 1 and 3, a refused command line's 2).
- **A build** sends `{"kind": "build", "name", "code", "model"?, "out"?}`: the text of `FILE.py`, under its name in
  the account (`--name`, else its path under its project, as `cad push` names a file). It prints what `cad build`
  prints (what the script printed itself on stdout, what its run said on stderr, the run line and what is under
  it), then `Built on cad.fun as <location> (a new document | its next version).`, what the build wrote that is no
  document (`left out`), and `Link: <link>`; `--json` is the report with `task`, `remote`, `document` (`id`, `kind`,
  `name`, `location`, `version`, `new`, `link`), `left_out` and `warm` beside it, the one object on stdout: what the
  script printed is on stderr then, where a build here prints it before its object. The remote builds in its own
  environment: `--with`, `--python`, `--project` and the rest are refused with `--remote` (`usage`), a script that
  imports another file of its own folder is refused before anything is sent, naming each (`invalid_argument`,
  `missing`), and a package the remote does not hold is its refusal, said with what it holds (`missing`,
  `packages`); each names the build on this computer and `cad push`. A build that fails is said as a build here
  says it: several models and none named (each address a line, exit 2), a name that is none of them, and a script
  or a model that raises (what it printed, Python's words, and for a model its frames and the `failed <model>` line;
  `--json`: the build's own failure document with `task` and `remote`; exit 1), the script named as the account
  names it.
- **The document a build keeps** is the script's own: named as the script, or as `::MODEL`, beside it (`parts/arm.py`
  keeps `parts/arm.xbf`, and `parts/arm.py::left` `parts/left.xbf`). The remote keeps no other on the word of the
  script's code, which may be anyone's: a model that names its own file (`out="plate.xbf"`), or is named otherwise
  than its script with no `::MODEL`, is refused (`failed`, exit 1) in one line that names the document it made and
  the command that keeps it, `--out NAME`, the document's name in the account (`--json`: `out`, `next`). The
  command never reads that name off the script's text, which would be the code naming it again. `--out` and
  `--name` are refused without `--remote`.
- **Refused before any task**: no sign-in, or a credential without the scope (`signin_required`, `cad login`); a
  link that names no document the account may read (`not_found`); the account's limit of tasks at once (429: said
  with `running` and `retry_after`, and not waited out, since it lasts until one of the account's tasks ends), or of
  requests a minute (429 with no `running`: said the same, with when to run it again); the account's seconds of
  builds or of reads in the hour spent (429 with `seconds`: said with when the hour ends, and that this computer
  has no such limit; never waited out); the same module being built (409, with its `task`); a remote with no CAD
  functions (501: `runs no CAD work`). Under `--json` the failure carries what the remote said beside it (`remote`,
  `status`, `task`, `detail`).
- **What takes no link**: `cad fea`, `cad push` and a snapshot's or an export's destination work on files of this
  computer's, and refuse a document's link in one line naming `cad clone LINK` (`wrong_type`). `cad viewer LINK` is
  the link itself: printed, and opened in the browser, with no viewer started here (`--json`: `{"ok", "url",
  "documents": [{"url", "id", "remote"}]}`). A link to a page of this computer's own viewer (`http://127.0.0.1:
  <port>/p/<id>`, the link `cad viewer` prints) is still the file that page shows, for every verb.

**The failure contract**, every command's alike (`cad._cli.errors`). A failure's class
sets the exit status, the same with `--json` and without: 2 for the command line and its input -- a
command or an option it does not take, an argument missing or out of range, a file of another type, an
input that is not there, a destructive command where no one can be asked and no `--yes` -- which fails
the same way until the call changes; 1 for a failure of the work (a build, a render, an export, a tool,
the viewer service out of reach, a mistake of ours, a destructive command the person said no to); 130 for an interrupt
(Ctrl-C). A command's `--json` prints
its answer as one JSON object on stdout, and every failure as one JSON document there too, so a caller
reading stdout always finds an answer, with nothing else on stdout and no traceback (`--verbose`, where
a command takes it, puts one on stderr):

```
{"ok": false, "error": "p.glb is a GLB, which has no fea: cad fea takes xbf and step files", "reason": "wrong_type"}
```

`reason` is one of a fixed set, added to and never renamed (`cli_errors.REASONS`): `usage` (a command,
option or argument the command line got wrong), `invalid_argument` (a value refused by name before
anything ran: out of range, a pose the document lacks), `wrong_type`, `not_found` (a file that is not
there, an id that names no document), `confirmation_required` (with
`"userActionRequired": true` and `"next"`, the command with `--yes`), `signin_required` (a command that needs the
remote's account and has no sign-in: `"userActionRequired": true`, `"next": ["cad login"]`), exit 2; `declined` (a no to a question, or kept: sharing turned off), `not_running`,
`other_release`, `engine_unavailable`, `failed`, `internal_error`, exit 1; `canceled`, exit 130. A manufacturing check (`cad dfm`, `cad inspect --interference`) also exits 3 where it
judged nothing: its answer's `status` `not_checked` and its `reason` the check's own (`document_unreadable`,
`engine_stopped`, `engine_failed`, the codes [laws.md](laws.md) lists), and each of its `--json` answers, a
refusal's too, carries its `status`. An output path no file can be written at -- a
file where a folder must be, a folder that takes no new folder, a new or changed file in a read-only folder
(`atomic_replace.unwritable`, `FolderRefused`) -- is `invalid_argument`, said in one line naming it, before anything
is written: an export's, a snapshot's, and a model's declared files, which fail its run in that line. A file the
system refuses only as it is written (a full disk; `atomic_replace.WriteFailed`) is `failed`, in one line naming
the destination and the system's reason, never the file it was staged in. Without `--json` a
failure is its words on stderr. A
command line no parser can read is the parser's own usage error (`cli_parser`: every command's options are
read by the one parser, which takes no abbreviation of an option -- `--js` is no `--json` -- and suggests
at most one option, choice or command it is closest to, never running it). A refusal keeps its type
across the door: the worker answers its kind beside its words (`worker.refusal`) and the caller raises
it as that type (`api._failed`), so a pose a document lacks is refused the same, exit 2, whether a worker
or the caller's own process refused it.

`python SCRIPT.py` executes normal Python. Decoration only registers a model;
imports and definitions build nothing. A call such as `arm()` asks its script's worker to
build that model and the children its body calls, prints its report -- the files it
wrote -- when the call is the program's (made in `__main__`, wherever the model is defined:
`python caller.py` calling `parts.cube()` reports cube), and returns the document's handle
(`api.Document`), whose `.shape` is transferred only when it is read. The run line (`built …`,
or `took …` for a model taken from its key) is followed by the model's delta against its build
before, said from the facts the worker's tree held (`delta`): `parts 21 (+2) ·
bounds 461.4 × 152 × 709.3 mm (was 504.9 × 152 × 709.3) · joints 1 · sequences 1`, with `warnings
N` where there are or were some, what a changed value was beside it, then `changed 2` when that
many parts have a geometry the build before had none of (by the geometry keys the build already
has, so an edit that keeps the bounds -- a hole, a thickness, a fillet -- is still seen) or
`materials changed` when only colours or materials did, nothing to compare on a first
build and no line for a failed one, and the report carries it as data (`delta`). Its bounds are
`inspect`'s, each part's box placed where it stands, to within each part's mesh tolerance: every
part starts from the kernel's quick box, and only the parts that could hold the model's extremes
are measured, their outermost faces exactly (a cold walk of tom lists 5 of its 221 parts and
measures no face exactly; juno's, 41 of 246 and 12 faces; measuring every part took 5.5 s and
8.2 s), and a tree whose signature is its last build's is not walked again, so a warm no-op pays
nothing measurable for it. A failed build
raises; a successful call resumes the script. A failed run's line names the model
(`failed parts.py::bad`), its `.xbf` left as its last good build wrote it, and, the
error left uncaught, that the program stopped there: `the run stopped at bad`, and, where its code
calls a model after that line, `: a model it calls after this one is not built` (`model._calls_after`,
read from the program's source). Nothing builds those models for it: Python decides which calls run
(law 11), so each keeps the document of its last run until the program runs again. While its worker lives, a
verb that reads the failed model's `.xbf` says so once on stderr (`the last run of bad failed; exporting its
previous good build; fix parts.py and run it again`) and goes on, and `cad inspect` says its state `failed`. A body that fails in a kernel call with an OCCT exception (often bare: `Standard_Failure`,
`Standard_DomainError`, by OCCT build) has that call named on its failure line, as the memo saw it --
`failed plate.py::plate at Solid.make_box(0, 60, 5): the kernel refused it` -- and in its report
(`failedAt`; `memo.refused_call`). `cad build SCRIPT.py::MODEL` makes one such call, the program's own, with
the script imported as a module (**Running a model**), so a call under `if __name__ == "__main__":` is not made;
put executable model calls there, so `cad build` and the models that import a script's definitions make none.
`Model.build(verify=, profile=, daemon=)`, the debug seam, explicitly requests a build and returns its report.
No watcher selects, suppresses or introduces calls in a Python script.

A script is plain Python, loaded afresh by each build as Python imports it
(`build.load_script`), its folder on the module search path -- last, after everything
installed, where `python SCRIPT` puts it first, so a project's `cad.py` never stands in for the
library (`cad run` runs a program so too, `cad._internal.program`) -- so a module beside it
imports by its own name. A script whose module would bear the library's name or its earlier one
(`cad.py`, `cadgen.py`, or a package folder of either name) is refused. A script inside a package -- its folder,
and each above it up to the topmost, holding an `__init__.py` -- is that package's module by
its dotted name (`proj.parts.model`), imported as `python -m proj.parts.model` imports it:
its packages first, from their root, which the search path holds after it. So its relative imports
(`from .lib import WIDTH`, `from ..common import dims`) and the package by its name
(`import proj.common.dims`) resolve, in a build, in the warm worker build after build, and
under `python -m`; and `python proj/parts/model.py` takes its package the moment the script
imports the library (`model.as_package_module`), so a relative import written above that
import fails as Python's own does. A script in a folder with no `__init__.py` is the module
its stem names, unless that name is another module's -- the standard library's or an installed
package's (`json.py`, `platform.py`, `build123d.py`), which the script would stand for in the worker
for every import after it: then it is `__cad_script__.<stem>` (`build.SCRIPTS`), and `import json`
is the library's module there, as it is in the program `cad run` runs. An edit to any module the
script imports is read on the next build, which
re-runs the bodies that reach it (**Body retention**). The script and every first-party module
it imports are compiled from their bytes on disk, never from a `__pycache__` `.pyc`, and a
build writes no bytecode of them: CPython takes a `.pyc` as current by the source's whole-second
mtime and its size, so a same-length edit inside the second another tool compiled the file would
otherwise run that tool's code. The libraries a worker loads are another matter: the workers
and the viewer cache their bytecode under `pycache/<installation>` in the cache folder (`places.bytecode`, `PYTHONPYCACHEPREFIX`; one given is honoured, a caller's
`PYTHONDONTWRITEBYTECODE` is not, as a worker serves every later run), never beside a
library or a model. A uv installation compiles nothing on install, so without it every worker's
start compiled build123d and the pure-Python libraries it loads: measured on a fresh
environment of the wheel, a fresh worker's first build of a one-body model took 5.2-6.2 s with
none cached and 2.4-2.9 s cached. Nothing removes one by age: `cad cache clean` removes them all. With no cache folder that is this user's alone, nothing is written.
The first load of the kernel in a fresh installation on macOS also waits on the system's first look at each
native library, 43 s measured; `cad run` starts the script's worker as the program starts, so the worker pays it
while the program does (`workers.prestart`). A build that waits on such a load -- the first of a worker whose kernel
is not loaded -- says so once, on stderr, when it has waited `worker.KERNEL_PATIENCE` (5 s): `loading
the CAD kernel for the first time in this environment, up to a minute`. A warm worker says nothing. An
environment without the build123d integration (**Running a model**) loads none.
A warm build does not make the document again: libcad, which saves it
(`document.saved_bytes`), holds the XCAF document it last saved of the model and
patches it (packages/libcad, `cad_xbf_parts`). A prototype whose label
holds what a cold build would make of it keeps that label untouched; one that
changed is cleared at its place in the order and made again at the tag a
cold build gives it, with the assemblies that place it, and the references a cold
build orders by label (a colour's, a material's, a part's placements) are put back
in that order. The mechanism is written again only when it, or a label it names,
changed. So the file a patch writes is the cold build's,
byte for byte, and the document the worker serves is the one it wrote.
Nor does the day: the creation date the BinXCAF driver writes in the file's
header is always `01/01/2000` (`document.WRITTEN_DATE`, put over the driver's in
place), so two cold builds of the same code are the same bytes on any day.
If a body raises, the error is reported with the model's frames and the
previous files stay. The report also keeps the error's whole traceback as facts (`raised`,
`build._raised`: its type and every frame, the library's included), by which telemetry counts a build's crash
(`cad._telemetry.recorder.told_signature`): an error Python raised in cad's code at a line that is no `raise`, past the memo's and
the history's wrappers of build123d's calls. The model's own code, a library it called, the kernel refusing a call
and the library refusing what it was given are the model's to correct. The program's own call prints those frames once on stderr, then `failed
<script>::<model>`, and nothing else; the call still raises (`EngineError`), so a caller may catch
it, and left uncaught it ends the program with status 1 without its traceback again
(`model._told`). A call no worker served and that could not build in its own process -- a folder refused, say --
raises its `ConnectionError` or `EngineError` the
same way: left uncaught, its one line on stderr (`cad: <why>`, as a `cad` verb says it) and
status 1, no traceback; caught, nothing said. Builds run in the scripts' warm workers, at most one per core alive
(**The workers and the viewer**). `CAD_RUNTIME_DIR` moves its door and lock; the client and the viewer resolve it alike (`places.engine_dir`: a `..`, a symlink or a trailing slash names the same folder). A relative one, as a relative `CAD_STATE_DIR` or `CAD_CACHE_DIR`, names the folder under the working folder of the process that first reads it, which hands it on absolute to every process it starts -- a worker standing in its entry's folder, the viewer in the engine folder --, so all of them name the one folder (`places.absolute`). On POSIX the folder must be the user's own and closed to writing by anyone else (`places.folder_refusal`): whoever owns or can write the folder could take the door's place, so a client refuses to connect or start there and a worker or the viewer refuses to lock there, saying why.
A model's store is its `.xbf`, which has no size to set.
`CAD_VIEWER_DEFAULT_PORT` stands in for 3245 as the default port (`service.default_port`): the
tests' seam, so a suite holds or frees a default of its own and never touches the machine's 3245.
`CAD_ENGINE_MEMO=0` turns memo hits off. A document's parts are meshed by its reader, on threads, by libcad
(**The readers**).

The viewer holds no document. A page reads its file's bytes itself, and again when they change: a build in the
script's worker rewrites the model's `.xbf`, and the page that shows it reads the new one, as it reads any file
another program wrote. A command's own read of an `.xbf` or a STEP is its file's reader's (**The readers**):
one process per file, which holds it between versions and reads a STEP's bytes again only when they change.
