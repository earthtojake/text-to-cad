#!/usr/bin/env node
// Real-browser coverage for the bundled Viewer: every load path opens through the
// real backend and bundle, the camera holds across modes, and a saved revision re-fits a
// camera nobody has touched and keeps one the person took; and a model `cad share` shared opens, with no
// engine running, from the share service itself, run locally, under its content security policy: on
// screen, its .xbf read by the view core in the page, a face's facts, read-only parameters, its exports made
// in the page, nothing asked of an engine. CI runs all of it; there is no local-only set. Fixture and process lifecycle belong to
// scripts/test/test-viewer-browser.sh.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { randomBytes } from "node:crypto";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const { chromium } = createRequire(path.join(REPO, "packages/core/package.json"))("playwright");
const { PNG } = createRequire(path.join(REPO, "apps/web/package.json"))("pngjs");

function parseArgs(argv) {
  const args = { url: "", dir: "", out: "", only: "", share: "", shareAgain: "", shareBoard: "", shareSchematic: "", shareRobot: "", shareStep: "", shareDxf: "", names: "", python: "", bar: "", plate: "", prompt: "" };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--url") args.url = argv[++i] || "";
    else if (flag === "--dir") args.dir = argv[++i] || "";
    // What `cad share` printed, sharing the model and then sharing it again unchanged.
    else if (flag === "--share") args.share = argv[++i] || "";
    else if (flag === "--share-again") args.shareAgain = argv[++i] || "";
    else if (flag === "--share-board") args.shareBoard = argv[++i] || "";
    else if (flag === "--share-schematic") args.shareSchematic = argv[++i] || "";
    // A robot shared (the format gate's URDF, with its link mesh): its files alone, which the share's page resolves.
    else if (flag === "--share-robot") args.shareRobot = argv[++i] || "";
    // A STEP shared (the names gate's two-root one), and what the engine names each of the names gate's STEPs: its
    // root (`cad inspect`) and its GLB's (`cad export`).
    else if (flag === "--share-step") args.shareStep = argv[++i] || "";
    // A DXF shared (the format gate's): its file alone, which the share's page draws by the view core.
    else if (flag === "--share-dxf") args.shareDxf = argv[++i] || "";
    else if (flag === "--names") args.names = argv[++i] || "";
    // The interpreter that runs this checkout's `cad` (the runner's), for the references gate's `cad inspect`.
    else if (flag === "--python") args.python = argv[++i] || "";
    // The parameters gate's model, by its document id (`.params/bar.py`'s `bar.xbf`).
    else if (flag === "--bar") args.bar = argv[++i] || "";
    // The share fixture's model, by its document id, for the prompt gate on the engine's page; and the file the
    // prompt gate writes the prompt it copied to, for the share gate to compare the shared page's with.
    else if (flag === "--plate") args.plate = argv[++i] || "";
    else if (flag === "--prompt") args.prompt = argv[++i] || "";
    else if (flag === "--out") args.out = argv[++i] || "";
    // One gate at a time while working on it: --only camera.
    else if (flag === "--only") args.only = argv[++i] || "";
    else throw new Error(`unknown argument: ${flag}`);
  }
  return args;
}

const args = parseArgs(process.argv.slice(2));
const diagnosticDir = args.out || process.env.VIEWER_TEST_DIAGNOSTICS_DIR || "";
const root = path.resolve(args.dir || ".");
// One fixture per LOAD PATH: a mesh, a 2D drawing, a robot description, and the two
// documents the cad engine serves -- a STEP and an engine document (.xbf) -- read through
// the viewer and drawn by one renderer.
const fixtures = [
  // `tools` is the file's own tool strip; unavailable tools are hidden. A `threeD` view has the navbar's Display
  // button, Projection in its card, and Preview beside it (a drawing has neither); `sections` are the view's panel's tabs it must
  // have (what there is to read of the file, whatever the tool: a mesh's bodies, a drawing's layers).
  { format: "stl", file: "smoke.stl", parts: false, tools: ["Select", "Draw", "Clip"], sections: ["Model"], threeD: true },
  // A STEP: its own bytes, read by the view core in the page, drawn as an engine document is.
  { format: "step", file: "assembly.step", parts: true, kernel: true, tools: ["Select", "Draw", "Measure", "Clip"], sections: ["Model"], threeD: true },
  // A drawing is line work, not shaded surfaces: its outline covers a fraction of what a solid does. Its own bytes,
  // drawn by the view core in the page as a kernel document is read (`drawn`).
  { format: "dxf", file: "smoke.dxf", parts: false, drawn: true, tools: ["Select", "Draw", "Measure"], sections: ["Layers"], threeD: false, minCoverage: 0.003 },
  { format: "urdf", file: "smoke.urdf", parts: false, tools: ["Select", "Draw", "Measure", "Clip"], sections: ["Links"], threeD: true },
  // A cad engine document: its .xbf served by the engine, read by the view core in the page, and picked,
  // measured and laid out as a STEP's is, with a STEP's pick menus on Select's and Measure's chevrons.
  { format: "xbf", file: "smoke.xbf", parts: true, kernel: true,
    tools: ["Select", "Filter: everything", "Draw", "Measure", "Measure filter: everything", "Clip"], sections: ["Model"], threeD: true },
];
// Small enough that software WebGL and the PNG encode stay cheap on CI, large enough for the
// layout to be the desktop one.
const viewport = { width: 1024, height: 640 };
const viewerOrigin = args.url ? new URL(args.url).origin : "";
const latestReleaseApiUrl = "https://api.github.com/repos/earthtojake/text-to-cad/releases/latest";
const currentVersion = fs.readFileSync(path.join(REPO, "VERSION"), "utf8").trim();
const failures = [];
const results = [];
const cameraReadiness = new WeakMap();
let activeGate = "setup";

function fail(message) {
  throw new Error(message);
}

// The engine's page's gates read its server (`--url`) and the project it serves (`--dir`); the share gate what
// `cad share` printed (`--share`), its links on the share service.
if (!args.url && !args.share) fail("--url or --share is required; use the self-contained scripts/test runner");
if (args.url) {
  if (!args.dir || !path.isAbsolute(args.dir)) fail("--dir must name the absolute served test project");
  for (const fixture of fixtures) {
    if (!fs.existsSync(path.join(root, fixture.file))) fail(`missing test input ${fixture.file}`);
  }
}

// CI's Linux renders in software (SwiftShader); CAD_TEST_SWIFTSHADER=1 does so on a Mac too, and
// VIEWER_E2E_CPU_THROTTLE=N slows each page's CPU N times (CDP), to reproduce a slow runner locally.
const angle = process.platform === "darwin" && process.env.CAD_TEST_SWIFTSHADER !== "1" ? "metal" : "swiftshader";
const cpuThrottle = Number(process.env.VIEWER_E2E_CPU_THROTTLE || 0);
// VIEWER_E2E_PREVIEW_FRAME_MS=N draws a frame of N ms every frame while Preview is up, as a software
// GPU accumulating Render's samples on a slow runner does (CI's camera gate once took 46 s to settle there).
const previewFrameMs = Number(process.env.VIEWER_E2E_PREVIEW_FRAME_MS || 0);
const browserFlags = [`--use-angle=${angle}`, "--ignore-gpu-blocklist"];
if (angle === "swiftshader") browserFlags.push("--enable-unsafe-swiftshader");
console.log(`viewer browser e2e: Chromium ANGLE=${angle}${cpuThrottle > 1 ? `, CPU throttled ${cpuThrottle}x` : ""}`);
const browser = await chromium.launch({
  headless: true,
  args: browserFlags,
});

// Every request any page made for a plot (`<api>/plot`), by its gate: there must be none.
const plotAsked = [];

async function newPage() {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, extraHTTPHeaders: process.env.VIEWER_TEST_TOKEN ? { Authorization: `Bearer ${process.env.VIEWER_TEST_TOKEN}` } : {} });
  const errors = [];
  const responseReads = new Set();
  await context.route("**/*", async (route) => {
    const request = route.request();
    const url = request.url();
    if (url === latestReleaseApiUrl && request.method() === "GET") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          tag_name: `v${currentVersion}`,
          html_url: `https://github.com/earthtojake/text-to-cad/releases/tag/v${currentVersion}`,
          body: "",
        }),
      });
      return;
    }
    const parsed = new URL(url);
    // A KiCad board or schematic is plotted in the page from its project's files: no page asks a server for a plot.
    if (/\/plot$/.test(parsed.pathname)) plotAsked.push(`${activeGate}: ${request.method()} ${parsed.pathname}${parsed.search}`);
    // A file is named by its absolute path in every request: the page addresses documents by id
    // (`/<id>`) and reads a file by the path its row gives.
    if (parsed.pathname === "/api/documents" && parsed.searchParams.has("path")) {
      const file = parsed.searchParams.get("path") || "";
      if (file && !/^(?:\/|[a-z]:\/)/i.test(file)) {
        errors.push(`a relative file reached ${parsed.pathname}: ${file}`);
      }
    }
    // The page reads its own origin alone: a document the cad engine serves is read through
    // the page's own origin (`/api/...`), never from the engine's own port.
    if (["http:", "https:"].includes(parsed.protocol) && parsed.origin !== viewerOrigin) {
      errors.push(`a request to another origin: ${request.method()} ${url} (${request.resourceType()})`);
      await route.abort("blockedbyclient");
      return;
    }
    await route.continue();
  });
  const page = await context.newPage();
  if (cpuThrottle > 1) await (await context.newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: cpuThrottle });
  if (previewFrameMs > 0) {
    await page.addInitScript((ms) => {
      // A frame every frame while Preview is up, each one ms long: Render accumulating its samples
      // in software, which on a slow runner is drawing for tens of seconds after the camera stops.
      const draw = () => {
        if (document.querySelector("[data-preview-view]")) {
          const end = performance.now() + ms;
          while (performance.now() < end) { /* the frame's draw */ }
        }
        requestAnimationFrame(draw);
      };
      requestAnimationFrame(draw);
    }, previewFrameMs);
  }
  page.setDefaultTimeout(30_000);
  page.on("response", response => {
    if (response.status() < 400 || !response.url().startsWith(`${viewerOrigin}/api/`)) return;
    const read = response.text().then(body => {
      const request = response.request();
      const payload = request.postData();
      const detail = `HTTP ${response.status()} ${request.method()} ${response.url()}: ${body.slice(0, 2000)}`
        + (payload ? `; request: ${payload.slice(0, 4000)}` : "");
      errors.push(detail);
      console.error(`  [gate ${activeGate}] ${detail}`);
    }).catch(() => {});
    responseReads.add(read);
    void read.finally(() => responseReads.delete(read));
  });
  page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const location = message.location();
    const source = location.url
      ? ` at ${location.url}:${Number(location.lineNumber) + 1}:${Number(location.columnNumber) + 1}`
      : "";
    errors.push(`console: ${message.text()}${source}`);
  });
  await page.addInitScript(MODEL_BOUNDS_SCRIPT);
  await page.addInitScript(MEASURE_SCRIPT);
  // Keep one bounded diagnostic snapshot per gate. It is written before the
  // owned context closes, so a thrown assertion still leaves its actual UI and
  // renderer state available instead of only a locator timeout.
  const closeContext = context.close.bind(context);
  context.close = async () => {
    let responseTimer;
    try {
      await Promise.race([Promise.all([...responseReads]), new Promise(resolve => { responseTimer = setTimeout(resolve, 3000); })]);
    } finally { clearTimeout(responseTimer); }
    if (diagnosticDir && !page.isClosed()) {
      fs.mkdirSync(diagnosticDir, { recursive: true });
      const stem = path.join(diagnosticDir, `diagnostic-${activeGate}`);
      let timer;
      let stateWritten = false;
      try {
        const state = await Promise.race([
          page.evaluate(() => ({
            url: location.href,
            text: document.body.innerText.slice(0, 24000),
            buttons: [...document.querySelectorAll('button')].filter(node => node.getBoundingClientRect().height).map(node => ({ label: node.getAttribute('aria-label'), text: node.innerText.slice(0, 120), disabled: node.disabled })).slice(0, 120),
            canvases: [...document.querySelectorAll('canvas')].map(canvas => canvas.getBoundingClientRect().toJSON()),
            camera: window.__cadCamera?.(),
            load: window.__cadViewerLoad,
          })),
          new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('diagnostic state timed out')), 3000); }),
        ]);
        fs.writeFileSync(`${stem}.json`, JSON.stringify({ ...state, cameraReadiness: cameraReadiness.get(page), errors: errors.slice(-15).map(error => error.slice(0, 2500)) }, null, 2));
        stateWritten = true;
        if (args.out) await page.screenshot({ path: `${stem}.png`, timeout: 3000 });
      } catch (error) {
        console.error(`  diagnostic ${activeGate}: ${error.message}`);
        if (!stateWritten) {
          fs.writeFileSync(`${stem}.json`, JSON.stringify({
            url: page.url(), diagnosticError: error.message, cameraReadiness: cameraReadiness.get(page),
            errors: errors.slice(-15).map(error => error.slice(0, 2500)),
          }, null, 2));
        }
      } finally { clearTimeout(timer); }
    }
    return closeContext();
  };
  return {
    context,
    page,
    errors,
  };
}

async function openFile(page, file) {
  // A page names its document by id, `/<id>`: the file's, which the server derives from its canonical
  // path and registers when its envelope is asked for by that path (as Select File and the home do).
  const base = args.url.replace(/\/$/, "");
  // These one-off Node requests can be separated by more than the server's idle timeout.
  // Close them from first use so its connection pool cannot race an idle socket closing.
  const read = await page.request.get(`${base}/api/documents?path=${encodeURIComponent(path.join(root, file))}`, {
    headers: { Connection: "close" },
  });
  const id = (await read.json()).id;
  if (!id) fail(`the engine's read gave ${file} no document id`);
  await page.goto(`${base}/${id}`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  // The file's viewer is mounted: every renderer draws into one `data-slot="cad-file-view"` frame,
  // and its viewport says when it has what it was loading (`aria-busy="false"`).
  await page.locator('[data-slot="cad-file-view"]').first().waitFor({ timeout: 60_000 });
  const canvas = page.locator("canvas").first();
  await canvas.waitFor({ state: "visible", timeout: 60_000 });
  await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
  // Then settle on the seam that says the model reached the RENDERER, not on a second of wall
  // clock: every 3D renderer's viewport publishes the bounds it staged (`modelBounds`); a 2D
  // drawing has none, and its viewport's `aria-busy` is the whole of it. Then a frame is painted.
  if (!/\.dxf$/i.test(file)) {
    await page.waitForFunction(() => {
      const bounds = window.__cadModelBounds?.();
      return Array.isArray(bounds?.min) && Array.isArray(bounds?.max)
        && bounds.min.some((value, axis) => Number(bounds.max[axis]) - Number(value) > 0);
    }, null, { timeout: 120_000 });
  }
  await painted(page);
  return canvas;
}

/** Once the page has painted a frame after this: the second animation frame from now runs after the first one's paint. */
function painted(page) {
  return page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}

/** The staged model's bounds, from the stage its renderer publishes (`__cadStage`). */
// The page publishes what it did to show a kernel document (`window.__cadXbfLoad`: what it read, meshed and took from
// the browser's cache, and its core) only to a harness that asks, as it records its performance measures.
const MEASURE_SCRIPT = () => { window.__cadgenPerf = true; };
const MODEL_BOUNDS_SCRIPT = () => {
  window.__cadModelBounds = () => {
    const stage = window.__cadStage?.();
    return stage?.bounds ? { min: stage.bounds.min, max: stage.bounds.max } : null;
  };
};

function coverage(png) {
  const buckets = new Map();
  for (let offset = 0; offset < png.data.length; offset += 44) {
    const key = [png.data[offset], png.data[offset + 1], png.data[offset + 2]]
      .map((value) => Math.round(value / 8) * 8).join(",");
    buckets.set(key, (buckets.get(key) || 0) + 1);
  }
  const background = String([...buckets].sort((a, b) => b[1] - a[1])[0]?.[0] || "0,0,0").split(",").map(Number);
  let covered = 0;
  let sampled = 0;
  for (let offset = 0; offset < png.data.length; offset += 44) {
    sampled += 1;
    const delta = Math.abs(png.data[offset] - background[0])
      + Math.abs(png.data[offset + 1] - background[1])
      + Math.abs(png.data[offset + 2] - background[2]);
    if (delta > 32) covered += 1;
  }
  return covered / Math.max(sampled, 1);
}

// A secondary press on the picture where no chrome floats over it: the canvas fills the window, the panel over its left
// edge and Quick Edit at its bottom centre, so right of centre and low (the axis balls, or the cube, are top-right).
const pictureMenuPoint = box => ({ x: box.x + box.width * 0.88, y: box.y + box.height * 0.7 });

async function canvasMenuItems(page, canvas) {
  const box = await canvas.boundingBox();
  const point = pictureMenuPoint(box);
  await page.mouse.click(point.x, point.y, { button: "right" });
  await painted(page);  // a menu the press opened is drawn by then
  const menu = page.locator('[role="menu"]').first();
  const items = await menu.count() ? (await menu.locator('[role="menuitem"]').allTextContents()).map((x) => x.trim()) : [];
  await page.keyboard.press("Escape");
  return items;
}

async function formatGate() {
  // Framing lives in STEP's viewport menu and nowhere else: no other renderer opens a
  // viewport menu at all, and the Inspector's zoom readout and its menu are gone.
  const framing = ["Zoom to fit", "Zoom to selection"];
  const presentTree = ["Expand all", "Collapse all"];
  for (const fixture of fixtures) {
    const opened = await newPage();
    const { context, errors } = opened;
    let { page } = opened;
    // What the page asks of a kernel document or a drawing: its read and its file, nothing the engine derives from it
    // (its changes come on the stream); of a robot, each file by the name its read lists.
    const routes = new Set();
    const robotReads = [];
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (url.pathname.startsWith("/api/v1/")) routes.add(url.pathname);
      const read = /\/api\/documents(?:\/[^/]+(?:\/([^/]+))?)?$/.exec(url.pathname);
      if (read) routes.add(read[1] || "read");
      if (read?.[1] === "file") robotReads.push(url.searchParams.get("name") || "");
    });
    try {
      if (fixture.kernel || fixture.drawn) {
        await openFile(page, fixture.file);
        await (fixture.kernel ? kernelReadGate : drawingReadGate)(fixture, context, page, routes);
        page = await context.newPage();
        await page.addInitScript(MODEL_BOUNDS_SCRIPT);
        await page.addInitScript(MEASURE_SCRIPT);
        page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
      }
      const canvas = await openFile(page, fixture.file);
      // The test's device is a new person's: no dialog over the file (What's new is an updated device's).
      const dialogs = await page.getByRole("dialog").allInnerTexts();
      if (dialogs.length) failures.push(`${fixture.format}: a dialog over a new device's file: ${dialogs[0].split("\n")[0]}`);
      const shot = PNG.sync.read(await canvas.screenshot());
      const drawn = coverage(shot);
      if (fixture.threeD) {
        const bounds = await page.evaluate(() => window.__cadModelBounds?.() || null);
        const spans = bounds?.min?.map((value, axis) => Number(bounds.max?.[axis]) - Number(value)) || [];
        if (!spans.some((value) => Number.isFinite(value) && value > 0)) {
          failures.push(`${fixture.format}: no non-empty model bounds reached the renderer`);
        }
      }
      if (drawn < (fixture.minCoverage ?? 0.03)) failures.push(`${fixture.format}: no foreground model region (${drawn.toFixed(4)})`);
      // The file's own tools, exactly: one that does not apply is hidden, not disabled.
      const strip = await page.locator('[role="group"][aria-label="Interaction tools"] button').evaluateAll((buttons) =>
        buttons.map((button) => button.getAttribute("aria-label")));
      for (const label of fixture.tools) if (!strip.includes(label)) failures.push(`${fixture.format}: missing ${label} (strip: ${strip.join(", ")})`);
      if (!fixture.tools.length && strip.length) failures.push(`${fixture.format}: tools on a file that has none (${strip.join(", ")})`);
      if (!fixture.tools.includes("Measure") && strip.includes("Measure")) {
        failures.push(`${fixture.format}: Measure is offered on a view that cannot measure (must be hidden, not disabled)`);
      }
      // What there is to read of the file is the view's panel's, a tab per section (a panel of one has no
      // row of tabs: each section is labelled by its name), never a tool.
      const tabs = await page.locator("[data-flat-panel] [data-flat-panel-section]").evaluateAll((sections) =>
        sections.map((section) => section.getAttribute("aria-label")));
      for (const label of fixture.sections) if (!tabs.includes(label)) failures.push(`${fixture.format}: missing the ${label} tab (panel: ${tabs.join(", ")})`);
      if (!fixture.sections.length && tabs.length) failures.push(`${fixture.format}: a panel on a file with nothing to read (${tabs.join(", ")})`);
      // How the view is drawn is the navbar's, never the tool strip's: a Display button on every file that has settings
      // of its own (its card holds Projection on a 3D view; a drawing or a schematic has none), and Preview beside it on
      // a 3D view alone.
      if (await page.locator("[data-cad-toolbar] :is([data-display-settings], [data-view-preview])").count()) failures.push(`${fixture.format}: view controls on the tool strip`);
      const display = page.locator("[data-viewer-navbar] button[data-display-settings]");
      const displays = await display.count();
      if (displays !== (fixture.threeD ? 1 : 0)) failures.push(`${fixture.format}: ${displays} Display buttons in the navbar (one on a 3D view, none on a drawing)`);
      else if (fixture.threeD && await display.getAttribute("data-view-projection") === null) failures.push(`${fixture.format}: Display's card has no Projection`);
      const preview = await page.locator("[data-viewer-navbar] button[data-view-preview]").count();
      if (preview !== (fixture.threeD ? 1 : 0)) failures.push(`${fixture.format}: ${preview} Preview buttons in the navbar`);
      // The logo is the way home, a link to it, on every file; the links and Settings are the panel's foot's.
      const logos = await page.locator("[data-viewer-navbar]").getByRole("link", { name: "Home", exact: true }).count();
      if (logos !== 1) failures.push(`${fixture.format}: ${logos} logos linking home (one on every file)`);
      const menu = await canvasMenuItems(page, canvas);
      // Every view has the menu, its framing always (`kit/shell/viewMenu.js`); a file of parts, its tree's entries too.
      for (const item of framing) if (!menu.includes(item)) failures.push(`${fixture.format}: menu missing ${item}`);
      if (fixture.parts) {
        for (const item of presentTree) if (!menu.includes(item)) failures.push(`${fixture.format}: parts menu missing ${item}`);
      }
      // A mesh file's Export: the other two mesh kinds, each converted from it in the page by the view core.
      if (fixture.format === "stl") await meshExportGate(page, fixture);
      if (fixture.format === "urdf") robotReadGate(robotReads, routes);
      else if (!fixture.kernel && !fixture.drawn) {
        // A mesh file is its document's read and its file, nothing of its kind's routes and no file by an address.
        const asked = [...routes].filter((route) => route !== "read" && route !== "file");
        if (asked.length || !routes.has("file")) failures.push(`${fixture.format}: the page asked the engine for ${[...routes].join(", ")}: it reads its file alone`);
      }
      if (errors.length) failures.push(`${fixture.format}: ${errors.join(" | ")}`);
      results.push({ format: fixture.format, coverage: drawn });
      if (args.out) {
        fs.mkdirSync(args.out, { recursive: true });
        fs.writeFileSync(path.join(args.out, `format-${fixture.format}.png`), PNG.sync.write(shot));
      }
    } finally {
      await context.close();
    }
  }
}

