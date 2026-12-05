#!/usr/bin/env node
// The Worker's static assets, ./viewer (wrangler.jsonc), as a deploy builds them: the viewer's built client copied
// in; in site/, the landing page and the install guide rendered from the docs site's components with their
// stylesheet, their script and the guide they show (site.mjs), which the Worker serves at / and /install, and in
// agents/ the pictures they show; in brand/
// the logo's files (./brand), with favicon.ico at the root, which a browser asks for on any page; and in
// mcp/, the CAD app's page the MCP server serves (src/mcp/app.ts): the shell
// (apps/mcp/dist/shell.html) and the hosted app it loads (apps/mcp/dist/hosted/app.js).
//
//   npm run build -w @cad/web           # at the repository root: the viewer, into apps/web/dist
//   npm run build -w @cad/mcp && npm run build:hosted -w @cad/mcp   # the shell, and the hosted app
//   npm --prefix apps/hosted run build  # this: apps/web/dist -> apps/hosted/viewer, site/, agents/, mcp/
//   node apps/hosted/build.mjs [--from DIR] [--app DIR]
//
// The source maps stay behind: nothing on the page names them, and they are not served. Beside the viewer goes
// `_headers`, which Cloudflare applies to the files it serves without the Worker, so that they carry X-Robots-Tag as
// every answer the Worker gives does, and the view core's modules and the pages' stylesheet are kept for good.

import { copyFileSync, cpSync, existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { PALETTE_MODULE, paletteModule, PICTURES, renderSite } from "./site.mjs";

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
const site = await renderSite();
// The service's own pages carry the project's palette in their inline style: written out from it again, so a deploy
// always has the palette as it is (site.test.mjs fails where the copy kept with the source is behind it).
writeFileSync(PALETTE_MODULE, paletteModule());
rmSync(to, { recursive: true, force: true });
cpSync(from, to, { recursive: true, filter: (source) => !source.endsWith(".map") });
// The view core's modules are named by their content (`libcad.<16 hex>.wasm`): served without the Worker, they are
// marked immutable here, so a browser keeps a module, and the code it compiled from it, for good.
// The pages' stylesheet and script are named by their content too; the agents' pictures and the logo's files are kept
// a day.
writeFileSync(join(to, "_headers"), "/*\n  X-Robots-Tag: noindex, nofollow\n  X-Content-Type-Options: nosniff\n"
  + "/libcad/*.wasm\n  Cache-Control: public, max-age=31536000, immutable\n"
  + "/site/*.css\n  Cache-Control: public, max-age=31536000, immutable\n"
  + "/site/*.js\n  Cache-Control: public, max-age=31536000, immutable\n"
  + "/agents/*\n  Cache-Control: public, max-age=86400\n"
  + "/brand/*\n  Cache-Control: public, max-age=86400\n"
  + "/favicon.ico\n  Cache-Control: public, max-age=86400\n");
// The front pages, HTML files the Worker shows inside its own pages, beside the stylesheet and pictures they name.
mkdirSync(join(to, "site"));
writeFileSync(join(to, "site", "landing.html"), site.landing);
writeFileSync(join(to, "site", "install.html"), site.install);
writeFileSync(join(to, "site", site.name), site.css);
writeFileSync(join(to, "site", site.scriptName), site.script);
// The guide the front pages show, which the viewer's home shows too (src/pages/viewer.ts).
writeFileSync(join(to, "site", "connect.json"), site.connect);
cpSync(PICTURES, join(to, "agents"), { recursive: true });
// The logo's drawn files, not the script that draws them or its notes; the viewer's client has no icon of its own, so
// the one at the root is every page's.
const brand = join(here, "brand");
mkdirSync(join(to, "brand"));
for (const name of readdirSync(brand).filter((name) => /\.(svg|png|ico)$/.test(name))) {
  copyFileSync(join(brand, name), join(to, "brand", name));
}
copyFileSync(join(brand, "favicon.ico"), join(to, "favicon.ico"));
// The CAD app's page: the MCP server reads both through the binding, never by their paths (an HTML file, and one the
// page's own shell asks for through cad_http).
mkdirSync(join(to, "mcp"));
copyFileSync(join(app, "shell.html"), join(to, "mcp", "shell.html"));
copyFileSync(join(app, "hosted", "app.js"), join(to, "mcp", "app.js"));
console.log(`Copied the viewer into ${to}, the front pages into ${join(to, "site")}, and the CAD app into `
  + join(to, "mcp"));
