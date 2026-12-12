import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";

import { A_DAY, AGAIN, buildSite, FIVE_MINUTES, FOR_GOOD, INSTALLER, keptFor, servedAt, typeOf, withPolicy } from "./site.mjs";

test("a served path's type and how long it is kept: a file named by its content for good, the pictures a day, the installer five minutes, a page each time", () => {
  assert.equal(typeOf("docs/install.html"), "text/html; charset=utf-8");
  assert.equal(typeOf("assets/index-AbC_12-x.js"), "text/javascript; charset=utf-8");
  assert.equal(typeOf("site/connect.json"), "application/json");
  assert.equal(typeOf("docs/install.md"), "text/markdown; charset=utf-8");
  assert.equal(typeOf("llms.txt"), "text/plain; charset=utf-8");
  assert.equal(typeOf("sitemap.xml"), "application/xml");
  // The installer is plain text: `irm` hands PowerShell a string, and a browser shows the script.
  for (const path of INSTALLER) assert.equal(typeOf(path), "text/plain; charset=utf-8", path);
  for (const path of INSTALLER) assert.equal(keptFor(path), FIVE_MINUTES, path);
  assert.deepEqual(INSTALLER, ["install.sh", "install.ps1", "install.py"]);
  assert.equal(keptFor("assets/index-AbC_12-x.js"), FOR_GOOD);
  assert.equal(keptFor("_next/static/chunks/0b--1uug1_d19.js"), FOR_GOOD);
  assert.equal(keptFor("brand/logo-c.svg"), A_DAY);
  assert.equal(keptFor("favicon.ico"), A_DAY);
  assert.equal(keptFor("shop/printers/prusa-mk4s.webp"), A_DAY);
  for (const path of ["index.html", "landing.html", "install", "docs/install", "docs/install.md", "docs/install.txt", "llms.txt",
    "redirects.json", "404.html", "site/connect.json", "mcp/app.js"]) assert.equal(keptFor(path), AGAIN, path);
});

test("a page of the docs site is served at its address with no .html, its homepage as the landing page", () => {
  assert.equal(servedAt("index.html"), "landing.html");
  assert.equal(servedAt("docs.html"), "docs");
  assert.equal(servedAt("docs/migrations/0.11-to-0.12.html"), "docs/migrations/0.11-to-0.12");
  assert.equal(servedAt("404.html"), "404.html");
  for (const file of ["docs/install.md", "docs/install.txt", "install.sh", "_next/static/chunks/a.js", "index.txt"]) assert.equal(servedAt(file), file);
});

test("a page of the docs site carries its policy first in its head: its inline scripts by their hashes, and no other", () => {
  const inline = "self.__next_f.push([1,\"x\"])";
  const page = withPolicy(`<!DOCTYPE html><html lang="en"><head><meta charSet="utf-8"/><script src="/_next/static/a.js" async=""></script></head>`
    + `<body><script>${inline}</script><script type="application/ld+json">{"a":1}</script><script>${inline}</script></body></html>`);
  const [, policy] = /^<!DOCTYPE html><html lang="en"><head><meta http-equiv="Content-Security-Policy" content="([^"]+)"\/><meta charSet/.exec(page);
  const hash = createHash("sha256").update(inline).digest("base64");
  assert.equal(policy, `default-src 'self'; script-src 'self' 'wasm-unsafe-eval' 'sha256-${hash}'; style-src 'self' 'unsafe-inline'; `
    + "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' data: blob:; worker-src 'self' blob:; object-src 'none'; "
    + "base-uri 'self'; form-action 'self'");
  assert.ok(!policy.includes("'unsafe-inline' 'sha256") && !/script-src[^;]*unsafe-inline/.test(policy));
  assert.throws(() => withPolicy("<html><body></body></html>"), /no <head>/);
  // A script queued for next/script reaches the page from a chunk, where no hash of the page is of it: not built.
  assert.throws(() => withPolicy('<html><head></head><body><script>(self.__next_s=self.__next_s||[]).push([0,{"children":"go()","id":"x"}])</script></body></html>'),
    /queues an inline script/);
});

