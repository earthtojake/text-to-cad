# FileViewer

`@cad/ui/file-viewer` exports the complete file view: one file by its
absolute path, under the navbar, renderer loading, and the loading and error pages.
It imports no concrete renderer. Applications compose registrations from the
separate `@cad/ui/renderers/*` entry points and their own
`defineFileRenderer` definitions ([renderers](renderers.md)). A CAD host composes
`CadViewer` (`@cad/ui/cad-viewer`), which is this component with the six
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
has a home, with `homeHref` its address where it has one; a view that shows one file alone has neither) and keeps
`FileViewerState` in its tab store (`@cad/ui/tab-store`; `useTabViewerState`
derives it): `renderers`, under encoded `[file path, renderer ID]` keys, each the
file's view.

A source reads files and never writes them. `stat(path)` answers a file's metadata.
What the file menu offers is the host's
separate `fileActions` capabilities. Sources receive an `AbortSignal` for each read;
noncancellable reads still check the signal before returning. A renderer that
acquires a resource (a URL lease, a worker) returns its release as the prepared
document's `dispose`; FileViewer calls it on navigation, reload, cancellation and
unmount.

Use `defineFileRenderer<T>` to keep the prepared payload paired with its lazy
component. A definition supplies `id`, numeric `priority`, `matches`, `prepare`,
and `load`, and optionally `fallback`. Larger priorities win.
Duplicate IDs and equal-priority matches
produce explicit errors. At most one registration may declare `fallback: true`;
it runs only when no ordinary registration matches. Registration construction
and matching do not load the component.

`prepare` returns `{ data, dispose? }`. FileViewer opens a file's document when the
file is shown, and again only on `reload`: a renderer follows its file's changes
itself (every CAD renderer loads the next revision behind what is on screen). A CAD
file's controls are its own, over the viewport: its tool strip and the tool in hand's
sub-toolbar, with its panel docked beside it
([the panel](viewer-ux.md#the-panel)); the view's
controls (Display, whose card holds a 3D view's Projection, and Preview) stand at the navbar's right end, portalled
into its view slot, and in Preview its own bar holds
Preview's, the navbar hidden.

Below 600px of its own width FileViewer is mobile (`useViewerMobile`). The width is a
breakpoint boolean, never a pixel value, so a resize within one layout does not
re-render the renderer. Its root says which (`data-viewer-layout`), and the page's stylesheet reads it: a phone's
type and touch targets a step up, page-wide, so a menu portalled out of the view matches it. Only the page's own
viewer says so. A viewer that is not the page's (a library card's picture, drawn out of sight at 480px:
`OffscreenPicture.tsx`) pins its layout (`layout="mobile"` or `"desktop"`), measures nothing and carries no
`data-viewer-layout`, and the page-wide rules ignore anything inside `[data-offscreen-picture]`, so Home's type never
changes while its cards get their pictures.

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

## The navbar

The navbar is drawn over every file from the moment one is asked for, and over the
host's home — its logo, then "Recent" and its count, Back and Forward where the
host keeps the view's history, and the host's actions, where they stand over
a file — never for a `compact` view (a
picture: the home's thumbnails), and not while a renderer says its
Preview is up (`RendererViewProps.onPreviewChange`): the viewer's Preview draws its own
bar in its place and gives it back as it closes. Over a file, left to right:

- the text-to-cad "C" logo (the same 16px mark over the home), Home: a link to the host's
  `navigation.homeHref` where the home has an address (so ⌘ or Ctrl and a middle click open
  it in a new tab), else a button calling `navigation.home()`; its hint "Home", and no menu.
  Over the home it goes back to Recents: the search emptied, the type filter on All, the
  page at its top (`navbarSlots.js`'s `recents`, which `ModelLibrary` follows). A host with
  no home has the logo open Settings instead, its hint "Settings"; with no Settings either,
  there is no logo;
- the view's panel toggle, where the file has a panel (`panelToggles.js`, said by the view's frame): the strip's
  28px tile, the same neutral button open or shut, which shows and hides the panel (`⌘\` or `Ctrl+\`), a mouse
  resting on it peeking the collapsed panel over the view;
- Back and Forward, where the host keeps the view's own history (`history`, a
  `ViewerHistory`: the CAD app's views; a browser's page has its own and hands none): two
  arrows, each there always and disabled where it has nowhere to go;
- the open file's name, plain text with no glyph and no menu;
- the ⋯ file menu: Copy path; Open in, a submenu of Browser (`fileActions.perform.browser`)
  and the file manager by its name (Finder, File Explorer, File manager: `reveal`); then the
  host's own items (`fileMenuItems`: the viewer's Export submenu). Each only where the
  host's `fileActions` can do it (Copy path and the file manager need a file on disk: a
  model's act on its script, `sourceFile`, and it has neither where none is named; a source moved
  or deleted, `sourceMissing`, draws what opens it disabled with its reason), and no ⋯
  where there is nothing. The menu and its submenus are shadcn's own width.

The logo, Back and Forward and the ⋯ are one kind of control: transparent
at rest, the same accent background while the pointer is on it and while its menu is open, and a
pointer cursor; only the logo has a tooltip.

At the right, only what a host or a file adds: a renderer's actions; Donate and Discord on desktop layouts, where the host links to
them; the Settings cog, which opens the person's settings (their About holds Send feedback and GitHub, where the
host links to them); the view's own controls, Display (the plain
cube, whose card holds how the picture is drawn, a 3D view's Projection among it) and a 3D view's or a board's Preview,
which the view portals into the navbar's view slot (`navbarSlots.js`); and last, outermost, the host's own
(`navbarActions`: the CAD app's Full size, inline). Back and Forward are a desktop row's alone: a phone's has no room
for them. Preview's settings and Exit preview are Preview's bar's.

The browser harness beside FileViewer exercises injected renderers, source and file
changes, navigation actions, the navbar and the file menu, the mobile breakpoint,
and resource disposal. Run it with the package test command after building the shared
packages. Chromium must be available for the browser tests.
