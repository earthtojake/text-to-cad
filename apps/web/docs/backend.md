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
stays in the address, which the page gives one where it has none (`GET /api/local/link`). The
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
while `--prefix` locates the app. The folder is `GET /api/server`'s `start`: a launch's relative files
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

A view shows one document and browses from its file's folder, one folder at a time, so nothing walks a tree to show
it. A page names every document by its id, and asks for one by its file's absolute path only to learn that id:
`GET /api/documents?path=<abs>` is that file's document read (its `id`, the id of its canonical path, so a symlink and
its target, or two case spellings, are one document; its `kind`, `name`, `version`, `files`, `exports` and, as this
computer knows it, `local`: its path, the project it is in with the folder below the project's root, a model's
producers and whether its source is there), and `GET /api/documents/<id>` the read of the document of that id; a file
that is not a CAD file, is gone, or has a hidden name is a 404 in the engine's words, with the `path` of the file an
id was where the engine knows it. A script is never a document. The reads, a document's files and its next versions on
the event stream are the [wire format](../../../packages/cad/src/cad_server/engine/docs/wire-format.md)'s.

The home is the engine's too (`cad_server.viewer.home`): ONE read of a place (`GET /api/home?place=`: `recents`,
`starred`, `projects`, `project/<id>[/<path>]`; with `&q=` a search), each row the engine's (`{id, kind, name, path,
project, folder, gone, version, size, updated, opened, starred, picture, parts}`), with the projects, a project's
leading files (`recent`), whether it was listed only in part (`truncated`) and the place's `revision`, which the event
stream says again as it moves; and a change to what it shows (`POST /api/home`: star, unstar, opened, a
picture kept, a model's part count). A page reads a place again only when its revision moves.

A file's version is its state on disk (its time and size), and a document's files each have one: a page reads a
file again only at a version it does not hold. Reading a file to hash it never holds up its deletion: the engine opens
models with delete sharing on Windows, and a model that vanishes mid-read is gone on the next read.

Nothing browses the disk but a project's folder (`cad_server.viewer.projects`). A project is a folder a person
opened as one -- `POST /api/projects` with `{"path"}` (Import's Folder on the home, a standalone document's Import
its folder as a project), or `cad viewer <folder>` -- kept in the library in the state folder (its id derived from the
folder's canonical path); nothing is written to the folder. A folder inside a project is that project (`made:
false`): projects do not nest by accident. The home folder, a folder above it and a disk's root are no project (a 400
saying what to open instead); a path that is not a folder is a 404, one that is not absolute a 400. A document is in
the nearest project above it: a file by its path as reached (one in a linked folder inside a project's is that
project's, as one stored there is), a model by its `.xbf`. A project's page reads one folder of it at a time
(`GET /api/home?place=project/<id>/<path>`): its subfolders that hold a CAD file somewhere below (hidden and build folders
never), then the CAD files directly in it, each a row as the library's; with `q`, every CAD file below that folder
whose path below it holds every word, the walk bounded at 1000 files, depth 24 or 1.5 s (`truncated`). Each file
answered is known by its id from then on.

A document's files send only CAD files, and never a file whose own name is hidden:
a model script, a config, a `.json` beside a model or a key is a 404 whatever path names
it. It and the engine's document routes serve files as data, never as pages: each
response carries `x-content-type-options: nosniff`
and `content-security-policy: default-src 'none'; sandbox`, so a file opened
straight in the browser (a robot description's XML can carry an XHTML
`<script>`) runs no script and has an origin of its own. The renderers fetch the
bytes, which neither header affects. No `Access-Control-*` header is ever
served, so another site can make the browser send a request but never read the
answer.

## Engine documents: a STEP and an `.xbf`

A STEP (`.step`, `.stp`) and an `.xbf` open in the engine document renderer
(`@cad/ui`'s `renderers/xbf`), read by the page from their files. The page reads the document
(`GET /api/documents?path=<abs>`, or `/api/documents/<id>`: its id, kind, files and their versions, its build, its
parameters where a live worker holds its build, its exports), then its file's bytes
(`GET /api/documents/<id>/file?name=`, its version in `x-cad-version`), and derives everything it draws in the page:
the engine is never asked for its reading of a kernel document. A model built from code is its `.xbf`, read the same
whether it is named by its id or its path. The engine reads a file once and holds it for what it does itself (its
exports, snapshots, `cad inspect`, a preview at other values). XBF and STEP reads run in child processes; their kernel
objects never enter the HTTP process.

The page hears a document's changes on one event stream a tab (`GET /api/events?doc=<id>&home=<place>&export=<job>`),
which it closes while the tab is hidden and opens again, a resync, when it is shown; the CAD app hears the same events
on its once-a-second sync. A model's preview (`POST /api/documents/<id>/preview`) is a document of its own id, read by
the same two routes. The same router handles reads tunneled through `cad_http`, in process. Document buffers
and routes retain the raw-file response headers and engine authentication.
The wire format is the engine's **Wire format** page
(`packages/cad/src/cad_server/engine/docs/wire-format.md`).

The browser host constructs a `CadClient` from `@cad/core/client` with its event stream (`createEventStream`) and
injects it into the viewer renderers; nothing is asked on a timer. The client's
`documents` open a document (`CadDocument`): its read, its files' bytes at their versions and, through the stream, its
changes, each made on the client's origin with the client's fetch (the CAD app's goes over its tunnel).

## HTTP routes

Everything a page of this release calls is under `/api` (the pages themselves are `/`, `/<id>` and the CAD app's
module `/app`); its shapes are the [wire format](../../../packages/cad/src/cad_server/engine/docs/wire-format.md)'s. Every refusal is JSON, `{"error", "hint"}` (what is wrong,
and what to do), with its status: an unknown route or id is a 404 (never the page), a route asked with a method
it does not take a 405 naming the ones it does (`Allow`), a body over its route's limit a 413.

| Route | Purpose |
|---|---|
| `GET /api/documents?path=`, `GET /api/documents/<id>`, `GET /api/documents/<id>/file?name=` | A document's read, by its file's path or its id, and its files' bytes at their version (`x-cad-version`). |
| `POST /api/documents/<id>/preview`, `POST /api/documents/<id>/exports` | A model at other values of its parameters, for this page; an export of the document (below). |
| `GET /api/documents/<id>/thumbnail?v=` | Its picture, of the file as it now is, or a 404 (`v` the row's `picture`, which keeps an older one out of a cache). |
| `GET /api/events?doc=&home=&export=` | The page's one stream of the engine's events: its documents' versions and builds, the home's places' revisions, its export jobs, the engine's facts and the settings, each as it changes; a name it does not watch said among its first events (`refused`). |
| `GET /api/home?place=&q=`, `POST /api/home` | The home's read of a place, and a change to what it shows (above). |
| `POST /api/projects`, `DELETE /api/projects/<id>` | A folder opened as a project (`201 {project, made: true}`, or `200` with the project it already is or is inside; 400 for the home folder, one above it or a disk's root), a project forgotten (nothing in its folder; its documents are standalone again). |
| `GET /api/server` | Who this engine is (`instance`, `identityToken`, `release`, `update`, `notices`, `platform`, `home`, `start`), what it does here for who asks, as data (`capabilities`: `pick`, `pickAny`, `reveal`, `link`, `activity`). What a document exports is its read's `exports`. |
| `GET`/`PUT /api/settings` | The person's settings, one for every CAD view: `{background: {mode}, grid: {show}, language: {locale}, navigation: {gizmo}, telemetry: {share, reason, policy}, whats_new: {seen, release}, notices: {dismissed}}` (`cad_server/background.py`, the model area's Background, `system` by default (the app's theme), `light` or `dark`; `cad_server/navigation.py`, the axis balls `axes` by default or the view cube `cube` in every 3D view's corner; `cad_server/grid.py`, the floor grid, on by default). PUT takes part of it and answers the whole; it takes what GET answers, the read-only fields ignored. `telemetry` is null on an engine that keeps no usage stats. |
| `GET /api/exports`, `GET /api/exports/<job>`, `GET /api/exports/<job>/file` | The session's epoch, a job's state, the download (below). |
| `POST /api/local/reveal` | `{path}`: show a file in the desktop's file manager; 404 for a file that is not there, 501 where the machine has no file manager to open (`capabilities.reveal`). |
| `POST /api/local/pick` | Open the machine's own chooser (`cad_server._internal.picker`) and answer the file picked, `{path}` or `{cancelled: true}`; with `{folder: true, start?}`, a folder, the chooser opening in `start`; with `{any: true}`, either, where one chooser takes both (`capabilities.pickAny`), answered `{path, folder}`. |
| `GET /api/local/open-in?id=`, `POST /api/local/open` | The apps on this computer for a document's files, and one opened in an app or the OS's own handler. |
| `POST /api/local/clipboard` | A PNG onto this machine's clipboard: the web page's picture copy, which asks the browser for no permission. |
| `GET /api/local/link` | `{link, expires}`: the link (the same text every call until the token is rotated) the page writes into its own address (`token=`), so the address copied into another browser on this machine opens the same page (`src/host/addressLink.js`), and Copy link puts after a document's page. |
| `POST /api/local/update` | The update button. `{}`: a person's update of cad, as `cad update` asks the engine, answered `202` with the engine's facts as they are now (what the `engine` event says); `{dismiss: <at>}` puts a failed update's card away for every page, answered the same way. |
| `POST /api/local/activity` | What the page did, for telemetry, where the engine counts usage (`capabilities.activity`): `{touched: true}`, `{quickEdit: true}`, `{controls: [{control, count, seconds}]}`. |
| `POST /api/local/browser/open` | The CAD app's alone, through its `cad_http` (no HTTP listener answers it): `{model}`, a document's page opened in the person's browser by the CAD app's server, where a launch carried a page. |
| `GET /api/look/environment` | The Radiance image of the regular display modes' look; the page holds its own copy and asks for none. |
| `GET /app` | The CAD app's module (`app.js`), which the shell a host keeps loads (`cad_server.mcp.ui`); 404 with none built. |

The API has no version number: the page, the CAD app and the engine ship together, and it changes with them. One
route outside it stays at an earlier release's address, `GET /api/v1/server`, the hand-over: a page of an earlier
release, open while cad updated, reads it (`{release, instance, identityToken}`, nothing else) to reload into this
release's page. No page of this release reads it, and nothing else answers under `/api/v1`.

Every request that changes something (POST, PUT, PATCH, DELETE) must send `x-cad-viewer: 1`.
The custom header forces a browser preflight for cross-origin requests, which no route answers. When
bound to loopback, Host validation also refuses non-local names as a
DNS-rebinding defense. The trust model is documented in
`cad_server.viewer.http_app`; keep these gates intact.

The service serves local bytes and JSON; its host-native actions are the ones above (reveal,
clipboard, pick), and its one write to the person's machine is a browser download:
`POST /api/documents/<id>/exports` `{requestId, epoch, source: {doc, revision}, format}` queues an
export (202) of the displayed document as its code built it -- the document of that id, which the
request's `source` must name (a mesh file by its path)
([the app README](../README.md#export-and-job-status)); `GET /api/exports` is the session's
epoch, `GET /api/exports/<job>` a job's state (heard on the event stream), and `GET /api/exports/<job>/file`
the download, whose file goes once the browser has it whole or after ten minutes. CLI exports
remain outside this HTTP interface.

Backend tests live in `tests/python/packages/cad_server/viewer` and are run by
`scripts/test/test-python.sh`. The web app's `npm run test` covers its JavaScript
host only.

## A DXF

A 2D drawing is read in the PAGE, as a kernel document is: the server derives nothing of it. The page reads it
(`GET /api/documents?path=`, by its absolute path, as every file is: a relative ref, or anything that is not a CAD
file, is 400, and a missing file 404), reads its bytes
(`GET /api/documents/<id>/file?name=`, the version they are in `x-cad-version` and their `etag`, as a kernel
document's), and follows its next version on the event stream; the view core in the page draws them
(cad-occt's `vc_open_dxf` and `vc_drawing`, schema 4: `@cad/core`'s `lib/drawing2d/drawingDocument.js`). The
drawing's shape is cad-occt's to define (its `include/viewcore.h`): coordinates in modelspace, y up; `color: null`
the default pen; five primitive shapes and `text`, each string laid out by the core's own font metrics; and
`skipped`, what the drawing holds and does not draw. No route draws a drawing on the server: its `drawing` is a 404
naming the routes a DXF has.

## A KiCad board and schematic

A board or a schematic is plotted in the PAGE, from its project's files: no route plots one. The page reads its
document as every file's (`GET /api/documents?path=`): its files are the board and the `.kicad_pro` beside it, or the
schematic's sheet, its project file and every other sheet its hierarchy names (`cad_server.viewer.kicad_project`),
each by its path from the document's folder; it reads each (`GET /api/documents/<id>/file?name=`, its version in
`x-cad-version`), a file it read before at its version from the page's memory, and the page's KiCad reader plots them
(`@cad/core`'s `lib/kicad/kicadDocument.js`; the payload is its `docs/plot-payload.md`). A save of any of them is the
document's next version on the event stream, which the page plots again. Its Export is the document's
(`POST /api/documents/<id>/exports`: KiCad's files of it).

`cad snapshot` draws a drawing in software in the engine (`engine/render/drawing.py`), as the pane draws it: from above,
fitted, hairlines in their pens, on white paper (every snapshot is light).
