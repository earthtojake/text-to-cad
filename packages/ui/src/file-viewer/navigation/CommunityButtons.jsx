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
    <path d="M3 6h13v7a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5Z" />
    <path d="M16 8h1.5a2.5 2.5 0 0 1 0 5H16" />
    <path d="M9.5 14.5s-2.75-1.6-2.75-3.35a1.45 1.45 0 0 1 2.75-.75 1.45 1.45 0 0 1 2.75.75c0 1.75-2.75 3.35-2.75 3.35Z" fill="currentColor" strokeWidth={1} />
  </svg>;
}

// Donate wears the viewer's one brand fill, the update button's (`@cad/ui/update`: `--brand`, a deeper blue under the
// pointer): the one other thing the chrome asks a person to act on (`docs/design-system.md`, "The palette"). Its glyph
// and word are white in both themes, so the button reads as one.
const BRAND_CLASS = "bg-brand text-white hover:bg-brand-icon dark:hover:bg-brand/75";
// Donate on a desktop: the control tall, `--cad-pad` in at both ends, `text-xs` at medium weight, its glyph the small
// glyph token 6px before the word.
const DONATE_CLASS = "flex h-control shrink-0 items-center gap-1.5 rounded-md px-pad text-xs font-medium no-underline outline-none transition-colors "
  + "focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-glyph-sm [&_svg]:shrink-0";
// Discord: an icon button the navbar's control square, its 16px glyph white on Discord's own fill.
const DISCORD_CLASS = "grid size-control shrink-0 place-items-center rounded-md bg-discord text-white outline-none transition "
  + "hover:brightness-95 focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-4";

/**
 * The navbar's Donate and Discord, after the file's own actions and before Settings, over a file and over the home
 * alike (`docs/viewer-ux.md`, "The navbar"). Each is there where the host links to it (`links.donate`, `links.discord`)
 * and the person has not hidden it in Settings' Community (`community`: `ViewerHost.community`, kept in their settings
 * for every view). A press opens its link the host's way (`useFollow`).
 *
 * - **Donate** is a button in the brand's fill, its glyph (a mug with a heart) and "Donate". On a phone it is its glyph
 *   alone, the control square, named (no room for words).
 * - **Discord** is an icon in Discord's colour, named and with the hint "Discord" (none on a phone), the same at every
 *   width.
 *
 * Neither has an X: Settings' Community hides them.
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
  const openDonate = event => { usage.used("donate"); follow?.(event); };
  const openDiscord = event => { usage.used("discord"); follow?.(event); };
  const donateLabel = t("community.donate");
  // One of the row's controls each: the row's gap between them (`lib/navbarRow.js`), and no margin of the group's own.
  return <div className="flex shrink-0 items-center gap-2" data-navbar-community="">
    {donate ? <a href={links.donate} target="_blank" rel="noreferrer" onClick={openDonate} data-community="donate"
      {...(mobile ? { "aria-label": donateLabel } : {})}
      className={mobile
        ? cn("grid size-control shrink-0 place-items-center rounded-md outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-glyph", BRAND_CLASS)
        : cn(DONATE_CLASS, BRAND_CLASS)}>
      <DonateMark />{mobile ? null : donateLabel}
    </a> : null}
    {discord ? <TooltipHint content="Discord" side="bottom" disabled={mobile}>
      <a href={links.discord} target="_blank" rel="noreferrer" aria-label="Discord" onClick={openDiscord} data-community="discord" className={DISCORD_CLASS}>
        <DiscordMark />
      </a>
    </TooltipHint> : null}
  </div>;
}
