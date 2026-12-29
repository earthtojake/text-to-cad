import { ArrowLeft, ArrowRight, Ellipsis, MessageCircle, Settings } from "lucide-react";
import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";

import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuSub, DropdownMenuSubContent, DropdownMenuSubTrigger, DropdownMenuTrigger } from "@cad/ui/primitives/dropdown-menu";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { ToolbarButton } from "@cad/ui/primitives/toolbar-button";
import { useI18n } from "@cad/ui/i18n";
import { isDocumentId } from "@cad/core/lib/cadRefs.js";
import { cn } from "@cad/ui/utils";

import logo from "../../assets/logo-c.svg";
import { NAVBAR_CONTROLS_CLASS, NAVBAR_ROW_CLASS } from "../../lib/navbarRow.js";
import { useViewerMobile } from "../responsive.js";

import { CommunityButtons, DonateMark } from "./CommunityButtons.jsx";
import { FeedbackButton, useFeedbackOpener } from "./FeedbackButton.jsx";
import { SettingsButton, useSettingsShortcut } from "./SettingsButton.jsx";
import { DiscordMark } from "./brandMarks.jsx";
import { useFollow } from "./NavbarLinks.jsx";
import { FeedbackDialog } from "../../feedback/FeedbackDialog.js";
import { SettingsDialog } from "./SettingsDialog.jsx";
import { OpenInMark } from "./appMarks.jsx";
import { openInMenu } from "./entry-menu.js";
import { useControlUsage } from "../../usage/controls.js";

// The file menu's items as telemetry names them (`usage/controls.js`): an app chosen in Open in is
// `file_open_app`, never which app; Open in's Browser is counted by none.
const FILE_ACTION_CONTROLS = Object.freeze({ "copy-path": "file_copy_path", "copy-link": "file_copy_link", reveal: "file_reveal", app: "file_open_app" });

/**
 * The row above a file and above the host's home, in every host: the same row whatever is open, so a
 * person finds each control in the same place. Over the home it has only the logo (which goes to Recents there), Back
 * and Forward, Donate, Discord and Settings, and the host's actions. Preview hides it, drawing its own bar in its
 * place, and a compact view (an offscreen picture) has none.
 *
 * Left, in this order: the text-to-cad logo (the C mark, over the home and over a document alike), always first, so
 * the way home stands in one place on every page (`Logo`: Home where the host has a home, else the door to Settings);
 * the panel's toggle, over a file with a panel (below); Back and Forward,
 * where the host keeps the view's own history (`history`), on a desktop's row alone (a phone's has
 * no room for them); the open document's name, plain text; and the ⋯ menu of what can be done with the document: Copy path,
 * Open in (Browser, the file manager) and the host's own items (the viewer's Export) — a model's
 * Copy path and file manager acting on its script. The menu and its submenus are shadcn's own width.
 *
 * The view's panel toggle (`panels.left`, which the view's frame says: `../panelToggles.js`), right after the logo,
 * over a file that has a panel (never over the home); the strip's 28px tile, the same neutral button open or shut, its
 * tooltip naming its key. It comes second because it is there only where the page has a panel: first, it would move
 * the logo between the home and a file.
 *
 * Right, left to right: the file's own actions, where it has one (the viewer's one: a dismissed alert's icon, which
 * brings its card back); the project's Donate and Discord (`CommunityButtons`, each where the host links to it and the
 * person has not hidden it in Settings: Donate a button in the brand's fill, the update button's; Discord an icon, in
 * Discord's colour); Feedback (`FeedbackButton`, where the host sends reports: the feedback dialog); Settings
 * (`SettingsButton`: the cog, the one way into the person's settings);
 * the view's own controls, Preview where the view has it, which the view on screen
 * portals into the row's view slot (`../navbarSlots.js`); the host's own actions (`actions`: the CAD app's Full size,
 * inline); last, outermost, the host's update button while its install is behind or an update is underway or failed
 * (`update`, the blue `UpdateButton` from `@cad/ui/update`). Over the home the same, without the view's controls.
 *
 * Nothing here is drawn for its own sake: a control appears only where it does something.
 */

