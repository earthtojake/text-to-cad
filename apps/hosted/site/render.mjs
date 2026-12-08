// The service's front pages, their text drawn from the docs site: its landing page and its install guide, the docs
// site's own components (apps/docs/src/cad-fun/: the hero with the agents' tabs, the homepage's Features, and the
// guide) rendered to plain HTML with React; the one stylesheet that draws them, made by Tailwind from the docs site's
// own styles (apps/docs/src/app/globals.css, the project's one palette among them) and the pages' own
// (apps/docs/src/cad-fun/cad-fun.css) for the classes the pages use; and the one script they load
// (apps/docs/src/cad-fun/client.ts), which they work without. The dark theme, which the docs site's script sets as a
// class, is the system's here, in CSS. What the pages say of connecting an agent is the one guide's
// (apps/docs/src/cad-fun/connect-guide.ts), made here from the install guide's routes and the service's origin (its
// MCP server at `<origin>/mcp`, and the command that signs a computer in to it), and written out beside them
// (`connect`) for the viewer's home, which shows the same. The site's build (../aws/site.mjs) shows each page inside
// the service's header and footer (pages/page.ts), with its logo (pages/logo.ts); the logo's files are brand/'s,
// served at /brand/, and the hero's is in the page itself. That frame's colours are the same palette's, written out
// for it (`paletteModule`, pages/palette.ts: `node apps/hosted/site/render.mjs --palette` writes it again).
//
// The docs components are compiled by TypeScript and run in Node, each import resolved as the site's build resolves
// it: the site's own source by `@/`, its packages from its own dependencies, the guide's reader (`@cad/core/connect`)
// from its source (a render needs no package built), and `next/link` as a plain link. Any other import of Next.js fails the render, naming it:
// a component that needs the framework is one these pages cannot show.

import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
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
/** The docs site's styles. */
export const GLOBALS = join(DOCS_SOURCE, "app", "globals.css");
/** The project's one palette, the viewer's, which the docs site's styles import. */
export const PALETTE = resolve(here, "..", "..", "..", "packages", "ui", "src", "styles", "palette.css");
/** Where the palette is written out for the service's own pages, which carry it in their inline style. */
export const PALETTE_MODULE = join(here, "pages", "palette.ts");
/** The service's origin the pages are rendered with where none is given: production's, cad's own remote. */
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
/** The pages' own styles, after the docs site's. */
export const STYLES = join(DOCS_SOURCE, "cad-fun", "cad-fun.css");
/** What makes the guide to connecting an agent, which the pages are drawn from. */
export const GUIDE = join(DOCS_SOURCE, "cad-fun", "connect-guide.ts");
/** The pages' script. */
export const SCRIPT = join(DOCS_SOURCE, "cad-fun", "client.ts");
/** The hero's logo: the word, building itself and then moving. */
const HERO = join(here, "brand", "cadfun-word-animated.svg");
/** The pictures the pages name (the agents' logos), the docs site's files, which the assets carry at the same path. */
export const PICTURES = join(DOCS, "public", "agents");

const docsRequire = createRequire(join(DOCS, "package.json"));

/** `next/link`: a link. */
function nextLink() {
  const { createElement } = docsRequire("react");
  const Link = ({ href, prefetch: _prefetch, replace: _replace, scroll: _scroll, ...props }) =>
    createElement("a", { href, ...props });
  return { __esModule: true, default: Link };
}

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
    if (name === "next/link") return nextLink();
    if (name === "next" || name.startsWith("next/")) {
      throw new Error(`${file} imports ${name}, which the service's pages cannot render.`);
    }
    if (name === "@cad/core/connect") return connect;
    const found = source(file, name);
    return found === null ? docsRequire(name) : load(found, loaded);
  };
  new Function("require", "module", "exports", compiled(file))(require, module, module.exports);
  return module.exports;
}

/** The pages' script as a browser runs it: `entry` and the docs site's own source it imports, each compiled, in one
 * file with no import left. A package it imports fails the build, naming it: the script is the site's own code alone. */
export function bundled(entry = SCRIPT) {
  const named = (file) => file.slice(DOCS_SOURCE.length + 1);
  const modules = new Map();
  const add = (file) => {
    if (modules.has(file)) return;
    modules.set(file, "");
    modules.set(file, compiled(file, { removeComments: true }).replace(/\brequire\("([^"]+)"\)/g, (_, name) => {
      const found = source(file, name);
      if (found === null) throw new Error(`${file} imports ${name}: the pages' script takes the docs site's own source alone.`);
      add(found);
      return `require(${JSON.stringify(named(found))})`;
    }));
  };
  add(entry);
  return `(()=>{const modules={${[...modules].map(([file, code]) => `${JSON.stringify(named(file))}(require,module,exports){${code}}`).join(",")}};`
    + "const loaded={};const require=(name)=>{if(!loaded[name]){loaded[name]={exports:{}};"
    + `modules[name](require,loaded[name],loaded[name].exports)}return loaded[name].exports};require(${JSON.stringify(named(entry))})})();\n`;
}

/** `css` with its dark blocks (`.dark { ... }`, each from a line of its own to the first brace that closes a line) the
 * system's dark theme, by a media query, where the docs site's script sets a class. */
