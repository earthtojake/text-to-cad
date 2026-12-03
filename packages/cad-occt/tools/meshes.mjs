// Each mesh file converted to the other two kinds by the module (include/viewcore.h's vc_convert_mesh, through the
// page's wrapper, packages/core's meshConversion.js), written to a folder as <file>.<kind>, or <file>.<kind>.refused
// with the core's line: what scripts/test/test-cad-occt.sh holds the native build to, byte for byte.
//
//   node tools/meshes.mjs --wasm MODULE.wasm --out DIR FILE.stl|FILE.3mf|FILE.glb...
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { basename, extname, join } from "node:path";
import { loadCore } from "../hosts/node/viewcore.mjs";
import { MESH_FORMATS, convertMesh } from "../../core/src/lib/xbf/meshConversion.js";

const args = process.argv.slice(2);
const option = (name) => { const at = args.indexOf(name); return at < 0 ? undefined : args.splice(at, 2)[1]; };
const wasm = option("--wasm"), out = option("--out");
if (!wasm || !out || !args.length) {
  console.error("usage: node tools/meshes.mjs --wasm MODULE.wasm --out DIR FILE.stl|FILE.3mf|FILE.glb...");
  process.exit(2);
}
mkdirSync(out, { recursive: true });
let written = 0;
for (const file of args) {
  const from = extname(file).slice(1).toLowerCase();
  for (const to of MESH_FORMATS.filter(kind => kind !== from)) {
    const core = await loadCore(wasm);  // an instance of its own per file, as the page reads one
    const target = join(out, `${basename(file)}.${to}`);
    try {
      writeFileSync(target, convertMesh(core.instance.exports, readFileSync(file), { from, to, name: basename(file) }));
    } catch (error) {
      writeFileSync(`${target}.refused`, `${error.message}\n`);
    }
    written += 1;
  }
}
console.log(`${written} conversions written to ${out}`);
