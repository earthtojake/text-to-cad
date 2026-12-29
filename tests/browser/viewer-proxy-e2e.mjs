#!/usr/bin/env node
// A deployment's own proxy serves the Viewer under a sub-path (`CAD_VIEWER_URL`): the page's
// home, a STEP and an STL load through that one prefix, all of their requests stay under it,
// Copy link carries no token, and `local/link` issues no link. The engine, its temporary
// folders, the prefix proxy and the browser are owned by this file.

import fs from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const { chromium } = createRequire(path.join(REPO, "packages/core/package.json"))("playwright");

const PREFIX = "/cad-viewer";
const HOST = "cad.example.test";
const PUBLIC = `https://${HOST}${PREFIX}/`;

function pickPython() {
  if (process.env.VIEWER_PYTHON) return process.env.VIEWER_PYTHON;
  for (const relative of [".venv/Scripts/python.exe", ".venv/bin/python"]) {
    const candidate = path.join(REPO, relative);
    if (fs.existsSync(candidate)) return candidate;
  }
  return "python3";
}

function pickDist() {
  const candidates = [
    process.env.VIEWER_RUNTIME_DIR,
    process.env.CAD_VIEWER_DIST,
    path.join(REPO, "apps/web/dist"),
    path.join(REPO, "packages/cad/src/cad_server/_runtime/viewer"),
  ].filter(Boolean);
  const found = candidates.find(candidate => fs.existsSync(path.join(candidate, "index.html")));
  if (!found) throw new Error(`no built Viewer client found (looked in ${candidates.join(", ")})`);
  return path.resolve(found);
}

const PYTHON = pickPython();
const DIST = pickDist();
const cleanEnv = { ...process.env, PYTHONIOENCODING: "utf-8" };
for (const key of ["CAD_VIEWER_URL", "CAD_ENGINE_PORT", "CAD_ENGINE_STANDBY", "CAD_UPDATE_CHECK", "CAD_VIEWER_WARM", "CAD_MCP_PRESENTATION"]) {
  delete cleanEnv[key];
}

function run(args, env, input) {
  return new Promise((resolve, reject) => {
    const child = spawn(PYTHON, args, { cwd: REPO, env, stdio: ["pipe", "pipe", "pipe"] });
    let out = "";
    let err = "";
    child.stdout.on("data", chunk => { out += chunk; });
    child.stderr.on("data", chunk => { err += chunk; });
    child.on("error", reject);
    child.on("close", code => resolve({ code, out, err }));
    if (input === undefined) child.stdin.end();
    else child.stdin.end(input);
  });
}

const lastJson = text => JSON.parse(text.trim().split(/\r?\n/).filter(Boolean).at(-1));

const project = fs.mkdtempSync(path.join(tmpdir(), "cad-viewer-proxy-"));
const state = path.join(project, "state");
const env = {
  ...cleanEnv,
  CAD_ENGINE_DIR: path.join(project, "engine"),
  CAD_STATE_DIR: state,
  CAD_ENGINE_MESH: "inline",
  CAD_CACHE_DIR: path.join(project, "cache"),
  CAD_VIEWER_DIST: DIST,
  CAD_VIEWER_WARM: "0",
  CAD_UPDATE_CHECK: "0",
  CAD_ENGINE_STANDBY: "0",
  CAD_ENGINE_PORT: "0",
};
const failures = [];
let enginePort = 0;
let proxy;
let browser;
let proxyPort = 0;
const forwarded = [];
const token = () => fs.readFileSync(path.join(state, "engines", "token"), "utf8").trim();

