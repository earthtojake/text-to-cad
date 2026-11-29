// The view core beside the viewer's page: `cad-occt/` in the build -- its two modules (packages/cad-occt/dist/, built
// by packages/cad-occt/scripts/core.sh, never committed): `cad-occt.wasm`, the lean one every `.xbf` is read by, and
// `cad-occt-step.wasm`, the same with OCCT's STEP toolkit, which reads a STEP and writes one -- and a manifest naming
// each, by a name holding its digest (`cad-occt.<16 hex>.wasm`, so it is served as immutable) and its SHA-256, which
// the page reads (never from a cache) before it reads a kernel document (`@cad/core`'s `createViewCoreAt`; the module's Worker is bundled
// with the page's scripts). Every server of the page serves it from there: the engine's viewer, the share service
// (which copies this build) and, through its tunnel, the CAD app. The module links Open CASCADE Technology, so its
// licence goes with it: the notice, the GNU LGPL 2.1 and the Open CASCADE exception (packages/cad-occt/licenses),
// beside the module wherever the build is shipped (the server's runtime, so the wheel; the share service).
//
// A build with no lean module built is a build whose page opens no kernel document, and one with no step module opens
// no STEP (each says so, in one line, where one is opened): the build says so too, and `CAD_VIEWCORE=required` (the
// packaged builds') makes either a failure.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// The licence texts beside the module, by the names they are shipped under: OCCT's own files at tag V8_0_1.
export const VIEW_CORE_LICENCES = Object.freeze(["LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"]);

const NOTICE = `cad-occt.wasm uses Open CASCADE Technology (OCCT) 8.0.1, under the GNU Lesser General Public
License version 2.1 (LICENSE_LGPL_21.txt, beside this file) with the Open CASCADE exception version 1.0
(OCCT_LGPL_EXCEPTION.txt, beside this file). OCCT's source, tag V8_0_1, unchanged, is at
https://github.com/Open-Cascade-SAS/OCCT; the view core's own source (MIT) and the scripts that build the
module from that source are in text-to-cad's packages/cad-occt. You may modify the view core and relink it
with a modified OCCT.
`;

/** Where a checkout's build of each module is, by the page's name for it. */
export const VIEW_CORE_MODULES = Object.freeze({ lean: "cad-occt.wasm", step: "cad-occt-step.wasm" });
export const viewCoreModulePath = (repoRoot, name = VIEW_CORE_MODULES.lean) => path.join(repoRoot, "packages/cad-occt/dist", name);

/**
 * What the build adds under `cad-occt/`, by its path there: each a file's bytes; null where no module is built (a
 * failure under `CAD_VIEWCORE=required`).
 */
export function viewCoreAssets(repoRoot, env = process.env) {
  const wasm = viewCoreModulePath(repoRoot);
  if (!fs.existsSync(wasm)) {
    if (env.CAD_VIEWCORE === "required") {
      throw new Error(`${wasm} is not built, and this build must ship the view core: run packages/cad-occt/scripts/core.sh`);
    }
    return null;
  }
  const files = { "NOTICE.txt": Buffer.from(NOTICE) };
  const modules = {};
  for (const [variant, name] of Object.entries(VIEW_CORE_MODULES)) {
    const at = viewCoreModulePath(repoRoot, name);
    if (!fs.existsSync(at)) {
      if (env.CAD_VIEWCORE === "required") throw new Error(`${at} is not built, and this build must ship the view core: run packages/cad-occt/scripts/core.sh`);
      continue;
    }
    const module = fs.readFileSync(at);
    const sha256 = crypto.createHash("sha256").update(module).digest("hex");
    // Named by its content (`cad-occt.<digest>.wasm`): a server sends it as immutable, so a browser keeps it, and the
    // code it compiled from it, across visits, and a new build is a new name.
    const file = name.replace(/\.wasm$/, `.${sha256.slice(0, 16)}.wasm`);
    files[file] = module;
    modules[variant] = { wasm: file, sha256, bytes: module.byteLength };
  }
  // The module is shipped with its licence or not at all: a texts' file gone is the build's failure.
  for (const name of VIEW_CORE_LICENCES) files[name] = fs.readFileSync(path.join(repoRoot, "packages/cad-occt/licenses", name));
  files["manifest.json"] = Buffer.from(JSON.stringify({ modules, notice: "NOTICE.txt", licences: VIEW_CORE_LICENCES }));
  return files;
}

const TYPES = { ".wasm": "application/wasm", ".json": "application/json", ".txt": "text/plain; charset=utf-8" };

/** The vite plugin: the files emitted into the build, and served under `/cad-occt/` by the dev server. */
export function viewCoreAssetsPlugin(repoRoot) {
  return {
    name: "cad-viewer-viewcore",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const at = String(request.url || "").split("?")[0];
        if (!at.startsWith("/cad-occt/")) return next();
        const files = viewCoreAssets(repoRoot);
        const file = files?.[at.slice("/cad-occt/".length)];
        if (!file) { response.statusCode = 404; response.end("no view core is built here"); return; }
        response.setHeader("content-type", TYPES[path.extname(at)] || "application/octet-stream");
        response.end(file);
      });
    },
    generateBundle() {
      const files = viewCoreAssets(repoRoot);
      if (!files) {
        this.warn(`no view core is built (${viewCoreModulePath(repoRoot)}): this build's page opens no model, .xbf or STEP`);
        return;
      }
      if (!JSON.parse(files["manifest.json"]).modules.step) {
        this.warn(`no step module of the view core is built (${viewCoreModulePath(repoRoot, VIEW_CORE_MODULES.step)}): this build's page opens no STEP`);
      }
      for (const [name, source] of Object.entries(files)) this.emitFile({ type: "asset", fileName: `cad-occt/${name}`, source });
    },
  };
}
