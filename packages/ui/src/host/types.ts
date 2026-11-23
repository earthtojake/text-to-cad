import type { CadWorkspaceService } from '@cad/core/client';
import type { PromptContextPort } from '@cad/core/prompt';
import type { FileActions, FileSource } from '../file-viewer/types.js';
import type { ControlCount } from '../usage/controls.js';

/** Environmental effects are supplied by the app; shared UI never discovers a clipboard. */
export interface ClipboardPort {
  /**
   * `text` may still be on its way (a copied Quick Edit whose annotation is being saved): the write
   * starts inside the gesture that asked for it and takes the text when it arrives.
   */
  writeText(text: string | Promise<string>): Promise<void>;
  /** Read where the host exposes paste from its clipboard. */
  readText?(): Promise<string>;
  writeImage(image: Blob | Promise<Blob>): Promise<void>;
}
/**
 * A Quick Edit's .snapshot.json, made at Copy/Queue/Send: shared input, inline annotation
 * and measurements, with one job per drawn view (`cad <type> snapshot --annotation PACKET --camera authored` draws each),
 * and, from a board, the references the prompt names in it (`references`: its selectors, which `--job` lights).
 * `create` returns compact inline JSON up to 1024 UTF-8 bytes, otherwise writes it and answers its path; `read` fetches it. `createHttpPromptFiles` (`@cad/core/client`) is the
 * viewer server's.
 */
export interface PromptFiles {
  create(request: {
    name: string; input: string;
    views: Array<Record<string, unknown> & { label: string }>;
    annotation: Record<string, unknown> | null;
    references?: string[];
  }): Promise<{ snapshot: string; inline?: never } | { inline: string; snapshot?: never }>;
  read(path: string): Promise<Blob>;
  /** The folders a Quick Edit's message names its files by (`displayPath`): the workspace and the home. */
  folders?(): Promise<{ start?: string; home?: string }>;
}
/**
 * What the app menu links to — the running version (its release notes), the source and the
 * community — and how a link is followed. Build it with
 * `viewerLinks` (`@cad/ui/links`), which fills in the defaults.
 */
export interface ViewerLinks {
  /**
   * The version this host runs, as the app menu shows it and a new issue names it: `0.7.4` for the
   * release's own build, `0.7.4-dev.<build>` for a custom build of it (`viewerLinks`' `build`).
   */
  version: string;
  /** The release notes of the release it is, or a custom build was built on. */
  release: string;
  x: string;
  github: string;
  discord: string;
  /**
   * Where a person opens a new issue (GitHub's `issues/new`): the app menu's Send feedback (over
   * every file and on the home) and an alert's Report Issue fill one in for them to finish, through GitHub's `title`, `labels`
   * and `body` parameters: a title begun ("Feedback: ", "Issue: ") and, for Report Issue, the
   * `bug` label. Empty: none of them is offered.
   */
  issues: string;
  /**
   * Follow a link. A host whose page cannot open one itself (a page in a sandboxed frame) supplies
   * this; without it a link opens the ordinary way, in a new tab.
   */
  open?(url: string): Promise<void>;
}
/** One export the page started and has not yet handed to the browser: its request and the name it downloads as. */
export interface ExportRecord { request: import('@cad/core/client').ExportRequest; filename: string }
/** The browser's own downloads. No picker, handle or server path crosses this port. */
export interface DownloadPort {
  /** Hands the browser a same-origin file URL to download as `filename`; where it goes is the browser's setting. */
  save(url: string, filename: string): void;
  /** The exports still under way when the page was last here, to pick up again. */
  restore?(): ExportRecord[];
  /** Keeps the exports under way, for `restore` after a reload; never a file. */
  remember?(value: ExportRecord[]): void;
}
/**
 * A place on the host's home: the documents opened lately across every project (`recents`), the pinned ones, the
 * documents in no project (`standalone`), or one project's page, by the project's id.
 */
