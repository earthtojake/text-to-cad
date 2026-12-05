#!/usr/bin/env node
// What the experimental in-browser build costs, measured through the real viewer page in headless Chromium: a share's
// page opened with `?browser-build`, its Params tab, one parameter set by typing a value and Enter, and the time from
// that Enter to the preview drawn -- first (the kernel downloaded and started), then warm, each a value not tried
// before -- with the bytes fetched, the page's JS heap, the kernel's WebAssembly memory and the renderer's memory. Or
// the same changes on an engine's page (`--engine`), its own preview (`POST /api/documents/<id>/preview`).
//
//   node scripts/bench/browser-build/measure.mjs --url URL --param NAME --values A,B,C,... [--warm-cache] [--out FILE]
//
// --url         a share's view link (the page adds `?browser-build`), or with --engine a model's page on an engine
//               (its token in the address)
// --engine      the page's own engine previews (no flag added)
// --param       the parameter changed; --values the values set one after another (the first is the cold change)
// --warm-cache  open the page twice in one browser profile, measuring the second (a refresh): the kernel's files from
//               the browser's caches; --no-http-cache keeps them from its HTTP cache, leaving the page's Cache Storage
// --out         write the result as JSON there too
// Run one at a time: a heavy model's kernel holds gigabytes.
import fs from "node:fs";
import os from "node:os";
import { createRequire } from "node:module";
import path from "node:path";
import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const { chromium } = createRequire(path.join(ROOT, "package.json"))("playwright");
const { values: options } = parseArgs({ options: { url: { type: "string" }, param: { type: "string" }, values: { type: "string" },
  engine: { type: "boolean", default: false }, "warm-cache": { type: "boolean", default: false },
  "no-http-cache": { type: "boolean", default: false }, out: { type: "string" },
  timeout: { type: "string", default: "900" } } });
if (!options.url || !options.param || !options.values) {
  console.error("usage: measure.mjs --url URL --param NAME --values A,B,... [--engine] [--warm-cache] [--out FILE]");
  process.exit(2);
}
const values = options.values.split(",").map(Number);
const TIMEOUT = Number(options.timeout) * 1000;

// Each assignment of the page's drawn document (`publishXbfLoad`) timed, and the frame after it: the picture.
const INIT = () => {
  globalThis.__cadgenPerf = true;
  let held;
  globalThis.__loads = [];
  Object.defineProperty(globalThis, "__cadXbfLoad", { configurable: true, get: () => held, set(value) {
    held = value;
    const entry = { at: performance.now(), version: value?.version, preview: value?.preview === true };
    globalThis.__loads.push(entry);
    requestAnimationFrame(() => requestAnimationFrame(() => { entry.frame = performance.now(); }));
  } });
  // The change's moment: the first edit of the field (the tab asks as soon as a draft moves) or the Enter.
  const changed = () => { globalThis.__enterAt ??= performance.now(); };
  document.addEventListener("input", changed, true);
  document.addEventListener("keydown", (event) => { if (event.key === "Enter") changed(); }, true);
};

const rssOf = (pid) => {
  try {
    const status = fs.readFileSync(`/proc/${pid}/status`, "utf8");
    const kb = (key) => Number((status.match(new RegExp(`${key}:\\s+(\\d+)`)) || [])[1] || 0);
    return { rss: kb("VmRSS") * 1024, peak: kb("VmHWM") * 1024 };
  } catch { return { rss: 0, peak: 0 }; }
};
/** The browser's renderer processes (each a child whose command line says it is one), with their memory. */
function renderers(browserPid) {
  const found = [];
  const walk = (pid) => {
    let children = [];
    try { children = fs.readFileSync(`/proc/${pid}/task/${pid}/children`, "utf8").trim().split(/\s+/).filter(Boolean); } catch { /* gone */ }
    for (const child of children) {
      let command = "";
      try { command = fs.readFileSync(`/proc/${child}/cmdline`, "utf8"); } catch { /* gone */ }
      if (command.includes("--type=renderer")) found.push({ pid: Number(child), ...rssOf(child) });
      walk(child);
    }
  };
  walk(browserPid);
  return found;
}

