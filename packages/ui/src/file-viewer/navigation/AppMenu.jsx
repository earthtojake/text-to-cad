import { ArrowLeft } from "lucide-react";
import { Fragment } from "react";

import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@cad/ui/primitives/dropdown-menu";
import { useI18n } from "@cad/ui/i18n";
import { cn } from "@cad/ui/utils";

import { FLOATING_SURFACE_CLASS } from "../../lib/floatingSurface.js";

import { useOutwardLinks } from "./NavbarLinks.jsx";

/**
 * The app's menu, from the navbar's logo over every file and over the host's home: where to go. First, where the host
 * has a home, Back to home (`onHome`); then the host's links out (`useOutwardLinks`): Send feedback (a new issue on the
 * host's tracker, naming the version and the `platform`), GitHub and Discord, each opened the host's way
 * (`links.open`). The person's settings are not here: they are Settings', the navbar's cog (`SettingsButton.jsx`). The
 * menu is 12rem wide and never wider.
 *
 * @param {{ trigger: import("react").ReactElement, onHome?: () => void, links?: import("../../host/types.js").ViewerLinks, platform?: string }} props
 */
export function AppMenu({ trigger, onHome, links, platform }) {
  const { t } = useI18n();
  const out = useOutwardLinks(links, platform);
  const outward = [out.feedback, out.github, out.discord].filter(Boolean);
  const groups = [
    onHome ? [<DropdownMenuItem key="home" onSelect={onHome} data-menu-home=""><ArrowLeft aria-hidden="true" />{t("menu.backToHome")}</DropdownMenuItem>] : [],
    outward.map(({ id, label, href, Icon, onClick }) => <DropdownMenuItem key={id} asChild>
      <a href={href} target="_blank" rel="noreferrer" onClick={onClick} data-link={id}><Icon className="size-3.5" aria-hidden="true" />{label}</a>
    </DropdownMenuItem>),
  ].filter(group => group.length);
  // Nothing to go to (no home, no links): the logo alone.
  if (!groups.length) return trigger;
  return <DropdownMenu modal={false}>
    <DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
    <DropdownMenuContent align="start" sideOffset={6} collisionPadding={8} aria-label={t("navbar.menu")} data-app-menu=""
      className={cn(FLOATING_SURFACE_CLASS, "w-48 max-w-(--radix-dropdown-menu-content-available-width) data-[state=closed]:animate-none!")}>
      {groups.map((group, index) => <Fragment key={index}>{index ? <DropdownMenuSeparator /> : null}{group}</Fragment>)}
    </DropdownMenuContent>
  </DropdownMenu>;
}
