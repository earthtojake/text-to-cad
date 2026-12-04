# The workers and the viewer

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

Kernel work runs in two places: a model script's own worker, which builds its models and keeps their memo warm
between runs (**A script's worker**), and the command that asked, which exports a file or measures it in its own
process. A document is read for a still, an inspection and an export at the default mesh by the process that holds
it: a model's by the script's worker whose build made it (**What a worker reads**, below), any other file by its
reader -- one process per `.xbf` or STEP, holding it between its versions, with no kernel (**The readers**, below).
No process builds for another, and nothing
runs a server for them: every process of cad finds the workers and the readers in one record on disk.

**The record** (`cad._engine.record`, whose docstring is the mechanism) is a folder in the temporary folder, this
user's alone (`places.engine_dir`; `CAD_RUNTIME_DIR` moves it). Each live worker has a folder of its own under
`workers/`: a lock it holds for its whole life (alive while held, never judged by a signal), its door, what it is
(`record.json`, written once), what it does now (`state.json`, written by it alone: its state, its memory, when it
was last used, the progress of a build under way, how its last build ended, the reads it has answered and the documents its runs built, by
id, each with its `.xbf`, name and generation, and what failed of one its last run failed), and the leases of whoever watches it (`watch/<holder>.lease`,
renewed by the file's time, `LEASE_SECONDS`). Every write is atomic, and a reader takes a missing or broken file as
unknown. A dead worker's folder is removed by the next sweep, its last log kept beside the entries for a day. Every
build that writes a model's `.xbf` adds its id and path to `ids.jsonl`, so an id is found with nothing running
(**An id's path**).

**Caps.**

- **A count.** At most `CAD_WORKERS` workers are alive (default: the machine's cores). A start at the cap
  asks the least recently used idle worker nobody watches to retire; where every idle one is watched, the cap is
  exceeded rather than retire one (`record.admit`).
- **Memory.** The workers' resident memory is held to `CAD_WORKER_RSS_MB` together (default: a quarter of
  the machine's memory, at least 2 GiB; `0` for none). Over it, the workers nobody watches go first, then the
  watched ones, the least recently used first, never the last worker and never a busy one: each works the order
  out from the same files (`record.shed_order`) and those in it retire themselves. A worker alone over the cap
  after a build is retired once it has answered, and its report says so (`retired`).
- **A ceiling on a busy worker.** A build in native code cannot stop itself, so a worker past
  `CAD_WORKER_CEILING_MB` (default: half the machine's memory, at least 4 GiB; `0` for none) stops its own
  work: the build fails as one out of memory, saying at what size and past which setting.
- **Idle.** A worker nobody watches exits after `CAD_WORKER_IDLE_SECONDS` without a request (20 minutes). A
  document a page watches keeps its worker, and no timer retires it (law 18).

A retired worker's documents are their `.xbf` files from then on, and the script's next run starts a fresh one,
which takes each model's document whole from its `.xbf` where its key is unchanged (**Build closure**, **The
store**).

**The viewer** (`cad._viewer.service`, started by `cad mcp`, `cad viewer` and the kept
`cad server start`, never by `cad run`) is one process per computer that serves the pages on port 3245 (and `/mcp`, for earlier
releases' relays) and loads no kernel; `cad mcp` serves the CAD app in a process of its own, which knows the live
models the same way. It knows the live models from the record alone (`cad._viewer.live`, by `cad._engine.documents`, which routes a command's read by the same answer): a document a live worker lists is
that worker's while its `.xbf` is the file that worker's build wrote (the state the worker recorded of it), its page
reads its `.xbf` as it reads any file, and a page that shows it holds a lease on the worker while it does; it hears
nothing of a build, only the file a build writes (**The page's stream**). Once
another process rewrites that `.xbf` (git, a sync folder, a copy), the document is that file, for every verb and the
page alike, until its script's next run writes it again. What a page asks of a
model beyond its file -- its parameters, a preview at other values, what made an element -- goes to the worker that
holds it, found by the document's id; where none does, the document is its file alone and the page shows no
Parameters tab (**Parameters**). The viewer has no idle exit: it runs until `cad stop`, an update or a newer
release's start replaces it (**Starting and updating**). Every 30 seconds it tends: it drains the telemetry the
workers and commands left in the spool, ends previews nobody reads and checks for a newer release.

**What a worker reads.** A still, an inspection, an element's facts and an export at the default mesh of a model's
`.xbf`, by its path or by its id, are asked of the script's worker that holds its document, where one does
(`cad._engine.documents`: a live worker of this release that lists the document's id, while its `.xbf` is the file
that worker's build left, as the viewer knows a live model), as that worker's `read` request (`worker.Serving.read`).
The worker reads the document with libcad from the bytes its build serialised for the `.xbf`
(`render.kept.Kept.take`), opening no file and asking the kernel nothing, and holds it as a reader holds a file's
version: each part's mesh by its geometry key, each part's facts, the stills' scene, the next build's document
meshing only its new parts. It answers the same reads by the same code (`cad._engine.holding`), the same bytes a
reader of the file answers. A read waits its turn in the worker's one line, so one asked while a build runs is
answered once that build is, of the document that build made, and it keeps the worker in use as a build does. What it
holds for reading is the worker's own memory, under the workers' caps; idle five seconds, it gives back what its
stills allocated. A read a model's own code asks while its build runs (a body that inspects another model of its
script) is answered inside the worker, never at its door, whose line that build holds; and a process a worker or a
reader started asks no worker, and reads the file itself. Where the `.xbf` is no longer the file the build left
(another process rewrote it), or the worker is going or gone, the document is its file, read by the file's reader.
The document's kernel work is its file's reader's (**The reader's kernel process**). Where libcad does not load in
the worker's environment, the read is refused in the words that say so.

**The readers.** Every other still, inspection and export at the default mesh (to STEP, GLB, STL or 3MF) of an
`.xbf` or a STEP -- a file no live worker's build left as it is --, by its path or by an id (an id is its
file first), is asked of that file's reader (`cad._engine.readers`, the caller's side; `cad._engine.reading`, the
reader's; `cad._engine.holding`, the reads it answers of the document it holds): one process per document file, its key the digest of the file's canonical path, the Python it runs in
and cad's release. It lives in the same record, under `readers/` (`record.READERS`): its own folder, the lock it
holds for its life, its door, `record.json` and `state.json` (its file, its state, its memory, its file's version and
parts, its requests, the version whose pieces for a page it has seen to), started, dialled, admitted under a cap and retired as a worker is. It runs cad's own code in
the Python of the installation the caller belongs to -- the `cad` command's, or, for a model's script `cad run` runs,
that installation's -- never the script's environment, and imports `cad._libcad` and no kernel. It serves one request
at a time; before each it looks at the file's state and takes the digest of its bytes only where that changed, then
meshes only the parts whose geometry keys are new and measures only the facts it has not (**The viewer and the
snapshot**). `cad inspect FILE` is one request: the document's summary, which the reader works out once for the
file's version and keeps (`Kept.summary`), the command adding only the model's state. A mesh file it exports (GLB, STL, 3MF) is written from the same parts' meshes, a still's or an earlier
export's, the new parts alone meshed (`cad._libcad.Document.give_mesh`); a STEP meshes nothing. It answers bytes; the command writes its file. It never takes the lock the `cad` commands hold, so an
update's switch does not wait on it; cad's update asks every reader to go before it switches, as it stops the
viewer. A reader's document is always its file's: libcad also opens one from a worker's tree and its parts, with no
file ([document-lifetime.md](document-lifetime.md), **A document without its file**), which no process does yet.

- **A count.** At most `CAD_ENGINE_READERS` readers (default: the machine's cores); a start at the cap asks the
  least recently used idle reader to retire.
- **Memory.** Idle five seconds, a reader gives back what its stills and facts allocated (about 40 MB left of a
  reader that drew); it counts in the memory order among the readers as a worker does among the workers, and past
  `CAD_WORKER_CEILING_MB` while it reads it exits, the command reading the file itself.
- **Idle.** A reader exits after `CAD_READER_IDLE_SECONDS` without a request (20 minutes).

Where no reader can be had -- `CAD_READER=0`, a record folder refused, a start or a door that fails, a reader that
goes before it answers twice, or a process that is itself a reader or a worker -- the command reads the file in its
own process with the same component, the same bytes; with `CAD_READER=0` it asks no worker either.

**What a reader writes for a page.** A page reads a kernel document itself, and looks for each piece it needs of one
in the viewer service's store before it derives it ([wire format](wire-format.md), **What a page derived**). Two of
those pieces libcad makes here the very bytes the page's own module makes -- the document's structure, and each
part's groups (which of its faces and edges are one: whole numbers alone) -- and those the reader of an `.xbf`
writes of each version it read (`reading.Reading.write_pieces`, `render/pieces.py`): from the document it holds
open, which is read no second time and meshed not at all for them, into the folder of the cache it keeps its parts'
meshes in, by the names a page asks for them by (a structure by the file's state and stem, a part's groups by its
geometry key, for a part keyed by its own geometry). So a page that opens a file its reader has read derives
neither. Only the process that holds a document for reading writes them; a script's worker, which builds, writes
none. A reader writes them once it is idle -- half a second after its last request, at its next look around, never
on a read's way to its answer: it begins only where no request reads or waits, asks before each part whether one has
come, and stops there if so, the rest written from the next look around, so a request waits for no more than the one
piece being made (a structure, or one part's groups: milliseconds). It is no use of the reader: its idle exit and
its memory's release count from its last request as before. Each piece is of the version the reader read, named by
the state the file was read in, and written only while the file is still in that state; its state says the version
it has seen to (`pieces`). A version costs its structure; a part costs its groups once, when its key is new, and
nothing after, whichever version or reader holds it; the structure of the version before is removed as the next is
written. A piece is kept for speed alone: where the cache cannot be written, or the reader goes before it is idle,
none is written and the page derives its own. **A part's mesh is not written, nor anything of a STEP.** The page's
module and the library do not mesh a part to the same bytes (the same points and normals, on some faces joined into
other triangles, across another diagonal, or the same ones listed in another order), so a reader meshes nothing for
a page: the page meshes the parts no command meshed, and reads from the store the ones a still or an export meshed
for the commands, as it did before. A STEP's pieces the two are not known to make the same bytes, so none of a STEP
is written.

**The reader's kernel process.** What of a document needs the kernel -- the manufacturing check (`cad dfm`), the
interference check (`cad inspect --interference`), the joint stops (`--ranges`) and an export by the kernel's
writers (a tolerance, an angle or a zero state, or another format) -- is asked of the document's reader too, which
runs it in its one kernel process (`cad._engine.kernel_child`): the library's runner of one operation kept serving
(`python -m cad._internal.operation --serve`), in the kernel's environment the command names, started on the first
such request and kept for the next. It holds one version of the document: a second check of the file unchanged loads
no kernel and reads nothing, a new version is read once. It is held to a check's limits from outside
(`CAD_CHECK_SECONDS`, `CAD_CHECK_RSS_MB`; an export and the joint stops to none, as before), and one
stopped there, or lost, is the check's failure in the command's words, the next request starting another; its standard input is its
leash, so it exits with its reader however that goes. It is the memory to watch: about 440 MB resident with a small
model read (the reader beside it about 45 MB), more with a large one. It is kept five minutes after its last job
(`reading.KERNEL_IDLE_SECONDS`, or the reader's own idle where that is shorter), so the next check after an edit, a run
and a look finds it warm, while the stills' memory goes after five seconds; then it goes (the reader alone then,
about 40 MB). It goes too when its reader goes, and first under the memory rule:
a reader's `state.json` says its kernel process's memory apart (`kernelMb`), and where the readers hold more than
their cap that is given back before any reader is retired. What a check still costs with it: the kernel's start and
the file's read are paid once per version, the measure each time -- a check of a new version measures the whole
document (each part's process, every pair, every joint), keeping no part's result from the version before; the same
check of the same bytes is answered from disk before any process is asked. With no reader the command runs it as it
did: a check in a process of its own, an export and the joint stops in the kernel's environment, or here where this
process holds the kernel. `cad fea` runs as it did. The viewer reads no kernel file: a page reads its file's bytes
itself. A damaged file can end a reader natively: the read is reported failed, and the next reader starts afresh. Their memory counts toward neither of the workers' caps.

A worker runs each request in that request's folder (its script's, or the caller's), so a model's relative reads
resolve as under `python SCRIPT`, and stands in the temporary folder between requests: an idle worker holds no
project folder. On Windows each worker has a console of its own and no window (`places.windowless`), and a process
group of its own (`places.detached`). Workers start with Python's fault handler on, so a native fault writes its
stack to the worker's log, whose last lines a build that lost its worker says.

Telemetry counts each build where it ran: the worker or the caller writes a line to the spool (`cad._engine.facts`),
never to the network, for the person who asked (`DO_NOT_TRACK`, `CAD_TELEMETRY`, then the settings), and the
viewer, or the next command, hands the spool to a sender. A worker that dies keeps no line of the build it was
running.

`cad status` says what runs, read from the record and the viewer's door, starting nothing (`--json`: the same as
data):

```
viewer  http://127.0.0.1:3245/  pid 98307  cad 0.13.0  up 2h10m  held by 1 app server
  port 3245
workers   2 of 10
  tom.py         98310  building Building geometry · 3/7 arm   3.6 GB  idle 0s  watched
  motorbike.py   98410  idle   0.6 GB  idle 4m
readers   1 of 10
  tom.xbf        98502  idle   0.0 GB  idle 12s
```

A worker's line is its script, its process, its state (a build's last progress frame while it builds,
**Progress**; `reading` while it answers a read), its memory, how long since it was used and whether a page watches it. With nothing running it says
`viewer    not running` and `workers   0 of N`. A reader's line is its file, its process, its state, its memory and
how long since it was used; with none running there is no `readers` line (`--json` lists `readers` and `readerCap`
always). `cad stop` stops the viewer and asks every worker and every reader to retire.
