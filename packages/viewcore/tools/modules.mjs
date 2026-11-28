// The view core's modules checked as the page loads them: each one compiles, instantiates under the page's own host
// (hosts/web/viewcore.js, which refuses a module of another ABI) and does what its build does -- the lean module
// (viewcore.wasm) reads no STEP and writes none, the step module (viewcore-step.wasm) both. What packaging gates on:
// a wheel, a page's build, a release that ships them.
//
//   node tools/modules.mjs LEAN.wasm STEP.wasm     (each by its file name: viewcore.wasm, viewcore-step.wasm)
//
// One line per module, its ABI, what it can do, its size and SHA-256; the exit status is 1 where one is not what
// its name says.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { basename } from "node:path";

import { ABI, Core } from "../hosts/web/viewcore.js";

const EXPECTED = {
  "viewcore.wasm": { writeStep: false, readStep: false },
  "viewcore-step.wasm": { writeStep: true, readStep: true },
};
const files = process.argv.slice(2);
if (!files.length) {
  console.error("usage: node tools/modules.mjs LEAN.wasm STEP.wasm");
  process.exit(2);
}
let failed = false;
for (const file of files) {
  const name = basename(file);
  try {
    const bytes = readFileSync(file);
    const core = await Core.instantiate(new WebAssembly.Module(bytes), { log: () => {} });
    const expected = EXPECTED[name];
    if (!expected) throw new Error(`no view core module is named ${name}`);
    for (const [what, wanted] of Object.entries(expected)) {
      if (core.can[what] !== wanted) throw new Error(`it ${wanted ? "cannot" : "can"} ${what}, which ${name} ${wanted ? "does" : "does not"}`);
    }
    const sha256 = createHash("sha256").update(bytes).digest("hex");
    console.log(`${name}: ABI ${core.x.vc_abi_version()} (the host's ${ABI}), can ${JSON.stringify(core.can)}, ${bytes.length} bytes, sha256 ${sha256}`);
  } catch (error) {
    failed = true;
    console.error(`${name}: ${error?.message || error}`);
  }
}
process.exit(failed ? 1 : 0);