/** A stand-in for the three builds the site is made around: the docs site's export, the viewer's and the CAD app's. */
function builds(folder, origin) {
  const viewer = join(folder, "viewer"), app = join(folder, "app"), docs = join(folder, "docs");
  const put = (path, text = "") => {
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, text);
  };
  put(join(viewer, "index.html"), "<!doctype html><title>page</title>");
  put(join(viewer, "assets", "index-AbCdEf12.js"));
  put(join(viewer, "assets", "index-AbCdEf12.js.map"));
  put(join(app, "shell.html"), "<!doctype html>");
  put(join(app, "app.js"));
  const page = (title) => `<!DOCTYPE html><html><head><title>${title}</title></head><body><script>self.x=1</script></body></html>`;
  put(join(docs, "index.html"), page("home"));
  put(join(docs, "index.txt"), "rsc");
  put(join(docs, "404.html"), page("404"));
  put(join(docs, "docs.html"), page("docs"));
  put(join(docs, "docs.md"), "# Docs");
  put(join(docs, "docs", "install.html"), page("install guide"));
  put(join(docs, "docs", "install.md"), "# Install");
  put(join(docs, "docs", "install", "__next._tree.txt"), "rsc");
  put(join(docs, "install.html"), page("connect"));
  put(join(docs, "privacy-policy.html"), page("notice"));
  for (const name of ["install.sh", "install.ps1", "install.py", "llms.txt", "sitemap.xml", "favicon.ico", "favicon.png"]) put(join(docs, name), name);
  put(join(docs, "robots.txt"), `User-Agent: *\nAllow: /\n\nSitemap: ${origin}/sitemap.xml\n`);
  put(join(docs, "redirects.json"), "[]");
  put(join(docs, "_next", "static", "chunks", "a.js"));
  for (const name of ["logo-c.svg", "logo-texttocad.svg", "logo-texttocad-animated.svg"]) put(join(docs, "brand", name), "<svg/>");
  return { viewer, app, docs, out: join(folder, "out") };
}

