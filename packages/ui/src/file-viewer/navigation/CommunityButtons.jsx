import { X } from "lucide-react";
import { useI18n } from "@cad/ui/i18n";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { cn } from "@cad/ui/utils";

import { useViewerMobile } from "../responsive.js";
import { useControlUsage } from "../../usage/controls.js";
import { DiscordMark } from "./brandMarks.jsx";
import { useFollow } from "./NavbarLinks.jsx";

/**
 * A mug with a heart on it, Donate's glyph, in lucide's manner (a 24-unit grid, a 2px stroke, round caps and joins):
 * lucide has no mug that says "support", and Ko-fi's own mark is a picture, not a single-colour glyph.
 */
export function DonateMark(props) {
  return <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round"
    strokeLinejoin="round" aria-hidden="true" data-donate-mark="" {...props}>
    <path d="M3 8h13v7a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5Z" />
    <path d="M16 10h1.5a2.5 2.5 0 0 1 0 5H16" />
    <path d="M9.5 16.5s-2.75-1.6-2.75-3.35a1.45 1.45 0 0 1 2.75-.75 1.45 1.45 0 0 1 2.75.75c0 1.75-2.75 3.35-2.75 3.35Z" fill="currentColor" strokeWidth={1} />
  </svg>;
}

// Donate wears the viewer's one brand fill, the update button's (`@cad/ui/update`: `--brand`, white words and glyph in
// light, `--primary-foreground` in dark, a deeper blue under the pointer): the one other thing the chrome asks a person
// to act on (`docs/design-system.md`, "The palette").
const BRAND_CLASS = "bg-brand text-white dark:text-primary-foreground";
const BRAND_HOVER_CLASS = "hover:bg-brand-icon dark:hover:bg-brand/75";
// Its words' part: the control tall, `text-xs` at medium weight, its glyph the small glyph token 6px before them. The
// fill's hover is the whole button's while the pointer is on the words.
const LINK_CLASS = "flex h-full min-w-0 items-center gap-1.5 rounded-md pl-pad text-xs font-medium text-inherit no-underline outline-none "
  + "focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-glyph-sm [&_svg]:shrink-0";
// Its X: the design system's small icon button (the icon button square, a 12px glyph), in the words' colour at 80%, on
// a darker wash under the pointer, 2px in from the button's end.
const HIDE_CLASS = "mr-0.5 grid size-icon-button shrink-0 cursor-pointer place-items-center rounded-md opacity-80 outline-none transition "
  + "hover:bg-black/15 hover:opacity-100 focus-visible:ring-2 focus-visible:ring-ring/45";
// Discord: an icon button the navbar's control square, its 16px glyph. Until the person has opened it once, Discord's
// own fill with the glyph in white; after, a quiet icon as Settings, Display and Preview are (muted, the foreground and
// the toolbar's hover fill under the pointer).
const DISCORD_CLASS = "grid size-control shrink-0 place-items-center rounded-md outline-none transition focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-4";
const DISCORD_NEW_CLASS = "bg-discord text-white hover:brightness-95";
const DISCORD_QUIET_CLASS = "text-muted-foreground hover:bg-sidebar-accent hover:text-foreground dark:hover:bg-foreground/10";

/**
 * The navbar's Donate and Discord, after the file's own actions and before Settings, over a file and over the home
 * alike (`docs/viewer-ux.md`, "The navbar"). Each is there where the host links to it (`links.donate`, `links.discord`)
 * and the person has not hidden it (`community`: `ViewerHost.community`, kept in their settings for every view). A
 * press opens its link the host's way (`useFollow`).
 *
 * - **Donate** is a button in the brand's fill, its glyph (a mug with a heart) and "Donate", then an X that hides it,
 *   which unticks its switch in Settings' Community, where it can be shown again. On a phone it is its glyph alone, the
 *   control square, named, with no X (no room for words, and an X a finger could hit for the button is a mistake
 *   waiting): Settings hides it there.
 * - **Discord** is an icon, named and with the hint "Discord" (none on a phone), the same at every width. It stands out
 *   in Discord's colour until the person opens it once (`community.discordOpened`, kept for every view), and from then
 *   on is a quiet icon. It has no X: Settings' Community hides it.
 *
 * @param {{ links?: import("../../host/types.js").ViewerLinks | null, community?: import("../../host/types.js").ViewerHost["community"] }} props
 */
export function CommunityButtons({ links = null, community = null }) {
  const { t } = useI18n();
  const mobile = useViewerMobile();
  const usage = useControlUsage();
  const follow = useFollow(links ?? undefined);
  const donate = links?.donate && community?.donate?.value !== false;
  const discord = links?.discord && community?.discord?.value !== false;
  if (!donate && !discord) return null;
  const hideDonate = community?.donate ?? null;
  const opened = community?.discordOpened ?? null;
  const openDonate = event => { usage.used("donate"); follow?.(event); };
  const openDiscord = event => {
    usage.used("discord");
    if (opened && !opened.value) opened.onChange(true);
    follow?.(event);
  };
  const donateLabel = t("community.donate");
  // One of the row's controls each: the row's 2px between them (`lib/navbarRow.js`), and no margin of the group's own.
  return <div className="flex shrink-0 items-center gap-0.5" data-navbar-community="">
    {donate ? (mobile
      ? <a href={links.donate} target="_blank" rel="noreferrer" aria-label={donateLabel} onClick={openDonate} data-community="donate"
        className={cn("grid size-control shrink-0 place-items-center rounded-md outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-glyph",
          BRAND_CLASS, BRAND_HOVER_CLASS)}>
        <DonateMark />
      </a>
      : <span className={cn("flex h-control shrink-0 items-center rounded-md transition-colors", BRAND_CLASS,
        "has-[>a:hover]:bg-brand-icon dark:has-[>a:hover]:bg-brand/75")} data-community="donate">
        <a href={links.donate} target="_blank" rel="noreferrer" onClick={openDonate} className={cn(LINK_CLASS, hideDonate ? "pr-1" : "pr-pad")}>
          <DonateMark />{donateLabel}
        </a>
        {hideDonate ? <button type="button" aria-label={t("community.hideDonate")} className={HIDE_CLASS} data-community-hide="donate"
          onClick={() => { usage.used("donate_hide"); hideDonate.onChange(false); }}>
          <X className="size-3" aria-hidden="true" />
        </button> : null}
      </span>) : null}
    {discord ? <TooltipHint content="Discord" side="bottom" disabled={mobile}>
      <a href={links.discord} target="_blank" rel="noreferrer" aria-label="Discord" onClick={openDiscord} data-community="discord"
        data-discord-opened={opened?.value ? "" : undefined}
        className={cn(DISCORD_CLASS, opened?.value ? DISCORD_QUIET_CLASS : DISCORD_NEW_CLASS)}>
        <DiscordMark />
      </a>
    </TooltipHint> : null}
  </div>;
}
