export type CadJson = null | boolean | number | string | CadJson[] | { [key: string]: CadJson };
export interface CadEntry {
  /** The document's id (`cad.engine.ids`): rows join by it, so one file is one row however its path is spelled. */
  id?: string;
  /** The file's absolute path, `/`-separated; a document known by its id alone (a model's): its id. */
  file: string;
  /** The document's name where its file does not give it (a model's function). */
  name?: string;
  /** The file to browse from; null for a document with no file of its own (a model's). */
  sourcePath?: string | null;
  /** A model's script, the file that builds it (its envelope's `source.path`), where the engine names one. */
  script?: string;
  /** Whether the document's source (a model's script, a file) is on disk now (its envelope's `source.present`). */
  sourcePresent?: boolean;
  /**
   * The project it is in (the nearest above its file), named in full with the folder the file is in below its root;
   * null for a standalone one. A list's row (`CadRecent`) names its project by id alone.
   */
  project?: CadEntryProject | null;
  kind?: string;
  format?: string;
  sourceFormat?: string;
  renderFormat?: string;
  hash?: string;
  bytes?: number;
  [key: string]: unknown;
}
/**
 * One app Open in offers for a file: its id (`POST /api/v1/local/open`'s `app`) and its name (a KiCad's says its
 * version). `refuses: 'newer'`: it cannot open this file, which a newer version saved, and an open with it is a 400.
 */
export interface CadOpenInApp { id: string; name: string; refuses?: 'newer' }
/**
 * One of a document's files, as Open in lists it: `source` (a model's script, a file document's file)
 * or `export:<format>` (a file a model's last build wrote); its kind, its file's name, whether it is
 * on disk now, and the detected apps that take it.
 */
export interface CadOpenInTarget { target: string; kind: string; name: string; present: boolean; apps: CadOpenInApp[]; default?: boolean }
/** `GET /api/v1/local/open-in`: a document's files and their apps, and which file manager this computer has. */
export interface CadOpenInApps { targets: CadOpenInTarget[]; fileManager?: 'finder' | 'explorer' | 'files' }
export interface CadServerInfo {
  autoReload?: boolean;
  /** The release the engine runs. */
  release?: string;
  identityToken?: string;
  /** The folder of the most recent launch (`cad viewer`), which a launch's relative files are read from. */
  start?: string;
  /** Whether this computer has a chooser for the home's Import (a file, a folder). */
  pick?: boolean;
  /** Whether one chooser there takes a file or a folder (a Mac's open panel): `pick({ any: true })`, and Import is one button. */
  pickAny?: boolean;
  /** `darwin`, `win32` or `linux`: which file manager Reveal opens. */
  platform?: string;
  /** Whether this computer has a file manager Reveal can open; false where it has none (a Linux without `xdg-open`). */
  reveal?: boolean;
  /** The person's home folder, `/`-separated: a path in it is said from `~`, and it is no project. */
  home?: string;
  /** The engine process answering (`os.getpid()`). */
  pid?: number;
  /** This start of the engine, a random token: another one answering after the engine was gone is a new engine, which reloads the page. */
  instance?: string;
  /** What the update button shows (`auto_update.button`: `@cad/ui/update`'s `UpdateState`), null where cad cannot update itself. */
  cadUpdate?: CadUpdateState | null;
  /** The project's notices for this cad (`cad_server/notices.py`), each a card until the person dismisses it; `[]` where there is none. */
  cadNotices?: CadNotice[];
  [key: string]: unknown;
}
/** One of the project's notices, as `GET /api/v1/server` says it: its id, its words (English, plain text) and its link, where it has one. */
export interface CadNotice {
  id: string;
  text: string;
  url?: string;
}
/** What `GET /api/v1/server` says of cad's own update, for the update button (`cad_server/_internal/auto_update.py`'s `button`). */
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
/**
 * A document in the library every CAD view shares (`GET /api/v1/documents`), or a file of a project's folder
 * (`GET /api/v1/projects/<id>`): a CAD file, or in a folder a file that is no document (`documentKind` and `api` null:
 * no page, picture or pin; opened in an app, `openInApps` and `openIn`), times in seconds. The API names a row's document kind `kind` and
 * its record's (always `file`) `record`; the client hands the library the record's as `kind`, the document's
 * as `documentKind`.
 */
