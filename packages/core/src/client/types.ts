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
  /** Whether this computer has a file chooser for the home's Open. */
  pick?: boolean;
  /** `darwin`, `win32` or `linux`: which file manager Reveal opens. */
  platform?: string;
  /** The person's home folder, `/`-separated. */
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
 * A model in the library every CAD view shares (`GET /api/v1/documents`): times in seconds. The API
 * names a row's document kind `kind` and its record's `record`; the client hands the library the
 * record's as `kind`, the document's as `documentKind`.
 */
export interface CadRecent {
  /** The document's id: its page is `/<id>`, its picture `thumbnail()`'s. */
  id: string;
  /** Where its kind's reads are (`/api/v1/documents/<kind>/<id>`). */
  api?: string;
  /** The document's kind (`model`, `step`, `xbf`, `stl`, ...). */
  documentKind?: string;
  path: string; name: string; folder: string;
  /** Identity namespace: the script folder in 0.8; a file’s folder for an opened file. */
  namespace?: string;
  /** When a page last opened it; null for a model no page has opened. */
  opened: number | null;
  /** When it last changed: a file's time on disk (null once it is gone), a model's run. */
  updated: number | null;
  /** When its record was first made: a model's first run, a file's first open; null for a record from before the engine kept it. */
  created: number | null;
  pinned: boolean; missing: boolean;
  /** The picture's name (its content's), and when it was taken. */
  thumbnail: string | null; pictured: number | null;
  /** A file's size on disk, in bytes; null once it is gone, and for a document built from code (its script is never read). */
  size?: number | null;
  /** A CAD file on disk, or a document built from code: a model's, or a shape a program handed over. */
  kind: 'file' | 'model' | 'shape';
  /** A model's or a shape's: the script it was built from (a shape's home). */
  script?: string;
}
/** Whether the person's usage stats are sent (`/api/v1/settings`' `telemetry`): `reason` says who decided, `ask` whether the views ask (nobody has answered, and not in CI or a development install). */
export interface CadConsent { share: boolean; reason: 'default' | 'untold' | 'choice' | 'environment' | 'unavailable'; ask?: boolean; policy: string; saved?: boolean }
/** What's new (`/api/v1/settings`' `whats_new`): the releases, by their minor (`0.11`), whose notes the person has seen, and the one the engine runs. */
export interface CadWhatsNew { seen: string[]; release: string | null }
export interface CadCatalog {
  entries: CadEntry[];
  /** Why an id asked for has no row: the engine holds no such document (its words name the command that builds it again). */
  missing?: string;
  [key: string]: unknown;
}
/** One folder's subfolders and CAD files (`GET /api/v1/local/folder`). */
export interface CadFolder { path: string; entries: { name: string; kind: 'directory' | 'file' }[]; truncated: boolean }
/** The CAD files nested under a folder whose path below it holds the query (`GET /api/v1/local/folder?q=`). */
export interface CadSearch { path: string; results: string[]; truncated: boolean }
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
 * What `GET /api/v1/documents/dxf/<id>/drawing` answers: a drawing's modelspace, flattened to the
 * five primitive shapes ezdxf reduces every entity to and its text, placed, in
 * DXF coordinates with y UP. `color: null` is the default pen, painted with the
 * theme's foreground; `bounds: null` is a drawing with nothing in it. See
 * `apps/web/docs/backend.md`.
 */
export interface CadDrawingPayload {
  schemaVersion: number;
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
    /** Cap height, and the advance width the server measured, in the string's own units. */
    height: number;
    width: number;
    /** `[a, b, c, d, e, f]`: the string's space (baseline-left at the origin, y up) to the drawing's. */
    transform: [number, number, number, number, number, number];
  })[];
  [key: string]: unknown;
}
/**
 * Where a page reads a document the engine serves (an `.xbf`, a STEP, a model): its id, its
 * kind, its kind's API URL (`/api/v1/documents/<kind>/<id>`, on the client's origin), and the fetch
 * every read of it is made with (the client's own: the CAD app's travels over its tunnel).
 */
export interface CadEngineDocument {
  doc: string;
  kind: string;
  url: string;
  fetch: typeof fetch;
}
/**
 * What a save of a model's parameters answers (`POST /api/v1/documents/model/<id>/parameters`): each
 * value the engine wrote into the script (one equal to the script's is not written, and not listed),
 * with the script's absolute path and the line it is on, and the models it built again.
 */
