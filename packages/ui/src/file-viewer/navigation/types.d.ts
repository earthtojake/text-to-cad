/** Package-owned contracts for the shared navigation primitives. */
import type { ComponentType, ReactNode } from "react";
import type { FileSource } from "../types.js";

/* -------------------------------------------------------------------- */
/* The file menu                                                         */
/* -------------------------------------------------------------------- */

/** What a host can do with a document: its path copied, a link to its page copied, its file shown in the file manager, its page opened in the browser. */
export type EntryAction = "copy-path" | "copy-link" | "reveal" | "browser";
export type Platform = "darwin" | "win32" | "linux";
/** One item; Open in's say whether they can open now (`enabled`) and why not (`reason`, their hint). */
export type EntryMenuItem = { action: EntryAction; label: string; enabled?: boolean; reason?: string };

export const ENTRY_ACTIONS: readonly EntryAction[];
/** A home card's actions: Copy path, Copy link, then Reveal in the file manager, each where the host can do it. */
export function entryMenu(platform: Platform, capabilities: ReadonlySet<EntryAction>, t?: (key: string) => string): EntryMenuItem[];
export function revealLabel(platform: Platform, t?: (key: string) => string): string;
/** Open in's groups, in order; the drawing parts them with separators. */
export type OpenInGroup = "places" | "source" | "exports" | "default";
/** One place Open in opens the document in; an app's (`action: "app"`) names the file (`target`) and the app (`app`, or `"default"`). */
export type OpenInEntry = { action: EntryAction | "app"; label: string; enabled: boolean; reason?: string; group: OpenInGroup; target?: string; app?: string };
/**
 * The navbar's Open in: Browser and the file manager by its name (Finder, File Explorer, File manager), each where the
 * host can do it; then, from the host's answer (`files`), the source's apps, each present export's apps as "App (file)",
 * and Default app. What opens the source is disabled, with its reason, while it was moved or deleted; an app that
 * refuses its file (`refuses`: a KiCad older than the file's format) is disabled, saying so.
 */
export function openInMenu(platform: Platform, capabilities: ReadonlySet<EntryAction>, t?: (key: string, params?: Record<string, unknown>) => string,
  state?: { sourceMissing?: boolean; files?: import("../types.js").OpenInFiles | null }): OpenInEntry[];
export function fileManagerName(platform: Platform, t?: (key: string) => string): string;

/* -------------------------------------------------------------------- */
/* The explorer                                                          */
/* -------------------------------------------------------------------- */

/**
 * The file explorer the navbar's file name opens: one folder at a time from the open file's folder,
 * its subfolders opening inline (a double-click opens one in their place), a breadcrumb to climb (an
 * ellipsis for the folders above the crumbs that fit), and a search under the folder it is in. A
 * pick is `onOpen`.
 */
export const FolderExplorer: ComponentType<{
  source: Pick<FileSource, "list" | "search">;
  /** The open file, by its absolute path (a document with no file of its own: its id). */
  file: string;
  /** Where it starts: the open file's folder unless given (a model's: where the explorer was last, else home). */
  folder?: string | null;
  onOpen: (path: string) => void;
  /** The folder it is in, each time it changes (its first included). */
  onFolderChange?: (folder: string) => void;
}>;
/** The folders from the top of `path`'s filesystem down to it, `/`-separated. */
export function folderTrail(path: string): { name: string; path: string }[];
/** The folder holding `path`. */
export function parentFolder(path: string): string;

/** The one status screen, used by every full-area state in both apps: quiet, a 22rem column centred in the area. */
export const EmptyState: ComponentType<{
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}>;
/** A status screen's action: the panel's small quiet button. */
export const StatusAction: ComponentType<import("react").ButtonHTMLAttributes<HTMLButtonElement>>;

export function fuzzyMatch(
  needle: string,
  haystack: string,
): { score: number; indices: number[] } | null;

/**
 * The one navbar, over a file and over a host's home (with no file, history or Back to home). Left: the logo, which opens the app's menu
 * (`AppMenu`: Back to home, the links), Back and Forward where the host keeps the view's history (`history`), the open file's
 * name, with no glyph (the door to the name menu: Models and Files, where the host has them) and its ⋯ (Copy path, Open in, then
 * the host's own items: the viewer's Export). Over a file with a panel, the panel's toggle comes
 * first, before the logo. Right: `trailing` (the file's actions), Donate and Discord (where `menu.links` has them and
 * `menu.community` does not hide them), Settings (the cog, where there is a `menu`), the view's slot (Display, Preview),
 * then `actions`, then `update`, outermost.
 * Back and Forward are a desktop row's alone: a phone's has no room for them.
 */
