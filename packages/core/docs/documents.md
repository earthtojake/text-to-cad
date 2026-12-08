# Documents: how a page reads a document

Every document a page draws reaches it through ONE interface, whatever holds it: a local engine, a share, files in
the page's hands. A host gives its CAD service's `documents` (`CadDocuments`); a renderer opens its file through it and
hands the `CadDocument` it gets to its type's ONE reader, which turns the document's files into what it draws and
never knows the backend. The page parses no address and builds none: every one is the backend's.

The types are `client/types.ts`'s; this is what they mean.

## The interface

```ts
interface CadDocuments {
  open(ref: string, options?: { signal?: AbortSignal }): Promise<CadDocument>;
}
interface CadDocument {
  readonly id: string;
  readonly kind: string;                       // a document type's id: xbf, step, dxf, stl, glb, kicad_pcb, urdf ...
  readonly name: string;                       // its own file's name
  readonly files: readonly { name: string; size: number; version: string }[];   // its own file first
  readonly version: string;                    // of its files together
  read(name: string, options?: { signal?: AbortSignal; onProgress?(done: number, total: number): void }): Promise<Uint8Array>;
  watch?(onChange: (change: CadDocumentChange) => void): () => void;
  readonly facts?: Record<string, unknown>;    // what a type's reader needs beside the files (a robot's urdf, packages ...)
  readonly build?: CadDocumentBuild;           // { state: 'idle' | 'building' | 'failed', progress, failure }
  readonly parameters?: CadDocumentParameters; // { rows, preview(values, { signal }) }
  readonly exports?: CadDocumentExports;       // ExportService & { formats }
  readonly local?: CadDocumentLocal;           // { path, project }
  readonly derived?: CadDerivedStore;          // where the backend keeps what a page draws of a kernel document
}
interface CadDerivedStore {
  readonly name: string;                       // the place, as a load says where a piece came from: 'disk'
  read(producer: string, kind: string, ids: readonly string[], options?: { signal?: AbortSignal }): Promise<(ArrayBuffer | undefined)[]>;
  write?(producer: string, kind: string, entries: readonly (readonly [string, ArrayBuffer])[]): Promise<void>;
}
type CadDocumentChange =
  | { type: 'version'; version: string }       // its files moved: open it again
  | { type: 'gone' }                           // its file is not there (a later `version` says it is back)
  | { type: 'build'; build: CadDocumentBuild }
  | { type: 'connection'; connected: boolean } // the backend went away / came back (then says its state again)
  | { type: 'refused'; error: string };        // the backend would not watch it
type CadDocumentPreview = { superseded: true } | { superseded?: false; document: CadDocument | null };
interface CadDocumentParameters {
  rows: CadDocumentParameter[];                // { name, value, kind, min, max, step, unit, writable, reason, source }
  preview(values: Record<string, number>, options?: { signal?: AbortSignal }): Promise<CadDocumentPreview>;
}
```

- **A document is addressed** by its id, or by its absolute path where the backend has paths (an engine's; files in
  hand answer their one document by its id, `/<its name>` or its path among them). One that is not there is refused
  with `status` 404 and `code` `cad-file-missing` (`path`: the file it was, where the backend knows it).
- **Versions are opaque** and compared only for equality: a file's is its state (an engine's `stat`, a share's
  SHA-256), the document's of its files together.
- **`read(name)`** answers one listed file's bytes at the version listed, LENT: the page's own bytes for that version,
  shared by every reader of them. A reader never writes them and never transfers them: one that hands bytes to a
  Worker copies them first (the view core does). A file that moved since is refused (`code` `cad-document-moved`),
  and the caller opens the document again.
- **`watch`** is there only where the document can change: a share's and files in hand have none; a hosted
  document's page has it (its revisions).
- **The extras** are there only where the type and the backend have them. `parameters` is a model whose build a live
  worker holds (the rows its read lists, and a preview at other values, built for this page alone and written
  nowhere; `preview({})` lets the page's previews go); a preview is a document of its own id that never changes, with
  no parameters or exports of its own. `exports` is the formats its Export offers and what writes them
  (`ExportService & { formats, bytes? }`), of the document's version: its backend's, where it writes them (`bytes(format)`
  the bytes alone), else the page's view core's. `build` and `local` are an engine's.
- **`derived`** is there only for a kernel document (an `.xbf`, a STEP), or a DXF, whose backend keeps what pages draw of one:
  a local viewer's, over its disk cache (`createEngineDerived`, `client/derivedClient.js`), and a hosted revision's;
  a preview has none. It is bytes by name: `read` answers each of `ids`' pieces of `kind` (`structure`, `mesh`,
  `elements`: a part's whole element table, which a pick reads; `drawing`: a DXF's),
  undefined for one not held (`producer`, the view core's module by its SHA-256, names the page's pieces to the hosted
  service). A local viewer's `makes` them: its document's reader makes what the store lacks of the document's
  version (`of(id, version)`), the page asks again while they are made, reads all it draws of the document from it
  and derives none of it, and a document the reader cannot read fails the read. Any other never fails a document:
  one that cannot answer answers nothing, and the page derives the piece; the reader looks in it before it opens the
  document (`lib/xbf/derivedStore.js`). A page never writes a piece.

