export type CadJson = null | boolean | number | string | CadJson[] | { [key: string]: CadJson };
/**
 * One app Open in offers for a file: its id (`POST /api/local/open`'s `app`) and its name (a KiCad's says its
 * version). `refuses: 'newer'`: it cannot open this file, which a newer version saved, and an open with it is a 400.
 */
export interface CadOpenInApp { id: string; name: string; refuses?: 'newer' }
/**
 * One of a document's files, as Open in lists it: `source` (a model's script, a file document's file)
 * or `export:<format>` (a file a model's last build wrote); its kind, its file's name, whether it is
 * on disk now, and the detected apps that take it.
 */
export interface CadOpenInTarget { target: string; kind: string; name: string; present: boolean; apps: CadOpenInApp[]; default?: boolean }
/** `GET /api/local/open-in`: a document's files and their apps, and which file manager this computer has. */
export interface CadOpenInApps { targets: CadOpenInTarget[]; fileManager?: 'finder' | 'explorer' | 'files' }
/** One of the project's notices, as `GET /api/server` says it: its id, its words (English, plain text) and its link, where it has one. */
export interface CadNotice {
  id: string;
  text: string;
  url?: string;
}
/** What `GET /api/server` says of cad's own update, for the update button (`cad/_update/auto.py`'s `button`). */
export interface CadUpdateState {
  version: string;
  latest: string | null;
  state: 'idle' | 'working' | 'failed';
  at?: number;
  asked?: boolean;
  cause?: string;
  said?: string;
  installer?: string;
}
/** Whether the person's usage stats are sent (`/api/settings`' `telemetry`; nothing asks): `reason` says who decided. */
export interface CadConsent { share: boolean; reason: 'default' | 'untold' | 'choice' | 'environment' | 'unavailable'; policy: string; saved?: boolean }
/** What's new (`/api/settings`' `whats_new`): the releases, by their minor (`0.11`), whose notes the person has seen, and the one the engine runs. */
export interface CadWhatsNew { seen: string[]; release: string | null }
export interface CadRequestOptions { signal?: AbortSignal }
/**
 * A DXF's drawing as the viewer's reader makes it (`packages/libcad`'s `cad_drawing`, schema 4, which its
 * `include/libcad.h` defines whole; `lib/drawing2d/drawingDocument.js` reads it): its modelspace, flattened to
 * five primitive shapes and its text, placed, in DXF coordinates with y UP. `color: null` is the default pen,
 * painted with the theme's foreground; `bounds: null` is a drawing with nothing in it; `skipped`, what it holds and
 * does not draw.
 */
export interface CadDrawingPayload {
  schemaVersion: number;
  /** What it holds and does not draw (a drawing a share an earlier release made says nothing of it). */
  skipped?: Record<string, number>;
  units: { insunits: number; name: string; toMillimetres: number };
  bounds: [number, number, number, number] | null;
  layers: { name: string; color: string | null; entities: number }[];
  entities: { handle: string; type: string; layer: string; block?: string; center?: number[]; radius?: number }[];
  /** The faces `text` primitives are set in, which a `text` names by index. */
  fonts: { family: string; weight: number; italic: boolean }[];
  primitives: ({
    type: 'point' | 'lines' | 'path' | 'filled-paths' | 'filled-polygon';
    entity: string;
    layer: string;
    color: string | null;
    geometry: unknown;
  } | {
    type: 'text';
    entity: string;
    layer: string;
    color: string | null;
    text: string;
    font: number;
    /** Cap height, and the advance width the core measured, in the string's own units. */
    height: number;
    width: number;
    /** `[a, b, c, d, e, f]`: the string's space (baseline-left at the origin, y up) to the drawing's. */
    transform: [number, number, number, number, number, number];
  })[];
  [key: string]: unknown;
}
/**
 * One file a document is read from (`CadDocument.files`): its name -- its path from the document's folder, `/`
 * between folders, the one name `read` takes -- its size in bytes, and its version, an opaque token that changes
 * whenever its bytes may have (compared only for equality).
 */
export interface CadDocumentFile { name: string; size: number; version: string }
/**
 * One parameter of a model, as the backend that holds its build says it (`CadDocument.parameters.rows`): its value
 * now, its kind and range, whether a preview may set it at another value (`writable`, else `reason`) and the file
 * that declares it (`source`).
 */
