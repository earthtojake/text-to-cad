# The door

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A client reaches the viewer on POSIX through named pipes in the runtime folder, never a socket
(the library's `cad._engine.door`): agents run commands in sandboxes that refuse every socket, local ones too
(macOS Seatbelt, deny by default, answers `EPERM` to a Unix socket's connect and to a loopback
port's bind), while they let a command make and open files in its temporary folder, where the
runtime folder is, FIFOs among them. Windows keeps its loopback port and port file, the token
shown first, in the same hello (`service._admitted`, **The door's protocol** below). The viewer service's
folder (law 2; `places.default_engine_dir`) is one only the user can make: `cad-engine` in `$XDG_RUNTIME_DIR`, else in the user's own temporary folder (on macOS
the one the system names, `/var/folders/...`, whatever `$TMPDIR` a sandbox sets, so a sandboxed client
finds the viewer service started outside; elsewhere `$TMPDIR`), else `/tmp/cad-<uid>`; on Windows
`~\.local\state\cad-engine`, beside the state folder: the temporary folder is in the local application
data, which Windows virtualizes for every process an app package starts (the Claude desktop app's CAD
server, and the viewer service it starts), so a port file written there would reach no other app. 0.10.0's was
there, and for one release the viewer service writes its port file there too (`service._mirror`), for a 0.10.0
CAD app's server still running. 0.8 kept its viewer services in `cadgen-engine`, so no client of either release reaches the
other's door. Its door, lock and port file are directly in it (`places.engine_dir`, made this user's alone by
`places.make_engine_dir`), as in the layout of 0.11.11 and earlier, so every release's client finds the one
viewer service; its connections' pipes are in the `clients/` folder beside them. The 0.10.0 port file is written by whoever holds the flat one.

- **The door.** The viewer makes one FIFO beside its lock, `engine.door` (`places.door_path`), and
  holds it open for reading, and for writing too, so it never reads as closed. A door nobody reads
  refuses a writer's open (`ENXIO`): that is "no viewer service", and what `stop`, `status` and `wait_gone`
  ask (`door.answering`), opening and closing it with nothing written. No process is signalled
  or probed: the sandbox refuses `kill` on a process outside it.
- **A connection.** A client makes a pair of FIFOs in `clients/`, named by a random id (`<id>.up`,
  `<id>.down`), opens each for reading and writing (never blocking, never reading as closed before
  the viewer has opened it), and writes one hello into the door: its id, a space, the door protocol
  it speaks and a newline (`<id> 1\n`), far below `PIPE_BUF` (512 bytes on macOS), so hellos written
  at once never interleave. The viewer reads the door in one thread and answers each hello in a
  thread of its own: it opens the pair without blocking or following a link, refuses either end
  unless it is a FIFO of its own user's, and greets on `down` (`ok 1 <release>\n`: the release it runs, which a `cad` command holds its own to,
  `client.RELEASE`). The client then opens
  each pipe again for its one direction, lets the read-write ends go and unlinks the pair's names. From there the connection is the request and
  answer lines a socket carried, through the same code (`service._serve`): every verb is untouched.
  Either side leaving is the other's end of file; the viewer ignores `SIGPIPE`, so a client gone
  mid-answer is a write's `BrokenPipeError`.
- **The door's protocol.** The hello and the greeting carry a number, `door.DOOR_PROTOCOL` (1), so
  that either can change without a cutover: an app keeps an older plugin's `cad-mcp` for long, and a
  release gone back to pairs a newer one with an older viewer service. Within one number, only additions --
  to the hello, the greeting and the operations -- each a field at the end of its line, which a
  reader of that number skips; a removal or a rename takes a new number. Each side reads the other's
  number first: the viewer greets with the number the connection speaks, the lower of its own and
  the hello's, and the client speaks that one or hangs up (`door.greeted`). Numbers start at 1: 0.8's door had none (a bare `<id>\n`
  and `ok\n`), which neither side reads, and 0.8's viewer services keep their own folder. On Windows the hello
  goes first on the loopback connection, the port file's token where a pair's id goes, and the
  greeting comes back on it; a connection that says no such hello is refused before its request is
  read.
