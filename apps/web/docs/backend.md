# Backend

The browser host talks to `cad_server.viewer`, the HTTP application hosted by the engine in the
`cad-server` Python distribution. Its source lives in
`packages/cad/src/cad_server/viewer/`; this app owns the React host and its build.
The wheel includes that build at `cad_server/_runtime/viewer`, beside the CAD app's one-file
page (`cad_server/_runtime/mcp`); the engine's snapshots are OCCT's and need no browser. Skills
invoke the installed distribution.

The HTTP layer uses Python's standard library and the distribution's Python floor.
It never imports the CAD kernel at module scope. Viewing renders existing files;
model source changes never trigger a rebuild. A STEP and an `.xbf` are documents
the engine serves (`cad.engine`, its daemon): the viewer asks the
engine to serve one; the page reads its routes directly, and the engine
reads, meshes and measures it in processes of its own.

## Launching

The engine serves every CAD file by absolute path on port 3245, or the port this
engine rolled to when another program held it (`cad server status` says which and why),
or the one `--port N` or `CAD_ENGINE_PORT` names. Run the installed CLI from anywhere:

```bash
cad viewer --host 127.0.0.1 --json
```

The equivalent Python entry point is `python -m cad_server.viewer`, using the
interpreter where the server is installed. The launcher serves the client bundled
with the server. To use a checkout's client, build it from the repository root and
select it explicitly:

```bash
npm run build:web
export CAD_VIEWER_DIST="$PWD/apps/web/dist"
cad viewer --host 127.0.0.1 --json
```

`--dist <directory>` is the command-line equivalent of `CAD_VIEWER_DIST`.
Repository setup and editable-install instructions live in
`CONTRIBUTING.md`.

The launcher connects to this installation's engine, starting it if needed, and
exits after printing or opening its page's URL: `/<id>` for each FILE it names (an on-disk CAD
file it registers by the id of its canonical path, or a document id the engine holds), else the
home, `/`. `--json` prints the launch record without opening a browser. An explicit host or port
must match a running engine. There is one page per engine and no page session: each launch's
folder becomes the folder the home shows, replacing the last. Always use the printed URL,
including its token query; the browser is given a same-site HTTP-only cookie for it, and the link
stays in the address, which the page gives one where it has none (`GET /api/v1/local/link`). The
link is the same text at every launch until the token is rotated.

`cad server stop` stops the whole engine, including its workers and
MCP sessions. Closing a page, a Vite process or a host's stdio shim does not stop it.
Python source edits require restarting your own test engine. There is no viewer
server process, source re-exec, detached launch log or per-port shutdown route.

## Development

After the root workspace dependencies and shared packages are built, invoke
Vite from the folder the home should show, outside `apps/web`:

```bash
cd <a folder of models>
VIEWER_PYTHON=<checkout>/.venv/bin/python \
  npm --prefix <checkout>/apps/web run dev -- --host 127.0.0.1
```

The launch's folder is the first of `INIT_CWD` and the process working
directory that is outside `apps/web`; otherwise Vite launches in `<checkout>/apps`. npm preserves its
invocation directory in `INIT_CWD`, so the command above chooses that folder
while `--prefix` locates the app. The folder is `serverInfo.start`: a launch's relative files
are read from it, and it bounds nothing.

Vite serves the client from source with HMR. It spawns
`python -m cad_server.viewer --api-only --json` (a launch) and proxies the engine's API, `/api`, to that
authenticated engine. `VIEWER_PYTHON` selects its interpreter; the
default is `python3`. `VIEWER_BACKEND_URL` attaches to a backend you started
separately, with its token in `CAD_ENGINE_TOKEN` (outside `VIEWER_`, the prefix Vite
hands to the page). The app needs no production build in this mode, but shared package
imports still resolve to their compiled `dist/` exports.

Vite defaults to port 5173 and refuses to roll to another port; pass `--port`
when needed. The API-only launch needs no built client; the engine is shared, and its page
serves whatever client it has. See the [app README](../README.md) for the
complete development and launcher contract.

## Files by absolute path

There is no served directory. The page addresses each document by its id (`/<id>`); every
request's `?path=` — and every path in a request body — names a file by its absolute path (`/models/a.step`; on Windows `C:/models/a.step`
or `C:\models\a.step`), anywhere on the machine; a relative one is a 400
(`cad_server.viewer.backend`). Nothing is refused for where it is: no root, no
containment, and no rule about hidden folders on the way to a named file. A
UNC path (`\\host\share\a.step`) is refused, because any web page can make the
browser send a GET, and a GET must never send the machine to the network.