/**
 * A mesh file's Export offers the other two mesh kinds and nothing else, each file converted from the mesh in the page by
 * the view core (cad_convert_mesh) and checked by its bytes: a 3MF's package, a GLB's container.
 */
async function meshExportGate(page, fixture) {
  const check = {
    threemf: bytes => bytes.toString("latin1", 0, 2) === "PK" && bytes.includes(Buffer.from("3D/3dmodel.model")),
    glb: bytes => bytes.toString("latin1", 0, 4) === "glTF" && bytes.length === bytes.readUInt32LE(8),
  };
  for (const format of Object.keys(check)) {
    await page.getByTestId("file-actions").click();
    await page.locator("[data-export-menu]").click();
    await page.locator(`[data-export-format="${format}"]`).waitFor({ timeout: 30_000 });
    if (format === "threemf") {
      const offered = await page.locator("[data-export-format]").evaluateAll(found => found.map(item => item.getAttribute("data-export-format")));
      if (JSON.stringify(offered) !== JSON.stringify(["threemf", "glb"])) failures.push(`${fixture.format}: Export offers ${JSON.stringify(offered)}`);
    }
    const [download] = await Promise.all([page.waitForEvent("download", { timeout: 120_000 }), page.locator(`[data-export-format="${format}"]`).click()]);
    const bytes = fs.readFileSync(await download.path());
    const suffix = format === "threemf" ? ".3mf" : ".glb";
    if (!download.suggestedFilename().endsWith(suffix) || !check[format](bytes)) {
      failures.push(`${fixture.format}: the ${format} export (${JSON.stringify(download.suggestedFilename())}, ${bytes.length} bytes) is not one`);
    }
    await page.locator('[role="menu"]').first().waitFor({ state: "detached", timeout: 30_000 }).catch(() => page.keyboard.press("Escape"));
  }
}

/**
 * A robot is resolved in the page from its files: the engine is asked for its document's read and each file by the name
 * it lists (`file?name=`): the description, then its link mesh. Nothing the engine resolves: the robot's primitives are
 * meshed in the page.
 */
function robotReadGate(reads, routes) {
  const asked = [...routes].filter((route) => route !== "read" && route !== "file");
  if (asked.length) failures.push(`urdf: the page asked the engine for ${asked.join(", ")}`);
  for (const wanted of ["smoke.urdf", "meshes/smoke_tool.stl"]) {
    if (!reads.includes(wanted)) failures.push(`urdf: the page did not read ${wanted} (it read ${reads.join(", ")})`);
  }
}

/**
 * A robot on this computer's page draws every mesh the engine reads of it, though a share of it would hold neither: one
 * named by an absolute path to a folder outside the robot's project, and a GLB whose buffer is a file beside it, each
 * read by the name its document lists it by (`file?name=`).
 */
async function robotReachGate() {
  const { context, page, errors } = await newPage();
  const reads = [];
  context.on("request", (request) => {
    const url = new URL(request.url());
    if (/\/api\/documents\/[^/]+\/file$/.test(url.pathname)) reads.push(url.searchParams.get("name") || "");
  });
  try {
    const canvas = await openFile(page, "reach/reach.urdf");
    const drawn = coverage(PNG.sync.read(await canvas.screenshot()));
    results.push({ format: "robot-reach", coverage: drawn });
    if (drawn < 0.03) failures.push(`robot-reach: nothing drawn (${drawn.toFixed(4)})`);
    for (const wanted of [/(^|\/)outside\/reach_tool\.stl$/, /^meshes\/hand\.glb$/, /^meshes\/hand\.bin$/]) {
      if (!reads.some((name) => wanted.test(name))) failures.push(`robot-reach: the page read no ${wanted} (it read ${reads.join(", ")})`);
    }
    const alerts = await page.locator('[data-slot="cad-file-view"] [role="alert"]').count();
    if (alerts) failures.push(`robot-reach: the robot's view shows ${alerts} alert(s)`);
    if (errors.length) failures.push(`robot-reach: ${errors.join(" | ")}`);
    console.log("  robot-reach: a mesh outside the robot's project and a GLB's buffer beside it drawn on the engine's page");
  } finally {
    await context.close();
  }
}

/**
 * A kernel document is read in the page: the engine is asked for its read and its file alone (`file`; what the page
 * derives of it is looked for in, and put to, the viewer's store, which is no document route), the view core meshes
 * every part the first time, and the same document opened again in another page of the browser, the first closed the
 * moment it drew, meshes nothing: its structure and parts are the browser's cache's (IndexedDB). Another browser, which
 * has none of that cache, reads them from the viewer's disk cache without reading the file (`diskReadGate`).
 */
async function kernelReadGate(fixture, context, page, routes) {
  const asked = [...routes].filter((route) => route !== "read" && route !== "file");
  if (asked.length) failures.push(`${fixture.format}: the page asked the engine for ${asked.join(", ")}: it reads the document's file alone`);
  if (!routes.has("file")) failures.push(`${fixture.format}: the page never read the document's file`);
  const first = await page.evaluate(() => { const l = window.__cadXbfLoad; return l && { derived: l.derived.length, cached: l.cached.length }; });
  if (!first?.derived) failures.push(`${fixture.format}: the first open meshed nothing (${JSON.stringify(first)})`);
  // A person who opens it, looks and closes the tab at once: the page has kept what it meshed by then.
  await page.close();
  const again = await context.newPage();
  await again.addInitScript(MODEL_BOUNDS_SCRIPT);
  await again.addInitScript(MEASURE_SCRIPT);
  try {
    await openFile(again, fixture.file);
    const load = await again.evaluate(async () => {
      const l = window.__cadXbfLoad;
      const databases = await indexedDB.databases();
      return { derived: l.derived.length, cached: l.cached.length, structureCached: l.structureCached, meshes: l.core.stats.meshes,
        store: databases.some((database) => database.name === "cad-view-cache") };
    });
    if (load.derived || load.meshes || !load.structureCached || load.cached !== first?.derived || !load.store) {
      failures.push(`${fixture.format}: opened again, it was not read from the browser's cache: ${JSON.stringify(load)}`);
    }
  } finally {
    await again.close();
  }
  await diskReadGate(fixture);
}

/**
 * What a page derived of a kernel document is on the viewer's disk for the next browser: one browser (a context of
 * its own, which has no other's cache) opens the document and stays until every piece it derived is put
 * (`PUT /api/derived`); the next reads its structure and every part from the disk (`POST /api/derived`), asks for no
 * file and opens nothing in the view core.
 */
async function diskReadGate(fixture) {
  const summary = () => {
    const l = window.__cadXbfLoad;
    return l && { derived: l.derived.length, cached: l.cached.length, from: l.from, structureFrom: l.structureFrom,
      opened: l.opened, sourceBytes: l.sourceBytes, meshes: l.core.stats.meshes };
  };
  const visit = async (settle) => {
    const { context, page, errors } = await newPage();
    const asked = { files: 0, puts: 0, done: 0, refused: [] };
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (/\/api\/documents\/[^/]+\/file$/.test(url.pathname)) asked.files += 1;
      if (url.pathname === "/api/derived" && request.method() === "PUT") asked.puts += 1;
    });
    const ended = (request) => { if (new URL(request.url()).pathname === "/api/derived" && request.method() === "PUT") asked.done += 1; };
    page.on("requestfinished", ended);
    page.on("requestfailed", ended);
    page.on("response", (response) => {
      if (new URL(response.url()).pathname === "/api/derived" && !response.ok()) asked.refused.push(response.status());
    });
    try {
      await openFile(page, fixture.file);
      const load = await page.evaluate(summary);
      // Every piece this page derived is on its way to the disk by the time it drew: wait for the last put's answer.
      // (Held for several looks running: a put's end and the next one's start are told apart.)
      let settled = 0;
      if (settle) await until(() => (settled = asked.done === asked.puts ? settled + 1 : 0) >= 4, `${fixture.format}: the page's puts to the viewer's store to end`, 30_000);
      if (asked.refused.length) failures.push(`${fixture.format}: the viewer's store refused the page (${asked.refused.join(", ")})`);
      if (errors.length) failures.push(`${fixture.format}: ${errors.join(" | ")}`);
      return { load, asked };
    } finally {
      await context.close();
    }
  };
  const first = await visit(true);
  const total = (first.load?.derived || 0) + (first.load?.cached || 0);
  if (!first.load || first.load.from.memory || first.load.from.browser) {
    failures.push(`${fixture.format}: a new browser read from a cache it does not have: ${JSON.stringify(first.load)}`);
  }
  const next = await visit(false);
  const load = next.load;
  if (!load || load.derived || load.meshes || load.opened || load.sourceBytes || next.asked.files || load.structureFrom !== "disk"
    || load.from.disk !== total || load.cached !== total || !total) {
    failures.push(`${fixture.format}: another browser did not read it from the viewer's disk cache: ${JSON.stringify({ load, asked: next.asked, total })}`);
  }
}

// The reader gate's script: three models of one script, each of two parts no other gate's document holds.
const STANDS = `import build123d as bd
from cad import xbf


def stand(name, radius):
    post = bd.Cylinder(radius, 31)
    post.label = "post"
    foot = bd.Pos(0, 0, -17.5) * bd.Box(6 * radius, 6 * radius, 4)
    foot.label = "foot"
    return bd.Compound(children=[post, foot], label=name)


@xbf
def drawn():
    return stand("drawn", 3.7)


@xbf
def plain():
    return stand("plain", 4.3)


@xbf
def own():
    return stand("own", 5.1)


if __name__ == "__main__":
    drawn()
    plain()
    own()
`;

/**
 * A document its file's reader has read is read from what that reader wrote, by a browser that holds nothing of it
 * and after no other page. A reader holds a file once a command reads it: here each document is a copy of an `.xbf`
 * a run built, at a path of its own (a file no worker's build left, so its reads are its reader's), which a command
 * then reads -- `cad snapshot` of one, `cad inspect` of the others. Idle after that read, the reader writes the
 * document's structure and each part's groups where the viewer's store answers them by the page's own names (`POST
 * /api/derived`), so the page derives no structure. Of the one a command drew (which kept its parts' meshes for the
 * commands) the page asks for no file and opens nothing in the view core. Of the one nothing drew, the parts are the
 * page's own to mesh -- nothing meshes a part for a page, the core and the commands' library not meshing one to the
 * same bytes -- and that is all it reads the file and opens the core for. And the structure a reader wrote is, byte
 * for byte, the one a page derives of the same document itself.
 */
async function readerWroteGate() {
  const folder = path.join(root, ".held");
  for (const each of ["page", "reader"]) fs.mkdirSync(path.join(folder, each), { recursive: true });
  fs.writeFileSync(path.join(folder, "stands.py"), STANDS);
  const cad = (...command) => execFileSync(args.python, ["-m", "cad._cli", ...command], { cwd: folder, encoding: "utf8", timeout: 300_000, stdio: "pipe" });
  cad("run", "stands.py");
  // What the run built, copied: each copy a file of its own, which no worker holds.
  for (const [built, copy] of [["drawn", "stood.xbf"], ["plain", "bare.xbf"], ["own", "page/own.xbf"], ["own", "reader/own.xbf"]]) {
    fs.copyFileSync(path.join(folder, `${built}.xbf`), path.join(folder, copy));
  }
  const base = args.url.replace(/\/$/, "");
  const asking = await newPage();
  const visit = async (file, settle = false) => {
    const { context, page, errors } = await newPage();
    const asked = { files: 0, puts: 0, done: 0 };
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (/\/api\/documents\/[^/]+\/file$/.test(url.pathname)) asked.files += 1;
      if (url.pathname === "/api/derived" && request.method() === "PUT") asked.puts += 1;
    });
    const ended = (request) => { if (new URL(request.url()).pathname === "/api/derived" && request.method() === "PUT") asked.done += 1; };
    page.on("requestfinished", ended);
    page.on("requestfailed", ended);
    try {
      await openFile(page, path.join(".held", file));
      const load = await page.evaluate(() => {
        const l = window.__cadXbfLoad;
        return l && { derived: l.derived.length, cached: l.cached.length, from: l.from, structureFrom: l.structureFrom, opened: l.opened,
          sourceBytes: l.sourceBytes, meshes: l.core.stats.meshes, opens: l.core.stats.opened };
      });
      // What it derived is on the disk before the next step reads it: the last put's answer waited for.
      let settled = 0;
      if (settle) await until(() => (settled = asked.done === asked.puts ? settled + 1 : 0) >= 4, `reader: the page's puts of ${file} to the viewer's store to end`, 30_000);
      if (errors.length) failures.push(`reader ${file}: ${errors.join(" | ")}`);
      return { load, files: asked.files };
    } finally {
      await context.close();
    }
  };
  try {
    const producer = (await (await asking.page.request.get(`${base}/libcad/manifest.json`, { headers: { Connection: "close" } })).json()).module.sha256;
    // A piece asked of the viewer's store as a page asks for it: its bytes, or null where the store holds none.
    const held = async (kind, id) => {
      const answer = await asking.page.request.post(`${base}/api/derived`, { headers: { Connection: "close", "content-type": "application/json", "x-cad-viewer": "1" },
        data: JSON.stringify({ producer, kind, ids: [id] }) });
      const body = await answer.body();
      return answer.ok() && body.length > 4 && body.readUInt32LE(0) === body.length - 4 ? body.subarray(4) : null;
    };
    // The name a page asks for a file's structure by: its format, the state its read says the file is in, its stem.
    const structureId = async (file) => {
      const read = await (await asking.page.request.get(`${base}/api/documents?path=${encodeURIComponent(path.join(folder, file))}`, { headers: { Connection: "close" } })).json();
      return `xbf:${read.files[0].version}:${path.basename(file, ".xbf")}`;
    };
    // The structure of `file` and every part's groups, once its reader has written them: asked for until answered.
    const written = async (file) => {
      const id = await structureId(file);
      const end = Date.now() + 60_000;
      const awaited = async (kind, name) => {
        for (;;) {
          const found = await held(kind, name);
          if (found) return found;
          if (Date.now() > end) throw new Error(`reader: timed out waiting for the reader of ${file} to write its ${kind} ${name}`);
          await new Promise(resolve => setTimeout(resolve, 100));
        }
      };
      const structure = await awaited("structure", id);
      const keys = [...new Set(JSON.parse(structure.toString("utf8")).prototypes.map(each => each.key))];
      for (const key of keys) {
        const groups = JSON.parse((await awaited("groups", key)).toString("utf8"));
        if (!groups.faces || !groups.edges) failures.push(`reader: the groups of a part of ${file} are not a part's groups: ${JSON.stringify(groups).slice(0, 120)}`);
      }
      return { structure, parts: keys.length };
    };

    // One copy a page reads before any reader holds it: the page derives its structure itself, and keeps it.
    const first = await visit("page/own.xbf", true);
    if (!first.load || first.load.structureFrom !== "core") failures.push(`reader: a page that opened a file nothing had read did not derive its structure: ${JSON.stringify(first)}`);
    const pages = await held("structure", await structureId("page/own.xbf"));
    if (!pages) failures.push("reader: the structure a page derived was not kept in the viewer's store");

    // Each of the others read by a command, which its reader answers and then holds.
    cad("snapshot", "stood.xbf", "stood.png");
    cad("inspect", "bare.xbf");
    cad("inspect", "reader/own.xbf");
    for (const file of ["stood.xbf", "bare.xbf"]) {
      const found = await written(file);
      if (found.parts !== 2) failures.push(`reader: ${file} has ${found.parts} parts, not the two it was built of`);
    }
    // The other copy of the document the page derived, read by its reader alone: the same structure, byte for byte.
    const readers = (await written("reader/own.xbf")).structure;
    if (pages && !readers.equals(pages)) {
      failures.push(`reader: the structure a reader wrote is not the bytes a page derives of the same document (${readers.length} bytes, the page's ${pages.length})`);
    }
  } finally {
    await asking.context.close();
  }
  const stood = await visit("stood.xbf");
  if (!stood.load || stood.files || stood.load.opened || stood.load.opens || stood.load.sourceBytes || stood.load.derived || stood.load.meshes
    || stood.load.structureFrom !== "disk" || stood.load.from.disk !== 2 || stood.load.cached !== 2) {
    failures.push(`reader: the document its reader read and a command drew was not read from the disk alone: ${JSON.stringify(stood)}`);
  }
  const bare = await visit("bare.xbf");
  if (!bare.load || bare.load.structureFrom !== "disk" || bare.load.derived !== 2 || bare.load.meshes !== 2 || bare.load.from.disk
    || bare.load.cached || !bare.load.opened || bare.files !== 1) {
    failures.push(`reader: the document its reader read and nothing drew was not read as its reader's structure and the page's own meshes: ${JSON.stringify(bare)}`);
  }
  console.log("  reader: a document read from the structure its file's reader wrote, the bytes a page derives, and from the disk alone once a command drew it");
}

