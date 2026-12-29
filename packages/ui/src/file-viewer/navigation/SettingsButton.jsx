import { Settings } from "lucide-react";
import { useContext, useEffect, useRef, useState } from "react";

import { useI18n } from "@cad/ui/i18n";
import { ToolbarButton } from "@cad/ui/primitives/toolbar-button";

import { ViewerElementContext } from "../../host/context.js";
import { hasOpenPopup } from "../../lib/popups.js";
import { mayTakeKeyboard } from "../takeKeyboard.js";
import { useViewerMobile } from "../responsive.js";
import { useControlUsage } from "../../usage/controls.js";
import { pageShortcuts } from "../../lib/shortcuts.js";
import { SettingsDialog } from "./SettingsDialog.jsx";

// Preview's tile (`renderers/kit/shell/NavbarViewControls.jsx`'s `NAVBAR_VIEW_BUTTON_CLASS`): the control
// square, a 16px muted glyph, the foreground under the pointer and the accent fill while what it opens is open.
const SETTINGS_BUTTON_CLASS = "size-control shrink-0 rounded-md text-muted-foreground hover:text-foreground aria-expanded:bg-accent aria-expanded:text-foreground [&>svg]:size-4!";

/**
 * Settings' key, ⌘, on macOS and Ctrl+, elsewhere: `onOpen` where the key is the viewer's (the focus in it, or on the
 * page's background after a press in it), and not while a field, a dialog or a menu has it. `anchor`: an element on
 * the navbar, which finds the viewer where the host names none; the page's one such control is `data-settings-key`.
 * The cog uses it, and a phone's ⋯ menu, which holds Settings there.
 * @param {{ anchor: import("react").RefObject<HTMLElement | null>, mac: boolean, onOpen(): void }} options
 */
export function useSettingsShortcut({ anchor, mac, onOpen }) {
  const viewer = useContext(ViewerElementContext);
  const opened = useRef(onOpen);
  opened.current = onOpen;
  useEffect(() => {
    const root = viewer?.current ?? anchor.current?.closest("[data-viewer-navbar]");
    if (!root) return;
    const doc = root.ownerDocument;
    // Focus identifies the viewer. A click on its unfocusable background can leave focus on the body.
    let lastPressInside = null;
    const owns = node => root.contains(node) && (!viewer || node.closest?.(".text-to-cad-file-viewer") === root);
    const pressed = event => { lastPressInside = owns(event.target); };
    const keydown = event => {
      if (event.key !== "," || event.defaultPrevented || event.isComposing || event.repeat || event.shiftKey || event.altKey
        || (mac ? !event.metaKey || event.ctrlKey : !event.ctrlKey || event.metaKey)) return;
      const target = event.target;
      const background = target === doc.body || target === doc || target === doc.documentElement;
      if (!owns(target)) {
        if (!background || (doc.activeElement && doc.activeElement !== doc.body && doc.activeElement !== doc.documentElement)) return;
        const owner = lastPressInside ?? (mayTakeKeyboard(doc, doc.defaultView) && doc.querySelectorAll("[data-settings-key]").length === 1);
        if (!owner) return;
      }
      if (target.closest?.('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"], [role="dialog"], [role="alertdialog"], dialog, [role="menu"]')
        || doc.querySelector('dialog[open], [aria-modal="true"]') || hasOpenPopup(root)) return;
      event.preventDefault();
      opened.current();
    };
    doc.addEventListener("pointerdown", pressed, true);
    doc.addEventListener("keydown", keydown);
    return () => {
      doc.removeEventListener("pointerdown", pressed, true);
      doc.removeEventListener("keydown", keydown);
    };
  }, [viewer, mac, anchor]);
}

/**
 * The navbar's Settings: a cog at the right end, after Donate and Discord and before the view's own Preview, over every file and the home alike, in every host (`docs/viewer-ux.md`, "The navbar"). The one way into
 * Settings, the person's own settings in a dialog of sections (`SettingsDialog.jsx`), which gives the focus back to it
 * as it closes. Its tooltip gives the platform shortcut (⌘, or Ctrl+,); none on a phone. Opening it is counted
 * (`settings`). `menu` is what the file viewer hands it: the host's links and the person's settings.
 *
 * @param {{ menu: import("./types.js").SettingsContent }} props
 */
export function SettingsButton({ menu }) {
  const { t } = useI18n();
  const mobile = useViewerMobile();
  const usage = useControlUsage();
  const [open, setOpen] = useState(false);
  const button = useRef(null);
  const mac = menu?.platform === "darwin";
  useSettingsShortcut({ anchor: button, mac, onOpen: () => button.current?.click() });
  const label = t("menu.settings");
  return <>
    <ToolbarButton ref={button} label={label} tooltipSide="bottom" tooltip={!mobile} shortcut={pageShortcuts(menu?.platform).settings} aria-keyshortcuts={mac ? "Meta+," : "Control+,"} aria-haspopup="dialog" aria-expanded={open}
      onClick={() => { usage.used("settings"); setOpen(true); }} className={SETTINGS_BUTTON_CLASS} data-navbar-settings="" data-settings-key="">
      <Settings aria-hidden="true" />
    </ToolbarButton>
    <SettingsDialog {...menu} open={open} onOpenChange={setOpen} returnFocus={button} />
  </>;
}
