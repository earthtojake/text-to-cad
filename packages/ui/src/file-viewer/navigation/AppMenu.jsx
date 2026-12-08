import { ArrowLeft, Settings } from "lucide-react";
import { Fragment, useRef, useState } from "react";

import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@cad/ui/primitives/dropdown-menu";
import { useI18n } from "@cad/ui/i18n";
import { cn } from "@cad/ui/utils";

import { FLOATING_SURFACE_CLASS } from "../../lib/floatingSurface.js";

import { useOutwardLinks } from "./NavbarLinks.jsx";
import { SettingsDialog } from "./SettingsDialog.jsx";
import { useControlUsage } from "../../usage/controls.js";

const NONE = Object.freeze([]);

/**
 * The app's menu, from the navbar's logo over every file and over the host's home: where to go and the way to the
 * person's own settings. First, where the host has a home, Back to home (`onHome`). Then Settings, which opens the
 * person's settings in a dialog of their own (`SettingsDialog.jsx`: Appearance, Language, Privacy, Community, About,
 * the version among them), the focus back on the logo as it closes. Last, the host's links out (`useOutwardLinks`):
 * Send feedback (a new issue on the host's tracker, naming the version and the `platform`), GitHub and Discord, each
 * opened the host's way (`links.open`). The menu is 12rem wide and never wider.
 *
 * @param {{ trigger: import("react").ReactElement, onHome?: () => void,
 *   links?: import("../../host/types.js").ViewerLinks, appSettings?: readonly import("../types.js").AppSetting[],
 *   colorScheme?: import("../types.js").ColorSchemeSetting, language?: import("../types.js").LanguageSetting,
 *   display?: object | null, community?: import("../../host/types.js").ViewerHost["community"], platform?: string }} props
 *   `display`: the person's Background, Navigation and Show grid (`ViewerHost`'s), Settings' Model view.
 */
export function AppMenu({ trigger, onHome, links, appSettings = NONE, colorScheme, language, display = null, community = null, platform }) {
  const { t } = useI18n();
  const usage = useControlUsage();
  const out = useOutwardLinks(links, platform);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // The logo, which Settings gives the focus back to: the menu it opened is gone by then.
  const logo = useRef(null);
  // Settings opening from the menu takes the focus itself; the menu does not hand it back to the logo first.
  const opening = useRef(false);
  const outward = [out.feedback, out.github, out.discord].filter(Boolean);
  const groups = [
    [
      ...(onHome ? [<DropdownMenuItem key="home" onSelect={onHome} data-menu-home=""><ArrowLeft aria-hidden="true" />{t("menu.backToHome")}</DropdownMenuItem>] : []),
      <DropdownMenuItem key="settings" data-menu-settings=""
        onSelect={() => { usage.used("settings"); opening.current = true; setSettingsOpen(true); }}>
        <Settings aria-hidden="true" />{t("menu.settings")}
      </DropdownMenuItem>,
    ],
    outward.map(({ id, label, href, Icon, onClick }) => <DropdownMenuItem key={id} asChild>
      <a href={href} target="_blank" rel="noreferrer" onClick={onClick} data-link={id}><Icon className="size-3.5" aria-hidden="true" />{label}</a>
    </DropdownMenuItem>),
  ].filter(group => group.length);
  return <>
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild ref={logo}>{trigger}</DropdownMenuTrigger>
      <DropdownMenuContent align="start" sideOffset={6} collisionPadding={8} aria-label={t("navbar.menu")} data-app-menu=""
        onCloseAutoFocus={event => { if (opening.current) { opening.current = false; event.preventDefault(); } }}
        className={cn(FLOATING_SURFACE_CLASS, "w-48 max-w-(--radix-dropdown-menu-content-available-width) data-[state=closed]:animate-none!")}>
        {groups.map((group, index) => <Fragment key={index}>{index ? <DropdownMenuSeparator /> : null}{group}</Fragment>)}
      </DropdownMenuContent>
    </DropdownMenu>
    <SettingsDialog open={settingsOpen} onOpenChange={setSettingsOpen} returnFocus={logo} links={links} appSettings={appSettings}
      colorScheme={colorScheme} language={language} display={display} community={community} />
  </>;
}
