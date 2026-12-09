import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { A_DAY, AGAIN, buildSite, FOR_GOOD, keptFor, typeOf } from "./site.mjs";

test("a served path's type and how long it is kept: a file named by its content for good, the pictures a day, a page each time", () => {
  assert.equal(typeOf("install"), "text/html; charset=utf-8", "a front page's clean address is a page");
  assert.equal(typeOf("assets/index-AbC_12-x.js"), "text/javascript; charset=utf-8");
  assert.equal(typeOf("site/connect.json"), "application/json");
  assert.equal(keptFor("assets/index-AbC_12-x.js"), FOR_GOOD);
  assert.equal(keptFor("site/cad-fun.0123456789abcdef.css"), FOR_GOOD);
  assert.equal(keptFor("brand/favicon.svg"), A_DAY);
  assert.equal(keptFor("favicon.ico"), A_DAY);
  for (const path of ["index.html", "landing.html", "install", "site/connect.json", "mcp/app.js"]) assert.equal(keptFor(path), AGAIN, path);
});

test("the site of a stage: its front pages naming its origin, the viewer's page and the CAD app's, each listed", async () => {
  const folder = mkdtempSync(join(tmpdir(), "cad-fun-site-"));
  try {
    const viewer = join(folder, "viewer"), app = join(folder, "app"), out = join(folder, "out");
    mkdirSync(join(viewer, "assets"), { recursive: true });
    mkdirSync(app, { recursive: true });
    writeFileSync(join(viewer, "index.html"), "<!doctype html><title>page</title>");
    writeFileSync(join(viewer, "assets", "index-AbCdEf12.js"), "");
    writeFileSync(join(viewer, "assets", "index-AbCdEf12.js.map"), "");
    writeFileSync(join(app, "shell.html"), "<!doctype html>");
    writeFileSync(join(app, "app.js"), "");
    await assert.rejects(buildSite({ origin: "https://x.example/path", out, viewer, app }), /no origin/);
    const listed = await buildSite({ origin: "https://stage.example", out, viewer, app });
    const paths = listed.map(each => each.path);
    for (const path of ["landing.html", "install", "terms", "privacy", "acceptable-use", "site/connect.json", "favicon.ico",
      "index.html", "assets/index-AbCdEf12.js", "mcp/shell.html", "mcp/app.js"]) assert.ok(paths.includes(path), path);
    // The project's logo, which the viewer's Get started shows: the pictures its page names are the site's files.
    const started = readFileSync(join(import.meta.dirname, "..", "web", "src", "GetStarted.tsx"), "utf8");
    const pictures = [...started.matchAll(/(?:src|srcSet)="\/(brand\/[^"]+)"/g)].map((found) => found[1]);
    assert.deepEqual(pictures.sort(), ["brand/logo-texttocad-animated.svg", "brand/logo-texttocad.svg"]);
    for (const path of pictures) assert.ok(paths.includes(path), path);
    assert.ok(!paths.some(path => path.endsWith(".map")), "the maps stay behind");
    assert.deepEqual(JSON.parse(readFileSync(join(out, "site.json"), "utf8")), listed);
    assert.match(readFileSync(join(out, "site", "connect.json"), "utf8"), /https:\/\/stage\.example\/mcp/);
    assert.match(readFileSync(join(out, "install"), "utf8"), /https:\/\/stage\.example\/mcp/);
    // The report form holds every mark the function fills in (cad_fun/reports.py's MARKS), and its answer is a page.
    const form = readFileSync(join(out, "report"), "utf8");
    const reasons = [...form.matchAll(/name="reason" value="([a-z]+)"/g)].map((found) => found[1]);
    assert.deepEqual(reasons, ["illegal", "copyright", "malware", "harassment", "csam", "other"]);
    for (const mark of ["{{notice}}", "{{link}}", "{{words}}", "{{address}}", ...reasons.map((key) => `{{reason:${key}}}`)]) {
      assert.ok(form.includes(mark), mark);
    }
    assert.ok(paths.includes("report-sent"));
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