/**
 * A drawing is read in the page as a kernel document is: the engine is asked for its read and its file alone (`file`)
 * and answers no `drawing`; the view core draws it the first time, and the same drawing opened again in another page of
 * the browser, the first closed the moment it drew, is the browser's cache's: the core opens nothing.
 */
async function drawingReadGate(fixture, context, page, routes) {
  const asked = [...routes].filter((route) => route !== "read" && route !== "file");
  if (asked.length) failures.push(`${fixture.format}: the page asked the engine for ${asked.join(", ")}: it reads the file alone`);
  if (!routes.has("file")) failures.push(`${fixture.format}: the page never read the drawing's file`);
  const first = await page.evaluate(() => { const l = window.__cadDrawingLoad; return l && { cached: l.cached, opened: l.core.stats.opened }; });
  if (!first || first.cached || first.opened < 1) failures.push(`${fixture.format}: the first open was not the view core's (${JSON.stringify(first)})`);
  // No route draws it on the server: the generic answer of a route a kind has not, naming the ones it has.
  const base = args.url.replace(/\/$/, "");
  const id = (await (await page.request.get(`${base}/api/documents?path=${encodeURIComponent(path.join(root, fixture.file))}`,
    { headers: { Connection: "close" } })).json()).id;
  const drawing = await page.request.get(`${base}/api/documents/${id}/drawing`, { headers: { Connection: "close" } });
  if (drawing.status() !== 404) failures.push(`${fixture.format}: the server answered its drawing ${drawing.status()}, not 404`);
  await page.close();
  const again = await context.newPage();
  await again.addInitScript(MODEL_BOUNDS_SCRIPT);
  await again.addInitScript(MEASURE_SCRIPT);
  try {
    await openFile(again, fixture.file);
    const load = await again.evaluate(() => { const l = window.__cadDrawingLoad; return l && { cached: l.cached, opened: l.core.stats.opened }; });
    if (!load?.cached || load.opened !== 0) failures.push(`${fixture.format}: opened again, it was not drawn from the browser's cache: ${JSON.stringify(load)}`);
  } finally {
    await again.close();
  }
}

/** The outline Select took, as Quick Edit names it: its chip. */
async function pickedOutline(scope, what) {
  const chip = scope.locator("[data-quick-edit-box]").getByRole("button", { name: "Polyline on OUTLINE" }).first();
  const error = await chip.waitFor({ timeout: 30_000 }).then(() => null, (failed) => failed);
  if (error) {
    const said = await scope.locator("[data-quick-edit-box]").allInnerTexts().catch(() => []);
    failures.push(`${what}: its outline picked is no Quick Edit chip "Polyline on OUTLINE" (${JSON.stringify(said)}; ${String(error.message).split("\n")[0]})`);
  }
}

/** A drag across the whole drawing under Select: its box takes every entity it touches. */
async function boxAll(page, canvas) {
  const box = await canvas.boundingBox();
  // From right of an open panel, which stands over the picture's left edge: a press on it would be the panel's.
  const docked = page.locator('aside[data-panel-overlay="docked"][data-open]:not([hidden])').first();
  const panel = (await docked.count()) ? await docked.boundingBox() : null;
  const left = panel ? Math.max(box.x, panel.x + panel.width) : box.x;
  await page.mouse.move(left + 6, box.y + 6);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width - 6, box.y + box.height - 6, { steps: 10 });
  await page.mouse.up();
}

/**
 * A drawing drawn by the view core with no engine behind the page (a share's, a file's in hand): on screen, its
 * Layers, its outline picked by Select's box as Quick Edit names it, and what the page did to read it.
 */
async function drawnWithoutEngine(page, what) {
  await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
  const canvas = page.locator("[data-drawing-surface] canvas").first();
  await canvas.waitFor({ state: "visible", timeout: 60_000 });
  await painted(page);
  const drawn = coverage(PNG.sync.read(await canvas.screenshot()));
  if (drawn < 0.003) failures.push(`${what}: no line work drawn (${drawn.toFixed(4)})`);
  const load = await page.evaluate(() => { const l = window.__cadDrawingLoad; return l && { cached: l.cached, opened: l.core.stats.opened, failed: l.core.stats.failed }; });
  if (!load || load.cached || load.opened !== 1 || load.failed !== 0) failures.push(`${what}: not drawn by the page's view core: ${JSON.stringify(load)}`);
  if (!(await page.locator('[data-layer-row="OUTLINE"]').count())) failures.push(`${what}: its Layers has no OUTLINE`);
  await boxAll(page, canvas);
  await pickedOutline(page, what);
  return drawn;
}

/** A DXF's share: its file alone, drawn in the share's page by the view core, its files' link offered, no engine. */
async function dxfShareGate() {
  const shared = JSON.parse(fs.readFileSync(args.shareDxf, "utf8"));
  if (shared.ok !== true || typeof shared.view !== "string") fail(`--share-dxf names no share the command made: ${args.shareDxf}`);
  if (shared.document?.kind !== "dxf") failures.push(`dxf-share: the share is of a ${shared.document?.kind}`);
  // A drawing's files are a file document's: the link to their zip.
  if (shared.zip !== `${shared.view}.zip`) failures.push(`dxf-share: its files' link is ${JSON.stringify(shared.zip)}`);
  const link = new URL(shared.view);
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const errors = [];
  const asked = [];
  await context.route("**/*", (route) => (new URL(route.request().url()).origin === link.origin ? route.continue() : route.abort("blockedbyclient")));
  const page = await context.newPage();
  page.setDefaultTimeout(60_000);
  page.on("request", (request) => asked.push(new URL(request.url()).pathname));
  page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
  page.on("console", (message) => { if (message.type() === "error") errors.push(`console: ${message.text()}`); });
  await page.addInitScript(MEASURE_SCRIPT);
  await page.addInitScript(CSP_VIOLATIONS_SCRIPT);
  try {
    const answer = await page.goto(link.href, { waitUntil: "domcontentloaded" });
    const policy = answer?.headers()["content-security-policy"] || "";
    if (!/(?:^|;\s*)connect-src 'self'/.test(policy)) failures.push(`dxf-share: the page's policy is not the service's: ${JSON.stringify(policy)}`);
    const drawn = await drawnWithoutEngine(page, "dxf-share");
    results.push({ format: "dxf-share", coverage: drawn });
    if (asked.some((pathname) => /\/api\//.test(pathname))) failures.push(`dxf-share: the page asked an engine: ${asked.filter((pathname) => /\/api\//.test(pathname)).join(", ")}`);
    // Its files offered as a file document's, the share's zip.
    await page.getByTestId("file-actions").click();
    if (!(await page.locator("[data-share-files]").count())) failures.push("dxf-share: the page offers no Download files");
    await page.keyboard.press("Escape");
    const violations = await page.evaluate(() => window.__cspViolations || []);
    if (violations.length) failures.push(`dxf-share: the page broke its policy: ${JSON.stringify(violations.slice(0, 3))}`);
    if (errors.length) failures.push(`dxf-share: ${errors.slice(0, 3).join("; ")}`);
    console.log(`  dxf-share: ${shared.document?.name} drawn by the page's core, picked, its files offered`);
  } finally {
    await context.close();
  }
}

/**
 * A DXF held in the page, opened with no engine (`openLocalDocument`, the local-files host): the renderers' harness
 * (`packages/ui`'s, `?local=`) over the file, its view core the real one beside the page -- the engine's own
 * `/libcad/` relayed, its Worker the module's web host -- and no CAD API answered at all. Then a robot held in the
 * page the same way, its description and its link mesh: resolved in the page and drawn, its Links and Joints the view's.
 */
async function localDxfGate() {
  const { buildHarness } = await import(path.join(REPO, "packages/ui/src/renderers/harness/bundle.mjs"));
  const folder = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "viewer-local-"));
  const http = await import("node:http");
  const base = args.url.replace(/\/$/, "");
  const hosts = path.join(REPO, "packages/libcad/hosts/web");
  const css = fs.readFileSync(path.join(REPO, "packages/ui/dist/styles.css"));
  const file = "smoke.dxf";
  // The files held in the page now, as the fixture server lists them (`/local/files.json`).
  let held = [file];
  const asked = [];
  let server;
  try {
    await buildHarness(folder);
    const bundle = fs.readFileSync(path.join(folder, "harness.js"));
    server = http.createServer(async (request, response) => {
      const url = new URL(request.url, "http://local.test");
      asked.push(url.pathname);
      const send = (type, body) => { response.setHeader("Content-Type", type); response.end(body); };
      try {
        if (url.pathname === "/harness.js") return send("text/javascript", bundle);
        if (url.pathname === "/styles.css") return send("text/css", css);
        if (url.pathname === "/local/files.json") return send("application/json", JSON.stringify(held));
        const local = held.find((name) => url.pathname === `/local/${name}`);
        if (local) return send("application/octet-stream", fs.readFileSync(path.join(root, ...local.split("/"))));
        // The module's web host, as the page's build bundles it beside the page.
        const host = /^\/libcad\/hosts\/web\/(libcad|worker)\.js$/.exec(url.pathname);
        if (host) return send("text/javascript", fs.readFileSync(path.join(hosts, `${host[1]}.js`)));
        // And what its Worker imports from the core's sources (the mesh conversion), at the path its import names.
        if (/^\/core\/src\/lib\/xbf\/\w+\.js$/.test(url.pathname)) return send("text/javascript", fs.readFileSync(path.join(REPO, "packages", url.pathname)));
        // The view core's manifest and module, as every page has them beside it: the engine's, relayed.
        if (url.pathname.startsWith("/libcad/")) {
          const relayed = await fetch(`${base}${url.pathname}`, { headers: { Authorization: `Bearer ${process.env.VIEWER_TEST_TOKEN || ""}` } });
          response.statusCode = relayed.status;
          return send(relayed.headers.get("content-type") || "application/octet-stream", Buffer.from(await relayed.arrayBuffer()));
        }
        if (/^\/(one|two|api)\//.test(url.pathname) || /\.(woff2|ttf|json)$/.test(url.pathname)) { response.statusCode = 404; return response.end(); }
        return send("text/html", '<!doctype html><html><head><title>Host</title><link rel="stylesheet" href="/styles.css">'
          + '<style>#root > div { width: 800px !important; height: 500px !important; }</style></head><body><div id="root"></div>'
          + '<script type="module" src="/harness.js"></script></body></html>');
      } catch (error) {
        response.statusCode = 500;
        response.end(String(error));
      }
    });
    await new Promise((resolve, reject) => { server.once("error", reject); server.listen(0, "127.0.0.1", resolve); });
    const context = await browser.newContext({ viewport: { width: 800, height: 1000 }, deviceScaleFactor: 1 });
    const errors = [];
    try {
      const page = await context.newPage();
      page.setDefaultTimeout(60_000);
      page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
      await page.addInitScript(MEASURE_SCRIPT);
      await page.goto(`http://127.0.0.1:${server.address().port}/?local=${file}`, { waitUntil: "domcontentloaded" });
      const pane = page.getByTestId("one");
      await pane.locator('[aria-busy="false"]').first().waitFor({ timeout: 120_000 });
      const canvas = pane.locator("[data-drawing-surface] canvas").first();
      await painted(page);
      const drawn = coverage(PNG.sync.read(await canvas.screenshot()));
      if (drawn < 0.003) failures.push(`local: no line work drawn (${drawn.toFixed(4)})`);
      results.push({ format: "local", coverage: drawn });
      const load = await page.evaluate(() => { const l = window.__cadDrawingLoad; return l && { cached: l.cached, opened: l.core.stats.opened }; });
      if (!load || load.opened !== 1) failures.push(`local: not drawn by the page's view core: ${JSON.stringify(load)}`);
      if (!asked.some((pathname) => /^\/libcad\/libcad\.[0-9a-f]{16}\.wasm$/.test(pathname))) failures.push(`local: the page fetched no module (${asked.join(", ")})`);
      if (asked.some((pathname) => pathname.startsWith("/one/"))) failures.push("local: the pane over the file asked an engine");
      await boxAll(page, canvas);
      await pickedOutline(pane, "local");
      if (errors.length) failures.push(`local: ${errors.slice(0, 3).join("; ")}`);
      console.log("  local: smoke.dxf drawn in the page by the view core with no engine, picked");
    } finally {
      await context.close();
    }
    // A robot held in the page: its description and its link mesh, resolved in the page and drawn, no engine asked.
    held = ["smoke.urdf", "meshes/smoke_tool.stl"];
    asked.length = 0;
    errors.length = 0;
    const robotContext = await browser.newContext({ viewport: { width: 800, height: 1000 }, deviceScaleFactor: 1 });
    try {
      const page = await robotContext.newPage();
      page.setDefaultTimeout(60_000);
      page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
      await page.addInitScript(MODEL_BOUNDS_SCRIPT);
      await page.goto(`http://127.0.0.1:${server.address().port}/?local=smoke.urdf`, { waitUntil: "domcontentloaded" });
      const pane = page.getByTestId("one");
      await pane.locator('[aria-busy="false"]').first().waitFor({ timeout: 120_000 });
      await page.waitForFunction(() => {
        const bounds = window.__cadModelBounds?.();
        return Array.isArray(bounds?.min) && bounds.min.some((value, axis) => Number(bounds.max[axis]) - Number(value) > 0);
      }, null, { timeout: 120_000 });
      await painted(page);
      const drawn = coverage(PNG.sync.read(await pane.locator("canvas").first().screenshot()));
      if (drawn < 0.03) failures.push(`local: the robot drew nothing (${drawn.toFixed(4)})`);
      results.push({ format: "local-robot", coverage: drawn });
      const tabs = await pane.locator("[data-flat-panel] [data-flat-panel-section]").evaluateAll((sections) =>
        sections.map((section) => section.getAttribute("aria-label")));
      for (const label of ["Links", "Joint controls"]) if (!tabs.includes(label)) failures.push(`local: the robot has no ${label} tab (${tabs.join(", ")})`);
      for (const name of held) if (!asked.includes(`/local/${name}`)) failures.push(`local: the robot's ${name} was not read`);
      if (asked.some((pathname) => pathname.startsWith("/one/"))) failures.push("local: the pane over the robot asked an engine");
      if (errors.length) failures.push(`local: ${errors.slice(0, 3).join("; ")}`);
      console.log("  local: smoke.urdf resolved in the page from its files and drawn with no engine");
    } finally {
      await robotContext.close();
    }
  } finally {
    if (server) await new Promise((resolve) => server.close(resolve));
    fs.rmSync(folder, { recursive: true, force: true });
  }
}

// Inspect is the tools view, in the file's mode (Solid); Render is Preview's alone, in by
// the navbar's Preview and out by Exit preview in Preview's bar, each once the cover over the crossing has lifted.
async function selectViewingMode(page, current, next) {
  const [press, arrive] = next === "Render" ? ["Preview", "Exit preview"] : ["Exit preview", "Preview"];
  if (!(await page.getByRole("button", { name: press, exact: true }).count())) fail(`viewing mode: expected ${current} before switching to ${next}`);
  const button = page.getByRole("button", { name: press, exact: true });
  if (next !== "Render") {
    // Preview's bar hides two seconds after the pointer last rests over the view (counted from the frame
    // that shows it), and a person's pointer, moving to Exit preview, brings it back and holds it while it
    // rests there: this pointer does the same. Playwright checks what is under a point before it moves
    // there, so a press alone on a hidden bar would never bring it back.
    const visible = () => page.locator('[data-preview-bar][data-state="visible"]').waitFor({ state: "attached" });
    const view = await page.locator("[data-preview-view]").first().boundingBox();
    await page.mouse.move(view.x + view.width / 2, view.y + view.height / 2);
    await visible();
    const box = await button.boundingBox();
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await page.mouse.move(x, y);
    await visible();
    await page.mouse.move(x + 1, y);  // over the bar while it shows: resting there holds it
    await visible();
  }
  await button.click();
  await page.getByRole("button", { name: arrive, exact: true }).waitFor();
  await page.waitForFunction(() => !document.querySelector("[data-preview-cover]"));
}

// --- camera grounding -----------------------------------------------------
// The camera is fitted ONCE per model, to its zero pose: a mode round trip does
// not move it, a saved REVISION (a new zero pose) does not move it either, and the
// explicit Reset view re-fits to the zero pose there is now. The tolerance is only there for
// the last-bit drift OrbitControls' own update leaves behind (observed at ~1e-15
// relative); the regression this catches moved the framing by 2.4% and the pivot
// by a quarter of the model.
// Relative. A mode switch rebuilds the camera through floating-point conversions that land a
// few 1e-9 off on some runs; 1e-6 is still far below any move a person could see.
const CAMERA_EPSILON = 1e-6;

async function cameraState(page) {
  return page.evaluate(() => window.__cadCamera?.() || null);
}

// A 3D fit centres the model on the whole view between the tool strip and Quick Edit, whether or not the panel is
// open (`kit/camera/viewportCameraFit.js`, `fitRoom`): the camera's target stays the box's centre and the picture is
// shifted into that room by the camera's view offset (`viewShift`), so what a fit aims at is the camera's target.
const aimPoint = (camera) => camera?.target;

function cameraDrift(actual, expected) {
  if (!actual || !expected || !Array.isArray(actual.position) || !Array.isArray(actual.target)) {
    return Number.POSITIVE_INFINITY;
  }
  if (actual.projection !== expected.projection) {
    return Number.POSITIVE_INFINITY;
  }
  // An orthographic picture does not depend on how far back along its line of sight the camera
  // stands, only on which way it looks: its direction is compared, not its position.
  const direction = (camera) => {
    const offset = camera.position.map((value, index) => Number(value) - Number(camera.target[index]));
    const length = Math.hypot(...offset) || 1;
    return offset.map((value) => value / length);
  };
  const where = actual.projection === "orthographic"
    ? direction(actual).map((value, index) => [value, direction(expected)[index]])
    : actual.position.map((value, index) => [value, expected.position[index]]);
  const pairs = [
    ...where,
    ...actual.target.map((value, index) => [value, expected.target[index]]),
    [actual.zoom, expected.zoom],
    // The half-height belongs to the orthographic frustum. The seam reports the
    // runtime's orthographic camera even while the perspective one is active,
    // where it describes no frame that is on screen.
    ...(actual.projection === "orthographic" ? [[actual.halfHeight || 0, expected.halfHeight || 0]] : []),
    [actual.zoomPercent, expected.zoomPercent],
  ];
  return Math.max(...pairs.map(([a, b]) => Math.abs(Number(a) - Number(b)) / Math.max(1, Math.abs(Number(b)))));
}

function describeCamera(camera) {
  if (!camera) return "no camera";
  return `pos [${camera.position.map((v) => v.toFixed(4))}] target [${camera.target.map((v) => v.toFixed(4))}] `
    + `halfHeight ${Number(camera.halfHeight || 0).toFixed(6)} zoom ${camera.zoomPercent.toFixed(2)}%`;
}

async function cameraHeld(page, zeroPose, what) {
  const camera = await cameraState(page);
  const drift = cameraDrift(camera, zeroPose);
  if (!(drift <= CAMERA_EPSILON)) {
    failures.push(`${what}: the camera moved (${drift.toExponential(2)} relative) — ${describeCamera(camera)}, `
      + `zero pose was ${describeCamera(zeroPose)}`);
    return false;
  }
  return true;
}

// Reset view is the viewport menu's Zoom to fit: the model framed again, the camera not turned.
// Only a renderer with a viewport menu (STEP) offers it, and only under Select, whose menu it is.
async function resetView(page) {
  await page.getByRole("button", { name: "Select", exact: true }).click();
  const point = pictureMenuPoint(await page.locator("canvas").first().boundingBox());
  await page.mouse.click(point.x, point.y, { button: "right" });
  await page.getByRole("menuitem", { name: "Zoom to fit", exact: true }).click();
  // Reset changes framing on the presented model: presentation and a camera at
  // rest are what it waits for.
  await settledCameraFrame(page, { stage: "reset view" });
}

// --- the camera across modes ----------------------------------------------
// Inspect (the tools view, Solid) and Render (Preview) look at one model: Preview converts
// the camera to its perspective, keeping what it looks at, and leaving it gives the tools view's
// camera back exactly. A model opens framed against its own zero pose.
async function settledCameraFrame(page, { projection = null, stage, timeout = 60_000 } = {}) {
  const startedAt = Date.now();
  cameraReadiness.set(page, { ...cameraReadiness.get(page), pending: { stage, projection } });
  // Projection is published during scene reconciliation, before Render's
  // environment and first frame are necessarily ready. The presentation host
  // clears aria-busy only after drawing that destination scene. The whole model
  // must be loaded, and the camera at rest by the controller's own account
  // (`settling`: no gesture, transition, held key or damping still moves it),
  // for every framing assertion. The frame the poll runs in was drawn at rest.
  // And the camera is framed for the box the canvas has on screen: leaving Preview brings the
  // navbar back a commit after the tools view returns, and the viewport answers that resize (its
  // refit of the orthographic half-height) in its ResizeObserver, which runs after this frame's
  // animation callbacks -- so a poll can see the new box with the camera still framed for Preview's
  // taller one. Its projection's aspect is the viewport's once the resize is handled.
  const ready = await page.waitForFunction(({ want }) => {
    const canvas = document.querySelector("canvas");
    const camera = window.__cadCamera?.();
    const box = canvas ? canvas.clientWidth / canvas.clientHeight : NaN;
    if (!canvas || !camera || camera.settling !== false || (want && camera.projection !== want)
      || !(Math.abs(Number(camera.aspect) - box) <= 1e-6 * box)
      || canvas.closest("[aria-busy]")?.getAttribute("aria-busy") !== "false"
      || getComputedStyle(canvas).visibility !== "visible"
      || document.querySelector("[data-viewer-transition]")
      || !window.__cadViewerLoad?.complete) return false;
    // A view draws through the page's GPU device and is handed its frames as bitmaps; a browser
    // without one draws in a context of the canvas's own.
    const gl = canvas.getContext("webgl2");
    if (gl) {
      if (gl.isContextLost()) throw new Error('camera: presented canvas has lost its WebGL2 context');
      gl.finish();
    } else if (!(window.__cadGpuDevice?.().views > 0)) throw new Error('camera: presented canvas draws through no GPU device');
    return { camera, width: canvas.width, height: canvas.height };
  }, { want: projection }, { timeout, polling: "raf" });
  try {
    const state = { stage, waitMs: Date.now() - startedAt, ...await ready.jsonValue() };
    cameraReadiness.set(page, state);
    console.log(`  camera ready: ${JSON.stringify(state)}`);
  } finally {
    await ready.dispose();
  }
}

async function switchMode(page, current, next) {
  const deadline = Date.now() + 60_000;
  await selectViewingMode(page, current, next);
  const projection = next === "Render" ? "perspective" : "orthographic";
  const timeout = deadline - Date.now();
  if (timeout <= 0) fail(`mode camera: ${next} transition exceeded 60s`);
  await settledCameraFrame(page, { projection, stage: `${current} to ${next}`, timeout });
}

async function orbitAndZoom(page) {
  const box = await page.locator("canvas").first().boundingBox();
  const x = Math.round(box.x + box.width * 0.4);
  const y = Math.round(box.y + box.height * 0.5);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 180, y + 70, { steps: 12 });
  await page.mouse.up();
  await page.mouse.move(x, y);
  await page.mouse.wheel(0, -420);
  await settledCameraFrame(page, { stage: "orbit and zoom" });
}

