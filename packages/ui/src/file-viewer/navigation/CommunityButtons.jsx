import { X } from "lucide-react";
import { useI18n } from "@cad/ui/i18n";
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

// Each button: its link (`ViewerLinks`), its fill (`--donate`, `--discord`: the marks' own colours, `tokens.css`), its
// glyph, its words, and the telemetry names of a press and of its X (`usage/controls.js`).
const BUTTONS = Object.freeze([
  Object.freeze({ id: "donate", fill: "bg-donate", Icon: DonateMark, label: t => t("community.donate"), hide: t => t("community.hideDonate") }),
  Object.freeze({ id: "discord", fill: "bg-discord", Icon: DiscordMark, label: () => "Discord", hide: t => t("community.hideDiscord") }),
]);

// The words' part: a filled control the control tall, `text-xs` at medium weight in white, its glyph the small glyph
// token 6px before them, a shade darker under the pointer. A phone's button is its glyph alone, the control square.
const LINK_CLASS = "flex h-full min-w-0 items-center gap-1.5 rounded-md pl-pad text-xs font-medium text-white no-underline outline-none "
  + "transition-colors hover:bg-black/10 focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-glyph-sm [&_svg]:shrink-0";
// Its X: the design system's small icon button (the icon button square, a 12px glyph), in white at 80% on the fill,
// white on a darker wash under the pointer, 2px in from the button's end.
const HIDE_CLASS = "mr-0.5 grid size-icon-button shrink-0 cursor-pointer place-items-center rounded-md text-white/80 outline-none transition-colors "
  + "hover:bg-black/15 hover:text-white focus-visible:ring-2 focus-visible:ring-ring/45";

/**
 * The navbar's Donate and Discord buttons, at the start of its right end, over a file and over the home alike
 * (`docs/viewer-ux.md`, "The navbar"). Each is there where the host links to it (`links.donate`, `links.discord`) and
 * the person has not hidden it (`community`: `ViewerHost.community`, kept in their settings for every view). A press
 * opens its link the host's way (`useFollow`); its X hides it, which unticks its switch in Settings' Community, where
 * it can be shown again. On a phone each is its glyph alone, named, with no X: there is no room for words, and an X
 * a finger could hit for the button is a mistake waiting; Settings hides it there.
 *
 * @param {{ links?: import("../../host/types.js").ViewerLinks | null, community?: import("../../host/types.js").ViewerHost["community"] }} props
 */
export function CommunityButtons({ links = null, community = null }) {
  const { t } = useI18n();
  const mobile = useViewerMobile();
  const usage = useControlUsage();
  const follow = useFollow(links ?? undefined);
  const shown = BUTTONS.filter(button => links?.[button.id] && community?.[button.id]?.value !== false);
  if (!shown.length) return null;
  return <div className="mr-1 flex shrink-0 items-center gap-1" data-navbar-community="">
    {shown.map(({ id, fill, Icon, label, hide }) => {
      const name = label(t);
      const setting = community?.[id] ?? null;
      const open = event => { usage.used(id); follow?.(event); };
      if (mobile) {
        return <a key={id} href={links[id]} target="_blank" rel="noreferrer" aria-label={name} onClick={open} data-community={id}
          className={cn("grid size-control shrink-0 place-items-center rounded-md text-white outline-none transition-[filter] hover:brightness-95 focus-visible:ring-2 focus-visible:ring-ring/45 [&_svg]:size-glyph", fill)}>
          <Icon />
        </a>;
      }
      return <span key={id} className={cn("flex h-control shrink-0 items-center rounded-md", fill)} data-community={id}>
        <a href={links[id]} target="_blank" rel="noreferrer" onClick={open} className={cn(LINK_CLASS, setting ? "pr-1" : "pr-pad")}>
          <Icon />{name}
        </a>
        {setting ? <button type="button" aria-label={hide(t)} className={HIDE_CLASS} data-community-hide={id}
          onClick={() => { usage.used(`${id}_hide`); setting.onChange(false); }}>
          <X className="size-3" aria-hidden="true" />
        </button> : null}
      </span>;
    })}
  </div>;
}
