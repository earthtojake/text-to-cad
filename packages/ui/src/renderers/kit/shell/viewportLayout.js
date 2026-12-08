import { scaleFor } from "../../../lib/scale.js";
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
// cube, a flat view's zoom and the display column under them all follow (`viewCornerLayout`).
// The axis balls and the cube take one area (`AxisGizmo.jsx`'s `AXIS_GIZMO_AREA`: the opening view's balls, 12px off the
// top and right edges), so the display column under either stands in the same place.
export const VIEWPORT_CORNER_INSET_PX = 2;
// Where the tool stack under the strip stops: 84px off the bottom, clear of Quick Edit's bar there.
export const VIEWPORT_STACK_BOTTOM = "84px";
// The display column (`DisplayColumn.jsx`) and a flat view's zoom over it stand right-aligned on the chrome's inset
// (`CHROME_INSET_PX`, 8px), measured from the host's corner variable, so a host that moves the corner moves them with it.
export const DISPLAY_COLUMN_RIGHT = `calc(var(--cad-viewport-corner-right, ${VIEWPORT_CORNER_INSET_PX}px) + ${CHROME_INSET_PX - VIEWPORT_CORNER_INSET_PX}px)`;
// How far under the corner's control the column starts.
export const DISPLAY_COLUMN_GAP_PX = 8;
// The tool strip's bar (`FloatingToolBar.js`: 28px tiles, 5px in, its 1px border), 8px from the view's top; the zoom,
// 28px tall (`ZoomControl.jsx`), stands on the strip's middle line.
export const STRIP_BAR_PX = 40;
export const ZOOM_CONTROL_PX = 28;
const ZOOM_TOP_PX = CHROME_INSET_PX + (STRIP_BAR_PX - ZOOM_CONTROL_PX) / 2;
const TOP = "var(--cad-viewport-corner-top, 0px)";

/**
 * Where a flat view's zoom stands, the corner's one control there (the bottom row is Quick Edit's): right-aligned on the
 * chrome's inset as the column under it is (`DISPLAY_COLUMN_RIGHT`), its middle on the tool strip's; lowered by
 * `--cad-viewport-corner-top`. (A 3D view's control, the axis balls or the cube, the viewport places: `ShellViewport.jsx`.)
 * @returns {{ pill: object }}
 */
export function viewCornerLayout() {
  return { pill: { right: DISPLAY_COLUMN_RIGHT, top: `calc(${ZOOM_TOP_PX}px + ${TOP})` } };
}

/** The bottom of a flat view's zoom, from the view's top (the host's corner top aside): the column starts under it. */
export const zoomBottom = mobile => ZOOM_TOP_PX + scaleFor(mobile).control;

/**
 * Where the display column starts: `DISPLAY_COLUMN_GAP_PX` under what stands above it in the corner (`belowPx`, from the
 * view's top: the axis balls' area, the zoom's bottom, or 0 where the corner is empty), lowered
 * by `--cad-viewport-corner-top`.
 */
export const displayColumnTop = belowPx => `calc(${Math.round(belowPx + DISPLAY_COLUMN_GAP_PX)}px + ${TOP})`;
