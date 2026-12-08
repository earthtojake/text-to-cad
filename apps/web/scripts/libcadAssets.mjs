// The view core beside the viewer's page: `libcad/` in the build -- its module, `libcad.wasm`
// (packages/libcad/dist/, built by packages/libcad/scripts/core.sh, never committed), which reads an `.xbf` or a
// STEP and writes a STEP, an STL, a 3MF and a GLB -- and a manifest naming it, by a name holding its digest
// (`libcad.<16 hex>.wasm`, so it is served as immutable) and its SHA-256, which the page reads (never from a cache)
// before it reads a kernel document (`@cad/core`'s `createViewCoreAt`; the module's Worker is bundled with the page's
// scripts). Whatever serves the build serves this folder as any other file of it: the dev server, and cad's viewer
// and the CAD app, from cad's runtime (scripts/bundle/pages.sh keeps it). The hosted service's deploy builds its
// page without one: it makes what a page draws of a document itself, and offers no parameter preview. The module
// links Open CASCADE Technology, so its licence goes with it: the notice,
// the GNU LGPL 2.1 and the Open CASCADE exception (packages/libcad/licenses, the files libcad's wheel carries too).
//
// A page draws a model or a drawing from what its server made of it (a computer's viewer, the hosted service), and
// asks this module only for what no server made: a parameter's preview, and a document of a server that makes
// nothing of it. A build with no module built is a build whose page does neither (it says so, in one line, where
// one is asked for): the build says so too, and `CAD_VIEWCORE=required` (the builds that are shipped with cad's
// viewer: the packaged bundles) makes it a failure.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// The licence texts beside the module, by the names they are shipped under: OCCT's own files at tag V8_0_1.
export const VIEW_CORE_LICENCES = Object.freeze(["LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt"]);
// The notice that the module uses OCCT, beside them.
export const VIEW_CORE_NOTICE = "NOTICE.txt";

/** Where a checkout's build of the module is. */
export const viewCoreModulePath = (repoRoot) => path.join(repoRoot, "packages/libcad/dist/libcad.wasm");

/**
 * What the build adds under `libcad/`, by its path there: each a file's bytes; null where no module is built (a
 * failure under `CAD_VIEWCORE=required`).
 */
export function viewCoreAssets(repoRoot, env = process.env) {
  const wasm = viewCoreModulePath(repoRoot);
  if (!fs.existsSync(wasm)) {
    if (env.CAD_VIEWCORE === "required") {
      throw new Error(`${wasm} is not built, and this build must ship the view core: build it with packages/libcad/scripts/wasm.sh`);
    }
    return null;
  }
  const bytes = fs.readFileSync(wasm);
  const sha256 = crypto.createHash("sha256").update(bytes).digest("hex");
  // Named by its content (`libcad.<digest>.wasm`): a server sends it as immutable, so a browser keeps it, and the
  // code it compiled from it, across visits, and a new build is a new name.
  const module = { wasm: `libcad.${sha256.slice(0, 16)}.wasm`, sha256, bytes: bytes.byteLength };
  const files = { [module.wasm]: bytes };
  // The module is shipped with its licence or not at all: a texts' file gone is the build's failure.
  for (const name of [VIEW_CORE_NOTICE, ...VIEW_CORE_LICENCES]) {
    files[name] = fs.readFileSync(path.join(repoRoot, "packages/libcad/licenses", name));
  }
  files["manifest.json"] = Buffer.from(JSON.stringify({ module, notice: VIEW_CORE_NOTICE, licences: VIEW_CORE_LICENCES }));
  return files;
}

const TYPES = { ".wasm": "application/wasm", ".json": "application/json", ".txt": "text/plain; charset=utf-8" };

/** The vite plugin: the files emitted into the build, and served under `/libcad/` by the dev server. */
export function viewCoreAssetsPlugin(repoRoot) {
  return {
    name: "cad-viewer-viewcore",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const at = String(request.url || "").split("?")[0];
        if (!at.startsWith("/libcad/")) return next();
        const files = viewCoreAssets(repoRoot);
        const file = files?.[at.slice("/libcad/".length)];
        if (!file) { response.statusCode = 404; response.end("no view core is built here"); return; }
        response.setHeader("content-type", TYPES[path.extname(at)] || "application/octet-stream");
        response.end(file);
      });
    },
    generateBundle() {
      const files = viewCoreAssets(repoRoot);
      if (!files) {
        this.warn(
          `no view core is built (${viewCoreModulePath(repoRoot)}): this build's page draws no parameter preview, ` +
            "and no model or drawing of a server that makes nothing of it",
        );
        return;
      }
      for (const [name, source] of Object.entries(files)) this.emitFile({ type: "asset", fileName: `libcad/${name}`, source });
    },
  };
}
