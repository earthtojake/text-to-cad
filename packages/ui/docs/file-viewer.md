# FileViewer

`@cad/ui/file-viewer` exports the complete file view: one file by its
absolute path, under the navbar, with the project it is in (its name
in the navbar, and `[` and `]` through its documents), renderer loading, and the
loading and error pages.
It imports no concrete renderer. Applications compose registrations from the
separate `@cad/ui/renderers/*` entry points and their own
`defineFileRenderer` definitions ([renderers](renderers.md)). A CAD host composes
`CadViewer` (`@cad/ui/cad-viewer`), which is this component with the seven
CAD renderers, the home and the standard error pages ([viewer host](viewer-host.md)).

```tsx
<FileViewer
  file={selectedPath}   // absolute; null is the host's home
  host={viewerHost}
  renderers={registeredRenderers}
  state={viewState}
  onStateChange={persistViewState}
/>
```

See [ViewerHost](viewer-host.md) for required host services and prompt delivery.
Create sources and registration arrays at their owning workspace or tab
lifetime. Changing their object identity cancels outstanding document work.
`source.id` is a stable identity, independent of a server's temporary port. Every
path is absolute and `/`-separated (`/a/b.step`, `C:/a/b.step`); containment and
authorization remain in the host service. The host controls navigation
(`navigation.openFile(path)` where the view can show another file, and `home()` where it
has a home; a view that shows one file alone has neither, and no project) and keeps
`FileViewerState` in its tab store (`@cad/ui/tab-store`; `useTabViewerState`
derives it): `renderers`, under encoded `[file path, renderer ID]` keys, each the
file's view.

A source reads files and never writes them. `stat(path)` answers a file's metadata; it
browses no folder: moving between files is the project's (`project`, below). What the file
menu offers is the host's separate `fileActions` capabilities. Sources receive an `AbortSignal` for each read;
noncancellable reads still check the signal before returning. A renderer that
acquires a resource (a URL lease, a worker) returns its release as the prepared
document's `dispose`; FileViewer calls it on navigation, reload, cancellation and
unmount.

