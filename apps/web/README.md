# Viewer

A local-filesystem CAD review app. This directory is the React CLIENT; the
backend is the installation's engine, hosting the `cad._viewer` HTTP app.
The built client ships inside the same wheel. `cad viewer [FILE ...]` opens the
engine's one page and exits; a FILE that is a folder is opened as a project, on the home. The page addresses every
document by path, `/<uuid>`: a model's id, or a file's id once a launcher (or the page itself) registers it, derived
from the file's canonical path. `/` is the home, and each place on it has its own address: `/` Recents,
`/?view=pinned` Starred, `/?project=<id>` a project's page. Python scripts are never documents. The same client also
shows a shared document with no engine behind it, from the share service that serves it ([A shared
document](#a-shared-document)), and a hosted service's home, document or share ([A hosted document](#a-hosted-document)): its
files read in the page, a model's, an `.xbf`'s or a STEP's file by the view core.

This app is the browser host of `@cad/ui/file-viewer`, not the owner of
the shared CAD interface.

**Owns:** URL selection (`/p/<id>`, and the home's places: `src/client/workbench/fileParam.js`), browser history, every
target's address and Open in new tab (`src/host/newTab.js`), document title/appearance, browser
persistence, the file menu's reveal route, and the links Settings and the panel's foot show.
`src/App.tsx` composes an explicit `ViewerHost` and hands it to the shared
`CadViewer` (`@cad/ui/cad-viewer`), which registers one renderer per file
family and draws the navbar, the home and the search, over the page's engine: its documents (`createCadClient`) and its
workspace (`createWorkspace`: the home, the person's settings, the engine), both heard on the tab's ONE event stream
(`src/host/cadClient.js`). The engine serves CAD artifacts only. The page writes its exports itself.
Follow the [shared host contract](../../packages/ui/docs/viewer-host.md) when
adding viewer features; browser effects belong in this app's adapters.
The [shared Model tab](../../packages/ui/docs/cad-renderer.md#engine-document-panels)
owns expansion-based picking and isolation.
Web uses the same tree and file-row primitives as the CAD app; its HTTP adapter
does not decide which model nodes are expanded or selectable.

**May depend on:** compiled `@cad/ui` and `@cad/core` exports and app
libraries. Never another application's source. Shared packages never import
this app. The Python wheel consumes only the production build.

```text
src/
  App.tsx               the CadViewer's browser host: URL, history, addresses, title, appearance, the file menu and the library
  BundleApp.tsx         the host of a share: its document alone, read from its files, with no engine
  HostedApp.tsx         a hosted service's pages of an account's own: its home (/home) and a document (/d/<id>)
  SharePage.tsx         a share's pages that are no view: why it did not open, and its delete page
  main.tsx              host/client bootstrap and cleanup, and the choice between the engine's page, a hosted
                        service's (`/home`, `/d/<id>`, `/p/<id>`) and a share's (`/<share>`)
  StartingView.tsx      the page while it asks its server what it is: the app's own frame, inert
  host/                 browser clipboard, prompt delivery, Settings' links, reload under a new server
  persistence/          the tab record in sessionStorage
  client/               appearance control and styling
  shared/               app build/runtime configuration helpers
```

The root npm workspace owns installation and the lockfile. Run `npm ci` and
`npm run build:packages` from the repository root before app commands. Shared
code resolves from package `dist/`; rebuild packages after editing them. App
source still uses Vite HMR. Package styles include their own utility classes
and assets, so the app does not scan another package's source.

## The laws that bind the app

- **One boundary**: the app imports shared packages through public exports.
  The root dependency checker prevents app-to-app and package-to-app imports.
  The backend is not here: its code, its tests and its laws live with the viewer service
  (`cad._viewer`, in the `cad` distribution).
- **Document boundary**: everything renders from the file. A model and an `.xbf` render from their `.xbf`, a
  STEP from its own bytes, each read through the viewer
  (`GET /api/documents?path=`, then `GET /api/documents/<id>/file?name=`, [docs/backend.md](docs/backend.md))
  and read in the page by the view core (`@cad/core`'s `lib/xbf/libcad.js`: the WebAssembly module
  `packages/libcad` builds, beside the page at `/libcad/`, which cad's server serves from the libcad package;
  this build writes a copy into its `libcad/`, `scripts/libcadAssets.mjs`, for what serves the build itself, the
  share service and the dev server, and cad's wheel leaves it out), which derives the
  structure (names, colours, materials, the mechanism) and one buffer per part -- and every other
  format from its own bytes or what the server resolved from them. The viewer never
  reads model source and never triggers a source build: a build of a document a
  view shows reaches it as the engine's next version, at once, and only the parts
  the edit changed are meshed again; what the core derived is kept in the browser, so a document opened again
  meshes nothing it meshed before. A part and an element are named as the engine
  names them (`f:`/`e:`/`v:` names), never by bytes, ordinals or positions, so a
  copied ref survives a rebuild.
- **Independent motion**: a document's mechanism poses its parts in the page
  (its Joints tab); the engine serves the document, never a frame of it.
- **Loud failure**: a missing entry, an unresolvable ref, or a file the engine
  cannot read surfaces as an alert — never a silently wrong scene.
- **The viewer is read-only**: it never changes a design. It writes no
  document's content and no file of one (an export downloads a new file, and
  nothing in the viewer deletes a file). Changing a design belongs to the agent and the code; every viewer tool
  (Select, Measure, Draw, Quick Edit, the filters and displays) exists to
  show the person the design and to give the agent feedback.

## Launching

Dev serves the client from source with HMR. Build the shared packages from the
repository root first, then invoke npm from a folder of models (outside `apps/web`):

```bash
cd <a folder of models>
VIEWER_PYTHON=<checkout>/.venv/bin/python \
  npm --prefix <checkout>/apps/web run dev -- --host 127.0.0.1
# open http://127.0.0.1:5173/: a file opened there is /<its id>
```

For the spawned backend, `scripts/directoryRoot.mjs` uses `INIT_CWD`, then the
process working directory, accepting either only outside `apps/web`. If neither
qualifies, Vite defaults to the app's parent, `<checkout>/apps`. npm sets
`INIT_CWD` to the directory where you invoked it, so `--prefix` selects the app
without changing that folder. It is only the folder a launch's relative files are read from
(`GET /api/server`'s `start`, the most recent launch's): the backend opens any file by its absolute path.

Dev announces itself to the same engine with
`python -m cad._viewer --api-only --json` (a launch, from its folder), then
proxies the engine's API, `/api`, with the engine token. Vite owns the client and closing it leaves the engine
running. `VIEWER_PYTHON` names the interpreter with the server installed (default `python3`).
`VIEWER_BACKEND_URL` and `CAD_ENGINE_TOKEN` attach to an existing engine
using its `apiUrl` and `token`. The token is named outside `VIEWER_`, the prefix Vite hands
to the page (dev refuses a `VIEWER_` variable named like a token), and the dev server sends
no CORS headers, so no other origin reads what its token-bearing proxy answers. Build shared packages first; Vite needs no web
production build.

Prod is `cad viewer`, run from anywhere. It serves the client bundled by
`scripts/bundle/bundle.sh` or installed in the wheel. To explicitly select this
checkout's web build, start from the repository root:

```bash
npm run build:web
export CAD_VIEWER_DIST="$PWD/apps/web/dist"
cad viewer --host 127.0.0.1 --json [FILE ...]
```

The launcher reaches the engine and its one page (starting the viewer where none runs; a start that fails
is said in one line), registers each FILE (an
on-disk CAD file, or a share's link, this computer's copy of it) by its id, prints its page's URL
(`/p/<id>`, a line each; the home's, `/`, with none), opens the first in the browser, and exits. `--json` prints the launch
record without opening a browser; `--no-open` prints only the URL. A FILE that is not there (`not_found`), or that is
no CAD file -- a model's script among them, which `cad run` builds and prints the id of (`wrong_type`) -- is refused
before the viewer service is asked, exit 2, as an id the viewer service does not hold is (`not_found`); under `--json` a failure is
the `cad` command's one `{"ok": false, "error", "reason"}` document on stdout. There is no
foreground viewer server and no `--detach` or `viewer stop`. `cad stop` stops
the viewer service and every worker; never stop a viewer service you did not start.

The viewer service binds loopback on 3245, or, when another program holds it, the next free
port, which it keeps (`cad status` says which and why). `--port N`
pins its HTTP port and `--host ADDRESS` pins its bind address (a name is the address it binds: `localhost` is
`127.0.0.1`; an IPv6 address may be bare or in brackets). If the running viewer service has a different
port or address, the launch fails with that conflict; it never replaces a server
or starts a second one. A taken port that `--port` names fails, naming its holder. There are no page sessions: every launch
reuses the one page, and its folder replaces the last launch's as the one its relative files are read from.
`--dist DIR` (or `CAD_VIEWER_DIST`) selects a built client.

The JSON record includes `url`, `apiUrl`, `token`, `port`, `pid`, `start` (the folder the home
shows), `documents` (`{id, file, url}` for each FILE) and `action` (`started` or `reused`,
referring to the page). Each URL, and `token`, carries the link, good until the token is
rotated (`cad server --rotate-token`) and the same text at every launch until then (`--api-only`'s `token` is the user's token itself, for the dev proxy). The URL is usable
as soon as it is printed. Opening it gives the browser an HttpOnly, SameSite=Strict session
cookie, one for every port of the host, that lasts 30 days from its last use, and the page is
served with its link left in the address bar (no redirect; `Referrer-Policy: no-referrer`). The
page gives its address a link where it has none (`src/host/addressLink.js`, `GET /api/local/link`:
on load, and when shown or focused, whenever the address has none, or one an earlier release printed
that has expired), so the
address copied into another browser on this machine opens the same page. Programmatic clients send the link or the token as a Bearer header. Every route,
including documents, requires one. The loopback Host check,
cross-site POST guard and raw-file response headers remain. Binding `--host`
off loopback exposes these same authenticated routes; anyone with a link or the cookie has
local-file access: the launch that binds it says so on stderr, and `cad status` says it after, with the
address (`serving.bind` under `--json`). Keep the URL private. Vite remains on its own strict port, 5173.
A refused page load is answered 403 with a static page of a few lines, no script and no asset: a
link past its expiry (one an earlier release printed, good for a day) says it has expired, any other (no link, a session 30 days unused, or a link or
cookie from before `cad server --rotate-token`) that this browser can't open CAD yet, and both
say to ask your agent to open the model again and use the new link. A
loaded page whose engine stops under it keeps what it shows: the file on screen stays, and everything the page does
itself (orbit, picks, measuring, sections, Display) keeps working; the navbar says "Not live" until the stream is
back, and only what needs the engine (another document opened, Reveal or Open in, Copy link, an export, a setting
kept) says so, in one line beside the control used, when it is tried. One whose viewer service runs and refuses its token
(after `cad server --rotate-token`) says over the page, in the person's language, that its link no longer works, and
to ask the agent to open the model again and use the new link; it keeps asking, never reloads for the refusal, and
heals once that link, opened beside it, has left the new cookie.

A page closing never stops the viewer service, and no timer does: it runs until `cad stop`, or
until cad's own update restarts it on a newer release: at a person's ask (the update button, `cad update`), or by
itself once no page of it is in view and no `cad` command runs, never by how busy or idle it is. A page holds its
event stream while it is shown and closes it while hidden, and the viewer service counts the streams open as the pages in
view (`visible`): a page in view holds the restart off, a hidden, closed or dropped one does not.
Code changes in a checkout require
restarting an engine you own, then rerunning the launcher. Vite handles client HMR.

## A shared document

A share service keeps a document's files sealed, as a manifest and the packs they lie in (a model's `.xbf`; a file
document's file and what it draws from, a robot's meshes or a KiCad project's design files), beside them, where it
travels with them, the source that made it, which the page never reads; it serves both as a zip (`/<id>.zip`, what
`cad clone` downloads), and serves this same built client, its `index.html` at `/<id>`
and its files beside it (the build's asset URLs are relative, so `./assets/…` resolves to `/assets/…` from
`/<id>`; for the same reason the engine serves the page at `/`, at a path of one segment, and at a document's
`/p/<id>`, which it gives `<base href="/">` as the hosted service gives its pages, and any other address below the
root, `/a/b`, is a plain 404, not a page whose scripts are not there). `main.tsx` chooses the share mode first, at start-up, from the address alone (`readShareAddress`,
`@cad/core/client`): a path that is exactly one share id (22 base64url characters). Any other address is the
engine's page, as above; the engine's ids never have a share id's form, and the engine's page of a document is
`/p/<id>`, never one segment.

- `/<id>`, whatever follows it but a delete secret (a key an earlier link carried is passed over): the page
  reads the share's manifest (`/v1/shares/<id>`, never from a cache) and the packs of the files it reads
  (`/v1/shares/<id>/packs/<pack id>`, as the browser's cache keeps them: a pack never changes) from its own
  origin (`src/host/share.js`), opens them with the key the id gives (`openShare`), fetching the packs of the
  document's own file ahead and none that only the source lies in, reads the document from its files as the page
  reads files in hand (`openLocalDocument`), and shows it (`BundleApp`, titled by the document's name as the navbar labels it, a model's without its `.xbf`) with only the host ports that need no engine: the browser's own clipboard (a picture too, as a
  clipboard item: the engine's page copies one through the engine), this build's links, the tab's
  appearance and the person's language, which this browser keeps (`src/host/browserLanguage.js`,
  [storage](docs/storage.md#localstorage)). It asks nothing of `/api/`: no server description, address link,
  library, Recents, telemetry, What's new, crash report or version to wait on, and no Open in, Reveal or Copy path.
  A model, an `.xbf` or a STEP is its file, read from the packs and drawn by the view core in the page (the step
  module for a STEP), its parameters read only ("This view can’t preview"), its Export made in the page (STEP, STL,
  3MF, GLB and the file itself, saved as any download), and no Download files. A file document's ⋯ offers Download
  files, the share's zip (`sharedFiles`). A board is
  drawn as on the engine's page, its Preview the bare board. The
  look a kernel document is drawn in is this build's own, as on the engine's page: @cad/core's record of it, and its
  environment image, the engine's `studio.hdr` taken into the build as a file of its own and read from the page's
  origin (`host/look.js`'s `lookEnvironment`, which `main.tsx` provides once for every page). What a view with no engine behind it leaves out, and why, is [the host contract's](../../packages/ui/docs/viewer-host.md#a-host-with-no-engine). A prompt from it (Quick Edit's, a screenshot's) names the model by
  the share's link, not by the model's id on the computer it was shared from, which means nothing to an agent on
  another: `File: <origin>/<id>`, each reference `<origin>/<id>#<selectors>` (as Copy Reference and a chip copy
  it) and its snapshot packet's `input` (`sharePromptSubject`, the host's `promptSubject`). Its Quick Edit carries
  the views and the ink as the engine's page's does: for the same views, selection, ink and words the two pages'
  prompts differ in the file's address alone. A
  404 says
  "This shared model has expired or was deleted.", and that a share lasts 7 days after it was last shared, so
  whoever shared it can share it again; a manifest that does not open or is not one, or a file not as it
  says, says the link is damaged; a document it does not open says so; anything else (no network, a refusal, a
  pack that did not come) says so, with Retry (`SharePage.tsx`).
- `/<id>#delete=<secret>`: a status screen that asks to delete the shared model (the link stops working for
  everyone) and whose one action sends `DELETE /v1/shares/<id>` with `Authorization: Bearer <secret>`; then
  it is deleted, already gone (404) or not this share's link (403). A secret the link cuts short is never sent.

The id is the link: whoever has it opens the model, and the page keeps it nowhere but the address it came in.
The secret is read from the address once, at start-up, and written nowhere: not to the address or its
history, storage, a log, or any request but the DELETE's header. The page asks its own origin alone.
It runs under the service's content security policy (`default-src 'self'`, `script-src 'self'
'wasm-unsafe-eval'`, `connect-src 'self' data: blob:`, `worker-src 'self' blob:`, …) once that policy also
allows `index.html`'s two inline scripts by their hashes (the first paint's appearance, and the build's chunk
ids): they change with the build, so the service computes them from the `index.html` it serves.

## A hosted document

The hosted service keeps an account's files as revisions, each a manifest of the share's form, not sealed
(`cad-file/1`), and the packs it names, and serves this same built client at `/d/<id>` (a file of the account the
browser is signed in to; a browser signed in to none is sent to the service's sign-in first) and `/p/<id>` (a share
of one revision, for anyone), with `<base href="/">` added so the build's relative asset URLs resolve from the root.
Each is marked as what it is (`<meta name="cad-page" content="document">`, `content="share"`, which the service writes
in its head), and `main.tsx` takes a page for a hosted one by its address (`readHostedAddress`, `@cad/core/client`) and
that mark together (`src/host/hosted.js`'s `readHostedPage`): the engine serves its own page of a document at
`/p/<id>` too, and marks none, so the mark tells them apart, never the form of an id. The page reads the revision from its
own origin alone (`src/host/hosted.js`): a document's manifest at `/v1/documents/<id>/manifest` and its packs at
`.../packs/<pack id>` with the session's cookie, a share's at `/v1/shares/<id>` and its packs with none; the manifest
never from a cache, a pack as the browser's cache keeps it. `openHosted` reads it as a share's is read, through the
page's memory of files, and the page is a share's (`BundleApp` for a share, `HostedApp` for a document), with its prompts naming the model by the page's
link (`hostedPromptSubject`, which `cad clone` takes) and a file document's ⋯ offering its zip (`/p/<id>.zip`, a
document's `/v1/documents/<id>/zip`). A document's page follows its revisions: while it is seen, it asks for the
manifest every 3 s with the revision it holds (`If-None-Match`, a 304 while it is current), and once as soon as it is
seen again, and draws a new revision once it is read, as the engine's page draws a rebuild; a share's shows the
revision it pins and asks nothing again. A 404 says a share was deleted, or that a file is not in the account (deleted,
or the browser is signed in to another); a 401 sends the browser to sign in again; the rest says what the share's page
says (`SharePage.tsx`'s `ShareFailed`, its words by `words`).

The service's `/home`, which it serves only to a browser signed in and marks (`<meta name="cad-page"
content="home">`, which `isHostedHome` reads, as this client serves its own page at any path of one segment), is
`HostedApp` with no document: the viewer's own home over the account (`src/host/hostedHome.js`'s `hostedWorkspace`:
`GET /v1/documents` with the session's cookie, the newest first, one flat place, Models, asked again every 30 s while
the page is seen), each document opening at its own page by a page load, its ⋯ copying a share's link, stopping a
share and deleting the document (each asked first, and posted as the service's account page posts its forms:
`hostedChanges`), and with nothing in it, how to connect an agent. On the home and on a document's page the panel's
foot has the account beside Settings (`readAccount`, `signOut`); a share's page has none. A POST from the page sets
the referrer policy `same-origin`: the page's own policy sends no referrer, under which a browser says `Origin: null`,
which the service does not take for a change.

## Behaviours worth knowing before concluding something is broken

- **A file is named by its absolute path, and nothing walks a tree but a project's folder.**
  A document is read when it is asked for, by its id or its file's path; a file under
  a hidden folder opens like any other. A project's page lists one folder of it, and its search
  is a bounded walk below that folder; both skip hidden folders and `__cadgen__`, `__pycache__`,
  `build`, `coverage`, `dist`, `node_modules` and `viewer` (exact case).
  [docs/backend.md](docs/backend.md) has the rules.
- **Verify a link by loading the page**, never by curling a file's bytes —
  they are raw files; a kernel document is read with `GET /api/documents?path=`, its `.xbf` at
  `/api/documents/<id>/file?name=` and drawn by the view core in the page, so probing it says nothing of the
  page.
- **Warm work survives navigation.** The app retains one client across navigation, so the
  caches keyed to its resources stay valid across file switches. A kernel document's structure and meshes are
  the page's (the view core's, in Workers): the browser keeps them in IndexedDB by what they were derived from
  (a part by its geometry key, a structure by its file's version), under 512 MB, oldest-used first out, so
  reopening a document, in this tab or another, meshes nothing again; a browser that keeps no site data keeps
  them for the page's life. The viewer keeps them on disk too, in the cache folder (`/api/derived`, which the
  web's client is given as its documents' store, `host/cadClient.js`), so another browser, another profile and a
  viewer on another port read them instead of deriving them, as they read the meshes a `cad` command made. A STEP's refs and exports are the engine's, read by the
  file's reader; the page reads the STEP's bytes itself.
  Inactive WebGL scenes are released, and a file's view (its camera, Display
  settings and pose) is kept for the file on screen, which a refresh brings
  back; a file left is set aside for the page and given back when it is shown again.
- **The page asks browsers not to translate it** (`translate="no"` and `class="notranslate"` on `<html>`, and
  `<meta name="google" content="notranslate">`, in `index.html`): the viewer speaks its own locales, and a
  browser's page translation rewrites text nodes React owns, so React's next commit throws `NotFoundError` and
  the page can go blank. The CAD app's two pages say the same. Only `classList` touches `<html>`'s class.
- **The page's frame is there from its first paint, and nothing in it moves as the app takes over.** Before the
  script runs, `index.html` draws the navbar's bar (40px, a phone's 48px under 600px; its colour and border read from
  the stylesheet's tokens, `--sidebar` and `--border`, in the tab's theme its inline script set; `src/shell.test.mjs`
  holds it to the navbar's own). While the page asks the server what it is (`main.tsx`), it draws the app's own frame
  as the app's first frame does (`StartingView.tsx`): the real file viewer, inert and asking nothing, its file a
  source whose every question never answers — the navbar with the logo (the link home), the panel's toggle, the name's
  empty place and the ⋯; for a document's URL the panel's stand-in (the file's kept choice in this tab's record) and the
  loading indicator under the navbar on the viewport's Background; for the home's, the home's navbar (the logo, its
  sidebar's toggle) over the home's own frame: its sidebar's stand-in, open or shut and as wide as this tab's record
  keeps it, with placeholder rows and the panel's foot (the links, Settings), beside the page's background and the indicator. Its words are labels and the loading line the page has always shown in the browser's
  language: the person's own comes with the server's description, so nothing else is said before it.
- **Vite's transform cache can outlive HMR and hard reloads.** If a source
  edit does not show up, restart the dev server and delete
  `node_modules/.vite`.
- Export never opens a dialog of its own: a written file is a browser download.
  Automation tests inject the download port and use isolated documents and servers.

## Export

**Export** is the last item of the file menu (the ⋯ beside the file's name, after Copy path, Copy
link — this page's origin, the document's id and the link from `GET /api/local/link`, on every
document — and Open in › Finder / File Explorer / File manager) of a STEP, XBF, held model (a model's document
the engine holds), GLB, STL or 3MF page: a submenu of the formats that page's file writes, there at once, as nothing is
inspected first. A held model's page, named by its id, has no file on disk of its own: its menu has
no Copy path and no file manager. Open in also lists the apps the server finds
on this computer for the document's files (`GET /api/local/open-in`, as the menu opens): the
source's, each export's as "App (file name)", then Default app; a choice is `POST /api/local/open`. The navbar's right end holds no export control: a dismissed
alert's icon, when there is one, then the view's Display and, for a 3D view or a board, Preview. For a model it captures the displayed revision and writes the document as its code built it: every
part, as authored. The menu chooses a format alone; a posed or partial file is a function
in the model's code. A STEP, XBF or held model offers STEP, STL, 3MF, GLB and XBF (an XBF's
XBF is its own bytes; a STEP's is written as `cad export FILE.step OUT.xbf` writes it, naming the release the page was
built from as its writer); on a GLB, STL or 3MF page Export converts the file shown to the other two mesh kinds and
nothing else. A board, a schematic, a drawing or a robot has no Export in the menu (`cad export` writes theirs): the
menu holds the file's other actions alone. Source and outputs stay separate.

Every export is written in the page by the view core (`@cad/core/client`'s `createViewCoreExports`), from the
document's file: nothing is asked but the file's bytes. Choosing a format starts it at once. When the file
is written the page hands it to the browser as a plain download (`src/host/downloads.ts`: a link with `download` to a
blob of the page), once, in every browser: where it goes is the browser's own setting (its download bubble and folder,
or its Save dialog for a person who asked for one), and the page never claims it was saved.

Each export has one small single-line toast (Sonner, at the view's top right under the navbar):
a spinner while it is written, **Preparing part.step…**, dismissed the moment the file is handed to the browser's
download (the toast shows the prepare, never a download; there is no success toast); or the one-line reason it was
refused (the view core's, or that it needs CAD where the file could not be read), which stays until dismissed. Exports
run independently; choosing a format again starts another. A file written in the page is gone with it: nothing is
picked up again after a reload. Shared UI is `packages/ui/src/export`, and `src/host/downloads.ts` owns the browser
effect.

## Shared interface

This app exports no components. Other hosts use `@cad/ui/file-viewer` with
registered renderers and explicit services. Viewer content is registered through
`@cad/ui/renderers/xbf` for `.step`, `.stp` and `.xbf`, for `.dxf` `@cad/ui/renderers/dxf`, for `.stl`, `.3mf`
and `.glb` `@cad/ui/renderers/mesh`, and
for `.urdf` and `.srdf` `@cad/ui/renderers/robot`, for `.kicad_pcb` `@cad/ui/renderers/board`, and for
`.kicad_sch` `@cad/ui/renderers/schematic` (`CadViewer` registers all six with the same client and preferences,
as it does for the MCP app); all loading,
selection, panel and tool behavior is shared. Public declarations, styles and worker assets are built in that
package: the root workspace builds UI's ESM, declarations, CSS and worker assets before building
the app, with no source alias or JSX loader. Web supplies its CAD service and workspace (`src/host/cadClient.js`),
its history (the browser's own: the `/p/<id>` path and the home's places in the query, `src/host/history.ts`), browser
persistence, the document title and appearance, the viewer's links
(`ViewerHost.links`: its version, its build's GitHub and Discord, `src/host/viewerLinks.js`) and
the tab's colour scheme (`colorScheme`); the navbar, the search, the tool strip, the view's
panel and Preview are the shared package's. Native file operations are host capabilities: the
web offers Copy path and Reveal in the file manager of the machine the server runs on, and has
no filesystem-writing or editing endpoint. The host boundary is
[the shared host contract](../../packages/ui/docs/viewer-host.md); browser persistence is
[docs/storage.md](docs/storage.md). CAD control guidance lives with the UI package.

`vite.config.mjs` names the build, for the version Settings' About shows (`__CAD_BUILD__`,
from `@cad/ui/build-id`): none for the release's own build, whose
environment names its version in `CAD_RELEASE` (the release workflow's bundle
step), so it shows `v0.10.0`; for any other build, `vite dev` included, the commit of
this checkout, with `-dirty` when it had uncommitted changes: `v0.10.0-dev.b80844940`.

## Testing

```bash
npm run typecheck    # tsc over src/: neither the Vite build nor the tests check types
npm run test         # client + app tooling (node:test, beside the code)
```

CI runs both through `scripts/test/test-js.sh --select web`. The backend's suite
lives with the server and is not collected here; running only `npm run test` leaves
that half unchecked.

The UI's browser specs run in npm's Playwright Chromium: Metal on macOS, SwiftShader
on Linux and Windows. Compare a baseline and a refactor on the same backend.

From the repository root, `scripts/test/test-viewer-browser.sh` exercises the
bundled client's format and camera contracts through the real backend, with fresh
temporary fixtures and a private server/cache; it runs exactly what CI runs (picking and kinematics run on every PR
in the `packages/ui` browser specs).
`--only format|camera|prompt` runs one gate, and `--out /tmp/viewer-review` retains
screenshots and bounded failure diagnostics; the runner cleans up its project and
processes on exit.

## Current viewer behavior

The shared [design system](../../packages/ui/docs/design-system.md) and
[viewer layout and patterns](../../packages/ui/docs/viewer-ux.md) are the
authoritative contract for the [toolbar](../../packages/ui/docs/viewer-ux.md#tools),
[view's panel](../../packages/ui/docs/viewer-ux.md#the-panel) and
[mobile layout](../../packages/ui/docs/viewer-ux.md#a-phone),
settings controls, selection and
[Preview](../../packages/ui/docs/viewer-ux.md#camera-animation-and-preview).
Keep those rules there rather than maintaining a separate web layout
specification.

The web host owns URL/history, the tab's persistence, appearance, version links
and native service adapters. Shared renderers own all model interaction. STEP and
robots open in Select, its selection filter the chevron after its button; the tool in hand's
controls are a row under the strip (Draw's, two). An assembly's Model (Links for a robot) and Joints
are tabs of the view's panel, docked at the left, whatever the tool. A document in a
project has the project's name before its own in the navbar, which goes to the project's page on the
home; `[` and `]` step to its previous and next document, and ⌘K searches every project's.
Every file's tools are on a strip at the top centre (each format's are
[the viewer's tools](../../packages/ui/docs/viewer-ux.md#tools)).
How the file is looked at is the navbar's **Display** (the plain cube, a card: a 3D view's Projection and Style over
the person's Background, Navigation and Show grid; a board's Side and Style over the Background; each with Reset at its
bottom right for the file's own; a drawing's or a schematic's the Background alone), then a 3D file's or a board's
Preview; the top-right corner holds the camera's own control alone, the axis balls or the view cube (the person's
Navigation) or a flat view's "100%" zoom; the one panel, at the
left, is the file's structure and, as tabs after it, its Params, Joints and Animation; what is selected is read
in Quick Edit's chip list; and Quick Edit is a bar at the
bottom, centred on the window as the strip is, the bottom row its alone. DXF is a
2D canvas with pan, zoom, snapshot and Quick Edit, its strip Select, Draw and Measure (no view controls on it), its
Display card the Background alone, and its Layers tab in the view's panel from the first frame.

A project is a folder a person opened as one (Import's Folder on the home, a standalone
document's Import its folder as a project, or `cad viewer <folder>`); its page on the home lists its
folder's files, the CAD files and the rest together, the document just left ringed. Below 600px of
FileViewer width (a phone) the chrome is touch-sized (the phone's scale) and the panel is a sheet under the navbar.
Preview is the navbar's button right of Display: it takes the whole page,
hiding the navbar, the tool strip and Quick Edit, opens still (Orbit, in its settings, is
off at every entry), draws the model in Render — the one place it is drawn — and draws its
own bar in the navbar's place, over the view's top edge on the frosted surface: the file's name at
its left, Preview settings (Orbit, then Render's settings, a panel sliding in from the right
edge) and Exit preview at its right, fading with the playbar while the pointer rests. Routines play
from the panel's Animation tab in the tools view (a mechanism's motion from the top of its Joints tab; no
playbar under the model there)
and from Preview's playbar in Preview (at rest on entry); the host passes no Preview props.
The file on screen keeps its view in the tab — its camera, Display settings
(explode and clip included) and pose — so a refresh restores it; leaving the file for
another or for the home sets its view aside for the page, which gives it back when the file is shown again, and a
file the page has not shown opens framed anew (see
[storage](docs/storage.md)). A rebuild of the file on screen keeps the camera once the person
has moved it, and fits it again to a changed model while they have not
([the camera rule](../../packages/ui/docs/viewer-ux.md#camera-animation-and-preview)).

Authored material information lives in the selection's reference details; editing
it requires changing the source model or annotations. The viewer has no Materials
or Theme editor. These controls live in `@cad/ui`; see the UI package's
Render and loading playbooks.

A STEP or an `.xbf` loads its `.xbf`, then its structure and its parts, each meshed by the view core in the page
at the engine's tessellation (or read from the browser's cache), and a new version meshes only the parts it
changed (the shared [loading](../../packages/ui/docs/loading.md) playbook). The
viewport carries the opening as its one loading indicator, centred in it, and an update's status centred under
the strip (a progress icon on mobile); an error is a card over the viewport whose Details keep the complete
compiler output, whose Retry reloads only that file and whose Report Issue opens a
new issue titled "Issue: ", labelled `bug`, filled in from the card. A failed update the
model survives can be dismissed, leaving the previous version to inspect.

The page hears its engine on its one event stream and asks it nothing on a timer (`host/useEngine.ts`): the stream
lost leaves the page as it is, marked not live in the navbar (`CadViewer`'s `connected`); the stream back says
everything the page watches again, so it catches up on what changed meanwhile (a document's new version is read, a
place on the home read again), and the mark goes. An engine that answers and refuses the page's token (one whose link
was replaced) says the link no longer works, over the page (`LinkReplaced.tsx`); the stream back with another start
of the same engine (`instance`) reloads the page into the same address once nothing on it is unsaved. Under Vite it
reloads when the served client changes (`identityToken`). A page the engine serves never reloads into another
identity on its port: every engine has a new token, so a later engine refuses the page, and another identity
answering there is a process the page cannot authenticate. That page says its link no longer works, for good. Python code does not trigger a server
restart: the engine owns other pages and sessions. Vite handles client HMR and consumes compiled workspace
exports; React is deduplicated with the shared packages.

Prompt actions prepare clipboard content for an external composer. References
name the file by its absolute path, in the canonical selector grammar. Image writes
begin during the user gesture with a pending PNG Blob. A mixed text/image copy is written as separate clipboard
representations, and its result says some receivers paste only one; unsupported combinations fail without
silently copying a subset. No receipt claims that another app pasted or sent the
content. Bundles accept at most 128 parts and one PNG up to 20 MiB; image support
is advertised only when the browser exposes image clipboard writes. Failed
operations can be retried, while recent successful operation IDs prevent repeated
writes. Clipboard operations, prompt delivery and the reload watcher live
under `src/host`; shared UI receives their explicit ports. The browser file source
exposes no general write operations.

Quick Edit has no enable/disable preference; a stale `features.quickEdit: false`
setting has no effect. The prompt destination is the clipboard, so Quick Edit offers Copy Prompt alone. Its
text goes through the clipboard port's `writeText`, which takes pending text: a
`ClipboardItem` holding the promise, so the write starts inside the gesture, or the
text itself once it arrives where the browser takes no pending item. At the press,
the page makes the snapshot packet (`snapshotPacket`, `@cad/core/prompt`) of the current view and the distinct
drawn views, with the annotation (Measure's measurements are the person's: a packet carries none), and the prompt
carries it inline and whole, whatever its size, after the references. The host's `promptFiles`
(`createHttpPromptFiles`) says only the folders the prompt names this machine's files from. Nothing is written,
and no image is rendered.

### The home

The bare URL is the home: the projects and the library every CAD view shares (`@cad/ui/library`),
and nothing else, one place at a time ([the home](../../packages/ui/docs/viewer-ux.md#the-home)). The navbar holds,
at its right, the search and, where the server's computer has a chooser (`capabilities.pick` in its description), **Import**: File…, which opens
the desktop's own chooser (`POST /api/local/pick`, `cad._viewer.picker`) and shows the file picked, and
Folder…, which opens it for a folder and opens that folder as a project (`POST /api/projects`), whose page is
shown with a line saying what came of it ("heart-tag is now a project. Nothing was written to the folder.", or that
the folder is inside a project already, which is the one opened). Where one chooser takes either (`capabilities.pickAny`: a Mac's
open panel, as VS Code's "Open…" is there), Import is one button opening it (`{any: true}`): a file chosen is shown,
a folder opened as a project, as File… and Folder… do.

The home's sidebar is the viewer's panel over the home ([the panel](../../packages/ui/docs/viewer-ux.md#the-panel)):
the navbar's toggle, after the logo, shows and hides it (⌘\ or Ctrl+\ too), pinned it pushes the place and collapsed it leaves nothing,
a mouse resting on the toggle peeks it, its grip sets its width (216px at first, 200 to 480), and on a phone it is a
sheet. Until the person opens or closes it, the home's width decides. Their choice and their width are kept with this
tab's settings (`settings.library.panel` in the tab's record, in sessionStorage), so a reload brings them back and a
new tab starts without them. It ends in the panel's foot, the row a document's panel ends in too: under a rule,
GitHub, Discord and Send feedback as icons, and at the right **Settings**, a cog that opens the person's settings in
a dialog (Appearance, Language, Privacy, Updates, About).

A sidebar at the left lists the places, with no counts: Recents (every document opened lately, across projects; a
document in no project is found there and by the search), Starred (`?view=pinned`: the starred rows, its own read), and
each project (every read's `projects`, the latest activity first). A
project's page is one folder of it (`GET /api/home?place=project/<id>/<path>`): its subfolders, each its glyph and its name,
a tile among the cards (a row in the list) and a link into it, then every file directly in it; at the project's top, where files below it were opened or
built lately, a Recent row of them (the library's rows, newest first) leads, over the listing labelled All files; from
the sidebar it opens at the project's top, and from a
document's navbar at the document's folder. A file the viewer does not open (a PDF, a script, another tool's native
file) comes after the documents: in the grid a compact tile like a folder's (its kind's glyph, its name and its ⋯),
after the cards, and in the list a row with its extension for its Kind: a press opens it in an app of the
computer's (`GET /api/local/open-in?id=`, then `POST /api/local/open`: the OS's own handler where the server
offers it, else the first app it lists; where neither, a line says no app here opens it), and its ⋯ holds Open in,
Copy path and the file manager. Its heading is the folder's path, the project's name first, each part above the
folder on screen a link back up, and its ⋯ (Open in new tab, Copy
path, Reveal, Remove from CAD, which forgets the project, changes nothing on disk and goes to Recents). The search on
a project's page asks the server for every file below the folder on screen that holds the
words (`?path=&q=`, once typing rests) and lists them flat; elsewhere it
narrows the rows in hand. The place's title is the page's one heading (the navbar names no place), and wherever
the place lists anything, at the right of its row, Sort (Last activity, Name, Last viewed, Last edited: one ghost
button and its menu) and grid or list (one segmented control), there being no filter by kind; then the documents, all
of them. The grid's documents are framed cards, at least 200px wide and 16px apart: the picture its row names (the light viewport's, 3:2 on the
model area's light gradient in both themes; a file with none, its kind's glyph on the plain tile), its format's chip
at its top-left (for an `.xbf`
file, the engine's own document saved as a file, so a model though still a file in everything else, "Part" when its
document holds one part and "Assembly" when it holds more, as desktop CAD names its documents (the row's `parts`), and
"XBF", its format, where the server does not know the count for the file as it is; every other file its format,
"STEP", "KiCad PCB"), then, in a compact caption, its name over one line: its last activity with its verb, alone, as
Figma's cards say it ("Edited now", "Viewed 5m ago",
"Edited 2h ago", "Viewed 3d ago", then the short date: Edited when it changed after it was last opened, Viewed when it
was opened after it last changed). The list is a table: Name, Type, Last viewed and Last edited
over rows the control + 16 tall (44px), each a document's small picture and name, its format (as the badge) and
those two ages with no verb; a folder's row has its glyph, "Folder" and a dash for each time, and any value not known is a dash. Every file is a card (or a tile)
and a row of its own, a model's `.xbf` among them. The star and the ⋯ appear on hover (at a card's picture's corner,
at a tile's or a row's end); a starred one keeps its star, filled. The ⋯ menu holds Open, Open in new tab, Open in (the apps the server lists
for its files), Copy path, Copy link and Reveal, then Star or Unstar (`POST /api/home`'s `star` and `unstar`);
nothing on the home deletes or forgets a file. From a file, the navbar's C logo leads back to it: a link to `/` (Recents), so a
plain click goes home in this tab and ⌘ or Ctrl and a click opens the home in a new one. The home has the same
navbar and the same C logo (one 16px mark on every page), which there goes to Recents; the links and Settings are
the foot of the sidebar, on the home and over a file.

#### Addresses, and a new tab

Every place of the home and every document has its own address in this origin (`fileParam.js`'s `pageAddress`): a
document's page `/p/<id>`; Recents `/`, Starred `/?view=pinned`, and a project's page `/?project=<id>`, at
a folder of it `/?project=<id>&path=<folder below its root>`, each beside whatever the page's address already carries
(its link, `?token=`). A query that names no place is Recents, as is `?view=standalone`, a place the home no longer
has (its documents are in Recents). A document's page of a release before `/p/<id>` was `/<id>`: a tab left open across
an update reloads there, and a link kept from one opens it, and the engine sends either on to `/p/<id>`, its query
kept.
Going to a place is a step of the browser's history, as showing a file is: Back and Forward walk between them (the
navbar draws no arrows of its own here), and a reload stays where it was. The page's title names the place
("gearbox · text-to-cad", "v3 · text-to-cad" for a folder of it, "Starred · text-to-cad").

So a card, a row, a folder, a part of a folder's path and a sidebar row are real links (`ViewerHost.navigation.hrefOf`): a plain click shows the target in
this view, and ⌘ or Ctrl and a click, a middle click or the browser's link menu opens it in a new tab. Open in new
tab, in every document's and project's ⋯, does the same from the menu (`navigation.openBeside`, `kind: "tab"`:
`src/host/newTab.js`, a `window.open` with `noopener`, which takes the keyboard no further than the browser does).
A new tab needs nothing in its address to be let in: the engine admits any request of this origin by the session
cookie it gave the page (`SameSite=Strict`, `Path=/`, renewed on every page load: `cad._viewer.app`),
as it admits a download, and serves the page for any `/p/<id>`; where the address also carries the page's link, it
opens in another browser too. A file of a project's folder that no page has opened yet has its address as the rest
have: the server knows each file a folder's page lists by its id from then on, and finds one in a project's folder
by its id after a restart too. A document named by a path
rather than an id has no address (`hrefOf` answers null), and Open in new tab asks for its id first (the tab opened
at once, inside the press, and sent on when the id is known).

A `/p/<id>` the server knows no file for, and no model the engine
holds, shows "This model is no longer held" with the engine's words and Go home; a file
that is not there shows "File does not exist".

A document is shown by its id: a file opened by its path (a developer's default file) is read once by it
(`GET /api/documents?path=<abs>`), whose read carries the document's `id`, and the address moves to `/p/<id>` in its
place. Rows join by that id, so a symlinked or case-variant spelling of one file is one row. A model, whose file is
its `.xbf`: its ⋯ menu acts on the document and on the script that builds it ([Export](#export)), and it is in the project its `.xbf` is in. A document's read says its project
(`local.project`: the nearest project above its file as reached, a linked folder's inside a project's too, a model's
its `.xbf`, with the `folder` it is in below the project's root); `[` and `]` step through that folder's files.

The home reads each place once as it is shown (`GET /api/home?place=`: Recents, Starred, a project's folder; with
`&q=` a search), each row a file -- with the project it is in (`project`), `updated` (the file's time on disk),
`opened` (when a page last opened it), which the home orders by the person's Sort (by default the later of the two,
newest first), `parts`, how many part occurrences its document holds where the engine knows it (null where it does
not), which names an `.xbf`'s card Part or Assembly, `starred`, `gone` (a file listed that is not there, said
unavailable) and `picture` -- and reads it again only when its event stream says that place's revision moved: nothing
is asked while nothing changes. A read listed only in part (`truncated`) says so under its last row. It stars and
unstars a file over `POST /api/home` (`star`, `unstar`), and shows each card's picture from
`GET /api/documents/<id>/thumbnail?v=<picture>` where its row names one; the home draws none. The document on screen
is recorded as opened by the view (`opened`: a file joins Recents, as an `.xbf` does), and its picture once it has
settled -- the model framed whole from the default direction, whatever the camera (`picture`, with the version it is
of). The engine keeps the library in the user's state directory, shared with the CAD app, and the pictures in its
cache.

### What's new

Once a release whose notes say what it brought is installed, the page shows them once, over the
home or a file's view once it is up (`@cad/ui/whats-new`): read through the workspace (`/api/settings`' `whats_new`,
the shared shell's) and kept seen in the person's settings for every CAD view. A new
person is shown nothing new, and nothing shows over the notice of a link that no longer works.

### Usage stats (telemetry)

The server's usage stats (`cad/_telemetry/recorder.py`) are on by default once a `cad` command has said
so, once, in its output; nothing in the Viewer asks. **Telemetry** in Settings' Privacy turns
them off or on, and the answer is kept in the user's state directory, so one answer counts for
both apps. The page reads and answers it through the workspace (`/api/settings`' `telemetry`, the shared shell's),
and reports a person touching the page (at most every 2 s) to `/api/local/activity`; a
file shown is counted as it joins Recents (`POST /api/home`'s `opened`). A Quick Edit copied is counted
through the host's `usage`, and the page's own crashes -- an error nothing caught, or one a view's
boundary caught (`main.tsx`) -- are reported as core's `crashOf` makes them: the error's type and its
script frames, never its message, each once a page. The build gives every chunk a hidden source map and
a debug id its text and that map decide (`vite.config.mjs`, `@cad/core/chunk-ids`). A map leads
into the shared packages' own source, not their compiled `dist`: their modules load with the maps their
builds wrote (`@cad/core/source-maps`). The wheel
leaves the maps out and a release uploads them to PostHog, and the page
carries each chunk's id by file name (`__cadChunkIds`), and a frame names its chunk by it. The page
also reports the view controls a person used and how long each tool was up (`controls`, names
from `cad._telemetry.recorder.CONTROLS`, since telemetry schema 7). The server holds all of it as counts in memory
-- a file once a day, by its format, never its name -- and sends them every five minutes.

### File storage and host actions

The view's `FileSource` is `CadViewer`'s own (`createCadFileSource` over the CAD service's documents, the one the CAD
app's view uses): a document's ONE read, with no writes or native filesystem mutations, and no folder read. Native
path copying and file reveal are the host's file actions (the shared shell's `createCadFileActions`), which the
navbar's ⋯ shows. Path copying uses the clipboard port. Reveal is the workspace's guarded `POST /api/local/reveal`
with the file's absolute path, where the engine has a file manager to open (`capabilities.reveal`); the backend opens
the native file manager without a shell. The menu uses the engine's platform (`GET /api/server`) to label Finder,
Explorer, or the Linux file manager. Path copies form the first menu section. Reference copying belongs to the
renderer's selection action, rather than the file menu.

### Shared interface defaults

The host body uses the shared `text-ui` token (13/20 at the normal root scale: the navbar's and the dialogs').
Menus, tabs, the panel's tree rows and settings sheets are a step under it, `text-xs` (12/16), set by
[`@cad/ui`](../../packages/ui/README.md)'s primitives; a phone's scale takes each step 2px up. The shared renderer owns reference
layout, projected-bounds camera fitting and labeled orientation axes, so the CAD app
and the web stay consistent without host-specific copies of those controls.

### Navigation

The Viewer has the one navbar every app shares (see
[the host contract](../../packages/ui/docs/viewer-host.md#host-chrome-slots)): at the
left the logo (the C mark, on the home and over a file alike), which is the link home, then, for a document in a
project, the project's name and a slash (to that project's page on the home), then the open file's name (no glyph),
with its ⋯ (Export, over a file that writes formats; Search documents, ⌘K; Import its folder as a project, for a document in no project). The foot of the sidebar, on the home and over a file, holds GitHub, Discord and Send feedback (a new issue titled "Feedback: ") as icons, and Settings, a cog that opens the
person's settings in a dialog of sections (Appearance: Theme, Background, Navigation, Show grid; Language — Automatic
or a named language; Privacy: Telemetry, Share by link; Updates: Automatic updates, where cad updates itself; About:
the version and its release notes), as in the CAD app.
Its first control is the logo, the way home in one place on every page, then the panel's toggle, over a file and over the home; at its right end the view portals its own Display (the
plain cube) and a 3D file's or a board's Preview;
in Preview the navbar gives way to Preview's own bar. This host
supplies the links (`src/host/viewerLinks.js`): its version (with its build's id,
`v0.10.0-dev.b80844940`, for any build but the release's own), the GitHub (where new
issues open) and Discord its build names (`VIEWER_GITHUB_URL`, `VIEWER_DISCORD_URL`);
links open in a new tab. Outermost at the navbar's right end, over a file and on the home, is the update button
(`@cad/ui/update`) while a global install of cad is behind a newer release of its own major (`GET /api/server`'s
`update`, read with the engine's description in `main.tsx`, so it draws with the page, then as the engine says it
changed on the event stream), always the
navbar's rightmost control, the home's too. A click is a person's update (`POST /api/local/update`), at once: a
ring that fills while cad updates in place, the server's going
for it no notice of the page's, then a spinner, and the page reloads into the
server that comes back on the new release once nothing on it is unsaved (`reloadWhenClean`), where it says it is updated, once; the tab keeps
the release it followed the update from across the reload (`host/followedUpdate.js`). An automatic update the page
finds underway is followed the same way. A failed one, automatic or not, is the viewer's alert card, the one every
error is said in (`CadViewer`'s `alert`, `useUpdate`'s), over a file and on the home, from the server's record (so
through a reload too): why and what to do, Try again, Details with `cad update` and the update's log, Report Issue
where the cause is cad's own. Its X puts it away on the server (`POST /api/local/update {dismiss}`), so every page
keeps it behind its icon in the navbar until another attempt begins. The project's notices for this cad
(`notices`, `cad/_update/notices.py`) are said in the same card, one at a time, after a failure on screen: the
notice's words as text, Learn more to its link where it has one, and Dismiss, which the person's settings keep
(`/api/settings`' `notices`), so a notice dismissed on one page is dismissed in every
view of both apps.
The browser title is the open file's or model's name alone ("bracket.step", "juno"), and on the home its place's
("Recents · text-to-cad", "gearbox · text-to-cad").
A document's id is never its name, in the navbar or the title: the page reads the document its URL names beside the
engine's description (`main.tsx`), a read the view then opens the document by (`documents.open(id, { keep: true })`),
so its first frame has its name where the engine says it in time; the paint never waits for it, and until the read
answers the name's place is empty and the title "text-to-cad". Moving between documents, the name is the home's
row's until the document's read.
Appearance (System, Light, Dark) is Settings' Theme row, the person's choice, kept in their settings through the
engine (`colorScheme`, over a file and on the home; the tab's record keeps a copy for the first paint: see
[docs/storage.md](docs/storage.md)); the page has no light/dark button of its own. Loading states are the UI package's one
indicator, a step line over a thin bar, with no mark. The C and CAD marks are the UI package's; the favicons are this
app's, exported alongside the docs brand assets. A hosted service's pages (`/home`, `/d/<id>`, `/p/<id>`) wear the
service's own: its small mark as the navbar's logo (the host's `mark`) and its icon, files it serves under `/brand/`
(`host/hosted.js`). See
[the brand recipe](../../scripts/brand/README.md).

The web camera action copies only the viewport PNG through guarded
`POST /api/local/clipboard`, avoiding browser clipboard permission prompts. The local
backend writes the server machine's native clipboard on macOS or Linux (wl-copy/xclip);
this is not the remote phone's clipboard when accessing a shared server. Where it has
none (Windows, a Linux without either tool or a display) it answers 501, and the page
copies the picture with the browser's own clipboard instead. Failures
use the viewer's error presentation; successful actions are silent. A host with a
composer has no camera action: its note to the agent is Quick Edit.

## Live models

A model's page is `/p/<id>`, its document's id -- its `.xbf`'s -- which `cad run SCRIPT.py` prints (`id:`), and the
page opening that `.xbf` by its path opens. The page reads the document by id (`GET /api/documents/<id>`); it
never builds or imports a script, and no project lists one. Its ⋯ menu has the document's actions and its script's
([Export](#export)), and it is in the project its `.xbf` is in, if any, whose page
lists it, once, with the folder's files. It is in the
library by its `.xbf`, and its picture is taken by
its id as a file's is: on screen once it settles, once per build. Once its worker retires or
the engine restarts, its page shows its `.xbf`, read as a file is (no parameters to edit, no provenance); once
that file is gone its id names nothing, and its page says the model is no longer held. The page shows the engine's last
build and says nothing of the script it came from: an edit not yet built, a build running and a build that failed are
no state of the page's, which follows the `.xbf` alone and says only its own loading. Rebuilding the model updates the
same view through the document version stream, the model on screen kept until the new file is read.
