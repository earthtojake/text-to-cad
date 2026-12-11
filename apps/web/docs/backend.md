# Backend

The browser host talks to `cad._viewer`, the HTTP application hosted by the engine in the
`cad-server` Python distribution. Its source lives in
`packages/cad/src/cad/_viewer/`; this app owns the React host and its build.
The wheel includes that build at `cad/_static/viewer`, beside the CAD app's one-file
page (`cad/_static/mcp`); the engine's snapshots are OCCT's and need no browser. Skills
invoke the installed distribution.

The HTTP layer uses Python's standard library and the distribution's Python floor.
It never imports the CAD kernel at module scope. Viewing renders existing files;
model source changes never trigger a rebuild. A STEP and an `.xbf` are documents
the engine serves (`cad._engine`, its daemon): the viewer asks the
engine to serve one; the page reads its routes directly, and the engine
reads, meshes and measures it in processes of its own.

## Launching

The engine serves every CAD file by absolute path on port 3245, or the port this
engine rolled to when another program held it (`cad server status` says which and why),
or the one `--port N` or `CAD_VIEWER_PORT` names. Run the installed CLI from anywhere:

```bash
cad viewer --host 127.0.0.1 --json
```

The equivalent Python entry point is `python -m cad._viewer`, using the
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
exits after printing or opening its page's URL: `/p/<id>` for each FILE it names (an on-disk CAD
file it registers by the id of its canonical path, or a document id the engine holds), else the
home, `/`. `--json` prints the launch record without opening a browser. An explicit host or port
must match a running engine. There is one page per engine and no page session: each launch's
folder becomes the folder the home shows, replacing the last. Always use the printed URL,
including its token query; the browser is given a same-site HTTP-only cookie for it, and the link
stays in the address, which the page gives one where it has none (`GET /api/local/link`). The
link is the same text at every launch until the token is rotated.

`cad server stop` stops the whole engine, including its workers and
MCP sessions. Closing a page, a Vite process or a host's `cad mcp` does not stop it.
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
while `--prefix` locates the app. The folder is the launch's: a launch's relative files
are read from it, and it bounds nothing.

Vite serves the client from source with HMR. It spawns
`python -m cad._viewer --api-only --json` (a launch) and proxies the engine's API, `/api`, to that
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

There is no served directory. The page addresses each document by its id (`/p/<id>`); every
request's `?path=` — and every path in a request body — names a file by its absolute path (`/models/a.step`; on Windows `C:/models/a.step`
or `C:\models\a.step`), anywhere on the machine; a relative one is a 400
(`cad._viewer.backend`). Nothing is refused for where it is: no root, no
containment, and no rule about hidden folders on the way to a named file. A
UNC path (`\\host\share\a.step`) is refused, because any web page can make the
browser send a GET, and a GET must never send the machine to the network.

A view shows one document and browses from its file's folder, one folder at a time, so nothing walks a tree to show
it. A page names every document by its id, and asks for one by its file's absolute path only to learn that id:
`GET /api/documents?path=<abs>` is that file's document read (its `id`, the id of its canonical path, so a symlink and
its target, or two case spellings, are one document; its `kind`, `name`, `version`, `files`, what its type says a page may ask of it (`artifacts`, `exports`) and, as this
computer knows it, `local`: its path and the project it is in with the folder below the project's root), and `GET /api/documents/<id>` the read of the document of that id; a file
that is not a CAD file, is gone, or has a hidden name is a 404 in the engine's words, with the `path` of the file an
id was where the engine knows it. A script is never a document. The reads, a document's files and its next versions on
the event socket are the [wire format](../../../docs/design/wire-format.md)'s.