export interface CadDocumentParameter {
  name: string; value: number; kind?: string; min?: number | null; max?: number | null; step?: number | null; unit?: string | null;
  writable: boolean; reason: string | null; source: string | null;
}
/**
 * What a preview at other values answers (`CadDocument.parameters.preview`): the preview, a document of its own id
 * that never changes (`document`), null where the values are the document's own (the page's previews let go);
 * `superseded` where a newer request of the same page took its place before it built.
 */
export type CadDocumentPreview = { superseded: true } | { superseded?: false; document: CadDocument | null };
/**
 * A model's parameters where a backend holds its build (`CadDocument.parameters`): the rows, and the model built at
 * other values for this page alone (`preview`), which writes nothing. `{}` lets the page's previews go. A refusal
 * carries the backend's `code` (`CadParametersRefusal`).
 */
export interface CadDocumentParameters {
  rows: CadDocumentParameter[];
  preview(values: Record<string, number>, options?: CadRequestOptions): Promise<CadDocumentPreview>;
}
/**
 * The formats a document's Export offers and what makes them (`ExportService`): its backend (an engine's,
 * `createBackendExports`, whose `bytes` answers an export's bytes alone), as the document's read says them.
 */
export interface CadDocumentExports extends ExportService {
  readonly formats: readonly string[];
  bytes?(format: string, options?: { signal?: AbortSignal }): Promise<Uint8Array>;
}
/** What the computer the engine runs on knows of a document (`CadDocument.local`): a local engine's alone. */
export interface CadDocumentLocal {
  path: string;
  /** The project it is in, with the folder of it the document is in below its root (`""` at the root); null for none. */
  project: { id: string; name: string; root: string; folder: string } | null;
}
/**
 * A change of a watched document (`CadDocument.watch`): its files moved (`version`, the document's new version and
 * each of its files', its own first: open it again to read it), it is gone (`gone`, its file no longer there; a later `version` says it is back),
 * the backend went away or came back (`connection`; on coming back the current state is
 * said again, so a change missed meanwhile is heard), or the backend refused to watch it (`refused`, in its words).
 */
export type CadDocumentChange =
  | { type: 'version'; version: string; files: readonly CadDocumentFile[] }
  | { type: 'gone' }
  | { type: 'connection'; connected: boolean }
  | { type: 'refused'; error: string };
/**
 * One document, however its backend holds it: a local engine's, or another's. Its id, its
 * kind (a document type's id: `xbf`, `step`, `dxf`, ...), its name (its own file's), the files it is read from (its
 * own first) and its version (of them together); both versions are opaque and compared only for equality. `read`
 * answers one file's bytes by its listed name, as that file's listed version, LENT: the page's own bytes for that
 * version, shared by every reader of them -- never written and never transferred (a reader that hands bytes to a
 * Worker copies them first). A file that moved since is refused (`code` `cad-document-moved`),
 * and the document is opened again. `watch` follows its changes and answers how to stop; a document that never changes has none,
 * nor has a share read by an account that is not its owner (an account's service watches only its owner's).
 * Everything else is an extra, present only where the type and the backend have it.
 */
export interface CadDocument {
  readonly id: string;
  readonly kind: string;
  readonly name: string;
  readonly files: readonly CadDocumentFile[];
  readonly version: string;
  read(name: string, options?: CadRequestOptions & { onProgress?(done: number, total: number): void }): Promise<Uint8Array>;
  watch?(onChange: (change: CadDocumentChange) => void): () => void;
  /** What a type's reader needs beside the files to resolve its names (a robot's `urdf`, `packages`, `references`, ...). */
  readonly facts?: Record<string, unknown>;
  readonly parameters?: CadDocumentParameters;
  readonly exports?: CadDocumentExports;
  readonly local?: CadDocumentLocal;
  /**
   * Where what a page draws of a kernel document, a drawing or a GSL model is had: a local viewer's, which makes what
   * it lacks of this document's version (`makes`). A document of those whose backend has none is not read in the page.
   */
  readonly derived?: CadDerivedStore;
}
/**
 * What a page marches a GSL model with, as its backend makes it (the `field` piece of the document's version, JSON):
 * the shader library gsl writes of the model (`code`, its `entry` points), the uniform block its time and sliders sit
 * in (`uniformBlock`, `blockBytes`, `uniforms`, `sliders`: each value's byte), the textures it reads (`textures`,
 * each a `texture` piece by its `name`), the bodies it returns, the region it marches and its bounds. `key` is the
 * field's, by the bytes of the model and of what it reads: two versions of the same key are one field. The shape is
 * `lib/render/fieldScene.js`'s to read.
 */
