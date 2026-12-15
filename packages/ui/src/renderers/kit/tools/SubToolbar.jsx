import { cn } from "@cad/ui/utils";
import { FLOATING_CHROME_SURFACE_CLASS } from "../../../lib/floatingSurface.js";
import { useStripTouch } from "./stripTouch.js";

// On a phone a row's buttons are the strip's 36px tiles, their icons 18px, and its slider is as tall,
// its thumb big enough to take with a finger.
// A chip in the row (Measure's measurements, `ReferenceChips.jsx`) keeps its own size.
// The strip's own proportions (`stripTouch.js`'s `TOP_STRIP_*`, Figma's toolbar's), at THE scale (`globals.css`): a row
// the control and 12px tall with its border, its corners the control's and 6, 5px in, its buttons the control with the
// control's corners and the glyph for icons (a word button keeps its width, at the row's height); a phone's the same
// class at a phone's tokens. A chip keeps its own size here too.
const ROW_CLASS = [
  "min-h-[calc(var(--cad-control)+12px)] rounded-[calc(var(--cad-radius-control)+6px)] p-[5px]",
  "[&_button:not([data-quick-edit-refs]_*)]:h-control [&_button:not([data-quick-edit-refs]_*)]:min-w-control [&_button:not([data-quick-edit-refs]_*)]:rounded-control [&_button:not([data-quick-edit-refs]_*)_svg]:size-glyph!"
].join(" ");

/**
 * A tool's own controls while it is in hand: one row hung under the strip, on the strip's surface,
 * at the strip's proportions (a 40px row, 28px buttons, 16px icons; a phone's 48px row of 36px tiles, its scale), its groups — what the tool does, how
 * it looks, what it can undo — parted by a thin rule (`SubToolbarSeparator`), as a design tool's
 * options bar is. A wide row scrolls horizontally inside the viewport; the controls keep their target size.
 *
 * @param {{ label: string, className?: string, children: import("react").ReactNode }} props
 *   `label` names the row for assistive technology ("Drawing controls").
 */
export default function SubToolbar({ label, className, children, ...props }) {
  const touch = useStripTouch();
  return <div role="toolbar" aria-label={label} data-cad-sub-toolbar="" data-touch={touch ? "" : undefined} {...props}
    className={cn("pointer-events-auto inline-flex w-max min-w-0 max-w-full flex-nowrap items-center gap-1 overflow-x-auto overscroll-x-contain [scrollbar-width:none]",
      FLOATING_CHROME_SURFACE_CLASS, ROW_CLASS, className)}>
    {children}
  </div>;
}

// Effect sliders share a width, leaving their slider controls the space between the buttons.
export const SUB_TOOLBAR_WIDTH_CLASS = "w-[240px]";
export const SLIDER_SUB_TOOLBAR_CLASS = `${SUB_TOOLBAR_WIDTH_CLASS} data-[touch]:w-80`;

export function SubToolbarSeparator() {
  return <span role="separator" aria-orientation="vertical" className="mx-0.5 h-4 w-px shrink-0 bg-border" data-sub-toolbar-rule="" />;
}
