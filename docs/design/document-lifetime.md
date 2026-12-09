# Document lifetime

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A model's document is its `.xbf`: every run writes it (law 10), and a document outlives the worker that
built it and the viewer: it is its file, and lives while its file does. What a worker knows of a model comes from a
run alone (law 21): a run of its script pushes the model's code, its key and its document, and outside a run
nothing reads or watches a script or runs anything -- a file's bytes, which are the disk, are no model's code.
Nothing keeps a record of a document but the file and where its id's file is (`ids.jsonl`, **An id's path**): what
is said of one is read from the file, or worked out from its path. A document's state:

- `live`: a live worker holds it, with its memo and its trace, said in that worker's `state.json` (`documents`)
  and asked at its door (`parameters`, `preview`): its page shows its parameters and a preview at other
  values (`_viewer.live.LiveModels`).
- `file`: no worker holds it, and its `.xbf` is there: it is that file, as any file is -- a page reads it by its
  id and reads it again when its bytes change, `cad inspect`, an export and a snapshot of its `.xbf` read the file in
  the command's own process, and what made an element is read from the file, as in the `live` state (law 7).

An id whose file is gone names nothing: `no document <id> is held` (`serve.NotHeld`: a page's 404, a verb's
exit 2), and running its script writes the file again. Nothing says which script: the file is not there to read it
from. One whose `.xbf` another process wrote since its run (a copy, a checkout, a sync folder) is that file from
then on, read as it is, and a page on it follows as it follows any file changed on disk. Running its script builds
it again. A rewrite of the same size within one tick of the file system's clock keeps the version, and is not
seen.

