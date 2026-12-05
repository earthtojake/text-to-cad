#!/usr/bin/env node
// The Worker's static assets, ./viewer (wrangler.jsonc), as a deploy builds them: the viewer's built client copied
// in; beside it privacy.html, the project's privacy policy rendered from the docs site's page (privacy.mjs), which
// the Worker serves at /privacy; and in mcp/, the CAD app's page the MCP server serves (src/mcp/app.ts): the shell
// (apps/mcp/dist/shell.html) and the hosted app it loads (apps/mcp/dist/hosted/app.js).
//
//   npm run build -w @cad/web           # at the repository root: the viewer, into apps/web/dist
//   npm run build -w @cad/mcp && npm run build:hosted -w @cad/mcp   # the shell, and the hosted app
//   npm --prefix apps/hosted run build  # this: apps/web/dist -> apps/hosted/viewer, privacy.html, mcp/
//   node apps/hosted/build.mjs [--from DIR] [--app DIR]
//
// The source maps stay behind: nothing on the page names them, and they are not served. Beside the viewer goes
// `_headers`, which Cloudflare applies to the files it serves without the Worker, so that they carry X-Robots-Tag as
// every answer the Worker gives does, and the view core's modules are kept for good.

import { copyFileSync, cpSync, existsSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { renderPrivacy } from "./privacy.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const { values } = parseArgs({ options: {
  from: { type: "string", default: join(here, "..", "web", "dist") },
  app: { type: "string", default: join(here, "..", "mcp", "dist") },
} });
const from = resolve(values.from);
const app = resolve(values.app);
const to = join(here, "viewer");

if (!existsSync(join(from, "index.html"))) {
  console.error(`No built viewer at ${from}: run \`npm run build -w @cad/web\` at the repository root first.`);
  process.exit(1);
}
for (const built of [join(app, "shell.html"), join(app, "hosted", "app.js")]) {
  if (!existsSync(built)) {
    console.error(`No built CAD app at ${built}: run \`npm run build -w @cad/mcp && npm run build:hosted -w @cad/mcp\` at `
      + "the repository root first.");
    process.exit(1);
  }
}
const policy = renderPrivacy();
rmSync(to, { recursive: true, force: true });
cpSync(from, to, { recursive: true, filter: (source) => !source.endsWith(".map") });
// The view core's modules are named by their content (`libcad.<16 hex>.wasm`): served without the Worker, they are
// marked immutable here, so a browser keeps a module, and the code it compiled from it, for good.
writeFileSync(join(to, "_headers"), "/*\n  X-Robots-Tag: noindex, nofollow\n/libcad/*.wasm\n  Cache-Control: public, max-age=31536000, immutable\n");
// An HTML file, so the Worker answers its path (`run_worker_first`) and it is never served as it is.
writeFileSync(join(to, "privacy.html"), policy.html);
// The CAD app's page: the MCP server reads both through the binding, never by their paths (an HTML file, and one the
// page's own shell asks for through cad_http).
mkdirSync(join(to, "mcp"));
copyFileSync(join(app, "shell.html"), join(to, "mcp", "shell.html"));
copyFileSync(join(app, "hosted", "app.js"), join(to, "mcp", "app.js"));
console.log(`Copied the viewer into ${to}, the privacy policy into ${join(to, "privacy.html")}, and the CAD app into `
  + join(to, "mcp"));
