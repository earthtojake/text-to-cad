import type { CadFeedbackContext, CadFeedbackReport, ViewportBackground } from '@cad/core/client';
import type { PromptContextPort, ResourceRef } from '@cad/core/prompt';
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
 * What this host's prompts name the document on screen by, where an agent reading them could not reach it as the
 * view names it (a shared model, whose page is on another computer than the agent): `resource` stands for it in a
 * Quick Edit's and a screenshot's prompt, as its file, in each reference into it, which keeps its target, and in its
 * snapshot packet's `input`, and in what Copy Reference and a chip copy.
 */
export interface PromptSubject {
  resource?: ResourceRef;
}
/**
 * What Settings and the navbar link to — the running version (its release notes), the source, the
 * community and where to donate — and how a link is followed. Build it with
 * `viewerLinks` (`@cad/ui/links`), which fills in the defaults.
 */
export interface ViewerLinks {
  /**
   * The version this host runs, as Settings' About shows it: `0.7.4` for the
   * release's own build, `0.7.4-dev.<build>` for a custom build of it (`viewerLinks`' `build`).
   */
  version: string;
  /** The release notes of the release it is, or a custom build was built on. */
  release: string;
  /** The project's source: Settings' About's GitHub. */
  github: string;
  /** The community's chat: the navbar's Discord icon (Settings' Community shows or hides it). Empty: neither is offered. */
  discord: string;
  /** Where a person donates to the project: the navbar's Donate button. Absent or empty: none is offered. */
  donate?: string;
  /** The viewer's page of the documentation: Settings' Help's Documentation. Absent or empty: none is offered. */
  docs?: string;
  /**
   * Follow a link. A host whose page cannot open one itself (a page in a sandboxed frame) supplies
   * this; without it a link opens the ordinary way, in a new tab.
   */
  open?(url: string): Promise<void>;
}
/**
 * One measure of what an account used against what its plan allows: machine time (`time`, in seconds) or what it keeps
 * (`storage`, in bytes), this month's.
 */
export interface AccountUsage { id: 'time' | 'storage'; used: number; limit: number }
/**
 * The account the page is signed in to, where the host's pages are a service's that people sign in to: who it is, what
 * it used of its plan, the page where it is managed, and signing out. The navbar shows it beside Settings, on the
 * home and over a document; a host with no account (an engine's page, a share opened by anyone) has none.
 */
export interface AccountPort {
  /** Its name, where it has one ("" for none), its email, and its username where the host gives one. */
  name: string;
  email: string;
  username?: string;
  usage?: readonly AccountUsage[];
  /** The account's own page, an address of the host's: its tokens, files and shares, and deleting it. */
  manage?: string | null;
  /** Sign out, as the host signs out: the page goes where the host sends it. */
  signOut(): Promise<void>;
}
/**
 * Send feedback: the feedback dialog's report, sent to the project (`FeedbackDialog`, opened from the navbar's Feedback,
 * Settings' About and an alert card's Report bug). `send` answers the report's id, or rejects with the status the
 * report was refused with (`CadFeedbackError`, `@cad/core/client`: `status`, `error`, a 429's `retryAfter`). `context`
 * is what goes with a report the person leaves its diagnostics in, as the service will add it (its `version`,
 * `platform` and agent `app`), which the dialog shows before it is sent. A workspace's `feedback` is both
 * (`@cad/core/client`'s `createWorkspace`).
 */
export interface FeedbackPort {
  send(report: CadFeedbackReport): Promise<{ id: string }>;
  context?(): Promise<Omit<CadFeedbackContext, 'source'> & { source?: CadFeedbackContext['source'] }>;
}
/** The browser's own downloads. No picker, handle or server path crosses this port. */
export interface DownloadPort {
  /** Hands the browser a file URL of this page to download as `filename`; where it goes is the browser's setting. */
  save(url: string, filename: string): void;
}
/**
 * A place on the host's home: the documents opened lately across every project (`recents`), the starred ones
 * (`pinned`), or one project's page, by the project's id: one folder of it, `path` below its root (`/`-separated; none,
 * or `""`, its root).
 */
