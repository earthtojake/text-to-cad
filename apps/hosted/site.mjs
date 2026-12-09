#!/usr/bin/env node
// The static site of a stage of the service on AWS, as its deploy puts it in the bucket's site/ (CloudFront's default
// origin, template.yaml), built from the repository's own sources and written into --out with a list of what each
// file is (`site.json`: its path, its type and how long it is kept), which `scripts/deploy/hosted_aws.py site` uploads:
//
//   * the front pages, whole pages of the service's own frame (site/pages/page.ts: its header, footer and palette):
//     the landing page (`landing.html`, which CloudFront shows at /), the guide to connecting an agent (`install`),
//     the terms (`terms`), the privacy policy (`privacy`), the rules (`acceptable-use`), the report form (`report`,
//     which the function serves at /report, filling it in) and its answer (`report-sent`) -- the first two rendered
//     from the docs site's components (site/render.mjs), the others from their own text (site/legal/,
//     site/pages/rules.ts, site/pages/report.ts) -- with
//     the stylesheet and the script the first two load (`site/cad-fun.<hash>.css|js`), the guide they show as JSON
//     (`site/connect.json`, which the viewer's home shows too), the agents' pictures (`agents/`) and the logo's files
//     (`brand/`, `favicon.ico`). What the pages say of connecting an agent names this stage's origin: its MCP server
//     at `<origin>/mcp`, and the command that signs a computer in to it;
//   * the viewer's page, the computer's own (apps/web's build): its `index.html`, which the function serves at /home
//     and /p/<id> (cad_fun/page.py), and its files (`assets/`);
//   * the CAD app's page the MCP server mounts (apps/mcp's build: `mcp/shell.html`, `mcp/app.js`).
//
// A file named by its content is kept for good; the pictures a day; a page, and anything else
// that keeps its name across deploys, is asked again each time (`no-cache`: a browser and CloudFront revalidate it).
// Source maps stay behind.
//
//   node apps/hosted/site.mjs --origin https://<host> --out DIR [--viewer apps/web/dist] [--app apps/mcp/dist]

import { copyFileSync, existsSync, mkdirSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, extname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { DOCS, load, PICTURES, renderSite } from "./site/render.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const SITE = resolve(here, "site");
const PAGES = join(SITE, "pages");
const BRAND = join(SITE, "brand");
/** The project's logo as the viewer's Get started shows it (apps/web/src/GetStarted.tsx): the docs site's files. */
const PROJECT_BRAND = join(DOCS, "public", "brand");
export const PROJECT_LOGOS = ["logo-texttocad-animated.svg", "logo-texttocad.svg"];

/** A file named by its content, kept for good; anything else is revalidated each time it is asked for. */
export const FOR_GOOD = "public, max-age=31536000, immutable";
export const A_DAY = "public, max-age=86400";
export const AGAIN = "no-cache";
const HASHED = /(?:^|[/.-])[0-9a-f]{16}\.(?:css|js|wasm)$|^assets\/.+-[A-Za-z0-9_-]{8}\.[a-z0-9]+$/;

const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
  ".wasm": "application/wasm", ".txt": "text/plain; charset=utf-8", ".hdr": "application/octet-stream",
  ".woff2": "font/woff2",
};

/** What a served path is: its type (an HTML page where it has no extension: the front pages' clean addresses). */
export function typeOf(path) {
  const extension = extname(path);
  return extension ? TYPES[extension] ?? "application/octet-stream" : TYPES[".html"];
}

/** How long a served path is kept. */
export function keptFor(path) {
  return HASHED.test(path) ? FOR_GOOD : /^(?:agents|brand)\/|^favicon\.ico$/.test(path) ? A_DAY : AGAIN;
}

/** The front pages' frame and texts, the service's own (site/pages/). */
function pages() {
  const loaded = new Map();
  return { page: load(join(PAGES, "page.ts"), loaded), legal: load(join(PAGES, "legal.ts"), loaded),
    rules: load(join(PAGES, "rules.ts"), loaded), report: load(join(PAGES, "report.ts"), loaded) };
}

/** A fragment the docs site's components rendered (`renderSite`): the stylesheet and script its first two lines name,
 * and the rest. */
