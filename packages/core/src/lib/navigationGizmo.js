/**
 * The two controls a 3D view's corner can turn the camera with, the person's choice for every CAD view (Display's
 * Navigation, kept in their settings: `cad/_state/navigation.py`): the axis balls, the default, then the view cube.
 * Here, beside the viewport's Background (`viewportTheme.js`), because the workspace reads both from the settings
 * (`client/workspace.js`).
 */
export const NAVIGATION_GIZMOS = Object.freeze(["axes", "cube"]);
export const DEFAULT_NAVIGATION_GIZMO = NAVIGATION_GIZMOS[0];

/** A stored or handed gizmo: one of `NAVIGATION_GIZMOS`, anything else the default. */
export function normalizeNavigationGizmo(value) {
  return NAVIGATION_GIZMOS.includes(value) ? value : DEFAULT_NAVIGATION_GIZMO;
}