export function systemDark(css) {
  let out = "";
  let at = 0;
  for (let start = css.indexOf("\n.dark {"); start !== -1; start = css.indexOf("\n.dark {", at)) {
    const end = css.indexOf("\n}\n", start);
    if (end === -1) throw new Error("A `.dark` block of the styles does not end.");
    out += `${css.slice(at, start)}\n@media (prefers-color-scheme: dark) {\n:root {${css.slice(start + 8, end)}\n}\n}\n`;
    at = end + 3;
  }
  return out + css.slice(at);
}

/** `globals`, the docs site's styles, for pages with no script: the palette it imports put in its place, its dark
 * theme the system's, by a media query, where the site's script sets a class; and its classes found in `sources`
 * alone. Each substitution fails the render where what it replaces is not there once. */
export function themed(globals, sources, palette = readFileSync(PALETTE, "utf8")) {
  const once = (text, find, replace) => {
    const at = text.indexOf(find);
    if (at === -1 || text.indexOf(find, at + 1) !== -1) {
      throw new Error(`The docs site's styles do not say ${JSON.stringify(find)} once: the pages' render must be taught their new shape.`);
    }
    return text.slice(0, at) + replace(text.slice(at + find.length));
  };
  let css = once(globals, '@import "tailwindcss";',
    (rest) => `@import "tailwindcss" source(none);\n@source ${JSON.stringify(sources)};${rest}`);
  css = once(css, '@import "../../../../packages/ui/src/styles/palette.css";', (rest) => `${palette}${rest}`);
  css = once(css, "@custom-variant dark (&:is(.dark *):not(:is(.light, .light *)));",
    (rest) => `@custom-variant dark (@media (prefers-color-scheme: dark));${rest}`);
  if (!css.includes("\n.dark {")) throw new Error("The docs site's styles have no `.dark` theme: the pages' render must be taught their new shape.");
  return systemDark(css);
}

/** The palette's colours as the service's own pages carry them (pages/palette.ts): its light declarations and its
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

/** The hero's logo as the landing page carries it: the drawing itself, which the page's script then moves. */
export function heroArt() {
  return readFileSync(HERO, "utf8").trim();
}

/** The pages: `landing` and `install`, each a fragment of HTML whose first line links the stylesheet and whose second
 * loads the script; the stylesheet, `css`, named `name` by its content; the script, `script`, named `scriptName` by
 * its own; and `connect`, the guide the pages show, as JSON. What they say of connecting an agent names the service
 * at `origin` (`https://<host>`). */
export async function renderSite({ origin = ORIGIN } = {}) {
  const { createElement } = docsRequire("react");
  const { renderToStaticMarkup } = docsRequire("react-dom/server");
  const loaded = new Map();
  const { parseInstallRoutes } = load(join(DOCS_SOURCE, "cad-fun", "install-routes.ts"), loaded);
  const { connectGuide } = load(GUIDE, loaded);
  const { CadFunLanding } = load(join(DOCS_SOURCE, "cad-fun", "landing.tsx"), loaded);
  const { CadFunInstallPage } = load(join(DOCS_SOURCE, "cad-fun", "install-guide.tsx"), loaded);

  const routes = parseInstallRoutes(readFileSync(INSTALL_GUIDE, "utf8"));
  const guide = connectGuide({ mcpUrl: mcpUrl(origin), login: loginCommand(origin), routes });
  const pages = {
    landing: renderToStaticMarkup(createElement(CadFunLanding, { guide, art: heroArt() })),
    install: renderToStaticMarkup(createElement(CadFunInstallPage, { guide, routes })),
  };

  const postcss = docsRequire("postcss");
  const tailwind = docsRequire("@tailwindcss/postcss");
  const folder = mkdtempSync(join(tmpdir(), "cad-fun-site-"));
  let css;
  try {
    // What Tailwind reads for the classes: the pages, each class as its component wrote it (`[&_svg]:size-4`), not
    // as HTML writes it in an attribute.
    const plain = (html) => html.replace(/&(amp|gt|lt|quot|#x27);/g, (_, name) => ({ amp: "&", gt: ">", lt: "<", quot: '"', "#x27": "'" })[name]);
    for (const [name, html] of Object.entries(pages)) writeFileSync(join(folder, `${name}.html`), plain(html));
    const styles = `${themed(readFileSync(GLOBALS, "utf8"), folder)}\n${readFileSync(STYLES, "utf8")}`;
    css = (await postcss([tailwind({ base: folder, optimize: { minify: true } })]).process(styles, { from: GLOBALS })).css;
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
  const hashed = (text, kind) => `cad-fun.${createHash("sha256").update(text).digest("hex").slice(0, 16)}.${kind}`;
  const script = bundled();
  const [name, scriptName] = [hashed(css, "css"), hashed(script, "js")];
  const head = `<link rel="stylesheet" href="/site/${name}">\n<script src="/site/${scriptName}" defer></script>\n`;
  return { landing: head + pages.landing, install: head + pages.install, css, name, script, scriptName,
    connect: JSON.stringify(guide) };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (process.argv.slice(2).join(" ") !== "--palette") {
    console.error("usage: node apps/hosted/site/render.mjs --palette   # writes pages/palette.ts from the palette again");
    process.exit(2);
  }
  writeFileSync(PALETTE_MODULE, paletteModule());
  console.log(`wrote ${PALETTE_MODULE}`);
}