/**
 * The left of the row: the logo, Back, Forward and the ⋯, one kind of control — transparent until
 * the pointer is on it or its menu is open, then the same accent — and none but the logo with a tooltip: each
 * other says what it is. They sit 4px apart, on a desktop and a phone alike: the logo,
 * Back, Forward and the ⋯ in the control's tiles (the tool strip's: 28px, a phone's 36px), the name's text a control's
 * padding less 4px in from its edges (4px, a phone's 6px). Their fill is `hover:` (only where the pointer hovers) or an open
 * menu's, their ring `focus-visible:`, so a tap leaves neither.
 */
const NAV_ITEM_CLASS = "flex h-control shrink-0 cursor-pointer items-center rounded-md outline-none transition-colors hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/45 data-[state=open]:bg-accent data-[state=open]:text-accent-foreground";

// The mark centred in its tile, as padding (half the control less the 16px mark): a desktop's 6px, the 16px line.
const LOGO_CLASS = cn(NAV_ITEM_CLASS, "cad-navbar-logo w-control justify-start px-[calc((var(--cad-control)-16px)/2)]");

/**
 * The text-to-cad logo: the "C" mark, 16px, the same over the home and over a document (one mark, no wordmark and
 * nothing that moves between the two), the row's first control on every page. It opens no menu.
 *
 * Where the host has a home (`onHome`) it is Home, from every page, its hint "Home": a real link where the host gives
 * the home an address (`href`: a plain click goes home in this view, and ⌘ or Ctrl and a click, a middle click or the
 * link's own menu are the browser's: the home in a new tab), a button otherwise (the CAD app's). Over the home it goes
 * to Recents, the home's own listing as it first opens. Where the host has no home (a view that shows one file alone)
 * it opens Settings (`menu`: `SettingsDialog`, as the cog does), its hint "Settings"; with neither, there is no logo.
 * Its hint is below it, as the row's others are, and none on a phone.
 */
function Logo({ onHome = null, href = null, menu = null }) {
  const { t } = useI18n();
  const mobile = useViewerMobile();
  const usage = useControlUsage();
  const [settings, setSettings] = useState(false);
  const button = useRef(null);
  const mark = <img src={logo} alt="" className="cad-navbar-mark" draggable={false} />;
  if (!onHome) {
    const label = t("menu.settings");
    return <>
      <TooltipHint content={mobile ? null : label}><button ref={button} type="button" aria-label={label} aria-haspopup="dialog" aria-expanded={settings}
        onClick={() => { usage.used("settings"); setSettings(true); }} className={cn(LOGO_CLASS, "aria-expanded:bg-accent")} data-navbar-logo="settings" data-logo="mark">{mark}</button></TooltipHint>
      <SettingsDialog {...menu} open={settings} onOpenChange={setSettings} returnFocus={button} />
    </>;
  }
  const label = t("navbar.home");
  const Element = href ? "a" : "button";
  const own = href ? { href } : { type: "button" };
  return <TooltipHint content={mobile ? null : label}><Element {...own} aria-label={label} className={LOGO_CLASS} data-navbar-logo="home" data-logo="mark"
    onClick={event => {
      // A modified or a middle click on the link is the browser's: the home in a new tab or window.
      if (href && (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0)) return;
      event.preventDefault();
      onHome();
    }}>{mark}</Element></TooltipHint>;
}

// Back and Forward: the row's icon buttons, muted as the ⋯ is, and dimmed where there is nowhere to go.
const HISTORY_CLASS = cn(NAV_ITEM_CLASS, "w-control justify-center text-muted-foreground disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:text-muted-foreground");

/**
 * Back and Forward through the view's own history, as a browser's are: each disabled where it has
 * nowhere to go. The history is the host's (`viewHistory`), never the page's.
 */
function HistoryButtons({ viewHistory }) {
  const { t } = useI18n();
  const usage = useControlUsage();
  return <span className={NAVBAR_CONTROLS_CLASS} data-navbar-history="">
    <button type="button" aria-label={t("navbar.back")} disabled={!viewHistory.canGoBack} onClick={() => { usage.used("navbar_back"); viewHistory.back(); }} className={HISTORY_CLASS}>
      <ArrowLeft className="size-3.5" aria-hidden="true" />
    </button>
    <button type="button" aria-label={t("navbar.forward")} disabled={!viewHistory.canGoForward} onClick={() => { usage.used("navbar_forward"); viewHistory.forward(); }} className={HISTORY_CLASS}>
      <ArrowRight className="size-3.5" aria-hidden="true" />
    </button>
  </span>;
}

