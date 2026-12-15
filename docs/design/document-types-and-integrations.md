# Document types and integrations

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

The words are those of [the laws](laws.md) (**Definitions**, laws 22 to 27); this is how they work.

**The registry.** `cad.registry` is one table, the standard library alone: `DOCUMENT_TYPES` (each a
`DocumentTypeEntry`: `id`, `title`, `extensions`, `mime`, `view`, `content`, `operations` -- each an
`Operation` with the integration it needs -- `decorator`, `reader`, `wire`, `noun` (a file of it in a line's
words) and `implementation`, the name of what does what cad does of its files, below) and `INTEGRATIONS` (each
an `Integration`: `name`, `extra`, `process`, the `commands` its extra installs, for an external program
its `Probe` -- the program, the minimum version, the install hint and the variable that names it outright
-- and its `operations`, its tool's own checks of its files and what it writes into one, with the `files` those
on one file take (`FILE_OPERATIONS`): `kicad`'s `drc` on `.kicad_pcb` and `erc` on `.kicad_sch`, `mujoco`'s
`check` on `.xml` and `.mjcf` and `orcaslicer`'s `thumbnails` on `.gcode`, which are no document type's).
`by_extension` and
`type_of` map a file to its type. Every layer reads it: the viewer's file kinds, the content types its
file route sends, the extensions a page opens, the formats each kind
exports, the CAD app's list of formats, the analytics kinds, and the format tables of the @cad/core
runtime bundled at build time, which are generated from it (`python -m cad.registry --js`) and checked
against it. `wire` is the one other spelling, the frozen
protocols': `3mf` for `threemf` in a document's `kind` and in the analytics schemas. Beside the types is the one
table of which backend keeps which (`KEPT`: `local`, a computer's own viewer service, keeps every type; `hosted`,
the service an account's documents are pushed to, keeps `xbf`, `step`, `stl`, `threemf`, `glb` and `dxf`), read by
`keeps(backend, type)` and carried in the generated data: what a remote takes, what `cad push` refuses and the
formats the hosted tools name are each read from it, and no type's entry or method says it.

**What is supported** is answered by one function, `supported(surface, backend, document_type, operation)`
(`cad._service.support`): yes, or the sentence that refuses it. Four things decide it, each said once in the code:
the type implements the operation (its implementation, below), the backend has the feature the operation needs
there (its feature members, which `GET /api/server` names), the backend keeps the type (`KEPT`), and the surface
(the CLI, the MCP tools, the CAD app, the viewer) offers the operation on that backend (the function's own
catalogue, `OPERATIONS`). The verbs a link is run by on the remote, the refusal of one that is not and of a push of
a file the remote keeps none of, and the tools each MCP server lists are read from it; a page offers what the
service's features and a document's read say, which are the same members and methods. The
[support matrix](support-matrix.generated.md) is the function written out, generated and held current by a test.

**A type's implementation.** The registry says what a type is, as data; what cad does of a file of it is the
methods of one interface, `cad._documents.Type` (`base.py`), grouped by what they are of: the document's source
code, the document (its files, what a remote would take of it, its parameters), its render artifacts (the pieces
a backend makes of it for a page, its picture, its count of parts, its exports), its operations and this
computer's apps. A family of types that behave alike is one class (`Kernel`: `step`, and `Model`, `xbf`; `MeshFile`:
`threemf`, and `Stl`, `stl`, and `Glb`, `glb`; `Drawing`: `dxf`; `Robot`: `Urdf`, `urdf`, and `Srdf`, `srdf`;
`Kicad`: `Board`, `kicad_pcb`, and
`Schematic`, `kicad_sch`; `Gsl`: `gsl`), a type that does what its family does not a class of its own over the
family's, never a test of its id in a method,
which a type's entry names (`implementation`, `module:Class`, a string: the registry imports nothing) and
`cad._documents.of(kind)` finds, one object a type, by its id or the kind the API names it by. A method takes the
document's own file (`Source`) and what asks its reader (`Ask`), so a computer's viewer and the hosted service's
function call the same method, each with its own. It is the commands' side's (law 3): `cad.<type>._type` finds it
by name on first use, and the type's package imports none of it. So far the services ask a type for the files a
page reads of a document (`files`: `GET /api/documents/<id>`'s `files`, which `document_files.listing` asks), the
kinds of piece a backend makes of it for a page (`artifacts`: a kernel document's `structure`, `mesh` and
`elements`, a DXF's `drawing`, a GSL model's `field` and `texture`, none of a type whose page reads its files
alone; each says the integration its making needs, none for our own code, as an operation does in the registry
(a GSL model's field needs `omega`), which a refusal that is no fault of the document's names; the kinds
`GET /api/derived` takes are every type's, a read of a document of a type with none is answered what no document holds, and the hosted
service starts a making of the types with a piece it leaves), and for the rest of a piece's life: what a job asks
the file's reader to make them (`make`, which `cad._viewer.making`'s `Maker` runs, one a version and so many at
once; an artifact that is `asked`, a part's element table, is made when a page first asks for one, the names
asked meanwhile together, `make_asked`, and on a backend that makes a version's pieces ahead as a making of its
own named by its kind), which piece a read of says a page shows the document and which its parts are counted
from (an artifact's `shows` and `counted`: a kernel document's structure, a DXF's drawing), what decides the bytes
made of a type beside the file's own (`made_by`: the numbers its reader's bytes follow, which the hosted service
keeps what it made by), which names are pieces of a version (`later`, which a read asks of a piece the store lacks before it begins
or joins the job), where each is kept in the reader's store (`kept`, which `derived.Store` asks the type the kind
of piece is of) and what a backend that packs them lists (`pieces`, the hosted service's CAD function's pack); who
draws its picture for the home and the picture (`pictured`, `picture`: a still of a file the engine reads, the
page's own of a KiCad file, none of a GSL model), its count of parts from its structure (`count`), and what a page
downloads it as (`exports`, `own`, `export`: `GET /api/documents/<id>/export`); a computer's viewer and the hosted
service's CAD function call the same ones. Sharing asks a type for the files a share of a document holds
(`closure`, of every type that has the code, whether or not a backend keeps it; `assets` and `asset`, what is one
of them) and for its source (`sourced`, `source`: a model's alone), and the tools' catalogue and a verb run on a
remote ask which of a verb's options only a run on this computer takes (`local_options`: a path of this
computer's, a check only a run here makes; `cad._documents.local_options` adds each option that only types the
backend keeps none of take). The verbs ask a type for the function that does each of its operations
(`operation`, which the library's one lookup, `cad._internal.verbs.operation`, finds there by name), for what runs
it from a command line and for its parser (`runner`, `parser`: `cad._cli.document_types` makes each kind, and a
type says which is its own), for the forms of a verb that are the type's alone (`usage`) and for what to say of a
verb it has none of where another command does its like (`lacks`: a KiCad file's `cad dfm`). Open in
(`cad._viewer.open_in.apps_for`) asks a type for the apps that open its file (`apps`), and keeps a table of its own
only for a file that is no document. Every other method
is declared with its default, and the code that does its work until it is called is named where it is declared.

**A type's object.** Each `cad/<type>/__init__.py` ends by binding its module to `DocumentType`
(`cad._internal.document_type.bind`), the module class of every type (`XbfType` for `cad.xbf`, whose
`__call__` is the engine's `model` itself): `__call__` is the decorator (`cad._engine.model`'s, for a type
with one), and `read` the type's reader. What a type does for the command's verbs (`cad export`, `cad snapshot`,
`cad inspect`, `cad dfm`, `cad fea`) is its operations, each a private function the command finds by one lookup
(`cad._internal.verbs.operation(type, name)`) and hands a file of that type alone (`cad._cli.document_types`
refuses any other by name): for `export`, `snapshot` and `inspect` the engine's functions (`api`), so `xbf` is a
model saved, one type in every layer, and `.xbf` names it (`by_extension(".xbf")`). `cad.xbf.read` is the reader
of that file (`cad._engine.model.read_xbf`). `model`, the earlier id of that document, is an alias of `xbf`
in the registry (`ALIASES`: `DOCUMENT_TYPES["model"]` is `xbf`'s, listed nowhere), and `cad.model` a module
alias of `cad.xbf` (below); a mesh's `export` takes no `tolerance` or `angle`.
`dfm` is the manufacturing check's (below), `validate` the type's own function (`cad.<type>._check`), and KiCad's
`drc` and `erc` the kicad integration's (`cad.kicad._check`, `cad.kicad._schematic`). The library gives none of
them a public name (the laws' **Operation**): a type's operation under its own name
(`cad.<type>.<operation>`) raises `ImportError` in one line naming the command (`DocumentType.__getattr__`), and
a decorator given a shape warns, naming `cad.save` or `cad.export`. Each attribute is resolved on first use and kept, so `cad.step.read
is cad._engine.model.read_step` and `import cad` loads no kernel. The earlier spellings resolve through
`cad._compat.aliases`: names through `lookup` (a module's `__getattr__`), modules through a
meta-path finder that hands out the new module under the old name (and runs it, for `python -m`), each
warning once per process from the lookup, at the caller's line (the first frame outside the
library's and the import system's files, `aliases._SKIPPED`, given to `warnings.warn_explicit`). Importing `cadgen`, or any module under it, warns the same way, from
`cadgen`'s own import.

**Producers.** A producer is `(type, matcher, writer, integration)` with what it accepts and provides
(`cad.registry.Producer`), registered by its integration (`cad/build123d/_producers.py`) and gathered
by `cad.registry.producers_for`. A model's result is checked against them before anything is made of
it (`model.check_result`): for the document and each file the model declares, exactly one producer
must take the value (`registry.producer_for`), else the build fails, naming what the type is made of
and the integration that would take the value. Today the build123d integration's producers take a
build123d `Shape` for every type with a decorator, and the engine's writers -- the XCAF document
(libcad's, of `document.py`'s description) and its translations (`export.translate`) -- make the files, as before. Every decorated function is the engine's model.

**Edits.** A KiCad board or schematic is no producer's: it is changed in place by its type's edit
(`cad.registry.Edit`), `with kicad_pcb.edit(path) as board:` and `with kicad_sch.edit(path) as
schematic:`, run in the caller's process, never in a worker or the viewer (`cad.kicad._session.edit`): a
private headless `kicad-cli api-server` on the file (kicode's, in private KiCad homes), KiPy connected to
it and the open document handed to the block -- a schematic's project symbol libraries loaded first; a file
not there yet made by KiCad (`CreateDocument`); a shell whose sandbox refuses the server's socket refused in one
line before it starts (`_refused`), and a slow start said once while it waits -- and saved at the block's end when the block changed it
or KiCad made it, never when it raises. One server serves a project: an edit of the project's other file
inside the block joins it (`OpenDocument`), each document saved at its own block's end. Nothing is
declared, and nothing is written from the edited file but what commands after the block write
(`cad export BOARD DST [--as KIND]`; `cad kicad drc` and `cad kicad erc` check it).

**The commands.** The verbs (`cad export`, `cad inspect`, `cad snapshot`, `cad dfm`, `cad fea`:
`cad._cli.verbs`) read a file's type from its suffix and hand its command line to what that type does for
them (`cad.registry.operation_for`); `cad._cli.document_types` makes those runs, and which is a type's is the
type's to say (`cad._documents.Type.runner`, `parser`):
`OPERATIONS` maps `(type, operation)` to its run as the type gives it -- the engine's verbs
(`_cli/engine_verbs.py`'s parsers and
runners) for `export`, `snapshot` and `inspect`, each with its source said as the type's and a mesh's export
without `--tolerance` or `--angle`; the type's own function for `dfm`, `interference`, `solve`, `ranges` and
`validate` (generated from the function's signature, `cad._cli.from_function`, or an adapter's
parser where a flag repeats). An operation's parser is built once, by its type (`parser`): the runner parses its
command line with that one, its own checks added, and a help, the reference and the tools' catalogue read it. What
a manufacturing check measures of a type's file is its operation's to say in the registry (`measured`: `brep`,
`mesh` or `cut`), which `cad._internal.manufacturing` reads for the processes a type is checked for. A parameter whose type is a `Literal` of strings is an enumeration, its values the flag's
choices (`dfm`'s `process`, `rules`, `units` and `technology`), so a value outside them is the
parser's usage error, naming the flag; a value the function itself refuses by name raises the library's
`ArgumentRefused` (`cad._internal.refused`), which the command says as the command line's
(`invalid_argument`, exit 2), never as a failure of the work. A `Path` option is a file the operation
reads (an SRDF's `--urdf`): one that is not there is refused before it runs (`not_found`), as
its own file is. A file whose type lacks the verb is refused in one line naming the types that have it; `resolve`
and `build_parser_for` give a command line's parser. `xbf`'s runs take its file, the `.xbf` a model is saved as;
`cad <type> <operation>`, `cad model ...` and the other spellings the command had run nothing and answer with the
verb that does it now (**CLI**). An
integration's operations on its tool's own files are made the same way, by `cad._cli.integrations`
(`INTEGRATION_COMMANDS`, `cad._cli.<integration>`): each generated from its function's signature,
its file refused by name where it is a document type's (which names that type's own check), any other
file's, or not there, and run in this process where it holds the integration, else in that integration's
environment. A name is a type's, an integration's or a verb's, never two.

**The manufacturing check.** A 3D type's `dfm` (`xbf`, `step`, `stl`, `glb`, `threemf`) and a DXF's (a
sheet's cut file) are the registry's `dfm` operation of family `manufacturing`, one function the library
makes for each type (`cad._internal.manufacturing.dfm_for`, found by `verbs.operation`), its signature the
type's: its processes the `--process` choices (a mesh's `printing`, its default -- `cnc`, `sheet` and
`molding` offered and refused with the reason and the fix, judged on exact geometry -- a DXF's `sheet`, its
default), and their options alone; the operation names
the integration that measures the type: `build123d` for `xbf`, `step` and `dxf`, `trimesh` for the meshes.
Its options belong to a process -- `cnc`, `sheet`, `molding`, `printing`, each a module of
`cad._internal.dfm` with its options, its rules, findings and summary -- or to all (`material`,
`units`), and are resolved there, the standard library alone: an option of another process, a process the
type cannot be measured for (CNC or sheet of a mesh), a pull beside `--candidates`, a unit for a type that
declares its own and a value of another kind are refused before anything is
read, as a STEP given no process is (it keeps none). An xbf or a model given none is checked for the one
its parts declare, its process's options refused once the document is read.

**A B-rep's check is measured from its file: by its reader's kernel process, else by its caller.** The caller
(the command) resolves the options and asks `api.check`: a STEP's or an xbf's file is measured by the kernel process of the
document's reader (`api._kernel_check`, `readers.kernel`, `kernel_child`: warm, holding the file's version it last
read, held by the reader to the check's limits the caller sends, `api.kernel_limits`); where no reader can be had,
in a process the caller starts and holds to those limits itself (`manufacturing._watched`, `checks.measure`).
Either runs in the caller's Python where it holds the kernel, else the kernel's environment's (`api.KERNEL`: for
the `cad` command, the installation's base, made on first need). The process reads
the file, takes its bytes' digest before and after, and measures in memory (`cad.build123d._dfm_check.held`) --
nothing exported or written -- each part on a copy that shares nothing with the document read; a file rewritten
while it was read is read again, three times at most (`superseded` past them). A handle whose document is no file
(a shape a program holds) is exported to an xbf in a temporary folder first. The answer says the release that
measured it and `measured_in: "caller"` (`api.IN_CALLER`, wherever it was measured); every finding's location is a ref `inspect` resolves,
and the result equals the one the same document gets read from its file in any process.

**The interference check** (`cad inspect FILE --interference`: an xbf's, a STEP's) is asked and answered the same way and is no manufacturing process's: the caller resolves its
options (`cad._internal.interference.options`: the poses, the mechanism states, the configuration sequences and
their samples, the named fits, its limits) and asks `api.check` with `process: "interference"`, which the
measuring process hands to its own measurer (`registry.interference_check`, `cad.build123d._interference`, whose
docstring is the mechanism), with a check's limits and its kept result by the file's bytes and the options.
What it measures: each pose is every part's placement (as built,
or the mechanism's forward kinematics at a pose or at a sample of a sequence); the pairs whose boxes meet there
-- each part's tight box, turned with the part -- are answered once
for each way two parts stand to one another, so the copies of a part and the parts no pose moves cost one
answer. An answer is read from what was kept, else ruled out by the two parts' meshes, else measured. **Kept**:
each answer is written to the cache (`<cache>/interference`) under the two parts' geometry keys and the
placement of one in the other's frame, as it is made, with each geometry's tight box; so a model built again is
measured only where a part that changed is one of the two, a check stopped by its time goes on from what it had
measured, and a check that left a pair unmeasured is not kept whole (`partial`), so it is asked again. **Ruled
out**: the kernel takes seconds over a pair and minutes over a maker's drive beside a lofted cover, and most pairs
whose boxes meet have air between them, so the two parts are meshed (0.05 mm at most) and asked of the kernel's
own proximity test (`BRepExtrema_ShapeProximity`: a tree of each mesh's triangles); with no triangle of one
within the two meshes' deflections of the other's, and no shell of either inside a solid of the other, they share
nothing. **Measured**: every other pair, by `overlap_volume` on the parts' own solids, the pairs of the fewest
faces first. The pairs are measured in a few processes the check's process starts for the check (one a
core, four at most, each a kernel of its own, each ended by a small guard process the moment the check's process is
gone), because a
Boolean cannot be stopped from inside: a pair past its time (five minutes) has its process killed and is
answered **unmeasured** (`over_time`), as is one whose process exited (`process_lost`), one the kernel refused
(`error`) and every pair not reached
within the check's own time (twenty minutes, kept under `CAD_CHECK_SECONDS`, so a long check answers with
what it measured and goes on from there when asked again); neither limit is an option of the check. The result is a
`CheckResult`: `failed` with an `overlapping_parts` finding a pair, as a stress study names the same fact; `not_checked` (`unmeasured`) where none was found
but a pair went unmeasured; `ok` only with none of either.

**A check that does not complete** is `not_checked` by one word for why (`reason`), for its caller to tell from a
part that fails its rules: `over_time`, `over_memory` -- past a check's own limits, `CAD_CHECK_SECONDS`
measuring (half an hour by default) or `CAD_CHECK_RSS_MB` resident in its process, `0` for no limit, which
the caller reads every second from outside the process (`/proc`, `ps`, the system's count on Windows; where the
system says no memory, the time limit alone), so a kernel call that never returns is stopped all the same;
`process_lost` -- its process exited before it answered (one the system killed: usually for memory, and said so);
`error` -- the measuring itself raised: its type and words, in one line. The process ends with its caller: it
holds the read end of a pipe the caller keeps open and leaves when that closes. A check whose file was rewritten
under every read of it raises an `api.EngineError` whose `reason` is `superseded`.

**The kept results** ([checks.py](../../packages/cad/src/cad/_engine/checks.py), `checks.Disk`): each clean result -- never a
document that did not read, a refused check or a family not measured -- is written to the cache folder under its
document id (`<cache>/documents/<id>/checks/`, so deleting a document removes its results with it) by the file's
bytes' digest and the check (type, process, resolved options, candidates, the options given with no process, the
release, and the library code's digest, `contract.measuring`'s `code`: so a result of other code at the same
release is never served), with what measured it -- that code and its libraries' versions -- beside it, served to a
caller that process measures for (`contract.measures_for`). The same check of the same bytes, in any process, is
answered from it with no process started (`reused`); other bytes, even of the same size and time, are measured
again. Each is written whole, a document keeps one version's, the store holds 1024 results and 256 MB at most,
least recently used (by its time on disk, set again by a read) first, and an entry that does not read is removed,
never served, and a document's `checks/` folder left empty goes with its last. The half-written files a stopped
process left are swept as the folder is first listed; one gone since (its folder wiped) leaves the list as it is
asked for; and a cache folder that cannot be written keeps nothing there, each result trying its own write.

A part an edit left untouched is
measured again with its document: a check is the document's whole. A mesh is read as before (an STL as it is; a 3MF or a GLB written as one STL by
the library's parsers), by its caller, in a process of its own the caller holds to a check's limits
(`cad._internal.manufacturing._watched`, `worker.check_limits`), as a B-rep's is. The process measures (`cad.build123d._dfm_<process>`, `cad.trimesh._<process>`),
the type side judges the report against the process's rules (`cad._internal.dfm.rules.evaluate`: general
practice, each rule cited, no shop's limits), and the result is
a `CheckResult` whose `measurements` is the report with every rule's outcome (`measurements["rules"]`). A
mesh's or a DXF's command runs it in its own process when its environment holds the type's integration
(`cad._envs.integration_env.carries`: a checkout's, one installed with the extras); else in that
integration's environment at the installation's release -- `cad[build123d]` is the base the kernel's
processes already run in, `cad[trimesh]` one the first command that needs it makes once, as `cad run` makes a program's
(`extras.ensure`) -- whose Python runs the library's runner of one operation (`cad._internal.operation`: the
call on stdin, the result on stdout), the result printed as it would be here. A refusal there -- an option
the declared process does not take, an id that names no document -- comes back with its reason
(`invalid_argument`, `not_found`: `integration_env.Refused`), the command line's mistake, exit 2, as it is
here. The families, the JSON and
every rule are the library's `docs/design/dfm.md`.

**The stress study.** A B-rep type's `solve` (`xbf`, `step`: the registry's `solve` operation of the
`calculix` integration, which `cad fea` runs) is one function the library makes for each (`cad._internal.fea.operation.solve_for`, found by
`verbs.operation`): with no study, the study's setup, which writes nothing; with a study and `--out`, the solve.
The options of the other use (`--out` or `--deck` with no study, `--occurrence` beside one, an `--out` that is a
file) are refused there, the standard library alone, before anything is read. The study reads a file's B-rep with
the kernel in its own process (`cad._internal.fea.document`; a model's, from its `.xbf`), meshes it with netgen in a process of netgen's own (`cad.netgen._mesher`) and solves it with
CalculiX (`cad.calculix`: the `calculix` integration's probe, `CAD_CCX`, else the cad-ccx package's `ccx`, run headless
in a private folder by `cad._internal.programs`; `--deck` keeps the input of the solve written). Its answer is a
`cad.results.FeaResult`, a check's: findings, `measurements` and the files `written` into the folder `--out` names
(`cad._internal.fea.run`): `result.json` (that answer), `result.glb` (the deformed surface coloured by a ramp
texture), `result.vtu` (the volume's fields) and `stress.png` and `displacement.png`, the stills of the GLB drawn
by this engine's snapshot in the study's own process (none, and a `solver_note`, where it cannot draw). The command runs the study in its own process when its environment holds the
kernel, netgen and ccx (`integration_env.carries("calculix")`, the kernel and netgen being calculix's
`alongside`: a checkout's with the extras, one installed with them); else in the environment of
`cad[build123d,calculix,netgen]` at the installation's release, made once by the command, by the library's runner
of one operation, and the result is printed as it would be here (`FeaResult.from_data`).

**The KiCad board's DRC, the schematic's ERC and their exports.** `cad kicad drc BOARD` and `cad export BOARD DST
[--as KIND]` are the `kicad` integration's
(`cad.kicad._check`, `_export`), run the same way: in the command's own process where it runs KiCad itself (`cad.kicad._program.carried`: `CAD_KICAD_CLI`
names a `kicad-cli`, or kicode is installed there), else in the environment of `cad[kicad]` at the
installation's release, made once by the command (about 100 MB to download from PyPI, mostly kicode, and 340 MB on disk, the first time). kicad-cli
is found by the library's helper (`cad._internal.programs`: the override, then `kicode.executable()`; never
`PATH` or KiCad's installation folders) and run headless in a private folder, with `kicode.environment(root)`
for kicode's. An export writes what DST says (`cad.kicad._destination`), checked before KiCad runs, so a refusal
writes nothing: a one-file output (a `.step`, a `.glb`, a `.dxf`, an `.xml`, a `.csv` with `--as pos` or `bom`) at
the file named, KiCad's files of the others (`--as gerbers`, `drill`, `odb`, `pdf`) into the folder named or zipped
into the `.zip` (an ODB++ KiCad's own zip, into a folder its tree), KiCad writing into a folder of its own first.
Its result is a `cad.results.ExportResult` (the files written, the warnings). A board's GLB holds its copper, mask
and silkscreen too, each KiCad's own mesh named by its layer (`<board>_copper`, `_pad`, `_via`, `_silkscreen`,
`_soldermask`, `_PCB`); its STEP holds the board and its parts alone. A schematic's `cad kicad erc` and `cad export
SCHEMATIC DST` (a `.pdf`, a `.net`, a `.csv`; its SVGs into a folder or a `.zip`) are the same integration's
(`cad.kicad._schematic`), run the same way. KiCad's own checks are the integration's operations on its tool's
files (`cad.registry`'s `INTEGRATION_OPERATIONS`, each taking the suffixes its `Operation.files` names), and `cad
dfm` of a board or a schematic is refused, naming its check.

**A MuJoCo model's check.** An MJCF is MuJoCo's own file and no document type: the engine writes one
(`export/mjcf.py`) and reads none, the viewer lists none, and no still is drawn of one -- MuJoCo Studio shows
it (`cad run mujoco-studio --model FILE`). What cad does with one is the `mujoco` integration's operation,
`cad mujoco check FILE` (`cad.mujoco._check`, `_cli/integrations.py`: the registry gives an integration
operations only on its tool's own files, with the suffixes they take). It is MuJoCo's compiler on the file
(`cad.mujoco._compile`: `MjModel.from_xml_path`, its warnings caught through `mju_user_warning`), what it
refuses an error and what it warns a warning, in its words; the model-health checks on the compiled model
(`_health`); and two facts as infos, each row of them in the result's `measurements` (`_report`): what the
model collides as (the geoms with a `contype` or `conaffinity` not 0, by kind and by body, and the moving
bodies that collide as nothing) and each contact exclude with how far apart its two bodies' collision geoms
stand at `qpos0` (`mj_geomDistance`). It runs in the command's own process where that holds mujoco, else
in the environment of `cad[mujoco]` at the installation's release, made once by the command (`mujoco-core`
and `mujoco-studio`, about 20 MB: the compiler and the bindings, and Studio's web viewer, no GL). A
MuJoCo function's `save` says the same of the file it wrote.

**A G-code's thumbnails.** OrcaSlicer's app draws the pictures a printer's screen shows in its file list from
its 3D view; its command line has none, so a G-code it writes names them (`; thumbnails = 96x96/PNG,
300x300/PNG`, from the printer profile) and holds none. `cad orcaslicer thumbnails PLATE.gcode --image
PICTURE.png [--size WxH/FORMAT]`, the `orcaslicer` integration's one operation, writes the picture, a snapshot of
the sliced model, at each size the setting names (or each `--size`), scaled to fit and centred on a transparent
canvas, in the format named: PNG and JPG through Pillow, QOI, which Prusa's firmware reads, through our own
encoder, as Pillow reads QOI and does not write it (`cad.orcaslicer._thumbnails`). The blocks are laid out as
OrcaSlicer's app lays them out, each between `; THUMBNAIL_BLOCK_START` and `; THUMBNAIL_BLOCK_END` after the
header block, in place of any the file held, and the file is replaced whole. A format OrcaSlicer writes for one
firmware in a layout of its own (`BTT_TFT`, `ColPic`) is refused by name. The integration has no extra: its code
is the standard library and Pillow, a dependency of cad itself, so the command runs it in its own process,
asking nothing of a viewer or the kernel, and OrcaSlicer itself is never run. Its `presets` and `complete`,
which completed OrcaSlicer's presets for its command line, are gone with nothing in their place (from OrcaSlicer
2.5 the built-in presets are binary caches): `cad orcaslicer presets` answers in one line that a project saved
from the app slices on OrcaSlicer's own command line as it is (`cad._cli._GONE`).

**A GSL model.** A `.gsl` is a document type (`gsl`, its view `field`) though it is text an agent writes, and its
operations are the `omega` integration's: omega-core's `gsl` (`cad.omega`: its `Probe`, `gsl` 0.2.0 or the one
`CAD_GSL` names; `cad run gsl ...` runs it as it is, `cad.omega._command`). `cad inspect`, `cad export` and `cad
snapshot` of one run its `validate`, `export` and `snapshot` (`cad.gsl._check`, found by `verbs.operation`): the
model meshed by gsl's `eval` over its `@scene` box at the values and depth given (`--define NAME=NUMBER`, `--depth
N`), the mesh judged against the field (`cad.omega._check`: closed, manifold, outward, inside the box, its volume
within the bracket omega's evaluator proves) and kept by the model's bytes, the files it imports, the values, the
depth and the `gsl` (`cad.omega._mesh`, under `<cache>/omega/`), so the export and the still of a model that passed
mesh nothing again. An export writes the GLB gsl made (a node a body, named for its return) or the engine's
conversion of it to an STL or a 3MF (`cad._engine.api.export`); a still is the engine's snapshot of that GLB, named
for the model; `inspect --mesh STL` judges a mesh given instead. The command runs them in its own process where that
holds omega-core (`integration_env.carries("omega")`), else in the environment of `cad[omega]` at the installation's
release, made once by the command (the omega-core wheel, about 44 MB, macOS and Linux alone), whose runner meshes
and judges; an STL or a 3MF is converted, and a still drawn, back in the command's process
(`cad._cli.document_types`). `cad.gsl` gives none of them a public name: 0.11.24's `cad.gsl.validate`, `export` and
`snapshot` raise `ImportError` in one line naming the command, and neither `import cad` nor `import cad.gsl` imports
omega-core. The viewer draws a model from its field (its document's `field` piece, **Wire format**), the shader
library gsl writes of it in a process of its own (`cad._documents.field`, `Gsl.make`); the hosted service keeps none (**Hosted**,
Not built yet).

**A part's convex hulls.** `cad.mujoco.decompose(spec, part, max_hulls=16, threshold=None)` replaces a part's
collision in a MuJoCo function's spec with the convex hulls CoACD cuts its mesh into, the `coacd` integration's
(`cad.coacd._decomposer`), while its visual stays the part whole. It hands the mesh, with its options, to `hulls.py`,
which reads each mesh's hulls from the engine's cache (`places.cache_dir()/hulls/<digest>.npz`, the digest of the
recipe -- CoACD's release line, the weld, seed 0 --, the options and the mesh's bytes; never the model's folder),
and decomposes the misses in one child interpreter of the calling environment, or of the coacd integration's
environment (`python -m cad.coacd._decomposer`: CoACD's native library carries a TBB of its own beside OCCT's,
logs from native code to file descriptor 1 and can die on a mesh it cannot repair, so the process that holds the
kernel never loads it), keeping what it made. One decomposition is one mesh with one set of options. Each hull is a
mesh asset `<mesh>_hull<i>` (a file in the engine's cache) and a collision geom `<part>_hull<i>`. A decomposition
the cache does not hold needs coacd: where the calling environment does not hold it (a script `cad run` runs, whose
imports name `cad[mujoco]`, or a Python of its own), the installation's maker makes `cad[coacd]`'s environment on
first need, in a process of its own (`python -m cad._envs.integration_env coacd`, `integration_env.made`)
and the child runs there, so no script names it in its header. It is refused by name, naming the part and the
extra, only where CoACD has no wheel, the library is installed without the `cad` command, or the making fails; a hit needs no coacd at all. `cad[coacd]` is one wheel, about
3 MB, for macOS arm64, Linux x86-64 and aarch64 and Windows x86-64.

**A GLB in Blender's scene.** `cad.blender.load` is the `blender` integration's one helper, for a script that
renders with bpy (Blender as a Python module, its extra `cad[blender]`), run by `cad run` in the environment
**Running a model** describes; no command of cad's runs it. It reads the GLB with the library's own
reader, hands Blender's glTF importer a copy whose JSON tags every node with its index (in the node's
`extras`, which the importer keeps on the object it makes, as a custom property) and names every animation by
its index, the binary chunk a file beside it in a temporary folder, and so knows each node's object and each
clip's action whatever Blender names them: a node with no name, two of one name, a name Blender cuts short.
The tags are taken off, each action is given its clip's name, every NLA track the import made is removed,
and each node a clip moves is put back where the file places it (the importer leaves it at its first clip's
start). `Model.play` assigns one clip's action to the objects it moves, the scene's frames 0 to its duration.
