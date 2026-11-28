// The view core beside the viewer's page: `viewcore/` in the build -- the module (packages/viewcore/dist/viewcore.wasm,
// built by packages/viewcore/scripts/core.sh, never committed), the step module beside it where it is built
// (dist/viewcore-step.wasm: the module's and a STEP opened and written, which the page loads only for those), and a
// manifest naming each and its SHA-256, which the
// page reads before it reads a kernel document (`@cad/core`'s `createViewCoreAt`; the module's Worker is bundled
// with the page's scripts). Every server of the page serves it from there: the engine's viewer, the share service
// (which copies this build) and, through its tunnel, the CAD app. The module links Open CASCADE Technology, so its
// licence goes with it: the notice, the GNU LGPL 2.1 and the Open CASCADE exception (packages/viewcore/licenses),
// beside the module wherever the build is shipped (the server's runtime, so the wheel; the share service).
//
// A build with no module built is a build whose page opens no kernel document (it says so, in one line, where one
// is opened): the build says so too, and `CAD_VIEWCORE=required` (the packaged builds') makes it a failure.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// The licence texts beside the module, by the names they are shipped under: OCCT's own files at tag V8_0_1.
export const VIEW_CORE_LICENCES = Object.freeze(["LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"]);

const NOTICE = `viewcore.wasm and viewcore-step.wasm use Open CASCADE Technology (OCCT) 8.0.1, under the GNU Lesser General Public
License version 2.1 (LICENSE_LGPL_21.txt, beside this file) with the Open CASCADE exception version 1.0
(OCCT_LGPL_EXCEPTION.txt, beside this file). OCCT's source, tag V8_0_1, unchanged, is at
https://github.com/Open-Cascade-SAS/OCCT; the view core's own source (MIT) and the scripts that build the
module from that source are in text-to-cad's packages/viewcore. You may modify the view core and relink it
with a modified OCCT.
`;

/** Where a checkout's build of the module is. */
export const viewCoreModulePath = repoRoot => path.join(repoRoot, "packages/viewcore/dist/viewcore.wasm");
/** And of the step module's. */
export const viewCoreStepModulePath = repoRoot => path.join(repoRoot, "packages/viewcore/dist/viewcore-step.wasm");

const described = (name, bytes) => ({ wasm: name, sha256: crypto.createHash("sha256").update(bytes).digest("hex"), bytes: bytes.byteLength });

/**
 * What the build adds under `viewcore/`, by its path there: each a file's bytes; null where no module is built (a
 * failure under `CAD_VIEWCORE=required`).
 */
export function viewCoreAssets(repoRoot, env = process.env) {
  const wasm = viewCoreModulePath(repoRoot);
  if (!fs.existsSync(wasm)) {
    if (env.CAD_VIEWCORE === "required") {
      throw new Error(`${wasm} is not built, and this build must ship the view core: run packages/viewcore/scripts/core.sh`);
    }
    return null;
  }
  const module = fs.readFileSync(wasm);
  const files = { "viewcore.wasm": module, "NOTICE.txt": Buffer.from(NOTICE) };
  const stepPath = viewCoreStepModulePath(repoRoot);
  if (!fs.existsSync(stepPath) && env.CAD_VIEWCORE === "required") {
    throw new Error(`${stepPath} is not built, and this build must ship the view core: run packages/viewcore/scripts/core.sh`);
  }
  const step = fs.existsSync(stepPath) ? fs.readFileSync(stepPath) : null;
  if (step) files["viewcore-step.wasm"] = step;
  // The module is shipped with its licence or not at all: a texts' file gone is the build's failure.
  for (const name of VIEW_CORE_LICENCES) files[name] = fs.readFileSync(path.join(repoRoot, "packages/viewcore/licenses", name));
  files["manifest.json"] = Buffer.from(JSON.stringify({
    ...described("viewcore.wasm", module), ...(step ? { step: described("viewcore-step.wasm", step) } : {}),
    notice: "NOTICE.txt", licences: VIEW_CORE_LICENCES,
  }));
  return files;
}

const TYPES = { ".wasm": "application/wasm", ".json": "application/json", ".txt": "text/plain; charset=utf-8" };

/** The vite plugin: the files emitted into the build, and served under `/viewcore/` by the dev server. */
export function viewCoreAssetsPlugin(repoRoot) {
  return {
    name: "cad-viewer-viewcore",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const at = String(request.url || "").split("?")[0];
        if (!at.startsWith("/viewcore/")) return next();
        const files = viewCoreAssets(repoRoot);
        const file = files?.[at.slice("/viewcore/".length)];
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
      for (const [name, source] of Object.entries(files)) this.emitFile({ type: "asset", fileName: `viewcore/${name}`, source });
    },
  };
}