A view shows one file and browses from that file's folder, one folder at a
time, so nothing walks a tree to show it. `GET /api/v1/documents?path=<abs>` is
that file's envelope (below), its row (`scanner.catalog_entry`) its `entry` — `file` is its absolute path with
`/` separators, `url` where its bytes are served, `id` its document's id (the id of its
canonical path, so a symlink and its target, or two case spellings, are one row) — or no row
for a file that is not a CAD file, is gone, or has a hidden name (no envelope); with an empty
`path`, none. A file asked for is registered by its id. `GET /api/v1/documents/<uuid>` is the envelope
of the document of that id: a file registered (by a launch or a row), in the library, or in a project's folder;
else a model the engine holds (`file` is its id, `name` its function, `sourcePath` null: it has no file to
browse); else a 404 whose `error` is the engine's words for why (`no document <id> is held`) and whose `hint` says
what to do. A script is never a row. An
envelope says what the document is: `id`, `kind` (`xbf` for a model the engine holds and for its `.xbf`
opened from disk, else a file's by its extension: `step`, `stl`, `glb`, `3mf`, `dxf`, `urdf`, `srdf`, `kicad_pcb`, `kicad_sch`), `name`, `version`, `state` (a model's,
the engine's: `live`, `held`, `building`, `failed`; a file's `live`), `source` (a model's script and
function, a file's path), `producers`, `api` (where its kind's reads are,
`/api/v1/documents/<kind>/<id>`), `exports` (the formats its Export offers), and for a document
the engine serves, `held` (whether the engine holds its read now, asked without starting one). A row is computed from the file when it is asked for. It also carries `revision`, a digest of its entries that moves whenever
anything a client would see in them does: a host that cannot afford to read the
catalog on a timer (the CAD app relays every request through its host's few
shared slots) compares the revision it is told with the client's
`catalogRevision`, and reads the catalog again only when they differ.

Every format's row is its file's: `kind` (its extension), `url`, `hash` and
`bytes`, and an SRDF's paired URDF. A STEP's and an `.xbf`'s say no more than that:
they are drawn from what the engine serves of them (below), and their rows
are what a view watches for a change of the file. A row's digest is the file's
sha256, computed once per version of the file (its mtime and size). Reading a
file to hash it never holds up its deletion: the catalog opens models with delete
sharing on Windows, and a model that vanishes mid-read gets an empty hash on that
request and has no row on the next.

