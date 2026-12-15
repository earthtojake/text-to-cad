/** Package-owned contracts for the shared navigation primitives. */
import type { ComponentType, ReactNode } from "react";
import type { ViewerHost } from "../../host/types.js";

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
export type OpenInGroup = "places" | "source" | "default";
/** One place Open in opens the document in; an app's (`action: "app"`) names the file (`target`) and the app (`app`, or `"default"`). */
export type OpenInEntry = { action: EntryAction | "app"; label: string; enabled: boolean; reason?: string; group: OpenInGroup; target?: string; app?: string };
/**
 * The navbar's Open in: Browser and the file manager by its name (Finder, File Explorer, File manager), each where the
 * host can do it; then, from the host's answer (`files`), the source's apps, each present export's apps as "App (file)",
 * and Default app. An app that
 * refuses its file (`refuses`: a KiCad older than the file's format) is disabled, saying so.
 */
export function openInMenu(platform: Platform, capabilities: ReadonlySet<EntryAction>, t?: (key: string, params?: Record<string, unknown>) => string,
  state?: { files?: import("../types.js").OpenInFiles | null }): OpenInEntry[];
export function fileManagerName(platform: Platform, t?: (key: string) => string): string;
/**
 * Open in's entries for a file that is no document: the apps the host lists for it (`files`' one target), Default app
 * unless the host says it is not offered, then the file manager by its name where `capabilities` asks for it.
 */
export function fileOpenMenu(platform: Platform, capabilities: ReadonlySet<EntryAction>, t?: (key: string, params?: Record<string, unknown>) => string,
  state?: { files?: import("../types.js").OpenInFiles | null }): OpenInEntry[];
