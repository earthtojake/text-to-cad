/**
 * The model area's colours, written out ONCE: the viewport's background (the person's
 * Background setting, resolved to Light or Dark) and the scene's own colours — selection,
 * hover, the grid, the XYZ axes — that every 3D and 2D view draws with.
 *
 * A view resolves its viewport theme (`resolveViewportTheme`) and draws in its `scheme`
 * on its `canvas` (a 3D view's background its `gradient`, top to bottom); the chrome over it
 * keeps the app's theme. `appTheme.js` keeps the app's own colours.
 *
 * A picked part's outline is the brand's blue, as the chrome's focus ring is (`SELECTION_COLORS`):
 * #3b8cf0, deep enough to read as a line on a model's light faces; its fill a light blue under it.
 * A measurement or a mark picked keeps the more saturated `selected` blue.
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

const selectionColors = (brand, brandText) => Object.freeze({
  // A picked part's outline, a picked face's and a picked edge: the brand itself, a line that reads on light faces.
  outline: brand,
  // What a picked part (and face) is pulled toward: a light blue, so the part keeps its shading under it.
  fill: "#8dc5ff",
  // A picked part in a view with no lines (a mesh file's): a shade deeper, as it has no outline.
  meshFill: "#6aaeff",
  // What the pointer is over: the fill's blue, pulled toward more weakly.
  hover: "#8dc5ff",
  // A 2D view's selection drawn as ink on its paper (a board's, a schematic's): the brand's text blue,
  // 4.5:1 on light paper (`--brand-text`); on a dark sheet the fill's light blue.
  ink: brandText
});

/**
 * A picked part's colours in each viewport scheme (`outline`, `fill`, `meshFill`, `hover`, and `ink`, a 2D view's): the
 * outline the brand (`appTheme.js`'s, the `--brand` token) of the viewport's scheme, the fills the
 * light blues under it. The design system takes its blue from the selection, not the other way round:
 * a selection drawn in a lighter brand read as washed out on a model.
 */
export const SELECTION_COLORS = Object.freeze({
  light: selectionColors(APP_THEME_COLORS.light.brand, APP_THEME_COLORS.light.brandText),
  dark: selectionColors(APP_THEME_COLORS.dark.brand, "#8dc5ff")
});

/** A hex colour's `"r, g, b"`, for an `rgba()` wash of it. */
export const rgbOf = hex => [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16)).join(", ");

/** The selection's colours for a viewport scheme; anything but `"dark"` is light. */
export function selectionColorsFor(scheme) {
  return scheme === "dark" ? SELECTION_COLORS.dark : SELECTION_COLORS.light;
}

/**
 * The scene's colours, every one the selection's (`SELECTION_COLORS`), so a view has one blue for what is
 * picked: `selected` a measurement or a mark picked (the outline's blue), `selectedFill` a picked
 * reference's fill (it has no outline: the mesh's deeper fill), `selectedEdge` a picked edge's line,
 * `selectedMesh` a picked mesh's pull (a view with no lines draws no outline round it), `hover` what the
 * pointer is over; `box` the box select's frame and its fill, the outline's blue.
 */
export const SCENE_COLORS = Object.freeze({
  selected: SELECTION_COLORS.light.outline,
  selectedFill: SELECTION_COLORS.light.meshFill,
  // The light scheme's selection colours (`SELECTION_COLORS`), for what draws in one scheme only.
  hover: SELECTION_COLORS.light.hover,
  selectedEdge: SELECTION_COLORS.light.outline,
  selectedMesh: SELECTION_COLORS.light.meshFill,
  box: Object.freeze({ border: SELECTION_COLORS.light.outline, fill: `rgba(${rgbOf(SELECTION_COLORS.light.outline)}, 0.12)` })
});

/**
 * The floor grid's line, per viewport scheme: fine, even hairlines a little darker than the light
 * ground (and fainter where its gradient darkens toward the bottom), a little lighter than the dark one.
 */
export const GRID_COLORS = Object.freeze({
  light: Object.freeze({ color: "#c3c9d2", opacity: 0.75 }),
  dark: Object.freeze({ color: "#8792a5", opacity: 0.12 })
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