export type HomeLocation = { view: 'recents' | 'pinned' | 'standalone' } | { view: 'project'; project: string };
/** What a link or Open in new tab names: a document, by its id (one whose row carries none: its path), or a place on the home. */
export type NavigationTarget = { document: string } | { home: HomeLocation };
export interface ViewerHost {
  background?: CadWorkspaceService['background'];
  downloads?: DownloadPort;
  files: FileSource;
  fileActions?: FileActions;
  clipboard: ClipboardPort;
  promptContext: PromptContextPort;
  /** Makes a Quick Edit's views and annotation as one snapshot JSON file. Absent: a prompt carries none of them. */
  promptFiles?: PromptFiles;
  /**
   * Show a file, by its absolute path, in this view: a pick in the explorer, a renderer's link.
   * `home` shows the host's home in this view: its recent models, what it shows with no file. A
   * host with a home offers it, and the navbar's logo is the way to it from a file. A view that
   * shows one file alone (a host's file handler, whose own file tree is its navigation) offers
   * neither: it has no explorer, and a renderer's link to another file is plain text there.
   */
  navigation: {
    openFile?(path: string): void;
    /** The home, at a place on it where one is named (a project's page: the navbar's project name). */
    home?(location?: HomeLocation): void;
    /**
     * A target's own address in this host, for a real link (`<a href>`): a person opens it in a new tab with ⌘ or Ctrl
     * and a click, a middle click, or the link's own menu, and a plain click shows it in this view. Null for a target
     * with no address. A host whose pages have no address of their own (a page in a sandboxed frame) has none of this,
     * and every row is a button.
     */
    hrefOf?(target: NavigationTarget): string | null;
    /**
     * Open a target beside this view, which stays as it is: the item every document's and project's menu offers.
     * `kind` says where, which is the item's words: `"tab"`, a new tab of this browser (the web page: "Open in new
     * tab"), or `"browser"`, the person's browser (a page in an app's frame: "Open in browser"). Absent: no item.
     * `places: false`: the host opens a document beside the view but not a place on the home (the CAD app, whose
     * server opens a document's page by its name and nothing else): a project's menu then has no such item.
     */
    openBeside?: { kind: 'tab' | 'browser'; places?: boolean; open(target: NavigationTarget): void | Promise<void> };
  };
  /**
   * The person's navigation: the control every 3D view's corner turns the camera with, the axis balls (`axes`, the
   * default) or the view cube (`cube`), and Display's Navigation row that changes it. Kept for every CAD view by the host
   * (`CadViewer` reads and keeps it through its client's `navigation`: `useNavigationGizmo`). Absent: the axis balls, and
   * no row.
   */
  navigationGizmo?: { value: 'axes' | 'cube'; onChange(value: 'axes' | 'cube'): void } | null;
  /**
   * Whether the person's 3D views show the floor grid (on by default), and Display's Show grid that changes it: kept for
   * every CAD view by the host as `navigationGizmo` is (`CadViewer`: its client's `grid`, `useShowGrid`). Absent: each
   * file keeps its own, as before.
   */
  showGrid?: { value: boolean; onChange(value: boolean): void } | null;
  /** The navbar's links: the version, X, Discord, GitHub and new issues. A host with none gets none. */
  links?: ViewerLinks;
  /**
   * What the person used, for the host to count: its telemetry, never what they made. Absent, nothing is
   * counted. `quickEdit`: a Quick Edit reached its destination -- copied, queued or sent. `controls`: which of
   * the view's controls a person used since the last report, and how long a tool that stays on was on
   * (`usage/controls.js`), at most every minute; absent, they are not counted.
   */
  usage?: { used(feature: 'quickEdit'): void; controls?(counts: ControlCount[]): void };
  /**
   * `platform` names the keyboard's modifiers (⌘ on `darwin`, Ctrl elsewhere); `reducedMotion` is
   * the app's own motion setting, honoured beside the system's `prefers-reduced-motion`. `compact`
   * is a view drawn with no chrome (the library's picture of a model, drawn out of sight): a
   * renderer draws the model alone — not its tools, its view's controls, its cube or its Quick
   * Edit — and the view has no navbar. `locale` is the language the view reads in, as the host
   * resolved it (`@cad/ui/i18n`'s `useLanguage`: the person's choice, else what the context
   * infers); one it does not speak, or none, reads English.
   */
  environment: { colorScheme: 'light' | 'dark'; locale?: string; platform?: string; reducedMotion?: boolean; compact?: boolean };
}