async function cameraMoved(page, from, what) {
  const camera = await cameraState(page);
  if (cameraDrift(camera, from) <= 1e-6) {
    failures.push(`${what}: the camera did not move — ${describeCamera(camera)}`);
    return null;
  }
  return camera;
}

async function modeCameraGate() {
  const { context, page, errors } = await newPage();
  try {
    await openFile(page, "smoke.step");
    await settledCameraFrame(page, { projection: "orthographic", stage: "initial Inspect frame" });
    const inspectFit = await cameraState(page);
    const inspectAim = aimPoint(inspectFit);
    if (inspectFit?.projection !== "orthographic") {
      failures.push(`mode camera: Inspect did not open orthographic (${inspectFit?.projection})`);
    }

    // Preview converts the camera to its projection, keeping what it looks at (the box's centre the fit aims at), and leaving it is exact.
    await switchMode(page, "Inspect", "Render");
    const renderFit = await cameraState(page);
    if (!renderFit) failures.push("mode camera: the camera seam published nothing in Render");
    else if (renderFit.target.some((value, axis) => Math.abs(value - inspectAim[axis]) > 1e-6)) {
      failures.push(`mode camera: Render re-aimed the view — ${describeCamera(renderFit)}`);
    }

    await switchMode(page, "Render", "Inspect");
    await cameraHeld(page, inspectFit, "returning to Inspect");

    // A view taken by hand survives a visit to Preview, and what is done to the camera in
    // Preview is Preview's: the tools view gets its own back.
    await orbitAndZoom(page);
    const handFramed = await cameraMoved(page, inspectFit, "orbit and zoom in Inspect");
    if (handFramed) {
      await switchMode(page, "Inspect", "Render");
      await switchMode(page, "Render", "Inspect");
      await cameraHeld(page, handFramed, "Inspect after a round trip through Render");
      await switchMode(page, "Inspect", "Render");
      await orbitAndZoom(page);
      await cameraMoved(page, renderFit, "orbit and zoom in Render");
      await switchMode(page, "Render", "Inspect");
      await cameraHeld(page, handFramed, "Inspect after the camera moved in Render");
    }

    // A different model is framed against ITS zero pose, not the camera the
    // last one was left at. Reset view re-fits, so a fresh fit does not move.
    await openFile(page, "assembly.step");
    await settledCameraFrame(page, { projection: "orthographic", stage: "new model Inspect frame" });
    const assemblyFit = await cameraState(page);
    if (cameraDrift(assemblyFit, inspectFit) <= 1e-3) {
      failures.push(`mode camera: a different model opened at the previous model's frame — ${describeCamera(assemblyFit)}`);
    }
    await resetView(page);
    await cameraHeld(page, assemblyFit, "a newly opened model");
    await switchMode(page, "Inspect", "Render");
    const assemblyRenderFit = await cameraState(page);
    if (cameraDrift(assemblyRenderFit, renderFit) <= 1e-3) {
      failures.push(`mode camera: Render reopened at the previous model's photographic frame — `
        + `${describeCamera(assemblyRenderFit)}`);
    }
    if (errors.length) failures.push(`mode camera: ${errors.join(" | ")}`);
    console.log(`  mode camera: Inspect ${describeCamera(inspectFit)}`);
    console.log(`  mode camera: Render  ${describeCamera(renderFit)}`);
    console.log("  mode camera: Preview converts the view without re-aiming it, leaving it returns "
      + "the tools view's camera, and a new model is framed against its own box");
  } finally {
    await context.close();
  }

  // A REVISION follows the camera's owner (`kit/camera/cameraTouch.js`). While the camera is still
  // the opening fit, nobody's yet, a rebuild whose box changed is fitted again, as the open
  // fitted it: the grown arm (x = 158 where the first revision stopped at 58) comes up framed
  // whole, at 100% of its own ruler, looking the way it did. Once the person has taken the camera,
  // a rebuild keeps it exactly, its pose and its zoom, even as the model shrinks back; their own
  // fit hands it back and frames the revision on screen. A fresh tab, so the camera at the start
  // is the open-time fit and not one the tab kept for this file.
  const revision = await newPage();
  const rebuilt = async (from, reaches) => {
    fs.copyFileSync(path.join(root, ".revision", from), path.join(root, "hinge.step"));
    const landed = await revision.page.waitForFunction((grown) => {
      const x = Number(window.__cadModelBounds?.()?.max?.[0]);
      return grown ? x > 100 : x > 0 && x < 100;
    }, reaches === "grown", { timeout: 60_000 }).then(() => true).catch(() => false);
    if (!landed) failures.push(`step revision: the viewer never picked up the ${reaches} model`);
    else await settledCameraFrame(revision.page, { stage: `hinge ${reaches}` });
    return landed;
  };
  const sameDirection = (a, b) => {
    const unit = camera => { const d = camera.position.map((v, i) => v - camera.target[i]); const l = Math.hypot(...d) || 1; return d.map(v => v / l); };
    return unit(a).every((value, axis) => Math.abs(value - unit(b)[axis]) <= 1e-6);
  };
  try {
    await openFile(revision.page, "hinge.step");
    await settledCameraFrame(revision.page, { stage: "hinge before its revision" });
    const firstFit = await cameraState(revision.page);
    const firstAim = aimPoint(firstFit);
    if (firstFit?.untouched !== true) failures.push(`step revision: the opening fit does not read as untouched (${firstFit?.untouched})`);
    if (await rebuilt("hinge.step", "grown")) {
      const refit = await cameraState(revision.page);
      if (!(Number(refit?.halfHeight) > Number(firstFit?.halfHeight))) {
        failures.push(`step revision: an untouched camera was not fitted to the grown model — ${describeCamera(refit)}, `
          + `was ${describeCamera(firstFit)}`);
      } else if (Math.abs(Number(refit?.zoomPercent) - 100) > 0.5) {
        failures.push(`step revision: the untouched re-fit does not read as 100% (${refit?.zoomPercent})`);
      } else if (!sameDirection(refit, firstFit)) {
        failures.push(`step revision: the untouched re-fit turned the view — ${describeCamera(refit)}`);
      }

      // The person takes the camera: a rebuild now keeps it, though the model shrank back.
      await orbitAndZoom(revision.page);
      const handFramed = await cameraMoved(revision.page, refit, "orbit and zoom on the grown hinge");
      if (handFramed?.untouched !== false) failures.push(`step revision: an orbit did not touch the camera (${handFramed?.untouched})`);
      if (handFramed && await rebuilt("hinge-first.step", "first")) {
        // The zoom ruler is measured against the zero pose, which the revision changed: the pose
        // is compared without it.
        const kept = await cameraState(revision.page);
        const drift = cameraDrift(kept && { ...kept, zoomPercent: handFramed.zoomPercent }, handFramed);
        if (!(drift <= CAMERA_EPSILON)) {
          failures.push(`step revision: a touched camera moved on a rebuild (${drift.toExponential(2)} relative) — `
            + `${describeCamera(kept)}, was ${describeCamera(handFramed)}`);
        }
        // Their fit, F, frames the revision on screen, about its own centre, at the angle they
        // left (the ruler's 100% is the default angle's, so it is not read here), and the camera
        // is untouched again. Each fit aims at the box's centre (`aimPoint`: its target; the strip's
        // room is the view offset's).
        await revision.page.keyboard.press("f");
        await settledCameraFrame(revision.page, { stage: "the fit F makes" });
        const fitted = await cameraState(revision.page);
        const fittedAim = fitted && aimPoint(fitted);
        if (!fitted || fittedAim.some((value, axis) => Math.abs(value - firstAim[axis]) > 1e-6) || fitted.zoom !== 1) {
          failures.push(`step revision: F did not frame the first revision — ${describeCamera(fitted)}`);
        } else if (!sameDirection(fitted, handFramed)) {
          failures.push(`step revision: F turned the view — ${describeCamera(fitted)}`);
        }
        if (fitted?.untouched !== true) failures.push(`step revision: a fit did not hand the camera back (${fitted?.untouched})`);
      }
    }
    if (revision.errors.length) failures.push(`step revision: ${revision.errors.join(" | ")}`);
    console.log("  step revision: an untouched camera fits a rebuilt box, a touched one is kept, and a fit hands it back");
  } finally {
    await revision.context.close();
  }
}

// Every content security policy violation the page meets, as it reports them, for the gate to say.
const CSP_VIOLATIONS_SCRIPT = () => {
  window.__cspViolations = [];
  document.addEventListener("securitypolicyviolation", event => window.__cspViolations.push({
    directive: event.effectiveDirective, blocked: event.blockedURI, source: event.sourceFile, line: event.lineNumber, sample: event.sample }));
};

// What the page copies, kept where the gate can read it: the clipboard's text, however it is written (a pending
// prompt goes as a clipboard item whose text is still on its way).
const CLIPBOARD_SCRIPT = () => {
  window.__copied = [];
  const keep = (text) => { window.__copied.push(String(text)); };
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: {
    writeText: async (text) => keep(text),
    write: async (items) => {
      for (const item of items) for (const type of item.types) if (type === "text/plain") keep(await (await item.getType(type)).text());
    },
    readText: async () => window.__copied.at(-1) ?? "",
    read: async () => [],
  } });
};

// A copied prompt as its parts: its lines but the snapshot's JSON block, and that packet (null without one).
function promptParts(message) {
  const block = /```json\n([\s\S]*?)\n```/.exec(message);
  return { text: block ? message.replace(block[0], "<packet>") : message, packet: block ? JSON.parse(block[1]) : null };
}
// A packet with each view's framing left out (its camera, and its picture's size): what the page's layout decides.
function framed(packet) {
  if (!packet) return packet;
  return { ...packet, jobs: (packet.jobs || []).map(({ camera, outputs, ...job }) => ({ ...job,
    outputs: (outputs || []).map(({ width, height, ...output }) => output) })) };
}

// Where the runner builds the share fixture's model: its `.xbf`, as the engine's page names it (by its path from the
// project, where the engine was started), forward slashes on every platform.
const PLATE_FILE = ".share/plate.xbf";

// The engine's page: a Quick Edit on the share fixture's model, opened by its id, copied, names the model's `.xbf` by its
// path as the page shows it, as it names every file, and carries its snapshot inline (no file of its own), and is kept
// for the share gate to compare.
async function promptGate() {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, extraHTTPHeaders: process.env.VIEWER_TEST_TOKEN ? { Authorization: `Bearer ${process.env.VIEWER_TEST_TOKEN}` } : {} });
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(60_000);
    await page.addInitScript(CLIPBOARD_SCRIPT);
    await page.goto(`${args.url.replace(/\/$/, "")}/${args.plate}`, { waitUntil: "domcontentloaded" });
    await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
    await page.locator("[data-quick-edit-note]").click();
    await page.keyboard.type("Make the plate thicker.");
    await page.locator('[data-quick-edit-action="copy"]').click();
    await page.waitForFunction(() => window.__copied.length > 0, null, { timeout: 30_000 });
    const prompt = await page.evaluate(() => window.__copied.at(-1));
    const said = promptParts(prompt);
    const outputs = (said.packet?.jobs || []).flatMap(job => job.outputs || []);
    const files = [...prompt.matchAll(/^File: (.*)$/gm)].map(line => line[1]);
    if (!prompt.startsWith("Make the plate thicker.") || JSON.stringify(files) !== JSON.stringify([PLATE_FILE]) || said.packet?.input !== PLATE_FILE
      || prompt.includes(args.plate) || !outputs.length || outputs.some(output => "path" in output) || /\.snapshot\.json/.test(prompt)) {
      failures.push(`prompt: the copied prompt does not name ${PLATE_FILE} alone or does not carry its snapshot inline: ${JSON.stringify(prompt)}`);
    }
    if (args.prompt) fs.writeFileSync(args.prompt, prompt);
    // The engine's page offers no Download files: the files are the person's own.
    await page.getByTestId("file-actions").click();
    await page.getByRole("menu").waitFor();
    if (await page.locator("[data-share-files]").count()) failures.push("prompt: Download files in the engine page's file menu");
    await page.keyboard.press("Escape");
  } finally {
    await context.close();
  }
}