// CHROMIUM: a browser of its own (the one Playwright installed, else).
const launch = { headless: true, ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}),
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
    // --no-http-cache: a browser whose HTTP cache keeps none of the kernel's files (a proxy's headers that forbid it),
    // so a refresh finds them in the page's Cache Storage alone.
    ...(options["no-http-cache"] ? ["--disk-cache-size=1"] : [])] };
const sized = { viewport: { width: 1400, height: 900 }, deviceScaleFactor: 1 };
// The browser is this process's child: its renderers are found under this process.
const browserPid = process.pid;
// A warm cache is a profile's disk cache (a context of its own keeps a small one in memory, which drops the kernel's
// large files): a profile made for the run, and removed after it.
const profile = options["warm-cache"] ? fs.mkdtempSync(path.join(os.tmpdir(), "browser-build-profile-")) : null;
const browser = profile ? null : await chromium.launch(launch);
const context = profile ? await chromium.launchPersistentContext(profile, { ...launch, ...sized }) : await browser.newContext(sized);
await context.addInitScript(INIT);
const address = options.engine ? options.url : `${options.url}${options.url.includes("?") ? "&" : "?"}browser-build`;

async function openPage() {
  const page = await context.newPage();
  const fetched = { bytes: 0, cached: 0, requests: 0 };
  page.on("requestfinished", async (request) => {
    try {
      const sizes = await request.sizes();
      const response = await request.response();
      fetched.requests += 1;
      if (response?.fromServiceWorker?.() || (await response?.headerValue("x-from-cache"))) fetched.cached += 1;
      fetched.bytes += sizes.responseBodySize + sizes.responseHeadersSize;
    } catch { /* gone */ }
  });
  page.on("console", (message) => { if (message.type() === "error") console.error(`  page: ${message.text().slice(0, 300)}`); });
  page.on("pageerror", (error) => console.error(`  page error: ${error.message}`));
  const cdp = await context.newCDPSession(page);
  await cdp.send("Performance.enable");
  const opened = Date.now();
  await page.goto(address, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => typeof globalThis.__cadXbfLoad?.version === "string", null, { timeout: TIMEOUT });
  const openMs = Date.now() - opened;
  console.error(`  opened in ${openMs} ms`);
  await page.getByRole("tab", { name: "Params" }).or(page.getByRole("button", { name: "Params" })).first().click();
  const row = page.locator(`[data-parameter="${options.param}"]`);
  await row.waitFor({ timeout: TIMEOUT });
  return { page, cdp, row, fetched, openMs };
}

async function change(page, parameter, value) {
  const before = await page.evaluate(() => { globalThis.__enterAt = null; return globalThis.__loads.length; });
  const field = parameter.locator('input:not([type="range"])').first();
  await field.fill(String(value));
  await field.press("Enter");
  const drawn = await page.waitForFunction((count) => {
    const load = globalThis.__loads.slice(count).find((entry) => entry.preview && entry.frame);
    const refused = document.querySelector("[data-parameters-status]")?.getAttribute("data-parameters-status-reason");
    const build = globalThis.__cadBrowserBuild;
    const failed = build?.state === "failed" || (build?.previews?.at(-1)?.report && build.previews.at(-1).report.ok === false);
    return load ? { load } : failed ? { refused: refused || "failed", report: build?.previews?.at(-1)?.report } : null;
  }, before, { timeout: TIMEOUT, polling: 50 }).then((handle) => handle.jsonValue());
  const [enterAt, asked, build] = await page.evaluate(() => [globalThis.__enterAt,
    // The engine's preview request, by the page's own clock (resource timing).
    JSON.parse(JSON.stringify(performance.getEntriesByType("resource").filter((entry) => /\/preview$/.test(new URL(entry.name).pathname)).at(-1) ?? null)),
    globalThis.__cadBrowserBuild
    ? JSON.parse(JSON.stringify({ started: globalThis.__cadBrowserBuild.started, preview: globalThis.__cadBrowserBuild.previews.at(-1) })) : null]);
  if (!drawn.load) return { value, refused: drawn.refused, report: drawn.report };
  const preview = build?.preview;
  const row = { value, totalMs: drawn.load.frame - enterAt };
  if (preview) {
    row.askMs = preview.askedAt - enterAt; // the page's own wait before it asks (its cadence, the Enter's event)
    row.kernelMs = preview.readyAt - preview.askedAt; // the kernel's start (cold), else nothing
    row.buildMs = preview.answeredAt - preview.readyAt; // the Worker's preview, there and back
    row.pythonMs = preview.report?.seconds * 1000; // cad's preview in Python alone
    row.timings = preview.report?.timings;
    row.memo = preview.report?.memo;
    row.readDrawMs = drawn.load.frame - preview.answeredAt; // the view core's read, meshing, the scene, two frames
    row.xbfBytes = preview.bytes;
    row.wasmHeapBytes = preview.heapBytes;
  } else if (asked && asked.startTime >= enterAt) {
    row.askMs = asked.startTime - enterAt;
    row.buildMs = asked.responseEnd - asked.startTime; // the engine's preview, request to answer
    row.readDrawMs = drawn.load.frame - asked.responseEnd; // the preview's file fetched, read, meshed, drawn
  }
  return row;
}

