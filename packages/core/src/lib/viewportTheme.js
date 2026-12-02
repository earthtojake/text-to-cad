/**
 * The model area's colours, written out ONCE: the viewport's background (the person's
 * Background setting, resolved to Light or Dark) and the scene's own colours — selection,
 * hover, the grid, the XYZ axes — that every 3D and 2D view draws with.
 *
 * A view resolves its viewport theme (`resolveViewportTheme`) and draws in its `scheme`
 * on its `canvas` (a 3D view's background its `gradient`, top to bottom); the chrome over it
 * keeps the app's theme. `appTheme.js` keeps the app's own colours.
 *
 * The selection blue is more saturated than the brand on purpose: it is read against a model's
 * greys and colours, not against the chrome.
 *
 * No DOM, no React, no imports but core's own colours: the headless bundle, `node --test` and
 * the viewer all load this file directly.
 */
import { APP_THEME_COLORS } from "./appTheme.js";

/** The person's choices, in Display menu order. */
export const VIEWPORT_BACKGROUNDS = Object.freeze(["system", "light", "dark"]);
export const DEFAULT_VIEWPORT_BACKGROUND = "system";

/**
 * The two looks a viewport is drawn in, each a gradient top to bottom. Light: a soft cool grey, never
 * white, so a white part reads against it, darkening toward the bottom. Dark: a dark blue-grey, a
 * shade darker at the bottom. `canvas` the flat colour a 2D view draws on and the box behind a scene
 * takes: the app's canvas of that scheme, between the gradient's ends.
 */
export const VIEWPORT_LOOKS = Object.freeze({
  light: Object.freeze({ scheme: "light", canvas: APP_THEME_COLORS.light.canvas, gradient: Object.freeze(["#e9edf3", "#cdd4df"]) }),
  dark: Object.freeze({ scheme: "dark", canvas: APP_THEME_COLORS.dark.canvas, gradient: Object.freeze(["#2f3541", "#282e39"]) })
});

/**
 * A stored value as one of the choices: anything else is the default, System (the app's own theme).
 * That includes a value of the choice there no longer is, "theme" (once Follow theme), read as System.
 */
export function normalizeViewportBackground(value) {
  return VIEWPORT_BACKGROUNDS.includes(value) ? value : DEFAULT_VIEWPORT_BACKGROUND;
}

/**
 * The viewport's choice and the concrete look used by its loading cover and renderers.
 *
 * @param {string} [background] The saved Background setting.
 * @param {"light" | "dark"} [systemColorScheme] The live scheme supplied by the enclosing host.
 */
export function resolveViewportTheme(background, systemColorScheme) {
  const choice = normalizeViewportBackground(background);
  const scheme = choice === "system" ? (systemColorScheme === "dark" ? "dark" : "light") : choice;
  return { background: choice, ...VIEWPORT_LOOKS[scheme] };
}

/**
 * The scene's colours. `selected` a measurement or a mark picked, `selectedFill` a picked part's or
 * reference's fill, `selectedEdge` a picked edge's line, `selectedMesh` a picked mesh's pull (a view
 * with no lines draws no outline round it), `hover` what the pointer is over;
 * `box` the box select's frame and its fill.
 */
export const SCENE_COLORS = Object.freeze({
  selected: "#2979ff",
  selectedFill: "#4f9dff",
  hover: "#8dc5ff",
  // A picked edge, a picked face's outline and a picked part's: deep enough to read as a line on a model's light faces.
  selectedEdge: "#3b8cf0",
  // A picked part in a view with no lines (a mesh file's): a shade deeper than a B-rep part's, as it has no outline.
  selectedMesh: "#6aaeff",
  box: Object.freeze({ border: "#2979ff", fill: "rgba(41, 121, 255, 0.12)" })
});

/**
 * The floor grid's line, per viewport scheme: fine, even hairlines a little darker than the light
 * ground (and fainter where its gradient darkens toward the bottom), a little lighter than the dark one.
 */
export const GRID_COLORS = Object.freeze({
  light: Object.freeze({ color: "#c3c9d2", opacity: 0.75 }),
  dark: Object.freeze({ color: "#8792a5", opacity: 0.18 })
});

/**
 * The one XYZ palette: the Axes setting's line and the view cube's, a shade deeper
 * on a light viewport to hold their contrast.
 */
export const AXIS_COLORS = Object.freeze({
  light: Object.freeze({ x: "#e5484d", y: "#2f9e57", z: "#3d6fe8" }),
  dark: Object.freeze({ x: "#f2555a", y: "#4cc970", z: "#5b8cff" })
});

/** The axis palette of a viewport scheme. Anything but `"dark"` is light. */
export function axisColors(scheme) {
  return scheme === "dark" ? AXIS_COLORS.dark : AXIS_COLORS.light;
}
