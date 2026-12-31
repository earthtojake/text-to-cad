import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { useI18n } from "@cad/ui/i18n";
import { NAVBAR_CONTROLS_CLASS } from "../../../lib/navbarRow.js";
import { useNavbarViewRows, useNavbarViewSlot } from "../../../file-viewer/navbarSlots.js";
import { useViewerMobile } from "../../../file-viewer/responsive.js";

/**
 * The view's controls in the file's navbar, at its right end (`file-viewer/navbarSlots.js`): **Preview** (a 3D view's, a
 * board's), the navbar's own 28px button, its tooltip under it. How the picture is drawn is the display column's, in the
 * picture's top-right corner under the camera's control (`DisplayColumn.jsx`). Where there is no navbar (Preview, which
 * draws its own bar, and a compact view) there is no slot, and nothing is drawn. A phone's row has no room for them: they
 * are its ⋯ menu's first rows instead (`rows`, handed to the navbar, `navbarSlots.js`'s `NavbarViewRowsContext`).
 */

/** A navbar view button: the navbar's 28px, its 16px glyph, muted until under the pointer or open (`aria-expanded`). */
export const NAVBAR_VIEW_BUTTON_CLASS = "size-control shrink-0 rounded-md text-muted-foreground hover:text-foreground aria-expanded:bg-accent aria-expanded:text-foreground [&>svg]:size-4!";

/** What each control needs to stand in the navbar: its class, and its tooltip and menu under it, a menu's end on its button's. */
export const NAVBAR_VIEW_PLACE = Object.freeze({ className: NAVBAR_VIEW_BUTTON_CLASS, tooltipSide: "bottom", side: "bottom", align: "end" });

/**
 * `children` drawn in the navbar's view slot, as one group; nothing where there is no slot. On a phone, `rows` (the same
 * controls as ⋯ rows, `NavbarViewRow`) are handed to the navbar instead, for as long as the view is on screen.
 * @param {{ children?: import("react").ReactNode, rows?: readonly import("../../../file-viewer/navbarSlots.js").NavbarViewRow[] }} props
 */
export default function NavbarViewControls({ children, rows = [] }) {
  const { t } = useI18n();
  const slot = useNavbarViewSlot();
  const publish = useNavbarViewRows();
  const mobile = useViewerMobile();
  const phone = mobile && Boolean(publish);
  // The rows handed over keep their identity while what they say stands; a press does what the latest render says.
  const latest = useRef(rows);
  latest.current = rows;
  const said = rows.map(row => `${row.id}\u0000${row.label}\u0000${row.disabled ? 1 : 0}`).join("\u0001");
  useEffect(() => {
    if (!phone) return undefined;
    publish(latest.current.map((row, index) => ({ ...row, onSelect: () => latest.current[index]?.onSelect() })));
    return () => publish([]);
  }, [phone, publish, said]);
  if (!slot || phone) return null;
  return createPortal(<div role="group" aria-label={t("toolbar.view")} className={NAVBAR_CONTROLS_CLASS} data-navbar-view-controls="">{children}</div>, slot);
}
