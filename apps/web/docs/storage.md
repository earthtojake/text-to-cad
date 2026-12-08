# Browser Storage

The web host owns browser persistence; shared UI receives state and callbacks.
There are two places a page keeps anything, and one rule for each:

- **The tab**: what the person did in it (the views, the panel, an export under way), in `sessionStorage`,
  **thrown out when the tab is closed and kept when it is reloaded.** Nothing of it outlives the tab, nothing is
  global and nothing crosses tabs: a new tab, a duplicated one included, starts from the defaults. Within the tab, a
  model's state lasts only while it is the model on screen: leaving it drops it.
- **The person's settings**: what the person chose for every view (the language, whether usage stats are sent, the
  What's new notes seen, the project's notices dismissed, Display's Background, Navigation and Show grid), in their settings file on the engine, never in the
  browser ([below](#the-persons-settings)).

This doc covers what a page keeps. The library, the projects and CAD files are the engine's;
use [backend.md](./backend.md) for that interface.

## The URL

The URL's path names the document, `/p/<id>` (`src/client/workbench/fileParam.js`); the bare
path is the home, and its query names the place on it: none (Recents), `?view=pinned` (Starred) or
`?project=<id>`, a project's page; anything else, an old `?view=standalone` among them, is Recents. So the place is the address's, never storage's: a reload stays on it, Back and
Forward walk the places, and a new tab opens at one. No query parameter names a file: a developer's default file
(`VIEWER_DEFAULT_FILE`, an absolute path set at build time) is opened by its path once and the address replaced by
its id (`src/host/history.ts`, the page's history: the browser's own), whatever query the page carries kept.

Do not put dense viewer state, panel state, drawing state, or per-file controls
in the URL.

## The tab record

Everything the viewer keeps of a tab is one record in `sessionStorage`, under
`text-to-cad:tab:v1`, and two more entries of the page's own: `text-to-cad.update.followed`,
the release the page followed an update from through the server's restart (`src/host/followedUpdate.js`), taken by
the page that loads after it; and `text-to-cad:stale-build-reload`, when the page last reloaded for a build the server
no longer has (`src/host/staleBuild.js`) —
sessionStorage is the browser's own tab: it survives a reload and goes with the tab. The host's part is the adapter,
[tabRecord.ts](../src/persistence/tabRecord.ts): a synchronous read and write of
the whole record, handed to `createTabStore` (`@cad/ui/tab-store`), which
owns the record's shape, its version and its normalization
([tabRecord.ts](../../../packages/ui/src/tab-store/tabRecord.ts)). `main.tsx`
builds the one store; `App.tsx` hands it to `CadViewer`, which reads `FileViewer`'s state out
of it (`useTabViewerState`) and hands its `settings` to every renderer as their
preferences. Renderers never see storage: they hand the shell their view and read
it back on mount.

The record is `{ version, settings, files }`:

| Kept | Where | What |
| --- | --- | --- |
| Tab settings | `settings` | `toolStack` (the tool stack's resizable panels' sizes and its folded panels, `kit/tools/toolStackLayout.js`; the view's panel is the file's, below), `appearance` (System, Light or Dark: the copy of the person's theme the first paint reads, below; System until it is known), `library` (the home's documents as a grid or a list, `layout`, and their order, `sort`: last activity, name, last viewed or last edited; and its sidebar, `panel`, as the person left it). An `explorer` an earlier release kept (the folder its name menu's Files was last in) and a `viewportBackground` (the Background, the person's now: below) are read as nothing. |
| File views | `files[[absolute file path, renderer id]]` | The file's view ([fileView.js](../../../packages/ui/src/renderers/kit/shell/fileView.js)): `camera` (the renderer's own — a scene's pose, lens and projection, restored in place of the open-time fit; a flat view's plane transform with the pane it was framed in), `display` (the Display settings, Clip and Explode included), `preview` (Preview's Render settings: lighting, background, floor, part colours), `playback` (the playback settings: Orbit's speed and — once chosen in the playbar's Playback settings — the Speed and Loop the routine plays with, unset meaning the routine's own; kept between leaving and re-entering Preview; defaults Orbit at 1× (an old record's Autoplay is dropped); whether Preview orbits is not kept) and `renderer`, the renderer's own slices, each behind the signature it was written against: an engine document's (an `.xbf`'s, a STEP's) expanded rows, hidden parts and isolated assemblies, and its pose; a robot's joint values and hidden components; a board's Display and what it isolates. Beside them `panel`, the view's panel ([filePanel.js](../../../packages/ui/src/file-viewer/filePanel.js)), whatever the renderer: open or closed once the person has chosen (unset, it follows the view: open where the model keeps 640px beside it, a view 856px wide or more with the 216px panel, collapsed below; set, it holds at any width), its width (200 to 480px, a stored width outside them read as the bound) and its tab, each unset until changed (a record from when the view had a right panel may hold `right`, `rightWidth` and `sections`, and one from when \ alone hid everything `hidden`: each read as nothing), written by the panel itself and kept in the record by the file viewer whatever the renderer writes. A slice whose signature no longer matches the file on screen is dropped; the camera, the display and the playback are always kept. Only the file on screen has a view in the record: leaving it — for another file, or for the home — sets its view aside in the page's memory, never in `sessionStorage` (`CadViewer`'s `files.retain`, after the view's last write as it unmounts), so showing it again in the same page opens it as it was left, and a reload of the tab, which shows the same file, brings the file on screen's view back; a file left is back at the defaults once the page that left it has gone. |

| Not kept | Every open starts it afresh |
| --- | --- |
| A file left, once the page that left it has gone (a reload keeps the file on screen's alone): its whole view | The defaults, when it is opened again |
| The tool in hand | The renderer's default tool (Select) |
| The selection (a STEP's tree and topology, a robot's links), measurements, the drawing tools' ink | Empty |
| Preview, its camera and its Orbit | Off, opening still; its settings are the file's, above |
| The routine, its time and whether it is playing | At rest |
| Quick Edit's note | Empty |
| The Select mode filter, hover, menus, popovers | The page's own |

Appearance applies before the first paint: the inline script in
[index.html](../index.html) reads the same key and applies `settings.appearance`
to the document, so a tab left in Dark never paints light and flips. A new tab
has no record and follows the OS until the person's theme is read; the page then writes that theme into the record,
so a tab's copy follows the choice made in any view. The page's starting frame (`src/StartingView.tsx`, while the server
is asked what it is) reads the panel choice from the tab record, and the viewport Background from the person's settings
as soon as the engine answers them (System, the app's theme, until then).

Writes are whole and synchronous: the shell writes a file's view a moment after
each change and once more on unmount (the page's `pagehide` unmounts the app), the
store writes the record through at once, so what the tab last saw is what a
reload restores. When the viewer leaves a file for another, the file's last write
lands first and `CadViewer` then sets its view aside for the page (`files.retain`), which gives
it back to the record as the file is shown again; a view that has gone writes nothing more. Storage access is explicit in the host; constructing or
importing a renderer never chooses a browser storage backend.

The record's `settings.toolStack` once kept the view's panel for every file alike
(`collapsed.flat`, `panels.flat.width`, `panels.flatDetail.height`, `tabs` by the kind of
file). A tab that still carries it gives it, once, as the starting value of the first file
with no panel of its own, which keeps it from then on; the old fields are then dropped and
never written again.

## The person's settings

What a person chooses for every view is theirs, not a tab's or a browser's: what they choose in Settings (the theme,
the Background, Navigation and Show grid, the language, whether usage stats are sent, whether sharing is on, whether
cad updates itself), the releases whose What's new they have seen and the project's notices they dismissed. The theme
is none until they choose (the system's), the Background, Navigation and Show grid System, the axis balls and the grid
shown. The
engine keeps them in the person's settings file (`settings.json` in its state folder), which every view of both apps
reads through `GET /api/settings` once and writes through `PUT /api/settings` (`@cad/core`'s `Workspace.settings`,
the shared shell's), hearing a change made elsewhere on its events (`settings`): a choice made in one view, in the browser or in the CAD app, holds in every view, across reloads
and restarts. A notice dismissed or a What's new seen is only ever added to what is kept, so two views putting back
what they read never undo each other. Settings that cannot be read show a notice again; nothing fails.

The theme was the tab's alone before it was the person's (`settings.appearance` in the tab record). Once a page has
read the person's settings and they hold no theme, a tab whose record holds Light or Dark gives it to them, once; a
person who chose already keeps theirs, and the tab's copy then follows it. An engine of an earlier release, which
keeps no theme, leaves the theme the tab's.

## localStorage

Nothing goes in localStorage: a value that depends on a file, a tab or a person's
choice belongs in the tab record. One exception: a share's page has no server to keep
the person's own settings (`settings.json`, the same for every CAD view where there is an
engine), so its theme is the tab's (the tab record's `appearance`), it keeps the Background, Navigation and Show grid for the
page alone, and the language chosen in Settings in this browser's
localStorage, under `text-to-cad:language` (`src/host/browserLanguage.js`): the same for every
share this browser opens, as the server's is for every view.

## The library's pictures

The home's card pictures are not browser storage: the server draws one of a file when a page shows it, once per
version -- but of a KiCad board or schematic, which the page's own reader draws, so the page takes that one when the
file's view settles (`useModelThumbnail`, once per revision) and hands it to the server -- and keeps it in its cache
folder, one picture a file, replaced in place by the next and shown only while the file is the version it was drawn
of. The page asks for a picture by the row's token (`?v=`), so a new picture is never hidden by an older
one in a cache.

## Projects

A project (a folder a person opened as one: the home's Import › Folder, a standalone document's Import its folder as
a project, or `cad viewer <folder>`) is not browser storage either: it is an entry of the library in the server's
state folder, which every CAD view reads, with the files a person opened or pinned. Nothing is written to the folder
itself, and removing a project forgets its entry alone.