## The backends

- **A local engine** (`createEngineDocuments`, `client/engineDocuments.js`; a CAD client's `documents`): `open` is one
  read (`GET /api/documents/<id>`, or `?path=`), `read` the bytes route (`GET /api/documents/<id>/file?name=`, its
  `x-cad-version` checked against the listing), with the fetch the host sends every request with (the CAD app's
  through its tunnel). `watch` hears the host's **events port**; `parameters.preview` is `POST .../preview` with the
  backend's page token; `exports` are the engine's (`createBackendExports`, `client/exports.js`: `GET
  /api/documents/<id>/export?format=&version=` with the viewer's header, the bytes `cad export` writes of the version
  of its own file the page read, refused where the file is another now, 409). A host may hand it reads it holds already (`given`: the
  CAD app's launch carries its document's read), each taken by the first open of its document; an open asked to
  `keep` its read (`open(ref, { keep: true })`: the web page's boot, a home's open of a row) leaves it for the next
  open of that document, by its id or its file's path, so the view that shows it opens it by that ONE read. It keeps
  one: the next `keep` replaces it, an open of any other document drops it, and it is served only within a read's
  timeout of when it was read (`READ_TIMEOUT_MS`). A `version` change of a watched document carries its files' new
  versions, its own first: a picture or a count is kept by its own file's.
- **Files in hand** (`openFilesDocument`, `client/localFiles.js`; `openLocalDocument`): the
  files of a set, each version its SHA-256, read once each; no `watch`, no `build`; a kernel document's exports made
  in the page by the view core (`client/libcad.js`); a model's parameters are its file's own, read only, which its
  reader reads from it. The service over it (`CadFilesClient`) is that one document's `documents`.
- **A hosted document or share** (`openHosted`, `client/share.js`; both at `/p/<id>`, an account's own document or a
  share as the service says, `readHostedAddress`): a revision is a manifest (`cad-file/1`) and the packs it names, read by
  the pack reader and opened as files in hand are (`openFilesDocument`), its files through the page's memory of
  files (below) by the page's id for the document (its kind and id alone, the same in every revision) and each file's
  SHA-256, so a file a later revision names unchanged is never fetched or inflated again; the packs are the browser's
  HTTP cache's (immutable). A share pins its revision: no `watch`. A document's page has `watch`: while it is watched
  and visible, its manifest is asked for every `HOSTED_POLL_MS` (3 s) with the revision held (a 304 where it is
  current), and once as soon as the page is seen again; a new revision is opened behind the one on screen, its own
  file fetched ahead, and said (`version`) once open; one that does not open is `refused`, once; a 404 is `gone`; a
  failure to ask is `connection`. The revision replaced is let go, not disposed: the viewer may still read from it
  while it reads the new one.

## The page's memory of files, and the store behind it

Every file an engine backend or a hosted page reads goes through ONE bounded cache (`createFileCache`, `client/fileCache.js`) keyed by
(document id, file name, file version). A version is a state, so nothing in it is ever stale, and it holds ONE version
of a file: a new version replaces the one held (a file under edit is one entry). Past its budget (256 MB) the bytes
used longest ago go first, and a file larger than the budget is read through. A body read with its progress is read
into one array of its `content-length`, never held twice. Behind it a host may put a persistent store (the CAD app's,
in its frame's storage):

```ts
interface CadFileStore {
  get(id: string, name: string, version: string, options?: { signal?: AbortSignal }): Promise<Uint8Array | ArrayBuffer | null | undefined>;
  put(id: string, name: string, version: string, bytes: Uint8Array): void | Promise<void>;
}
```

It is asked on a miss and told of each file fetched (not waited on), lent the bytes the memory holds (it copies what
it keeps; IndexedDB does as it writes); what it answers is taken only at the file's listed size (a torn entry is
none); a store that fails answers nothing and costs nothing. A preview's files are never told to it, nor asked of it:
they are one page's, and go with the preview. A file on screen costs the page its bytes once (the memory's own, which
its reader is lent), beside the copy the view core takes into its Worker. What a kernel document's reader draws (its
structure and parts) is read from its own store where its backend gives it one (`derived`, below), never kept by the
page beyond its memory.

## The events port

An engine backend's `watch` is fed by the host:

```ts
interface CadEventsPort {
  subscribe(watched: { documents?: readonly string[]; places?: readonly string[]; exports?: readonly string[] },
    onEvent: (event: CadEngineEvent) => void): () => void;
}
interface CadEngineEvent { event: string; data: any }   // engine, document, build, home, export, settings; connection, refused
```