// A disabled menu row, as shadcn's disabled item is: dimmed and deaf to the pointer (stock
// `DropdownMenuSubTrigger` has no disabled style of its own).
const DISABLED_ROW_CLASS = "data-[disabled]:pointer-events-none data-[disabled]:opacity-50";

/**
 * A disabled row with its reason as a hint. A disabled Radix item takes no pointer, so the hint is
 * on a wrapper that does, as shadcn hints a disabled button.
 */
function WhyDisabled({ reason, children }) {
  return <TooltipHint content={reason} side="right"><span className="block" data-disabled-reason="">{children}</span></TooltipHint>;
}

/**
 * The host's apps for the document's files (`fileMenu.apps`), asked each time the menu opens and never
 * before: null until they come, and null for good where the host has none, or fails or never answers
 * (the menu is then as without them). An answer to an opening since closed is dropped.
 */
function useOpenInApps(open, apps) {
  const [files, setFiles] = useState(null);
  useEffect(() => {
    if (!open || !apps) return undefined;
    const controller = new AbortController();
    setFiles(null);
    Promise.resolve().then(() => apps({ signal: controller.signal })).then(answer => {
      if (!controller.signal.aborted) setFiles(answer && Array.isArray(answer.targets) ? answer : null);
    }, () => {});
    return () => controller.abort();
  }, [open, apps]);
  return open ? files : null;
}

/**
 * The ⋯ after the file's name: what can be done with the document. Copy path (where its source is,
 * or was); Copy link (its page, with a fresh link: every document, its source there or not); Open in, a submenu of the places it opens in (`openInMenu`: the document's page in the
 * browser, the CAD app's, and the desktop's file manager by its name; then, once the host answers,
 * the source's apps, each export's apps and Default app, a separator between groups); then the
 * host's own items (`items`: the viewer's Export submenu). Each only where the host can do it,
 * and no ⋯ where it can do none. While the source was moved or deleted, what opens it is drawn
 * disabled with the reason: Open in itself where nothing in it can open, else each such entry.
 */
function FileMenu({ platform = "linux", capabilities = NO_CAPABILITIES, sourceMissing = false, apps = null, onAction = () => {}, items: hostItems = null, more = null, triggerRef = null }) {
  const { t } = useI18n();
  const usage = useControlUsage();
  const [open, setOpen] = useState(false);
  const files = useOpenInApps(open, apps);
  const copy = capabilities.has("copy-path");
  // A link to the page needs no source: always there where the host can make one.
  const copyLink = capabilities.has("copy-link");
  const openIn = openInMenu(platform, capabilities, t, { sourceMissing, files });
  const own = copy || copyLink || openIn.length > 0 || Boolean(hostItems);
  if (!own && !more) return null;
  const perform = (action, app) => { if (FILE_ACTION_CONTROLS[action]) usage.used(FILE_ACTION_CONTROLS[action]); onAction(action, app); };
  const openable = openIn.some(item => item.enabled);
  const label = t("file.openIn");
  const trigger = <DropdownMenuSubTrigger data-open-in-menu="" disabled={!openable} className={DISABLED_ROW_CLASS}>{label}</DropdownMenuSubTrigger>;
  return <DropdownMenu modal={false} open={open} onOpenChange={setOpen}>
    <DropdownMenuTrigger asChild><button ref={triggerRef} aria-label={more ? t("navbar.more") : t("navbar.fileActions")} data-testid="file-actions" type="button"
      className={cn(NAV_ITEM_CLASS, "w-control justify-center text-muted-foreground")} data-navbar-more={more ? "" : undefined} data-settings-key={more?.settings ? "" : undefined}>
      <Ellipsis className={more ? "size-4" : "size-3.5"} aria-hidden="true" />
    </button></DropdownMenuTrigger>
    <DropdownMenuContent align={more ? "end" : "start"} sideOffset={6} collisionPadding={8}>
      {more?.view?.length ? <>
        {more.view.map(row => <DropdownMenuItem key={row.id} disabled={row.disabled} onSelect={row.onSelect} data-more-row={row.id}>{row.icon}{row.label}</DropdownMenuItem>)}
        {own || more.feedback || more.settings || more.links?.discord || more.links?.donate ? <DropdownMenuSeparator /> : null}
      </> : null}
      {copy ? <DropdownMenuItem onSelect={() => perform("copy-path")}>{t("file.copyPath")}</DropdownMenuItem> : null}
      {copyLink ? <DropdownMenuItem onSelect={() => perform("copy-link")}>{t("file.copyLink")}</DropdownMenuItem> : null}
      {openIn.length ? <DropdownMenuSub>
        {openable ? trigger : <WhyDisabled reason={openIn.find(item => item.reason)?.reason}>{trigger}</WhyDisabled>}
        <DropdownMenuSubContent aria-label={label}>
          {openIn.map((item, index) => {
            const key = `${item.action}:${item.target ?? ""}:${item.app ?? ""}`;
            const choose = () => perform(item.action, item.action === "app" ? { target: item.target, app: item.app } : undefined);
            const row = <DropdownMenuItem data-open-in={item.action} data-open-in-app={item.app} disabled={!item.enabled} onSelect={choose}><OpenInMark action={item.action} app={item.app} className="size-3.5" />{item.label}</DropdownMenuItem>;
            return <Fragment key={key}>
              {index && openIn[index - 1].group !== item.group ? <DropdownMenuSeparator /> : null}
              {item.enabled ? row : <WhyDisabled reason={item.reason}>{row}</WhyDisabled>}
            </Fragment>;
          })}
        </DropdownMenuSubContent>
      </DropdownMenuSub> : null}
      {hostItems}
      {more ? <>
        {own ? <DropdownMenuSeparator /> : null}
        <AppRows {...more} />
      </> : null}
    </DropdownMenuContent>
  </DropdownMenu>;
}