test("the site of a stage: the project's site, the service's pages in its frame, the viewer's page and the CAD app's, each listed", async () => {
  const folder = mkdtempSync(join(tmpdir(), "cad-fun-site-"));
  try {
    const origin = "https://stage.example";
    const { viewer, app, docs, out } = builds(folder, origin);
    await assert.rejects(buildSite({ origin: "https://x.example/path", out, viewer, app, docs }), /no origin/);
    // The docs site names its origin in what it writes: one built for another is refused, naming how to build it.
    await assert.rejects(buildSite({ origin: "https://other.example", out, viewer, app, docs }),
      /was built for https:\/\/stage\.example, and the site is for https:\/\/other\.example.*NEXT_PUBLIC_SITE_URL=https:\/\/other\.example npm run build:docs/s);
    const listed = await buildSite({ origin, out, viewer, app, docs });
    const by = new Map(listed.map((each) => [each.path, each]));
    for (const path of ["landing.html", "404.html", "docs", "docs.md", "docs/install", "docs/install.md", "docs/install/__next._tree.txt",
      "install", "privacy-policy", "index.txt", "llms.txt", "robots.txt", "sitemap.xml", "redirects.json", "favicon.ico",
      "_next/static/chunks/a.js", "install.sh", "install.ps1", "install.py", "terms", "privacy", "acceptable-use", "report",
      "report-sent", "site/connect.json", "index.html", "assets/index-AbCdEf12.js", "mcp/shell.html", "mcp/app.js"]) assert.ok(by.has(path), path);
    assert.deepEqual(JSON.parse(readFileSync(join(out, "site.json"), "utf8")), listed);
    assert.ok(![...by.keys()].some((path) => path.endsWith(".map")), "the maps stay behind");
    // A page at an address with no `.html` is a file that keeps it, and is a page; every file listed is there.
    assert.deepEqual(by.get("docs"), { path: "docs", file: "docs.html", type: "text/html; charset=utf-8", cache: AGAIN });
    assert.deepEqual(by.get("terms"), { path: "terms", file: "terms.html", type: "text/html; charset=utf-8", cache: AGAIN });
    assert.deepEqual(by.get("landing.html"), { path: "landing.html", type: "text/html; charset=utf-8", cache: AGAIN });
    assert.deepEqual(by.get("install.sh"), { path: "install.sh", type: "text/plain; charset=utf-8", cache: FIVE_MINUTES });
    const read = (path) => readFileSync(join(out, by.get(path).file ?? path), "utf8");
    for (const { path } of listed) read(path);
    // The viewer's page is the site's index.html, as its build made it; the docs site's homepage is the landing page.
    assert.equal(read("index.html"), "<!doctype html><title>page</title>");
    assert.match(read("landing.html"), /^<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'wasm-unsafe-eval' 'sha256-[^']+';[^"]+"\/><title>home<\/title>/);
    for (const path of ["docs", "docs/install", "install", "404.html"]) assert.match(read(path), /<head><meta http-equiv="Content-Security-Policy"/, path);
    // The logo the viewer's Get started and the service's pages name is the site's own file.
    const started = readFileSync(join(import.meta.dirname, "..", "web", "src", "GetStarted.tsx"), "utf8");
    const pictures = [...started.matchAll(/(?:src|srcSet)="\/(brand\/[^"]+)"/g)].map((found) => found[1]);
    assert.deepEqual(pictures.sort(), ["brand/logo-texttocad-animated.svg", "brand/logo-texttocad.svg"]);
    for (const path of [...pictures, "brand/logo-c.svg", "favicon.png"]) assert.ok(by.has(path), path);
    // The guide the viewer's home shows names this stage.
    assert.match(read("site/connect.json"), /https:\/\/stage\.example\/mcp/);
    // The service's pages wear the site's header and footer and carry their policy themselves: no script, and the one
    // stylesheet in their head, by its hash, so no other style applies. Their text is marked so a proxy that rewrites
    // the addresses of the pages it passes leaves it alone (it would add a script, which the policy refuses).
    for (const path of ["terms", "privacy", "acceptable-use", "report", "report-sent"]) {
      const page = read(path).replace(/&#39;/g, "'");
      const styles = [...page.matchAll(/<style>([\s\S]*?)<\/style>/g)];
      assert.equal(styles.length, 1, path);
      const hash = createHash("sha256").update(styles[0][1]).digest("base64");
      assert.ok(page.includes(`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-${hash}'; img-src 'self'; base-uri 'none'; form-action 'self'">`), path);
      assert.doesNotMatch(page, /unsafe-inline|\sstyle=/, path);
      assert.match(page, /<!--email_off--><main class="site-main site-text">[\s\S]*<\/main><!--\/email_off-->/, path);
      assert.ok(!page.slice(0, page.indexOf("<!--email_off-->")).includes("@cad.fun") && !page.slice(page.indexOf("<!--/email_off-->")).includes("@cad.fun"), path);
      assert.ok(page.includes('<a class="site-home" href="/" aria-label="text-to-cad home"><img class="site-mark" src="/brand/logo-c.svg"'), path);
      for (const link of ['<a class="site-link" href="/shop">Shop</a>', '<a class="site-link" href="/docs">Docs</a>', '<a href="/terms">Terms</a>',
        '<a href="/privacy-policy">Software privacy notice</a>']) assert.ok(page.includes(link), `${path}: ${link}`);
      assert.doesNotMatch(page, /<script|cadfun/i, path);
    }
    // The service's terms and privacy policy say first what they cover, and where the software's own documents are.
    assert.match(read("terms"), /<strong>What these Terms cover\.<\/strong> These Terms cover the cad\.fun service and this website\./);
    assert.match(read("privacy"), /<strong>What this Privacy Policy covers\.<\/strong>.*href="\/privacy-policy"/s);
    // The report form holds every mark the function fills in (cad_fun/reports.py's MARKS), and its answer is a page.
    const form = read("report");
    const reasons = [...form.matchAll(/name="reason" value="([a-z]+)"/g)].map((found) => found[1]);
    assert.deepEqual(reasons, ["illegal", "copyright", "malware", "harassment", "csam", "other"]);
    for (const mark of ["{{notice}}", "{{link}}", "{{words}}", "{{address}}", ...reasons.map((key) => `{{reason:${key}}}`)]) {
      assert.ok(form.includes(mark), mark);
    }
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("the project's site alone: what a deploy of the docs site puts, with no viewer built", async () => {
  const folder = mkdtempSync(join(tmpdir(), "cad-fun-site-"));
  try {
    const origin = "https://stage.example";
    const { docs, out } = builds(folder, origin);
    const nowhere = join(folder, "nowhere");
    await assert.rejects(buildSite({ origin, out, viewer: nowhere, app: nowhere, docs, only: "viewer" }), /--only takes docs/);
    const listed = await buildSite({ origin, out, viewer: nowhere, app: nowhere, docs, only: "docs" });
    const paths = listed.map((each) => each.path);
    for (const path of ["landing.html", "404.html", "docs", "docs/install.md", "install", "install.sh", "redirects.json",
      "_next/static/chunks/a.js", "brand/logo-c.svg"]) assert.ok(paths.includes(path), path);
    // Nothing of the service's own or the viewer's: those stay as the service's deploy left them.
    for (const path of ["index.html", "terms", "privacy", "report", "site/connect.json", "mcp/app.js"]) assert.ok(!paths.includes(path), path);
    assert.ok(!paths.some((path) => path.startsWith("assets/")));
    assert.deepEqual(JSON.parse(readFileSync(join(out, "site.json"), "utf8")), listed);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("two sources never write one path: the build fails, naming it", async () => {
  const folder = mkdtempSync(join(tmpdir(), "cad-fun-site-"));
  try {
    const origin = "https://stage.example";
    const { viewer, app, docs, out } = builds(folder, origin);
    writeFileSync(join(docs, "terms.html"), "<html><head></head></html>");
    await assert.rejects(buildSite({ origin, out, viewer, app, docs }), /Two of the site's sources write terms\./);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