- **Leftovers.** A client killed before its greeting leaves its pair: the viewer sweeps pairs no
  connection of its own holds once they are two minutes old, looking at their names and ages
  alone, never opening one, so a sweep never waits. A stopping viewer takes its door away first:
  a client waiting on a greeting it will never send sees the door go and stops waiting. Once it has
  stopped the uv commands it runs, let go of its pages' leases and closed its listeners (`Service.shutdown`; it
  holds no worker), it removes the rest of its files -- its port file, its failure note (but a
  failure's, which its client reads) and last its lock, removed while still held (`service.let_go`)
  -- whether it stopped on `stop`, a terminate, a retirement or its door gone. A viewer service killed
  leaves its files: the next to start takes its lock and makes its door anew, and `cad status` and
  `cad stop` remove them, its lock free and nothing answering at its door (`client.sweep`). A lock is
  taken on the file its name names (`places.lock`), so a lock file removed under a viewer starting
  is never two viewers' lock.
- **Reads.** A command reads a document through its file's reader (**The readers**), never through the
  door: `{"op": "read"}`, an earlier release's, is answered with the one line every op of an earlier release's
  library is (`service.OLD_OPS`). The HTTP listener serves pages, which run outside any shell's sandbox, and `/mcp` for earlier releases'
  relays. Whether a page shows a document is asked through the door (`{"op": "page", "document"}`, with
  `"opening": true` once a browser was opened on it: `{"ok": true, "shown"}`), by `cad mcp`.
- **A command's writes.** What a command changes in the state folder or the cache, the viewer service that runs
  writes for it, so a shell whose sandbox may write neither needs no permission: the update switch (`{"op":
  "auto_update"}`), a push kept (`{"op": "share"}`), and a file of the home deleted or a project un-listed (`{"op":
  "delete", "path": <an absolute path>}`: `{"ok": true, "removed"}`, or with `"look": true` what the path names
  and nothing changed, `{"ok": true, "named"}`: `home.answer`, after which every place a socket watches is said
  again at once). With none answering, or one of a release that does not know the request,
  the command writes it itself.
- **Trust.** The door changes no boundary: the runtime folder is the user's own and closed to
  everyone else (`places.folder_refusal`), `clients/` is made `0700`, and every pipe is `0600`, so
  the viewer serves whoever can make files in that folder: its owner, as the socket did. It
  carries the HTTP token to that owner (`{"op": "http"}`), and the HTTP side's token, cookie and
  app-capability rules are as they were. It makes no environment for anyone: `{"op": "base"}` and
  `{"op": "integration"}`, with which an earlier release asked it to make one with uv, are answered as any
  request it does not know (`{"failed": "unknown request '<op>'"}`), and each process makes its own.

**An entry's door.** A worker is reached the same way, through its folder in the record (`cad._engine.record`,
in the same folder): `workers/<key>/` (`places.workers_dir`). One pair does it on every system: `door.open_at(folder,
serve, release=...)` answers there, each connection in a thread of its own, and `door.dial_at(folder)` reaches it,
or says None at once where nothing answers. On POSIX it is the FIFO door above, `door` in the folder with its
connections' pairs in `clients/`. On Windows it is a loopback port and a token of the entry's own, written as
`<port> <token>` into its `port` file once it listens (`door.Loopback`), the hello carrying the token as above
and refused before anything else is read without it, and the file removed as the door closes. A bind the system
refuses is raised to the caller, which does the work in its own process instead; a sandbox that refuses the
port refuses no FIFO, so on POSIX the door works there. A caller waiting for a frame never waits on the pipe alone
(`door.Patient`, `Connection.watch`): a pipe ends only when every process holding its other end has let it go, so
every half second with nothing read it asks whether the process the entry's record names still runs
(`workers.Worker.gone`), and one gone is the worker lost, once what it wrote before is read. A loopback connection
ends with its process, which alone holds it; its reads wait half a second at a time all the same (`door.PatientSocket`):
Windows hands a console's Ctrl-C to a process between its calls alone, never inside a blocking read of a socket, so a
command waiting on a build that writes nothing for minutes is interrupted at once.

