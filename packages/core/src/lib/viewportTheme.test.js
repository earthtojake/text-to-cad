import assert from "node:assert/strict";
import test from "node:test";

import { APP_THEME_COLORS } from "./appTheme.js";
import { DEFAULT_VIEWPORT_BACKGROUND, normalizeViewportBackground, resolveViewportTheme } from "./viewportTheme.js";
import { resolveViewSceneSettings } from "../common/sceneSettings.js";

test("the viewport's Background follows the app's theme by default (System), and Light or Dark is the person's own whatever the theme", () => {
  assert.equal(DEFAULT_VIEWPORT_BACKGROUND, "system");
  assert.equal(normalizeViewportBackground("purple"), "system");
  const light = { scheme: "light", canvas: APP_THEME_COLORS.light.canvas, gradient: ["#e9edf3", "#cdd4df"] };
  const dark = { scheme: "dark", canvas: APP_THEME_COLORS.dark.canvas, gradient: ["#2f3541", "#282e39"] };
  assert.deepEqual(resolveViewportTheme(undefined, "dark"), { background: "system", ...dark });
  assert.deepEqual(resolveViewportTheme(undefined, "light"), { background: "system", ...light });
  assert.deepEqual(resolveViewportTheme(undefined), { background: "system", ...light }, "no host scheme: light");
  assert.deepEqual(resolveViewportTheme("dark", "light"), { background: "dark", ...dark });
  assert.deepEqual(resolveViewportTheme("light", "dark"), { background: "light", ...light });
  // The old Follow theme is the default now: System.
  assert.equal(normalizeViewportBackground("theme"), "system");
});

test("a light viewport's scene stands on its gradient: the view's top and bottom are the pair's own colours, the stops past them", () => {
  const { theme } = resolveViewSceneSettings({ appearance: "light", canvas: ["#f4f5f6", "#dfe2e5"] });
  assert.equal(theme.background.type, "linear");
  assert.equal(theme.background.linearAngle, 90);
  assert.equal(theme.background.solidColor, "#dfe2e5");
  // Half a span past each end: the view's middle half runs from the top colour to the bottom one.
  assert.deepEqual([theme.background.linearStart, theme.background.linearEnd], ["#ffffff", "#d5d9dd"]);
  assert.equal(resolveViewSceneSettings({ appearance: "dark", canvas: "#1e1e1e" }).theme.background.type, "solid");
});