const NO_CAPABILITIES = Object.freeze(new Set());
const NO_ROWS = Object.freeze([]);

/**
 * What a desktop's row shows at its right and a phone's has no room for, as a phone's ⋯ menu's last rows, each with
 * its icon: Feedback (where the host sends reports), Settings, Discord and Donate (where the host links to them, even
 * where the person put their buttons away: that only clears the row). Feedback and Settings open their dialogs, which
 * the row keeps (`PhoneMenu`); Discord and Donate follow their links the host's way.
 */
function AppRows({ feedback, settings, links }) {
  const { t } = useI18n();
  const usage = useControlUsage();
  const follow = useFollow(links ?? undefined);
  // A link's row is the link itself, opened in a new tab, or handed to the host where it opens links (`useFollow`).
  const link = (name, url, children) => <DropdownMenuItem asChild data-more-row={name}>
    <a href={url} target="_blank" rel="noreferrer" onClick={event => { usage.used(name); follow?.(event); }}>{children}</a>
  </DropdownMenuItem>;
  return <>
    {feedback ? <DropdownMenuItem onSelect={feedback} data-more-row="feedback"><MessageCircle aria-hidden="true" />{t("navbar.feedback")}</DropdownMenuItem> : null}
    {settings ? <DropdownMenuItem onSelect={settings} data-more-row="settings"><Settings aria-hidden="true" />{t("menu.settings")}</DropdownMenuItem> : null}
    {links?.discord ? link("discord", links.discord, <><DiscordMark />Discord</>) : null}
    {links?.donate ? link("donate", links.donate, <><DonateMark />{t("community.donate")}</>) : null}
  </>;
}

/**
 * A phone's ⋯, at the row's right end (only the update button, while it shows, is past it): first the view's controls
 * the row has no room for (`view`: Preview, where the view has it), then the file's ⋯ moved there (`FileMenu`, the
 * file's actions as on a desktop), then
 * a rule and what the desktop's row has at its right (`AppRows`); over the home, those alone. One ⋯ on the row, never
 * two. Settings and Feedback open from it as from their buttons, their dialogs kept here, the focus going back to the ⋯
 * as they close, and Settings' key opens Settings here too.
 */
function PhoneMenu({ fileMenu, menu, view }) {
  const trigger = useRef(null);
  const usage = useControlUsage();
  const feedback = useFeedbackOpener();
  const [settings, setSettings] = useState(false);
  const mac = menu?.platform === "darwin";
  const openSettings = () => { usage.used("settings"); setSettings(true); };
  useSettingsShortcut({ anchor: trigger, mac, onOpen: menu ? openSettings : () => {} });
  const links = menu?.links ?? null;
  const rows = { view, feedback: feedback.sends ? () => feedback.start(trigger.current) : null, settings: menu ? openSettings : null, links };
  const more = view.length || rows.feedback || rows.settings || links?.discord || links?.donate ? rows : null;
  return <>
    <FileMenu {...fileMenu} more={more} triggerRef={trigger} />
    {menu ? <SettingsDialog {...menu} open={settings} onOpenChange={setSettings} returnFocus={trigger} /> : null}
    <FeedbackDialog open={feedback.open} onOpenChange={feedback.setOpen} request={feedback.request} />
  </>;
}