export interface CadFieldPayload {
  schema: number;
  key: string;
  sliders?: { name: string; value: number; min: number; max: number; integer?: boolean; [key: string]: unknown }[];
  textures?: { name: string; [key: string]: unknown }[];
  [key: string]: unknown;
}
/**
 * A server's pieces of kernel documents (an `.xbf`'s or a STEP's structure, a part's mesh, a part's whole element
 * table), of DXFs (a drawing) and of GSL models (a field, each texture it reads): a local viewer, which makes
 * what its store lacks of a document by the document's reader (a DXF's by a process that reads it once) (`makes`; `of(id, version)` is its store of one
 * document's version, which a page reads all it draws of the document from), or the hosted service's pieces of a
 * revision, which its machine made as it built it. A piece is its bytes, named by its kind and its id (and, for the hosted service, the module that reads it,
 * `producer`, its SHA-256). `read` answers each of `ids`' pieces in order, undefined for one not held, each told to
 * `onFound` as it comes; a store that makes asks again for a piece it is making until it is made, and fails the read
 * where its backend cannot read the document (`code` `view-core-unreadable`, and `refused`, the backend's own code where it gives one), any other store answers nothing where
 * it cannot answer. `name` is the place, as a page's record of a read says it (`"disk"`). A page never writes one.
 */
export interface CadDerivedStore {
  readonly name: string;
  readonly makes?: boolean;
  read(producer: string, kind: string, ids: readonly string[],
    options?: CadRequestOptions & { onFound?(index: number, piece: ArrayBuffer): void }): Promise<(ArrayBuffer | undefined)[]>;
  of?(id: string, version: string): CadDerivedStore;
}
/**
 * Where a page's documents come from (a local engine): `open` one by its id, or by its
 * absolute path where the backend has paths. A document that is not there is refused with `status` 404 and `code`
 * `cad-file-missing` (`path`: the file it was, where the backend knows it).
 */
export interface CadDocuments {
  /**
   * `keep`: the read is kept for the next open of the same document, which takes it instead of asking again (a view's
   * own first open, after the open that found its document): a document is opened by one read.
   */
  open(ref: string, options?: CadRequestOptions & { keep?: boolean }): Promise<CadDocument>;
}
/**
 * One engine event (an item of an events answer's `events`, `{ event, data }`, whichever carried it: the page's event
 * socket, `GET /api/events`, or a sync's answer): `engine`, `document`, `build`,
 * `home`, `settings`, and `refused` (`{ kind: 'document' | 'place' | 'watch', name?, error }`: a
 * name the engine would not watch, or all it was asked to watch, `watch`, and why); and `connection`
 * (`{ connected }`), which every host's port says to every subscriber when its engine goes away and when it is back
 * (it then says the state of what is watched again).
 */
export interface CadEngineEvent { event: string; data: any }
/**
 * How a host hears its engine's events (an engine backend's `watch`): `subscribe` names the
 * documents (by id) and the home's places it watches, and hears every event of them, the first
 * ones the current state; it answers how to stop. A host merges what every subscription names into one feed (a tab's
 * one socket, a view's one sync), whose answers one applier hands on (`createEventFeed`).
 */
export interface CadEventsPort {
  subscribe(watched: { documents?: readonly string[]; places?: readonly string[] },
    onEvent: (event: CadEngineEvent) => void): () => void;
}
/**
 * A persistent store of documents' file bytes a host may put behind an engine backend's cache (the CAD app's, in its
 * frame's storage): by document id, file name and file version. `get` answers the bytes or nothing; `put` keeps them:
 * the bytes are the page's memory's own, lent for the call, which the store copies (IndexedDB does as it writes) and
 * never changes or transfers. Neither may fail the read: a store that cannot answer answers nothing.
 */
