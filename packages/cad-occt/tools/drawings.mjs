// Each DXF's drawing as the module answers it (include/viewcore.h, vc_drawing), written to a folder by the file's
// name: what scripts/test/test-cad-occt.sh holds the package's library to, byte for byte.
//
//   node tools/drawings.mjs --wasm MODULE.wasm --out DIR FILE.dxf...
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";
import { loadCore } from "../hosts/node/viewcore.mjs";

const args = process.argv.slice(2);
const option = (name) => { const at = args.indexOf(name); return at < 0 ? undefined : args.splice(at, 2)[1]; };
const wasm = option("--wasm"), out = option("--out");
if (!wasm || !out || !args.length) {
  console.error("usage: node tools/drawings.mjs --wasm MODULE.wasm --out DIR FILE.dxf...");
  process.exit(2);
}
mkdirSync(out, { recursive: true });
for (const file of args) {
  const core = await loadCore(wasm);  // an instance of its own per drawing, as the page reads one
  let answer;
  try {
    answer = core.openDxf(readFileSync(file)).drawingBytes();
  } catch (error) {
    answer = new TextEncoder().encode(`refused: ${error.message}\n`);
  }
  writeFileSync(join(out, `${basename(file)}.json`), answer);
}
console.log(`${args.length} drawings written to ${out}`);
