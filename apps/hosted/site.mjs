#!/usr/bin/env node
// The static site of a stage of the service on AWS, as its deploy puts it in the bucket's site/ (CloudFront's default
// origin, template.yaml), built from the repository's own sources and written into --out with a list of what each
// file is (`site.json`: the path it is served at, the file it is where that is another name, its type and how long
// it is kept), which `scripts/deploy/hosted_aws.py site` uploads:
//
//   * the project's site, the docs site's static export (apps/docs, built for this stage's origin: --docs), which is
//     what the service shows a browser signed in to no one: its homepage (`landing.html`, which CloudFront shows at
//     /), its documentation, its Shop, its guide to connecting an agent (`install`) and the software's own notices,
//     each page at its address with no `.html`; every page as Markdown and the files agents read (`llms.txt`,
//     `robots.txt`, `sitemap.xml`); the one-line installer (`install.sh`, `install.ps1`, `install.py`), plain text
//     kept five minutes; its scripts and styles (`_next/static/`), its pictures and the logo's files (`brand/`); the
//     page shown where nothing is (`404.html`) and its redirects (`redirects.json`), both the function's to answer
//     with (cad_fun/function.py). Each page carries a content security policy of its own, which allows its inline
//     scripts by their hashes and no other;
//   * the service's own pages, in the site's header and footer (site/pages/page.ts), each with a content security
//     policy that allows its one stylesheet, by its hash, and no script: the terms (`terms`), the
//     privacy policy (`privacy`), the rules (`acceptable-use`), the report form (`report`, which the function serves
//     at /report, filling it in) and its answer (`report-sent`), from their own text (site/legal/, site/pages/); and
//     the guide to connecting an agent as JSON (`site/connect.json`, site/render.mjs), which the viewer's home shows:
//     the one the site's homepage is drawn from, naming this stage's origin (its MCP server at `<origin>/mcp`, and
//     the command that signs a computer in to it);
//   * the viewer's page, the computer's own (apps/web's build): its `index.html`, which the function serves at /home
//     and /p/<id> (cad_fun/page.py), and its files (`assets/`);
//   * the CAD app's page the MCP server mounts (apps/mcp's build: `mcp/shell.html`, `mcp/app.js`).
//
// A file named by its content is kept for good; the pictures a day; the installer five minutes; a page, and anything
// else that keeps its name across deploys, is asked again each time (`no-cache`: a browser and CloudFront revalidate
// it). Source maps stay behind. Two sources never write one path: the build fails, naming it.
//
// With --only docs the project's site alone is written and listed (the first of the four): what a deploy of the docs
// site puts, the service's own pages and the viewer's staying as the service's deploy left them.
//
//   node apps/hosted/site.mjs --origin https://<host> --out DIR [--docs apps/docs/out] [--viewer apps/web/dist]
//     [--app apps/mcp/dist] [--only docs]

import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, extname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { load, renderSite } from "./site/render.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const PAGES = resolve(here, "site", "pages");

/** A file named by its content, kept for good; anything else is revalidated each time it is asked for. */
export const FOR_GOOD = "public, max-age=31536000, immutable";
export const A_DAY = "public, max-age=86400";
/** The one-line installer: kept five minutes, so a release reaches everyone soon after it deploys. */
export const FIVE_MINUTES = "public, max-age=300";
export const AGAIN = "no-cache";
const HASHED = /(?:^|[/.-])[0-9a-f]{16}\.(?:css|js|wasm)$|^assets\/.+-[A-Za-z0-9_-]{8}\.[a-z0-9]+$|^_next\/static\//;
/** The one-line installer and the program it downloads from beside itself, which answer at these paths for good
 * (at the project's earlier addresses too: template.yaml's SiteRequest). */
export const INSTALLER = ["install.sh", "install.ps1", "install.py"];
const PICTURES = /\.(?:svg|png|ico|webp|jpg|jpeg|gif|mp4|glb)$/;

const HTML = "text/html; charset=utf-8";
const TEXT = "text/plain; charset=utf-8";
const TYPES = {
  ".html": HTML, ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
  ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".mp4": "video/mp4",
  ".glb": "model/gltf-binary", ".wasm": "application/wasm", ".txt": TEXT, ".md": "text/markdown; charset=utf-8",
  ".xml": "application/xml", ".hdr": "application/octet-stream", ".woff2": "font/woff2",
  // The installer is read, by `irm` as a string and by a browser as text: never run where it lands.
  ".sh": TEXT, ".ps1": TEXT, ".py": TEXT,
};

/** What a file is: its type by its name's ending. */
export function typeOf(file) {
  return TYPES[extname(file)] ?? "application/octet-stream";
}