function fragment(text) {
  const head = /^<link rel="stylesheet" href="([^"]+)">\n<script src="([^"]+)" defer><\/script>\n/.exec(text);
  if (!head) throw new Error("A front page's fragment does not start with its stylesheet and its script.");
  return { stylesheet: head[1], script: head[2], body: text.slice(head[0].length) };
}

/**
 * The site, written into `out`, and its list: `[{path, type, cache}]`, each a served path (the bucket's key below
 * site/). `origin` is the stage's own (`https://<host>`), which the pages name.
 */
export async function buildSite({ origin, out, viewer, app }) {
  if (!/^https:\/\/[^/]+$/.test(origin)) throw new Error(`${origin} is no origin: https://<host>, with no path`);
  for (const [built, how] of [[join(viewer, "index.html"), "npm run build:web"],
    [join(app, "shell.html"), "npm run build:mcp"], [join(app, "app.js"), "npm run build:mcp"]]) {
    if (!existsSync(built)) throw new Error(`${built} is not built: run \`${how}\` at the repository root first`);
  }
  rmSync(out, { recursive: true, force: true });
  mkdirSync(out, { recursive: true });
  const written = new Set();
  const write = (path, data) => {
    mkdirSync(dirname(join(out, path)), { recursive: true });
    writeFileSync(join(out, path), data);
    written.add(path);
  };
  const copy = (from, path) => {
    mkdirSync(dirname(join(out, path)), { recursive: true });
    copyFileSync(from, join(out, path));
    written.add(path);
  };

  // The front pages, in the service's frame, naming this stage (its MCP server and its sign-in command).
  const { page, legal, rules, report } = pages();
  const built = await renderSite({ origin });
  const front = async (name, title, header, text) => {
    const { stylesheet, script, body } = fragment(text);
    return page.page(title, new page.Html(body), { header, stylesheet, script }).text();
  };
  write("landing.html", await front("landing", "Design physical products with AI", "front", built.landing));
  write("install", await front("install", "Connect your agent", "visitor", built.install));
  write("terms", await legal.termsPage().text());
  write("privacy", await legal.privacyPage().text());
  write("acceptable-use", await rules.rulesPage().text());
  // The report form, which the function serves at /report, filling in its marks (cad_fun/reports.py); and its answer.
  write("report", await report.reportPage().text());
  write("report-sent", await report.reportSentPage().text());
  write(`site/${built.name}`, built.css);
  write(`site/${built.scriptName}`, built.script);
  write("site/connect.json", built.connect);
  for (const name of readdirSync(PICTURES)) copy(join(PICTURES, name), `agents/${name}`);
  for (const name of readdirSync(BRAND).filter((name) => /\.(svg|png|ico)$/.test(name))) copy(join(BRAND, name), `brand/${name}`);
  for (const name of PROJECT_LOGOS) copy(join(PROJECT_BRAND, name), `brand/${name}`);
  copy(join(BRAND, "favicon.ico"), "favicon.ico");

  // The viewer's page and its files, as its build made them; its maps stay behind.
  const walk = (folder) => readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
  for (const path of walk(viewer)) {
    if (path.endsWith(".map")) continue;
    copy(path, relative(viewer, path).split("\\").join("/"));
  }
  // The CAD app's page, which the MCP server reads from the bucket (never served at its path to a browser's use).
  copy(join(app, "shell.html"), "mcp/shell.html");
  copy(join(app, "app.js"), "mcp/app.js");

  const listed = [...written].sort().map((path) => ({ path, type: typeOf(path), cache: keptFor(path) }));
  writeFileSync(join(out, "site.json"), `${JSON.stringify(listed, null, 1)}\n`);
  return listed;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = resolve(here, "..", "..");
  const { values } = parseArgs({ options: {
    origin: { type: "string" }, out: { type: "string" },
    viewer: { type: "string", default: join(root, "apps", "web", "dist") },
    app: { type: "string", default: join(root, "apps", "mcp", "dist") },
  } });
  if (!values.origin || !values.out) {
    console.error("usage: node apps/hosted/site.mjs --origin https://<host> --out DIR [--viewer DIR] [--app DIR]");
    process.exit(2);
  }
  try {
    const listed = await buildSite({ origin: values.origin.replace(/\/+$/, ""), out: resolve(values.out),
      viewer: resolve(values.viewer), app: resolve(values.app) });
    console.log(`${listed.length} files in ${resolve(values.out)}`);
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    process.exit(1);
  }
}