/**
 * The open document's name, plain text with no glyph and no menu of its own: until the host knows it, a file's path's
 * last segment; a document named by its id is never named by the id, its name's place empty until its name is known.
 */
function FileName({ path, name: given }) {
  const name = given || (isDocumentId(path) ? "" : path.split("/").pop() || path);
  return <span className="flex h-control min-w-0 items-center px-[calc(var(--cad-pad)-4px)]" data-file-name=""><span className="truncate">{name}</span></span>;
}

/** Home's column, the grid's (`styles/globals.css`'s `.cad-library-content`): 1128px at most, 24px gutters. */
const HOME_COLUMN_PX = 1128, HOME_GUTTER_PX = 24, HOME_CLEAR_PX = 4, HOME_MARK_PX = 16, HOME_ROW_PAD_PX = 8;
// The home's row is a size container (`cad-navbar`), so its search folds to its icon on the row's width, not the window's.
const HOME_ROW_STYLE = Object.freeze({ containerType: "inline-size", containerName: "cad-navbar" });

/**
 * Where Home's controls stand on the row: on the grid's column, so the logo's mark (and Back and Forward after it), then
 * "Recent" and its count, start over the grid's first tile, as the logo precedes the file's name on a file's page, and
 * the search and Open end over its last tile. The trailing controls -- Donate and Discord, Settings, the host's actions
 * and, outermost, the update button -- keep the row's right end, as on a file's page, so the update button is always the navbar's top-right
 * corner. The row's background stays full width: the left inset is the row's padding (the logo stays the row's first
 * child, the one button over the home and every file), the right one the home's own controls' margin, short of the
 * trailing controls. In a pane narrower than the column they meet the row's own padding, as on a file's page.
 * Measured whenever the row or the trailing controls change size (a community button hidden, the update shown).
 */
function useHomeColumn(header, trail, on) {
  const [insets, setInsets] = useState(null);
  useLayoutEffect(() => {
    const row = header.current;
    if (!on || !row) return undefined;
    const measure = () => {
      const width = row.getBoundingClientRect().width;
      const margin = (width - HOME_COLUMN_PX) / 2;
      const actions = trail.current?.getBoundingClientRect().width || 0;
      // What the row adds to its own 8px a side. The mark stands HOME_MARK_PX in from the row's edge (its 8px, its
      // button's 6px, the artwork's 2px). Right: the margin that ends Open on the column's edge, past the row's 8px, the
      // trailing controls and the row's gap before them, which keep the row's right end.
      const next = { left: Math.round(Math.max(0, margin + HOME_GUTTER_PX - HOME_MARK_PX)),
        right: Math.round(Math.max(0, Math.max(0, margin) + HOME_GUTTER_PX - HOME_ROW_PAD_PX - (actions ? actions + HOME_CLEAR_PX : 0))) };
      setInsets(now => (now?.left === next.left && now?.right === next.right ? now : next));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(measure);
    for (const element of [row, trail.current]) if (element) observer.observe(element);
    return () => observer.disconnect();
  }, [header, trail, on]);
  return insets;
}

/**
 * The sidebar's glyph, as Claude Code's: a rounded rectangle (14 × 12 in the 16px box, its corners 3px) and a short
 * line inside it near its left edge, half the rectangle's height, centred; lucide's stroke, so it weighs what the
 * row's other icons weigh. The same open or shut: the panel itself says which.
 */
export function SidebarIcon(props) {
  return <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.33} strokeLinecap="round"
    strokeLinejoin="round" aria-hidden="true" data-sidebar-icon="" {...props}>
    <rect x="1" y="2" width="14" height="12" rx="3" />
    <path d="M5 5v6" />
  </svg>;
}

