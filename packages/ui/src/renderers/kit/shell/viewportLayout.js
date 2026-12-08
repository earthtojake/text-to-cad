import { CHROME_INSET_PX } from "../../../lib/chromeInset.js";

// The chrome's inset from the viewer's edges: the gap between the tool strip and the stack under
// it, so the strip sits as far from the corner as the panels sit from the strip.
export const VIEWPORT_INSET_PX = CHROME_INSET_PX;
// The height of the row the update status stands in at the top centre where there is no strip (a load, a compact
// host, Preview: `ViewFrame.jsx`), from the view's inset. Not the strip's: the strip is a 40px bar of 28px tiles
// (`STRIP_BAR_PX`, below; `FloatingToolBar.js`).
export const VIEWPORT_TOP_BAR_PX = 48;
// The corner's camera control, in the TOP-right corner, so the bottom row is Quick Edit's alone. A host whose own control
// floats over that corner lowers it clear by setting `--cad-viewport-corner-top`, the room that control takes from the
// top edge, and may move it in from the right edge with `--cad-viewport-corner-right` (2px unset); the axis balls, the
// cube and a flat view's zoom follow the host offsets.
export const VIEWPORT_CORNER_INSET_PX = 2;
// Where the tool stack under the strip stops: 84px off the bottom, clear of Quick Edit's bar there.
export const VIEWPORT_STACK_BOTTOM = "84px";
// The zoom pill follows the host's horizontal corner offset.
const ZOOM_RIGHT = `calc(var(--cad-viewport-corner-right, ${VIEWPORT_CORNER_INSET_PX}px) + ${CHROME_INSET_PX - VIEWPORT_CORNER_INSET_PX}px)`;
// The tool strip's bar (`FloatingToolBar.js`: 28px tiles, 5px in, its 1px border), 8px from the view's top; the zoom,
// 28px tall (`ZoomControl.jsx`), stands on the strip's middle line.
export const STRIP_BAR_PX = 40;
export const ZOOM_CONTROL_PX = 28;
const ZOOM_TOP_PX = CHROME_INSET_PX + (STRIP_BAR_PX - ZOOM_CONTROL_PX) / 2;
const TOP = "var(--cad-viewport-corner-top, 0px)";

/**
 * Where a flat view's zoom stands, the corner's one control there (the bottom row is Quick Edit's): right-aligned on the
 * chrome's inset, its middle on the tool strip's; lowered by
 * `--cad-viewport-corner-top`. (A 3D view's control, the axis balls or the cube, the viewport places: `ShellViewport.jsx`.)
 * @returns {{ pill: object }}
 */
export function viewCornerLayout() {
  return { pill: { right: ZOOM_RIGHT, top: `calc(${ZOOM_TOP_PX}px + ${TOP})` } };
}
