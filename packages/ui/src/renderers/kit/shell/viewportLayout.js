import { CHROME_INSET_PX, CORNER_INSET_PX } from "../../../lib/chromeInset.js";

// The chrome's inset from the viewer's edges: the gap between the tool strip and the stack under
// it, so the strip sits as far from the corner as the panels sit from the strip.
export const VIEWPORT_INSET_PX = CHROME_INSET_PX;
// The height of the row the update status stands in at the top centre where there is no strip (a load, a compact
// host, Preview: `ViewFrame.jsx`), from the view's inset. Not the strip's: the strip is a 40px bar of 28px tiles
// (`STRIP_BAR_PX`, below; `FloatingToolBar.js`).
export const VIEWPORT_TOP_BAR_PX = 48;
// The cube, in the TOP-right corner, so the bottom row is Quick Edit's alone. A host whose own control floats over that
// corner lowers it clear by setting `--cad-viewport-corner-top`, the room that control takes from the top edge, and may
// move it in from the right edge with `--cad-viewport-corner-right` (ViewPlaneControl); a flat view's zoom follows
// (`viewCornerLayout`).
// The cube's box is 6rem, the whole drawing (`ViewPlaneControl.js`'s 0–100 view box: the cube, its axes outside it and
// their letters, which never leave the box): it hugs the right edge (the host's corner variable, 2px unset), its top on
// the strip's, 8px down. The cube itself stands well inside its box: at rest its right edge is 22px from the view's and
// the Z letter's top 16px down, a little inside a flat view's zoom (`CORNER_INSET_PX`, 12px, from the right; 14px down).
export const VIEWPORT_CUBE_SIZE = "6rem";
// The axis balls' box (`AxisGizmo.jsx`: the first orientation sphere's 6.71875rem, 128px on a phone; its shell 0.88 of
// it) stands where the cube's does, 2px from the right edge and its top level with the strip's: the shell about 9px in
// from the right and 14px down.
export const AXIS_GIZMO_INSET_PX = 0;
export const VIEWPORT_CORNER_INSET_PX = 2;
export const VIEWPORT_CUBE_TOP_PX = CHROME_INSET_PX;
export const VIEWPORT_CUBE_TOP = `calc(${VIEWPORT_CUBE_TOP_PX}px + var(--cad-viewport-corner-top, 0px))`;
export const AXIS_GIZMO_TOP = VIEWPORT_CUBE_TOP;
// Where the tool stack under the strip stops: 84px off the bottom, clear of Quick Edit's bar there.
export const VIEWPORT_STACK_BOTTOM = "84px";
// A flat view's zoom stands with its outer edge the corner's inset (`CORNER_INSET_PX`) in from the edge, measured as the
// cube's box is, from the host's corner variable, so a host that moves the corner moves the zoom with it.
const PILL_FROM_CORNER_PX = CORNER_INSET_PX - VIEWPORT_CORNER_INSET_PX;
// The tool strip's bar (`FloatingToolBar.js`: 28px tiles, 5px in, its 1px border), 8px from the view's top; the zoom,
// 28px tall (`ZoomControl.jsx`), stands on the strip's middle line.
export const STRIP_BAR_PX = 40;
// A phone's strip spans the view's top (its 48px bar, 8px down), so there the axis balls stand under it, 8px clear.
export const AXIS_GIZMO_PHONE_TOP = `calc(${CHROME_INSET_PX + STRIP_BAR_PX + 8 + CHROME_INSET_PX}px + var(--cad-viewport-corner-top, 0px))`;
export const ZOOM_CONTROL_PX = 28;
const ZOOM_TOP_PX = CHROME_INSET_PX + (STRIP_BAR_PX - ZOOM_CONTROL_PX) / 2;
const TOP = "var(--cad-viewport-corner-top, 0px)";

/**
 * Where the corner's control stands, at the view's top-right (the bottom row is Quick Edit's), the camera's own control
 * alone: a 3D view's is the cube (its box
 * placed by the viewport, `VIEWPORT_CUBE_TOP`); a flat view's zoom (`pill`) has its outer edge the corner's inset (12px)
 * from the right edge, measured from the host's corner variable (`--cad-viewport-corner-right`, its 2px unset), and its
 * middle on the tool strip's; lowered by `--cad-viewport-corner-top`.
 * @returns {{ pill: object }}
 */
export function viewCornerLayout() {
  return {
    // A flat view's zoom, its corner's one control.
    pill: { right: `calc(var(--cad-viewport-corner-right, ${VIEWPORT_CORNER_INSET_PX}px) + ${PILL_FROM_CORNER_PX}px)`, top: `calc(${ZOOM_TOP_PX}px + ${TOP})` }
  };
}