export interface CadFileStore {
  get(id: string, name: string, version: string, options?: CadRequestOptions): Promise<Uint8Array | ArrayBuffer | null | undefined>;
  put(id: string, name: string, version: string, bytes: Uint8Array): void | Promise<void>;
}
/**
 * A preview the engine refused, as a document's `parameters.preview` raises it: the
 * engine's message, its `code` (`no_worker`, `unknown_parameter`, `not_writable`, `not_a_number`,
 * `out_of_range`, `script_changed`, `busy`, `build_failed`), what to do about it (`hint`), for `not_writable`
 * the parameter's `reason`, and for `build_failed` the build's whole words (`detail`).
 */
export interface CadParametersRefusal extends Error { code: string; hint: string; reason?: string; detail?: string }
/**
 * The CAD service a page's renderers read through, one per page, lent to every view: where its documents are read
 * (`documents`: an engine's by its document routes) and the events port its documents are heard on where it has one
 * (an engine's). What an engine holds beside its documents is its `Workspace`, never this.
 */
export interface CadService {
  readonly documents: CadDocuments;
  /** The host's events port its documents are heard on; none where they never change. */
  readonly events?: CadEventsPort | null;
  dispose(): void;
}
/** A local engine's CAD service (`createCadClient`), at its origin. */
export interface CadClient extends CadService {
  readonly origin: string;
}
export interface CadClientOptions {
  /** The host's events port, which an engine document's `watch` hears (the web's stream, the CAD app's sync); none: no `watch`. */
  events?: CadEventsPort | null;
  /** The host's store of documents' file bytes, behind the page's memory of them (the CAD app's frame storage). */
  store?: CadFileStore | null;
  /** Reads of documents the host holds already (the CAD app's launch carries its document's), each taken by its first open. */
  given?: { take(ref: string): object | null } | null;
  /** The host's pieces of kernel documents and drawings (the web viewer's and the CAD app's: the viewer's, which makes what it lacks, `createEngineDerived`); none: none is read. */
  derived?: CadDerivedStore | null;
  origin?: string;
  fetch?: typeof globalThis.fetch;
}

/**
 * The features a service has for who asks (`GET /api/server`'s `features`), as data: each it has, with what the
 * feature says of itself, and null for each it has none of. A computer's own actions and which of them this one has
 * (`computer`: a chooser for the home's Import, `pick`; one chooser of a file or a folder, `pickAny`, a Mac's; a file
 * manager Reveal opens, `reveal`; the page's link, `link`), a document's files opened in the computer's apps
 * (`openIn`), folders opened as projects (`projects`), a model built at other values (`previews`), cad's update of
 * itself (`update`), usage counted (`usage`), documents that are a signed-in account's and the addresses a page
 * reaches the account at (`account`), CAD work run as tasks (`tasks`), a person's feedback sent on to the project,
 * named only to whoever may send one (`feedback`).
 */
export interface WorkspaceFeatures {
  computer: { pick: boolean; pickAny: boolean; reveal: boolean; link: boolean } | null;
  openIn: {} | null;
  projects: {} | null;
  previews: {} | null;
  update: {} | null;
  usage: {} | null;
  account: { home: string; manage: string; read: string; signin: string; signout: string; report: string; contact: string; guide: string; install: string } | null;
  tasks: {} | null;
  feedback: {} | null;
}
/** The engine's own facts, as its `engine` event says them: this start of it, its code's token, its release, its update and the project's notices. */
export interface EngineFacts {
  instance: string;
  identityToken: string;
  release: string;
  /** What the update button shows; null where cad cannot update itself. */
  update: CadUpdateState | null;
  notices: CadNotice[];
}
/**
 * `GET /api/server`: the engine's facts, the system its file manager is (null where it has none of the viewer's, as a
 * hosted service), the features it has for who asks.
 */
export interface WorkspaceServer extends EngineFacts {
  platform: 'darwin' | 'win32' | 'linux' | null;
  features: WorkspaceFeatures;
}
/**
 * A place of the home, as the engine names it: `recents`, `starred`, `projects` (the projects alone), `project/<id>` (a
 * project's top folder) or `project/<id>/<path below its root>`.
 */
