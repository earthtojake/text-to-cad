# @cad/ui

The shared React interface for text-to-cad. `FileViewer` is the complete file view:
one file by its absolute path (`/a/b.step`, `C:/a/b.step`, `/`-separated in every
app), or the host's home with none, under a navbar — the logo that leads home, the
panel's toggle, the project the file is in and the file's name, the file menu, Donate, Discord and Settings — with the file's
content and the loading and error states ([FileViewer](docs/file-viewer.md)).
`CadViewer` (`@cad/ui/cad-viewer`) is the viewer every app shows:
FileViewer over a CAD client, with the seven CAD renderers, the home (the projects and the
documents opened before), the search of every document (⌘K) and the standard loading and
missing-file pages. `apps/web` and `apps/mcp` consume both through the package's compiled
exports; a host's own project, session and window layout remains application code.

The viewer's tools, panel, settings, tooltips and keyboard follow two binding documents, the same in
both apps: the [design system](docs/design-system.md) (the tokens, the two scales, the components, touch)
and [the viewer's layout and patterns](docs/viewer-ux.md) (what goes where and why, the patterns). A change to
that chrome changes them first. The CAD app's surrounding host controls
remain its own.

**The viewer is read-only.** It writes no document's content and no file of one (an export is a download of a new
file). The one thing it takes away is a document a person deletes from the home, asked first. Changing a design belongs to the agent and the code, and every
viewer tool (Select, Measure, Draw, Quick Edit, the filters and displays, a pose of the Joints, the Params tab) exists
to show the person the design and to give the agent feedback. A model's **Params** tab
([Parameters](docs/viewer-ux.md#parameters)) draws the model at other values of the named numbers its script declares
(its document's `parameters.preview`, `POST /api/documents/<id>/preview`): the engine builds it for this page
alone and writes nothing, and the preview is never the document (what Export, a snapshot, another page or the agent
reads). The values chosen go to the agent in a prompt, as a pose goes with the prompt's view: Quick Edit's Params
chip, their line of the prompt asking the agent to set them in the code; the page then reads the rebuilt document as
it reads any new version. A document whose backend holds no build of it (an `.xbf` read from a file, a share), whose
document then has no `parameters` preview, shows its parameters read-only.
A GSL model's Params tab is its `@range` sliders: a draft is drawn at once through the field's own
uniforms (nothing built, nothing asked), and nothing saves it: nothing writes a `.gsl` file but the
agent, and every Quick Edit message sent while drafts differ names each (`r = 10.5 (was 8.0)`).
The model is shaded. Its mid-right column holds Detail (Full, Balanced or Fast), Projection and Clip.
Detail defaults to Balanced and can also be changed in Preview's settings.

## Ownership and dependencies

UI may import `@cad/core` and browser-safe React dependencies (the feedback dialog's picture of the page is
`modern-screenshot`'s, MIT, which reads only the page). It must not
import an application, Node services, desktop IPC schemas, app stores,
or `window.textToCad`. Hosts inject file access, capabilities, navigation,
persistence, appearance and CAD services. Importing a package starts no polling,
workers or host storage writes and changes neither document title nor theme.

Shared UI is platform-agnostic: components must not detect web versus the CAD app
to choose their behavior. Express environmental differences through injected
capabilities and app-supplied named slots. React, DOM, canvas and responsive
layout remain shared; operating-system details and app workflows belong to the
host. Follow [the feature-extension workflow](docs/viewer-host.md#adding-a-shared-feature)
when introducing a new integration.

The design system's type is [two scales](docs/design-system.md#the-type-scale) of three sizes and a heading, each
on a fixed line height ([src/styles/tokens.css](src/styles/tokens.css) and
[src/styles/globals.css](src/styles/globals.css)). A desktop's, the reference: `text-tiny` 11/16 (tooltips, shortcut
hints, small metadata), `text-xs` 12/16 (the view's panel, Quick Edit, the sub-toolbars, and every menu,
dropdown and context menu), `text-ui` 13/20 (app chrome: the navbar, dialogs, the Home; the default, which
`text-sm` and `text-base` resolve to for shared and host controls) and `text-heading` 15/20 semibold (the one
heading). A phone's (the viewer's mobile layout, under 600px) takes each step 2px up: 13/18, 14/20, 15/20 and
17/22. Hosts apply `text-ui` to their body; FileViewer also sets it at its own boundary.
Document headings and code retain their content styles. The menu (`DropdownMenu`, every value picker's list
too: `ValueDropdown`), context-menu and tooltip
primitives set their own size and line, including checkbox/radio items and submenus, portals included;
consumers do not add per-menu font-size overrides. These defaults belong to the primitives, including the CAD
app's host-level equivalents.
Viewer hover hints use `TooltipHint` from the shared tooltip primitive, with
`text-tiny` text (11px; a phone's 13) and a 400ms delay. Use short action names, omit redundant hints on
obvious or already labeled controls, and show full tree/field names only when
clipped. Native HTML `title` attributes are not used for interface tooltips.

The token uses rems so a host's UI scaling still works without changing the
normal 16px root or shrinking layout spacing.

The model area takes the person's Background: the
scene, its overlays and a 2D view's paper are drawn in the viewport's theme (`@cad/core/lib/viewportTheme.js`, the
scene's colours written once), the chrome in the app's ([the palette](docs/design-system.md#the-palette),
[the viewport's scheme](docs/design-system.md#the-viewports-scheme)).
Every control's label is `FieldLabel` (muted), its value the foreground.

File-tab chrome uses normal-weight type. The navbar's file name, the panel's rows, and
filter matches use muted/primary text color for emphasis, never bold weight. The
view's panel's lists — every one of them, the Model, the Links, the Parts, the Nets, the Hierarchy,
the Layers — share the STEP/xbf Model tree's base components (`primitives/tree-row.jsx`'s row, slot,
name, detail and heading, `primitives/tree-filter.jsx`'s search highlight and count, `VirtualRows`),
never a view's own, in the panel's 12px text, one glyph slot a row
([the panel's trees](docs/viewer-ux.md#trees)). Both inset
row backgrounds 5px from their horizontal edges, including selected, hovered and
filtered rows; nesting adds indentation inside that gutter.
Moving between documents is the navbar's, the keys' and the search's, never the panel's: a document in a project
has the project's name before its own in the navbar, which goes to the project's page on the home at the document's
folder (a link, where the host gives it an address); `[` and `]` step to the previous and next file of that folder
(`file-viewer/projectKeys.js`), in the order its page listed them as the person came to them, held while they stay
among them (`cad-viewer/CadViewer.tsx`); and ⌘K (Ctrl+K) searches the project on screen and every document of the library
(`search/DocumentSearch.tsx`). The browser's tabs are the
viewer's tabs: a document or a project opens in a new one from its link, Open in new tab, or ⌘Enter. A file's controls are
the viewer's own: the tool strip at the view's top centre, the tool in hand's sub-toolbar
under it, and the one panel docked over its left edge, the picture keeping the whole window and nothing moving as it
opens or shuts (a mouse resting on its collapsed toggle peeks it over the view, a floating card, pinned only by the
toggle). The panel is a frosted surface that reads as the navbar beside it (`docs/design-system.md`).
FileViewer is mobile below 600px of its own width; progress indicators use this same
breakpoint. The panel never scrolls sideways: Joints' labels truncate to preserve its
sliders and inputs.

React, ReactDOM, Three.js and Lucide are host-supplied peers. React 18 and 19
are supported: the web viewer and the CAD app use React 19.3.1. Each
host must resolve one copy of each peer in its browser bundle. Web uses Vite
deduplication so shared imports use its host React and Lucide versions;
these peers are not bundled into UI.

```text
src/
  host/              explicit host ports, prompt actions and React binding
  annotation/        the drawing tool's (Draw: freehand and shapes) session, toolbar and ink geometry (its 3D ink is renderers/kit/tools/annotate)
  cad-viewer/        CadViewer (FileViewer + the seven CAD renderers + the home), and a CAD client as a FileSource
  file-viewer/       FileViewer, typed source/renderer contracts, the document lifecycle hook
    navigation/     the navbar, its logo and links, Settings and the community buttons, the file menu
  library/           a host's home: its places (Recents, Starred, each project) and their documents, to open again, and their pictures
  search/            the search of every document (⌘K), over a document and the home
  renderers/
    kit/            the frame every viewer file shares: viewport, tools, panels, Display settings, status
    xbf/            the xbf renderer (id `xbf`): a model, held or its .xbf, and a STEP: model tree, Params, Joints
    robot/          URDF and SRDF: Links and Joints
    mesh/           mesh files: STL and 3MF triangles, a GLB's native scene
    field/          a GSL model, drawn as its field: marched in the view, with no mesh of it
    dxf/            2D drawings
    workspace/      a viewer file's CAD service, its commands and its prompt resource
    harness/, shell-harness/  surfaces the browser suites drive
  primitives/       shared controls: buttons, menus, the value dropdown, sheets, tooltips, tree rows
  lib/              browser helpers, and the viewer's keys as one table (shortcuts.js)
  loading/          the one loading indicator: a step line over a thin bar
  styles/           canonical tokens and component CSS
  assets/           lightweight UI assets
dist/               generated ESM, declarations, CSS, assets and worker modules
```

The marks' provenance is [src/assets/README.md](src/assets/README.md);
the DXF and robot renderers' fixtures are described beside them
([dxf](src/renderers/dxf/__fixtures__/README.md), [robot](src/renderers/robot/__fixtures__/README.md)).

`FileViewer` has no concrete renderer imports. A registration describes matching,
priority, asynchronous preparation, lazy component loading and disposal.
Each app registers only the file types its source supports. A renderer's code
loads when a file selects it; adding a renderer does not add a branch to FileViewer.
The registry rejects duplicate IDs and ambiguous matches.

This package ships the viewer renderers. A renderer only one app registers is
that app's own, built on the same public `defineFileRenderer` contract (see
[renderers](docs/renderers.md)).

A host that opens arbitrary files registers a fallback renderer (`fallback: true`) for the
types nothing else matches.

```tsx
import { FileViewer } from '@cad/ui/file-viewer';
import { createDxfRenderer } from '@cad/ui/renderers/dxf';
import { createMeshRenderer } from '@cad/ui/renderers/mesh';
import { createRobotRenderer } from '@cad/ui/renderers/robot';
import { createXbfRenderer } from '@cad/ui/renderers/xbf';
import '@cad/ui/tokens.css';
import '@cad/ui/styles.css';

// One viewer renderer per file family, sharing one client and one preference source.
const renderers = [createDxfRenderer({ client, preferences }), createMeshRenderer({ client, preferences }),
  createRobotRenderer({ client, preferences }),
  createXbfRenderer({ client, preferences })];
// The host supplies storage, actions, navigation and environmental ports.
<FileViewer file={selectedFile} host={host} renderers={renderers}
  state={state} onStateChange={setState} />;
```

Public entry points include `/host`, `/file-viewer`, `/tab-store`, `/navigation`,
`/renderers/dxf`, `/renderers/field`, `/renderers/mesh`, `/renderers/robot`, `/renderers/xbf`, `/renderers/workspace`, `/file-viewer/presentation`,
`/cad-viewer`, `/catalog`, `/links`, `/library`, `/consent` (Settings' Telemetry switch and its state), `/whats-new` (the What's new dialog, its notes and when it shows), `/update` (the update button, `useUpdate` behind it, a failed update as the viewer's alert, `updateAlert`: its words by its cause, and the project's notices in the same card, their dismissals kept in the person's settings, `noticeAlert`), `/i18n` (the locales and the translation hook), `/i18n/locale` (which locale a person reads in, with no dictionary: for a page that says a few words before anything else loads), `/build-id` (what a Vite config names the build with), `/utils`, `/primitives/*`,
`/shell` (what every page with an engine does alike over its `Workspace`: the person's settings, cad's update, the
appearance, and the host's ports the engine answers), `/tokens.css`, and `/styles.css`. `/catalog` (a document's
`FileSource` over the CAD service, the file menu's actions over the workspace, and the one spelling of an absolute path: `normalizePath`, `baseName`,
`joinPath`) and `/links` (the navbar's link defaults) are pure modules, with no React, for a
host's adapters and their unit tests.

A CAD host composes `CadViewer` rather than FileViewer and the renderers: it hands
over its CAD service, its engine's workspace, where it keeps the view's history (`history`: the browser's address,
or memory), its ports, its tab store, and what it wants told of what is on screen (`onShown`). What both apps do
alike over the workspace is the shared shell's (`@cad/ui/shell`).

```tsx
import { CadViewer } from '@cad/ui/cad-viewer';
import { createMemoryHistory } from '@cad/ui/host';
import { useViewerShell } from '@cad/ui/shell';

const shell = useViewerShell({ workspace, tabStore, system, preferred, clipboard, origin, update });
const history = createMemoryHistory({ document: '', place: { view: 'recents' } });
<CadViewer client={client} workspace={workspace} history={history} tabStore={tabStore} live={live}
  host={{ ...shell.host, clipboard, promptContext, environment }} onShown={shown => {}} />;
```
Declarations are owned here; apps need no ambient shims or aliases into this
source tree.

The viewer's drawing tool (Draw: freehand and shapes) is native ink projected into the model, with no drawing
SDK and no persistent storage. Read [annotation](docs/annotation.md) before extending it.

The required host contract, typed prompt bundles, delivery receipts and host
chrome slots are documented in [viewer host](docs/viewer-host.md). Clipboard
and page reload implementations live in the apps. Shared UI performs no
raw transport, clipboard discovery, host storage or page-navigation effects.

## Lifetimes and state

`FileSource` describes what a view reads, by absolute path: `stat` (one file's
metadata) and, where the host's files can be browsed, `list` (a folder's entries)
and `search` (the files under a folder, saying when it stopped early). It reads and
never writes. The file menu's Copy path and Reveal come from the separate
`FileActions` port; a missing method remains unavailable, and listing never filters
entries by renderer support.

FileViewer opens a file's document when the file is shown, and again only on `reload`:
its renderer follows the file's changes in place. A late answer to an aborted read is
discarded.

A source has a stable `id` independent of a server's ephemeral port. A saved view is
scoped by file path and renderer, and a document by source, path and reload
generation. Changing source or file aborts
pending preparation, releases prepared assets, and discards stale async results.
A renderer owns its viewport and resources; the host owns its CAD client. Last
render-session disposal releases shared worker leases. One viewer cannot replace
another viewer's cache provider or camera state.

The host owns where state lives; the package owns what it is. Everything the
viewer keeps is one tab record (`@cad/ui/tab-store`: the tab's settings and
the view of the file on screen — its camera, Display settings, Preview's Render settings,
its playback settings and the renderer's own slices), thrown out with the tab and kept across a reload. Leaving a file, for
another or for the home, sets its view aside for the page, which gives it back as the file is
shown again (`CadViewer`), and an update of it keeps what still fits the new revision. The web keeps it in `sessionStorage`, the CAD app in
memory, one record per view; both hand `createTabStore` one
synchronous read/write adapter and take `FileViewer`'s state from it. The tool in
hand, the selection and measurements are never stored. Capabilities determine menus:
the file menu offers only what `FileActions` can perform.

## Development and verification

From the repository root:

```sh
npm ci
npx --no-install playwright install chromium
npm run build:packages
npm run typecheck --workspace @cad/ui
npm test --workspace @cad/ui
npm run check:boundaries
```

`check:boundaries` also holds `src/renderers/kit` format-blind: it imports no renderer
and names no file format ([Kit](docs/cad-renderer.md#kit)).

Rebuild shared packages after editing them; hosts resolve `dist`, never `src`.
Install the npm Playwright browser even if Python Playwright's (the viewer's launch
smoke test's) is already installed; they may require different Chromium revisions. On Linux, add
`--with-deps` to the browser install command if its system libraries are absent.
The Node runner caps file concurrency at four so JSX transforms and Chromium
setup do not compete with one process per host CPU. The UI suite includes Node
helper tests, React component tests and real Chromium
integration tests for renderer preparation, file and source changes,
multiple instances, cancellation and disposal. App integration and packaged
runtime checks remain with their hosts, and so do the tests of a host's own
renderers. See [renderer contracts](docs/renderers.md) for what a host renderer
may rely on.

## CAD document updates

A document is what a person reviews: a file in a format the viewer reads, or a model the engine built from
code. The viewer exists so that a person can review an agent's subjective output and answer it through the
tools, annotate, select and quick edit; every renderer serves that review.

A STEP opens in the model renderer (`renderers/xbf`), as a model's `.xbf` does: the page
reads its file's bytes through the host's documents (`client.documents`, read by the one document hook,
`renderers/workspace/useDocument.js`; an engine's are `GET /api/documents/<id>/file?name=`) and derives its structure
and one buffer per part in the page; it reads no source or sidecar. A
rebuild reaches the view as the document's next version (its `watch`), and only the parts the edit changed are
fetched. Both the tools view and its independent Preview draw the engine's meshes.
The Model tab's tree shares the panel's row and filter primitives. Its rows are the
document's assemblies and parts, a part a leaf whose faces and edges the viewport picks;
its expansion controls viewport selection, and its filter searches
names without expanding anything. See [the engine document renderer](docs/cad-renderer.md#engine-document-renderer)
for selection, isolation and references.

A CAD file's controls are the shell's chrome over the viewport. The tool strip at the top
centre holds the file's tools — Select (a STEP's selection filter the chevron after it), Draw (one plain button; its
row under the strip holds the freehand and shape tools) and Measure, where the file supports them.
No rule parts the strip, at Figma's toolbar's proportions (a 40px bar of 28px tiles 5px in; a phone's tiles 36px).
How the picture is drawn is the display column's, centred on the viewport's right edge (`kit/shell/DisplayColumn.jsx`),
for every 3D file and a board: a 3D view's Style and Projection, then the model's effects, Clip and, when parts can
separate, Explode, each opening its slider row in a popover to the left of its button, taking up no tool; a GSL
model's Detail, Projection and Clip; a board's Side and Style. See [the display column](docs/viewer-ux.md#the-display-column)
for the file-specific choices. The navbar holds a 3D view's or a board's Preview, and Settings the person's
Background, Navigation and Show grid. The corner at the top-right keeps only the camera's own control: a 3D view's
axis balls or cube (the person's Navigation) on a desktop, or a flat view's one "100%" zoom dropdown. The strip holds
tools only, and a phone's More only the tools that do not fit it. On a phone, drag and pinch navigate a 3D model: its
picture has no corner control. The bottom row is Quick Edit's alone. The tool in hand's
controls hang under the strip, its sub-toolbar (`kit/tools/SubToolbar.jsx`):
Draw's one scrollable row (the tools that put ink down; then the Eraser, Colour, Stroke width, Placement, Undo, Redo
and Clear); Measure's chips.
The view's one panel, docked at the left, whatever the tool
(`kit/shell/FlatPanel.jsx`): one head row, as Figma's Layers panel's — a tab per part of the file's structure (a STEP's or
an .xbf's Model, a robot's Links; a board's Parts, Nets and Layers, a
schematic's Parts, Nets and Hierarchy, a drawing's Layers), then, only where the file has them, its Params, Joints and
Animation (`ToolPanel`s; their rows `kit/inspector/panelRows.jsx`), then Search, an icon that turns the head's row into the one search box, in the tabs' (or the title's) place, nothing under
it moving, its results one tree's hits or, where several tabs are searched (a board's, a schematic's), one list grouped
by tab (one tab is a plain title, in the tabs' own block, so the head never changes height) — its lists at its full height, in one
12px text size and 28px rows, a row's one glyph on the 16px line and its name 32px in. What is picked is read in Quick
Edit's chip list (each reference its kind and key facts: `kit/inspector/inspect.js`'s descriptions); the hover tip over
the canvas is the frame's (`kit/shell/ViewFrame.jsx`). Open, the panel stands over the picture's left edge and nothing
moves for it, a fit framing the model on the whole view as if it were shut; collapsed, a mouse
resting on its toggle peeks it over the model, a floating card 4px in from the edges, its content where the docked
panel's is, kept nowhere and pinned only by the toggle (`kit/shell/usePanelPeek.js`); until the
person opens or closes it on a file, it follows the view, collapsed where under 640px of the view would stay clear, never
written, and after that their choice holds on that file at any width (`kit/shell/sidebars.js`); it is 216px wide
(budgeted for three tabs) until its grip sets another width, from 200 to 480px at any window width, its toggle the navbar's, right after the logo (`file-viewer/panelToggles.js`; ⌘\); on a
phone the toggle opens it as a sheet from the left (`primitives/sheet.jsx`). How it shares the page is one frame
(`file-viewer/panelFrame.jsx`, on `file-viewer/PanelSurface.jsx`), which the home's sidebar mounts too: the same
panel over the home, holding its places (`library/LibrarySidebar.jsx`). Both end in their scroller, with nothing
pinned under them.
Its tabs stay mounted, so a tree keeps its scroll and expansion;
only what is on screen does background work. What is picked is Quick Edit's chips. Links is
the description's link tree, with the Model's rows and search box; see
[robot links](docs/cad-renderer.md#robot-links).
The binding [viewer layout and patterns](docs/viewer-ux.md) defines tool lifecycle,
the view's panel, mobile layout, keyboard scope, tooltips
and Preview, and the binding [design system](docs/design-system.md) section density, the components and touch.
RendererShell owns the strip and its sub-toolbar at the top centre of the window, the
panel docked at its left (the strip and Quick Edit centred on the window over it), Quick Edit's bar at the bottom and the
axis balls or the cube alone at the top-right on a desktop, and the display column at mid-right. Preview (preview
mode) is the shell's own, the one place Render is drawn — whatever the file's display mode,
which has no Render — and takes the whole page, the navbar and the strip with it, in every
host; in the navbar's place its own bar, on the frosted surface, names the file and holds Display
(Orbit, off at every entry, and its speed, then Render's settings, sliding in from the right
edge) and Exit preview, fading with the playbar while the pointer rests; for a file with
routines, Preview's own playbar sits under the model. Routines play in the tools view from the panel's
Animation tab (a mechanism's motion from the top of its Joints tab; Speed and Loop its rows, its scrubber's start
the rest pose), and from Preview's own playbar in Preview. Preview and the tools view are two views,
each with its own viewport, scene, camera, pose and routine over the page's one GPU device:
Preview starts from the model as authored and leaves the tools view's state untouched, and
leaving it throws Preview's away and gives the tools view back exactly as it was
([Preview](docs/viewer-ux.md#camera-animation-and-preview); its mechanism,
[Preview and the camera](docs/cad-renderer.md#preview-and-the-camera)). Keep app-specific
effects in the [host contract](docs/viewer-host.md), not in renderer components.

One per-file settings store serves controls, live commands and persistence.
Presets use the canonical grouped schema; see [Display modes](docs/render-mode.md), and
[render types](docs/render-types.md) for the rule that shared viewer code never asks what a
format is, and the format → icon map it does read.
Expensive changes use [staged viewport updates](docs/view-updates.md): controls
remain authoritative, preparation is replaceable, and captures await presentation.
The camera is part of the file's view: a refresh restores the one the file on screen
was left at, a file the page left is shown again at the one it was left at, and opening a file
the page has not shown fits it.

Authored material color, finish and opacity are read-only in every style. There
is no Materials editor or persisted material override. See [View styles](docs/render-mode.md) and
[loading](docs/loading.md).

The navbar leads, on every page, with the logo (the C mark, over the home and over a document alike), which is the
way home wherever the host has a home: a link to it where the host gives it an address, a button otherwise, with a
hint saying so; over the home it goes back to Recents. The panel's toggle follows it, over a file with a panel and
over the home, so the logo never moves. At the navbar's right, Donate and Discord (on a desktop, where the host links
to them and the person has not hidden them), then the account where the host's pages are a service's, then Settings,
a cog (⌘, or Ctrl+,) that opens the person's settings in a dialog of sections (Appearance, Language, Privacy,
Community, Updates, About, its About holding the version, Send feedback, a new issue titled "Feedback: " where the host
has a tracker, and GitHub: [Settings](docs/viewer-ux.md#settings)). A host with no home (a view that shows one file
alone) has the logo open Settings too. Where the host keeps the view's own history (the CAD
app's views), Back and Forward follow on a desktop (a phone has no room for them), disabled where they have nowhere to go. It names the
project the file is in (a folder tile on a phone) and the file (no glyph), and offers its ⋯ menu (Copy path; Open in new
tab where the host can open a page beside; Open in,
a submenu of Browser where the host has one and Finder, File Explorer or File manager; then
Export, a submenu of the formats; then Search documents (⌘K) where the view has a home, Previous and Next in
project, `[` and `]`, or for a document in no project
Import its folder as a project; a model's Copy path and file manager act on its script). They share one look: transparent until the
pointer is on them or their menu is open, with no tooltip but the logo's. At the right is only what a host
or a file adds: a dismissed alert's icon, Donate, Discord, the account and the Settings cog (above), the view's own,
which it portals into the navbar's view slot (a 3D view's or a board's Preview), then the host's actions (`CadViewer`'s
Not live mark while its engine is away) and its update button. The navbar is there in every host; only Preview, which draws its own bar, and a compact view
are without it. With no
file a view shows the host's home under the same navbar (the logo, which goes to Recents, its sidebar's toggle,
Back and Forward where the host keeps the view's history, the home's own search and Import, a file or a folder opened as a project, then Donate, Discord, Settings and the host's actions; the place's title, not the navbar, says where the person is): a
sidebar of places (Recents, Starred, each project), which is the viewer's panel
over the home (pinned, collapsed, peeking, a phone's sheet), and the place on screen (a project's: one folder of it,
its subfolders then its files, under the folder's path), its
documents as Figma-style tiles with their pictures or as a table of rows, shown, sorted and laid
out from its heading row, each with its star and a ⋯ menu (Open, Open in new tab, Star or Unstar, ending in Delete…, asked first; nothing
forgets a file and leaves it); a card is a real link where the host gives documents an address
([the home](docs/viewer-ux.md#the-home)). A file that
does not exist shows "File does not exist" and its path, and any other failure to open
"Could not open that file" and why, each with Go home where the host has a home; a file that goes while it is shown
says the same as the engine says it is gone (its document's `watch`, the view opening it again), its project's name
kept, and opens again once it is back. A
renderer's loading and update status is its own, in its viewport. An error appears as a
card centred over the whole view (no panel moves it); a failed update the
model survives can be dismissed, leaving the previous version to inspect, and the card's own
icon, the first of the navbar's right-hand controls for as long as the alert stands,
toggles it: it brings it back, or puts it away as its X does.
Retry reloads only the selected renderer; Report bug, where the host sends reports
(`ViewerHost.feedback`), opens the feedback dialog on Bug with what the card says attached, with the
file's name and no path of the machine; Settings' Send feedback opens the same dialog. The card's Details have a copy icon at their top-right corner, which
copies all of them through the host's clipboard.

The native `.kicad_pcb` renderer lives in `src/renderers/board/`, using the same file service,
selection, Measure, annotation and Quick Edit host capabilities as the other renderers. A board has Preview as a 3D
file has (the same navbar button, bar, settings, less Part colours, and camera), showing the board as it is
made, lit, in a view of its own (`board/BoardPreviewView.jsx` over the kit's `usePreviewFrame.jsx`); its tools are
untouched by it.
It draws the core plot payload, which the page makes itself from the board's project files on every host (its
document's files, through [the document hook](docs/cad-renderer.md#a-document-on-screen-the-document-hook) with
`board/boardReader.js`: `@cad/core`'s KiCad reader in its Worker; no server is asked for a plot), and plots again
when any of them changes where they can (an engine's, its document's next version); a reader stopped at its
deadline is its own alert, and its Export is its document's (an engine's export jobs). It needs nothing of a host but
those files. Authoring and DRC belong to KiCad and the
`cad` command; a Quick Edit of a board or a schematic carries no snapshot packet (cad draws no still of either).
The `.kicad_sch` renderer, `src/renderers/schematic/`, is the same flat plot view from the kit
(`kit/viewport/usePlotView.js`, `kit/inspector/CircuitTree.jsx`, `kit/tools/select/SelectFilterMenu.jsx`),
plotted in the page a sheet at a time from its hierarchy's sheet files (`schematic/schematicReader.js`: the
hierarchy's index with the sheet on screen, each other sheet from the same document as it is shown): its Parts, Nets and Hierarchy in the view's panel, the Hierarchy and a sheet symbol's double-click
to move between sheets (each keeping its view for the session), drawn in the viewport's Background (Settings → Appearance), never the app's theme; ERC belongs to the
`cad` command.