/** What a press on a file that is no document opens it with: the OS's handler where offered, else the host's first app; null for neither. */
export function fileOpener(files: import("../types.js").OpenInFiles | null | undefined): { target: string; app: string } | null;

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
 * the host has a home, `onHome`: a link where it has an address, `homeHref`; else the door to Settings); the panel's
 * toggle, over a file with a panel and over the home, whose sidebar is the same panel; Back and Forward where the host keeps the view's history (`history`), the project the document is in
 * (`project`: its name, muted, then a slash, which goes to the home at it: a link where it has an address; a folder tile
 * in a narrow row and on a phone), the open file's name, with no glyph, and its ⋯ (Copy path, Copy link, Open in new tab,
 * Open in, the host's own items: the viewer's Export, then Search documents, Previous and Next in project and, for a
 * document in no project, Import its folder as a project). Right: `trailing` (the file's actions), Donate and Discord
 * (where `menu.links` has them and `menu.community` does not hide them; a desktop's row alone), the account (where
 * `menu.account` has one), Settings (the cog, where there is a `menu`), the view's slot (Preview), then `actions`, then
 * `update`, outermost. Back and Forward are a desktop row's alone: a phone's has no room for them.
 */
export const ViewerNavbar: ComponentType<{
  /** The host's home, where it has one: the logo goes to it (Recents), with a hint saying so (none on a phone), and opens no menu. */
  onHome?: () => void;
  /** The home's own address, where the host gives it one: the logo is then a real link (a modified click is the browser's). */
  homeHref?: string | null;
  /**
   * The host's links (Settings' About, Donate and Discord), the person's settings (the Settings dialog's, which the cog
   * opens, and the logo where the host has no home) and the account signed in, where there is one (its tile).
   */
  menu?: SettingsContent | null;
  /** The host's own mark for the logo (`ViewerHost.mark`: a picture's address, drawn at 16px), in the C's place. */
  mark?: string | null;
  /** The view's own history, where the host keeps one: Back and Forward, each disabled where there is nowhere to go. */
  history?: import("../types.js").ViewerHistory | null;
  /** The open file, by its absolute path. */
  file?: string | null;
  /** The document's name where its path does not give it (a model's). */
  name?: string;
  /**
   * The project the document is in: its name before the document's, which goes to the home at it (`onOpen`), a real
   * link where it has an address (`href`): a plain click is `onOpen`, a modified one the browser's.
   */
  project?: { name: string; href?: string | null; onOpen: () => void } | null;
  /**
   * The ⋯ after the name: Copy path, then Open in (Browser, and the file manager by its name), each
   * where `capabilities` has it, then `items` (the host's own: the viewer's Export submenu), then Import its folder as
   * a project where `onImportFolder` is given. None where it would be empty.
   */
  fileMenu?: { platform: Platform; capabilities: ReadonlySet<EntryAction>;
    /** The host's apps for the document's files, asked each time the menu opens. */
    apps?: (options: { signal: AbortSignal }) => Promise<import("../types.js").OpenInFiles | null>;
    onAction: (action: EntryAction | "app", app?: { target: string; app: string }) => void; items?: ReactNode;
    /** Import its folder as a project: a document in no project. */
    onImportFolder?: (() => void) | null;
    /** Open in new tab (or Open in browser): the document on screen beside this view, `label` the item's words. */
    beside?: { label: string; onSelect(): void } | null;
    /** Previous and Next in project, each null at its end: a document in a project of more than one. */
    neighbours?: { previous: (() => void) | null; next: (() => void) | null } | null;
    /** Search documents, the first of the last group, its key (`shortcut`) at the right: where the host has the search. */
    search?: { onSelect(): void; shortcut?: string } | null } | null;
  trailing?: ReactNode;
  /** The host's own actions (the CAD app's Full size, inline). */
  actions?: ReactNode;
  /** The host's update button (`@cad/ui/update`), last and outermost. */
  update?: ReactNode;
  /**
   * The panel's toggle (`../panelToggles.js`, said by its frame: a file's view's, or the home's sidebar's): the row's
   * control right after the logo, the same neutral button open or shut (`aria-expanded` says which).
   */
  panels?: import("../panelToggles.js").PanelToggles | null;
  /** Over the home: where its controls go (the search and Import), at the row's right end (`../navbarSlots.js`). */
  homeSlots?: { right(element: HTMLElement | null): void } | null;
  viewSlot?: ((element: HTMLElement | null) => void) | null;
  /** Over a file on a phone: its view's controls (Preview), as the ⋯'s first rows (`../navbarSlots.js`). */
  viewRows?: readonly import("../navbarSlots.js").NavbarViewRow[];
  className?: string;
}>;

/**
 * What the navbar hands Settings, Donate, Discord and the account: the host's links (Settings' About: the version,
 * Send feedback, GitHub; the navbar's Donate and Discord), the person's settings — the tab's theme, the language, the
 * host's switches (Privacy's Telemetry and Sharing, Updates' Automatic updates), the person's Background, Navigation and
 * Show grid (`display`), whether the navbar shows Donate and Discord (`community`) — the account signed in, where the
 * host has one, and the platform Send feedback names.
 */
export interface SettingsContent {
  links?: import("../../host/types.js").ViewerLinks;
  appSettings?: readonly import("../types.js").AppSetting[];
  colorScheme?: import("../types.js").ColorSchemeSetting;
  language?: import("../types.js").LanguageSetting;
  /** The person's Background, Navigation and Show grid, as the host keeps them (`ViewerHost`'s): Appearance's rows. */
  display?: { background?: ViewerHost["background"]; navigation?: ViewerHost["navigationGizmo"]; grid?: ViewerHost["showGrid"] } | null;
  /** Whether the navbar shows Donate and Discord (`ViewerHost`'s): Community's rows. */
  community?: ViewerHost["community"];
  /** The account signed in, where the host has one: its tile in the navbar, beside the cog. */
  account?: ViewerHost["account"];
  platform?: string;
}

/**
 * Settings: the person's own settings, the same in every file and view, in one large dialog (`settingsSections.js`:
 * Appearance, Language, Privacy, Community, Updates, About), each change kept as it is made. The navbar's cog opens it
 * (and its logo, where the host has no home), handing it `open` and `onOpenChange`, and has the focus back as it closes
 * (`returnFocus`).
 */
export const SettingsDialog: ComponentType<SettingsContent & {
  open: boolean;
  onOpenChange(open: boolean): void;
  returnFocus?: import("react").RefObject<HTMLElement | null> | null;
}>;

/**
 * A file's icon. The nine formats the viewer renders get its own
 * per-format glyphs; everything else is one lucide table.
 */
export const FileIcon: ComponentType<{ path: string; className?: string; strokeWidth?: number }>;
export const GitHubMark: ComponentType<{ className?: string }>;
export const DiscordMark: ComponentType<{ className?: string }>;