The home is the engine's too (`cad._viewer.home`): ONE read of a place (`GET /api/home?place=`: `recents`,
`starred`, `projects`, `project/<id>[/<path>]`; with `&q=` a search), each row the engine's (`{id, kind, name, path,
project, folder, gone, version, size, updated, opened, starred, picture, parts}`), with the projects, a project's
leading files (`recent`), whether it was listed only in part (`truncated`) and the place's `revision`, which the event
socket says again as it moves; and a change to what it shows (`POST /api/home`: star, unstar, opened). A row's
picture and a model's part count are the engine's own, drawn and counted as it serves a page the document; a KiCad
board's or schematic's picture, which the page's own reader draws, is the page's, kept by `picture`. A page
reads a place again only when its revision moves.

A file's version is its state on disk (its time and size), and a document's files each have one: a page reads a
file again only at a version it does not hold. Reading a file to hash it never holds up its deletion: the engine opens
models with delete sharing on Windows, and a model that vanishes mid-read is gone on the next read.

Nothing browses the disk but a project's folder (`cad._viewer.projects`). A project is a folder a person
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
(`GET /api/documents?path=<abs>`, or `/api/documents/<id>`: its id, kind, files and their versions, its
parameters where a live worker holds its build), then what it draws of it, which the viewer service has the
document's reader make and keeps (`GET /api/derived`: its structure, its parts' meshes, a part's element table at the
first pick in it); the page derives none of it, and reads the file's bytes (`GET /api/documents/<id>/file?name=`, its
version in `x-cad-version`) for nothing it draws. A model built from code is its `.xbf`, read the same
whether it is named by its id or its path. The engine reads a file once and holds it for what it does itself (its
exports, snapshots, `cad inspect`, a preview at other values). XBF and STEP reads run in child processes; their kernel
objects never enter the HTTP process.

The page hears a document's changes on one event socket a tab (`GET /api/events`, upgraded to a WebSocket: it says
what it watches, `{"watch": {"documents", "places"}, "cursor"}`, and is answered in batches), which it closes while the
tab is hidden and opens again with the cursor of its last answer when it is shown, so it misses nothing; the CAD app
hears the same events on its sync, once a second while the view is seen. A model's preview (`POST /api/documents/<id>/preview`) is a document of its own id, read by
the same two routes. The same router handles reads tunneled through `cad_http`, in process. Document buffers
and routes retain the raw-file response headers and engine authentication.
The wire format is the engine's **Wire format** page
(`docs/design/wire-format.md`).

The browser host constructs a `CadClient` from `@cad/core/client` with its event socket (`createEventSocket`) and
injects it into the viewer renderers; nothing is asked on a timer. The client's
`documents` open a document (`CadDocument`): its read, its files' bytes at their versions and, through the socket, its
changes, each made on the client's origin with the client's fetch (the CAD app's goes over its tunnel).

## HTTP routes

Everything a page of this release calls is under `/api` (the pages themselves are `/`, `/p/<id>` and the CAD app's
module `/app`; a page's `/<id>` of a release before that address is sent on to `/p/<id>`); its shapes are the [wire format](../../../docs/design/wire-format.md)'s. Every refusal is JSON, `{"error", "hint"}` (what is wrong,
and what to do), with its status: an unknown route or id is a 404 (never the page), a route asked with a method
it does not take a 405 naming the ones it does (`Allow`), a body over its route's limit a 413.

| Route | Purpose |
|---|---|
| `GET /api/documents?path=`, `GET /api/documents/<id>`, `GET /api/documents/<id>/file?name=` | A document's read, by its file's path or its id, and its files' bytes at their version (`x-cad-version`). |
| `POST /api/documents/<id>/preview` | A model at other values of its parameters, for this page. |
| `DELETE /api/documents/<id>` | The document deleted: its file removed from the disk, and what cad keeps of it forgotten. Only a file the home lists (403, `code` `not_listed`, for any other; 403 `undeletable` where the file cannot be removed); never a folder (a project is un-listed by `DELETE /api/projects/<id>`). The home's Delete asks it, once its dialog, which names the file where it really is, is answered. |
| `GET /api/documents/<id>/export?format=&version=` | The document as `cad export` writes it in `format`, of the file's version the page shows, made by its reader and kept; asked with `x-cad-viewer`. |
| `GET /api/derived?kind=&id=...&doc=&version=` | What the page draws of a kernel document and a DXF, made by the document's reader where the store lacks it. |
| `GET /api/documents/<id>/thumbnail?v=` | Its picture, of the file as it now is, or a 404 (`v` the row's `picture`, which keeps an older one out of a cache). |
| `GET /api/events` (a WebSocket) | The page's one socket of the engine's events: what it watches said in its messages, and its documents' versions, the home's places' revisions, the engine's facts and the settings answered, each as it changes, in batches with a cursor; a name it does not watch said in its first answer (`refused`). |
| `GET /api/home?place=&q=`, `POST /api/home` | The home's read of a place, and a change to what it shows (above). |
| `POST /api/projects`, `DELETE /api/projects/<id>` | A folder opened as a project (`201 {project, made: true}`, or `200` with the project it already is or is inside; 400 for the home folder, one above it or a disk's root), a project forgotten (nothing in its folder; its documents are standalone again). |
| `GET /api/server` | Who this engine is (`instance`, `identityToken`, `release`, `update`, `notices`, `platform`), the features it has here for who asks, as data (`features`: `computer` with `pick`, `pickAny`, `reveal` and `link`, `openIn`, `projects`, `previews`, `update`, `usage`, each named where it is there). What a document exports is its read's `exports`. |
| `GET`/`PUT /api/settings` | The person's settings, one for every CAD view: `{background: {mode}, community: {donate, discord}, grid: {show}, language: {locale}, navigation: {gizmo}, telemetry: {share, reason, policy}, whats_new: {seen, release}, notices: {dismissed}}` (`cad/_state/background.py`, the model area's Background, `system` by default (the app's theme), `light` or `dark`; `cad/_state/navigation.py`, the axis balls `axes` by default or the view cube `cube` in every 3D view's corner; `cad/_state/grid.py`, the floor grid, on by default; `community`, whether the navbar shows its Donate and Discord buttons, both by default). PUT takes part of it and answers the whole; it takes what GET answers, the read-only fields ignored. `telemetry` is null on an engine that keeps no usage stats. |
| `POST /api/local/reveal` | `{path}`: show a file in the desktop's file manager; 404 for a file that is not there, 501 where the machine has no file manager to open (`features.computer.reveal`) or it fails to open. |
| `POST /api/local/pick` | Open the machine's own chooser (`cad._viewer.picker`) and answer the file picked, `{path}` or `{cancelled: true}`; with `{folder: true, start?}`, a folder, the chooser opening in `start`; with `{any: true}`, either, where one chooser takes both (`features.computer.pickAny`), answered `{path, folder}`. |
| `GET /api/local/open-in?id=`, `POST /api/local/open` | The apps on this computer for a document's files, and one opened in an app or the OS's own handler. |
| `POST /api/local/clipboard` | A PNG onto this machine's clipboard: the web page's picture copy, which asks the browser for no permission; 501 where the machine has none it can put one on, and the page copies it with the browser's own clipboard. |
| `GET /api/local/link` | `{link, expires}`: the link (the same text every call until the token is rotated) the page writes into its own address (`token=`), so the address copied into another browser on this machine opens the same page (`src/host/addressLink.js`), and Copy link puts after a document's page. |
| `POST /api/local/update` | The update button. `{}`: a person's update of cad, as `cad update` asks the engine, answered `202` with the engine's facts as they are now (what the `engine` event says); `{dismiss: <at>}` puts a failed update's card away for every page, answered the same way. |
| `POST /api/local/activity` | What the page did, for telemetry, where the engine counts usage (`features.usage`): `{touched: true}`, `{quickEdit: true}`, `{controls: [{control, count, seconds}]}`. |
| `POST /api/local/browser/open` | The CAD app's alone, through its `cad_http` (no HTTP listener answers it): `{model}`, a document's page opened in the person's browser by the CAD app's server, where a launch carried a page. |
| `GET /api/look/environment` | The Radiance image of the regular display modes' look; the page holds its own copy and asks for none. |
| `GET /api/feedback` | What the service adds to a report, which the feedback dialog shows before it is sent: `{source, version?, platform?, app?}`. |
| `POST /api/feedback` | Send feedback: the feedback dialog's report, `{kind, message, email?, language?, alert?, screenshots?, include_context}` (`kind` `bug`, `idea` or `other`; `message` may be left out where an `alert` is given; a bug's `alert` the error card, its paths written as the file's name; `screenshots` up to three `{type, data}`, PNG, JPEG or WebP in base64, which the dialog keeps to 4 MiB together), forwarded to the API with the service's `source` (`viewer`; `app` for the CAD app's page) and, unless `include_context` is false, its release, platform and agent app. Answers what the API answered (`201 {id}`, or `400`, `413`, `429` with `Retry-After`, `503` and `{error}`), or `502 {error: "unreachable"}`. Its body may run to 5,933,440 bytes, what one request on AWS can carry less its wrapping and what the service adds (`cad/_service/feedback.py`), a screenshot to 4,376,352 bytes decoded; `413` past either, in the service's words. |
| `GET /app` | The CAD app's module (`app.js`), which the shell a host keeps loads (`cad._mcp.ui`); 404 with none built. |

The API has no version number: the page, the CAD app and the engine ship together, and it changes with them. One
route outside it stays at an earlier release's address, `GET /api/v1/server`, the hand-over: a page of an earlier
release, open while cad updated, reads it (`{release, instance, identityToken}`, nothing else) to reload into this
release's page. No page of this release reads it, and nothing else answers under `/api/v1`.

Every request that changes something (POST, PUT, PATCH, DELETE) must send `x-cad-viewer: 1`.
The custom header forces a browser preflight for cross-origin requests, which no route answers. When
bound to loopback, Host validation also refuses non-local names as a
DNS-rebinding defense. The trust model is documented in
`cad._viewer.http_app`; keep these gates intact.

The service serves local bytes and JSON; its host-native actions are the ones above (reveal,
clipboard, pick). Its exports are what `cad export` writes of a document, made by the document's reader and kept
(`GET /api/documents/<id>/export`, [the app README](../README.md#export)); `cad export` writes the rest.

Backend tests live in `tests/python/packages/cad/viewer` and are run by
`scripts/test/test-python.sh`. The web app's `npm run test` covers its JavaScript
host only.

## A DXF

A 2D drawing is drawn in the PAGE from what the viewer service makes of it, as a kernel document is. The page reads
it (`GET /api/documents?path=`, by its absolute path, as every file is: a relative ref, or anything that is not a CAD
file, is 400, and a missing file 404), then its drawing (`GET /api/derived`, kind `drawing`, by its file's version
and stem: drawn by libcad's `cad_open_dxf` and `cad_drawing`, schema 4, in a process of its own, and kept, as a
kernel document's pieces are; `@cad/core`'s `lib/drawing2d/drawingDocument.js`), and follows its next version on the
event socket; it never reads the file's bytes. The drawing's shape is libcad's to define (its `include/libcad.h`):
coordinates in modelspace, y up; `color: null` the default pen; five primitive shapes and `text`, each string laid
out by the core's own font metrics; and `skipped`, what the drawing holds and does not draw. A document's `drawing`
route is a 404 naming the routes a DXF has.

## A KiCad board and schematic

A board or a schematic is plotted in the PAGE, from its project's files: no route plots one. The page reads its
document as every file's (`GET /api/documents?path=`): its files are the board and the `.kicad_pro` beside it, or the
schematic's sheet, its project file and every other sheet its hierarchy names (`cad._viewer.kicad_project`),
each by its path from the document's folder; it reads each (`GET /api/documents/<id>/file?name=`, its version in
`x-cad-version`), a file it read before at its version from the page's memory, and the page's KiCad reader plots them
(`@cad/core`'s `lib/kicad/kicadDocument.js`; the payload is its `docs/plot-payload.md`). A save of any of them is the
document's next version on the event socket, which the page plots again. It has no Export in the page: `cad export`
writes KiCad's files of it.

`cad snapshot` draws a drawing in software in the engine (`_engine/render/drawing.py`), as the pane draws it: from above,
fitted, hairlines in their pens, on white paper (every snapshot is light).