export type HomePlace = string;
/**
 * One row of the home, the same in every list (`docs/wire-format.md` of cad's engine, "The home"): a file's or a
 * folder's, by its id (a file's document id; a folder's by the same formula), its kind (null for a folder and a file no
 * page reads), its name and absolute path (`/`-separated), the project it is in and its path below that project's
 * root, whether it is gone (a file the library keeps that is not there now), its version, size and times (seconds),
 * whether it is starred, its picture's token (`Workspace.picture`) and its count of part occurrences.
 */
export interface HomeRow {
  id: string;
  kind: string | null;
  name: string;
  path: string;
  project: { id: string; path: string } | null;
  folder: boolean;
  gone: boolean;
  version: string | null;
  size: number | null;
  updated: number | null;
  opened: number | null;
  starred: boolean;
  picture: string | null;
  parts: number | null;
  /** An account's document's (a hosted service's row): whether anyone with its link reads it; absent elsewhere. */
  shared?: boolean;
  /** An account's document's: the account's name of it (`parts/arm.xbf`), null for none; absent elsewhere. */
  location?: string | null;
  /**
   * An account's document the people who run the service took down: why (a key of their closed list: `illegal`,
   * `copyright`, `malware`, `harassment`, `csam` or `other`) and when (seconds). Its link works for its owner alone,
   * and it is not shared again until they restore it. Absent for any other.
   */
  takenDown?: { reason: string; at: number };
}
/** A folder a person opened as a project: when it was first and last opened as one (seconds), and whether its folder is gone. */
export interface HomeProject {
  id: string;
  name: string;
  root: string;
  created: number | null;
  opened: number | null;
  missing: boolean;
}
/**
 * The home's read of a place (`GET /api/home?place=`): its words (`q`, null with none), its rows, what a project's top
 * folder leads with (`recent`: `[]` elsewhere), every project, whether it held more than it lists, and its revision
 * (null for a search), which the place's `home` event says when it moves.
 */
export interface HomeRead {
  place: HomePlace;
  q: string | null;
  rows: HomeRow[];
  recent: HomeRow[];
  projects: HomeProject[];
  truncated: boolean;
  revision: string | null;
}
/** Display's Background, the model area's: System (the default: the app's theme), Light or Dark. */
export type ViewportBackground = 'light' | 'dark' | 'system';
/** Display's Navigation, the control every 3D view's corner turns the camera with: the axis balls (the default) or the view cube. */
export type NavigationGizmo = 'axes' | 'cube';
/** The person's settings (`GET /api/settings`), one for every view of both apps. */
export interface CadSettings {
  /** Display's Background, System where the engine keeps none (an earlier engine's). */
  background: { mode: ViewportBackground };
  /** Display's Navigation, the axis balls where the engine keeps none. */
  navigation: { gizmo: NavigationGizmo };
  /** Display's Show grid, every 3D view's floor grid: shown where the engine keeps none. */
  grid: { show: boolean };
  language: { locale: string | null };
  /** The views' theme: its mode null until the person chooses one (the views follow the system); null where the engine keeps none (an earlier engine's). */
  theme: { mode: ViewportBackground | null } | null;
  /** Null where the engine keeps no usage stats. */
  telemetry: CadConsent | null;
  /** Whether cad updates itself: null where it cannot (no global install), for the CAD app, and where the engine does not say. */
  auto_update: { on: boolean } | null;
  /** Whether sharing (`cad push --share`) is on: null where the engine does not say (an earlier engine's). */
  share: { on: boolean } | null;
  /** Whether the navbar shows its Donate and Discord buttons (Settings' Community), each shown unless said off: null where the engine does not say (an earlier engine's: both shown). */
  community: { donate: boolean; discord: boolean } | null;
  whats_new: CadWhatsNew | null;
  notices: { dismissed: string[] };
}
/** A change of the settings (`PUT /api/settings`): what it names; `seen` and `dismissed` are added to, never taken from. */
export interface CadSettingsChange {
  background?: { mode: ViewportBackground };
  navigation?: { gizmo: NavigationGizmo };
  grid?: { show: boolean };
  language?: { locale: string | null };
  theme?: { mode: ViewportBackground };
  telemetry?: { share: boolean };
  auto_update?: { on: boolean };
  share?: { on: boolean };
  community?: { donate?: boolean; discord?: boolean };
  whats_new?: { seen: readonly string[] };
  notices?: { dismissed: readonly string[] };
}
/**
 * What a workspace's watch hears: a place's revision, every time the engine says it (the watcher compares it with the
 * read it shows), the engine's facts or the settings as they are now, and the engine going away (`refused`: one
 * answers and refuses the page's token) and coming back.
 */
