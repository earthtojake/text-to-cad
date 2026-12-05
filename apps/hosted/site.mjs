// The service's front pages as the deploy builds them (build.mjs): its landing page and its install guide, the docs
// site's own components (apps/docs/src/cad-fun/, the homepage's hero and Features told what differs, and the guide)
// rendered to plain HTML with React, and the one stylesheet that draws them, made by Tailwind from the docs site's
// own styles (apps/docs/src/app/globals.css, the project's one palette among them) for the classes the pages use. The
// pages carry no script: the dark theme, which the docs site's script sets as a class, is the system's here, in CSS.
// The service shows each page inside its header and footer (src/pages/site.ts, src/pages/page.ts), with its logo
// (src/pages/logo.ts), which the hero shows too; that frame's colours are the same palette's, which the build writes
// out for it (`paletteModule`, src/pages/palette.ts).
//
// The docs components are compiled by TypeScript and run in Node, each import resolved as the site's build resolves
// it: the site's own source by `@/`, its packages from its own dependencies, and `next/link` as a plain link. Any
// other import of Next.js fails the render, naming it: a component that needs the framework is one these pages
// cannot show.

import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import ts from "typescript";

const here = dirname(fileURLToPath(import.meta.url));
/** The docs site, whose components and styles these are. */
export const DOCS = resolve(here, "..", "docs");
const DOCS_SOURCE = join(DOCS, "src");
/** The repository's install guide, whose routes the install guide shows. */
export const INSTALL_GUIDE = resolve(here, "..", "..", "docs", "install.md");
/** The docs site's styles. */
export const GLOBALS = join(DOCS_SOURCE, "app", "globals.css");
/** The project's one palette, the viewer's, which the docs site's styles import. */
export const PALETTE = resolve(here, "..", "..", "packages", "ui", "src", "styles", "palette.css");
/** Where the palette is written out for the service's own pages, which carry it in their inline style. */
export const PALETTE_MODULE = join(here, "src", "pages", "palette.ts");
/** The MCP server's address the pages are rendered with: production's, which the Worker makes its own. */
export const MCP_URL = "https://mcp.cad.fun/mcp";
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

function compiled(file) {
  return ts.transpileModule(readFileSync(file, "utf8"), {
    fileName: file,
    compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX,
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
      verbatimModuleSyntax: false,
    },
  }).outputText;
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
    const base = name.startsWith("@/") ? join(DOCS_SOURCE, name.slice(2))
      : name.startsWith(".") ? resolve(dirname(file), name) : null;
    if (base === null) return docsRequire(name);
    const found = ["", ".tsx", ".ts", "/index.tsx", "/index.ts"].map((suffix) => base + suffix)
      .find((candidate) => /\.tsx?$/.test(candidate) && existsSync(candidate));
    if (!found) throw new Error(`${file} imports ${name}, which is not there.`);
    return load(found, loaded);
  };
  new Function("require", "module", "exports", compiled(file))(require, module, module.exports);
  return module.exports;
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

/** The palette's colours as the service's own pages carry them (src/pages/palette.ts): its light declarations and its
 * dark ones, comments and spaces taken out. */
export function paletteModule(palette = readFileSync(PALETTE, "utf8")) {
  const block = (selector) => {
    const at = palette.indexOf(`\n${selector} {`);
    if (at === -1) throw new Error(`The palette has no \`${selector}\` block.`);
    return palette.slice(palette.indexOf("{", at) + 1, palette.indexOf("\n}\n", at)).replace(/\/\*[\s\S]*?\*\//g, "")
      .split(";").map((line) => line.trim().replace(/:\s+/, ":")).filter(Boolean).join(";");
  };
  return `// Written by build.mjs from packages/ui/src/styles/palette.css, the project's one palette (site.mjs's \`paletteModule\`;
// site.test.mjs holds it to the palette). Not edited by hand.

/** The palette's light colours, as CSS declarations. */
export const LIGHT = ${JSON.stringify(block(":root, .light"))};
/** Its dark colours. */
export const DARK = ${JSON.stringify(block(".dark"))};
`;
}

/** The pages: `landing` and `install`, each a fragment of HTML whose first line links the stylesheet; and the
 * stylesheet, `css`, named `name` by its content. */
export async function renderSite() {
  const { createElement } = docsRequire("react");
  const { renderToStaticMarkup } = docsRequire("react-dom/server");
  const loaded = new Map();
  const { parseInstallRoutes } = load(join(DOCS_SOURCE, "cad-fun", "install-routes.ts"), loaded);
  const { CadFunLanding, CadFunInstallPage } = load(join(DOCS_SOURCE, "cad-fun", "landing.tsx"), loaded);
  const { cadFunLogo } = load(join(here, "src", "pages", "logo.ts"), loaded);

  const routes = parseInstallRoutes(readFileSync(INSTALL_GUIDE, "utf8"));
  const logo = createElement("span", { dangerouslySetInnerHTML: { __html: cadFunLogo() } });
  const pages = {
    landing: renderToStaticMarkup(createElement(CadFunLanding, { logo, mcpUrl: MCP_URL, routes })),
    install: renderToStaticMarkup(createElement(CadFunInstallPage, { mcpUrl: MCP_URL, routes })),
  };

  const postcss = docsRequire("postcss");
  const tailwind = docsRequire("@tailwindcss/postcss");
  const folder = mkdtempSync(join(tmpdir(), "cad-fun-site-"));
  let css;
  try {
    for (const [name, html] of Object.entries(pages)) writeFileSync(join(folder, `${name}.html`), html);
    const source = themed(readFileSync(GLOBALS, "utf8"), folder);
    css = (await postcss([tailwind({ base: folder, optimize: { minify: true } })]).process(source, { from: GLOBALS })).css;
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
  const name = `cad-fun.${createHash("sha256").update(css).digest("hex").slice(0, 16)}.css`;
  const link = `<link rel="stylesheet" href="/site/${name}">\n`;
  return { landing: link + pages.landing, install: link + pages.install, css, name };
}
