# The design

## Words

Each word means one thing, in these pages, the code's names and the documents:

| Word | The one thing it means |
|---|---|
| library | The Python package `cad` that a model script imports |
| engine | The library's private code that builds a model and reads and writes documents (`cad/_engine`). Code, never a process |
| worker | The process that builds one script's models, in that script's environment |
| reader | The process that reads one document's file for the viewer and the commands |
| viewer service | The one long-running process (`cad viewer` starts it, `cad status` shows it, `cad stop` stops it) |
| viewer | The browser page (`apps/web`) and the service behind it (`cad/_viewer`) |
| CAD app | The page agent apps render through MCP (`apps/mcp`), and its code (`cad/_mcp`) |
| libcad | The C++ core on OCCT, a native library |
| kernel | The geometry kernel, OCCT today |
| integration | Our code for one third-party tool, in the script's environment |
| runtime folder | Where doors, locks and the records of workers, readers and the viewer service live (`CAD_RUNTIME_DIR`) |
| plugin | The skills and manifests an agent app installs |
| bridge | The code that carries computers on 0.10.0 to 0.11.11 forward (`cad/_compat/bridge`) |

## Documents

A **document** is what a person reviews. Its kind is either a file format the viewer reads (STEP, XBF, STL, GLB,
3MF, DXF, URDF, SRDF) or something derived from code: a model, built by the engine. A document exists so that a
person can review the subjective output of an agent, a design, and answer it through the viewer's tools:
annotate, select, quick edit. These pages are how cad makes, holds and serves documents.

The laws are [laws.md](laws.md)'s (**The design laws**), and these pages restate none of them: they
describe the mechanism the laws constrain and cite them by its numbers.

Each page is one mechanism: read the one you are changing, not the set. A name in bold in parentheses,
such as (**Kinematics**) or (**Starting and updating**), is a page below or a named paragraph of one, and
the last column says which page holds each.

