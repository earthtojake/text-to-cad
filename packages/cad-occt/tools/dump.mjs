// Run the view core module under Node on .xbf files and write what it answers, in bench/reference.py's layout, as
// tools/smoke.py writes the native build's: so tools/compare.py holds the module against the native build.
//
//   node tools/dump.mjs [--wasm dist/cad-occt.wasm] [--picks 100] [--exports] OUT_DIR FILE.xbf|FILE.step [...]
//
// Per document, in OUT_DIR/<file stem>/: structure.json, timing.json, parts/<index>/{key, shape.bin, mesh.xbm,
// unmeshed.json, elements.json, groups.json, measure.json}, and with --exports exports/{step,stl,threemf,glb}. Parts
// sharing a key hold the same files. Each part's shape bytes are opened by themselves too (vc_open_shape) and must
// answer what the document's part does, byte for byte (it exits 1 where one differs), as tools/smoke.py holds the
// native build's. timing.json: seconds per stage (compile and instantiate, open, structure, then shape bytes,
// mesh, elements and measure summed over the distinct keys, each export), vc_fact's median over seeded random picks
// and the module's memory at the end. A fresh instance per document, one thread. Needs Node 22 or later.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { basename, extname, join, resolve } from "node:path";
import { performance } from "node:perf_hooks";

import { Core, DEFAULT_WASM, EXPORTS, NODE_MAJOR } from "../hosts/node/viewcore.mjs";

const args = process.argv.slice(2);
let wasm = DEFAULT_WASM, picks = 100, exports = false;
const rest = [];
for (let at = 0; at < args.length; at += 1) {
  if (args[at] === "--wasm") wasm = args[++at];
  else if (args[at] === "--picks") picks = Number(args[++at]);
  else if (args[at] === "--exports") exports = true;
  else if (args[at] === "--help" || args[at] === "-h") {
    console.log("node tools/dump.mjs [--wasm dist/cad-occt.wasm] [--picks 100] [--exports] OUT_DIR FILE.xbf|FILE.step [...]");
    process.exit(0);
  } else rest.push(args[at]);
}
if (rest.length < 2) {
  console.error("usage: node tools/dump.mjs [--wasm PATH] [--picks N] [--exports] OUT_DIR FILE.xbf|FILE.step [...]");
  process.exit(2);
}
if (Number(process.versions.node.split(".")[0]) < NODE_MAJOR) {
  console.error(`the view core needs Node ${NODE_MAJOR} or later (this is ${process.versions.node})`);
  process.exit(2);
}
const [outRoot, ...files] = rest;
const module = new WebAssembly.Module(readFileSync(wasm));
const median = (values) => {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
};
// The same seeded picks for every host (a 32-bit linear congruential generator).
function random(seed) {
  let state = seed >>> 0;
  return (n) => { state = (Math.imul(state, 1664525) + 1013904223) >>> 0; return state % n; };
}

for (const file of files) {
  const path = resolve(file);
  const stem = basename(path, extname(path));
  const out = join(outRoot, stem);
  const timing = {};
  let t = performance.now();
  const core = await Core.instantiate(module, { log: (_fd, line) => process.stderr.write(`[core] ${line}\n`) });
  timing.instantiate_s = (performance.now() - t) / 1000;
  t = performance.now();
  const doc = /\.(step|stp)$/i.test(path) ? core.openStep(readFileSync(path), stem) : core.openXbf(readFileSync(path), stem);
  timing.open_s = (performance.now() - t) / 1000;
  t = performance.now();
  const structure = doc.structureBytes();
  timing.structure_s = (performance.now() - t) / 1000;
  mkdirSync(out, { recursive: true });
  writeFileSync(join(out, "structure.json"), structure);
  const { prototypes, instances } = JSON.parse(new TextDecoder().decode(structure));
  const stages = { shape_bytes_s: 0, mesh_s: 0, elements_s: 0, measure_s: 0 };
  const done = new Map();
  const counts = [];
  const names = ["shape.bin", "mesh.xbm", "unmeshed.json", "elements.json", "groups.json", "measure.json"];
  for (const { index, key } of prototypes) {
    const folder = join(out, "parts", String(index));
    mkdirSync(folder, { recursive: true });
    writeFileSync(join(folder, "key"), key);
    if (done.has(key)) {
      for (const name of names) copyFileSync(join(done.get(key), name), join(folder, name));
      continue;
    }
    for (const [stage, call, name] of [["shape_bytes_s", "shapeBytes", "shape.bin"], ["mesh_s", "mesh", "mesh.xbm"],
      ["elements_s", "elementsBytes", "elements.json"], ["measure_s", "measureBytes", "measure.json"]]) {
      t = performance.now();
      const body = doc[call](index);
      stages[stage] += (performance.now() - t) / 1000;
      writeFileSync(join(folder, name), body);
    }
    writeFileSync(join(folder, "groups.json"), doc.groupsBytes(index));
    writeFileSync(join(folder, "unmeshed.json"), doc.unmeshedBytes(index));
    const part = core.openShape(doc.shapeBytes(index));
    try {
      const same = (a, b) => Buffer.from(a).equals(Buffer.from(b));
      for (const [call, name] of [["shapeBytes", "shape.bin"], ["mesh", "mesh.xbm"], ["unmeshedBytes", "unmeshed.json"],
        ["elementsBytes", "elements.json"], ["groupsBytes", "groups.json"], ["measureBytes", "measure.json"]]) {
        if (!same(part[call](0), readFileSync(join(folder, name)))) {
          throw new Error(`part ${index}'s shape bytes opened alone answer ${call} otherwise than the document`);
        }
      }
      if (!same(part.factBytes(0, 0, 1), doc.factBytes(index, 0, 1))) {
        throw new Error(`part ${index}'s shape bytes opened alone answer a face's facts otherwise than the document`);
      }
    } finally {
      part.close();
    }
    const elements = JSON.parse(readFileSync(join(folder, "elements.json"), "utf8"));
    counts.push([index, Object.keys(elements.faces).length, Object.keys(elements.edges).length,
      Object.keys(elements.vertices).length]);
    done.set(key, folder);
  }
  Object.assign(timing, stages);
  const next = random(1), picked = [];
  for (let n = 0; n < picks && counts.length; n += 1) {
    const [index, ...sizes] = counts[next(counts.length)];
    const kinds = [0, 1, 2].filter(kind => sizes[kind]);
    const kind = kinds[next(kinds.length)];
    t = performance.now();
    doc.factBytes(index, kind, 1 + next(sizes[kind]));
    picked.push((performance.now() - t) / 1000);
  }
  if (picked.length) timing.fact_median_s = median(picked);
  if (exports) {
    mkdirSync(join(out, "exports"), { recursive: true });
    for (const format of Object.keys(EXPORTS)) {
      t = performance.now();
      writeFileSync(join(out, "exports", format), doc.exportBytes(format));
      timing[`${format}_s`] = (performance.now() - t) / 1000;
    }
  }
  doc.close();
  timing.memory_mb = core.memoryBytes / 2 ** 20;
  for (const name of Object.keys(timing)) timing[name] = Math.round(timing[name] * 1e6) / 1e6;
  Object.assign(timing, { parts: prototypes.length, keys: done.size, instances: instances.length });
  writeFileSync(join(out, "timing.json"), JSON.stringify(timing));
  console.log(JSON.stringify({ file: basename(path), ...timing }));
}