export interface CadParametersSaved {
  id: string;
  written: { name: string; from: number; to: number; file: string; line: number }[];
  rebuilt: string[];
}
/**
 * What a preview of a model's parameters answers (`POST /api/v1/documents/model/<id>/preview`): the model
 * built at those values for this page alone, nothing written -- its own id and the URL its structure and
 * parts are read at (a document's routes), its version, the document version it was built against
 * (`basis`), the values it differs from the document by, the build's seconds and how its memo went. `preview:
 * null`: the values are the document's (the page's previews let go). `superseded`: a newer request of the
 * same document took its place before it built.
 */
export interface CadParametersPreview {
  id: string;
  preview?: { id: string; url: string; version: string; basis: string | null; values: Record<string, number>;
    seconds: number | null; memo: Record<string, number> | null } | null;
  superseded?: boolean;
}
/**
 * A save or a preview the engine refused, as `setModelParameters` and `previewModelParameters` raise it: the
 * engine's message, its `code` (`no_worker`, `unknown_parameter`, `not_writable`, `not_a_number`,
 * `out_of_range`, `script_changed`, `busy`, `build_failed`), what to do about it (`hint`), for `not_writable`
 * the parameter's `reason`, and for `build_failed` the build's whole words (`detail`).
 */
export interface CadParametersRefusal extends Error { code: string; hint: string; reason?: string; detail?: string }
/**
 * What `GET /api/v1/documents/<urdf|srdf>/<id>/structure` answers: a URDF or an SRDF resolved by the server into the articulation
 * the page plays (`common/articulation.js`), the visuals it draws (each at its rest placement,
 * with its colour and the URL of the mesh it draws), and what the description says about its
 * links and joints, as written. See `packages/cad/src/cad_server/robot_payload.py`.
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
export type ViewportBackground = 'light' | 'dark' | 'system';
export type NavigationGizmo = 'axes' | 'cube';
/**
 * One of the person's settings kept for every CAD view and shown live (`personSetting.js`): Display's Background,
 * Navigation and Show grid, and the navbar's Donate and Discord buttons. Read as its first listener subscribes and as the person comes back to the page; `update` shows a choice
 * at once and keeps it.
 */
export interface PersonSetting<Value extends string | boolean> {
  getSnapshot(): Value;
  subscribe(listener: () => void): () => void;
  update(value: Value): void;
}

