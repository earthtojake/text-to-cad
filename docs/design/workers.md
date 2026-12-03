# The workers and the viewer

A page of [the engine's documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

Kernel work runs in two places: a model script's own worker, which builds its models and keeps their memo warm
between runs (**A script's worker**), and the command that asked, which reads a file, exports it, measures it or
draws its still in its own process (**The viewer and the snapshot**). No process builds for another, and nothing
runs a server for them: every process of cad finds the workers in one record on disk.

**The record** (`cad._engine.record`, whose docstring is the mechanism) is a folder in the temporary folder, this
user's alone (`places.engine_dir`; `CAD_ENGINE_DIR` moves it). Each live worker has a folder of its own under
`workers/`: a lock it holds for its whole life (alive while held, never judged by a signal), its door, what it is
(`record.json`, written once), what it does now (`state.json`, written by it alone: its state, its memory, when it
was last used, the progress of a build under way, how its last build ended and the documents its runs built, by
id, each with its `.xbf`, name and generation), and the leases of whoever watches it (`watch/<holder>.lease`,
renewed by the file's time, `LEASE_SECONDS`). Every write is atomic, and a reader takes a missing or broken file as
unknown. A dead worker's folder is removed by the next sweep, its last log kept beside the entries for a day. Every
build that writes a model's `.xbf` adds its id and path to `ids.jsonl`, so an id is found with nothing running
(**An id's path**).

**Caps.**

- **A count.** At most `CAD_ENGINE_WORKERS` workers are alive (default: the machine's cores). A start at the cap
  asks the least recently used idle worker nobody watches to retire; where every idle one is watched, the cap is
  exceeded rather than retire one (`record.admit`).
- **Memory.** The workers' resident memory is held to `CAD_ENGINE_WORKER_RSS_MB` together (default: a quarter of
  the machine's memory, at least 2 GiB; `0` for none). Over it, the workers nobody watches go first, then the
  watched ones, the least recently used first, never the last worker and never a busy one: each works the order
  out from the same files (`record.shed_order`) and those in it retire themselves. A worker alone over the cap
  after a build is retired once it has answered, and its report says so (`retired`).
- **A ceiling on a busy worker.** A build in native code cannot stop itself, so a worker past
  `CAD_ENGINE_WORKER_CEILING_MB` (default: half the machine's memory, at least 4 GiB; `0` for none) stops its own
  work: the build fails as one out of memory, saying at what size and past which setting.
- **Idle.** A worker nobody watches exits after `CAD_WORKER_IDLE_SECONDS` without a request (20 minutes). A
  document a page watches keeps its worker, and no timer retires it (law 18).

A retired worker's documents are their `.xbf` files from then on, and the script's next run starts a fresh one,
which takes each model's document whole from its `.xbf` where its key is unchanged (**Build closure**, **The
store**).

**The viewer** (`cad_server.engine.service`, started by `cad mcp`, `cad viewer` and the kept
`cad server start`, never by `cad run`) is one process per computer that serves the pages on port 3245 (and `/mcp`, for earlier
releases' relays) and loads no kernel; `cad mcp` serves the CAD app in a process of its own, which knows the live
models the same way. It knows the live models from the record alone (`cad_server.engine.live`): a document a live worker lists is
that worker's while its `.xbf` is the file that worker's build wrote (the state the worker recorded of it), its page
reads its `.xbf` as it reads any file, and a page that shows it holds a lease on the worker while it does. Once
another process rewrites that `.xbf` (git, a sync folder, a copy), the document is that file, for every verb and the
page alike, until its script's next run writes it again. What a page asks of a
model beyond its file -- its parameters, a preview at other values, what made an element -- goes to the worker that
holds it, found by the document's id; where none does, the document is its file alone and the page shows no
Parameters tab (**Parameters**). The viewer has no idle exit: it runs until `cad stop`, an update or a newer
release's start replaces it (**Starting and updating**). Every 30 seconds it tends: it drains the telemetry the
workers and commands left in the spool, ends previews nobody reads and checks for a newer release.

**The readers.** What is read of a kernel file outside a worker -- an `.xbf`'s or a STEP's structure and each part's
shape bytes, a part's mesh, an element's facts, a part's measures -- is answered by libcad (`cad._libcad`, the
distribution cad requires), loaded in reader processes alone (`serve.Mesher`, and a STEP's reader with its helpers),
each importing `cad._libcad` and no kernel, in the base's environment (**Running a model**). A command that inspects or
draws starts the processes its jobs need; the viewer starts a reader only to import a STEP a page opened. A damaged
file can end such a process natively: the read is reported failed, the next process starts afresh and
serves every other document. Their memory counts toward neither of the workers' caps.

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
```

A worker's line is its script, its process, its state (a build's last progress frame while it builds,
**Progress**), its memory, how long since it was used and whether a page watches it. With nothing running it says
`viewer    not running` and `workers   0 of N`. `cad stop` stops the viewer and asks every worker to retire.
