#!/usr/bin/env node
// Copy the viewer's built client into ./viewer, the Worker's static assets (wrangler.jsonc).
//
//   npm run build:web                  # at the repository root: the viewer, into apps/web/dist
//   npm --prefix apps/share run build  # this: apps/web/dist -> apps/share/viewer
//   node apps/share/build.mjs [--from DIR]
//
// The source maps stay behind: nothing on the page names them, and they are not served. Beside the
// viewer goes `_headers`, which Cloudflare applies to the files it serves without the Worker, so that
// they carry X-Robots-Tag as every answer the Worker gives does, and the view core's modules are kept for good.

import { cpSync, existsSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const here = dirname(fileURLToPath(import.meta.url));
const { values } = parseArgs({ options: { from: { type: "string", default: join(here, "..", "web", "dist") } } });
const from = resolve(values.from);
const to = join(here, "viewer");

if (!existsSync(join(from, "index.html"))) {
  console.error(`No built viewer at ${from}: run \`npm run build:web\` at the repository root first.`);
  process.exit(1);
}
rmSync(to, { recursive: true, force: true });
cpSync(from, to, { recursive: true, filter: (source) => !source.endsWith(".map") });
// The view core's modules are named by their content (`cad-occt.<16 hex>.wasm`): served without the Worker, they are
// marked immutable here, so a browser keeps a module, and the code it compiled from it, for good.
writeFileSync(join(to, "_headers"), "/*\n  X-Robots-Tag: noindex, nofollow\n/cad-occt/*.wasm\n  Cache-Control: public, max-age=31536000, immutable\n");
console.log(`Copied the viewer into ${to}`);