Use `defineFileRenderer<T>` to keep the prepared payload paired with its lazy
component. A definition supplies `id`, numeric `priority`, `matches`, `prepare`,
and `load`, and optionally `fallback`. Larger priorities win. This package's renderers are each a document
type's view (`DocumentTypeView`): in place of `matches` a view names the document types it draws by their ids
(`types`), and its registration takes a file of one by that type's extensions, the registry's
(`@cad/core/lib/documentTypes.generated.js`), at its path or its name: a document no computer holds (a hosted
service's) has no path but its id, and its own file's name says what draws it. A view also says what it offers
of a scene (`features`), its icon in a list of files (`icon`) and whether its page draws the document's picture
for the home (`picture`): [the page's half of a document type](render-types.md).
Duplicate IDs and equal-priority matches
produce explicit errors. At most one registration may declare `fallback: true`;
it runs only when no ordinary registration matches. Registration construction
and matching do not load the component.

`prepare` returns `{ data, dispose? }`. FileViewer opens a file's document when the
file is shown, and again only on `reload`: a renderer follows its file's changes
itself (every CAD renderer loads the next revision behind what is on screen). A CAD
file's controls are its own, over the viewport: its tool strip and the tool in hand's
sub-toolbar, with its panel docked beside it
([the panel](viewer-ux.md#the-panel)). The renderer draws the file's [display column](viewer-ux.md#the-display-column)
in the viewport. A 3D view or a board portals Preview into the navbar. Preview draws its own bar.

Below 600px of its own width FileViewer is mobile (`useViewerMobile`). The width is a
breakpoint boolean, never a pixel value, so a resize within one layout does not
re-render the renderer. Its root says which (`data-viewer-layout`), and the page's stylesheet reads it: a phone's
type and touch targets a step up, page-wide, so a menu portalled out of the view matches it. Only the page's own
viewer says so. A viewer that is not the page's (one drawn small, or out of sight) pins its layout (`layout="mobile"`
or `"desktop"`), measures nothing and carries no `data-viewer-layout`, so the page's type never follows it.

A renderer is handed, besides its document: `onNavigationActionsChange`, for its
nav-row actions (`FileNavigationAction`, with an optional shorter `hint`), hidden
while it reports `onReady(false)`; `appearance`; and `onOpenFile(path)`, which shows another file, by
its absolute path, in this view (a robot's mesh), absent where the view shows its file alone. Its loading and update status are its
own to show: a CAD renderer shows them in its viewport. Host-specific pages are supplied through `presentation`,
without duplicating the view's placement: `home` is a host's own page for a view with
no file (every CAD host's model library), under the navbar; `loading`; and
`error({ message, missing, error })` for a file that will not open, `missing` when it does
not exist, `error` what the source raised (a host reads its own fields on it). Per-file renderer state is also accepted during a departing renderer's
cleanup, while it still belongs to the same source.

## The navbar and the project

The navbar is drawn over every file from the moment one is asked for, and over the
host's home — there the logo, the home's sidebar's toggle, Back and Forward where the
host keeps the view's history, the home's own controls (its search and Import, which it portals into the row's
right slot, `navbarSlots.js`), and the right end's controls as they stand over a file, less the view's — never for a `compact` view (a
small inline view), and not while a renderer says its
Preview is up (`RendererViewProps.onPreviewChange`): the viewer's Preview draws its own
bar in its place and gives it back as it closes. Over a file, left to right:

- the text-to-cad "C" logo (the same 16px mark over the home; a host's own `mark`, a hosted service's, is drawn in
  its place). Where the host has a home (`navigation.home`) it is Home, its hint "Home", and it opens no menu: a real
  link where the host gives the home an address (`navigation.hrefOf({ home: { view: "recents" } })`: a plain click
  goes home in this view, ⌘ or Ctrl, Shift and a middle click are the browser's, a new tab), a button otherwise. Over
  the home it goes back to Recents. A host with no home has the logo open Settings instead
  (`navigation/SettingsDialog.jsx`, as the cog does), its hint "Settings"; with no Settings either, there is no logo;
- the panel's toggle, after the logo, where the page has a panel (`panelToggles.js`, said by the panel's frame,
  `panelFrame.jsx`: a file's view's, and over the home its sidebar's): the strip's
  28px tile, the same neutral button open or shut, which shows and hides the panel (`⌘\` or `Ctrl+\`), a mouse
  resting on it peeking the collapsed panel over the view. The logo leads because it is the way home and keeps one
  place on every page; the toggle is only where there is a panel;
- Back and Forward, where the host keeps the view's own history (`history`, a
  `ViewerHistory`: the CAD app's views; a browser's page has its own and hands none): two
  arrows, each there always and disabled where it has nowhere to go;
- where the document is in a project (`project`), the project's name and a slash, muted (Figma's
  location before a file's name): a press goes to the host's home at that project (`project.onShow`). Where the
  host gives that page an address (`project.href`) it is a real link: a plain click is `onShow`, and a modified
  or middle click, or the link's menu, the browser's new tab. It truncates as the row narrows, down to 80px; under
  that, and on a phone, it is a control-sized folder tile named by the project: the file's name keeps its width,
  up to 65% of the row;
- the open file's name, alone: plain text, no glyph, no chevron, and no menu of its own;
- the ⋯ file menu, from the document itself outwards: Copy path, Copy link; Open in new tab
  (`navigation.openBeside`, `{ document }` the document on screen; "Open in browser" where its `kind`
  is `browser`, and left out where Open in's Browser is there already); Open in, a submenu of Browser
  (`fileActions.perform.browser`) and the file manager by its name (Finder, File Explorer, File
  manager: `reveal`); then the host's own items (`fileMenuItems`: the viewer's Export submenu); and
  last, after a rule, other documents and the project: Search documents with its key at the right (`onSearch`:
  every document, where the host has the search), then Previous in project and Next in project, their keys `[` and `]`
  at the right, each off at its end (a project of more than one document), or for a document in no
  project, Import its folder as a project (`onImportFolder`, where the host can: its chooser,
  starting at the document's folder, so the person picks the level). Each only where the
  host's `fileActions` can do it (Copy path and the file manager need a file on disk, which a
  model by its id has not), and no ⋯
  where there is nothing. The menu and its submenus are shadcn's own width.

The logo, Back and Forward, the project's name and the ⋯ are one kind of control: transparent
at rest, the same accent background while the pointer is on it and while its menu is open, and a
pointer cursor. Only the logo has a tooltip ("Home", or "Settings" where there is no home), and the project's
folder tile (its name).

At the right, left to right, only what a host or a file adds: a renderer's actions; Donate and Discord
(`navigation/CommunityButtons.jsx`), on desktop layouts, each where the host links to it (`links.donate`,
`links.discord`) and the person has not hidden it in Settings' Community (`community`); Feedback
(`navigation/FeedbackButton.jsx`), on desktop layouts, where the host sends reports (`feedback`); the account, where the host's
pages are a service's that people sign in to (`AccountMenu.jsx`); the Settings cog (`navigation/SettingsButton.jsx`,
⌘, or Ctrl+,), which opens the person's settings (their About holds Send feedback, where the host sends
reports, and GitHub, where it links to it); a 3D view's or a board's Preview, which the view portals into the navbar's view slot (`navbarSlots.js`); the
host's own (`navbarActions`: `CadViewer`'s mark that the view is not live); and last, outermost, the host's update
button (`update`). How the picture is drawn is the view's display column's, at the right edge of the view, never the
navbar's. Back and Forward are a desktop row's alone: a phone's has no room
for them. Nor for Preview, Donate, Discord, Feedback or Settings: on a phone the file's ⋯ moves to the row's right end,
last but the update button, and holds them as rows, Preview first (`navbarSlots.js`'s `NavbarViewRowsContext`), then
the file's actions, then Feedback, Settings, Discord and Donate. Preview's settings and Exit preview are Preview's bar's.

The view's panel is the document's own: no project list leads it. `[` and `]` move to the previous and next file of
the folder the document is in (`project.documents`, in the host's order, the home's Sort; the document on screen found
by its path or its id, a document gone skipped, nothing past either end), opened through `navigation.openFile`, the name the navbar shows kept until the host reads the document
(`projectKeys.js`). FileViewer hands the two to its view (`ProjectKeysContext`, a ref, so a project read again
re-renders no view), and the view's own keys reach them (`useProjectKey`, from `kit/shell/useViewerShortcuts.js`):
single keys, never in a field, held, with a modifier or in Preview. The ⋯'s Previous and Next do the same; both are
counted (`project_previous`, `project_next`). A view that shows its file alone (no `navigation.openFile`) has none.

`onSearch`, where the host has the search of every document (`CadViewer` mounts `search/DocumentSearch.tsx`), is
Search documents in a document's ⋯ and ⌘K (Ctrl+K off a Mac, by `environment.platform`), bound by FileViewer from
anywhere on the page but Preview, and never over another dialog ([Search](viewer-ux.md#search)). Over the home the key
and the navbar's own search remain.

The panel's frame is one for a file and the home (`panelFrame.jsx`: pinned or collapsed by the person's choice, else
by the page's width; the peek; a phone's sheet; the toggle), on one surface (`PanelSurface.jsx`: the chrome's colour,
the grip, the peek's card, one scroller for its body, with nothing pinned under it). A view's frame mounts it for the
file's panel (`renderers/kit/shell/ViewFrame.jsx`) and the home for its sidebar (`library/LibrarySidebar.jsx`);
FileViewer hands both the page's one peek (`PanelPeekContext`) and draws whichever toggle is said.

The browser harness beside FileViewer exercises injected renderers, source and file
changes, navigation actions, the navbar, the project's name and the file menu, the mobile breakpoint,
and resource disposal. Run it with the package test command after building the shared
packages. Chromium must be available for the browser tests.