- **The record.** Beside the doors are the files that say which workers live (`record`): an
  entry's `lock`, held for its process's whole life, is its liveness, never a signal, and its process's alone: no
  child it forks holds a copy (`cad._engine.forked`, which keeps the door's descriptors and each connection's from
  a forked child the same way); its `record.json`, written
  once, says what it is -- and which process: its id and when it started, never signalled or measured by its id
  alone (**A recorded process**, [workers.md](workers.md)) --, and its `state.json` what it does now, each written whole (a temporary file synced and
  renamed over it) and read without a lock, a missing or broken one being unknown, whatever its bytes. A folder made for a worker
  about to start counts as starting for 30 seconds (`record.STARTING_SECONDS`) from the time of its `admitted` file
  until its process takes the lock (`record.claim`); one whose lock is free after that, or that no admission marks, is
  a dead process's, which `record.sweep` removes, keeping what it printed (`stderr.log`) as `<key>.crash.log` for a
  day -- and removes again at each sweep while a file a process still holds keeps it (on Windows, the log a process
  the dead one started still writes to). A process that ends cleanly removes its own
  (`Held.let_go`). Admissions, sweeps, claims and let-gos each hold `registry.lock` for that moment alone, its
  holder named in it (its id and start, after its first byte) while it does. A process waits for it 10 seconds at most
  (`record.LOCK_SECONDS`), once while another holds it longer -- stopped or paused as it held it, a Ctrl-Z, a
  debugger -- and is then told which process holds it (`record.Locked`); where its file cannot be opened, it is told
  so at once. A change fails then: a run builds in its own process, saying why. A look (`record.alive`, `record.lives`) is made
  without it, which no claim meets while it cannot be had, so `cad status` lists what runs and `cad stop` stops it,
  each saying why (`record.refusal`); a member that leaves lets go of its own lock alone, its folder swept later.
- **Who goes.** At the cap on workers (`CAD_WORKERS`, else the cores), an admission (`record.admit`)
  marks the least recently used idle worker nobody watches to retire (its `retiring` file), and with none it
  exceeds the cap rather than retire a watched or busy one. A holder watches an entry by a lease,
  `watch/<holder>.lease`, whose time is its last renewal: one younger than 90 seconds watches
  (`record.Lease`). Memory is each worker's own: none goes for what the others hold, only near its own
  memory ceiling (**The workers and the viewer**).
- **An id's path.** `ids.jsonl` in the same folder lists each id with its file's path, a JSON line each,
  appended under `ids.lock` (`record.ids_append`); the last line for an id says its path (`record.ids_lookup`).
  A file a person deletes or forgets (`cad delete`, the home's Delete) has its id's lines taken out, under the same lock, the file landed whole
  and every other line as it was (`record.ids_forget`): the id names no path until a build says it again.

**Starting the viewer service.** Outside a sandbox a client starts the viewer as before and waits for its
door. Inside one, a viewer could make its door but never bind its HTTP port: so it starts none. A build needs
none, and runs in its script's worker or its own process. A start that the system refuses a loopback port (`client._sandboxed`: one
bound and let go, never a variable, since an app hands a command it approved to run outside its sandbox the
sandbox's variables still) and finds no door is refused at once, in one line:
no viewer service runs and this shell's sandbox cannot start one; run the command again outside the sandbox,
or run `cad viewer` outside it (`client.SANDBOXED`). A viewer
started where it may not bind a loopback port (`service._can_listen`, before it makes its door) or
take its lock writes why beside its lock (`engine.failed`, `places.failure_path`) and exits 1;
the client that started it says that reason at once, never after a timeout.
A start holds a lock of its own beside the viewer's (`engine.starting`, `client._underway`) from just before it
launches the viewer until the start ends. A stop that lands meanwhile, when the viewer has no door open yet and, in
its first moments, no lock taken either, waits for that start and stops the viewer it started (`client.sweep`), as it
waits for a viewer that holds its lock with its door closed until it answers or has gone.

**A hold.** An earlier release's stdio relay, which an agent host started as `cad mcp`, holds the viewer
(`{"op": "hold"}`: a connection the viewer answers and keeps until its client goes) for as long as the
host runs it, and names its hold in the sessions it opens on `/mcp`, which end with it. While any hold is open, the
viewer runs: an update's drain does not wait on a hold. This release's `cad mcp` holds nothing and starts no viewer: it
serves the CAD app itself. A hold names the host it serves (`{"op": "hold", "host": "codex"}`, as an earlier release's
relay names it), and `cad status --json` says how many hold it (`holders`), per host (`hosts`), and the
environment it runs in (`prefix`): the current installation's, which `cad doctor` names.