export const ViewerNavbar: ComponentType<{
  /** The host's home, where it has one: the app menu's Back to home. */
  onHome?: () => void;
  /** The host's links (the logo's menu, Donate and Discord) and the person's settings (the Settings cog's dialog). */
  menu?: AppMenuContent | null;
  /** The view's own history, where the host keeps one: Back and Forward, each disabled where there is nowhere to go. */
  history?: import("../types.js").ViewerHistory | null;
  /** The open file, by its absolute path. */
  file?: string | null;
  /** The document's name where its path does not give it (a model's). */
  name?: string;
  /** What the open document is: a model (built from code) or a file. Its glyph before the name, and the name menu's first tab. */
  kind?: "model" | "file";
  /** The name menu's Files: the explorer, rooted at `folder` where given (a model's: where it was last, else home). */
  explorer?: { source: Pick<FileSource, "list" | "search">; folder?: string | null; onOpen: (path: string) => void; onFolderChange?: (folder: string) => void } | null;
  /** The name menu's Recent: the host's library, in the explorer's style, a row opening its document. */
  recent?: { list(): Promise<readonly import("../types.js").RecentDocument[]>; onOpen: (path: string) => void } | null;
  /**
   * The ⋯ after the name: Copy path, then Open in (Browser, and the file manager by its name), each
   * where `capabilities` has it, then `items` (the host's own: the viewer's Export submenu). None
   * where it would be empty.
   */
  fileMenu?: { platform: Platform; capabilities: ReadonlySet<EntryAction>; sourceMissing?: boolean;
    /** The host's apps for the document's files, asked each time the menu opens. */
    apps?: (options: { signal: AbortSignal }) => Promise<import("../types.js").OpenInFiles | null>;
    onAction: (action: EntryAction | "app", app?: { target: string; app: string }) => void; items?: ReactNode } | null;
  trailing?: ReactNode;
  /** The host's own actions (the CAD app's Full size, inline). */
  actions?: ReactNode;
  /** The host's update button (`@cad/ui/update`), last and outermost. */
  update?: ReactNode;
  /**
   * The view's panel toggle (`../panelToggles.js`, said by its frame): the row's first control, before the logo, the
   * same neutral button open or shut (`aria-expanded` says which).
   */
  panels?: import("../panelToggles.js").PanelToggles | null;
  /** Over the home: the two places its controls go ("Recent" and its count; the search and Open), on the grid's column (`../navbarSlots.js`). */
  homeSlots?: { left(element: HTMLElement | null): void; right(element: HTMLElement | null): void } | null;
  viewSlot?: ((element: HTMLElement | null) => void) | null;
  className?: string;
}>;

/**
 * What the navbar hands Settings, Donate and Discord, and the logo's menu: the host's links, the person's settings — the tab's theme, the language, the
 * host's switches (Telemetry), the person's Background, Navigation and Show grid (`display`), whether the navbar shows
 * Donate and Discord (`community`) — and the platform Send feedback names.
 */
export interface AppMenuContent {
  links?: import("../../host/types.js").ViewerLinks;
  appSettings?: readonly import("../types.js").AppSetting[];
  colorScheme?: import("../types.js").ColorSchemeSetting;
  language?: import("../types.js").LanguageSetting;
  display?: {
    background: { value: "system" | "light" | "dark"; onChange(value: "system" | "light" | "dark"): void } | null;
    navigation: { value: "axes" | "cube"; onChange(value: "axes" | "cube"): void } | null;
    grid: { value: boolean; onChange(value: boolean): void } | null;
  } | null;
  community?: import("../../host/types.js").ViewerHost["community"];
  platform?: string;
}

/**
 * The app's menu, from the navbar's logo: Back to home (`onHome`), then Send feedback, GitHub and Discord. `trigger` is
 * the button that opens it. The person's settings are Settings', the navbar's cog.
 */
export const AppMenu: ComponentType<{
  trigger: import("react").ReactElement;
  onHome?: () => void;
  links?: import("../../host/types.js").ViewerLinks;
  platform?: string;
}>;

/**
 * A file's icon. The nine formats the viewer renders get its own
 * per-format glyphs; everything else is one lucide table.
 */
export const FileIcon: ComponentType<{ path: string; className?: string; strokeWidth?: number }>;
export const FolderIcon: ComponentType<{ open: boolean; className?: string }>;
export const GitHubMark: ComponentType<{ className?: string }>;
export const DiscordMark: ComponentType<{ className?: string }>;
