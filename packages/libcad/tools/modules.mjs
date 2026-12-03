// The view core's module checked as the page loads it: it compiles, instantiates under the page's own host
// (hosts/web/libcad.js, which refuses a module of another ABI) and exports every function the ABI declares
// (include/libcad.h), a STEP's read and write among them. What packaging gates on: a wheel, a page's build, a
// release that ships it.
//
//   node tools/modules.mjs libcad.wasm
//
// One line, its ABI, its size and SHA-256; the exit status is 1 where it is not what the ABI says.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { basename } from "node:path";

import { ABI, Core } from "../hosts/web/libcad.js";

const DECLARED = [...new Set(readFileSync(new URL("../include/libcad.h", import.meta.url), "utf8").match(/\bcad_[a-z0-9_]*(?=\()/g))];
const files = process.argv.slice(2);
if (files.length !== 1) {
  console.error("usage: node tools/modules.mjs libcad.wasm");
  process.exit(2);
}
const file = files[0], name = basename(file);
try {
  if (name !== "libcad.wasm") throw new Error(`the view core's module is libcad.wasm, not ${name}`);
  const bytes = readFileSync(file);
  const core = await Core.instantiate(new WebAssembly.Module(bytes), { log: () => {} });
  const missing = DECLARED.filter(fn => typeof core.x[fn] !== "function");
  if (missing.length) throw new Error(`it does not export ${missing.join(", ")}, which the ABI declares`);
  const sha256 = createHash("sha256").update(bytes).digest("hex");
  console.log(`${name}: ABI ${core.x.cad_abi_version()} (the host's ${ABI}), ${DECLARED.length} functions, ${bytes.length} bytes, sha256 ${sha256}`);
} catch (error) {
  console.error(`${name}: ${error?.message || error}`);
  process.exit(1);
}
