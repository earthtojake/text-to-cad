// The scene's blues are written once (`@cad/core/lib/viewportTheme.js`): no 3D or 2D view spells one again,
// nor one of the blues they replaced.
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { SCENE_COLORS, SELECTION_COLORS, rgbOf } from "@cad/core/lib/viewportTheme.js";

const ROOTS = ["..", "../../../../../core/src/common", "../../../../../core/src/lib/viewer", "../../../../../core/src/lib/board2d",
  "../../../../../core/src/lib/schematic2d"].map(path => fileURLToPath(new URL(path, import.meta.url)));
const BLUES = [...new Set([...Object.values(SELECTION_COLORS.light), ...Object.values(SELECTION_COLORS.dark), rgbOf(SCENE_COLORS.selected),
  "#2979ff", "41, 121, 255", "#4f9dff", "#1f6feb", "31, 111, 235", "#447ab0", "68, 122, 176", "141, 197, 255"])];

async function sources(dir) {
  const found = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) found.push(...await sources(path));
    else if (/\.(jsx?|mjs)$/u.test(entry.name) && !/\.test\./u.test(entry.name)) found.push(path);
  }
  return found;
}

test("no view hard-codes a selection, hover or box blue: each is lib/viewportTheme.js's", async () => {
  const stray = [];
  for (const root of ROOTS) for (const file of await sources(root)) {
    const text = (await readFile(file, "utf8")).toLowerCase();
    for (const blue of BLUES) if (text.includes(blue)) stray.push(`${file}: ${blue}`);
  }
  assert.deepEqual(stray, []);
});