**Two kinds.** A function in a file is a model: its document is
its `.xbf`, which `@xbf` declares; one with file decorators alone writes those files and is no document
(no document, its page its first file's; law 6). A shape is saved (**Shapes handed over**), and its document is its `.xbf` too. Nothing
else is kept, and how is not the author's to choose: the decorators and
`cad.save` take no store (`store=` is an unexpected keyword argument, as any other). A function in no
saved file (a notebook cell, a REPL, `python -c`) is refused, with the words that save its shape instead
(`cad.save(shape, "plate.xbf")`).

**Shapes handed over.** `cad.save(shape, "plate.xbf")` (`api.hand_over`) makes a document of any
build123d shape a program holds, from a script or a REPL. In the caller, the shape is made a
document as a build makes one (`document.collect`) and saved by libcad (`document.saved_bytes`),
the declarations on it with it -- its joints, mechanism states, configuration sequences and
couplings -- and its GLB animations, passed as `animations=[...]` (the `animation()` builders, each
on the shape or a part of it), since there is no body to declare them in. The caller writes them as its `.xbf`
itself (at the path given, relative to the calling script's folder or, where there is none, the working
folder; only where it differs or is missing), a file like any model's from then on, which a page serves as it
serves any file.
Its name is its path's stem (`cad.save(shape, "crate.xbf")` is `crate`); its id is its `.xbf`'s. The handle's `.shape` is the shape passed. Called inside a model's body it is
refused: a body returns its shape.

**The library.** One file in the state folder, `library.json` ([library.py](../../packages/cad/src/cad/_state/library.py); the distribution
names the folder, `places.state_dir`), holds what a person keeps in cad and nothing of a document's content:

```json
{"schema": 1,
 "projects": {"<project id>": {"root": "/abs/folder", "created": 1764000000.0, "opened": 1764000100.0}},
 "files": {"<file id>": {"path": "/abs/file.xbf", "created": 1764000000.0, "opened": 1764000100.0,
                         "pinned": true, "reached": "/abs/as/a/page/named/it.xbf",
                         "remote": {"https://cad.fun": {"id": "<document id>", "name": "plate.xbf",
                                                        "version": "<the version pushed last>"}},
                         "origin": {"link": "https://cad.fun/p/<document id>", "owned": true,
                                    "id": "<document id>", "name": "plate.xbf"}}}}
```

A project is a folder a person opened as one, keyed by its id (`ids.derived_id` of its canonical `root`). A
file is keyed by its id (`ids.file_id` of its canonical `path`), so an id is one lookup; the id stays a
function of the path, never read back as its authority. An entry is made when a page opens the file (`opened`),
when a person pins it (`pinned`, kept only while true), and when a command or the viewer first finds a model's
`.xbf` by the id its build recorded (**An id's path**), so a model a run just built answers its page's link wherever
its file is, and when `cad push` pushes it (`remote`: its document on each remote, by its id, its name there and the version pushed last) or `cad clone`
writes it (`origin`: the link it came from) ([sharing.md](sharing.md), **What is kept**). Nothing else makes one: not an export, not a folder's listing, not a picture, not a count.
`reached` is kept only while a page named the file by another path that still reaches it (a file in a linked
folder is in the project it was reached in). An entry goes once a write of the library finds its file gone, unless it is pinned
(`library._kept`): a pinned file comes back with its file; and it goes, pinned or not, when a person deletes the file
through cad or forgets one that is gone (`cad delete`, the home's Delete: **Deleting**, **Forgetting**).
Recents is every entry (`GET /api/home?place=recents`, `cad._viewer.home`): pinned first, then by last
activity, the later of a row's `opened` and `updated` (the file's time on disk), with the file's size from the
same one `stat`; a model's script is never read for it. Starred is the pinned entries. An entry whose file is gone is
listed `gone`, with no version, size or time, and as it is once it is back (**The home**).

The file is written whole (`folder.Folder.write`: beside its target, then replaced) and read once a rename over it is
done (`folder.Folder.read`: on Windows its open is refused for that moment, never taken for no file), and a change (`Library.update`) is
a read and a write under the state folder's one lock (`file_lock.state`) with the file read again under it, so the
processes that write it -- the viewer service, each `cad mcp`, a command that pushes or clones a file -- never undo one
another's change, whichever release they are. What a release does not know is kept as it was read: a field of the top
level, a field of an entry or of what it keeps of a remote, and a row that names no path or is keyed by no id. Adding a field is free;
renaming, removing or retyping one is not (`test_state_formats.py` holds the file as it is). A file that does not read
is set aside as `library.json.unreadable`, said once on stderr, and started again.

**A file's note.** What was last seen of a file is the cache's, `documents/<id>/note.json` with `picture.png`
beside it in the cache folder (`library.Notes`): `{schema, path, version, parts?, pictured?}`. `path` is the file's
canonical path, the one its id is of, so a folder whose file is gone is known without the library: `cad cache prune`
removes it (one an earlier build wrote names none, and goes once nothing in it was written for a month). `version` is
the file's when the note was written (its state: `folder.file_version`, `ids.stamp`), and a note is read only while it is
the file's version now: a file that changed has no count and no picture until one is in hand again, which replaces the note
whole. It is filled only with what the viewer service already holds, and nothing is ever read to fill one: a file's
part occurrences as the page that read it counted them, of the version it read (`POST /api/home`'s `count`, with its `x-cad-version`: an `.xbf`, a STEP), from a build's facts
or a hand-over's structure, and from the document an export wrote an `.xbf` from (`api.WROTE`); its picture when the page showing it sends one (`POST /api/home`'s `picture`, of the bytes of
the version it names). Every list of the home says `parts` and the picture from it. An `.xbf` exported to another path, or copied, is another file, so another document with its
own id, note and card.

**An id's path.** An id is found from its path alone. The viewer (`projects.locate`) stops at the first path that
is a file now: the files it was named since it started
(`serve.Server.files`: by a launcher, a page, a folder's listing); the library's entry; the `.xbf` a live worker's
`state.json` names, else the path the last build of the id recorded in the record's `ids.jsonl`
(`_viewer.live.LiveModels.file_of`), which a build writes whether or not anything runs; then the project folders, the one opened last first,
each by a bounded walk (**Wire format**: 1,000 files, 24 folders down, 1.5 seconds, kept 4 seconds). A path found
is known from then on, so a folder is walked at most once for a file. A file in a project that nobody opened has
no entry anywhere and still opens by `/p/<id>` after a restart; one past the walk's bounds does once its folder's
page lists it. A command (`api.LOCATE`, `engine_verbs.found_here`) looks at the library's entry and the workers'
record alone, and starts nothing: an id only a project folder holds is the viewer's to find, and a command refuses it
until a page has opened the file.

**Coming from an earlier release.** A release that kept a record per document
(`documents/<id>/document.json` in the state folder) and per project (`projects/<id>.json`) is read once: the
first read of the library that finds those folders carries them into it and removes them (`Library.migrate`,
at the viewer service's start, before it is reachable). A record that names a file that is there -- a file's own path,
or the `.xbf` a model's record names -- becomes that file's entry, with when it was made and opened and whether
it was pinned; a project's record its project. An entry the library has already stays as it is. Then the
records, the pictures kept beside them (`recents/`) and each copy of a model's document in the cache
(`documents/<id>/document.xbf`) are removed, only once the library has landed, so a stop at any step loses
nothing and the next read finishes it. A record that names no file is not carried: 0.11.17's of a model names
none, so its model is listed again, by its `.xbf` and under that file's id, when its script next runs. The pass
says one line on stderr, `library: carried N files and M projects from the records of an earlier release; K not
carried`, which `cad status` says too while the viewer runs (`--json`: `library`, with the ids not
carried); a pass with nothing to do says nothing, and one that fails never keeps the viewer service from starting.

A live document's `revision` is its closure's key (the same code, the same revision, after a
restart too) -- digested with the document's parameters' record where it records any (`previewing.revision`,
**Parameters**) -- or a token of the build's own where the closure has none. A served document's
generation (its structure's `version`, which a check of it compares; a page reads the version of the model's
`.xbf` instead, as of any file) is a token of its build's own: a rebuild is a new generation, and no generation is a counter that
a restart starts again. A document is what its last run made: a run of the same revision in the worker
that holds the last build (nothing ran, or it ran to the same bytes) keeps its generation and leaves its `.xbf`
as it was, so no page's socket says it, and an export of the revision it shows still writes it. After a restart a run says
no delta against the build before: the facts it compares are memory's.

**The store.** A model's store is its `.xbf`; the viewer service keeps no copy of it. Its cache folder (`places.cache_dir`:
`CAD_CACHE_DIR`, else `$XDG_CACHE_HOME/cad`, else `~/.cache/cad`) holds what cad makes again on demand. What it
derived of a document is under that document's folder, keyed by its bytes: a manufacturing check's kept
results, a model's and a file's (`documents/<id>/checks/`, `checks.Disk`), and the file's note: facts of the
file's bytes, which outlive its library entry (**Forgetting**). Beside it are the parts' meshes by geometry key
(`parts/`) and the kernel's and `cad run`'s environments, bytecode, hulls and the rest (`_cli/cache.py`'s `OWN`).
The folder is shared with any 0.7 install's store: cad touches only `documents/` and the folders of `OWN` there;
`cad cache clean` removes all of `OWN` and, of `documents/`, only what `cad cache prune` removes.

**A document without its file.** What a worker holds of a build, its tree, says the whole document: `document.describe(tree)`
writes it as plain values, each part named by its geometry key and each placement by the datums it is made of, and
libcad opens a document from that description and the parts it was given by key, with no `.xbf` read
(`cad._libcad.part_give`, `open_parts`; [packages/libcad](../../packages/libcad/README.md), "A document from parts").
It answers what the document read from the `.xbf` the same build saved answers, byte for byte, exports too, and a
part two versions of a model name is read and meshed once for both. Where the parts are given by their canonical keys
(**Mesh**), libcad saves the document as the build's `.xbf` as well, and the file opens to the same document. A
reader holds a version opened this way as the version of its file in the state the build left it, carrying what it
held of the version before by key and pulling only the new parts' bytes (`render.kept.Kept.take`), and only while the
file is in that state. A script's worker hands each document its run wrote on to the file's reader so, once the run
is answered ([workers.md](workers.md), **The hand-off**): the reader holds the new version with no file read.

A run takes the model from its `.xbf`, every model alike. A fresh worker -- after a restart, or once the script's
worker retired -- reads the model's `.xbf` before its body runs (**Build closure**). With the key the model
has now, the document is taken whole and nothing runs (`cache: {"used": true, "from": "xbf"}`; the CLI's `took
tube.py::tube cold in 0.42s: its .xbf holds the model's key`), its bytes kept as they are, the file never written
again, whoever wrote it last: a file whose key is the model's now, and whose bytes are the ones its seal names
(**Build closure**), is the model. Any other key, a file damaged since its build or with no seal, or one that
does not read, builds the model, which writes its `.xbf` again, and says why. A later unchanged run in that worker takes it from memory, as it does a document the worker
built itself: no body runs or is replayed. A model taken writes its other declared files all the same, as exports
of the document it took (**Exports**): each translated, compared with the file, and written only where it differs
or is missing, so a declared file someone deleted or edited is written again from the document with nothing run.
A verb given an `.xbf`'s path reads the file in the command's own process; a page given it serves the file, as it
serves any file, and shows the model's parameters while a live worker holds it: its version is the file's, the page reads the file again when its bytes change (**The page's events**), and it names no model --
no worker kept warm; `made_by` is the file's own record (`provenance`), whatever holds it.

An `.xbf` cad wrote in another format than the current one is refused in one line, and its bytes are kept as they
are, but for the format before (`xbf/9`), which the kernel reads as its upgrade and writes over its file on that
first read, where the file can be written (**Document compatibility**). Explicitly running the model still compares the current build key and rebuilds
where it differs. A file or bytes that are no `.xbf` cad wrote are refused before OCCT's reader is handed them,
since that reader ends its process on such input rather than report it (`document.NoXbf`, `document._whole`): no
BinOcaf header is another file; a header, or a root label whose declared size, that does not end where the file
does is a file cut short. What the reader still cannot read of a body is the same refusal, so every verb, a
script's `xbf.read` and the page say it in one line (a verb exits 2). A file damaged inside at its full length can
still end the process reading it (a command, the page's reader, a build's worker), never the viewer.

**The last run.** A document is what its model's last run made, and that is all the viewer service knows
of the code: nothing compares a script, a module or an input file on disk with what a build read,
and no surface -- the page, `status`, `inspect`, `export`, `snapshot`, `cad_show` -- says whether
the code has changed since. When to run the code again is the agent's call (`cad run`), and
nothing reruns on its own. A run whose build failed leaves the `.xbf` its previous good build wrote, and that
file is the document until a run builds it again.

**Deleting.** A document is its file, and deleting a document on a computer deletes that file: the viewer service's
`DELETE /api/documents/<id>` (`home.delete`) removes the file from the disk and forgets what cad keeps of it, as
below, after which its id names nothing. It deletes only a file the home lists (one the library knows, or one a
project's folder holds), only the document's own file, never another file its read lists and never a folder; a
project is never deleted (removing one un-lists it). The home's Delete asks it, a document's last item on every
service, once its dialog is answered: the dialog names the file by where it really is (the read's `local.path`: a file
reached through a linked folder is removed where it is), and says of a model that its file is the model alone, which
a script that built it makes again.

**Forgetting.** Forgetting deletes no document. The library keeps an entry for every file it knows, and Recents lists 200 of them at
most (starred first, then the latest); the entry of a file that is gone is listed `gone` until a write of the library finds it gone, and then
goes, unless it is starred (**The library**). Nothing a page asks forgets a file that is
there and leaves it: what a person takes back there is its star (`POST /api/home`'s `unstar`), which touches no file, nor what the
cache derived of its bytes (its note, its kept checks), which is the file's whether or not Recents lists it.
What is forgotten of a file (`home.forget`) is the ids its builds said, taken out of `ids.jsonl`
(`record.ids_forget`: no read finds it by them again until a build says them again), its entry whole
(`Library.forget`: its star, when it was opened, what it is on a remote and where a clone took it from; the remote
keeps its own) and its folder of the cache (`Notes.forget`: `documents/<id>/`). That happens with the file, when a
person deletes it (**Deleting**: the home's Delete, or `cad delete PATH`, which asks first by the path that goes),
and alone for a starred file that is gone already, which `cad delete PATH` forgets and asks nothing of. No command
forgets a file that is there and leaves it: the home lists what the disk has. What the cache keeps by a part's
geometry or a file's bytes is no one file's, and stays for `cad cache prune`. A project is forgotten, never deleted,
by the home's Remove from CAD or by `cad delete` of its own folder (`Projects.remove`): its entry alone, nothing in
its folder, its files' entries as they were. An
unsupported document format or a failed saved-format conversion preserves the file (**Document compatibility**).

**Drain.** A worker that retires -- the count cap's least recently used, replaced for another environment, near its
memory ceiling, idle -- or dies takes nothing with it but its memo: its documents are their `.xbf` files, which its
builds wrote, and its page and every verb read those from then on. Nothing is taken from the worker, and
nothing is written.

**Memory.** The viewer holds no document: a page reads what it draws of a kernel document as the document's reader
made it, from the cache folder, and the viewer service's own process reads none (**The readers**). What a
command reads of a document is held by its file's reader (**The readers**), its parts' meshes kept by geometry key
in the cache folder and its parts' facts in its memory, and a reader goes when it has been idle. Workers are
processes of their own, each held to its own memory ceiling (**The workers and the viewer**). A process answering a
part's facts holds only that part under the operating system's memory-pressure signal (`serve.Pressure`):

- macOS: `sysctlbyname("kern.memorystatus_vm_pressure_level")`, 1 normal, 2 warning, 4 critical;
  warning and critical are pressure. It is the level `DISPATCH_SOURCE_TYPE_MEMORYPRESSURE`
  reports, polled: the dispatch source wants a block callback, which Python cannot hand it.
- Windows: `CreateMemoryResourceNotification(LowMemoryResourceNotification)` once, then
  `QueryMemoryResourceNotification` each time; or the system's commit nearly spent, less than a tenth
  of its limit left (`GlobalMemoryStatusEx`: `ullAvailPageFile` of `ullTotalPageFile`,
  `Pressure.COMMIT_HEADROOM`), which the notification misses while physical memory is free: there an
  allocation fails rather than waits.
- Linux: pressure stall information, the cgroup's `memory.pressure`, else `/proc/pressure/memory`;
  `some avg10` over 10 is pressure.

Where none can be read, there is no pressure. `CAD_ENGINE_PRESSURE` sets it, and `Pressure.simulate` is the tests'
hook.

Asked of the viewer, an id that names nothing is a refusal (`serve.NotHeld`), and a command reading such an id
raises it (`api._file_of`), so `cad inspect`, `export`, `snapshot` and `viewer` of such an id exit 2. Nothing runs
to bring a document back: no access, no start and no restart runs code.

`cad stop` stops the viewer, whatever release runs it (`places.endpoints()`: its one door), and asks every worker
and every document's reader to retire, then ends each one still there after a grace period ([workers.md](workers.md),
**Stopping**). Both `stop` and `status` remove the door and lock of a dead viewer (nothing reads the door and nobody
holds its lock) and say so on stderr. `stop` prints `stopped the viewer at DOOR`, how many workers and readers stopped,
and a line for each it ended by force, or `nothing was running`; `--json` prints `{"ok": true, "stopped": [DOOR, ...],
"workers": [...], "readers": [...], "ended": [...], "left": [...]}` instead.