export type WorkspaceChange =
  | { type: 'home'; place: HomePlace; revision: string | null }
  | { type: 'engine'; engine: EngineFacts }
  | { type: 'settings'; settings: CadSettings }
  | { type: 'connection'; connected: boolean; refused?: boolean };
/** A computer's own actions (`Workspace.computer`), each there where this computer has it. */
export interface WorkspaceComputer {
  /** Import's chooser: a file, a folder (opening in `start`), or either where `pickAny`; null when the person cancels. Null where the computer has no chooser. */
  readonly pick: {
    (what?: 'file'): Promise<string | null>;
    (what: 'folder', options?: { start?: string | null }): Promise<string | null>;
    (what: 'any'): Promise<{ path: string; folder: boolean } | null>;
  } | null;
  /** Whether `pick('any')` is one chooser of a file or a folder (a Mac's). */
  readonly pickAny: boolean;
  /** Show a file or a folder, by its absolute path, in this computer's file manager. Null where it has none. */
  readonly reveal: ((path: string) => Promise<void>) | null;
  /** A fresh link for the page's address (`<expires>.<mac>`), and when it expires (Unix seconds). Null where the service gives none. */
  readonly link: (() => Promise<{ link: string; expires: number }>) | null;
  /** The file a document is on this computer, where it really is (its read's `local.path`): what deleting the document removes. */
  file(id: string, options?: CadRequestOptions): Promise<string>;
}
/** The account a browser is signed in to (`WorkspaceAccount.who`), as a navbar shows it. */
export interface WorkspaceAccountRead {
  name: string;
  email: string;
  /** Its username, unique on the service, where the service says one. */
  username?: string;
  /** Its own page's address. */
  manage: string;
  /** What it used against its limits, where the service says them. */
  usage?: { id: 'time' | 'storage'; used: number; limit: number }[];
}
/** An account's documents (`Workspace.account`): who is signed in, the addresses of the account, a document's share. */
export interface WorkspaceAccount {
  /** The account's home: the page's home is there. */
  readonly home: string;
  /** The account's own page: its tokens, the apps connected, deleting it. */
  readonly manage: string;
  /** The address a person writes to (a takedown contested, abuse reported by mail). */
  readonly contact: string;
  /** The page on how to connect an agent. */
  readonly install: string;
  /** The sign-in page's address, which comes back to `next` (a path of the page's origin). */
  signin(next: string): string;
  /** The report form's address for the document of `id`, its page's link at `origin` filled in. */
  report(id: string, origin?: string): string;
  /** The account the browser is signed in to; null for one signed in to no one (a visitor of a shared document). */
  who(options?: CadRequestOptions): Promise<WorkspaceAccountRead | null>;
  /** Signs out; answers the address to go to next (the sign-in page). */
  signOut(): Promise<string>;
  /** A document shared, or its share stopped (`POST /api/documents/<id>/share`): its link and whether it is shared now. */
  share(id: string, shared: boolean): Promise<{ link: string; shared: boolean }>;
  /** The guide to connecting an agent, as text; null where the service keeps none. */
  guide(options?: CadRequestOptions): Promise<string | null>;
}
/**
 * A service's workspace (`createWorkspace`): the home, a place at a time, and what a person does to it; the person's
 * settings; the service itself; a member for each feature a service may have, null where this one has none of it
 * (`server.features`); and their changes, heard on the host's events port. Whatever differs between a page of a
 * computer's service and a page of a hosted one is a member here that is null. A page with no engine (files in hand)
 * has no workspace.
 */