export type HomeLocation = { view: 'recents' | 'pinned' } | { view: 'project'; project: string; path?: string };
/** What a link or Open in new tab names: a document, by its id (one whose row carries none: its path), or a place on the home. */
export type NavigationTarget = { document: string } | { home: HomeLocation };
export interface ViewerHost {
  /**
   * The person's Background, the model area's, the same in every file and every CAD view: System (the default: the
   * app's theme, `environment.colorScheme`), Light or Dark, and Settings' Background row that changes it. Kept by the
   * host (`CadViewer`: the shell's settings, `ViewerShell.display`). Absent: System, as the renderers' own preferences
   * say otherwise only in a host of tests.
   */
  background?: { value: ViewportBackground; onChange(value: ViewportBackground): void } | null;
  downloads?: DownloadPort;
  files: FileSource;
  fileActions?: FileActions;
  clipboard: ClipboardPort;
  promptContext: PromptContextPort;
  /** What a prompt names the document on screen by. Absent: as the view names it. */
  promptSubject?: PromptSubject;
  /**
   * Show a file, by its absolute path, in this view: a renderer's link, a card of the home's.
   * `home` shows the host's home in this view: its recent models, what it shows with no file. A
   * host with a home offers it, and the navbar's logo, Home, is the way to it from a file (over the
   * home, to Recents); `homeHref`, where the home has an address of its own (the web page's `/`),
   * makes the logo a real link, so a new tab is the browser's. A view that shows one file alone (a
   * host's file handler, whose own file tree is its navigation) offers neither: its logo opens
   * Settings, and a renderer's link to another file is plain text there.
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
   * default) or the view cube (`cube`), and Settings' Navigation row that changes it. Kept for every CAD view by the host
   * (`CadViewer`: the shell's settings, `ViewerShell.display`). Absent: the axis balls, and no row.
   */
  navigationGizmo?: { value: 'axes' | 'cube'; onChange(value: 'axes' | 'cube'): void } | null;
  /**
   * Whether the person's 3D views show the floor grid (on by default), and Settings' Show grid that changes it: kept for
   * every CAD view by the host as `navigationGizmo` is. Absent: each file keeps its own.
   */
  showGrid?: { value: boolean; onChange(value: boolean): void } | null;
  /**
   * Whether the navbar shows its Donate and Discord buttons (each shown by default), which Settings' Community hides or
   * shows. Kept for every CAD view by the host as `showGrid` is (`CadViewer`: the shell's settings, `ViewerShell.community`). Absent: both
   * shown, where `links` has their address, with no Community section.
   */
  community?: {
    donate: { value: boolean; onChange(value: boolean): void } | null;
    discord: { value: boolean; onChange(value: boolean): void } | null;
  } | null;
  /** The links Settings' About and the navbar show: the version, Discord, Donate and GitHub. A host with none gets none. */
  links?: ViewerLinks;
  /** Where a report goes: Settings' About's Send feedback and an alert card's Report bug. Absent: neither is offered. */
  feedback?: FeedbackPort;
  /**
   * The navbar's logo, where the host's pages wear a mark of their own (a hosted service's): the address of a picture
   * drawn at 16px square in the logo's place, doing all the logo does. Absent: the text-to-cad "C".
   */
  mark?: string;
  /** The account the page is signed in to, in the navbar beside Settings, where the host has one (`AccountPort`). */
  account?: AccountPort | null;
  /**
   * Where a person reports a document to the people who run the host, where they take reports (a hosted service's
   * documents, whoever reads them): the address of its form for the document of an id, which the document's ⋯ menu
   * opens in a new tab as Report. Absent, or null for a document: no such item.
   */
  report?(document: string): string | null;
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
   * is a view drawn with no chrome (a small inline view): a
   * renderer draws the model alone — not its tools, its view's controls, its cube or its Quick
   * Edit — and the view has no navbar. `locale` is the language the view reads in, as the host
   * resolved it (`@cad/ui/i18n`'s `useLanguage`: the person's choice, else what the context
   * infers); one it does not speak, or none, reads English.
   */
  environment: { colorScheme: 'light' | 'dark'; locale?: string; platform?: string; reducedMotion?: boolean; compact?: boolean };
}