Nothing browses the disk but a project's folder (`cad_server.viewer.projects`). A project is a folder a person
opened as one -- `POST /api/v1/projects` with `{"path"}` (Import's Folder on the home, a standalone document's Import
its folder as a project), or `cad viewer <folder>` -- kept in the library in the state folder (its id derived from the
folder's canonical path); nothing is written to the folder. A folder inside a project is that project (`made:
false`): projects do not nest by accident. The home folder, a folder above it and a disk's root are no project (a 400
saying what to open instead); a path that is not a folder is a 404, one that is not absolute a 400. A document is in
the nearest project above it: a file by its path as reached (one in a linked folder inside a project's is that
project's, as one stored there is), a model by its `.xbf`. A project's page reads one folder of it at a time
(`GET /api/v1/projects/<id>?path=`): its subfolders that hold a CAD file somewhere below (hidden and build folders
never), then the CAD files directly in it, each a row as the library's; with `q`, every CAD file below that folder
whose path below it holds every word, the walk bounded at 1000 files, depth 24 or 1.5 s (`truncated`). Each file
answered is known by its id from then on.

`/api/v1/local/files` (and a file document's `source`) sends only CAD files, and never a file whose own name is hidden:
a model script, a config, a `.json` beside a model or a key is a 404 whatever path names
it. It and the engine's document routes serve files as data, never as pages: each
response carries `x-content-type-options: nosniff`
and `content-security-policy: default-src 'none'; sandbox`, so a file opened
straight in the browser (a robot description's XML can carry an XHTML
`<script>`) runs no script and has an origin of its own. The renderers fetch the
bytes, which neither header affects. No `Access-Control-*` header is ever
served to a page by its cookie or a link in its URL, so another site can make the
browser send a request but never read the answer. The one exception is the
engine's, before any route: a request carrying a link as its `Authorization`
Bearer (a CAD card reading the engine directly, `apps/mcp`), and its preflight,
are answered for the origin that sent them, with no credentials
(`cad_server.viewer.engine_app.EngineApp.preflight`).

## Engine documents: a STEP and an `.xbf`

A STEP (`.step`, `.stp`) and an `.xbf` open in the engine document renderer
(`@cad/ui`'s `renderers/xbf`), drawn from what the engine serves
of them (`cad_server.viewer.documents`). `POST /api/v1/documents` with `{"path": <abs>}` (or
`{"id"}`) acquires the file, or the document of that id as the engine holds it (never built), in
the already-running engine and answers `201 {id, kind, api}`, where `api` is
`/api/v1/documents/<kind>/<id>` on this same origin. The page never asks the engine for its reading of a kernel
document: it reads the file's own bytes (`<api>/source`) and their version (`/api/v1/documents/<id>/version`) and
derives everything it draws in the page. The engine reads a file once and holds it for what it does itself (its
exports, snapshots, `cad inspect`). XBF and STEP reads run in child processes; their kernel objects never
enter the HTTP process. A request waits at most two seconds before returning
`202 {"id", "kind", "api", "state": "reading", "retryMs": 0, "building"}` with `Retry-After`. The
envelope's `held` answers whether the engine holds it, without starting a read; the home
pictures a STEP only when it is held.

A kernel document's routes (`/api/v1/documents/<kind>/<id>/source`, and a model's `parameters` and `preview`),
`/api/v1/look` and its `environment` (which no page reads: a page draws in the look its build holds), and
`/api/v1/documents/<id>/version` dispatch directly to the engine's own reads, in process: the file's bytes, the
look, its environment image and the version wait. There is no network relay or separate viewer port.
The web page uses bounded version waits; the MCP page asks with `wait=0` so a
version check occupies no host call slot while waiting for an edit. The same
router handles reads tunneled through `cad_http`, in process. Document buffers
and routes retain the raw-file response headers and engine authentication.
The wire format is the engine's **Wire format** page
(`packages/cad/src/cad_server/engine/docs/wire-format.md`).

The browser host constructs a `CadClient` from `@cad/core/client` and
injects it into the viewer renderers. Catalog subscriptions share the client's
two-second poll and stop when its last subscriber leaves. The client's
`engineDocument(file)` answers the document's source (`CadEngineDocument`): its bytes' `read` and its next version's
`next`, each made at the document's API URL on the client's origin with the client's fetch (the CAD app's goes over
its tunnel).

## HTTP routes

Everything a page calls is under `/api/v1` (the pages themselves are `/`, `/<id>` and the CAD app's
module `/app`). Every refusal is JSON, `{"error", "hint"}` (what is wrong, and what to do), with its
status: an unknown route, kind or id is a 404 (never the page), a route asked with a method it does
not take a 405 naming the ones it does (`Allow`), a body over its route's limit a 413. A route on a
document of another kind is a 404 naming the right one (`"<id> is a step"`).

| Route | Purpose |
|---|---|
| `GET /api/v1/server` | Server identity: `app` (`cad-viewer`), `release` (the release the engine runs), `identityToken`, `platform` (which file manager Reveal opens), `user`, `home` (the person's home folder: a page says a path in it from `~`, and it is no project), `start` (the folder of the most recent launch, which its relative files and folders are read from), `pick` (whether the home offers Import: the machine has a chooser), `reveal` (whether the file menus offer Reveal: the machine has a file manager to open, false on a Linux without `xdg-open` or a session's bus), `pickAny` (whether one chooser there takes a file or a folder, a Mac's: the home's Import is then one button), `port`, `pid`; `instance`, a random token of this start of the engine (a page that reconnects to another reloads); `kinds` (`reads`, the document kinds, and `exports`, each kind's formats); and `cadUpdate`, what the update button shows (`auto_update.button`): null where cad cannot update itself (no global install, `CAD_UPDATE_CHECK=0`), else `{version, latest, state}` -- `latest` the newer release of its own major the feed names, or null; `state` `idle`, `ready` (a release is installed beside this one and only the server's restart onto it is left: `ready` names it), `waiting` (a person's update waits for the work in flight), `working` (an attempt underway: its `at`, `asked`) or `failed` (its `at`, `cause`, `said`, `installer`, `log` -- the update's log on this computer, where there is one -- and `dismissed` once the person put it away); and `cadNotices`, the project's notices for this cad (`cad_server/notices.py`), `[{id, text, url?}]`, `[]` where there is none, each shown as the alert card until dismissed in this browser. |
| `GET`/`PUT /api/v1/settings` | The person's settings, one for every CAD view: `{language: {locale}, telemetry: {share, reason, policy}}` (`cad_server/language.py`; whether usage stats are sent, and why: nothing asks). PUT takes part of it, `{language: {locale}}` (null is Automatic), `{telemetry: {share}}` (the app menu's toggle; `saved` says whether it was kept), and answers the whole; it takes what GET answers, the read-only `reason` and `policy` ignored, so a page puts back what it read with one value changed. `telemetry` is null on a server that keeps no usage stats. |
| `GET /api/v1/look`, `/api/v1/look/environment` | The look the regular display modes are drawn in, and its Radiance image (a page draws by its build's own copy of both). |
| `GET /api/v1/documents` | The library every CAD view shares, `{documents}`, one row a file: pinned first, then by last activity; each row with `opened` (when a page last opened it) and `updated` (the file's time on disk), its document's `id`, `kind` and `api`, `record` (always `file`), `thumbnail` (its picture's token, null with none for the file as it is) and `parts`, and the id of the project it is in (`project`, null for a standalone one). `?kind=`, `?q=` (in its name or path), `?limit=`; `?path=<abs>` one file's envelope (above). `GET /api/v1/documents/<kind>` is that kind's rows. |
| `POST /api/v1/documents` | `{path}` (or `{id}`): a file opened as a document (above). |
| `PATCH /api/v1/documents` | `{action, path, png?}`, `path` a file's absolute path or a document's id: `open` (a CAD file on screen, counted for analytics), `pin`, `unpin` (the home's Star and Unstar), `remove` (the file's library entry forgotten, the file untouched; no page sends it now), `thumbnail` (the picture of the file on screen); answers the library as it now is. |
| `GET /api/v1/documents/<id>` | The document's envelope (above), or a 404 saying why, with the `path` of the file the id was where the server knows it (one it was named, or its library entry's): the page says that file is not there, and an id with none is not known. Its row (`entry`) says the project it is in, `{id, name, root, folder}` or null (`project`, `folder` the folder the document is in below the project's root), so its digest moves when the project does. |
| `GET /api/v1/projects` | The projects, `{projects}`, the latest activity first (when each was last opened as one, or a file of it opened): each `{id, name, root, created, opened, missing}`. |
| `POST /api/v1/projects` | `{path}`, a folder's absolute path, opened as a project: `201 {project, made: true}`, or `200 {project, made: false}` with the project it already is or is inside. 400 for the home folder, one above it or a disk's root; 404 for no folder. |
| `GET /api/v1/projects/<id>` | One folder of a project, `?path=` below its root (none: its top): `{project, path, folders, documents, truncated}`, its subfolders with a CAD file below (`{name, path}`) and the CAD files in it; with `?q=`, every CAD file below that folder holding the words, and no folders. 404 for no such project or folder, 400 for a path outside it. |
| `DELETE /api/v1/projects/<id>` | The project forgotten, nothing in its folder; its documents are standalone again. Answers the projects as they now are. |
| `GET /api/v1/documents/<id>/version` | Its version, waited on (`?after=&wait=&progress=`): the engine's version wait. |
| `GET /api/v1/documents/<id>/thumbnail` | Its picture, of the file as it now is, or a 404 (`?v=` the row's `thumbnail`, which the page sends to keep an older one out of a cache). |
| `POST /api/v1/documents/<id>/exports` | An export of it (below). |
| `GET /api/v1/documents/<kind>/<id>/...` | Its kind's reads: a model's, an `.xbf`'s and a STEP's `structure`, `parts/<key>` (and `faces\|edges\|vertices/<ordinal>`, `groups`, `volume`), `measure`, `kinematics`, `POST pose`, `POST mesh`; a KiCad board's and a schematic's `project` (the files of its project the page reads, each its `source?name=`, which the page's KiCad reader plots: `cad_server.viewer.kicad_project`; the payload is `@cad/core`'s `docs/plot-payload.md`) and a board's `models`; a robot description's `project` (the robot's files the page reads, each its `source?name=`, which the page resolves itself: `cad_server.viewer.robot_files`, `@cad/core`'s `client/robotDocument.js`); and every file's `source`, its bytes. |
| `GET /api/v1/local/files?path=...` | A CAD file's bytes, by its absolute path (a file a model's file names beside it). |
| `GET /api/v1/local/folder?path=...[&q=...]` | One folder's subfolders and CAD files; with `q`, the CAD files under it whose path holds `q`, bounded (`cad_server.viewer.folders`). The explorer's, which projects replaced: no view reads it, and v1 keeps every route it has. |
| `POST /api/v1/local/reveal` | `{path}`: show a file in the desktop's file manager; 404 for a file that is not there, 501 where the machine has no file manager to open (`reveal` in `/api/v1/server`). |
| `POST /api/v1/local/pick` | Open the machine's own chooser (`cad_server._internal.picker`) and answer the file picked, `{path}` or `{cancelled: true}`; with `{folder: true, start?}`, a folder, the chooser opening in `start` (an absolute folder) where it is named; with `{any: true}`, where `pickAny` says the machine has one chooser of either (a Mac's open panel), whichever the person chose, `{path, folder}`: a folder as the folder chooser answers one, a file checked as the file chooser's is. `any` with `folder` is a 400, and so is `any` on a machine whose choosers take one or the other (Windows', Linux's). The home's Import offers it where the server's `pick` says there is one. |
| `POST /api/v1/local/clipboard` | A PNG onto this machine's clipboard: the web page's picture copy, which asks the browser for no permission. |
| `GET /api/v1/local/link` | `{link, expires}`: the link (the same text every call until the token is rotated) the page writes into its own address (`token=`), so the address copied into another browser on this machine opens the same page (`src/host/addressLink.js`). The page's alone: a CAD card's tunnel never reaches it. |
| `POST /api/v1/local/update` | The update button. `{}`: a person's update of cad, as `cad update` asks the engine (inside its major; it spends none of the automatic tries), answered `202` with `release`, `instance` and `cadUpdate` as `GET /api/v1/server` says them; refused `409` where cad cannot update itself (with `cause` and `said` where the reason is one, such as `no_installer`) or no engine serves the page. `{dismiss: at}`: the failure of the attempt begun at `at` put away for every page (`cadUpdate` says it `dismissed` from then on), answered `200` the same way. |
| `POST /api/v1/local/activity` | What the page did, for telemetry: `{touched: true}`, a person touched it; `{quickEdit: true}`, a Quick Edit went; `{controls: [{control, count, seconds}]}`, the view controls used (names from `cad_server.analytics.CONTROLS`); `{crash}`, the page crashed (core's `crashOf`: its type and frames, checked again by the server, never a message). Its body may run to 16 KiB. |
| `GET /app` | The CAD app's module (`app.js`), which the shell a host keeps loads (`cad_server.mcp.ui`); 404 with none built. |

Every request that changes something (POST, PUT, PATCH, DELETE) must send `x-cad-viewer: 1`.
The custom header forces a browser preflight for cross-origin requests, and the engine answers that preflight only when it asks for
`authorization` among the card's headers; the request it clears must then carry a link as
its Bearer credential (above). When
bound to loopback, Host validation also refuses non-local names as a
DNS-rebinding defense. The trust model is documented in
`cad_server.viewer.http_app`; keep these gates intact.

The service serves local bytes and JSON; its host-native actions are the ones above (reveal,
clipboard, pick), and its one write to the person's machine is a browser download:
`POST /api/v1/documents/<id>/exports` `{requestId, epoch, source: {doc, revision}, format}` queues an
export (202) of the displayed document as its code built it -- the document of that id, which the
request's `source` must name (a mesh file by its path)
([the app README](../README.md#export-and-job-status)); `GET /api/v1/exports` is the session's
epoch, `GET /api/v1/exports/<job>` a job's state (`?after=&wait=`), and `GET /api/v1/exports/<job>/file`
the download, whose file goes once the browser has it whole or after ten minutes. CLI exports
remain outside this HTTP interface.

Backend tests live in `tests/python/packages/cad_server/viewer` and are run by
`scripts/test/test-python.sh`. The web app's `npm run test` covers its JavaScript
host only.

## A DXF

A 2D drawing is read in the PAGE, as a kernel document is: the server derives nothing of it. The page opens it
(`POST /api/v1/documents`, by its absolute path, as every file is: a relative ref, or anything that is not a CAD
file, is 400, and a missing file 404), reads its bytes at its kind's `source`
(`GET /api/v1/documents/dxf/<id>/source`, the version they are in `x-cad-version` and their `etag`, as a kernel
document's), and waits on its next version at the version route; the view core in the page draws them
(cad-occt's `vc_open_dxf` and `vc_drawing`, schema 4: `@cad/core`'s `lib/drawing2d/drawingDocument.js`). The
drawing's shape is cad-occt's to define (its `include/viewcore.h`): coordinates in modelspace, y up; `color: null`
the default pen; five primitive shapes and `text`, each string laid out by the core's own font metrics; and
`skipped`, what the drawing holds and does not draw. No route draws a drawing on the server: its `drawing` is a 404
naming the routes a DXF has.

`cad snapshot` draws a drawing by OCCT in the engine (`engine/render/drawing.py`), as the pane draws it: from above,
fitted, hairlines in their pens, on white paper (every snapshot is light).
