// Node loader of the view core (cad-occt.wasm), for the package's checks: the browser host's own loader and WASI
// shim (../web/viewcore.js), with the module read from a file. The same module and the same shim, so a page and
// Node answer the same bytes.
//
//   import { loadCore } from "./viewcore.mjs";
//   const core = await loadCore();                      // ../../dist/cad-occt.wasm, or loadCore(path)
//   const doc = core.openXbf(fs.readFileSync("m.xbf"), "m");
//   doc.structure(); doc.mesh(0); doc.exportBytes("step"); doc.close();
//
// The checks run on Node 22, the repository's: an earlier Node is refused in one line.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { Core, Doc, EXPORTS, ViewCoreError } from "../web/viewcore.js";

export { Core, Doc, EXPORTS, ViewCoreError };

/** The Node this host needs, by its major version. */
export const NODE_MAJOR = 22;

/** Where the build puts the module (scripts/core.sh). */
export const DEFAULT_WASM = fileURLToPath(new URL("../../dist/cad-occt.wasm", import.meta.url));
/** And the step build's (`scripts/core.sh step`): the lean module's and a STEP opened and written. */
export const STEP_WASM = fileURLToPath(new URL("../../dist/cad-occt-step.wasm", import.meta.url));

/** The core loaded from `path`; its log lines (the module's stdout and stderr) go to `log(fd, line)`, stderr by default. */
export async function loadCore(path = DEFAULT_WASM, { log = (_fd, line) => process.stderr.write(`[core] ${line}\n`) } = {}) {
  const major = Number(process.versions.node.split(".")[0]);
  if (major < NODE_MAJOR) {
    throw new ViewCoreError(`the view core's checks need Node ${NODE_MAJOR} or later (this is ${process.versions.node})`);
  }
  return Core.load(readFileSync(path), { log });
}