export interface CadRecent {
  /** The document's id: its page is `/<id>`, its picture `thumbnail()`'s. */
  id: string;
  /** Where its kind's reads are (`/api/v1/documents/<kind>/<id>`); null for a file that is no document. */
  api?: string | null;
  /** The document's kind (`xbf` -- a model's document, held by the engine or its `.xbf` opened from disk --, `step`,
   * `stl`, ...); an earlier server's `model` is an `xbf` too (`documentKind`, `lib/fileFormats.js`). Null: a folder's
   * file that is no document. */
  documentKind?: string | null;
  /** The file, absolute: Recents' by its canonical path, a folder's as reached in it, `/`-separated. */
  path: string;
  /** The file's name, with its extension. */
  name: string;
  /** Its folder. */
  folder: string;
  namespace?: string;
  /** When a page last opened it; null for a file no page has opened. */
  opened: number | null;
  /** The file's time on disk. */
  updated: number | null;
  /** When the library first knew it; null for a folder's file it does not know. */
  created: number | null;
  pinned: boolean;
  /** Always false: a file that is gone is not listed. */
  missing: boolean;
  /** A token that changes with the picture, and when it was taken; null with no picture of the file as it is now. */
  thumbnail: string | null; pictured: number | null;
  /** The file's size on disk, in bytes. */
  size?: number | null;
  /** How many part occurrences its document holds, where the engine knows it for the file as it is now; null where not. */
  parts?: number | null;
  /** Every row is a file. */
  kind: 'file';
  /** The id of the nearest project above it (a document's own entry, `CadEntry`, names it in full); null for none. */
  project?: string | null;
}
/** A project as a document names it: its id, its name (its folder's) and its folder, `/`-separated. */
export interface CadProjectRef { id: string; name: string; root: string }
/** A document's own project (`CadEntry.project`): with the folder it is in below the project's root (`""` at the root). */
export interface CadEntryProject extends CadProjectRef { folder: string }
/**
 * A folder a person opened as a project (`GET /api/v1/projects`): when it was first and last opened as one
 * (seconds), and whether its folder is gone.
 */
export interface CadProject extends CadProjectRef {
  created: number | null;
  opened: number | null;
  missing: boolean;
}
/**
 * One folder of a project (`GET /api/v1/projects/<id>?path=`): the folder (`path`, below the project's root, `""` its
 * root), its subfolders, then every file in it, CAD files and the rest together; or, asked with words, every file below
 * it that holds them, and no folders. `truncated`: not all of it is listed.
 */
