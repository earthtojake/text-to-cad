# Architecture

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

One viewer per computer -- reached through one door, which clients of 0.11.11 and earlier find too
(**Starting and updating**) -- owns the HTTP listener and the documents its pages read. `cad viewer` starts it or
joins the one that runs, and returns its URL. It is implemented in `service.py`, and builds nothing: a model's
worker is a process of the script's own, holding its memo and live kernel objects, found through the record on disk
(**The workers and the viewer**), and the viewer reads what the workers hold from that record alone (law 19). Every
document is at `/p/<id>`; a built model's id is its `.xbf`'s.
The viewer takes its HTTP application -- the viewer's and the CAD app's -- from its own
composition root (`service.HTTP_FACTORY`, `cad._viewer.host`); the library's engine imports
no application module. Beside the library's own dependencies (numpy, Pillow, keyring) it imports the `build123d`
extra's -- OCP, build123d, bd_materials, threejs_materials, Pillow (the renderer's rasteriser),
ezdxf (build123d's own DXF library, which the DXF export writes and checks a drawing with), matplotlib
(`@eng_drawing`'s PDF), shapely and scipy (`cad fea`) -- in the base its workers run in, and an integration's extra only in that integration's environment; a test
holds each extra's list (law 3). The application serves the built
viewer's one page on that listener, every document at `/p/<id>`. Document routes run in
process, with no network relay: they send a document's files and what the backend makes of them, which the page only
reads -- a kernel document's structure, its parts' meshes and a part's element table, a DXF's drawing
(**What a page draws**, [wire-format.md](wire-format.md)) and every export (**Exports**) --, each made by the
document's reader, else by a process of the viewer's own that reads the file once (`reading --once`). A command's
kernel reads, a DXF's read for its still, topology, poses and meshes run in reader/mesh subprocesses of that
command's, through libcad's library (**The readers**). The viewer's own process imports no kernel and loads no libcad
library; of the processes it starts, those that load it are a document's reader, a process that reads a file once
for a page, and the fresh interpreter that checks, once at its start, that the library loads on this install
(`serve.no_native_reader`, which says it once where it does not). Its installation may have no kernel
(the wheel's core), and every process that loads the kernel -- a model's worker, a command that exports or checks a
file with it -- runs in an environment that has it (**Running a model**): the base, or the Python a script was run
with, for that script's worker. A document's reader loads libcad's library and no kernel (**The readers**). If the
environment the kernel runs in cannot be made, the request fails with `serve.KernelProcessesUnavailable`, which
carries the environment's words and a word for which failure it was (`cause`). The viewer service has no fallback; a failed
making of the environment is remembered until something could change it (**Running a model**).

Every document has one id (law 6), a lower-case UUID string (the library's `cad._engine.ids`), by one formula
(`derived_id`: uuid5 of a scope's canonical path, `::` and a name): a file's is its canonical path and no name
(`file_id`), and a model's document is its `.xbf`, so its id is that file's -- at `@xbf`'s path, else
`<name>.xbf` beside its script (`Model.xbf`, `Model.id`) -- worked out in the script's own process as in the
viewer service; so is a shape handed over's (its `.xbf` at the path given, else `<name>.xbf` beside its calling script or
in the working folder). A model's name, the function's by default, `name=` gives it another, is the name of the
file it writes where no path is given. Two models that write one file share its id: the last build wins. The canonical path (`ids.canonical`) is `realpath` and, on
macOS, the name as the file system spells it, so a symlink and a case variant of one file are one
document; the viewer's document reads (by id) and its Recents key by the same function, so it
serves one document and keeps one Recents entry for it too, while a page names a file by the path
it was given. The viewer keys everything by the id: its served documents, their watchers and syncs; its API takes
it (`/api/documents/<id>`: **Wire format**), and a model's preview at other values is `<id>~preview-<token>`. A
worker lists by it, in its `state.json`, the model documents its runs built, which the viewer reads
(`_viewer.live.LiveModels`); a build adds it with its `.xbf`'s path to the record's `ids.jsonl`, where a command
finds its file with nothing running; a worker keys by `script::function` the documents it holds (`build._WRITTEN`),
a process's key, not a document's.
The workers alone are keyed otherwise: by the canonical path of the script a worker runs, and the
environment and cad release of the Python a build of it named where that is not the base's (**Running a
model**), a process's key, not a document's.

A page watches a document (law 18) while its event socket names it, or once it completed a sync within
`serve.LIVE` seconds (`serve.Server.watch`, for every kind of document); its heartbeats name the document by its id
(`ids.file_id`: a file's, a model's its `.xbf`'s). While a page watches a model a live worker holds, the viewer holds
a lease in that worker's `watch/` folder, renewed while the page watches it (`LiveModels.watch`). To admit a new
script at the worker-count cap, the least recently used unwatched idle worker is asked to retire; when every idle
worker is watched, the new worker starts past the cap instead: a build never waits on an open page, and never costs
one its warm worker. No other worker's memory retires one: a worker goes for its own, near its memory ceiling.
A retired worker's documents stay served: each is its `.xbf`, which its page reads as any file
(**Document lifetime**).

The installation's door (**The door**) supplies its HTTP token, which programmatic clients send as a
Bearer header; no URL carries it. A page URL the viewer service prints or opens carries a link instead, good
until the token is rotated and the same text every time it is printed (its expiry one fixed instant,
`LINK_EXPIRES`, the first second of the year 3000), for which a browser is given a SameSite=Strict session cookie (the link
stays in the page's address, which the page gives one where it has none: `GET /api/local/link`), one name on every port of
the host, that lasts 30 days from its last use (a page load renews it, as any request does once it
is a day old): both are the token's signatures of an expiry, checked by signing again, so no viewer service
keeps a session (`cad/_viewer/app.py`: `EngineApp.link`, `sign`, `standing`). No request is answered
with CORS headers. All routes
retain the application's Host and cross-site mutation checks. Explicit host/port
requests must match an existing listener. Every client reaches the one viewer service of the device, in the viewer service
folder (`places.engine_dir`; **Starting and updating**): its door, lock and port file are named `engine`
(`places.NAME`). What outlives a viewer service -- the port it rolled to -- is the viewer service's record in the state folder,
`engines/engine.json`, beside the page token, which every release reads.

**A link outlives its viewer service.** The port is the device's and the page token the user's, not one
viewer service's (`service.bind`). A port named -- `--port` (`cad server start --port`, or a `serve`/`viewer`
request's), else `CAD_VIEWER_PORT` (0: any free port), read from the viewer service's own environment --
is taken or refused. Else the viewer service's own port: 3245 (`service.DEFAULT_PORT`, 0xCAD) when it can, as
Vite, Jupyter and Next.js take theirs; when another program holds it, the next free port
(`service.PORTS_TRIED` above it, then any), which the viewer service remembers in its record and takes at
every later start, whatever release it runs, so its links stay what they were. The start that rolls says so once, on the
stderr of the client whose request bound the port (`cad viewer`'s or the CAD app's; a build and a plain `cad
server start` bind none) and in `cad status`, as a fact with nothing to act on (the viewer service works on the port it
took, and whatever holds 3245 -- another installation's server, a test's -- is left running):
`the viewer serves on port 3246 and keeps it for its links: 3245 is in use by <name> (pid N)`. A remembered port
that is free is used, and one held is rolled from the same way. When 3245 is free again at a start,
the viewer service takes it back and forgets the port it rolled to: `back on the default port 3245: links
made on 3246 no longer work` -- the one time a link changes. Who holds a port is named as the
system says it (`service.port_holder`: `lsof` on macOS, `/proc` on Linux, `netstat` on Windows), or
`another process` where it does not say, and another cad server, by its command line (another
runtime folder's, 0.8's), `another cad viewer (<name>, pid N)` (the words the code prints, `service._who`).

**Starting and updating.** One viewer service a device, in one runtime folder, whatever release runs it: the layout of 0.11.11
and earlier, kept as it was, with one state folder and one cache folder (`cad._state.places`). Only `cad viewer`
starts it and waits for it (`cad server start` is the earlier spelling, kept): a newer release's start replaces an
older release's viewer service, an older one joins a newer one that runs (`client.start`). `cad mcp` starts it too,
detached and never waited for. A `cad mcp` that is not the global `cad` installed on the computer (Codex's plugin
line runs it from uvx's cache) starts the installed cad's by that cad's own `cad server start`, whatever the two
releases are, so the viewer is always the one that updates itself (`cad._mcp.stdio.transport.viewer_command`). Where no global
cad is installed, one run from uv's cache installs it first (`cad._update.tool_install`: `uv tool install
cad`, PyPI's newest, never `--force`).
Every other command, `cad build`, `cad run` and a model run directly among them, needs no viewer: a build runs in its script's
worker, and a command reads its file itself. A model's own process -- the library -- starts none. No client starts
another release's viewer beside the device's: a viewer runs on until `cad stop`, an update, or its door going. Each installation's bytecode is its own (`places.bytecode_tag`).

The clients of 0.11.11 and earlier -- their CAD app's line, their `cad` command, the library in a person's own
Python -- find the same door, and where none answers start the installation `<state>/installations/current` names
(`cad._compat.bridge.installations`), by its Python, with `-m cad_server._internal.engine_daemon`: this release's
viewer service where the bridge pointed it there (below). Such a client's builds, exports and reads are refused, every
one, whatever its contract, in one line naming this release and the cad pin to update (`service.OLD_OPS`,
`service.EARLIER`).

The version feed (`cad._update.newest`): read at most once an hour by the hourly check
(`cad._update.check`), which any `cad` process outside a sandbox that finds it due starts in a process
of its own, detached, never waited on -- a command as it begins, the viewer service as it starts and as it tends itself --,
the hour taken once across processes (`newest.claim`); `cad update` asks PyPI instead (`newest.pypi`), at once;
nothing says a newer release to a person or an agent unasked.

A global install of cad (`uv tool install cad`; `cad._update.auto.global_install`) updates itself to
the newest release, a new major version too, in place, with the person's own uv (`base.find_uv`): when asked (`cad
update`, the viewer's button: `Service.update`, begun at once, whatever the switch says), and, unless the person
turned it off (`cad update auto off`), when the hourly check finds a newer release (`cad._update.check.main`,
`cad._update.auto.trigger`). A viewer service's start is never the update. A detached update helper (`cad/_update/updater.py`, started as `cad_server._internal.auto_update_helper`, the release it
updates to, run by uv from its cache and outside any Windows app package) waits, unless a person asked, until no page
of the viewer is in view (its `status`'s `visible`: the browser pages' event sockets open, `Watcher.pages`), then
until no `cad` command runs (`_update/in_use.py`: the lock every command holds shared, taken exclusively for the
switch, so a command that starts meanwhile waits for it), however long either takes; then it stops the viewer service, as
`cad stop` does, runs `uv tool upgrade cad` (on Windows after moving uv's `cad.exe` aside
and stopping every process of the environment, since a process holds the files uv deletes one by one with no
rollback), checks that the release runs and starts its viewer service, and
repairs the environment where it does not, installing it again whole where only that brings cad back. A command it
cuts short says cad updated itself while it ran (`client._cut_short`). Meanwhile a command that finds no viewer service
waits for the next (`client.SWITCHING`), and a viewer service of the release being left starts none in its place
(`service.main`, `auto_update.leaving`); a
start never replaces a newer viewer service, it joins it (`client.start`). With `cad plugin
update auto` on, the viewer service, at each tending from a minute after its start (`plugin_catch_up.START_SECONDS`), whatever is in flight, runs `cad plugin install` (which updates the
plugin in each agent app with that app's own command, with 15 minutes at most) once where its cad is newer than the
release that command last went well in every app for, however it got newer (`_update/plugin_catch_up.py`), then
counts the last update attempt once (`auto_update.report`); the update helper and `cad update` run none. Where no viewer service
runs, a typed `cad update` begins the update itself (`_cli/update.py`), and its update helper starts no viewer service
after it.

The updaters of 0.10.0 to 0.11.11 are frozen on computers, though, and update by running a newer release's hidden
`cad setup --engine-update` from a flat release folder they made (`<state>/releases/X`). The bridge
(`cad._compat.bridge.setup`, all of it to be deleted together once those releases are gone) answers: that run writes the
installation record their switch starts the viewer service by, naming that folder's environment, owes install mode, and
changes nothing else; the switch points `installations/current` at X and starts X's viewer service from that folder, and goes
back where it does not answer. Five minutes after it started with `current` naming X, that viewer service runs the hosted
install command in install mode (cad as a uv tool, our plugin in every agent app), once, retried as it failed (hourly
at a start, then daily, 30 attempts or 30 days at most; `cad._compat.bridge.install_script`); once a report says
cad was installed and nothing is in flight, the records point at the global cad's environment and a helper that is
not cad stops this viewer service and starts the global cad's. Every viewer service of a global install points
`current` and its record at itself, so a client of 0.11.11 or earlier that finds none running starts it. On a computer whose agent apps got
text-to-cad from a store alone (no receipt or plugin folder of our earlier setup) nothing is owed: after the same five
minutes the viewer service installs cad globally itself (`tool_install`), as it does where install mode's run installed no
cad, and hands over the same way. A global install's viewer service on a computer our setup set up before, whose `cad plugin
update auto` was never set (the new cad arrived by the uv line), turns that switch on and runs the install command
once. 0.10.0's updater on
Windows keeps its state in the local application data, so its switch could only go back: there the run stops 0.10.0's
server by its own stop command first, moves its data once, points the records in both state folders at X, and starts
X's viewer service on the port and with the token it took in. Plain `cad setup`, which `cad update` typed on those releases
runs, is the install command in install mode. The release folders of 0.11.11 and earlier stay until the computer is
on the global cad: that cad's viewer service removes them as it starts, but the one `installations/current`
names and any a process runs from, as `cad cache prune` does (`releases.tidy`). A viewer service asked for `{"op": "http",
"port": P}` while it serves pages on another port Q -- an updater handing the pages' port on, 0.11.10's switch helper
among them, to a viewer service that started while 0.11.10 still held P -- takes P too, a second listener of the same
application and token, and P is its own from then on (what `status` says, what its record keeps for the next start,
the port a later update hands on), Q kept as well; where P cannot be taken it answers with where it serves, never
`failed`. Any other request naming another port (`cad viewer --port`) is refused as before. Every page keeps its link
through it, and reloads once its viewer service answers with another release or start (`release`, `instance`).

A viewer service asks no other process anything, another viewer service no more than any program: 0.8's server on
the port is rolled from as above, or refused where the port is named, as below.

A named port another process holds is refused in one line naming the holder (`service.PortHeld`).
`cad server start --foreground` binds at its start, and so does a viewer service started with a port it must take
(`cad server start --port`, and the one `cad viewer --port` starts where none runs), so the command fails at once with
that line on stderr and exits 1, no viewer service left. Any other viewer service a client starts binds on the first
request that serves, but for one that replaces
one that served pages: a client that stops a viewer service (`client.sweep`: `cad stop`, the bridge's move
before it starts the next, a start that replaces an older one, and cad's own update's switch) first asks it where
it serves pages, any release's alike, and notes the port (`places.pages_path`); the next viewer service to start takes
the note and serves pages there at once with the user's token (`service.resumed`, `Service.resume`), so a page open in a
browser reconnects with nobody doing anything. A port or an address named comes first (`--port`, `CAD_VIEWER_PORT`; `cad viewer`
hands the viewer service it starts its `--port` and `--host`); where the port noted is taken,
that viewer service runs as one with no pages before, and its log says so. A port that
request names (`cad viewer --port`) refuses that request alone, with the line: the viewer service runs
on, unbound, for its other clients and the next request that serves. Its own port held
(`CAD_VIEWER_PORT` in the environment it started in) fails that request with the line, and the
viewer service, which can never serve, leaves its note (`places.failure_path`) and exits 1: `port 3245 is
held by <name> (pid N): stop it, or start the viewer with another CAD_VIEWER_PORT` (`…or pass another
--port` for a port `--port` named).

The token is made at the first viewer service's start and every start serves with it: its record,
`engines/engine.json` in the state folder (`places.state_dir`), keeps the port it rolled to (`folder.State.engine`,
its own `folder.ENGINE_SCHEMA`), and the token is the user's one file beside it, `engines/token`,
which every release's viewer service serves with (`folder.State.token`; both this user's alone, 0600), so a link
outlives an update too. So a page link
-- the `cad viewer` output, the CAD app's card -- works across `cad
server stop`, a crash, a reboot and an update until the token is rotated, the session it left in a browser for 30 days past that
browser's last use of it, on any port, and a page that lost its viewer service keeps asking the same address
and reloads itself when the viewer service answers again. Whoever holds a live link or session reaches the
user's folders whenever the viewer service runs. `cad server --rotate-token` replaces the token, once the person says yes
(**Consent**, `--yes`), in the state folder every release reads, and tells every running viewer service to take it at once (`{"op": "token"}`, `Service.retoken`): every link and session made
before stops working now, in every viewer service, and an event socket one opened closes. One that cannot be told (a
server of 0.11.11 or earlier) is said, and
takes the new token as it starts again. `cad status` says the
port and where it came from: the default, `--port`, `CAD_VIEWER_PORT`, or `rolled from 3245
because <name> (pid N) holds it`.

**The CAD app.** `cad mcp`, which an agent app starts, serves the app over MCP on its standard input and output in
a process of its own, at its own release (the plugin's), whatever the viewer's is (`cad._mcp.stdio.transport`). Every message is
answered by the protocol core (`cad._mcp.core.Core`: a message in, the messages that answer it out, no stream
and no socket), over a router of that process's own (`http_app.CadApp` over a `serve.Server` with no listener): the
page's requests, `cad_http`, dispatch in process into it as the session's own caller (its usage recorder, its
agent's folder), and it reads a document's bytes, the view core's files beside the page and the models live workers
hold (`_viewer.live`, from the record) as the viewer does. It never offers an update: no update button on its page, no
update line for its agent. What only the viewer has it asks through the door: a web viewer page's link (`viewer`), a
card's Copy link (the page token, `http`) and whether a browser page shows a model (`page`). A launch that finds
no viewer waits for the one it started only while that start may still be under way, then says so in one line.

The injected application also serves `/mcp`, the Streamable HTTP MCP transport (2025-11-25 and the previously
supported protocol revisions), kept for earlier releases' stdio relays, which post every message there: each
session's messages go to a core of its own. Initialization returns an opaque `Mcp-Session-Id`. Every subsequent
request identifies that session; DELETE releases it, and a missing/expired session must initialize again (an earlier
relay does so for its host). JSON replies are used; GET returns 405 because the route has no unsolicited SSE
events. Quiet sessions there expire after an hour; a relay names its hold in its initialize
(`_meta["dev.texttocad/transport"].holder`), and when that hold's connection drops the viewer ends every session
opened under that name, or once its running operations finish (`Sessions.release`).

Each session owns its tool server, view registry and immutable UI resource. `cad_http` is app-only, as `cad_sync`
is, and absent where no page is drawn: no agent reaches a router's route. `cad_sync` carries the router's events of
what a view watches since its cursor (the ones a page's event socket carries), and those documents stay watched while
it syncs. Launch results carry the app capability (the user's, from a file in cad's state folder, the same in every
`cad mcp` and every session; one an earlier relay names is not taken, [mcp.md](mcp.md)) in UI-only
`_meta["dev.texttocad/httpToken"]`, never content,
structured content or the resource. The page sends it in `x-cad-app`; the session's tool server checks it before dispatch and strips
it, and refuses a call without it, before any route is answered, but the app's own code (`GET /app`), which carries
nothing of the person's. This is an MCP host/model boundary, not a sandbox
against the local authenticated host, which already has the installation's file authority. Page protocol 10 and later (11 now, `cad._mcp.server.PROTOCOL`)
require the capability, on `cad_http` and on the page's own `cad_sync`; a page whose capability is refused, or whose
launch is an earlier protocol's, asks for its launch again (`cad_resume`) and reopens only where none comes. Every view,
the sidebar's among them, is its session's alone.

A text host's browser open is `cad mcp`'s own act, in the agent app's environment: the viewer runs in the
environment of whatever started it (another agent's shell, another `BROWSER`, no display), so it never opens a
browser for a `cad_show`. The session is told at initialize that its transport opens one, and whether its
environment can (`_meta["dev.texttocad/transport"].browser`, `{"refusal": null | "<why not>"}`); the `cad_show` answer
then carries the page in `_meta["dev.texttocad/open"]` (`{"url", "said", "failed"}`), which `cad mcp` opens through
an owner-only redirect file with `webbrowser` (its own `BROWSER`) and strips, saying why not in place of `said` where
no browser opens. The file holds the page's link, so a process of its own removes it ten seconds after it is written,
whenever `cad mcp` ends (`cad._viewer.browser_open`, as for `cad viewer`'s). Before it answers the host, it tells the session whether the page opened: the notification
`notifications/dev.texttocad/opened`, `{"url", "opened"}` (`cad._mcp.server.Server.notify`), and the viewer
then counts the page as open in the person's browser (`serve.Server.in_page`'s 30 seconds; its `page` op). The first
word on a page that session asked to open settles the ask, so a failed open records nothing and the next `cad_show`
opens the page again, and a word on any other page, from any client, is ignored. A client that declared no such
transport is given the URL in words, and nothing opens. Host differences stay at the boundary (law 19): `cad mcp`
translates host capabilities, the app page keeps its reads (a file a range at a time, its sync) short enough for the
host's tool-call slots, and the request handlers act on declared capabilities, never on a host's identity.
A card's `cad_sync` renews the lease on its served document's worker.

The viewer launcher (`cad viewer`) owns no reload watcher or process-reuse probe. It
starts the viewer or joins the one that runs, and asks it for its page: each file it names, a relative one read from the launch's
folder, is registered by its id (the id of its canonical path) and printed as its page, `/p/<id>`.
Development client reload remains a browser concern; Python changes take effect when the viewer service is
explicitly restarted (`cad stop`, then `cad viewer`). What the page knows by id is memory
only, and a file's id is derived again from its path after a restart.