export interface Workspace {
  /** `GET /api/server`, as last read (the host's boot read, or its launch's), its engine's facts kept current by `watch`; the features it has are its `features`. */
  readonly server: WorkspaceServer;
  /** A place's read; with `q`, a search of it (no revision). */
  home(place: HomePlace, options?: CadRequestOptions & { q?: string }): Promise<HomeRead>;
  /** A row's picture (`GET /api/documents/<id>/thumbnail?v=<picture>`): its address, or its bytes as a `data:` address in a page that cannot load the engine's; null for none. */
  picture(row: Pick<HomeRow, 'id' | 'picture'>, options?: CadRequestOptions): Promise<string | null>;
  /** `POST /api/home`: each answers the document's row as it is now. */
  star(id: string, on: boolean): Promise<HomeRow>;
  /** A page opened the document: it joins Recents, and the engine draws its picture and counts its parts (its row's `picture`, `parts`). */
  opened(id: string): Promise<HomeRow>;
  /**
   * A picture of a board or a schematic as the page drew it (the page's own reader draws those; the engine draws
   * every other kind's, and refuses this for it), kept only while the document's own file is `version`: its file's
   * version (`files[0].version`, the token its home row's `version` carries), never the document's.
   */
  keepPicture(id: string, png: Blob, version: string): Promise<HomeRow>;
  /**
   * A document deleted (`DELETE /api/documents/<id>`): on a computer its file removed from the disk, on an account
   * the document with every revision and its share. A refusal is an `Error` in the service's words, with its `status`
   * and its `code` where it says one (`not_listed`: no file the home lists; `undeletable`: the file could not be removed).
   */
  remove(id: string): Promise<void>;
  readonly settings: {
    read(): Promise<CadSettings>;
    write(change: CadSettingsChange): Promise<CadSettings>;
  };
  /**
   * Send feedback (`POST /api/feedback`), where the service offers it to whoever asks (`features.feedback`; null
   * where it does not: a visitor of a hosted document, a deployment that names no API): the person's report, which the
   * service forwards to the project's API with its release, platform and agent app (unless `include_context` is
   * false). `send` answers the report's `id`; a report not taken rejects with a `CadFeedbackError`. Sent whatever the
   * telemetry setting: the person pressed Send. `context` is what the service adds to a report (`GET /api/feedback`):
   * where it comes from, and its release, platform and agent app where known, which the dialog shows before it is sent.
   */
  readonly feedback: {
    send(report: CadFeedbackReport): Promise<{ id: string }>;
    context(): Promise<CadFeedbackContext>;
  } | null;
  readonly engine: {
    /** `GET /api/server` read again. */
    read(options?: CadRequestOptions): Promise<WorkspaceServer>;
  };
  /** This computer's own actions; null where the service is no computer of the asker's. */
  readonly computer: WorkspaceComputer | null;
  /** Open in: a document's files and the apps this computer has for each, and one opened in one of them (`"default"`: the system's own). Null where the service opens none. */
  readonly openIn: {
    apps(id: string, options?: CadRequestOptions): Promise<CadOpenInApps>;
    open(id: string, target: string, app: string): Promise<void>;
  } | null;
  /** Folders opened as projects; null where the service keeps none. */
  readonly projects: {
    /** A folder opened as a project: the project, and whether it was made now (false: it was one, or is inside the one answered). */
    add(folder: string): Promise<{ project: HomeProject; made: boolean }>;
    /** A project forgotten, nothing in its folder: the projects as they now are. */
    remove(id: string): Promise<HomeProject[]>;
  } | null;
  /** cad's update of itself; null where the service runs none. */
  readonly update: {
    /** The update button: a person's update of cad; refused where cad cannot update itself. */
    run(): Promise<EngineFacts>;
    /** A failed update put away for every page, by its attempt's start. */
    dismiss(at: number): Promise<EngineFacts>;
  } | null;
  /** What the page did, counted; null where the service counts no usage. `activity` never fails. */
  readonly usage: { activity(activity: CadActivity): void } | null;
  /** The account the documents are of; null where they are no signed-in account's (a computer's files). */
  readonly account: WorkspaceAccount | null;
  /**
   * Hear what changes: each place named whose revision is another than its last read's, and the engine's facts and the
   * settings whatever is named (a watch naming no place names the cheapest, `projects`). Answers how to stop.
   */
  watch(watched: { places?: readonly HomePlace[] }, onChange: (change: WorkspaceChange) => void): () => void;
}