/** How long a served path is kept. */
export function keptFor(path) {
  return HASHED.test(path) ? FOR_GOOD : INSTALLER.includes(path) ? FIVE_MINUTES : PICTURES.test(path) ? A_DAY : AGAIN;
}

/** Where a file of the docs site's export is served: its homepage as `landing.html` (the viewer's page is the
 * site's `index.html`), any other page at its address with no `.html`, and every other file at its own. */
export function servedAt(file) {
  if (file === "index.html") return "landing.html";
  return file.endsWith(".html") && file !== "404.html" ? file.slice(0, -".html".length) : file;
}

const SCRIPT = /<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi;

/** A page of the docs site's export with its content security policy, a `<meta>` first in its head: its own
 * origin's files, WebAssembly (its mesh decoder), and each inline script of the page by its SHA-256 (a script with a
 * source, or one that is data, is allowed by nothing of its own): never `'unsafe-inline'`. What a header alone can
 * say (never framed) is CloudFront's to add (template.yaml's SitePagesHeaders). */
export function withPolicy(html) {
  // A script queued for next/script is added to the page by a chunk once it loads, and is then refused: no hash here
  // is of it. Such a page is not built, so a theme, or anything else, is never silently lost to the policy.
  if (/__next_s\b[^<]*\.push\(\[\s*0\s*,\s*\{[^<]*"(?:children|dangerouslySetInnerHTML)"/.test(html)) {
    throw new Error("A page of the docs site's export queues an inline script (next/script), which its content "
      + "security policy would refuse: write it as a <script> of the page itself.");
  }
  const hashes = [];
  for (const [, attributes, text] of html.matchAll(SCRIPT)) {
    if (/\bsrc\s*=/i.test(attributes) || /\btype\s*=\s*["']?application\/(?:ld\+)?json/i.test(attributes) || !text) continue;
    const hash = `'sha256-${createHash("sha256").update(text).digest("base64")}'`;
    if (!hashes.includes(hash)) hashes.push(hash);
  }
  const policy = ["default-src 'self'", `script-src ${["'self'", "'wasm-unsafe-eval'", ...hashes].join(" ")}`,
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob:", "font-src 'self' data:",
    "connect-src 'self' data: blob:", "worker-src 'self' blob:", "object-src 'none'", "base-uri 'self'",
    "form-action 'self'"].join("; ");
  const at = html.indexOf("<head>");
  if (at === -1) throw new Error("A page of the docs site's export has no <head> to carry its policy.");
  const put = at + "<head>".length;
  return `${html.slice(0, put)}<meta http-equiv="Content-Security-Policy" content="${policy}"/>${html.slice(put)}`;
}

/** The service's own pages' frame and texts (site/pages/). */
function pages() {
  const loaded = new Map();
  return { legal: load(join(PAGES, "legal.ts"), loaded), rules: load(join(PAGES, "rules.ts"), loaded),
    report: load(join(PAGES, "report.ts"), loaded), frame: load(join(PAGES, "page.ts"), loaded) };
}

/** A page of the service's own with its one stylesheet named in its policy: by its SHA-256, in place of any inline
 * style at all, so the style in its head applies and no other (`frame`: pages/page.ts, whose `page` wrote it). */
export function withStyleNamed(html, frame) {
  const style = /<style>([\s\S]*?)<\/style>/.exec(html);
  const [before, after, more] = html.split(frame.escape(frame.POLICY));
  if (!style || after === undefined || more !== undefined) throw new Error("A page of the service's own does not carry the frame's policy and its one style.");
  const named = frame.policy(`'sha256-${createHash("sha256").update(style[1]).digest("base64")}'`);
  return `${before}${frame.escape(named)}${after}`;
}

const walk = (folder) => readdirSync(folder).flatMap((name) => {
  const path = join(folder, name);
  return statSync(path).isDirectory() ? walk(path) : [path];
});

/**
 * The site, written into `out`, and its list: `[{path, file?, type, cache}]`, each a served path (the bucket's key
 * below site/) and, where it is another name, the file of `out` it is (a page at an address with no `.html`).
 * `origin` is the stage's own (`https://<host>`), which the pages name: `docs`, the docs site's export, must have
 * been built for it. With `only: "docs"`, the project's site alone, and neither `viewer` nor `app` is read.
 */
export async function buildSite({ origin, out, viewer, app, docs, only }) {
  if (!/^https:\/\/[^/]+$/.test(origin)) throw new Error(`${origin} is no origin: https://<host>, with no path`);
  if (only !== undefined && only !== "docs") throw new Error(`--only takes docs, not ${only}`);
  const whole = only !== "docs";
  for (const [built, how] of [...(whole ? [[join(viewer, "index.html"), "npm run build:web"],
    [join(app, "shell.html"), "npm run build:mcp"], [join(app, "app.js"), "npm run build:mcp"]] : []),
    [join(docs, "index.html"), `NEXT_PUBLIC_SITE_URL=${origin} npm run build:docs`]]) {
    if (!existsSync(built)) throw new Error(`${built} is not built: run \`${how}\` at the repository root first`);
  }
  // The docs site names its own origin in what it writes (its sitemap, its Markdown, the guide's MCP server).
  const sitemap = /^Sitemap: (https:\/\/[^/\s]+)\//m.exec(existsSync(join(docs, "robots.txt")) ? readFileSync(join(docs, "robots.txt"), "utf8") : "");
  if (sitemap?.[1] !== origin) {
    throw new Error(`${docs} was built for ${sitemap?.[1] ?? "no origin"}, and the site is for ${origin}: build it again `
      + `(\`NEXT_PUBLIC_SITE_URL=${origin} npm run build:docs\`)`);
  }
  rmSync(out, { recursive: true, force: true });
  mkdirSync(out, { recursive: true });
  const listed = new Map();
  const files = new Set();
  const add = (path, file, type) => {
    if (listed.has(path) || files.has(file)) throw new Error(`Two of the site's sources write ${listed.has(path) ? path : file}.`);
    files.add(file);
    mkdirSync(dirname(join(out, file)), { recursive: true });
    listed.set(path, { path, ...(file === path ? {} : { file }), type, cache: keptFor(path) });
    return join(out, file);
  };
  const write = (path, data, file = path) => writeFileSync(add(path, file, typeOf(file)), data);
  const copy = (from, path, file = path) => copyFileSync(from, add(path, file, typeOf(file)));

  // The project's site: the docs site's export, each page with its policy.
  for (const from of walk(docs)) {
    const file = relative(docs, from).split("\\").join("/");
    const path = servedAt(file);
    // A page's file keeps its `.html` here, where a folder of the export has its address's name (docs, docs/).
    const kept = path === "landing.html" ? path : file;
    if (file.endsWith(".html")) write(path, withPolicy(readFileSync(from, "utf8")), kept);
    else copy(from, path, kept);
  }

  if (whole) {
    // The service's own pages, in the site's frame; the report form's marks are the function's to fill in
    // (cad_fun/reports.py). And the guide the viewer's home shows, naming this stage.
    const { legal, rules, report, frame } = pages();
    for (const [path, made] of [["terms", legal.termsPage()], ["privacy", legal.privacyPage()],
      ["acceptable-use", rules.rulesPage()], ["report", report.reportPage()], ["report-sent", report.reportSentPage()]]) {
      write(path, withStyleNamed(await made.text(), frame), `${path}.html`);
    }
    write("site/connect.json", renderSite({ origin }).connect);

    // The viewer's page and its files, as its build made them; its maps stay behind.
    for (const from of walk(viewer)) {
      if (from.endsWith(".map")) continue;
      copy(from, relative(viewer, from).split("\\").join("/"));
    }
    // The CAD app's page, which the MCP server reads from the bucket (never served at its path to a browser's use).
    copy(join(app, "shell.html"), "mcp/shell.html");
    copy(join(app, "app.js"), "mcp/app.js");
  }

  const list = [...listed.values()].sort((a, b) => (a.path < b.path ? -1 : 1));
  writeFileSync(join(out, "site.json"), `${JSON.stringify(list, null, 1)}\n`);
  return list;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = resolve(here, "..", "..");
  const { values } = parseArgs({ options: {
    origin: { type: "string" }, out: { type: "string" },
    docs: { type: "string", default: join(root, "apps", "docs", "out") },
    viewer: { type: "string", default: join(root, "apps", "web", "dist") },
    app: { type: "string", default: join(root, "apps", "mcp", "dist") },
    only: { type: "string" },
  } });
  if (!values.origin || !values.out) {
    console.error("usage: node apps/hosted/site.mjs --origin https://<host> --out DIR [--docs DIR] [--viewer DIR] [--app DIR] [--only docs]");
    process.exit(2);
  }
  try {
    const listed = await buildSite({ origin: values.origin.replace(/\/+$/, ""), out: resolve(values.out),
      docs: resolve(values.docs), viewer: resolve(values.viewer), app: resolve(values.app), only: values.only });
    console.log(`${listed.length} files in ${resolve(values.out)}`);
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    process.exit(1);
  }
}