/**
 * The panel's toggle, right after the logo: the strip's 28px tile, the same neutral button whether its panel is
 * open or shut (no pressed fill: the panel over the model says which), its state said to assistive technology
 * (`aria-expanded`, the panel pinned open or not; a peek is not said), its tooltip its name ("Hide panel", "Show panel")
 * and its key, at its right, on the navbar's row, so it never stands over the panel peeking under it. A mouse resting
 * on it peeks the collapsed panel (`toggle.hover`, the frame's `usePanelPeek.js`); once the peek is up its tooltip goes,
 * and stays away while it is (`toggle.peeking`): the panel is showing, which is what the tip offered.
 */
function PanelToggleButton({ toggle }) {
  return <ToolbarButton label={toggle.label} shortcut={toggle.shortcut || ""} tooltipSide="right" expandedTooltip tooltipHidden={toggle.peeking === true}
    aria-expanded={toggle.open} aria-disabled={toggle.disabled || undefined} onClick={toggle.disabled ? undefined : toggle.toggle} {...(toggle.hover ?? null)}
    className="size-control shrink-0 rounded-md text-muted-foreground [&>svg]:size-4!" data-navbar-panel="left">
    <SidebarIcon />
  </ToolbarButton>;
}

/**
 * @param {object} props
 * @param {(() => void) | undefined} [props.onHome] The host's home, where it has one: the logo goes to it (over the
 *   home, to Recents).
 * @param {string | null} [props.homeHref] The home's own address, where the host gives it one: the logo is then a real link.
 * @param {{ links?: import("../../host/types.js").ViewerLinks, appSettings?: readonly import("../types.js").AppSetting[], colorScheme?: import("../types.js").ColorSchemeSetting,
 *   language?: import("../types.js").LanguageSetting, display?: object | null, community?: import("../../host/types.js").ViewerHost["community"], platform?: string } | null} [props.menu]
 *   Settings': the host's links and the person's settings, which the cog opens (and the logo, where the host has no
 *   home). Its links and `community` are the Donate and Discord buttons' too.
 * @param {import("../types.js").ViewerHistory | null} [props.history] The view's own history, where the host keeps one: Back and Forward after the logo.
 * @param {string | null} [props.file] The open file, by its absolute path (a document with no file of its own: its id).
 * @param {string} [props.name] The document's name where its path does not give it (a model's).
 * @param {string} [props.centerTitle] A title centred over the header, above the lead and trail controls (menus
 *   still above it); drawn only where provided, for example a selected part's name in project mode, whose
 *   project name stays at the left as `name`.
 * @param {{ platform: import("./entry-menu.js").Platform, capabilities: ReadonlySet<import("./entry-menu.js").EntryAction>, sourceMissing?: boolean,
 *   apps?: (options: { signal: AbortSignal }) => Promise<import("./entry-menu.js").OpenInFiles | null>,
 *   onAction(action: import("./entry-menu.js").EntryAction | "app", app?: { target: string, app: string }): void, items?: import("react").ReactNode } | null} [props.fileMenu]
 *   The ⋯ after the name: what the host can do with the document on screen, and its own items (Export).
 * @param {import("react").ReactNode} [props.trailing] The file's actions.
 * @param {import("react").ReactNode} [props.actions] The host's own controls at the right end (the CAD app's Full size).
 * @param {import("react").ReactNode} [props.update] The host's update button, last among the controls (outermost).
 * @param {{ left(element: HTMLElement | null): void, right(element: HTMLElement | null): void } | null} [props.homeSlots]
 *   Over the home: where its controls go (`../navbarSlots.js`), two slots on the grid's column.
 * @param {{ left?: { open: boolean, label: string, shortcut?: string, toggle(): void, hover?: object | null } | null } | null} [props.panels]
 *   The view's panel toggle, where it has a panel (`../panelToggles.js`).
 * @param {((element: HTMLElement | null) => void) | null} [props.viewSlot] Over a file: where its view puts its view settings
 *   (`../navbarSlots.js`'s `NavbarViewSlotContext`).
 * @param {readonly import("../navbarSlots.js").NavbarViewRow[]} [props.viewRows] Over a file on a phone: its view's
 *   controls, as the ⋯'s first rows (`NavbarViewRowsContext`).
 * @param {string} [props.className]
 */