async function shareGate() {
  // A model shared as a person's agent shares one: `cad share --yes` (the runner's), against this checkout's
  // share service run locally (`apps/share/serve.mjs`, the Worker itself over Node's http), which also serves
  // the bundled client; then shared again, unchanged. The gate is handed what the command printed each time
  // (`--share`, `--share-again`, its JSON): the two links, and what travelled.
  const shared = JSON.parse(fs.readFileSync(args.share, "utf8"));
  if (shared.ok !== true || typeof shared.view !== "string" || typeof shared.delete !== "string") {
    fail(`--share names no share the command made: ${args.share}`);
  }
  const viewLink = new URL(shared.view);
  const origin = viewLink.origin;
  const id = viewLink.pathname.slice(1);
  const secret = new URLSearchParams(new URL(shared.delete).hash.slice(1)).get("delete") || "";
  // The view link is the share's address alone: its id opens it, and nothing follows it.
  if (!/^[A-Za-z0-9_-]{22}$/.test(id) || viewLink.search || viewLink.hash) fail("the view link is not a share's address alone");
  if (!secret || new URL(shared.delete).pathname.slice(1) !== id) fail("the share's delete link carries no secret, or names another share");
  // Every share has its files' link, the zip `cad import` downloads (the runner imports it).
  if (shared.zip !== `${shared.view}.zip`) failures.push(`share: its files' link is ${JSON.stringify(shared.zip)}`);
  // Shared again with nothing changed: the same links, and no file travelled again.
  if (args.shareAgain) {
    const again = JSON.parse(fs.readFileSync(args.shareAgain, "utf8"));
    if (again.ok !== true || again.view !== shared.view || again.delete !== shared.delete) failures.push("share: sharing again did not keep the links");
    if (!(shared.sent?.files > 0) || shared.sent.files !== shared.stored?.files) {
      failures.push(`share: the first share sent ${JSON.stringify(shared.sent)} of ${JSON.stringify(shared.stored)}`);
    }
    if (again.sent?.files !== 0 || again.sent?.packs !== 0 || again.stored?.files !== shared.stored?.files) {
      failures.push(`share: sharing the unchanged model again sent ${JSON.stringify(again.sent)} of ${JSON.stringify(again.stored)}`);
    }
  }
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  // The packs the page fetched: each is named by its content, so the browser may keep it as it is.
  const packs = [];
  context.on("response", (response) => {
    if (/^\/v1\/shares\/[^/]+\/packs\//.test(new URL(response.url()).pathname)) {
      packs.push({ status: response.status(), cache: response.headers()["cache-control"] || "" });
    }
  });
  const errors = [];
  const asked = [];
  await context.route("**/*", async (route) => {
    const request = route.request();
    asked.push({ url: request.url(), method: request.method(), headers: await request.allHeaders(), body: request.postData() || "" });
    if (new URL(request.url()).origin !== origin) {
      await route.abort("blockedbyclient");
      return;
    }
    await route.continue();
  });
  const logged = [];
  // A page that says a share is gone answered 404: the browser's own line for it is no error of the page's.
  async function open(address, { gone = false } = {}) {
    const page = await context.newPage();
    page.setDefaultTimeout(60_000);
    page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
    page.on("console", (message) => {
      logged.push(message.text());
      if (message.type() === "error" && !(gone && /status of 404/.test(message.text()))) errors.push(`console: ${message.text()}`);
    });
    await page.addInitScript(MODEL_BOUNDS_SCRIPT);
    await page.addInitScript(CSP_VIOLATIONS_SCRIPT);
    await page.addInitScript(CLIPBOARD_SCRIPT);
    const answer = await page.goto(`${origin}${address}`, { waitUntil: "domcontentloaded" });
    page.historyAtOpen = await page.evaluate(() => history.length);
    page.policy = answer?.headers()["content-security-policy"] || "";
    return page;
  }
  const violations = [];
  async function close(page, what) {
    for (const violation of await page.evaluate(() => window.__cspViolations)) violations.push({ what, ...violation });
    if (diagnosticDir) {
      fs.mkdirSync(diagnosticDir, { recursive: true });
      await page.screenshot({ path: path.join(diagnosticDir, `diagnostic-share-${what}.png`), timeout: 3000 }).catch(() => {});
    }
    await page.close();
  }
  try {
    // The view: the model on screen, titled by its document's name.
    const view = await open(`/${id}`);
    await view.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
    await view.waitForFunction(() => {
      const bounds = window.__cadModelBounds?.();
      return Array.isArray(bounds?.min) && bounds.min.some((value, axis) => Number(bounds.max[axis]) - Number(value) > 0);
    }, null, { timeout: 120_000 });
    await painted(view);
    const drawn = coverage(PNG.sync.read(await view.locator("canvas").first().screenshot()));
    if (drawn < 0.03) failures.push(`share: no foreground model region (${drawn.toFixed(4)})`);
    results.push({ format: "share", coverage: drawn });
    if (await view.title() !== shared.document.name) failures.push(`share: the page is titled ${JSON.stringify(await view.title())}, not its document's name`);
    // The service's policy holds the page to its own origin, and allows its inline scripts by their hashes alone.
    const scripts = /(?:^|;\s*)script-src ([^;]*)/.exec(view.policy)?.[1] || "";
    if (!/(?:^|;\s*)connect-src 'self'/.test(view.policy) || /'unsafe-inline'/.test(scripts)) {
      failures.push(`share: the page's content security policy is not the service's: ${JSON.stringify(view.policy)}`);
    }
    // Its ⋯ holds Export alone, made in the page by the view core with no engine (STEP, STL, 3MF, GLB and the .xbf
    // itself, the file the share holds): no Download files, whose zip would hold that one file.
    await view.getByTestId("file-actions").click();
    await view.locator("[data-export-menu]").waitFor({ timeout: 30_000 });
    const items = await view.getByRole("menuitem").allTextContents();
    if (await view.locator("[data-share-files]").count() || JSON.stringify(items) !== JSON.stringify(["Export"])) {
      failures.push(`share: the file menu is ${JSON.stringify(items)}, not Export alone`);
    }
    await view.locator("[data-export-menu]").click();
    await view.locator("[data-export-format]").first().waitFor({ timeout: 30_000 });
    const offered = await view.locator("[data-export-format]").evaluateAll(found => found.map(item => item.getAttribute("data-export-format")));
    // A model's share is its .xbf, a file: its own XBF is the file as it is (`original`).
    if (JSON.stringify(offered) !== JSON.stringify(["step", "stl", "threemf", "glb", "original"])) failures.push(`share: Export offers ${JSON.stringify(offered)}`);
    const [stl] = await Promise.all([view.waitForEvent("download", { timeout: 60_000 }), view.locator('[data-export-format="stl"]').click()]);
    const stlBytes = fs.readFileSync(await stl.path());
    // A binary STL: its header, its triangle count, 50 bytes a triangle.
    if (!stl.suggestedFilename().endsWith(".stl") || stlBytes.length < 134 || stlBytes.length !== 84 + 50 * stlBytes.readUInt32LE(80)) {
      failures.push(`share: the STL export is ${JSON.stringify(stl.suggestedFilename())}, ${stlBytes.length} bytes, no binary STL`);
    }
    await view.locator('[role="menu"]').first().waitFor({ state: "detached", timeout: 30_000 }).catch(() => view.keyboard.press("Escape"));
    // A prompt copied from the shared view names the share's link, never this computer's model.
    await view.locator("[data-quick-edit-note]").click();
    await view.keyboard.type("Make the plate thicker.");
    await view.locator('[data-quick-edit-action="copy"]').click();
    await view.waitForFunction(() => window.__copied.length > 0, null, { timeout: 30_000 });
    const prompt = await view.evaluate(() => window.__copied.at(-1));
    const link = `${origin}/${id}`;
    const said = promptParts(prompt);
    if (!prompt.startsWith("Make the plate thicker.") || !prompt.includes(`File: ${link}`) || prompt.includes(shared.document.id)
      || said.packet?.input !== link) {
      failures.push(`share: the copied prompt does not name the share as its file: ${JSON.stringify(prompt.replaceAll(id, "<id>"))}`);
    }
    // What the engine's page copied for the same model (the prompt gate's), which names it by its `.xbf`'s path, with
    // this page's address, the share's link, in its place: the same lines and the same packet, but for each view's
    // framing, which each page's layout makes.
    if (args.prompt && fs.existsSync(args.prompt)) {
      const copied = fs.readFileSync(args.prompt, "utf8");
      if (!copied.includes(`File: ${PLATE_FILE}`)) failures.push(`share: the engine page's prompt to compare does not name ${PLATE_FILE}: ${JSON.stringify(copied)}`);
      const local = promptParts(copied.replaceAll(PLATE_FILE, link));
      if (local.text !== said.text || JSON.stringify(framed(local.packet)) !== JSON.stringify(framed(said.packet))) {
        failures.push(`share: the shared page's prompt is not the engine page's with the share's address: ${JSON.stringify({ local: local.text, shared: said.text })}`);
      }
    }
    // The id stays where the address holds it: in no storage, and in no other history entry.
    const kept = await view.evaluate(() => ({ history: history.length, href: location.href,
      storage: JSON.stringify({ ...sessionStorage }) + JSON.stringify({ ...localStorage }) }));
    if (kept.history !== view.historyAtOpen || kept.href !== `${origin}/${id}`) failures.push("share: the page's address or history changed");
    if (kept.storage.includes(id)) failures.push("share: the share's id is in the browser's storage");
    if (!packs.length || packs.some(pack => pack.status !== 200 || !/\bimmutable\b/.test(pack.cache))) {
      failures.push(`share: the model's packs were answered ${JSON.stringify(packs)}`);
    }
    // A face picked shows its facts, measured on the exact shape by the view core in the page.
    const canvas = view.locator("canvas").first();
    const box = await canvas.boundingBox();
    await view.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    const chip = view.locator("button", { hasText: /face \d+/ }).first();
    await chip.waitFor();
    await chip.click();
    const card = view.getByText(/[\d,.]+ mm²/).first();
    await card.waitFor();
    const area = await card.innerText();
    if (!/\d/.test(area)) failures.push(`share: a face's area reads ${JSON.stringify(area)}`);
    await view.keyboard.press("Escape");
    // A share's page has no worker to build the model again, so it offers no Params tab and no parameter rows.
    const panel = view.locator("[data-flat-panel]");
    await panel.waitFor();
    if (await panel.getByRole("tab", { name: "Params", exact: true }).count()) failures.push("share: the page offers a Params tab with no worker to build");
    if (await view.locator("[data-parameter]").count()) failures.push("share: the page shows parameter rows with no worker to build");
    await close(view, "view");

    // An address that names no share opens nothing: the service holds none, and the page says so.
    const unknown = await open(`/${randomBytes(16).toString("base64url")}`, { gone: true });
    await unknown.locator('[data-share-state="gone"]').waitFor();
    await close(unknown, "unknown");

    // The delete page asks, then sends the deletion with the secret in its Authorization alone.
    const remove = await open(`/${id}#delete=${secret}`);
    await remove.locator('[data-share-state="ask"]').waitFor();
    const deletes = () => asked.filter(request => request.method === "DELETE");
    if (deletes().length) failures.push("share: the delete page deleted before it was asked to");
    await remove.locator("[data-share-delete]").click();
    await remove.locator('[data-share-state="deleted"]').waitFor();
    const [deletion, ...more] = deletes();
    if (!deletion || more.length || deletion.headers.authorization !== `Bearer ${secret}` || deletion.url !== `${origin}/v1/shares/${id}`) {
      failures.push(`share: the deletion was ${JSON.stringify(deletes().map(({ url, headers }) => ({ url, sent: headers.authorization === `Bearer ${secret}` })))}`);
    }
    await close(remove, "delete");

    // Once deleted (or expired), the service holds it no more, and the view says so.
    const gone = await open(`/${id}`, { gone: true });
    await gone.locator('[data-share-state="gone"]').waitFor();
    await close(gone, "gone");

    // The page asked its own origin alone: of the API, a share's manifest and packs, and one deletion; the
    // secret went in one header of one request.
    const away = asked.filter(request => new URL(request.url).origin !== origin);
    if (away.length) failures.push(`share: requests to another origin: ${away.map(request => request.url).join(", ")}`);
    for (const request of asked) {
      const { pathname, search } = new URL(request.url);
      // What needs an engine is never asked: nothing under /api/.
      if (pathname.startsWith("/api/")) failures.push(`share: the page asked for ${pathname}, which needs an engine`);
      if (pathname.startsWith("/v1/") && (search || !/^\/v1\/shares\/[A-Za-z0-9_-]{22}(?:\/packs\/[0-9a-f]{64})?$/.test(pathname)
        || !(request.method === "GET" || (request.method === "DELETE" && pathname === `/v1/shares/${id}`)))) {
        failures.push(`share: the page asked the service ${request.method} ${pathname.replace(id, "<id>")}${search}`);
      }
      const said = `${request.url} ${JSON.stringify(request.headers)} ${request.body}`;
      const header = request.method === "DELETE" && request.headers.authorization === `Bearer ${secret}`;
      if (said.includes(secret) && !(header && !`${request.url} ${request.body}`.includes(secret)
        && Object.entries(request.headers).every(([name, value]) => name === "authorization" || !value.includes(secret)))) {
        failures.push(`share: the delete secret was sent outside the DELETE's Authorization: ${request.method} ${request.url}`);
      }
    }
    if (asked.filter(request => request.method === "DELETE").length !== 1) failures.push("share: the page sent more than one deletion");
    if (logged.some(text => text.includes(secret))) failures.push("share: the delete secret was logged");
    // The service's policy is all the page needs.
    for (const violation of violations) console.log(`  share: content security policy: ${JSON.stringify(violation)}`);
    if (violations.length) failures.push(`share: ${violations.length} content security policy violations`);
    if (errors.length) failures.push(`share: ${errors.join(" | ")}`);
  } finally {
    await context.close();
  }
  if (args.shareBoard || args.shareSchematic) await kicadShares();
  if (args.shareRobot) await robotShare();
}

// The board's view settings, the navbar's Display: its card's Side.
const DISPLAY = "[data-navbar-view-controls] [data-display-settings]";

// Settings, opened from its cog in the panel's foot: the dialog, once it is up.
async function openSettings(page) {
  await page.locator("[data-app-settings]:visible").first().click();
  const dialog = page.getByRole("dialog", { name: "Settings" });
  await dialog.waitFor({ timeout: 10_000 });
  return dialog;
}

