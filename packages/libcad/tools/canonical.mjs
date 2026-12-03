// The module held to the vectors of the canonical form (include/libcad.h's cad_canonical, hosts/web/libcad.js's
// canonical): each vector's bytes have the form the vector says, byte for byte, or are refused in its line, and the
// form taken again is itself or what the vector says. The vectors every build of the library answers, the native
// one in tests/python/packages/libcad/test_libcad.py.
//
//   node tools/canonical.mjs --wasm MODULE.wasm VECTORS.json
//
// One line; the exit status is 1 where a vector is answered otherwise, each named.
import { readFileSync } from "node:fs";
import { loadCore } from "../hosts/node/libcad.mjs";

const args = process.argv.slice(2);
const option = (name) => { const at = args.indexOf(name); return at < 0 ? undefined : args.splice(at, 2)[1]; };
const wasm = option("--wasm");
if (!wasm || args.length !== 1) {
  console.error("usage: node tools/canonical.mjs --wasm MODULE.wasm VECTORS.json");
  process.exit(2);
}
const { vectors } = JSON.parse(readFileSync(args[0], "utf8"));
const unhex = (text) => new Uint8Array(Buffer.from(text, "hex"));
/** A vector's bytes: hexadecimal, or a list of pieces, each hexadecimal or [times, hexadecimal] repeated. */
const given = (said) => {
  if (typeof said === "string") return unhex(said);
  const pieces = said.map((piece) => (typeof piece === "string" ? [1, unhex(piece)] : [piece[0], unhex(piece[1])]));
  const out = new Uint8Array(pieces.reduce((sum, [times, bytes]) => sum + times * bytes.length, 0));
  let at = 0;
  for (const [times, bytes] of pieces) for (let i = 0; i < times; i++, at += bytes.length) out.set(bytes, at);
  return out;
};
const hex = (bytes) => Buffer.from(bytes).toString("hex");

const core = await loadCore(wasm);
const wrong = [];
let refused = 0;
for (const vector of vectors) {
  let made = null, line = null;
  try { made = core.canonical(given(vector.bytes)); } catch (error) { line = String(error?.message ?? error); }
  if ("refused" in vector) {
    refused += 1;
    if (line !== `cad_canonical: ${vector.refused}`) wrong.push(`${vector.name}: ${line ?? "answered"}, not refused as "${vector.refused}"`);
    continue;
  }
  if (made === null) { wrong.push(`${vector.name}: ${line}`); continue; }
  if (hex(made) !== vector.canonical) { wrong.push(`${vector.name}: another form`); continue; }
  if (hex(core.canonical(made)) !== (vector.again ?? vector.canonical)) wrong.push(`${vector.name}: another form when taken again`);
}
for (const line of wrong) console.error(line);
if (wrong.length || vectors.length < 90) {
  console.error(`${wrong.length} of ${vectors.length} vectors of the canonical form answered otherwise`);
  process.exit(1);
}
console.log(`${vectors.length} vectors of the canonical form: ${vectors.length - refused} answered byte for byte, ${refused} refused in their lines`);