try {
  // The engine is told its deployment address, as a container or remote IDE runs it.
  const started = await run(["-m", "cad_server.cli", "server", "start"], {
    ...env, CAD_VIEWER_URL: `https://${HOST}${PREFIX}`, BROWSER: "true",
  });
  if (started.code !== 0) throw new Error(`engine did not start: ${started.out.slice(-500)} ${started.err.slice(-500)}`);

  const launched = await run(["-m", "cad_server.viewer", "--json", "--dist", DIST], {
    ...env, CAD_VIEWER_URL: `https://${HOST}${PREFIX}`,
  });
  if (launched.code !== 0) throw new Error(`viewer launch failed: ${launched.out} ${launched.err}`);
  const launch = lastJson(launched.out);
  enginePort = Number(new URL(launch.apiUrl).port);
  if (launch.url !== PUBLIC) failures.push(`home launch URL is not the deployment URL: ${launch.url}`);
  if ("token" in launch) failures.push("launch JSON carries a token");

  // A real STEP (one cylinder, written by build123d) and an STL exported from it by the engine.
  const stepFile = path.join(project, "smoke.step");
  const generated = await run(["-", stepFile], env, [
    "import sys, build123d as bd",
    "part = bd.Pos(42, 0, 2) * bd.Cylinder(3, 14)",
    "bd.export_step(part, sys.argv[1])",
  ].join("\n") + "\n");
  if (generated.code !== 0 || !fs.existsSync(stepFile)) throw new Error(`STEP fixture failed: ${generated.err}`);
  const stlFile = path.join(project, "smoke.stl");
  const exported = await run(["-m", "cad_server.engine", "export", stepFile, stlFile], env);
  if (exported.code !== 0 || !fs.existsSync(stlFile)) throw new Error(`STL fixture failed: ${exported.out} ${exported.err}`);

  const docs = {};
  for (const [label, file] of [["step", stepFile], ["stl", stlFile]]) {
    const opened = await run(["-m", "cad_server.viewer", "--json", "--dist", DIST, file], {
      ...env, CAD_VIEWER_URL: `https://${HOST}${PREFIX}`,
    });
    if (opened.code !== 0) throw new Error(`${label} launch failed: ${opened.out} ${opened.err}`);
    const answer = lastJson(opened.out);
    docs[label] = { id: answer.documents[0].id, url: answer.url };
    if (answer.url !== `https://${HOST}${PREFIX}/${docs[label].id}`) failures.push(`${label} page is not under the deployment URL: ${answer.url}`);
  }

  // The deployment's proxy: serves only /cad-viewer/*, strips that prefix and supplies the
  // engine's loopback Host and Bearer token. It rewrites no bundle and no API path.
  proxy = http.createServer((request, response) => {
    const url = new URL(request.url, "http://engine.invalid");
    const pathname = url.pathname;
    if (!pathname.startsWith(`${PREFIX}/`) && pathname !== PREFIX) {
      response.writeHead(404, { "content-type": "text/plain" });
      response.end("outside the proxy mount");
      return;
    }
    const targetPath = pathname === PREFIX ? "/" : pathname.slice(PREFIX.length);
    forwarded.push({ method: request.method, original: pathname + url.search, target: targetPath + url.search });
    const headers = { ...request.headers, host: `127.0.0.1:${enginePort}`, authorization: `Bearer ${token()}` };
    delete headers["accept-encoding"];
    const upstream = http.request({ host: "127.0.0.1", port: enginePort, path: targetPath + url.search, method: request.method, headers }, answer => {
      response.writeHead(answer.statusCode || 502, answer.headers);
      answer.pipe(response);
    });
    upstream.on("error", error => { response.writeHead(502, { "content-type": "text/plain" }); response.end(String(error)); });
    request.pipe(upstream);
  });
  await new Promise(resolve => proxy.listen(0, "127.0.0.1", resolve));
  proxyPort = proxy.address().port;

  browser = await chromium.launch({
    headless: true,
    ...(process.env.PROXY_E2E_CHROMIUM ? { executablePath: process.env.PROXY_E2E_CHROMIUM } : {}),
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
  });
  const context = await browser.newContext({ viewport: { width: 1200, height: 800 }, locale: "en-US", permissions: ["clipboard-read", "clipboard-write"] });
  const page = await context.newPage();
  await page.addInitScript(() => {
    window.__cadModelBounds = () => {
      const stage = window.__cadStage?.();
      return stage?.bounds ? { min: stage.bounds.min, max: stage.bounds.max } : null;
    };
  });
  const pageErrors = [];
  const consoleErrors = [];
  const badResponses = [];
  const requested = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  page.on("console", message => { if (message.type() === "error") consoleErrors.push(message.text()); });
  page.on("request", request => requested.push({ method: request.method(), url: request.url() }));
  page.on("response", response => { if (response.status() >= 400) badResponses.push(`${response.status()} ${response.request().method()} ${response.url()}`); });
  // The browser resolves the deployment host to this proxy; every page request must stay under its prefix.
  await context.route(`https://${HOST}/**`, async route => {
    const request = route.request();
    const url = new URL(request.url());
    const headers = { ...request.headers() };
    delete headers.host;
    try {
      const response = await route.fetch({ url: `http://127.0.0.1:${proxyPort}${url.pathname}${url.search}`, headers });
      await route.fulfill({ response });
    } catch (error) {
      const text = String(error?.message || error);
      if (!/Request context disposed|Target page, context or browser has been closed|route already handled|Cannot find context/i.test(text)) {
        failures.push(`proxy error for ${request.method()} ${request.url()}: ${text}`);
      }
      await route.abort().catch(() => {});
    }
  });

  const errorCountAt = start => consoleErrors.slice(start);

  // ---- Home ----
  const homeStart = consoleErrors.length;
  await page.goto(PUBLIC, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.waitForSelector("[data-library-layout]", { timeout: 60_000 });
  const home = await page.evaluate(() => ({
    href: location.href,
    base: document.querySelector("base[href]")?.getAttribute("href") ?? null,
    body: document.body.innerText.slice(0, 400),
  }));
  console.log("home:", JSON.stringify(home));
  if (home.base !== `${PREFIX}/`) failures.push(`home <base> is ${home.base}`);
  if (home.href.includes("token=")) failures.push(`home address carries token: ${home.href}`);
  if (!/data-library-layout/.test(await page.content()) || !home.body.trim()) failures.push("home did not render its library");
  if (errorCountAt(homeStart).length) failures.push(`home console errors: ${errorCountAt(homeStart).join(" | ")}`);

  // The home's raw HTML carries the prefix's base and no token.
  const homeHtml = await (await fetch(`http://127.0.0.1:${proxyPort}${PREFIX}/`)).text();
  if (!/<base href="\/cad-viewer\/">/.test(homeHtml)) failures.push(`home HTML has no <base href="/cad-viewer/">`);
  const linkReply = await fetch(`http://127.0.0.1:${proxyPort}${PREFIX}/api/v1/local/link`, { headers: { Authorization: `Bearer ${token()}` } });
  const linkText = await linkReply.text();
  if (linkReply.status !== 200 || linkText.trim() !== "{}") failures.push(`local/link behind proxy returned ${linkReply.status} ${linkText}`);
  const outside = await fetch(`http://127.0.0.1:${proxyPort}/api/v1/server`);
  if (outside.status !== 404) failures.push(`proxy served outside its mount: ${outside.status}`);

  // ---- STEP ----
  const stepStart = consoleErrors.length;
  const stepUrl = docs.step.url;
  await page.goto(stepUrl, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
  const stepBounds = await page.waitForFunction(() => {
    const bounds = window.__cadModelBounds?.();
    return Array.isArray(bounds?.min) && Array.isArray(bounds?.max) && bounds.min.some((v, i) => bounds.max[i] - v > 0) ? bounds : false;
  }, null, { timeout: 120_000 }).then(h => h.jsonValue()).catch(() => null);
  await page.waitForTimeout(1_500);
  const stepHref = page.url();
  if (!stepBounds) failures.push("STEP did not reach the renderer with non-empty bounds");
  if (stepHref.includes("token=")) failures.push(`STEP address carries token: ${stepHref}`);
  if (errorCountAt(stepStart).length) failures.push(`STEP console errors: ${errorCountAt(stepStart).join(" | ")}`);

  // Copy link copies the bare deployment URL of this document, with no token.
  await page.locator('[data-testid="file-actions"]').click();
  await page.getByRole("menuitem", { name: "Copy link" }).click();
  await page.waitForTimeout(800);
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  if (copied !== stepUrl) failures.push(`Copy link is ${copied}, expected ${stepUrl}`);
  if (/token=|undefined|null/.test(copied)) failures.push(`Copy link carries a credential or an empty value: ${copied}`);

  // ---- STL ----
  const stlStart = consoleErrors.length;
  const stlUrl = docs.stl.url;
  requested.length = 0;
  await page.goto(stlUrl, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
  const stlBounds = await page.waitForFunction(() => {
    const bounds = window.__cadModelBounds?.();
    return Array.isArray(bounds?.min) && Array.isArray(bounds?.max) && bounds.min.some((v, i) => bounds.max[i] - v > 0) ? bounds : false;
  }, null, { timeout: 120_000 }).then(h => h.jsonValue()).catch(() => null);
  if (!stlBounds) failures.push("STL did not reach the renderer with non-empty bounds");
  if (page.url().includes("token=")) failures.push(`STL address carries token: ${page.url()}`);
  if (errorCountAt(stlStart).length) failures.push(`STL console errors: ${errorCountAt(stlStart).join(" | ")}`);
  const stlFiles = requested.filter(request => request.url.includes("/api/v1/local/files")).map(request => new URL(request.url).pathname);
  if (!stlFiles.some(pathname => pathname.startsWith(`${PREFIX}/api/v1/local/files`))) failures.push(`STL file was not fetched under the prefix: ${stlFiles.join(", ")}`);
  if (stlFiles.some(pathname => pathname.startsWith(`${PREFIX}${PREFIX}`))) failures.push(`STL file URL carries the prefix twice: ${stlFiles.join(", ")}`);

  // Every request the page made stayed on the deployment origin under its prefix.
  const outsidePrefix = requested.filter(request => !request.url.startsWith(`https://${HOST}${PREFIX}`) && !/^(blob|data):/.test(request.url));
  if (outsidePrefix.length) failures.push(`requests outside the deployment prefix: ${outsidePrefix.map(request => request.url).slice(0, 8).join(", ")}`);
  const bad = [...new Set(badResponses)];
  if (bad.length) failures.push(`HTTP >=400 responses: ${bad.slice(0, 10).join(" | ")}`);
  if (pageErrors.length) failures.push(`page errors: ${pageErrors.join(" | ")}`);
  if (forwarded.some(request => request.original.includes(`${PREFIX}${PREFIX}`))) failures.push("the proxy was asked for a doubled prefix");

  console.log(`viewer prefix proxy e2e: ${failures.length ? "FAIL" : "PASS"} (home, STEP, STL; ${forwarded.length} proxied requests)`);
} catch (error) {
  failures.push(`fatal: ${error.stack || error.message}`);
  console.error(error);
} finally {
  await browser?.close().catch(() => {});
  if (proxy) await new Promise(resolve => proxy.close(resolve));
  await run(["-m", "cad_server.engine", "stop"], env).catch(() => {});
  fs.rmSync(project, { recursive: true, force: true });
  if (failures.length) {
    for (const failure of failures) console.error(`  - ${failure}`);
    process.exit(1);
  }
}