/** A page's crash, as telemetry takes one (`crashOf`): never its message, a value or a URL. */
export interface CadPageCrash {
  where: 'page';
  /** The error's name, such as `TypeError`; `<?>` for one that is no plain name. */
  type: string;
  /** Whether the page went on: an error a view's boundary caught, not one that stopped it. */
  handled: boolean;
  /** Its innermost frames, oldest first: a script file's own name (or `<?>`), a function, a place, and for
   * one of the page's own chunks its debug id, by which PostHog finds the chunk's source map. */
  frames: { file: string; function: string; line: number; column: number; chunk_id?: string }[];
}

/**
 * A report as the page sends it (`Workspace.feedback.send`), as JSON: up to 5,933,440 bytes with its screenshots (what one
 * request on AWS carries, less its wrapping and what the service adds: `cad/_service/feedback.py`). `alert` is a
 * bug's error card, its paths already written as the file's name (`@cad/ui`'s `bugReport.js`); `language` the locale
 * the page reads in. The service adds `source`, `version`, `platform` and `app`, the last three only where
 * `include_context` is true, and refuses a report naming any of them.
 */
export interface CadFeedbackReport {
  kind: 'bug' | 'idea' | 'other';
  /** What the person wrote: required, but where `alert` is sent, which is then the report (absent, not empty). */
  message?: string;
  email?: string;
  language?: string;
  alert?: CadFeedbackAlert;
  /** The person's own screenshots, sent whatever `include_context` says: at most 3, which `@cad/ui`'s dialog keeps to 4 MiB together decoded (the service takes up to 4,376,352 bytes). */
  screenshots?: CadFeedbackScreenshot[];
  include_context: boolean;
}
export interface CadFeedbackAlert { title: string; message?: string; reason?: string; details?: string; file?: string }
/** A screenshot as a report carries it: its type and its bytes in standard base64, with no `data:` prefix. */
export interface CadFeedbackScreenshot { type: 'image/png' | 'image/jpeg' | 'image/webp'; data: string }
/** What a service adds to a report (`GET /api/feedback`): where it comes from, and its release, platform and agent app where known. */
export interface CadFeedbackContext { source: 'viewer' | 'app'; version?: string; platform?: string; app?: string }
/**
 * A report not taken: `status` as the service answered it (`0`: no answer from the page's own service; `502` with
 * `error` `unreachable`: none from the API), `error` the answer's words, and `retryAfter`, in seconds, where a 429
 * said when to try again.
 */
export interface CadFeedbackError extends Error { status: number; error: string; retryAfter?: number }

/** What `reportActivity` tells the page's server. */
export interface CadActivity {
  touched?: boolean;
  quickEdit?: boolean;
  /** The view's controls a person used since the last report (`@cad/ui`'s `usage/controls.js`). */
  controls?: { control: string; count: number; seconds: number }[];
  crash?: CadPageCrash;
}

/** What the page writes: a format its document's read says, the id of the type it is written as; or `original`, the
 * document's own file as it is (`ExportService.own`). */
export type ExportFormat = 'step' | 'glb' | 'stl' | 'threemf' | 'xbf' | 'original';
export interface ExportSource { doc: string; revision: string }
export interface ExportRequest { requestId: string; source: ExportSource; format: ExportFormat }
/** One export written: its file, ready when it is made (`fileUrl`), named `filename`, of `bytes` bytes. */
export interface ExportJob { id: string; requestId: string; filename: string; bytes: number }
export interface ExportService {
  /** The formats it writes: the viewer offers no other. */
  formats?: readonly string[];
  /** The one of them that is the document's own file as it is, which `original` asks for; "" or absent for none. */
  own?: string;
  /** Writes the export, or refuses it (`ExportRequestError`, in one line). */
  create(request: ExportRequest, signal?: AbortSignal): Promise<ExportJob>;
  /** Where the browser downloads a written export's file: a blob of this page. */
  fileUrl(id: string): string;
}
