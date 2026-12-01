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
  url?: string;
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
 * answers one file's bytes by its listed name, a copy of the page's own (a reader may hand it to a Worker), as that
 * file's listed version: a file that moved since is refused (`code` `cad-document-moved`), and the document is
 * opened again. `watch` follows its changes and answers how to stop; a document that never changes has none.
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
 * `home`, `export`, `settings`; and the port's own: `connection` (`{ connected }`), when the backend goes away or comes
 * back, and `refused` (`{ kind: 'document' | 'place' | 'export' | 'watch', name?, error }`: a name the backend would not
 * watch, or all it was asked to watch (`watch`), and why).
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
 * What an engine answers of a document's next version (a KiCad or robot document's `next`): the version it has now, the build
 * writing it now (`building`, its last progress frame) and the last that failed (`failed`), the count of those to
 * wait past next (`progress`), and what the engine knows live of each parameter of that version (`parameters`:
 * whether it can write it back), null for a document with none.
 */
export interface CadVersionAnswer {
  version: string;
  building: Record<string, unknown> | null;
  failed: { model?: string; error?: string; reportable?: boolean; progress?: Record<string, unknown> | null } | null;
  progress: number | null;
  parameters: Record<string, unknown>[] | null;
}
/**
 * A KiCad board or schematic as a client serves it (`kicadDocument`): its id and kind, the name it is shown by, its
 * project's files the page reads (`read`: `path`, the document's own among `files`, each by its path relative to one
 * folder, and the `version` they are together), the plot the page's KiCad reader makes of them (`plot`: the payload,
 * and the version it is of), and, only where the files can change (an engine's), the wait for their next version
 * (`next`, a kernel document's: the version route).
 */
export interface CadKicadDocument {
  doc: string;
  kind: 'kicad_pcb' | 'kicad_sch' | string;
  name?: string;
  read(options?: { signal?: AbortSignal }): Promise<{ path: string; files: Map<string, Uint8Array>; version: string }>;
  plot(options?: { signal?: AbortSignal; sheet?: string; index?: boolean }): Promise<{ payload: CadPlotPayload; version: string }>;
  next?(after: string, options?: { signal?: AbortSignal; wait?: number; progress?: number }): Promise<CadVersionAnswer>;
}
/**
 * A URDF or an SRDF as a client serves it (`robotDocument`): its id and kind, the name it is shown by, its files the
 * page reads (`read`: the description, an SRDF's URDF and every mesh file it names, each by its path among them, the
 * `version` they are together, and what the page needs beside them to find each one its description names), the robot
 * the page's resolver makes of them (`resolve`: the payload, each mesh file by its host's URL and each primitive by
 * `robot-primitive:<sha256>`, the primitives' GLBs, and the version it is of), and, only where the files can change
 * (an engine's), the wait for their next version (`next`, a kernel document's: the version route).
 */
export interface CadRobotDocument {
  doc: string;
  kind: 'urdf' | 'srdf' | string;
  name?: string;
  read(options?: { signal?: AbortSignal }): Promise<{ path: string; version: string; names: string[]; unsent?: string[]; urdf?: string | null;
    packages?: Record<string, string> | null; references?: Record<string, string> | null;
    leftOut?: { name: string; reason: string; said?: string }[];
    bytes(name: string, options?: { signal?: AbortSignal }): Promise<Uint8Array | ArrayBuffer | null>; url(name: string): string }>;
  resolve(options?: { signal?: AbortSignal }): Promise<{ robot: CadRobotPayload; primitives: Map<string, Uint8Array>; version: string }>;
  next?(after: string, options?: { signal?: AbortSignal; wait?: number; progress?: number }): Promise<CadVersionAnswer>;
}
/**
 * A preview the engine refused, as a document's `parameters.preview` raises it: the
 * engine's message, its `code` (`no_worker`, `unknown_parameter`, `not_writable`, `not_a_number`,
 * `out_of_range`, `script_changed`, `busy`, `build_failed`), what to do about it (`hint`), for `not_writable`
 * the parameter's `reason`, and for `build_failed` the build's whole words (`detail`).
 */
export interface CadParametersRefusal extends Error { code: string; hint: string; reason?: string; detail?: string }
/**
 * A URDF or an SRDF resolved by the page (`lib/urdf/robotDescription.js`) into the articulation the page plays
 * (`common/articulation.js`), the visuals it draws (each at its rest placement, with its colour and the URL of the
 * mesh it draws), and what the description says about its links and joints, as written.
 */
