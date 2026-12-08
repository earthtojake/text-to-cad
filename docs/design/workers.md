# The workers and the viewer

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

Kernel work runs in three places: a model script's own worker, which builds its models and keeps their memo warm
between runs (**A script's worker**); a document reader's kernel process, which checks a file and exports it by the
kernel's writers (**The reader's kernel process**, below); and, where no reader can be had, the command that asked,
in its own process. A document's file is read by its reader -- one process per `.xbf` or STEP, holding it between its versions,
with no kernel -- for a still, an inspection, an export at the default mesh and what a page draws of it (**The
readers**, below). No process builds for another, and nothing
runs a server for them: every process of cad finds the workers and the readers in one record on disk.

**The record** (`cad._engine.record`, whose docstring is the mechanism) is a folder in the temporary folder, this
user's alone (`places.engine_dir`; `CAD_RUNTIME_DIR` moves it, a relative one taken against the working folder of the process that first reads it and handed on absolute to every member it starts: `places.absolute`). Each live worker has a folder of its own under
`workers/`: a lock it holds for its whole life (alive while held, never judged by a signal), its door, what it is
(`record.json`, written once: its script, its Python and release, and its process -- its id, `pid`, and when the
system says that process started, `processStarted`), what it does now (`state.json`, written by it alone: its state, its memory, when it
was last used, the progress of a build under way, how its last build ended and the documents its runs built, by
id, each with its `.xbf`, name and generation, what failed of one its last run failed, and the versions it hands on
to their files' readers), and the leases of whoever watches it (`watch/<holder>.lease`,
renewed by the file's time, `LEASE_SECONDS`). Every write is atomic, and a reader takes a missing or broken file as
unknown, whatever bytes it holds (`record.read_json`), and a value of the wrong kind in one as none: a member whose
`record.json` cannot be read is listed by its key, said to be all that is known of it, and `cad stop` asks it to
retire at its door like any other, signals nothing where it does not answer (nothing says which process it is) and
says how to find it, the process whose command names its key; dead, it is swept like any other. A member whose
folder was removed while it lived (a sweep of the temporary folder) and made again by the next of its key, or whose
lock file was removed, finds its lock no longer the file there (`record.Held.ours`): from then on it writes and
removes nothing there, and it goes at its next idle look (`worker.goes`). The lock, the door and each connection's pipes are the member's alone (`cad._engine.forked`): a child it
forks -- a model's process pool started by fork, its `os.fork()` -- finds the null device where each was, and a
process it starts otherwise inherits none, so a worker that dies with a child left behind is dead in the record and
its run reads the end of its answer at once (**A model's own processes**, [running-a-model.md](running-a-model.md)). A dead worker's folder is removed by the next sweep, its last log kept beside the entries for a day. Every
build that writes a model's `.xbf` adds its id and path to `ids.jsonl`, so an id is found with nothing running
(**An id's path**).

**Caps.** A worker's memory is its own: no rule weighs one worker's against the others', so none ever goes for what
the others hold, and two whose builds end together decide nothing about each other.

- **A count.** At most `CAD_WORKERS` workers are alive (default: the machine's cores). A start at the cap
  asks the least recently used idle worker nobody watches to retire; where every worker is busy or watched, the cap
  is exceeded rather than retire one (`record.admit`). A busy worker is never asked. The excess stands only while it
  must: each worker whose build or preview is answered looks at the count (`record.trim`), and where it is over the
  cap the least recently used idle workers nobody watches -- itself, where it is that one -- are marked to retire,
  as many as it is over, each going at its next look around (two seconds), so the count is back at the cap once
  enough are idle.
- **A ceiling on a busy worker.** A build in native code cannot stop itself, and one call of the kernel holds the
  interpreter for as long as it lasts, so no thread of the worker's own runs during it. So each worker has a
  watchdog beside it (`cad._engine.watchdog`): a process of the standard library alone (about 15 MB resident, 6 MB
  of it its own), started as the worker's door opens and ended as it goes, its leash the worker's pipe to it, of
  the worker's process group, counted against no cap and listed nowhere (the worker's state names it,
  `watchdog`). While the worker builds or previews, its watchdog reads its memory every second; past
  `CAD_WORKER_CEILING_MB` at two reads in a row, it writes why in the worker's folder (`ceiling.json`), then ends
  it. The default ceiling is half the memory the worker may use -- the machine's, or on Linux its control group's
  limit where that is less (a container's, a CI runner's, a sandbox's), past which the system would end the worker
  with no word (`worker._usable_mb`) --, at least 4 GiB but never more than three quarters of it (a manufacturing
  check's default limit, `CAD_CHECK_RSS_MB`, is a quarter of the same, at least 2 GiB but never more than half); `0`
  for none. Stopped, the build fails as one out of memory, said
  once (the stop's own line goes to the worker's log alone), at what size and past which setting, and, where the
  ceiling is below what the worker holds before the model does anything (its kernel loaded, measured as the load
  ends and before the build can go on: a fresh worker's first build begins while it loads, and one passed then is
  the ceiling's), that the ceiling is what to raise (`workers.over_memory`). A build is not stopped while it writes
  its `.xbf` nor once its files are written, so no run told its build was stopped finds that build's document on
  disk; one stopped while it writes another of its files says which, and the files it had written. Where no
  watchdog can start, the worker watches itself from a thread of its own, which runs only between two of the
  kernel's calls.
- **One measure of its memory.** The ceiling is judged by one figure everywhere -- during a build, after it and
  between builds -- and it is the figure `rssMb` and `cad status` show: the memory the system charges the process,
  swapped and compressed pages with it (`watchdog.footprint_mb`: resident and swapped on Linux, Activity Monitor's
  on macOS, the private commit on Windows).
- **Near its ceiling, it goes after its build.** A worker that holds more than three quarters of its ceiling once
  its build is answered goes, alone or not, and its report says so (`retired`; idle, past a preview, it goes the
  same way): the next build, a fresh worker's, always has a quarter of the ceiling to grow in. A worker of a 166 MB
  document holds about 3.5 GB between its edits, well under three quarters of a 16 GB machine's 8 GB: it stays warm.
- **Its freed pages given back.** Idle after a request, and once it has written what a page reads of a version with
  no build or preview under way or waiting (else at the idle point after that build: a trim holds the allocator a
  build waits on), a worker hands back to the system the pages its allocator freed (glibc keeps them resident
  otherwise, each thread's apart: about 1 GB of the worker of a 166 MB document), so the memory it says is what it
  holds.
- **Idle.** A worker nobody watches exits after `CAD_WORKER_IDLE_SECONDS` without a request (20 minutes). A
  document a page watches keeps its worker, and its file's reader where one is alive (never one started for it: a
  lease in each's `watch/`), and no timer retires either (law 18). A lease's age is read by the wall clock, and its
  holder renews it every 30 s by a clock of its own, so after the computer sleeps, the holder is paused or the clock
  steps forward, every lease can read old for a moment: a member that finds them all old goes only where none is
  renewed within `worker.LEASE_GRACE_SECONDS` (45 s) of that look, and one whose last lease is dropped goes at once.
  A lease dropped as another reads the folder leaves the others to say.

A retired worker's documents are their `.xbf` files from then on, and the script's next run starts a fresh one,
which takes each model's document whole from its `.xbf` where its key is unchanged (**Build closure**, **The
store**).

**Going.** A worker that goes -- asked to (`retire`, `cad stop`, an admission at the cap), idle, or near its
ceiling once its build is done -- says so in the record first (its entry's `retiring` mark and its state), then
closes its door, and only then answers: no run is greeted by a worker that takes no build, and a start that finds
the door closed waits for the entry and takes it as the worker goes (`record.claim`). It finishes its line (a
request let in is in the line before the worker can leave), tells each connection still open that it goes -- the
`retiring` refusal, its answer to whatever that connection asks -- and gives them a second to end
(`worker.LINGER_SECONDS`) before it lets its entry go. A build that crosses its worker's going is so refused, never
lost, and its run reaches the script's worker again, once (`api._in_worker`: the one going waited for while a build
of its line is under way, then a fresh one); a connection that ends with nothing said of the request, its worker's
entry let go or marked retiring, is read as the same refusal (`workers.retired`). Only a worker that dies at its
work fails the build it was asked.

**No greeting.** A worker greets on a thread of its own, but the kernel's calls hold the interpreter for as long as
each lasts -- one boolean of a large model can be minutes --, and that thread runs only between two of them. So a
worker that lives and does not greet within `GREETING_SECONDS` (5 s) is never taken for gone, and what its state says
decides (`workers.reach`):

- **At work** (a build or a preview under way, or its kernel loading): the run waits its turn. It says so once, on
  stderr, with how to end it: at once where it builds (`workers.busy_with`'s line, **Stopping**), and where its kernel
  loads once it has not answered for 5 s (which worker, that it is starting, the seconds it has not answered for, and
  that `cad stop` ends it). One hello of its waits at the door, 30 s at a time before the record is looked
  at again (5 s on Windows, where Ctrl-C does not cut a socket's wait short), and it is greeted as the worker comes
  up between two calls, its build next in the line. One that is retiring, its door closed, with a build still under
  way is waited for until it has gone, and a fresh one started then. Nothing is started beside a worker at work and
  nothing is built in the run's own process meanwhile: two builds of one script never run at once, so an older build
  never writes its files over a newer one's. The wait has no limit of its own, as a build has none; `cad stop` ends
  the worker, and the run then starts a fresh one.
- **Idle**, its door open, by its state both as its door took the run's hello and once it had not greeted it: it is
  stuck -- stopped, or hung. (One that came off its work meanwhile is dialled again first.) The run that meets it
  gives it up once (`readers.given_up`, as a read gives up a reader): ends it with its group, sweeps its entry, says
  so in one line (`cad: /work/arm.py's worker (pid N) was idle and did not answer within 5 s: it was ended, and a fresh one
  builds`) and is answered by a fresh one, so no later run waits on it. Where it cannot be ended, the run builds in
  its own process and says which worker does not answer, and that `cad stop` ends it.

A worker the run started itself that has not answered within `START_SECONDS` (10 s) is looked at once more, its door
not dialled again: at work (its kernel loading), it is waited for as above; else the run builds in its own process,
saying why (`the worker did not answer within 10 s`). A start that lost the entry to another start is answered by
that one, and waits for it only while it lives (`workers.awaited`): one that died before it answered ends the wait
at once. `cad run`'s start of the worker ahead of the program (`workers.prestart`) asks the entry's lock, never the
door, so a worker that does not greet costs it no wait.

**The viewer** (`cad._viewer.service`, started by `cad mcp`, `cad viewer` and the kept
`cad server start`, never by `cad run`) is one process per computer that serves the pages on port 3245 (and `/mcp`, for earlier
releases' relays) and loads no kernel; `cad mcp` serves the CAD app in a process of its own, which knows the live
models the same way. It knows the live models from the record alone (`cad._viewer.live`, by `cad._engine.documents`): a document a live worker lists is
that worker's while its `.xbf` is the file that worker's build wrote (the state the worker recorded of it), its page
reads its `.xbf` as it reads any file, and a page that shows it holds a lease on the worker while it does; it hears
nothing of a build, only the file a build writes (**The page's events**). Once
another process rewrites that `.xbf` (git, a sync folder, a copy), the document is that file, for every verb and the
page alike, until its script's next run writes it again. What a page asks of a
model beyond its file -- its parameters, a preview at other values, what made an element -- goes to the worker that
holds it, found by the document's id; where none does, the document is its file alone and the page shows no
Parameters tab (**Parameters**). The viewer has no idle exit: it runs until `cad stop`, an update or a newer
release's start replaces it (**Starting and updating**). Every 30 seconds it tends: it drains the telemetry the
workers and commands left in the spool, ends previews nobody reads and checks for a newer release.

**The readers.** Every still, every inspection and every export at the default mesh (to STEP, GLB, STL or 3MF) of an
`.xbf` or a STEP, by its path or by an id (an id is its
file first), is asked of that file's reader (`cad._engine.readers`, the caller's side; `cad._engine.reading`, the
reader's; `cad._engine.holding`, the reads it answers of the document it holds): one process per document file, its key the digest of the file's canonical path, the Python it runs in
and cad's release. It lives in the same record, under `readers/` (`record.READERS`): its own folder, the lock it
holds for its life, its door, `record.json` and `state.json` (its file, its state, its memory, its file's version and
parts, its requests), started, dialled, admitted under a cap and retired as a worker is. It runs cad's own code in
the Python of the installation the caller belongs to -- the `cad` command's, or, for a model's script `cad run` runs,
that installation's -- never the script's environment, and imports `cad._libcad` and no kernel. It serves one request
at a time; before each it looks at the file's state and takes the digest of its bytes only where that changed, then
meshes only the parts whose geometry keys are new and measures only the facts it has not (**The viewer and the
snapshot**). `cad inspect FILE` is one request: the document's summary, which the reader works out once for the
file's version and keeps (`Kept.summary`), the command adding only the model's state. A mesh file it exports (GLB, STL, 3MF) is written from the same parts' meshes, a still's or an earlier
export's, the new parts alone meshed (`cad._libcad.Document.give_mesh`); a STEP meshes nothing. It answers bytes; the command writes its file.
What a page draws of the document -- its structure and every part's mesh -- and a part's whole element table (what a
pick in it measures) it makes when the viewer service asks
(`pieces`, where the viewer's store holds none: [wire-format.md](wire-format.md) **What a page draws**), keeping each
in its own parts' folder as it is made, where the viewer reads it; where no reader can be had, the viewer service has
a process of its own read the file once for it (`reading --once`), never its own. A DXF, which has no reader, has its
drawing made so: that process draws it (`reading`'s `drawn`) and keeps it in the reader's folder. The home's picture of
a document a page shows is asked the same way (`cad._viewer.pictures`): of its reader (a `snapshot`), else of that
process, which draws a mesh file's, a robot's and a DXF's itself (`pictured`). It never takes the lock the `cad` commands hold, so an
update's switch does not wait on it; cad's update asks every reader to go before it switches, as it stops the
viewer. A reader's document is always its file's, in the state the file is in now: read from the file (one a build is
renaming over at that moment read once the rename is done, `atomic_replace.open_read`, as Windows refuses its open for
that moment), or taken at its door as libcad opens it of a build's description and the parts it was given
([document-lifetime.md](document-lifetime.md), **A document without its file**; the requests,
[running-a-model.md](running-a-model.md)). Asked what of a version it lacks (`lacking`), it first gives libcad the
parts of the version it holds, so it lacks only what changed, and a reader holding nothing reads its file; a version
it is handed is taken (`take`) only while the file is in that state, between two reads: one that meets a read under
way for ten seconds (`reading.BUSY_SECONDS`) is refused `busy`, so a long read -- a check -- holds no hand-off. A read
asked meanwhile, of the file in that state, waits for it -- where it comes over a connection lacking at most half its
parts, or a live worker's state says it hands it this reader (`handing`, **The hand-off**), said within ten seconds
(`reading.PROMISE_SECONDS`) or with a frame of a hand-off under way -- while the connection or the worker lives and
the hand-off does something at least every minute (`reading.STALL_SECONDS`), and reads the file otherwise: the
hand-off refused, dropped or failed, a promise nothing came of, its worker gone, or the file another version. Its
`state.json` says how it holds its version (`held`: `parts` or `file`), the versions it took (`taken`), the parts it
was given (`given`) and its file's reads (`filesRead`); `awaiting` while a read waits for a version handed.

**The hand-off.** Once a build is answered, the script's worker hands each document the run asked for whose `.xbf`
that build wrote on to its file's reader (`cad._engine.giving`): it dials the reader, or, where none is alive,
starts one where there is room -- under the cap with no reader asked to retire (`record.room`) -- which reads the
file, the version the build left; with no room nothing is handed, and the next read starts the reader as a read does. It asks the reader what it lacks of the file's version, and sends the
description libcad saved the file of and the parts the reader lacks, each in libcad's canonical form, from the bytes the build gave libcad them in. It runs on threads of the worker's own,
one per file while that file has a version to hand, never its line: no run waits on it, a build asked meanwhile runs
at once, no file's hand-off waits on another's reader, and per file only the newest version waits.
A model taken whole from its `.xbf` writes nothing and hands nothing; a file another process wrote since the build
moved it into place -- another file moved over it, of any size, or the file rewritten -- is not handed, the file
being the document (`document.landed`: the file the build left, by its inode, size and time), and the worker's state
lists no version of it; `CAD_READER=0` in the run's environment hands nothing. The state the worker writes before the run's answer
says what it will hand (`handing`: by file, the version, the key of the reader it goes to and when it said so), each
dropped once it is handed, whatever came of it, and all of them once the worker retires: what a read of that reader
waits for while the promise is recent or the hand-off under way, with no guess at how long a hand-off takes. The worker's `state.json` says what came of each
(`handed`: by file, the version and `taken`, `holds`, `read` (a reader started, which read the file), `no room`,
`lacks parts` or the reader's refusal).

**What a page reads of a run's document.** Then, on a second thread of its own at the lowest priority the system
gives a thread, and only while no build or preview runs or waits, the worker writes what a page reads of each version
it handed, where the viewer's store answers a page (`giving.Writer`): the mesh of each part its build made new, made
of the part's canonical bytes as a reader makes it, where none is kept yet (the commands' own meshes, in this
install's reader's folder, which a reader meshing meanwhile reads as each part's turn comes rather than mesh it
again), and the document's structure, of the document libcad opens of the description, by the name a page asks for
it (`xbf:<the file's state>:<its stem>`, kept under what decides its bytes, `mesh_format.structured_by`, and in a
checkout its library's build besides, so a release whose library makes another structure of the file reads none an
earlier one's worker wrote, and one that makes the same reads them all; the one of the file's version before
removed). A newer version of
the file stops it between two parts, the rest carried to that version. A page that opens a model a run built so
asks for no file and opens nothing in its core. Its `state.json` says what it wrote (`pieces`: by file, the version,
the parts it `meshed` and the `structure`'s name).

A server that keeps a page's pieces of a document it built makes them another way, the same bytes by the same names:
`giving.page_pieces`, in a fresh process (`python -I -m cad._internal.pieces`), from the file's own bytes alone, given on
its input, its version the bytes' SHA-256, the structure and every part's mesh at the page's tessellation, none of them
taken from a worker, a reader or the cache (the hosted service's machine, after a build: docs/design/hosted.md, where
they are the account's claim about its own document, checked as they are kept and read).

- **A count.** At most `CAD_ENGINE_READERS` readers (default: the machine's cores); a read's start at the cap asks
  the least recently used idle reader to retire, and a run's hand-off starts none there.
- **Memory.** Idle five seconds after a read or a version it took, a reader gives back what its stills and facts
  allocated, and the pages the version before held (about 40 MB left of a reader that drew; about 370 MB given back by
  one that took a 166 MB document's next version). Past `CAD_WORKER_CEILING_MB` while it reads or takes a version,
  its watchdog ends it, as a worker's does, the command reading the file itself; holding more than three quarters of
  it once a read or a version it took is done, it goes
  as a worker does after its build, so the next reader starts with room. No other reader's memory is read.
- **Idle.** A reader exits after `CAD_READER_IDLE_SECONDS` without a request (20 minutes).
- **No answer.** A reader greets on a thread of its own and its reads release the interpreter, so one that lives,
  not retiring, its door open, yet does not greet there within `GREETING_SECONDS` (5 s) is stuck -- stopped or hung:
  the read that meets it gives it up once (`readers.given_up`), ending it with its group (the process its record
  names, by its id and its start: **A recorded process**) and sweeping its entry, and is
  answered by a fresh one, so no later read waits on it. One whose door is not open yet is starting, and a process
  refused the door itself (a sandbox's) learns nothing of the reader: neither is given up.

Where no reader can be had -- `CAD_READER=0`, a record folder refused, a start or a door that fails, a reader that
goes before it answers twice, or a process that is itself a reader or a worker -- the command reads the file in its
own process with the same component, the same bytes. No command asks a build's worker for a still, an inspection or
an export.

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
about 40 MB). It goes too when its reader goes. A reader's `state.json` says its kernel process's memory apart
(`kernelMb`). What a check still costs with it: the kernel's start and
the file's read are paid once per version, the measure each time -- a check of a new version measures the whole
document (each part's process, every pair, every joint), keeping no part's result from the version before; the same
check of the same bytes is answered from disk before any process is asked. With no reader the command runs it as it
did: a check in a process of its own, an export and the joint stops in the kernel's environment, or here where this
process holds the kernel. `cad fea` runs as it did. The viewer reads no kernel file: a page reads its file's bytes
itself. A damaged file can end a reader natively: the read is reported failed, and the next reader starts afresh. Their memory counts toward none of the workers' rules.

A worker runs each request in that request's folder (its script's, or the caller's), so a model's relative reads
resolve as under `python SCRIPT`, and stands in the temporary folder between requests: an idle worker holds no
project folder. On Windows each worker has a console of its own and no window (`places.windowless`), and a process
group of its own (`places.detached`). Workers start with Python's fault handler on, so a native fault writes its
stack to the worker's log, whose last lines a build that lost its worker says.

Telemetry counts each build where it ran: the worker or the caller writes a line to the spool (`cad._engine.facts`),
never to the network, for the person who asked (`DO_NOT_TRACK`, `CAD_TELEMETRY`, then the settings), and the
viewer, or the next command, hands the spool to a sender. A worker that dies keeps no line of the build it was
running.

`cad status` says what runs, read from the record and the viewer's door, starting nothing, then who is signed in to
the remote and whether sharing is on (`--json`: the same as data, with `account` and `sharing`):

```
viewer  http://127.0.0.1:3245/  pid 98307  cad 0.13.0  up 2h10m  held by 1 app server
  port 3245
workers   2 of 10
  tom.py         98310  building Building geometry · 3/7 arm   3.6 GB  for 12s  watched
  motorbike.py   98410  idle   0.6 GB  idle 4m
readers   1 of 10
  tom.xbf        98502  idle   0.0 GB  idle 12s
account   not signed in to https://cad.fun (cad login)
sharing   on; the first share asks the person's yes (--yes)
```

A worker's line is its script, its process, its state (a build's last progress frame while it builds,
**Progress**), its memory, how long since it was used -- or, while a build or preview runs, how long it has run
(`for 1m`, from its state's `busySince`), never `idle` -- and whether a page watches it. The memory is read from
outside each process as status runs (`watchdog.footprint_mb`), where the system says it, the state's own figure
(written when the member was last idle) otherwise; and only of the process the record names (**A recorded
process**): one whose record says no start is not measured, and one whose process is gone while something it
started still holds its entry is said `process gone` (`cad stop` ends what holds it). A member whose state says
`idle` is dialled first, all at once: one that does not greet within a second is said `not answering`, never
`idle` (`cad stop` ends it). A worker is named by its script's one spelling, the real path its key is made of
(`record.json`'s `script`), whichever spelling -- a link -- its first run used. Where the record folder cannot be used
(a file where it would be, one not this user's alone), a line under the count says so: no worker can start, and each
run builds in its own process (`--json`: `record`). So where its lock cannot be had: another process has held
`registry.lock` past `record.LOCK_SECONDS` (10 s; the line names it, and says to continue or end it), or the lock's
file cannot be opened; status waits for it that long once and reads the record without it ([door.md](door.md), **The
record**). With nothing running it says
`` viewer    not running (`cad viewer` starts it) `` and `workers   0 of N`. A reader's line is its file, its process, its state, its memory and
how long since it was used; with none running there is no `readers` line (`--json` lists `readers` and `readerCap`
always).

**Stopping.** `cad stop` stops the viewer and asks every worker and every reader to retire (`workers.stop_all`): each
finishes what it is doing and goes, so a build answered within the grace period (`STOP_GRACE_SECONDS`, 5 s) is
answered. A member still there then -- a build that does not end, a member that does not answer -- is ended with its
process group (its kernel process among it): terminated, then killed where it is still there `END_SECONDS` (2 s)
later, a stopped one (`SIGSTOP`) continued so that it takes the termination too; on Windows the member alone is
terminated at once (`killed`), and its kernel process goes with it as its pipe closes; its entry is swept. `cad stop` says how many stopped,
and a line for each it ended by force: which, its process, why (still building, or no answer) and how
(`terminated`, `killed`). A member it could not end is said too (`could not end the worker of ...`), with why
and what ends it, and the command fails then (exit 1; `--json`: `ok` false, the lines as its `error`, the members
under `left`, each with its `why`): something of cad's still runs. Whether a member is still there is asked of its
own process, and of its entry only while the entry's record still names that process: an entry a run started
meanwhile has taken, or a folder that could not be removed, is not the member that was stopped. Where the record's
lock cannot be had (held by another process past `record.LOCK_SECONDS`, or a file that cannot be opened), `cad stop`
finds each member and stops it without it, by the process its record names, then says which process holds the lock
(or why it cannot be opened) and fails: no run reaches a worker until it is had. A run that meets its script's worker in a build it did not ask for (an interrupted run's,
another run's) says so in one line, with how to end it, and waits its turn, whether the worker greets it or not and
whether it is retiring or not (**No greeting**).

**A recorded process** is its id and its start, never its id alone. The system gives a dead process's id to a new
one, so an id read from a record names, some time later, a process that is none of cad's. A member's `record.json`
says its `pid` and `processStarted`: when the system says that process started (`workers.started` -- Linux: its
start in clock ticks since the system's, `/proc/<pid>/stat`; macOS: its start time, `proc_pidinfo`; Windows: its
creation time, `GetProcessTimes`), one number for a process's whole life and another for any later process of the
same id. Whoever reads a record signals, measures or waits for that id only while its start is still the recorded
one (`workers.runs`): `cad stop` and a reader given up (`workers.end`), `cad status`'s measurements, a run's wait
for its worker (`Worker.gone`). Where the id is another process's now, nothing is signalled; nor is an id that is
no process's own, whatever a damaged record says (`workers.identity`: 0 and the negatives, which a signal reads as
a whole group of processes, and 1), nor the caller's own. A record with no start
-- an earlier build's of this release -- names a process nothing can know again: it is asked to retire at its door
like any other, and where it does not answer `cad stop` signals nothing, says so (`could not end the worker of
arm.py (pid N), which did not answer: its record does not say when its process started ...; look at process N and
end it yourself if it is cad's`) and fails.

A member that ends by itself ends what it started; one that was killed could not, and what it left of the process
group it led -- its kernel process, a model's own processes -- holds nothing of its entry, which is dead and swept
by the next command. That sweep ends them (`record.sweep`, `workers.end_left`): each process still of the group
of the id the record names -- an id the system gives to nothing else while one of the group lives --, that id not
running, and started no earlier than the member did, is terminated; `cad stop` waits `END_SECONDS` and kills
what is still there. Windows has no such group: there a member's kernel process goes as its pipe closes, and a
process a model started is the model's own.
