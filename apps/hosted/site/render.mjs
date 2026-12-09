// What the site's build (../site.mjs) makes from the docs site's source for the service's own part of the site: the
// guide to connecting an agent, which the viewer's home shows (`connect`, served as /site/connect.json), and the
// project's palette for the pages the service writes itself (`paletteModule`, pages/palette.ts:
// `node apps/hosted/site/render.mjs --palette` writes it again). The guide is the one the site's homepage and its
// /install are drawn from (apps/docs/src/cad-fun/connect-guide.ts), made here from the install guide's routes and
// the addresses of the stage the site is built for: its MCP server at `<origin>/mcp`, and the command that signs a
// computer in to it.
//
// The docs site's modules are compiled by TypeScript and run in Node, each import resolved as the site's build
// resolves it: the site's own source by `@/`, its packages from its own dependencies, and the guide's reader
// (`@cad/core/connect`) from its source (no package needs building). An import of Next.js fails, naming it: the guide
// is made of plain modules.

import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import ts from "typescript";

import * as connect from "../../../packages/core/src/connect/index.js";

const here = dirname(fileURLToPath(import.meta.url));
/** The docs site, whose components and styles these are. */
export const DOCS = resolve(here, "..", "..", "docs");
const DOCS_SOURCE = join(DOCS, "src");
/** The repository's install guide, whose routes the install guide shows. */
export const INSTALL_GUIDE = resolve(here, "..", "..", "..", "docs", "install.md");
/** The project's one palette, the viewer's. */
export const PALETTE = resolve(here, "..", "..", "..", "packages", "ui", "src", "styles", "palette.css");
/** Where the palette is written out for the service's own pages, which carry it in their inline style. */
export const PALETTE_MODULE = join(here, "pages", "palette.ts");
/** The service's origin the guide is made with where none is given: production's, cad's own remote. */
export const ORIGIN = "https://cad.fun";

/** The MCP server's address at `origin`. */
export function mcpUrl(origin = ORIGIN) {
  return `${origin}/mcp`;
}

/** The command that signs a computer in to the service at `origin`: `cad login` alone where it is cad's own remote,
 * else with its address. */
export function loginCommand(origin = ORIGIN) {
  return origin === ORIGIN ? "cad login" : `cad login ${origin}`;
}
/** What makes the guide to connecting an agent. */
export const GUIDE = join(DOCS_SOURCE, "cad-fun", "connect-guide.ts");
/** The project's logo and icons as the service's own pages and the viewer's home name them: the docs site's files,
 * which its export carries at the same paths (`/brand/<name>`, `/favicon.ico`, `/favicon.png`). */
export const BRAND = join(DOCS, "public", "brand");
export const BRAND_FILES = ["logo-c.svg", "logo-texttocad.svg", "logo-texttocad-animated.svg"];
export const ICON_FILES = ["favicon.ico", "favicon.png"];

const docsRequire = createRequire(join(DOCS, "package.json"));

function compiled(file, options = {}) {
  return ts.transpileModule(readFileSync(file, "utf8"), {
    fileName: file,
    compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX,
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
      verbatimModuleSyntax: false,
      ...options,
    },
  }).outputText;
}

/** The docs site's own source `file` imports as `name` (by `@/`, or beside it); null for a package. */
function source(file, name) {
  const base = name.startsWith("@/") ? join(DOCS_SOURCE, name.slice(2))
    : name.startsWith(".") ? resolve(dirname(file), name) : null;
  if (base === null) return null;
  const found = ["", ".tsx", ".ts", "/index.tsx", "/index.ts"].map((suffix) => base + suffix)
    .find((candidate) => /\.tsx?$/.test(candidate) && existsSync(candidate));
  if (!found) throw new Error(`${file} imports ${name}, which is not there.`);
  return found;
}

/** The module `file` names, compiled, with its imports resolved as the docs site's build resolves them. */
export function load(file, loaded = new Map()) {
  if (loaded.has(file)) return loaded.get(file).exports;
  const module = { exports: {} };
  loaded.set(file, module);
  const require = (name) => {
    if (name === "next" || name.startsWith("next/")) {
      throw new Error(`${file} imports ${name}: the guide is made of plain modules, which need no framework.`);
    }
    if (name === "@cad/core/connect") return connect;
    const found = source(file, name);
    return found === null ? docsRequire(name) : load(found, loaded);
  };
  new Function("require", "module", "exports", compiled(file))(require, module, module.exports);
  return module.exports;
}

/** The palette's colours as the service's own pages carry them (src/pages/palette.ts): its light declarations and its
 * dark ones, comments and spaces taken out. */
export function paletteModule(palette = readFileSync(PALETTE, "utf8")) {
  const block = (selector) => {
    const at = palette.indexOf(`\n${selector} {`);
    if (at === -1) throw new Error(`The palette has no \`${selector}\` block.`);
    return palette.slice(palette.indexOf("{", at) + 1, palette.indexOf("\n}\n", at)).replace(/\/\*[\s\S]*?\*\//g, "")
      .split(";").map((line) => line.trim().replace(/:\s+/, ":")).filter(Boolean).join(";");
  };
  return `// Written by render.mjs --palette from packages/ui/src/styles/palette.css, the project's one palette (render.mjs's
// \`paletteModule\`; render.test.mjs holds it to the palette). Not edited by hand.

/** The palette's light colours, as CSS declarations. */
export const LIGHT = ${JSON.stringify(block(":root, .light"))};
/** Its dark colours. */
export const DARK = ${JSON.stringify(block(".dark"))};
`;
}

/** The guide the site's pages show, made with the addresses of the service at `origin` (`https://<host>`):
 * `connect`, as JSON. */
export function renderSite({ origin = ORIGIN } = {}) {
  const loaded = new Map();
  const { parseInstallRoutes } = load(join(DOCS_SOURCE, "cad-fun", "install-routes.ts"), loaded);
  const { connectGuide } = load(GUIDE, loaded);
  const routes = parseInstallRoutes(readFileSync(INSTALL_GUIDE, "utf8"));
  return { connect: JSON.stringify(connectGuide({ mcpUrl: mcpUrl(origin), login: loginCommand(origin), routes })) };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (process.argv.slice(2).join(" ") !== "--palette") {
    console.error("usage: node apps/hosted/site/render.mjs --palette   # writes pages/palette.ts from the palette again");
    process.exit(2);
  }
  writeFileSync(PALETTE_MODULE, paletteModule());
  console.log(`wrote ${PALETTE_MODULE}`);
}