A subscription names documents (ids), the home's places and export jobs (ids), and hears the engine's events of them,
the first ones the state now: a backend takes the first it hears as the state now, never as "nothing yet". A name the
backend would not watch is said as `refused` (`{ kind: 'document' | 'place' | 'export', name, error }`, or
`{ kind: 'watch', error }` for all it was asked), once to each subscriber naming it: a document's `watch` says it
(`refused`, the load's failure), an export's `follow` falls back to its job's status route. Every host's port also
says `connection` (`{ connected }`) to every subscriber when its engine goes away and when it is back, and then the
state of what is watched again: a read that failed meanwhile is read again by itself. A host merges every
subscription into one feed, and ONE piece of code applies every answer of the engine's events to it, whichever carried
it (`createEventFeed`, `client/eventFeed.js`): each event handed once to the subscribers that watch what it is of, what
is heard again unchanged not at all, each refused name told once to who names it (a later one at once) and no longer
asked for, a watch refused whole told once to all, and the cursor of the last answer kept for the watch it was given
for. The web's carrier is ONE WebSocket per tab (`createEventSocket`, `client/eventSocket.js`, on `GET /api/events`):
it says the whole watch and its cursor as it opens and whenever what is watched changes, and a keepalive every four
minutes (`KEEPALIVE_MS`); it is closed while the page is hidden or nothing is watched, and opened again with its cursor
when it is shown, so nothing is missed; tried again after the engine went, longer each time (`SOCKET_RETRY_MS`). A
WebSocket refused at its handshake cannot say why, so it is asked once more as a plain request: an engine that refuses
the page's credential is said `refused` with `connection` (`{ connected: false, refused: true }`). An export in flight
holds ONE subscription for its job's whole run. The CAD app's carrier is its sync, once a second while the view is
seen.

## A type's reader

A reader takes a `CadDocument` and nothing else of its backend. Core's are `loadXbfDocument(document, { core,
previous, ... })` (`lib/xbf/xbfDocument.js`: a model's `.xbf`, an `.xbf`, a STEP) and `loadDrawingDocument(document,
{ core, ... })` (`lib/drawing2d/drawingDocument.js`: a DXF), each its own file read and handed to the page's view core
(a CAD service's `viewCore()`, one per service); `loadMeshDocument(document)` (`lib/render/meshDocument.js`: an STL's
or a 3MF's triangles, a GLB's native scene with the files it names beside it read by their names among the document's
files); `loadRobotDocument(document, { previous, previousDocument })` (`lib/urdf/loadRobot.js`: a URDF or an
SRDF resolved in the page from its descriptions, its names resolved with the document's `facts` -- `urdf`,
`packages`, `references`, `unsent`, `leftOut` -- and every mesh it names read by its name and decoded); and
`plotKicadDocument(document, { plotter, sheet, index })` (`lib/kicad/kicadDocument.js`: a KiCad board or schematic),
every file it lists read and handed to the page's KiCad reader (`lib/kicad/plotWorkerClient.js`, a Worker held to a
deadline: one per page, `sharedKicadPlotter`), which finds the root sheet and the project file from the files alone
and answers the plot payload ([plot-payload.md](plot-payload.md)): a board's, or with `sheet` one sheet's page of a
schematic, `index: false` without the hierarchy's index. A KiCad document's files are its board or the sheet it was
opened at, then the rest of its project the reader reads (the `.kicad_pro`; a schematic's every sheet of its
hierarchy); a plot is drawn from all of them, so it is another version's only where none moved (`sameKicadFiles`). The
reader's Worker is sent a clone of the bytes, never the lent bytes themselves. A document of several files (a GLB and its buffers, a robot, a KiCad project) changes when any of them
does; read again with what it was and the document it was read of, a mesh's or a robot's reader reads only the files
whose own version moved. What a mesh file decodes to is kept apart from the bytes too, in ONE bounded memory of
decodes (192 MB, the decodes used longest ago going first) by the document's id, the file's name and its version (and
those of the files beside a GLB it read). The viewer's shape of one, which every renderer family follows
(`@cad/ui`'s `renderers/workspace/document.ts`), is:

```ts
type DocumentReader<T> = (document: CadDocument, context: {
  previous: readonly T[];          // what is held now (the value on screen; for a preview, the one before too): reuse, never release
  previousDocuments: readonly CadDocument[];  // the documents those were read from, same order: compare files[].version, read only what moved
  signal: AbortSignal;             // ends the read: Stop, the view closed, or a newer version heard (the newest is read instead)
  onProgress(progress: Record<string, unknown>): void;
  nearMemory(near: boolean): void;
  preview?: boolean;               // a preview drawn over its document
}) => Promise<T>;
```