async function kicadShares() {
  // A KiCad board and schematic shared as the model is (`--share-board`, `--share-schematic`: what `cad share --json`
  // printed), opened from the share service with no engine: the board drawn on its canvas from its project's files, as
  // on any page; the schematic's root sheet, then the sheet the Hierarchy shows, read on its own.
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const asked = [];
  context.on("request", (request) => asked.push(new URL(request.url()).pathname));
  const errors = [];
  try {
    for (const [what, file] of [["board", args.shareBoard], ["schematic", args.shareSchematic]]) {
      if (!file) continue;
      const shared = JSON.parse(fs.readFileSync(file, "utf8"));
      if (shared.ok !== true || typeof shared.view !== "string") {
        failures.push(`share: --share-${what} names no share the command made: ${file}`);
        continue;
      }
      const page = await context.newPage();
      page.setDefaultTimeout(120_000);
      page.on("pageerror", (error) => errors.push(`${what}: ${error.message || error}`));
      page.on("console", (message) => { if (message.type() === "error") errors.push(`${what}: console: ${message.text()}`); });
      await page.goto(shared.view, { waitUntil: "domcontentloaded" });
      if (what === "board") {
        await page.locator('[data-board-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
        // Display's card has the board's Side; ⇧F turns the board over.
        const card = page.locator("[data-display-settings-card]");
        await page.locator(DISPLAY).click();
        await card.locator('[data-settings-select="side"]').waitFor();
        await card.getByRole("button", { name: "Close display settings", exact: true }).click();
        await card.waitFor({ state: "detached" });
        // A press on the canvas beside the board, where nothing is picked (a pick hands the keyboard to Quick Edit's note),
        // gives the view the keyboard.
        const canvas = page.locator("[data-board-surface] canvas[role=img]");
        const box = await canvas.boundingBox();
        await canvas.click({ position: { x: box.width * 0.9, y: box.height * 0.5 } });
        await page.keyboard.press("Shift+F");
        await page.locator(`${DISPLAY}[data-view-side="bottom"]`).waitFor();
      } else {
        await page.locator('[data-schematic-sheet="/"]').waitFor();
        await page.locator('[data-schematic-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
        await page.locator("[data-flat-panel]").getByRole("tab", { name: "Hierarchy", exact: true }).click();
        await page.locator('[data-schematic-sheet-row="/Load/"] button').first().click();
        await page.locator('[data-schematic-sheet="/Load/"]').waitFor();
        await page.locator('[data-schematic-surface] [aria-busy="false"][data-board-settled="true"]').first().waitFor();
      }
      if (await page.title() !== shared.document.name) failures.push(`share: the shared ${what} is titled ${JSON.stringify(await page.title())}, not its file's name`);
      if (diagnosticDir) {
        fs.mkdirSync(diagnosticDir, { recursive: true });
        await page.screenshot({ path: path.join(diagnosticDir, `diagnostic-share-${what}.png`), timeout: 3000 }).catch(() => {});
      }
      await page.close();
    }
    // What needs an engine is never asked: nothing under /api/, and no plot of any host's.
    for (const pathname of asked) if (pathname.startsWith("/api/")) failures.push(`share: a KiCad share's page asked for ${pathname}, which needs an engine`);
    for (const pathname of asked) if (/\/plot$/.test(pathname)) failures.push(`share: a KiCad share's page asked for a plot, ${pathname}`);
    // Its share is the project's files, which the page plots.
    for (const [what, file] of [["board", args.shareBoard], ["schematic", args.shareSchematic]]) {
      const shared = file ? JSON.parse(fs.readFileSync(file, "utf8")) : null;
      if (shared && !/files? of its project/.test(String(shared.sent?.what || ""))) failures.push(`share: the ${what}'s share says it holds ${JSON.stringify(shared.sent?.what)}`);
    }
    if (errors.length) failures.push(`share: ${errors.join(" | ")}`);
  } finally {
    await context.close();
  }
}

async function robotShare() {
  // A robot shared as the model is (`--share-robot`: what `cad share --json` printed), opened from the share service
  // with no engine: its files alone (its description and its link mesh), which the page resolves and draws, its Links
  // and Joints in the view's panel, and nothing asked of an engine: nothing under /api/, and no robot a server resolved.
  const shared = JSON.parse(fs.readFileSync(args.shareRobot, "utf8"));
  if (shared.ok !== true || typeof shared.view !== "string") {
    failures.push(`share: --share-robot names no share the command made: ${args.shareRobot}`);
    return;
  }
  if (!/with 1 file it draws from/.test(String(shared.sent?.what || ""))) failures.push(`share: the robot's share says it holds ${JSON.stringify(shared.sent?.what)}`);
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const asked = [];
  context.on("request", (request) => asked.push(new URL(request.url()).pathname));
  const errors = [];
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(120_000);
    page.on("pageerror", (error) => errors.push(`robot: ${error.message || error}`));
    page.on("console", (message) => { if (message.type() === "error") errors.push(`robot: console: ${message.text()}`); });
    await page.addInitScript(MODEL_BOUNDS_SCRIPT);
    await page.goto(shared.view, { waitUntil: "domcontentloaded" });
    await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor();
    await page.waitForFunction(() => {
      const bounds = window.__cadModelBounds?.();
      return Array.isArray(bounds?.min) && bounds.min.some((value, axis) => Number(bounds.max[axis]) - Number(value) > 0);
    });
    await painted(page);
    const drawn = coverage(PNG.sync.read(await page.locator("canvas").first().screenshot()));
    results.push({ format: "robot-share", coverage: drawn });
    if (drawn < 0.03) failures.push(`share: the shared robot drew nothing (${drawn.toFixed(4)})`);
    const tabs = await page.locator("[data-flat-panel] [data-flat-panel-section]").evaluateAll((sections) =>
      sections.map((section) => section.getAttribute("aria-label")));
    for (const label of ["Links", "Joint controls"]) if (!tabs.includes(label)) failures.push(`share: the shared robot has no ${label} tab (${tabs.join(", ")})`);
    if (await page.title() !== shared.document.name) failures.push(`share: the shared robot is titled ${JSON.stringify(await page.title())}`);
    if (diagnosticDir) {
      fs.mkdirSync(diagnosticDir, { recursive: true });
      await page.screenshot({ path: path.join(diagnosticDir, "diagnostic-share-robot.png"), timeout: 3000 }).catch(() => {});
    }
    for (const pathname of asked) if (pathname.startsWith("/api/")) failures.push(`share: the robot's page asked for ${pathname}, which needs an engine`);
    for (const pathname of asked) if (/\/(structure\.json|parts\/[0-9a-f]{64}\.glb)$/.test(pathname)) failures.push(`share: the robot's page asked for ${pathname}, a robot a server resolved`);
    if (errors.length) failures.push(`share: ${errors.join(" | ")}`);
    console.log(`  share: ${shared.document?.name} resolved in the page from its files and drawn, with no engine`);
  } finally {
    await context.close();
  }
}

// --- navigation: the axis balls, and the person's choice of the view cube ------
// A new person's 3D view has the axis balls in its top-right corner. A ball looks down its axis, the same ball again
// from the other side, and the yellow centre ball, Home, brings back the opening view; Display's
// Navigation puts the view cube there instead, kept in the person's settings for every view after it.
async function navigationGate() {
  const base = args.url.replace(/\/$/, "");
  const unit = values => { const length = Math.hypot(...values) || 1; return values.map(value => value / length); };
  // The opening view is the standard isometric, front-right-top (`DEFAULT_VIEW_DIRECTION`).
  const opening = unit([1, -1, 1]);
  const { context, page, errors } = await newPage();
  const settings = async () => (await (await page.request.get(`${base}/api/settings`, { headers: { Connection: "close" } })).json()).navigation;
  // Where the camera looks from, once it has turned there: the eye's direction from the target.
  const lookingFrom = async (want, what) => {
    const reached = await page.waitForFunction((target) => {
      const camera = window.__cadCamera?.();
      if (!camera || camera.settling !== false) return false;
      const offset = camera.position.map((value, axis) => value - camera.target[axis]);
      const length = Math.hypot(...offset) || 1;
      return offset.every((value, axis) => Math.abs(value / length - target[axis]) < 1e-4);
    }, want, { timeout: 30_000 }).then(() => true).catch(() => false);
    if (!reached) failures.push(`navigation: ${what} did not look from ${want.map(v => v.toFixed(3))} — ${describeCamera(await cameraState(page))}`);
  };
  try {
    const kept = await settings();
    if (kept?.gizmo !== "axes") failures.push(`navigation: a new person's settings say ${JSON.stringify(kept)}, not the axis balls`);
    const canvas = await openFile(page, "smoke.step");
    await settledCameraFrame(page, { projection: "orthographic", stage: "navigation, opened" });
    const balls = page.getByRole("group", { name: "Axis balls", exact: true });
    await balls.waitFor({ timeout: 30_000 });
    const [box, view] = [await balls.boundingBox(), await canvas.boundingBox()];
    const right = view.x + view.width - box.x - box.width, top = box.y - view.y;
    if (!(right >= -16 && right <= 16 && top >= -16 && top <= 24)) failures.push(`navigation: the axis balls are not in the top-right corner (${right}px from the right, ${top}px down)`);
    if (await page.locator("[data-view-cube]").count()) failures.push("navigation: a view cube beside the axis balls");
    const ball = name => page.getByRole("button", { name, exact: true });
    await ball("Jump to top view").click();
    await lookingFrom([0, 0, 1], "the Z ball");
    await ball("Jump to top view").click();
    await lookingFrom([0, 0, -1], "the Z ball again (from below)");
    await ball("Jump to front view").click();
    await lookingFrom([0, -1, 0], "the -Y ring");
    // A drag across the shell orbits off the axis; Home, the centre ball (under a ball looked straight down at), brings
    // back the opening view.
    const shell = await page.locator("[data-gizmo-disc-hit]").boundingBox();
    await page.mouse.move(shell.x + shell.width * 0.25, shell.y + shell.height * 0.8);
    await page.mouse.down();
    await page.mouse.move(shell.x + shell.width * 0.25 + 30, shell.y + shell.height * 0.8 - 18, { steps: 6 });
    await page.mouse.up();
    await settledCameraFrame(page, { projection: "orthographic", stage: "navigation, an orbit by the shell" });
    if ((await cameraState(page))?.untouched !== false) failures.push("navigation: a drag across the axis balls did not orbit");
    // The centre ball: its button is the name, its hit area (over it, so a pointer lands on the ball alone) takes the press.
    await page.locator("[data-gizmo-home-hit]").click();
    await lookingFrom(opening, "Home");

    // Settings' Navigation and Show grid, the person's (Appearance, opened from the panel's foot): the view cube and the
    // grid, for this view and the next. Display's card holds the file's own alone.
    const display = page.locator("[data-viewer-navbar] button[data-display-settings]");
    await display.click();
    const rows = await page.locator("[data-display-settings-card] [data-settings-row]").evaluateAll(found => found.map(row => row.getAttribute("data-settings-row")));
    if (rows.join() !== "projection,display") failures.push(`navigation: Display's rows are ${rows.join(", ")}`);
    await display.click();
    const settingsDialog = await openSettings(page);
    const grid = settingsDialog.getByRole("switch", { name: "Show grid", exact: true });
    if (await grid.getAttribute("aria-checked") !== "true") failures.push("navigation: a new person's view does not show the grid");
    await grid.click();
    await settingsDialog.locator('[data-setting="navigation"]').getByRole("button", { name: "View cube", exact: true }).click();
    await page.keyboard.press("Escape");
    await settingsDialog.waitFor({ state: "detached" });
    await page.locator("[data-view-cube]").waitFor({ timeout: 10_000 }).catch(() => failures.push("navigation: choosing the view cube drew none"));
    if (await page.locator("[data-nav-gizmo]").count()) failures.push("navigation: the axis balls stayed beside the cube");
    const chosen = await page.waitForFunction(async (url) => { const kept = await (await fetch(url)).json(); return kept.navigation?.gizmo === "cube" && kept.grid?.show === false; },
      `${base}/api/settings`, { timeout: 10_000 }).then(() => true).catch(() => false);
    if (!chosen) failures.push(`navigation: the settings did not keep the view cube and the grid turned off (${JSON.stringify(await settings())})`);
    if (errors.length) failures.push(`navigation: ${errors.join(" | ")}`);
  } finally {
    await context.close();
  }
  // Another view, opened after: the cube the person chose.
  const next = await newPage();
  try {
    await openFile(next.page, "smoke.step");
    await next.page.locator("[data-view-cube]").waitFor({ timeout: 30_000 }).catch(() => {});
    const shown = [await next.page.locator("[data-view-cube]").count(), await next.page.locator("[data-nav-gizmo]").count()];
    if (shown[0] !== 1 || shown[1] !== 0) failures.push(`navigation: the next view did not open with the chosen cube (cube ${shown[0]}, axis balls ${shown[1]})`);
    const nextSettings = await openSettings(next.page);
    const gridShown = await nextSettings.getByRole("switch", { name: "Show grid", exact: true }).getAttribute("aria-checked");
    if (gridShown !== "false") failures.push("navigation: the next view did not hide the grid the person turned off");
    await next.page.keyboard.press("Escape");
    // Put back: the gates after this one open on a new person's settings.
    const reset = await next.page.request.put(`${base}/api/settings`, { headers: { Connection: "close", "content-type": "application/json", "x-cad-viewer": "1" },
      data: { navigation: { gizmo: "axes" }, grid: { show: true } } });
    if (!reset.ok()) failures.push(`navigation: putting the axis balls back answered ${reset.status()}`);
    if (next.errors.length) failures.push(`navigation, the next view: ${next.errors.join(" | ")}`);
    console.log("  navigation: axis balls top-right; a ball, the same ball and Home turn the camera; the cube and the grid turned off kept once chosen");
  } finally {
    await next.context.close();
  }
}

// Every gate here runs in CI; there is no local-only set. Each assertion settles
// on published state rather than a frame rate or a sleep toward a conclusion, so a
// slow software-GL runner is slower, not redder. Picking parts, faces and robot
// links, and driving URDF joints and STEP mates, belong to the packages/ui browser
// specs.
// Each gate runs where its input is given: the runner hands the engine's page's gates their server, and
// the share gate its share once that server has stopped.
/**
 * The page in an app host's frame, whose policy the host writes: the CAD app is this same page. Under the MCP Apps
 * specification's default policy (no `'wasm-unsafe-eval'`) a model is not drawn: the view says the frame does not
 * allow the 3D kernel, and not a byte of the kernel's module is fetched; with `'wasm-unsafe-eval'` and `blob:`
 * Workers, what the CAD app asks a host for, it draws. (The engine's page needs `connect-src 'self'` here, where the
 * CAD app's requests travel through its host instead.)
 */
// A file's document is named as the engine names it (`Path(file).stem`, once, by the page as by the engine): a STEP whose
// products name nothing has its root named by its file's stem, the tree of one with two free shapes too (its roots
// stem1 and stem2), and a name with dots keeps them. What the engine said of each (`--names`: `cad inspect`'s root) is
// what the page's tree names it.
async function namesGate() {
  const named = JSON.parse(fs.readFileSync(args.names, "utf8"));
  const { context, page } = await newPage();
  try {
    for (const { file, root } of named) {
      await openFile(page, file);
      await page.waitForFunction(() => typeof window.__cadXbfLoad?.name === "string", null, { timeout: 60_000 });
      const name = await page.evaluate(() => window.__cadXbfLoad.name);
      if (name !== root) failures.push(`names: ${file}'s tree is named ${JSON.stringify(name)} in the page, ${JSON.stringify(root)} by cad inspect`);
    }
  } finally {
    await context.close();
  }
}

/**
 * A face picked in the page, as a person picks one: Select's filter with Parts unticked (an assembly's press would take a
 * part whole), then a press across the view until one lands; its chip's name and the area its card shows.
 */
async function pickFace(page, points = [[0.5, 0.5], [0.4, 0.5], [0.6, 0.5], [0.5, 0.4], [0.3, 0.5], [0.7, 0.5], [0.5, 0.6]], { filter = true } = {}) {
  // (A single part's filter offers no Parts: its press takes a face already.)
  if (filter) await untickParts(page);
  return pressForFace(page, points);
}

async function untickParts(page) {
  await page.locator("[data-select-filter-trigger]").click();
  await page.locator("[data-select-filter-row]").click();
  const parts = page.locator('[data-select-filter="parts"]');
  if (await parts.waitFor({ timeout: 3000 }).then(() => true, () => false)) await parts.click();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await page.locator("[role=menu]").first().waitFor({ state: "detached" });
}

async function pressForFace(page, points) {
  const box = await page.locator("canvas").first().boundingBox();
  // The points are across the whole view, where a fit frames the model whether the panel is open or not
  // (`lib/fitClearance.js`); one that lands under an open panel, which stands over the picture's left edge, is the
  // panel's, and is not pressed.
  const docked = page.locator('aside[data-panel-overlay="docked"][data-open]:not([hidden])').first();
  const panel = (await docked.count()) ? await docked.boundingBox() : null;
  // The pick's chip in the prompt: a named part's face is its part's name and the face's ordinal; a lone part's, the face.
  const chip = page.locator("button", { has: page.locator("[data-chip-name]") }).or(page.locator("button", { hasText: /face \d+/ })).first();
  const card = page.getByText(/[\d,.]+ mm²/).first();
  // A press that lands on an edge takes the edge (its card a length): the next point is pressed, which replaces it.
  for (const [across, down] of points) {
    const [x, y] = [box.x + box.width * across, box.y + box.height * down];
    if (panel && x <= panel.x + panel.width && y >= panel.y && y <= panel.y + panel.height) continue;
    await page.mouse.click(x, y);
    if (!(await chip.waitFor({ timeout: 3000 }).then(() => true, () => false))) continue;
    const named = chip.locator("[data-chip-name]");
    const part = (await named.count()) ? (await named.innerText()).trim() : null;
    await chip.click();
    if (await card.waitFor({ timeout: 5000 }).then(() => true, () => false)) {
      const area = Number((await card.innerText()).replace(/[^\d.]/g, ""));
      await page.keyboard.press("Escape");
      return { area, part };
    }
    await page.keyboard.press("Escape");
  }
  return null;
}

// A Quick Edit's reference is the contract between the page and the agent: a face picked in the page, copied, names the
// same face to `cad inspect FILE REF` -- the same kind, the same area as the page measured -- for a model (by its id), a
// bare `.xbf` and a STEP whose part is placed twice (the reference names the occurrence picked).
async function referencesGate() {
  const base = args.url.replace(/\/$/, "");
  // The STEP's part is placed twice, side by side: a face picked on each side names its own occurrence.
  const left = [0.45, 0.4, 0.35, 0.3, 0.25, 0.2].map(across => [across, 0.5]);
  const right = [0.55, 0.6, 0.65, 0.7, 0.75, 0.8].map(across => [across, 0.5]);
  const occurrences = [];
  for (const { what, file, points } of [{ what: "model", file: args.plate }, { what: ".xbf", file: "smoke.xbf" },
    { what: "repeated STEP, left", file: "assembly.step", points: left }, { what: "repeated STEP, right", file: "assembly.step", points: right }]) {
    const { context, page } = await newPage();
    try {
      await page.addInitScript(CLIPBOARD_SCRIPT);
      if (what === "model") {
        await page.goto(`${base}/${file}`, { waitUntil: "domcontentloaded" });
        await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
        await page.waitForFunction(() => {
          const bounds = window.__cadModelBounds?.();
          return Array.isArray(bounds?.min) && bounds.min.some((value, axis) => Number(bounds.max[axis]) - Number(value) > 0);
        }, null, { timeout: 120_000 });
        await painted(page);
      } else {
        await openFile(page, file);
      }
      const picked = await pickFace(page, points);
      if (!picked) {
        if (diagnosticDir) await page.screenshot({ path: path.join(diagnosticDir, `diagnostic-refs-${what.replace(/\W+/g, "-")}.png`) }).catch(() => {});
        failures.push(`refs: no face of the ${what} could be picked`);
        continue;
      }
      await page.locator('[data-quick-edit-action="copy"]').click();
      await page.waitForFunction(() => window.__copied.length > 0, null, { timeout: 30_000 });
      const prompt = await page.evaluate(() => window.__copied.at(-1));
      const named = /^File: (.*)$/m.exec(prompt)?.[1] || "";
      const target = named.startsWith('"') ? JSON.parse(named) : named;
      const refs = (/References:\n([\s\S]*?)\n(?:Snapshot JSON|$)/.exec(prompt)?.[1] || "").split("\n").filter(Boolean);
      if (!target || refs.length !== 1) { failures.push(`refs: the ${what}'s copied prompt names ${JSON.stringify({ target, refs })}`); continue; }
      let answer;
      try {
        answer = JSON.parse(execFileSync(args.python, ["-m", "cad._cli", "inspect", target, refs[0], "--json"], { cwd: root, encoding: "utf8", timeout: 120_000 }));
      } catch (error) {
        failures.push(`refs: cad inspect did not resolve the ${what}'s reference ${JSON.stringify(refs[0])}: ${String(error.stdout || error.message).slice(0, 300)}`);
        continue;
      }
      // A face its document names is referred to by its name, any other by its ordinal.
      const ordinal = /face (\d+)$/.test(refs[0]) ? Number(/face (\d+)$/.exec(refs[0])[1]) : answer.ordinal;
      // The occurrence too: the part the page's chip names is the one the engine's path ends at.
      const occurrence = String(answer.path || "").split("/").at(-1);
      if (answer.kind !== "face" || answer.ordinal !== ordinal || (picked.part !== null && occurrence !== picked.part)
        || !(Math.abs(answer.area - picked.area) <= 0.01 * Math.max(1, answer.area))) {
        failures.push(`refs: the ${what}'s reference ${JSON.stringify(refs[0])} is, to cad inspect, ${JSON.stringify({ kind: answer.kind, ordinal: answer.ordinal, area: answer.area, path: answer.path })}; the page picked face ${ordinal} of ${picked.part}, ${picked.area} mm²`);
      }
      if (file === "assembly.step") occurrences.push(String(answer.path || "").split("/").slice(0, -1).join("/"));
      console.log(`  refs: ${what}: ${refs[0].replace(root, "<project>")} -> ${answer.path} face ${answer.ordinal}, ${answer.area} mm² (page ${picked.area})`);
    } finally {
      await context.close();
    }
  }
  if (occurrences.length !== 2 || occurrences[0] === occurrences[1]) {
    failures.push(`refs: the repeated STEP's two picks name ${JSON.stringify(occurrences)}, not one occurrence each`);
  }
}

// A live model's parameter changed on the engine's page: its preview drawn as the value is set, and the value carried
// to the agent by Quick Edit's Params chip, the script left as it was. The row stays writable throughout -- before, over
// the preview and after: a row that turned read-only for a moment would say so in its reason, which is watched the whole
// while. Reset draws the document again.
async function parametersGate() {
  const base = args.url.replace(/\/$/, "");
  const { context, page } = await newPage();
  const size = () => page.evaluate(() => { const b = window.__cadModelBounds?.(); return b ? b.max[0] - b.min[0] : null; });
  const script = path.join(root, ".params", "bar.py");
  try {
    const before = fs.readFileSync(script, "utf8");
    await page.addInitScript(CLIPBOARD_SCRIPT);
    await page.goto(`${base}/${args.bar}`, { waitUntil: "domcontentloaded" });
    await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
    await page.waitForFunction(() => typeof window.__cadXbfLoad?.version === "string" && window.__cadModelBounds?.(), null, { timeout: 120_000 });
    const first = await page.evaluate(() => window.__cadXbfLoad.version);
    const built = await size();
    await page.getByRole("tab", { name: "Params" }).or(page.getByRole("button", { name: "Params" })).first().click();
    const row = page.locator('[data-parameter="length"]');
    await row.waitFor();
    if (await page.getByRole("button", { name: "Save", exact: true }).count()) failures.push("params: the tab offers Save");
    // Every reason the row says, from now on, as it changes.
    await page.evaluate(() => {
      window.__reasons = [];
      const look = () => {
        const found = document.querySelector('[data-parameter="length"]');
        const reason = found ? found.getAttribute("data-parameter-reason") : "(gone)";
        if (window.__reasons.at(-1) !== reason) window.__reasons.push(reason);
      };
      look();
      new MutationObserver(look).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-parameter-reason"] });
      setInterval(look, 25);
    });
    const field = row.locator('input:not([type="range"])').first();
    await field.fill("60");
    await field.press("Enter");
    // The preview: the bar drawn 60 long, the document still the first version.
    await page.waitForFunction(() => window.__cadXbfLoad?.preview === true, null, { timeout: 120_000 });
    await page.waitForFunction(async () => { const b = window.__cadModelBounds?.(); return b && Math.abs(b.max[0] - b.min[0] - 60) < 0.5; }, null, { timeout: 60_000 });
    // Quick Edit's Params chip, and its line in the prompt copied.
    await page.locator("[data-quick-edit-box] [data-quick-edit-parameters]").waitFor({ timeout: 30_000 });
    await page.locator('[data-quick-edit-action="copy"]').click();
    await page.waitForFunction(() => window.__copied.length > 0, null, { timeout: 30_000 });
    const prompt = await page.evaluate(() => window.__copied.at(-1));
    if (!/Parameters chosen in the viewer: length 40 -> 60 \(bar\.py\); set these values in the code and run the script again/.test(prompt)) {
      failures.push(`params: the prompt does not carry the value chosen: ${JSON.stringify(prompt.slice(0, 400))}`);
    }
    // Nothing was written.
    if (fs.readFileSync(script, "utf8") !== before) failures.push("params: the model's script changed");
    // Reset: the document drawn again, the chip gone; it is the first version still.
    await page.locator("button[data-parameters-reset]").click();
    await page.waitForFunction(() => window.__cadXbfLoad && !window.__cadXbfLoad.preview, null, { timeout: 60_000 });
    if (await page.evaluate(() => window.__cadXbfLoad.version) !== first) failures.push("params: the document's version moved");
    await page.waitForFunction(() => { const b = window.__cadModelBounds?.(); return b && Math.abs(b.max[0] - b.min[0] - 40) < 0.5; }, null, { timeout: 60_000 });
    await page.locator("[data-quick-edit-box] [data-quick-edit-parameters]").waitFor({ state: "detached", timeout: 30_000 });
    const reasons = await page.evaluate(() => window.__reasons);
    const after = await size();
    if (Math.abs(built - 40) > 0.5 || Math.abs(after - 40) > 0.5) failures.push(`params: the bar was ${built} long, then ${after}, not 40 both times`);
    if (reasons.some(reason => reason !== null)) failures.push(`params: the row's reason went ${JSON.stringify(reasons)}: it turned read-only on the way`);
    if (!(await row.locator('input:not([type="range"])').first().isEnabled())) failures.push("params: the row is read-only after Reset");
    console.log(`  params: ${built} -> preview 60 -> in the prompt, the script unchanged -> reset ${after}; the row's reasons ${JSON.stringify(reasons)}`);
  } finally {
    await context.close();
  }
}

/** Resolves once `condition()` holds, asking every tenth of a second, or fails saying `what` after `ms`. */
async function until(condition, what, ms = 60_000) {
  const end = Date.now() + ms;
  while (!condition()) {
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await new Promise(resolve => setTimeout(resolve, 100));
  }
}

// A KiCad board and a schematic on the engine's page, each plotted in the page from its project's files, which the
// engine's document read lists (`/api/documents/<id>`) and its file route sends (`/api/documents/<id>/file?name=`):
// never a plot. A sibling's save -- the board's .kicad_pro, written beside it; the schematic's second sheet -- is the
// document's next version, which the page hears and plots again, reading that file alone.
async function kicadGate() {
  const { context, page, errors } = await newPage();
  const asked = [];
  page.on("request", (request) => { const url = new URL(request.url()); asked.push(`${url.pathname}${url.search}`); });
  const settled = surface => page.locator(`[data-${surface}-surface] [aria-busy="false"][data-board-settled="true"]`).first();
  const read = name => asked.filter(line => /^\/api\/documents\/[^/?]+\/file\?/.test(line) && line.endsWith(`name=${encodeURIComponent(name)}`)).length;
  // The document's reads: by its path, or by its id.
  const listings = () => asked.filter(line => /^\/api\/documents(?:\?|\/[^/?]+(?:\?|$))/.test(line)).length;
  // A flat view publishes no 3D bounds: the document's page by its id, then its surface settled.
  const open = async (file) => {
    const base = args.url.replace(/\/$/, "");
    const id = (await (await page.request.get(`${base}/api/documents?path=${encodeURIComponent(path.join(root, file))}`,
      { headers: { Connection: "close" } })).json()).id;
    if (!id) fail(`the engine's read gave ${file} no document id`);
    await page.goto(`${base}/${id}`, { waitUntil: "domcontentloaded", timeout: 60_000 });
  };
  try {
    const folder = path.join(root, ".kicad", "blinky");
    await open(path.join(".kicad", "blinky", "blinky.kicad_pcb"));
    await settled("board").waitFor({ timeout: 120_000 });
    if (!listings()) failures.push("kicad: the board's page read no document");
    if (read("blinky.kicad_pcb") !== 1) failures.push(`kicad: the board's file was read ${read("blinky.kicad_pcb")} times`);
    // Its project file saved beside it: listed, read, and the board plotted again, its own file not read again.
    fs.writeFileSync(path.join(folder, "blinky.kicad_pro"), JSON.stringify({ text_variables: { REV: "B" } }));
    await until(() => read("blinky.kicad_pro") === 1, "the board's page to read its new project file");
    await settled("board").waitFor({ timeout: 60_000 });
    if (read("blinky.kicad_pcb") !== 1) failures.push(`kicad: the board's own file was read again for its sibling's change`);
    if (await page.getByRole("alert").count()) failures.push(`kicad: the board says ${await page.getByRole("alert").first().textContent()}`);

    const sheets = path.join(root, ".kicad", "divider");
    await open(path.join(".kicad", "divider", "divider.kicad_sch"));
    await page.locator('[data-schematic-sheet="/"]').waitFor({ timeout: 120_000 });
    await settled("schematic").waitFor({ timeout: 120_000 });
    const before = read("load.kicad_sch");
    if (before !== 1) failures.push(`kicad: the schematic's second sheet was read ${before} times`);
    // The sheet the root draws, saved while the root is on screen: the root is plotted again from it.
    fs.appendFileSync(path.join(sheets, "load.kicad_sch"), "\n");
    await until(() => read("load.kicad_sch") === before + 1, "the schematic's page to read its changed sheet");
    await settled("schematic").waitFor({ timeout: 60_000 });
    if (await page.getByRole("alert").count()) failures.push(`kicad: the schematic says ${await page.getByRole("alert").first().textContent()}`);
    if (errors.length) failures.push(`kicad: ${errors.join(" | ")}`);
    console.log(`  kicad: the board and the schematic plotted in the page, each again on a sibling's save (${listings()} document reads)`);
  } finally {
    await context.close();
  }
}

// What a person sees when the page's reader cannot do its work, and that each way back works, in this browser:
// - a document past this device's budget (the budget set low through the harness's hook, `__cadViewCoreBudget`, on a
//   2 GB device) is "too large for this device", and the page lives on;
// - a read that runs long (its reader's Worker held from starting) says how long and offers Stop after 10 s; Stop ends
//   the Worker; Retry reads the document;
// - a trap on a pick (the Worker's answer to it made a trap's, as the module's would be) says the model can't be
//   measured now; Retry reads it afresh and picks measure again;
// - a later version whose bytes do not arrive (twice: the page reads it once more by itself) says the latest version
//   couldn't be read over the version on screen; Retry reads it.
async function failuresGate() {
  const base = args.url.replace(/\/$/, "");
  const alert = page => page.getByRole("alert").first();
  const retry = page => page.getByRole("alert").getByRole("button", { name: "Retry", exact: true }).first();
  const drawn = page => page.waitForFunction(() => { const b = window.__cadModelBounds?.(); return Array.isArray(b?.min) && b.min.some((v, i) => b.max[i] - v > 0); }, null, { timeout: 120_000 });
  const idOf = async (page, file) => (await (await page.request.get(`${base}/api/documents?path=${encodeURIComponent(path.join(root, file))}`,
    { headers: { Connection: "close" } })).json()).id;
  // Every case here needs the page's reader at work, so its viewer's store holds nothing and keeps nothing: a document
  // whose every piece is kept is shown with no reader at all (`diskReadGate`).
  const unkept = page => page.route(/\/api\/derived(?:\?|$)/, (route) => {
    const request = route.request();
    if (request.method() !== "POST") return route.fulfill({ status: 200, contentType: "application/json", body: '{"kept":false}' });
    return route.fulfill({ status: 200, contentType: "application/octet-stream", body: Buffer.alloc(4 * request.postDataJSON().ids.length, 0xff) });
  });
  const readerPage = async () => { const opened = await newPage(); await unkept(opened.page); return opened; };

  // Too large for this device.
  {
    const { context, page } = await readerPage();
    try {
      // A budget under the least the read takes (16 MB and 4.5 times the STEP's size, the module's own measure): the
      // page refuses it before it is read. (A small file's read takes barely more than its least need, so the module's
      // own refusal, `out of budget:`, is not met here: the pool's tests hold it to its words.)
      await page.addInitScript(() => {
        Object.defineProperty(navigator, "deviceMemory", { configurable: true, get: () => 2 });
        window.__cadViewCoreBudget = 8 * 2 ** 20;
      });
      await page.goto(`${base}/${await idOf(page, "assembly.step")}`, { waitUntil: "domcontentloaded" });
      await alert(page).waitFor({ timeout: 120_000 });
      await alert(page).getByText("Details").click().catch(() => {});
      const said = await alert(page).innerText();
      if (!/too large for this device/i.test(said) || !/\(8 MB\)/.test(said)) {
        failures.push(`failures: past its budget, the page says ${JSON.stringify(said.slice(0, 400))}`);
      }
      if (await page.evaluate(() => 6 * 7) !== 42) failures.push("failures: the page did not live on past its budget");
      console.log(`  failures: past the budget (8 MB through the hook, on a 2 GB device): ${said.split("\n")[0]}`);
    } finally {
      await context.close();
    }
  }

  // A long read: Stop, then Retry.
  {
    const { context, page } = await readerPage();
    try {
      let hold = true;
      await page.route(/\/assets\/worker-[^/]*\.js$/, async (route) => {
        while (hold) await new Promise(resolve => setTimeout(resolve, 200));
        await route.continue();
      });
      await page.goto(`${base}/${await idOf(page, "smoke.xbf")}`, { waitUntil: "domcontentloaded" });
      const stop = page.locator("[data-viewer-loading-stop]");
      await stop.waitFor({ timeout: 30_000 });
      const line = await page.locator('[data-viewer-loading="true"]').first().innerText();
      if (!/\b1\d s\b/.test(line)) failures.push(`failures: a long read's line says ${JSON.stringify(line)}, not how long it has run`);
      const before = page.workers().length;
      await stop.click();
      await alert(page).waitFor();
      hold = false;
      await page.waitForTimeout(1500);
      // The reader's Worker ended: none of the page's Workers is reading (the held one never started).
      const readers = page.workers().filter(worker => /\/assets\/worker-/.test(worker.url()));
      if (readers.length) failures.push(`failures: Stop left ${readers.length} reader Worker(s) running (of ${before})`);
      const said = await alert(page).innerText();
      if (!/You stopped reading/.test(said)) failures.push(`failures: after Stop the page says ${JSON.stringify(said.slice(0, 200))}`);
      await retry(page).click();
      await drawn(page);
      console.log("  failures: a long read said its time and Stop at 10 s; Stop ended its Worker; Retry drew it");
    } finally {
      await context.close();
    }
  }

  // A read close to this device's memory (the budget, through the hook, just over what the file's least need is
  // twice): the module works slowly there rather than refusing, so the line says why it is slow, beside Stop.
  {
    const { context, page } = await readerPage();
    try {
      const size = fs.statSync(path.join(root, "smoke.xbf")).size;
      // Over the least its read takes (16 MB and 4 times an .xbf's size: never refused before it is read), under twice it.
      await page.addInitScript((bytes) => { window.__cadViewCoreBudget = Math.ceil((16 * 2 ** 20 + 4 * bytes) * 1.5); }, size);
      let hold = true;
      await page.route(/\/assets\/worker-[^/]*\.js$/, async (route) => { while (hold) await new Promise(resolve => setTimeout(resolve, 200)); await route.continue(); });
      await page.goto(`${base}/${await idOf(page, "smoke.xbf")}`, { waitUntil: "domcontentloaded" });
      await page.locator("[data-viewer-loading-stop]").waitFor({ timeout: 30_000 });
      const near = await page.locator("[data-viewer-loading-near]").innerText().catch(() => "");
      if (!/close to this device.s memory/i.test(near)) failures.push(`failures: a read close to the device's memory says ${JSON.stringify(near)}`);
      await page.locator("[data-viewer-loading-stop]").click();
      hold = false;
      console.log(`  failures: a read close to the device's memory said "${near}" beside Stop`);
    } finally {
      await context.close();
    }
  }

  // A trap on a pick, then Retry.
  {
    const { context, page } = await readerPage();
    try {
      await openFile(page, "smoke.xbf");
      for (const worker of page.workers().filter(each => /\/assets\/worker-/.test(each.url()))) {
        await worker.evaluate(() => {
          const post = self.postMessage.bind(self);
          let once = true;
          self.postMessage = (message, transfer) => post(once && message?.ok && message.result && "ordinal" in message.result
            ? (once = false, { id: message.id, ok: false, error: "RuntimeError: unreachable", fault: true }) : message, transfer);
        });
      }
      // The pick's measures are asked as it is made: the trap answers them, the card is said, and the chip changes under
      // a press (so the pick is not waited on here).
      page.setDefaultTimeout(8_000);
      const trapped = await pickFace(page).catch(() => null);
      page.setDefaultTimeout(60_000);
      if (!trapped) {
        await page.waitForFunction(() => /measured right now/.test(document.querySelector('[role="alert"]')?.innerText || ""), null, { timeout: 30_000 }).catch(() => {});
        const said = await alert(page).innerText().catch(() => "");
        if (!/can.t be measured right now/.test(said)) failures.push(`failures: a trap on a pick says ${JSON.stringify(said.slice(0, 200))}`);
        const read = await page.evaluate(() => window.__cadXbfLoad);
        await page.keyboard.press("Escape");
        await page.getByRole("alert").getByRole("button", { name: "Retry", exact: true }).first().click();
        // Read afresh: a new load record, the alert gone; then a press as before (Parts still unticked).
        await page.waitForFunction((was) => window.__cadXbfLoad && window.__cadXbfLoad !== was && !document.querySelector('[role="alert"]'), read, { timeout: 60_000 })
          .catch(() => page.waitForFunction(() => !document.querySelector('[role="alert"]'), null, { timeout: 30_000 }));
        await page.waitForTimeout(2000);
        if (diagnosticDir) await page.screenshot({ path: path.join(diagnosticDir, "diagnostic-failures-retried.png") }).catch(() => {});
        // The face picked before the trap is still selected: a press elsewhere on the plate picks it afresh, and its
        // card measures it (the new reader answering).
        const box = await page.locator("canvas").first().boundingBox();
        let again = null;
        for (const across of [0.62, 0.38, 0.7]) {
          await page.mouse.click(box.x + box.width * across, box.y + box.height * 0.55);
          const chip = page.locator("button", { has: page.locator("[data-chip-name]") }).or(page.locator("button", { hasText: /face \d+/ })).first();
          if (!(await chip.waitFor({ timeout: 4000 }).then(() => true, () => false))) continue;
          await page.waitForTimeout(500);
          await chip.click({ force: true }).catch(() => {});
          const card = page.getByText(/[\d,.]+ mm²/).first();
          if (await card.waitFor({ timeout: 8000 }).then(() => true, () => false)) { again = { area: Number((await card.innerText()).replace(/[^\d.]/g, "")) }; break; }
          await page.keyboard.press("Escape");
        }
        if (diagnosticDir) await page.screenshot({ path: path.join(diagnosticDir, "diagnostic-failures-repicked.png") }).catch(() => {});
        if (!again) failures.push("failures: after Retry a pick still measures nothing");
        console.log(`  failures: a trap on a pick said "${said.split("\n")[0]}"; Retry measured again (${again?.area} mm²)`);
      } else {
        failures.push("failures: the trapped pick measured all the same");
      }
    } finally {
      await context.close();
    }
  }

  // A REAL damaged file (`.fail/damaged.xbf`: the runner's mutation the module traps on as it opens it), opened in the
  // same page as a good one: the damaged one says it could not be read, Retry reads it once more and no more, and the
  // good one, back on screen, is the same reader's, untouched and measuring. In the full Chromium, as a person's browser
  // is: Playwright's headless shell ends the whole page on a WebAssembly memory trap, in a Worker or not, where Chromium
  // throws it (`RuntimeError: memory access out of bounds`) to the code that ran it.
  {
    const full = await chromium.launch({ channel: "chromium", headless: true, args: browserFlags });
    const context = await full.newContext({ viewport, deviceScaleFactor: 1,
      extraHTTPHeaders: process.env.VIEWER_TEST_TOKEN ? { Authorization: `Bearer ${process.env.VIEWER_TEST_TOKEN}` } : {} });
    const page = await context.newPage();
    await unkept(page);
    page.setDefaultTimeout(60_000);
    page.on("crash", () => failures.push("failures: the page crashed reading a damaged file"));
    await page.addInitScript(MODEL_BOUNDS_SCRIPT);
    await page.addInitScript(MEASURE_SCRIPT);
    try {
      await openFile(page, "smoke.xbf");
      await page.evaluate(() => { window.__goodCore = window.__cadXbfLoad.core; });
      const damaged = await idOf(page, ".fail/damaged.xbf");
      // Each read of it by the page's reader (its bytes are the page's after the first: a Retry reads them again from there).
      const reads = () => page.evaluate(() => window.__goodCore.stats.opened + window.__goodCore.stats.failed);
      // Within the page (its own reader): the app follows the address as its links do.
      await page.evaluate((id) => { history.pushState(null, "", `/${id}`); dispatchEvent(new PopStateEvent("popstate")); }, damaged);
      await page.waitForFunction(() => /could not be read/i.test(document.querySelector('[role="alert"]')?.innerText || ""), null, { timeout: 60_000 });
      const said = (await alert(page).innerText()).split("\n")[0];
      if (!/The model could not be read/.test(said)) failures.push(`failures: a damaged file says ${JSON.stringify(said)}`);
      const sameReader = await page.evaluate(() => window.__cadXbfLoad?.core === window.__goodCore || !window.__cadXbfLoad);
      const before = await reads();
      await retry(page).click();
      await page.waitForFunction(() => /could not be read/i.test(document.querySelector('[role="alert"]')?.innerText || ""), null, { timeout: 60_000 });
      await page.waitForTimeout(10_000);
      const after = await reads();
      if (after - before !== 1) failures.push(`failures: Retry of a damaged file read it ${after - before} times (it must read it once, and stop)`);
      await page.evaluate(() => history.back());
      await drawn(page);
      const stats = await page.evaluate(() => ({ same: window.__cadXbfLoad?.core === window.__goodCore, failed: window.__cadXbfLoad?.core?.stats?.failed }));
      if (!stats.same) failures.push("failures: the good document came back with another reader");
      const measured = await pickFace(page);
      if (!measured) failures.push("failures: after a damaged file failed, the good one measures nothing");
      console.log(`  failures: a damaged file (a real trap) said "${said}"; Retry read it ${after - before} more time(s) and stopped; `
        + `the good one, same reader (${sameReader}), measured ${measured?.area} mm², reader failures ${stats.failed}`);
    } finally {
      await context.close();
      await full.close();
    }
  }

  // A later version whose bytes do not arrive, then Retry.
  {
    const { context, page } = await readerPage();
    try {
      await openFile(page, ".fail/late.xbf");
      const first = await page.evaluate(() => window.__cadXbfLoad.version);
      let refuse = true;
      await page.route(/\/api\/documents\/[^/]+\/file\?/, route => (refuse ? route.abort("failed") : route.continue()));
      const file = path.join(root, ".fail", "late.xbf");
      const later = new Date(Date.now() + 5_000);
      fs.utimesSync(file, later, later);
      await page.waitForFunction(() => /latest version/i.test(document.querySelector('[role="alert"]')?.innerText || ""), null, { timeout: 120_000 });
      if (await page.evaluate(() => window.__cadXbfLoad.version) !== first) failures.push("failures: the version on screen changed though none was read");
      refuse = false;
      await retry(page).click();
      await page.waitForFunction((v) => window.__cadXbfLoad?.version && window.__cadXbfLoad.version !== v, first, { timeout: 120_000 });
      console.log("  failures: a later version that did not arrive was said over the one on screen; Retry read it");
    } finally {
      await context.close();
    }
  }
}

/** A GLB's scene name, its root nodes' names and their children's: what an export names a document by. */
function glbNames(bytes) {
  if (bytes.length < 20 || bytes.toString("latin1", 0, 4) !== "glTF" || bytes.readUInt32LE(4) !== 2 || bytes.readUInt32LE(8) !== bytes.length
    || bytes.toString("latin1", 16, 20) !== "JSON") return null;
  const gltf = JSON.parse(bytes.toString("utf8", 20, 20 + bytes.readUInt32LE(12)));
  const scene = gltf.scenes[gltf.scene ?? 0];
  return { scene: scene.name ?? null, roots: scene.nodes.map((at) => gltf.nodes[at].name ?? null),
    children: scene.nodes.map((at) => (gltf.nodes[at].children || []).map((child) => gltf.nodes[child].name ?? null)) };
}

// A STEP shared (`cad share`), opened with no engine from the share service under its content security policy: its own
// bytes read by the view core in the page, a face picked, each of its exports made in the page and checked by its
// bytes (a STEP, a binary STL, a 3MF's package, a GLB named as `cad export`'s is, a STEP's .xbf), Download files; and
// the page reads the document once, its view and its exports alike.
async function stepShareGate() {
  for (const file of args.shareStep.split(",").filter(Boolean)) await kernelShare(file);
}

async function kernelShare(file) {
  const shared = JSON.parse(fs.readFileSync(file, "utf8"));
  if (shared.ok !== true || typeof shared.view !== "string") fail(`--share-step names no share the command made: ${file}`);
  // A STEP's share is named by its file's name, a model's by its file's stem.
  const engine = JSON.parse(fs.readFileSync(args.names, "utf8")).find(({ file: named }) => [path.basename(named), path.basename(named, ".xbf")]
    .includes(shared.document?.name));
  if (!engine) fail(`--names says nothing of the shared ${JSON.stringify(shared.document?.name)}`);
  const step = shared.document.kind === "step";
  const link = new URL(shared.view);
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const errors = [];
  await context.route("**/*", (route) => (new URL(route.request().url()).origin === link.origin ? route.continue() : route.abort("blockedbyclient")));
  const page = await context.newPage();
  page.setDefaultTimeout(60_000);
  page.on("pageerror", (error) => errors.push(`page: ${error.message || error}`));
  page.on("console", (message) => { if (message.type() === "error") errors.push(`console: ${message.text()}`); });
  await page.addInitScript(MODEL_BOUNDS_SCRIPT);
  await page.addInitScript(MEASURE_SCRIPT);
  await page.addInitScript(CSP_VIOLATIONS_SCRIPT);
  try {
    const answer = await page.goto(link.href, { waitUntil: "domcontentloaded" });
    const policy = answer?.headers()["content-security-policy"] || "";
    await page.locator('[data-slot="cad-file-view"] [aria-busy="false"]').first().waitFor({ timeout: 120_000 });
    await page.waitForFunction(() => {
      const bounds = window.__cadModelBounds?.();
      return Array.isArray(bounds?.min) && bounds.min.some((value, axis) => Number(bounds.max[axis]) - Number(value) > 0);
    }, null, { timeout: 120_000 });
    await painted(page);
    const drawn = coverage(PNG.sync.read(await page.locator("canvas").first().screenshot()));
    if (drawn < 0.02) failures.push(`step-share: ${shared.document.name}: no foreground model region (${drawn.toFixed(4)})`);
    results.push({ format: "step-share", coverage: drawn });
    if (!/(?:^|;\s*)connect-src 'self'/.test(policy)) failures.push(`step-share: ${shared.document.name}: the page's policy is not the service's: ${JSON.stringify(policy)}`);
    const name = await page.evaluate(() => window.__cadXbfLoad?.name);
    if (name !== engine.root) failures.push(`step-share: ${shared.document.name}: the tree is named ${JSON.stringify(name)}, ${JSON.stringify(engine.root)} by cad inspect`);
    // A face picked shows its facts, measured by the view core in the page.
    if (!(await pickFace(page, [0.5, 0.4, 0.6, 0.35, 0.65, 0.3, 0.7, 0.25, 0.75].map(across => [across, 0.5])))) {
      failures.push(`step-share: ${shared.document.name}: no face of ${shared.document.name} could be picked`);
    }
    // Its four exports, made in the page by the view core, each checked by its bytes.
    const check = {
      step: bytes => bytes.toString("latin1", 0, 13) === "ISO-10303-21;",
      stl: bytes => bytes.length >= 134 && bytes.length === 84 + 50 * bytes.readUInt32LE(80),
      threemf: bytes => bytes.toString("latin1", 0, 2) === "PK" && bytes.includes(Buffer.from("3D/3dmodel.model")),
      glb: bytes => JSON.stringify(glbNames(bytes)) === JSON.stringify(engine.glb),
      // A STEP's .xbf, written in the page by the view core (cad_xbf): a BinXCAF document's file.
      ...(step ? { xbf: bytes => bytes.toString("latin1", 0, 7) === "BINFILE" } : {}),
    };
    for (const format of Object.keys(check)) {
      await page.getByTestId("file-actions").click();
      await page.locator("[data-export-menu]").click();
      await page.locator(`[data-export-format="${format}"]`).waitFor({ timeout: 30_000 });
      if (format === "step") {
        const offered = await page.locator("[data-export-format]").evaluateAll(found => found.map(item => item.getAttribute("data-export-format")));
        const formats = step ? ["step", "stl", "threemf", "glb", "xbf"] : ["step", "stl", "threemf", "glb", "original"];
        if (JSON.stringify(offered) !== JSON.stringify(formats)) failures.push(`step-share: ${shared.document.name}: Export offers ${JSON.stringify(offered)}`);
      }
      const [download] = await Promise.all([page.waitForEvent("download", { timeout: 120_000 }), page.locator(`[data-export-format="${format}"]`).click()]);
      const bytes = fs.readFileSync(await download.path());
      if (!check[format](bytes)) {
        failures.push(`step-share: ${shared.document.name}: the ${format} export (${JSON.stringify(download.suggestedFilename())}, ${bytes.length} bytes) is not one`
          + (format === "glb" ? `: names ${JSON.stringify(glbNames(bytes))}, cad export's ${JSON.stringify(engine.glb)}` : ""));
      }
      await page.locator('[role="menu"]').first().waitFor({ state: "detached", timeout: 30_000 }).catch(() => page.keyboard.press("Escape"));
    }
    // The view and every export read the one document: it was opened once, under the one name.
    const opened = await page.evaluate(() => window.__cadXbfLoad?.core?.stats?.opened);
    if (opened !== 1) failures.push(`step-share: ${shared.document.name}: the view and its exports opened the document ${opened} times, not once`);
    // Its page offers its file by its exports, as it is: no Download files.
    await page.getByTestId("file-actions").click();
    await page.locator("[data-export-menu]").waitFor({ timeout: 30_000 });
    if (await page.locator("[data-share-files]").count()) {
      failures.push(`step-share: ${shared.document.name}: the page offers Download files beside its exports`);
    }
    await page.keyboard.press("Escape");
    // An export past the device's budget refuses that export alone, said in its own words: the model on screen stays,
    // and is neither "too large" nor unmeasurable. (The module's refusal, `out of budget:`, made the answer to the GLB
    // the reader's Worker writes next.)
    if (step) {
      for (const worker of page.workers().filter(each => /\/assets\/worker-/.test(each.url()))) {
        await worker.evaluate(() => {
          const post = self.postMessage.bind(self);
          self.postMessage = (message, transfer) => post(message?.ok && message.result instanceof Uint8Array
            && String.fromCharCode(...message.result.subarray(0, 4)) === "glTF"
            ? { id: message.id, ok: false, error: "cad_export_bytes: out of budget: writing the document needs more than its budget", budget: true } : message, transfer);
        });
      }
      await page.keyboard.press("Escape");
      await page.locator('[role="menu"]').first().waitFor({ state: "detached", timeout: 10_000 }).catch(() => {});
      await page.getByTestId("file-actions").click();
      await page.locator("[data-export-menu]").click();
      await page.locator('[data-export-format="glb"]').click();
      const toast = page.getByText(/Writing it as a file of .* needs more memory than the viewer's CAD reader may take on this device/).first();
      if (!(await toast.waitFor({ timeout: 30_000 }).then(() => true, () => false))) failures.push(`step-share: ${shared.document.name}: an export past the budget said nothing of its own`);
      await page.keyboard.press("Escape");
      const alerted = await page.getByRole("alert").filter({ hasText: /too large for this device|can.t be measured right now/ }).count();
      if (alerted) failures.push(`step-share: ${shared.document.name}: an export past the budget failed the model on screen`);
      // The reader failed no document for it: the one on screen is open still.
      const failed = await page.evaluate(() => window.__cadXbfLoad?.core?.stats?.failed);
      if (failed !== 0) failures.push(`step-share: ${shared.document.name}: an export past the budget failed ${failed} document(s)`);
    }
    const violations = await page.evaluate(() => window.__cspViolations || []);
    if (violations.length) failures.push(`step-share: ${shared.document.name}: the page broke its policy: ${JSON.stringify(violations.slice(0, 3))}`);
    if (errors.length) failures.push(`step-share: ${shared.document.name}: ${errors.slice(0, 3).join("; ")}`);
    console.log(`  step-share: ${shared.document.name} drawn, picked, exported (${Object.keys(check).join(", ")}), opened ${opened}x`);
  } finally {
    await context.close();
  }
}

async function framePolicyGate() {
  const defaults = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    + "font-src 'self' data:; media-src 'self' data:; connect-src 'self' data: blob:";
  const policies = [["default", defaults, false], ["kernel", `${defaults.replace("script-src 'self'", "script-src 'self' 'wasm-unsafe-eval'")}; worker-src 'self' blob:`, true]];
  for (const [name, policy, draws] of policies) {
    const { context, page, errors } = await newPage();
    const modules = [];
    try {
      await context.route(/\/[0-9a-f-]{36}$/, async (route) => {
        // Fetched from Node like openFile's requests, so closed from first use for the same reason.
        const answer = await route.fetch({ headers: { ...route.request().headers(), Connection: "close" } });
        await route.fulfill({ response: answer, headers: { ...answer.headers(), "content-security-policy": policy } });
      });
      page.on("request", (request) => { if (/\.wasm$/.test(request.url())) modules.push(request.url()); });
      if (draws) {
        await openFile(page, "smoke.xbf");
      } else {
        const base = args.url.replace(/\/$/, "");
        const id = (await (await page.request.get(`${base}/api/documents?path=${encodeURIComponent(path.join(root, "smoke.xbf"))}`,
          { headers: { Connection: "close" } })).json()).id;
        await page.goto(`${base}/${id}`, { waitUntil: "domcontentloaded" });
        const card = page.getByRole("alert");
        await card.waitFor({ timeout: 60_000 });
        const said = await card.innerText();
        if (!/The 3D kernel can.t run here/.test(said) || !/doesn.t allow the viewer.s 3D kernel/.test(said)) failures.push(`frame ${name}: the card says ${JSON.stringify(said.slice(0, 300))}`);
        if (modules.length) failures.push(`frame ${name}: the page fetched ${modules.join(", ")} though its frame refuses WebAssembly`);
        // What the policy refused is the page's own probe, said on the card: nothing else failed.
        for (const error of errors.splice(0)) if (!/wasm-unsafe-eval|WebAssembly|Content Security Policy/i.test(error)) failures.push(`frame ${name}: ${error}`);
      }
      if (draws && !modules.length) failures.push(`frame ${name}: no module fetched, yet the model drew`);
      if (draws) for (const error of errors) failures.push(`frame ${name}: ${error}`);
    } finally {
      await context.close();
    }
  }
}

// The engine stopped under an open page: the model stays drawn and turns under the pointer, the navbar says "Not live",
// an action that needs the engine (the file menu's Copy link) says so in one line beside the menu's button, and with
// the engine started again the page is live by itself, the model drawn, no mark. Last of the gates the engine serves:
// it leaves the engine running, as it found it.
async function liveGate() {
  const { context, page, errors } = await newPage();
  const cad = (...command) => execFileSync(args.python, ["-m", ...command], { cwd: root, encoding: "utf8", timeout: 120_000, stdio: "pipe" });
  let stopped = false;
  try {
    await page.addInitScript(CLIPBOARD_SCRIPT);
    const canvas = await openFile(page, "smoke.stl");
    const drawn = coverage(PNG.sync.read(await canvas.screenshot()));
    if (await page.locator("[data-not-live]").count()) failures.push("live: a page whose engine answers is marked not live");
    const heard = errors.length;
    cad("cad._cli.engine_verbs", "stop");
    stopped = true;
    await page.locator("[data-not-live]").waitFor({ timeout: 30_000 });
    // Nothing over the page: the model is on screen, as drawn, and turns.
    if (await page.locator('[role="alert"]').count()) failures.push(`live: something was said over the page: ${await page.locator('[role="alert"]').first().innerText()}`);
    const still = coverage(PNG.sync.read(await canvas.screenshot()));
    if (still < Math.max(0.01, drawn * 0.5)) failures.push(`live: the model left the screen with the engine (${still.toFixed(4)} of ${drawn.toFixed(4)})`);
    // A drag turns it, as ever: the camera's own account, once it has come to rest.
    const before = await cameraState(page);
    const box = await canvas.boundingBox();
    await page.mouse.move(box.x + box.width * 0.4, box.y + box.height * 0.5);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * 0.4 + 180, box.y + box.height * 0.5 + 70, { steps: 12 });
    await page.mouse.up();
    await page.waitForFunction(() => window.__cadCamera?.()?.settling === false, null, { timeout: 30_000 });
    await cameraMoved(page, before, "live: orbit with the engine stopped");
    const mark = page.locator("[data-not-live]");
    const markBox = await mark.boundingBox();
    const navbarBox = await page.locator("[data-viewer-navbar]").boundingBox();
    if (!markBox || !navbarBox || markBox.y < navbarBox.y || markBox.y + markBox.height > navbarBox.y + navbarBox.height) failures.push("live: the mark is not in the navbar");
    if ((await mark.innerText()).trim() !== "Not live") failures.push(`live: the mark says ${JSON.stringify(await mark.innerText())}`);
    // An action that needs the engine says so beside its control, once, and the page asks nothing again for it.
    await page.getByTestId("file-actions").click();
    await page.getByRole("menuitem", { name: "Copy link", exact: true }).click();
    const line = page.locator("[data-unreachable-line]");
    await line.waitFor({ timeout: 30_000 });
    if ((await line.innerText()).trim() !== "This needs CAD, which this page can’t reach right now.") failures.push(`live: the action's line says ${JSON.stringify(await line.innerText())}`);
    const lineBox = await line.boundingBox();
    const menuBox = await page.getByTestId("file-actions").boundingBox();
    if (!lineBox || !menuBox || lineBox.y < menuBox.y + menuBox.height || lineBox.y > menuBox.y + menuBox.height + 24) failures.push("live: the line does not stand under the control used");
    if (await line.count() !== 1) failures.push("live: more than one line");
    // The engine's absence is the browser's to log (a refused connection), never the page's error.
    const own = errors.splice(heard).filter(error => !/ERR_CONNECTION_REFUSED|Failed to load resource|net::ERR_/.test(error));
    errors.push(...own);
    // The document the engine stopped under, marked: the page loaded again by the engine's new start has no mark.
    const address = page.url();
    await page.evaluate(() => { window.__cadBeforeRestart = true; });
    // On the port the page was served from, as an engine started again takes the port it had.
    cad("cad._cli", "server", "start", "--port", new URL(args.url).port);
    stopped = false;
    // Back: another start of the engine, so the page reloads into the same document once it is clean, live
    // (`apps/web/src/host/useEngine.ts`). The old document is live again a moment before the reload replaces it, so
    // the wait is for the new document (no mark), across the navigation, never on the old one.
    try {
      await page.waitForFunction(() => !window.__cadBeforeRestart && !document.querySelector("[data-not-live]")
        && document.querySelector('[data-slot="cad-file-view"] [aria-busy="false"]') && Boolean(window.__cadModelBounds?.()),
      null, { timeout: 120_000 });
    } catch (error) {
      const seen = await page.evaluate(() => ({ reloaded: !window.__cadBeforeRestart, notLive: Boolean(document.querySelector("[data-not-live]")),
        busy: document.querySelector('[data-slot="cad-file-view"] [aria-busy]')?.getAttribute("aria-busy") ?? null,
        bounds: Boolean(window.__cadModelBounds?.()), address: location.href })).catch(failed => ({ evaluate: String(failed) }));
      throw new Error(`the page was not back on a new document, live and drawn: ${JSON.stringify(seen)} (${error.message})`);
    }
    if (page.url() !== address) failures.push(`live: the page came back at ${page.url()}, not ${address}`);
    await painted(page);
    const back = coverage(PNG.sync.read(await page.locator("canvas").first().screenshot()));
    if (back < 0.01) failures.push(`live: nothing drawn once the engine was back (${back.toFixed(4)})`);
    if (errors.length) failures.push(`live: ${errors.slice(0, 3).join("; ")}`);
    console.log("  live: smoke.stl kept and turned with the engine stopped, marked not live, Copy link said it needs CAD, live again once it started");
  } finally {
    if (stopped) cad("cad._cli", "server", "start", "--port", new URL(args.url).port);
    await context.close();
  }
}

const gates = [
  ["format", formatGate, "url"],
  ["frame", framePolicyGate, "url"],
  ["camera", modeCameraGate, "url"],
  ["navigation", navigationGate, "url"],
  ["prompt", promptGate, "plate"],
  ["names", namesGate, ["url", "names"]],
  ["refs", referencesGate, ["url", "plate", "python"]],
  ["params", parametersGate, ["url", "bar", "dir"]],
  ["kicad", kicadGate, ["url", "dir"]],
  ["failures", failuresGate, ["url", "dir"]],
  ["reader", readerWroteGate, ["url", "dir", "python"]],
  ["share", shareGate, "share"],
  ["step-share", stepShareGate, ["shareStep", "names"]],
  ["dxf-share", dxfShareGate, "shareDxf"],
  ["robot-reach", robotReachGate, ["url", "dir"]],
  ["local", localDxfGate, ["url", "dir"]],
  ["live", liveGate, ["url", "dir", "python"]],
];

if (args.only && !gates.some(([name]) => name === args.only)) fail(`unknown --only gate: ${args.only} (${gates.map(([name]) => name).join(", ")})`);
const given = needs => [].concat(needs).every(key => args[key]);
const selected = gates.filter(([name, , needs]) => (!args.only || name === args.only) && given(needs));
if (!selected.length) fail(`the ${args.only} gate needs ${[].concat(gates.find(([name]) => name === args.only)[2]).map(key => `--${key.replace(/[A-Z]/g, c => `-${c.toLowerCase()}`)}`).join(" and ")}`);
try {
  for (const [name, gate] of selected) {
    const startedAt = Date.now();
    const failuresBefore = failures.length;
    activeGate = name;
    console.log(`  [gate ${name}] starting`);
    try {
      await gate();
    } catch (error) {
      failures.push(`${name}: ${error.stack || error.message || error}`);
      console.error(`  [gate ${name}] failed: ${error.message || error}`);
    }
    const addedFailures = failures.length - failuresBefore;
    console.log(`  [gate ${name}] ${addedFailures ? `FAIL (${addedFailures})` : "PASS"} ${((Date.now() - startedAt) / 1000).toFixed(1)}s`);
  }
} finally {
  await browser.close();
}

if (plotAsked.length) failures.push(`a page asked for a plot, which the page makes itself: ${plotAsked.join(", ")}`);
for (const result of results) console.log(`  ${result.format.padEnd(5)} framebuffer coverage ${result.coverage.toFixed(4)}`);
if (failures.length) {
  console.error("viewer browser failures:");
  for (const failure of failures) console.error(`  - ${failure}`);
  process.exit(1);
}
console.log(`viewer browser e2e: PASS (${selected.map(([name]) => name).join(", ")})`);

