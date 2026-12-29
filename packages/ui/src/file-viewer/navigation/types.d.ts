/** Package-owned contracts for the shared navigation primitives. */
import type { ComponentType, ReactNode } from "react";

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
 * The one navbar, over a file and over a host's home (with no file). Left: the logo, first on every page (Home where
 * the host has a home, `onHome`: a link where it has an address, `homeHref`, and over the home it goes to Recents;
 * else the door to Settings), the panel's toggle over a file with a panel, Back and Forward where the host keeps the
 * view's history (`history`), the open file's name, plain text with no glyph, and its ⋯ (Copy path, Open in, then the
 * host's own items: the viewer's Export). Right: `trailing` (the file's actions), Donate and Discord (where
 * `menu.links` has them and `menu.community` does not hide them), Settings (the cog, where there is a `menu`), the
 * view's slot (Display, Preview), then `actions`, then `update`, outermost.
 * Back and Forward are a desktop row's alone: a phone's has no room for them.
 */
export const ViewerNavbar: ComponentType<{
  /** The host's home, where it has one: the logo goes to it, and over the home to Recents. */
  onHome?: () => void;
  /** The home's own address, where the host gives it one: the logo is then a real link (a new tab is the browser's). */
  homeHref?: string | null;
  /** The host's links (Settings' About, Donate and Discord) and the person's settings (the Settings dialog's). */
  menu?: SettingsContent | null;
  /** The view's own history, where the host keeps one: Back and Forward, each disabled where there is nowhere to go. */
  history?: import("../types.js").ViewerHistory | null;
  /** The open file, by its absolute path. */
  file?: string | null;
  /** The document's name where its path does not give it (a model's). */
  name?: string;
  /** A title centred over the header, above the lead and trail controls (menus still above it); only where provided, e.g. a selected part's name in project mode. */
  centerTitle?: string;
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
   * The view's panel toggle (`../panelToggles.js`, said by its frame): right after the logo, the same neutral button
   * open or shut (`aria-expanded` says which).
   */
  panels?: import("../panelToggles.js").PanelToggles | null;
  /** Over the home: the two places its controls go ("Recent" and its count; the search and Open), on the grid's column (`../navbarSlots.js`). */
  homeSlots?: { left(element: HTMLElement | null): void; right(element: HTMLElement | null): void } | null;
  viewSlot?: ((element: HTMLElement | null) => void) | null;
  /** Over a file on a phone: its view's controls (Preview), as the ⋯'s first rows (`../navbarSlots.js`). */
  viewRows?: readonly import("../navbarSlots.js").NavbarViewRow[];
  className?: string;
}>;

/**
 * What the navbar hands Settings, Donate and Discord: the host's links (Settings' About: the version, Send feedback,
 * GitHub, X), the person's settings — the tab's theme, the language, the host's switches (Telemetry), the person's
 * Background, Navigation and Show grid (`display`), whether the navbar shows Donate and Discord (`community`) — and
 * the platform Send feedback names.
 */
export interface SettingsContent {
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
 * A file's icon. The nine formats the viewer renders get its own
 * per-format glyphs; everything else is one lucide table.
 */
export const FileIcon: ComponentType<{ path: string; className?: string; strokeWidth?: number }>;
export const GitHubMark: ComponentType<{ className?: string }>;
export const DiscordMark: ComponentType<{ className?: string }>;