| Page | What it covers | Named in it |
| --- | --- | --- |
| [The laws](laws.md) | The package's laws and the words they use: what each side of the distribution may depend on, and the design laws these pages cite by number | The design laws |
| [The viewer service and the `cad` command](viewer-service.md) | The viewer service, the CAD app's MCP core, the environment the CAD kernel runs in, cad's own update and the command that runs them, and where each keeps its files |  |
| [cad mcp](mcp.md) | What an agent app starts for cad's CAD app, and what that process does |  |
| [Models](models.md) | What a model is and what its script declares: the file decorators and `@xbf`, the handle a call returns, `@memo`, materials, joints and mechanism states, posed copies |  |
| [Architecture](architecture.md) | One viewer per computer and what it owns; document ids; the HTTP listener and its token; how a release starts, joins or replaces the viewer service; the version feed and cad's own update | A link outlives its viewer service; Starting and updating |
| [Running a model](running-a-model.md) | Where a model runs: the base environment, `cad run` as `uv run` with cad pinned, `cad build` of one model in it, the environment of each set of integrations, a script's worker, the worker contract | The base; What an environment holds; One per distinct set, never changed once made; Its releases; An integration built for one Python; What cannot be done is said in one line; A script's worker; A model's own processes; With no worker |
| [Layout](layout.md) | The modules of the engine, one line each, and the few of `_state` and `_cli` beside them |  |
| [CLI](cli.md) | Every command and its arguments; the home's commands (`cad list`, `cad delete`); help; consent for a command that destroys; work on the remote (`cad build --remote`, a verb given a document's link); the failure contract and its reasons | The home's commands; Help; Consent; The account; Work on the remote; The failure contract |
| [Document types and integrations](document-types-and-integrations.md) | How the registry, a type's object, producers and edits work; each check and export an integration runs (manufacturing, interference, stress, KiCad, MuJoCo, OrcaSlicer, GSL, convex hulls, Blender) | The registry; A type's object; Producers; Edits; The commands; The manufacturing check; A B-rep's check is measured from its file: by its reader's kernel process, else by its caller; The interference check; A check that does not complete; The kept results; The stress study; The KiCad board's DRC, the schematic's ERC and their exports; A MuJoCo model's check; A G-code's thumbnails; A GSL model; A part's convex hulls; A GLB in Blender's scene; Running a model |
| [Support matrix](support-matrix.generated.md) | Generated: which backend keeps which document type, which surface offers which operation on which backend, and the sentence that refuses each no |  |
| [The manufacturing checks](dfm.md) | `cad dfm`: whether a part can be made by a process, and what to change where it cannot |  |
| [Profiling](profiling.md) | Function timings of a build as it ran: `build(profile=True)` |  |
| [The workers and the viewer](workers.md) | The record of live workers, the caps on their count and memory, idle exit, the viewer's place and what it reads of the workers, telemetry, what `cad status` says | The record; Going; No greeting; The viewer; The readers; The hand-off; The reader's kernel process; Stopping; A recorded process |
| [The door](door.md) | How a client reaches the viewer or a worker: named pipes on POSIX, the runtime folder, starting the viewer service, holds; how a worker is reached and the record of which live | An entry's door; Starting the viewer service; A hold |
| [Document lifetime](document-lifetime.md) | What cad keeps of a document and for how long: the two kinds, handed-over shapes, the library and a file's note, how an id finds its file, a model's `.xbf` as its store, forgetting, memory and pressure | Two kinds; Shapes handed over; The library; A file's note; An id's path; Coming from an earlier release; The store; A document without its file; The last run; Forgetting; Drain; Memory |
| [Progress](progress.md) | The one progress event every job reports, the stages of each kind of job, and the page's events | A build's stages; An export's, a snapshot's and a measurement's stages; The page's events |
| [The viewer and the snapshot](viewer-and-snapshot.md) | How a page reads a document, the look, `cad snapshot` and its jobs, KiCad's own plots, and how every still is drawn in software in the command (`render/stills.py`, `render/core.py`) | The look; A job; KiCad's own plots; How a still is drawn |
| [Exports](exports.md) | The viewer's Export action and the translation formats: STEP, GLB (motions and keys), STL, 3MF, DXF; what a file decorator writes and when | Viewer exports; Translation formats; Motions in a GLB; GLB keys; A file decorator's path is optional; Every model that runs writes its files; Functions |
| [Kinematics](kinematics.md) | How joints become the document's AP242 mechanism: pairing, what AP242 cannot hold, couplings, the viewer's Position | What AP242 cannot hold is refused or left out, never patched; Couplings; A pinion that holds no part; The viewer's Position |
| [Configuration sequences](configuration-sequences.md) | A motion: states over time, as the model declares it and the document keeps it |  |
| [Animations](animations.md) | A GLB's own animation, and how sequences and animations are baked into one | The bake |
| [Materials](materials.md) | Materials and looks; what a model declares for a robot description (mass, the zero pose, couplings and loops, physics and units, appearance) | What a model declares for a robot description; Mass; The zero, the scene and what an export says; Couplings and loops in a robot description; Physics and units; Appearance |
| [Imports](imports.md) | Reading STEP, XBF and STL into a model; why an xbf is the fast input; the STEP's parsing process | The fast input is an xbf; A STEP is parsed in a process of its own; A STEP is the file it is |
| [Placements](placements.md) | One prototype placed many times: how a part used ten times stays one part |  |
| [Mesh](mesh.md) | The one tessellation tolerance, an export's own, edge classes, and what an inspection costs | What an inspection costs |
| [Wire format](wire-format.md) | The HTTP API under `/api`: a document's one read, its files' bytes and the event socket; the home's one read of a place, its one row and its changes, and who the viewer service is; the CAD app's sync; this computer's routes; the hand-over to an earlier release's page; and the buffers a snapshot draws | The HTTP API; The document routes and the event socket; A GSL model's field; The home; The CAD app's sync; This computer's routes; The hand-over |
| [Sharing](sharing.md) | `cad push`: one file, by its canonical path, a model by its `.xbf`; its files (a model's `.xbf`, and what its build closure says; a file's file and the assets its viewing reads, by one closed list per kind) and a model's source (what its build record names, less its project's ignore rules), only the bytes the account's remote lacks uploaded, by the command's own process, committed as the next version of the account's document of its name, and with `--share` readable by anyone with the document's link to open and download, the hosted viewer reading the files themselves; the agreement, the off setting, what the library keeps of a push and a clone; `cad clone`, a link's files and source written into a folder, nothing run or built, its file the library's; `cad list --remote` and `cad delete LINK`, the account's documents listed and one deleted; a link as what is on the remote, never a file of this computer's; and the protocol as the client speaks it | What goes, where, for how long; A share's files; A model's source; Where each step runs; Cloning; Listing and deleting; A link is on the remote; What is kept; What it prints; The protocol, as the command speaks it |
| [The hosted service](hosted.md) | `cad.fun` (`apps/hosted`), on AWS: the principle, its five interfaces, what it imports of cad, its bytes and tables, a commit and the change feed; its API function and routes, who is asking, signing in, the account and its secrets; the event socket; the account's documents, uploads, commits and sharing; the MCP server; deletion and the sweep; the front pages and the static site; the viewer's page; its package, stack and deploy; its tests; the account and publishing from a computer; and what is not built yet | How it is built; Not built yet |
| [Element names](element-names.md) | How every face, edge and vertex is named from the feature history that made it, and how the engine sees the kernel's makers | Seeing the kernel's makers |
| [References](references.md) | A ref to a part, an assembly or an element, and how it resolves against the latest build | A model never reads a file its own build writes |
| [Body retention](body-retention.md) | What a body's key is made of, and when a model's or a `@memo` function's body is replayed instead of run |  |
| [Queries](queries.md) | Questions a model asks of what it made, memoized as operations are |  |
| [Memo functions](memo-functions.md) | `@memo`: what marking a function does, and when to mark one | When to mark a function |
| [Known and accepted](known-and-accepted.md) | The two byte-level drifts that are accepted, and on what condition; the one accepted limit of a model's key, a load's call no name reaches |  |
| [Build closure](build-closure.md) | What an xbf records of the code and inputs that built it, the document's key, and compatibility as the toolchain or the format moves | When the toolchain or the format moves; Document compatibility |
| [Model ids](model-ids.md) | `@xbf`, a model's id and the file the commands take it by |  |
| [Parameters](parameters.md) | A model's parameters: declared in its script, recorded in its document, served with whether a preview may set each, changed in the code alone, and a page's preview at other values | Declaring; Recording; Which a model has; The document; Held while the worker lives; What the page reads; Changing a value; Previewing |