export function ViewerNavbar({ onHome: goHome, homeHref = null, menu = null, history = null, file = null, name, centerTitle, fileMenu = null, trailing = null, actions = null, update = null, viewRows = NO_ROWS, panels = null, homeSlots = null, viewSlot = null, className }) {
  const { t } = useI18n();
  const usage = useControlUsage();
  const onHome = goHome ? () => { usage.used("home"); goHome(); } : goHome;
  const mobile = useViewerMobile();
  const header = useRef(null), lead = useRef(null), trail = useRef(null);
  const homing = Boolean(homeSlots && !file);
  const homeInsets = useHomeColumn(header, trail, homing);
  // The row's controls at THE scale (`globals.css`), one rule on a desktop and a phone: the logo, the toggle, the name
  // and its ⋯, 4px apart, each the control tall, every icon centred in its tile.
  const leadNav = <nav ref={lead} aria-label={t("navbar.viewer")} className={cn("flex min-w-0 items-center gap-1 overflow-hidden text-sm", mobile && "gap-2", homing ? "shrink-0" : "flex-1")}>
    {/* The logo first, on every page, so the way home never moves; then the panel's toggle where the file has a panel
        (the home has none). */}
    {onHome || menu ? <Logo onHome={onHome} href={homeHref} menu={menu} /> : null}
    {file && panels?.left ? <span className="flex shrink-0 items-center"><PanelToggleButton toggle={panels.left} /></span> : null}
    {/* A phone's row has no room for them: Back and Forward are a desktop's alone. */}
    {history && !mobile ? <HistoryButtons viewHistory={history} /> : null}
    {file ? <span className="flex min-w-0 items-center gap-1">
      <FileName path={file} name={name} />
      {fileMenu && !mobile ? <FileMenu {...fileMenu} /> : null}
    </span> : null}
  </nav>;
  return (
    // The logo's drawn mark, the row's first glyph on every page, stands on the page's 16px gutter, the
    // Home's grid's left edge (`.cad-library-content`) and the view's panel's 16px line: the row's 8px,
    // its button's 6px, and the 2px the mark's artwork sits in from its 16px image's edge.
    // On the chrome's colour, a step off the canvas's (`--sidebar`: lighter than white's off-white, a
    // step above the dark canvas), as the panel beside a board or a model is: the frame reads as frame.
    <header ref={header} className={cn(NAVBAR_ROW_CLASS, "relative border-border bg-sidebar text-foreground", mobile && "gap-2", className)} data-viewer-navbar="" data-navbar-touch={mobile ? "" : undefined}
      style={homing ? { ...HOME_ROW_STYLE, ...(homeInsets ? { paddingLeft: HOME_ROW_PAD_PX + homeInsets.left } : null) } : undefined}>
      {leadNav}
      {centerTitle ? <span className="pointer-events-none absolute left-1/2 top-1/2 z-10 max-w-full -translate-x-1/2 -translate-y-1/2 truncate text-center text-sm" data-navbar-center-title="">{centerTitle}</span> : null}
      {/* Over the home: "Recent" and its count after the logo, the search and Open at the column's right. */}
      {homing ? <div className="flex min-w-0 flex-1 items-center justify-between gap-1" data-navbar-home=""
        style={homeInsets?.right ? { marginRight: homeInsets.right } : undefined}>
        <div ref={homeSlots.left} className="flex min-w-0 items-center gap-1" data-navbar-home-left="" />
        <div ref={homeSlots.right} className={NAVBAR_CONTROLS_CLASS} data-navbar-home-right="" />
      </div> : null}
      <div ref={trail} className={cn(NAVBAR_CONTROLS_CLASS, mobile && "gap-2", homing && "empty:hidden")}>
        {trailing}
        {/* A phone's row has no room for them: they are its ⋯'s rows (`PhoneMenu`). */}
        {mobile ? null : <>
          <CommunityButtons links={menu?.links} community={menu?.community} />
          <FeedbackButton />
          {menu ? <SettingsButton menu={menu} /> : null}
        </>}
        {/* The view's own controls (Preview, where the view has it), portalled
            in by the view on screen (`../navbarSlots.js`); before the host's actions. */}
        {file && viewSlot ? <div ref={viewSlot} className={cn(NAVBAR_CONTROLS_CLASS, "empty:hidden")} data-navbar-view="" /> : null}
        {actions}
        {/* A phone's ⋯: the row's last control but the update button, which keeps the corner. */}
        {mobile ? <PhoneMenu fileMenu={file ? fileMenu : null} menu={menu} view={file ? viewRows : NO_ROWS} /> : null}
        {update}
      </div>
    </header>
  );
}
