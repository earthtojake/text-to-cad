/**
 * The app's own colours, written out: what `--background`, `--foreground` and `--canvas`
 * resolve to in the light and the dark scheme.
 *
 * A running app reads the CSS tokens, because a host may restyle them. Some places cannot:
 * the parity page's headless bundle has no app stylesheet at all, a pane whose tokens read
 * back empty (a detached element, a test harness with no styles) still has to paint
 * something, and the board's and the schematic's canvases are drawn from their theme's
 * palette, never from a token. All of them need the same colours as the app.
 *
 * So they live here, ONCE, as the numbers `packages/ui/src/styles/palette.css` declares (and `brand`,
 * `--brand`, `#3b8cf0`, the 3D selection's outline blue: the focus ring's too; the logo keeps its own #249ddd):
 * `--background` `oklch(1 0 0)` / `#282b33`, `--foreground` `oklch(0.145 0 0)` /
 * `oklch(0.985 0 0)`, and `--canvas` `#dbe1e9` / `#2c323d`, light / dark.
 * `canvas` is the content area behind every view, 2D and 3D: the board's canvas, the
 * schematic's surround, a drawing's and a 3D view's. Change a token and change these
 * together; `packages/ui/src/styles/canvas.test.js` reads the stylesheet and fails when any of
 * the three drifts from it. The viewport's own colours (its Background setting, the scene's
 * selection, grid and axes) are `viewportTheme.js`'s.
 *
 * No DOM, no React, no imports: the headless bundle, `node --test` and the
 * viewer all load this file directly.
 */

/** `{ background, foreground, canvas }` as `#rrggbb`, per colour scheme. */
export const APP_THEME_COLORS = Object.freeze({
  light: Object.freeze({ background: "#ffffff", foreground: "#0a0a0a", canvas: "#dbe1e9", brand: "#3b8cf0", brandText: "#2a6fd0" }),
  dark: Object.freeze({ background: "#282b33", foreground: "#fafafa", canvas: "#2c323d", brand: "#3b8cf0", brandText: "#6aaeff" })
});

/**
 * The colours of one scheme. Anything but `"dark"` is light, so an absent or
 * malformed appearance renders rather than throwing.
 *
 * @param {string} [colorScheme] `"light"` (default) or `"dark"`.
 * @returns {{ background: string, foreground: string, canvas: string }}
 */
export function appThemeColors(colorScheme) {
  return colorScheme === "dark" ? APP_THEME_COLORS.dark : APP_THEME_COLORS.light;
}