export interface CadRobotPayload {
  schemaVersion: number;
  kind: 'urdf' | 'srdf';
  name: string;
  root: string;
  articulation: Record<string, unknown>;
  links: { name: string; placement: number[]; visuals: unknown[]; collisions: unknown[]; inertial: unknown }[];
  joints: Record<string, unknown>[];
  visuals: { id: string; link: string; label: string; placement: number[]; color: string; mesh: { format: string; url: string } }[];
  srdf: Record<string, unknown> | null;
  /** Always null: schema 2 names it, and the document type it described is gone. */
  sdf: null;
  [key: string]: unknown;
}
/** Byte tickets own their buffer exclusively: workers may detach it. URL tickets are approved by the provider. */
export type CadWorkerResourceTicket =
  | { kind: 'url'; url: string; headers?: Record<string, string>; cache?: RequestCache; maxBytes?: number }
  | { kind: 'bytes'; bytes: ArrayBuffer };
export interface CadResourceReadOptions extends CadRequestOptions { maxBytes?: number }
export interface CadResourceProvider {
  /** Main-thread lifetime of the current resource generation; issued worker requests observe it too. */
  readonly signal?: AbortSignal;
  /** Stable within one immutable authorization/generation scope; change it when that scope changes. */
  cacheKey?(url: string): string;
  readJson(url: string, options?: CadRequestOptions): Promise<unknown>;
  readBytes(url: string, options?: CadResourceReadOptions): Promise<ArrayBuffer>;
  byteLength(url: string, options?: CadRequestOptions): Promise<number | null>;
  resolveDependency(source: string, reference: string): string;
  workerTicket(url: string, options?: CadResourceReadOptions): Promise<CadWorkerResourceTicket>;
}
export interface CadRenderSession {
  resources: CadResourceProvider;
  signal: AbortSignal;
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
   * A `.kicad_pcb` or a `.kicad_sch` as the page reads it (`kicadDocument.js`): its project's files, which the page's
   * KiCad reader plots, and where they can change, the wait for their next version. Every host has it: an engine's
   * files by its routes, files read in the page (a share's, the files in hand) by their paths.
   */
  kicadDocument?(file: string, options?: CadRequestOptions): Promise<CadKicadDocument>;
  /**
   * A board's plot payload, made in the page from its files (`kicadDocument`'s `plot`). A `.kicad_sch`'s: `sheet`
   * (a sheet's path, `/` the root) draws that sheet's page alone, `index: false` leaves the hierarchy's index out (the
   * viewer reads it with the first sheet it shows).
   */
  plotPayload?(file: string, options?: CadRequestOptions & { sheet?: string; index?: boolean }): Promise<CadPlotPayload>;
  /**
   * A `.urdf` or an `.srdf` as the page reads it (`robotDocument.js`): its files, which the page's resolver resolves,
   * and where they can change, the wait for their next version. Every host has it: an engine's files by its routes,
   * files read in the page (a share's, the files in hand) by their paths.
   */
  robotDocument?(file: string, options?: CadRequestOptions): Promise<CadRobotDocument>;
  /** A robot a host hands over resolved: a test's stand-in; no host of this release has it. */
  robot?(file: string, options?: CadRequestOptions): Promise<CadRobotPayload>;
  /**
   * Where this service's documents are read (`CadDocuments`): an engine's by its document routes, a share's or files
   * in hand by their files. Every renderer that reads a `CadDocument` opens its file through it.
   */
  readonly documents: CadDocuments;
  /** The page's view core this service's documents are read by (its module beside the page, read with its fetch), made once. */
  viewCore(): import('../lib/xbf/viewCore.js').ViewCore;
  readonly resources: CadResourceProvider;
  createRenderSession(options?: { file?: string }): CadRenderSession;
  dispose(): void;
}
/** Reusable HTTP implementation, also used by existing catalog adapters: a viewer's server, with its engine. */
export interface CadClient extends CadWorkspaceService {
  readonly origin: string;
  serverInfo(options?: CadRequestOptions & { fresh?: boolean }): Promise<CadServerInfo>;
  plotPayload(file: string, options?: CadRequestOptions & { sheet?: string; index?: boolean }): Promise<CadPlotPayload>;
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
 * file's bytes by its path (a copy of its own). Nothing it holds changes: it has no `watch` and no `build`. A kernel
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
  resources?: CadResourceProvider;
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
  /** The KiCad reader a board's or a schematic's files are plotted by, by default the page's (a test's stand-in). */
  kicadPlotter?: { plot(request: { kind: string; path: string; files: [string, Uint8Array][]; sheet: string | null; index: boolean },
    options?: { signal?: AbortSignal }): Promise<CadPlotPayload> } | null;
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

export interface CadPlotPayload {
  schemaVersion: number;
  kind: string;
  /** What wrote the file (`"pcbnew 10.99"`), for wording only. */
  generator?: string;
  /** The board's connections still to make, each drawn as a ratsnest line. */
  unrouted: number | null;
  sheets: { name: string; width: number; height: number; background: string; layers: { id: string; kind: string; side: string; items: Record<string, unknown>[] }[] }[];
  /** The board's index, in sheet millimetres: what the board view's tools point with. */
  board?: Record<string, unknown>;
  [key: string]: unknown;
}