/** Domain service consumed by renderers; HTTP metadata stays on its adapter. */
export interface CadWorkspaceService {
  exports?: ExportService;
  getSnapshot(): CadCatalogSnapshot;
  subscribe(listener: () => void): () => void;
  refresh(options?: CadRequestOptions & {file?: string;markRefreshing?: boolean}): Promise<CadCatalog>;
  /** The row of a document, by its absolute path or its id, read when the catalog has none yet. */
  resolveEntry(path: string, options?: CadRequestOptions): Promise<CadEntry>;
  /** The row the catalog has of a document (its path, or its id), joined by the document's id; null when it has none. */
  entryOf?(path: string): CadEntry | null;
  serverInfo(options?: CadRequestOptions & { fresh?: boolean }): Promise<CadServerInfo>;
  folder(path: string, options?: CadRequestOptions): Promise<CadFolder>;
  search(path: string, query: string, options?: CadRequestOptions): Promise<CadSearch>;
  /** The home's library, newest first. */
  recents(options?: CadRequestOptions): Promise<CadRecent[]>;
  /**
   * A change to the library (`open`, `pin`, `unpin`, `thumbnail`; `remove` a file's entry, its file
   * untouched; `delete` a model, its entry and the engine's copy): the library as it now is.
   */
  changeRecents(change: { action: 'open' | 'pin' | 'unpin' | 'remove' | 'delete' | 'thumbnail'; path: string; png?: string }): Promise<CadRecent[]>;
  /** Keep a model's picture in the library: the light viewport's, which the home shows in both themes. */
  keepThumbnail(png: Blob, path: string): Promise<CadRecent[]>;
  /** A library picture, of the row it is of (its document's id, the picture's name), as a data URL; null when there is none. */
  thumbnail(model: { id?: string; thumbnail?: string | null }, options?: CadRequestOptions): Promise<string | null>;
  /** The URL of a library picture (`GET /api/v1/documents/<id>/thumbnail`), versioned by the picture's name. */
  thumbnailUrl(model: { id?: string; thumbnail?: string | null }): string;
  /** Open: the model the person picks with the desktop's chooser, by its absolute path, or null. */
  pick(): Promise<string | null>;
  /** Show a file, by its absolute path, in the desktop's file manager. */
  reveal(path: string): Promise<void>;
  /** Open in: the document's files and the apps this computer has for each (`GET /api/v1/local/open-in?id=`). */
  openInApps(id: string, options?: CadRequestOptions): Promise<CadOpenInApps>;
  /** Open one of the document's files (`target`, from `openInApps`) in one of its apps, or `"default"`, the OS's own (`POST /api/v1/local/open`). */
  openIn(id: string, target: string, app: string): Promise<void>;
  /** Whether the person's usage stats are sent; with `share`, their answer (Settings' Telemetry switch). */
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
  /**
   * Whether the navbar shows its Donate and Discord buttons, for every CAD view (each shown by default): Settings'
   * Community. A live store each. Optional, as `navigation`: without it, both are shown.
   */
  community?: { donate: PersonSetting<boolean>; discord: PersonSetting<boolean> };
  /** What's new: the releases whose notes the person has seen and the one the engine runs (null from a server before it); with `seen`, releases to add to them. */
  whatsNew(seen?: readonly string[]): Promise<CadWhatsNew | null>;
  /** A fresh link (`<expires>.<mac>`) for the page's own address, and when it expires (Unix seconds); an empty object behind a deployment's own proxy, which issues none. */
  link(): Promise<{ link?: string; expires?: number }>;
  /**
   * What the page did -- a person touched it, sent a Quick Edit, used its controls, or the page crashed (`crashOf`) --
   * noted by the server and sent only with consent. Never fails.
   */
  reportActivity(activity: CadActivity): void;
  /** The update button's click: a person's update of cad (`POST /api/v1/local/update`); refused (409) where cad cannot update itself. */
  startUpdate(): Promise<Pick<CadServerInfo, 'release' | 'instance' | 'cadUpdate'>>;
  /** A failed update put away for every page, by its attempt's start (`at`). */
  dismissUpdate(at: number): Promise<Pick<CadServerInfo, 'release' | 'instance' | 'cadUpdate'>>;
  /**
   * Send feedback (`POST /api/v1/feedback`): the person's report, which the page's server forwards to the project's
   * API with its release, platform and agent app (unless `include_context` is false). Answers the report's `id`;
   * a report not taken rejects with a `CadFeedbackError`. Sent whatever the telemetry setting: the person pressed Send.
   */
  feedback(report: CadFeedbackReport): Promise<{ id: string }>;
  /** What the server adds to a report (`GET /api/v1/feedback`): where it comes from, and its release, platform and agent app where known. */
  feedbackContext(): Promise<{ source: 'viewer' | 'app'; version?: string; platform?: string; app?: string }>;
  /**
   * A `.kicad_pcb` drawn on the server as geometry per layer (its document's `plot`); the client never parses KiCad's files.
   * A `.kicad_sch`'s: `sheet` (a sheet's path, `/` the root) draws that sheet's page alone, `index: false` leaves the
   * hierarchy's index out (the viewer reads it with the first sheet it shows).
   */
  plotPayload(file: string, options?: CadRequestOptions & { sheet?: string; index?: boolean }): Promise<CadPlotPayload>;
  /**
   * A board's 3D models table (`GET <board>/models`): each model name its footprints write, a STEP the engine
   * serves by `document` (`engineDocument`), or the reason it has none (`missing`). The page names no path.
   */
  boardModels?(file: string, options?: CadRequestOptions): Promise<Record<string, CadBoardModel>>;
  /** A `.dxf` flattened to 2D render primitives on the server; the client never parses DXF. */
  drawing(file: string, options?: CadRequestOptions): Promise<CadDrawingPayload>;
  /** A robot description resolved for the page (`cad_server.robot_payload`): its document's `structure`. */
  robot(file: string, options?: CadRequestOptions): Promise<CadRobotPayload>;
  /**
   * `POST /api/v1/documents`: where the page reads a document the engine serves (an `.xbf`, a STEP, a model),
   * through this server (`lib/xbf/xbfDocument.js`), once the engine holds it. A host without an
   * engine leaves it out, and the xbf renderer says it cannot open the file.
   */
  /** `onProgress` hears each frame of the engine's import of the file while it reads it (a STEP's), as the build frames are shaped. */
  engineDocument?(file: string, options?: CadRequestOptions & { onProgress?(frame: Record<string, unknown>): void }): Promise<CadEngineDocument>;
  /** Whether the engine holds a read of the document now (its envelope's `held`), asked without starting one. */
  engineHolds?(file: string, options?: CadRequestOptions): Promise<boolean>;
  /**
   * `POST /api/v1/documents/model/<id>/parameters`: new values for a model's declared parameters, by
   * name, each a finite number. The engine rewrites them in the model's script and builds it again,
   * and answers once that build has ended; a refusal rejects with a `CadParametersRefusal`. The one
   * call of a view that changes a design. A host that cannot make it leaves it out, and its views
   * show a model's parameters without a way to save them.
   */
  setModelParameters?(id: string, values: Record<string, number>, options?: CadRequestOptions): Promise<CadParametersSaved>;
  /**
   * `POST /api/v1/documents/model/<id>/preview`: the model at other values of its declared parameters, for
   * this page alone (`page`, the page's own token): the engine builds it in the model's worker and writes
   * nothing; the page reads the preview's structure and parts as a document's. `{}` lets the page's previews
   * go. A host that cannot make it leaves it out, and its views show a value only once it is saved.
   */
  previewModelParameters?(id: string, values: Record<string, number>, options: CadRequestOptions & { page: string }): Promise<CadParametersPreview>;
  readonly resources: CadResourceProvider;
  createRenderSession(options?: { file?: string }): CadRenderSession;
  dispose(): void;
}
/** Reusable HTTP implementation, also used by existing catalog adapters. */
export interface CadClient extends CadWorkspaceService {
  readonly origin: string;
}
export interface CadClientOptions {
  resources?: CadResourceProvider;
  origin?: string;
  fetch?: typeof globalThis.fetch;
  /** The catalog poll's first interval; it doubles, up to 30 s, while the catalog is unchanged. 0 polls nothing. */
  pollIntervalMs?: number;
  /** Host visibility policy, evaluated at each polling interval. */
  shouldPoll?: () => boolean;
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
 * A report as the page sends it (`feedback`), as JSON: up to 24 MiB with its screenshots. `alert` is a bug's error card, its paths already written as the file's
 * name (`@cad/ui`'s `bugReport.js`); `language` the locale the page reads in. The server adds `source`, `version`,
 * `platform` and `app`, the last three only where `include_context` is true, and refuses a report naming any of them.
 */
export interface CadFeedbackReport {
  kind: 'bug' | 'idea' | 'other';
  /** What the person wrote: required, but where `alert` is sent, which is then the report (absent, not empty). */
  message?: string;
  email?: string;
  language?: string;
  alert?: CadFeedbackAlert;
  /** The person's own screenshots, sent whatever `include_context` says: at most 3, each at most 5 MiB decoded. */
  screenshots?: CadFeedbackScreenshot[];
  include_context: boolean;
}
export interface CadFeedbackAlert { title: string; message?: string; reason?: string; details?: string; file?: string }
/** A screenshot as a report carries it: its type and its bytes in standard base64, with no `data:` prefix. */
export interface CadFeedbackScreenshot { type: 'image/png' | 'image/jpeg' | 'image/webp'; data: string }
/**
 * A report not taken: `status` as the server answered it (`0`: no answer from the page's own server; `502` with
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

/** What the server writes: an engine document's or a mesh file's kinds, and a KiCad board's (`cad kicad_pcb export --to`). */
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
  /** A STEP's PMI, checked in the file as written (none where the format carries none). */
  pmiVerification?: { matched: number; total: number; problems: string[]; sha256: string } | null;
}
export interface ExportService {
  /** The session's epoch, which a request names so that a server restarted since refuses it. */
  epoch(signal?: AbortSignal): Promise<string>;
  create(request: ExportRequest, signal?: AbortSignal): Promise<ExportJob>;
  status(id: string, sequence?: number, signal?: AbortSignal): Promise<ExportJob>;
  /** Where the browser downloads a ready job's file: the session's own origin, never a token. */
  fileUrl(id: string): string;
}

/** One model of a board's 3D models table: a STEP the engine serves by its document id, or why there is none. */
export type CadBoardModel =
  | { file: string; document: string; api: string; stamp: string; missing?: undefined }
  | { file: string; missing: "not-found" | "vrml-only" | "outside" | "too-large" | "not-step" | "embedded" | "too-many" | string };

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