export interface CadProjectFolder {
  project: CadProject;
  path: string;
  folders: { name: string; path: string }[];
  documents: CadRecent[];
  truncated: boolean;
}
/** Whether the person's usage stats are sent (`/api/v1/settings`' `telemetry`; nothing asks): `reason` says who decided. */
export interface CadConsent { share: boolean; reason: 'default' | 'untold' | 'choice' | 'environment' | 'unavailable'; policy: string; saved?: boolean }
/** What's new (`/api/v1/settings`' `whats_new`): the releases, by their minor (`0.11`), whose notes the person has seen, and the one the engine runs. */
export interface CadWhatsNew { seen: string[]; release: string | null }
export interface CadCatalog {
  entries: CadEntry[];
  /** Why an id asked for has no row: the engine holds no such document (its words). */
  missing?: string;
  [key: string]: unknown;
}
export interface CadCatalogSnapshot {
  entries: CadEntry[];
  revision: number;
  hydrated: boolean;
  refreshing: boolean;
  error: string;
  /** The last read failed because the engine is gone (`isEngineGone`); cleared by the next that answers. */
  engineGone: boolean;
  /** Of an engine gone, whether one answered and refused the page's token (`isEngineRefused`). */
  engineRefused: boolean;
  /** The server's digest of the last catalog applied ('' before one is): what a change watcher compares. */
  catalogRevision: string;
}
export interface CadRequestOptions { signal?: AbortSignal }
/**
 * A DXF's drawing as the view core makes it in the page (`packages/cad-occt`'s `vc_drawing`, schema 4, which its
 * `include/viewcore.h` defines whole; `lib/drawing2d/drawingDocument.js` reads it): its modelspace, flattened to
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
/** A document's build, where a backend has one (a model's, an import's): its state, its last frame, what failed. */
export interface CadDocumentBuild {
  state: 'idle' | 'building' | 'failed';
  /** The build's last progress frame (`kit/status/progressEvent.js`'s shape), null where none. */
  progress: Record<string, unknown> | null;
  /** The last build that failed: the model, its error, whether it is CAD's own fault, the stage it reached. */
  failure: { model?: string; error?: string; reportable?: boolean; progress?: Record<string, unknown> | null } | null;
}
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
 * The formats a document's Export offers and the jobs that make them (`ExportService`): an engine's export jobs,
 * each asked at the document's version, or the page's own (a share's kernel document, made by the view core). Where
 * its backend hears the engine's events, `follow(job, onJob, onRefused)` hears a job's state as it changes (the first,
 * its state now) instead of asking for it, and `onRefused` where the backend would not watch it; it answers how to stop.
 */
export interface CadDocumentExports extends ExportService {
  readonly formats: readonly string[];
  follow?(job: string, onJob: (job: ExportJob) => void, onRefused?: (error: string) => void): () => void;
}
/** What the computer the engine runs on knows of a document (`CadDocument.local`): a local engine's alone. */
export interface CadDocumentLocal {
  path: string;
  project: CadEntryProject | null;
  producers: { tool: string; release?: string; at?: number | null; script?: string | null; function?: string | null }[];
  sourcePresent: boolean;
}
/**
 * A change of a watched document (`CadDocument.watch`): its files moved (`version`, the document's new version:
 * open it again to read it), it is gone (`gone`, its file no longer there; a later `version` says it is back), its
 * build moved (`build`), the backend went away or came back (`connection`; on coming back the current state is
 * said again, so a change missed meanwhile is heard), or the backend refused to watch it (`refused`, in its words).
 */
export type CadDocumentChange =
  | { type: 'version'; version: string }
  | { type: 'gone' }
  | { type: 'build'; build: CadDocumentBuild }
  | { type: 'connection'; connected: boolean }
  | { type: 'refused'; error: string };
/**
 * One document, however its backend holds it: a local engine's, a share's, files in the page's hands. Its id, its
 * kind (a document type's id: `xbf`, `step`, `dxf`, ...), its name (its own file's), the files it is read from (its
 * own first) and its version (of them together); both versions are opaque and compared only for equality. `read`
 * answers one file's bytes by its listed name, as that file's listed version, LENT: the page's own bytes for that
 * version, shared by every reader of them -- never written and never transferred (a reader that hands bytes to a
 * Worker copies them first, as the view core does). A file that moved since is refused (`code` `cad-document-moved`),
 * and the document is opened again. `watch` follows its changes and answers how to stop; a document that never changes has none.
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
  readonly build?: CadDocumentBuild;
  readonly parameters?: CadDocumentParameters;
  readonly exports?: CadDocumentExports;
  readonly local?: CadDocumentLocal;
}
/**
 * Where a page's documents come from (a local engine, a share, files in hand): `open` one by its id, or by its
 * absolute path where the backend has paths. A document that is not there is refused with `status` 404 and `code`
 * `cad-file-missing` (`path`: the file it was, where the backend knows it).
 */
export interface CadDocuments {
  open(ref: string, options?: CadRequestOptions): Promise<CadDocument>;
}
/**
 * One engine event (`GET /api/events`' `event:` and `data:`, or a sync's `events`): `engine`, `document`, `build`,
 * `home`, `export`, `settings`, and `refused` (`{ kind: 'document' | 'place' | 'export' | 'watch', name?, error }`: a
 * name the engine would not watch, or all it was asked to watch, `watch`, and why); and `connection`
 * (`{ connected }`), which every host's port says to every subscriber when its engine goes away and when it is back
 * (it then says the state of what is watched again).
 */
export interface CadEngineEvent { event: string; data: any }
/**
 * How a host hears its engine's events (an engine backend's `watch`, an export's `follow`): `subscribe` names the
 * documents (by id), the home's places and the export jobs (by id) it watches, and hears every event of them, the first
 * ones the current state; it answers how to stop. A host merges what every subscription names into one feed (a tab's
 * one stream, a view's one sync).
 */
export interface CadEventsPort {
  subscribe(watched: { documents?: readonly string[]; places?: readonly string[]; exports?: readonly string[] },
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
/** A file on screen (`createRenderSession`): its catalog row is read again while it is, until `dispose()`. */
export interface CadRenderSession {
  dispose(): void;
}
/**
 * Domain service consumed by renderers; HTTP metadata stays on its adapter. What only a host with an
 * engine can answer (the library, the projects, the person's settings, this computer's apps) is the HTTP
 * client's (`CadClient`); a service without an engine (one over files read in the page) leaves out what needs one too.
 */
export interface CadWorkspaceService {
  exports?: ExportService;
  getSnapshot(): CadCatalogSnapshot;
  subscribe(listener: () => void): () => void;
  refresh(options?: CadRequestOptions & {file?: string;markRefreshing?: boolean}): Promise<CadCatalog>;
  /** The row of a document, by its absolute path or its id, read when the catalog has none yet. */
  resolveEntry(path: string, options?: CadRequestOptions): Promise<CadEntry>;
  /** The row the catalog has of a document (its path, or its id), joined by the document's id; null when it has none. */
  entryOf?(path: string): CadEntry | null;
  /** The server's description; a service with no server has none. */
  serverInfo?(options?: CadRequestOptions & { fresh?: boolean }): Promise<CadServerInfo>;
  /**
   * `GET /api/v1/projects/<id>?path=&q=`: one folder of a project (`path`, below its root; the root with none), or with
   * words (`q`) a search of everything below it. Each is sent only when it is not empty. A service with no projects
   * (one over files read in the page) has none, and its view steps through no folder.
   */
  projectFolder?(id: string, options?: CadRequestOptions & { path?: string; q?: string }): Promise<CadProjectFolder>;
  /**
   * Where this service's documents are read (`CadDocuments`): an engine's by its document routes, a share's or files
   * in hand by their files. Every renderer that reads a `CadDocument` opens its file through it.
   */
  readonly documents: CadDocuments;
  /** The page's view core this service's documents are read by (its module beside the page, read with its fetch), made once. */
  viewCore(): import('../lib/xbf/viewCore.js').ViewCore;
  createRenderSession(options?: { file?: string }): CadRenderSession;
  dispose(): void;
}
/** Reusable HTTP implementation, also used by existing catalog adapters: a viewer's server, with its engine. */
export interface CadClient extends CadWorkspaceService {
  readonly origin: string;
  serverInfo(options?: CadRequestOptions & { fresh?: boolean }): Promise<CadServerInfo>;
  /** The home's library, newest first. */
  recents(options?: CadRequestOptions): Promise<CadRecent[]>;
  /**
   * A change to the library (`PATCH /api/v1/documents`: `open`, `pin`, `unpin`, `thumbnail`; `remove`, the file's
   * entry forgotten, the file untouched): the library as it now is.
   */
  changeRecents(change: { action: 'open' | 'pin' | 'unpin' | 'remove' | 'thumbnail'; path: string; png?: string }): Promise<CadRecent[]>;
  /** Keep a model's picture in the library: the light viewport's, which the home shows in both themes. */
  keepThumbnail(png: Blob, path: string): Promise<CadRecent[]>;
  /** A library picture, of the row it is of (its document's id, the picture's name), as a data URL; null when there is none. */
  thumbnail(model: { id?: string; thumbnail?: string | null }, options?: CadRequestOptions): Promise<string | null>;
  /** The URL of a library picture (`GET /api/v1/documents/<id>/thumbnail`), versioned by the picture's name. */
  thumbnailUrl(model: { id?: string; thumbnail?: string | null }): string;
  /**
   * Import: the file the person picks with the desktop's chooser -- or the folder (`folder`), the chooser
   * opening in `start` where one is named -- by its absolute path, or null. With `any`, the one chooser of a file
   * or a folder where the server's computer has one (`CadServerInfo.pickAny`: a Mac's): whichever was chosen and
   * whether it is a folder, or null.
   */
  pick(options: { any: true }): Promise<{ path: string; folder: boolean } | null>;
  pick(options?: { folder?: boolean; start?: string | null; any?: false }): Promise<string | null>;
  /** The projects, the latest activity first (`GET /api/v1/projects`). */
  projects?(options?: CadRequestOptions): Promise<CadProject[]>;
  /**
   * A folder opened as a project, by its absolute path (`POST /api/v1/projects`): the project, and whether it was
   * made now (false: the folder was one already, or is inside the one answered).
   */
  openProject?(path: string): Promise<{ project: CadProject; made: boolean }>;
  /** A project forgotten, nothing in its folder. The projects as they now are. */
  removeProject?(id: string): Promise<CadProject[]>;
  /** Show a file, by its absolute path, in the desktop's file manager. */
  reveal(path: string): Promise<void>;
  /** Open in: the document's files and the apps this computer has for each (`GET /api/v1/local/open-in?id=`). */
  openInApps(id: string, options?: CadRequestOptions): Promise<CadOpenInApps>;
  /** Open one of the document's files (`target`, from `openInApps`) in one of its apps, or `"default"`, the OS's own (`POST /api/v1/local/open`). */
  openIn(id: string, target: string, app: string): Promise<void>;
  /** Whether the person's usage stats are sent; with `share`, their answer (the app menu's toggle). */
  consent(share?: boolean): Promise<CadConsent>;
  /** The model area's Background, the person's for every CAD view: System (the default: the app's theme), Light or Dark. */
  background: PersonSetting<ViewportBackground>;
  /** The language the person chose for every CAD view, or null (Automatic); with `locale`, their choice (null clears it). */
  language(locale?: string | null): Promise<{ locale: string | null }>;
  /**
   * The control every 3D view's corner turns the camera with, the person's for every CAD view: the axis balls
   * (`axes`, the default) or the view cube (`cube`). Optional: a client without it leaves the viewer on the axis
   * balls, with no Display row to change them.
   */
  navigation?: PersonSetting<NavigationGizmo>;
  /** Whether the person's 3D views show the floor grid, for every CAD view (on by default): a live store. Optional, as `navigation`. */
  grid?: PersonSetting<boolean>;
  /** What's new: the releases whose notes the person has seen and the one the engine runs (null from a server before it); with `seen`, releases to add to them. */
  whatsNew(seen?: readonly string[]): Promise<CadWhatsNew | null>;
  /** The project's notices the person dismissed (`/api/v1/settings`' `notices`), by id; with `dismissed`, the ids added. */
  dismissedNotices(dismissed?: readonly string[]): Promise<string[]>;
  /** A fresh link (`<expires>.<mac>`) for the page's own address, and when it expires (Unix seconds). */
  link(): Promise<{ link: string; expires: number }>;
  /**
   * What the page did -- a person touched it, sent a Quick Edit, used its controls, or the page crashed (`crashOf`) --
   * noted by the server and sent only with consent. Never fails.
   */
  reportActivity(activity: CadActivity): void;
  /**
   * The update button's click: a person's update of cad (`POST /api/v1/local/update`); refused (409) where cad cannot
   * update itself. The local server's alone: a shared page's client (`CadFilesClient`) has none, as no cad is
   * behind that page to update.
   */
  startUpdate(): Promise<Pick<CadServerInfo, 'release' | 'instance' | 'cadUpdate'>>;
  /** A failed update put away for every page, by its attempt's start (`at`). */
  dismissUpdate(at: number): Promise<Pick<CadServerInfo, 'release' | 'instance' | 'cadUpdate'>>;
}
/**
 * One file of a share (`ShareManifest`): the SHA-256 and the size of its own bytes, and where its gzip member
 * lies: `[pack id, offset, length]` ranges of the packs' bytes (before sealing), joined in order.
 */
export interface ShareFile { sha256: string; bytes: number; at: [pack: string, offset: number, length: number][] }
/**
 * What a share's manifest says of its document: its kind (a type's id), its name, and its own file among the share's
 * files; of a robot, what its page needs beside them to find each file its description names.
 */
export interface ShareDocument {
  kind: string;
  name: string;
  file: string;
  /** An SRDF's URDF, by its path among the files. */
  urdf?: string;
  /** Each ROS package a `package://` reference names, by its name: its folder's path from the files' root. */
  packages?: Record<string, string>;
  /** Each reference by an absolute path, as written: the file's path among the files. */
  references?: Record<string, string>;
  /** Each file its description names that the share left out: its path from the files' root, why, and that in words. */
  leftOut?: { name: string; reason: string; said: string }[];
}
/**
 * A share's manifest (`cad-share/3`, sealed by its service): its name, its document, its document's files (what a page
 * reads) and, where it travels with them, the source that made them (what its zip holds beside them, never a page's).
 */
export interface ShareManifest {
  format: 'cad-share/3';
  /** The share's name (its zip is named for it). */
  name: string;
  document: ShareDocument;
  /** The document's files, by their paths under the files' root, its own among them. */
  files: Record<string, ShareFile>;
  /** The source that made the document, by their paths under the same root; absent where none travels. */
  source?: Record<string, ShareFile>;
}
/**
 * The share service's reads of one share (`openShare`), each its sealed bytes (`IV || ciphertext-and-tag`): its
 * manifest, and one of its packs by its id. A share the service has none of is the host's to say.
 */
export interface ShareService {
  manifest(options?: CadRequestOptions): Promise<ArrayBuffer>;
  pack(pack: string, options?: CadRequestOptions): Promise<ArrayBuffer>;
}
/** A share's files as a page reads them (`openShareFiles`): its manifest's document and files, and each file's bytes. */
export interface ShareFiles {
  /** The page's id for the document: made from the share's id alone, the same in every commit of it. */
  id: string;
  name: string;
  document: ShareDocument;
  /** Each file's size and SHA-256, by its path (its version). */
  files: Map<string, { bytes: number; sha256: string }>;
  /** A file's bytes, checked against its size and SHA-256; null for a path that is none of the files. */
  read(path: string, options?: CadRequestOptions): Promise<Uint8Array | null>;
  dispose(): void;
}
/**
 * One document read from a set of files (`openFilesDocument`: files in hand, or a share's), a `CadDocument` as every
 * backend's is: its files, the document's own first, each with its size and version (its SHA-256), and `read`, a
 * file's bytes by its path (lent, as every backend's). Nothing it holds changes: it has no `watch` and no `build`. A kernel
 * document's exports are made in the page by the view core. `file` is its own file's path among the files.
 */
export interface CadFilesDocument extends CadDocument {
  /** Its own file's path among the files. */
  readonly file: string;
  readonly exports?: CadDocumentExports & { dispose(): void };
  /** Of a robot, what its resolver needs beside its files. */
  readonly facts?: Pick<ShareDocument, 'urdf' | 'packages' | 'references' | 'leftOut'>;
  dispose(): void;
}
/** The viewer's CAD service over one document read from files (`openLocalDocument`, `openShare`): that document alone. */
export interface CadFilesClient extends CadWorkspaceService {
  readonly document: CadFilesDocument;
  /** What the viewer shows it by: `/<its name>`. */
  readonly file: string;
}
export interface CadClientOptions {
  /** The host's events port, which an engine document's `watch` hears (the web's stream, the CAD app's sync); none: no `watch`. */
  events?: CadEventsPort | null;
  /** The host's store of documents' file bytes, behind the page's memory of them (the CAD app's frame storage). */
  store?: CadFileStore | null;
  /** Reads of documents the host holds already (the CAD app's launch carries its document's), each taken by its first open. */
  given?: { take(ref: string): object | null } | null;
  /** The view core a test stands in (every document of the client is read by it). */
  viewCore?: import('../lib/xbf/viewCore.js').ViewCore | null;
  /** Keep the view core's module in the browser's store: a client whose fetch the browser's HTTP cache does not see. */
  keepViewCore?: boolean;
  origin?: string;
  fetch?: typeof globalThis.fetch;
  pollIntervalMs?: number;
  /** Host visibility policy, evaluated at each polling interval. */
  shouldPoll?: () => boolean;
}

/**
 * What a local engine does for who asks (`GET /api/server`'s `capabilities`), as data: a chooser for the home's Import
 * (`pick`), one chooser of a file or a folder (`pickAny`, a Mac's), a file manager Reveal opens (`reveal`), the page's
 * link (`link`), the web viewer's page opened in the person's browser by the asker's own server (`openInBrowser`),
 * usage counted (`activity`).
 */
export interface WorkspaceCapabilities {
  pick: boolean; pickAny: boolean; reveal: boolean; link: boolean; openInBrowser: boolean; activity: boolean;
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
/** `GET /api/server`: the engine's facts, the system its file manager is, the person's home and the latest launch's folder, what it does for who asks. */
export interface WorkspaceServer extends EngineFacts {
  app: string;
  platform: 'darwin' | 'win32' | 'linux';
  home: string;
  start: string;
  capabilities: WorkspaceCapabilities;
  kinds: { reads: string[]; exports: Record<string, string[]> };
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
/** The person's settings (`GET /api/settings`), one for every view of both apps. */
export interface CadSettings {
  language: { locale: string | null };
  /** Null where the engine keeps no usage stats. */
  telemetry: CadConsent | null;
  whats_new: CadWhatsNew | null;
  notices: { dismissed: string[] };
}
/** A change of the settings (`PUT /api/settings`): what it names; `seen` and `dismissed` are added to, never taken from. */
export interface CadSettingsChange {
  language?: { locale: string | null };
  telemetry?: { share: boolean };
  whats_new?: { seen: readonly string[] };
  notices?: { dismissed: readonly string[] };
}
/**
 * What a workspace's watch hears: a place whose revision is another than its last read's (read it again), the engine's
 * facts or the settings as they are now, the engine going away and coming back, or a place it would not watch.
 */
export type WorkspaceChange =
  | { type: 'home'; place: HomePlace; revision: string | null }
  | { type: 'engine'; engine: EngineFacts }
  | { type: 'settings'; settings: CadSettings }
  | { type: 'connection'; connected: boolean }
  | { type: 'refused'; place?: HomePlace; error: string };
/**
 * A local engine's workspace (`createWorkspace`): the home, a place at a time, and what a person does to it; this
 * computer's actions; the person's settings; the engine itself; and their changes, heard on the host's events port. A
 * page with no engine (a share's, files in hand) has none.
 */
export interface Workspace {
  /** `GET /api/server`, as last read (the host's boot read, or its launch's), its engine's facts kept current by `watch`. */
  readonly server: WorkspaceServer;
  readonly capabilities: WorkspaceCapabilities;
  /** A place's read; with `q`, a search of it (no revision). */
  home(place: HomePlace, options?: CadRequestOptions & { q?: string }): Promise<HomeRead>;
  /** A row's picture (`GET /api/documents/<id>/thumbnail?v=<picture>`): its address, or its bytes as a `data:` address in a page that cannot load the engine's; null for none. */
  picture(row: Pick<HomeRow, 'id' | 'picture'>, options?: CadRequestOptions): Promise<string | null>;
  /** `POST /api/home`: each answers the document's row as it is now. */
  star(id: string, on: boolean): Promise<HomeRow>;
  opened(id: string): Promise<HomeRow>;
  remove(id: string): Promise<HomeRow>;
  /** A picture of the document as the page drew it, kept only while its file is `version` (the version it was read at). */
  keepPicture(id: string, png: Blob, version: string): Promise<HomeRow>;
  /** How many part occurrences the page read in the document at `version`, kept likewise. */
  count(id: string, parts: number, version: string): Promise<HomeRow>;
  readonly projects: {
    /** A folder opened as a project: the project, and whether it was made now (false: it was one, or is inside the one answered). */
    add(folder: string): Promise<{ project: HomeProject; made: boolean }>;
    /** A project forgotten, nothing in its folder: the projects as they now are. */
    remove(id: string): Promise<HomeProject[]>;
  };
  /** Import's chooser: a file, a folder (opening in `start`), or either where `capabilities.pickAny`; null when the person cancels. */
  pick(what?: 'file'): Promise<string | null>;
  pick(what: 'folder', options?: { start?: string | null }): Promise<string | null>;
  pick(what: 'any'): Promise<{ path: string; folder: boolean } | null>;
  /** Show a file or a folder, by its absolute path, in this computer's file manager. */
  reveal(path: string): Promise<void>;
  /** Open in: a document's files and the apps this computer has for each, and one opened in one of them (`"default"`: the system's own). */
  readonly openIn: {
    apps(id: string, options?: CadRequestOptions): Promise<CadOpenInApps>;
    open(id: string, target: string, app: string): Promise<void>;
  };
  /** A fresh link for the page's address (`<expires>.<mac>`), and when it expires (Unix seconds). */
  link(): Promise<{ link: string; expires: number }>;
  readonly settings: {
    read(): Promise<CadSettings>;
    write(change: CadSettingsChange): Promise<CadSettings>;
  };
  readonly engine: {
    /** `GET /api/server` read again. */
    read(options?: CadRequestOptions): Promise<WorkspaceServer>;
    /** The update button: a person's update of cad; refused where cad cannot update itself. */
    update(): Promise<EngineFacts>;
    /** A failed update put away for every page, by its attempt's start. */
    dismissUpdate(at: number): Promise<EngineFacts>;
  };
  /** What the page did, counted where the engine counts usage (`capabilities.activity`). Never fails. */
  activity(activity: CadActivity): void;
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

/** What `reportActivity` tells the page's server. */
export interface CadActivity {
  touched?: boolean;
  quickEdit?: boolean;
  /** The view's controls a person used since the last report (`@cad/ui`'s `usage/controls.js`). */
  controls?: { control: string; count: number; seconds: number }[];
  crash?: CadPageCrash;
}

/** What the server writes: an engine document's or a mesh file's kinds, and a KiCad board's (`cad export --as`). */
export type ExportFormat = 'step' | 'glb' | 'stl' | 'threemf' | 'dxf' | 'xbf' | 'original'
  | 'gerbers' | 'drill' | 'pos' | 'bom' | 'odb' | 'ipc2581' | 'pdf' | 'svg' | 'netlist';
export interface ExportSource { doc: string; revision: string }
/** One export: `epoch` is the session's (`ExportService.epoch`), `''` until the page has asked it. */
export interface ExportRequest { requestId: string; epoch: string; source: ExportSource; format: ExportFormat }
export interface ExportJob {
  id: string; requestId: string; epoch: string; filename: string;
  state: 'queued' | 'running' | 'cancelling' | 'cancelled' | 'failed' | 'ready' | 'expired';
  stage: string; sequence: number; createdAt: number; finishedAt: number; expiresAt: number;
  bytes?: number; error?: string;
  /** Expired because the browser fetched the whole file (it is deleted then), not by its window. */
  fetched?: boolean;
}
export interface ExportService {
  /** The formats it makes, where it makes only some (a page's own, with no engine): the viewer offers no other. */
  formats?: readonly string[];
  /** The session's epoch, which a request names so that a server restarted since refuses it. */
  epoch(signal?: AbortSignal): Promise<string>;
  create(request: ExportRequest, signal?: AbortSignal): Promise<ExportJob>;
  status(id: string, sequence?: number, signal?: AbortSignal): Promise<ExportJob>;
  /** Where the browser downloads a ready job's file: the session's own origin, never a token. */
  fileUrl(id: string): string;
}