const median = (list) => { const sorted = [...list].sort((a, b) => a - b); const mid = sorted.length >> 1; return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2; };
const summary = (list) => list.length ? { median: +median(list).toFixed(0), min: +Math.min(...list).toFixed(0), max: +Math.max(...list).toFixed(0), n: list.length } : null;

let primed = null;
if (options["warm-cache"]) {
  // A first visit fills the cache (the kernel started once), then is closed.
  const first = await openPage();
  await change(first.page, first.row, values[0]);
  primed = { bytes: first.fetched.bytes };
  await first.page.close();
}
const { page, cdp, row, fetched, openMs } = await openPage();
const result = { address: options.url, mode: options.engine ? "engine" : "browser-build", cache: options["warm-cache"] ? "warm" : "cold", openMs, primed, changes: [] };
const before = { ...fetched };
for (const value of values) {
  const made = await change(page, row, value);
  if (result.changes.length === 0) made.fetchedBytes = fetched.bytes - before.bytes;
  result.changes.push(made);
  console.error(`  ${options.param}=${value}: ${made.refused ? `refused ${made.refused} ${JSON.stringify(made.report)?.slice(0, 600)}` : `${made.totalMs?.toFixed(0)} ms`}`);
  if (made.refused) break;
}
const metrics = Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map(({ name, value }) => [name, value]));
const build = await page.evaluate(() => globalThis.__cadBrowserBuild ? JSON.parse(JSON.stringify(globalThis.__cadBrowserBuild.started)) : null);
result.kernel = build;
result.memory = { jsHeapUsed: metrics.JSHeapUsedSize, jsHeapTotal: metrics.JSHeapTotalSize, renderers: browserPid ? renderers(browserPid) : [],
  wasmHeap: result.changes.at(-1)?.wasmHeapBytes ?? null };
result.fetched = { bytes: fetched.bytes, requests: fetched.requests };
const warm = result.changes.slice(1).filter((entry) => !entry.refused);
result.cold = result.changes[0];
result.warm = { total: summary(warm.map((entry) => entry.totalMs)), build: summary(warm.filter((e) => e.buildMs).map((entry) => entry.buildMs)),
  python: summary(warm.filter((e) => e.pythonMs).map((entry) => entry.pythonMs)), readDraw: summary(warm.filter((e) => e.readDrawMs).map((entry) => entry.readDrawMs)) };
console.log(JSON.stringify({ ...result, changes: undefined, coldTimings: result.cold }, null, 1));
if (options.out) fs.writeFileSync(options.out, JSON.stringify(result, null, 1));
await (browser ?? context).close();
if (profile) fs.rmSync(profile, { recursive: true, force: true });
