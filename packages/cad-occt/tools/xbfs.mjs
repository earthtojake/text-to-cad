// Each STEP opened by the module and written as the .xbf `cad export FILE.step OUT.xbf` writes (include/viewcore.h's
// vc_xbf, hosts/web/viewcore.js's xbfBytes), to a folder as <stem>.xbf, or <stem>.xbf.refused with the core's line:
// what scripts/test/test-cad-occt.sh reads back and holds to the native build's.
//
//   node tools/xbfs.mjs --wasm MODULE.wasm --release RELEASE --out DIR FILE.step...
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { basename, extname, join } from "node:path";
import { loadCore } from "../hosts/node/viewcore.mjs";

const args = process.argv.slice(2);
const option = (name) => { const at = args.indexOf(name); return at < 0 ? undefined : args.splice(at, 2)[1]; };
const wasm = option("--wasm"), out = option("--out"), release = option("--release") ?? "";
if (!wasm || !out || !args.length) {
  console.error("usage: node tools/xbfs.mjs --wasm MODULE.wasm --release RELEASE --out DIR FILE.step...");
  process.exit(2);
}
mkdirSync(out, { recursive: true });
for (const file of args) {
  const stem = basename(file, extname(file));
  const core = await loadCore(wasm);  // an instance of its own per file, as the page reads one
  const target = join(out, `${stem}.xbf`);
  try {
    const doc = core.openStep(readFileSync(file), stem);
    try { writeFileSync(target, doc.xbfBytes(release)); } finally { doc.close(); }
  } catch (error) {
    writeFileSync(`${target}.refused`, `${error.message}\n`);
  }
}
console.log(`${args.length} .xbf files written to ${out}`);
