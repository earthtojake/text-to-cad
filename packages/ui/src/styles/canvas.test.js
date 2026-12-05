// The canvas is one colour from one definition, the `--canvas` token: core's written-out copy
// (`lib/appTheme.js`), the 2D views' colours (a board's palette, a drawing's fallback) and the
// 3D tools view's scene background all resolve to what the stylesheet declares, in each theme.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { APP_THEME_COLORS } from "@cad/core/lib/appTheme.js";
import { SELECTION_COLORS } from "@cad/core/lib/viewportTheme.js";
import { resolveViewSceneSettings } from "@cad/core/common/sceneSettings.js";
import { boardPalette } from "@cad/core/lib/plot2d/index.js";
import { cssColorToHex, resolveCanvasColor } from "../renderers/kit/look/canvasColor.js";
import { readDrawingThemeColors } from "../renderers/dxf/themeColors.js";

const tokens = await readFile(new URL("./palette.css", import.meta.url), "utf8");
const declared = (selector, token = "canvas") => {
  const block = tokens.slice(tokens.indexOf(`${selector} {`));
  return cssColorToHex(new RegExp(`\\n\\s*--${token}:\\s*([^;]+);`, "u").exec(block.slice(0, block.indexOf("}")))?.[1] ?? "");
};

for (const [scheme, selector] of [["light", ":root, .light"], ["dark", ".dark"]]) {
  test(`in the ${scheme} theme core's written-out background and foreground are the tokens`, () => {
    assert.equal(APP_THEME_COLORS[scheme].background, declared(selector, "background"));
    assert.equal(APP_THEME_COLORS[scheme].foreground, declared(selector, "foreground"));
  });
  test(`in the ${scheme} theme core's brand, the 3D selection's outline, is the --brand token`, () => {
    assert.equal(APP_THEME_COLORS[scheme].brand, declared(selector, "brand"));
    assert.equal(SELECTION_COLORS[scheme].outline, declared(selector, "brand"));
    assert.equal(APP_THEME_COLORS[scheme].brandText, declared(selector, "brand-text"));
    if (scheme === "light") assert.equal(SELECTION_COLORS.light.ink, declared(selector, "brand-text"));
  });
  test(`in the ${scheme} theme every view's canvas is the --canvas token`, () => {
    const canvas = declared(selector);
    assert.match(canvas ?? "", /^#[0-9a-f]{6}$/u, `${selector} declares --canvas`);
    assert.equal(APP_THEME_COLORS[scheme].canvas, canvas, "core's written-out copy");
    assert.equal(boardPalette(scheme).background, canvas, "a board's canvas");
    assert.equal(readDrawingThemeColors(null, scheme).background, canvas, "a drawing's, with no token to read");
    const scene = resolveCanvasColor({ prefersDark: scheme === "dark" });
    assert.equal(scene, canvas, "the 3D canvas, with no token to read");
    assert.equal(resolveViewSceneSettings({ appearance: scheme, canvas: scene }).theme.background.solidColor, canvas,
      "the 3D tools view's scene");
  });
}
