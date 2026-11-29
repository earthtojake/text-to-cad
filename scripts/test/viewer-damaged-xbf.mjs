#!/usr/bin/env node
// A damaged copy of an engine document that the view core traps on as it opens it, for the browser suite's failures
// gate: the file's bytes mutated as `packages/viewcore/tools/mutate.mjs` mutates them (the same seeded generator: bits
// flipped, the file cut short, 32-bit fields made huge), each candidate opened by a fresh instance of the lean module in
// a thread of its own, the first that traps kept. Deterministic for the same file and module.
//
//   node scripts/test/viewer-damaged-xbf.mjs MODULE.wasm FILE.xbf OUT.xbf
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

const HOST = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../packages/viewcore/hosts/web/viewcore.js");
const MODES = ["flip", "cut", "huge", "numbers"];

function mutate(original, mode, seed, n) {
  let state = (seed * 7919 + n * 104729 + MODES.indexOf(mode) * 15485863) & 0x7fffffff;
  const random = () => { state = (Math.imul(state, 1103515245) + 12345) & 0x7fffffff; return state / 0x7fffffff; };
  let bytes = original.slice();
  if (mode === "flip") {
    for (let k = 0, flips = 1 + Math.floor(random() * 8); k < flips; k += 1) bytes[Math.floor(random() * bytes.length)] ^= 1 << Math.floor(random() * 8);
  } else if (mode === "cut") {
    bytes = bytes.slice(0, Math.floor(random() * bytes.length));
  } else {
    for (let k = 0; k < 4; k += 1) bytes.set([0xff, 0xff, 0xff, 0x7f], Math.floor(random() * (bytes.length - 4)));
  }
  return bytes;
}

if (!isMainThread) {
  const { Core, isFault } = await import(HOST);
  try {
    const core = await Core.instantiate(workerData.module, { log() {} });
    core.openXbf(workerData.bytes, "damaged").structure();
    parentPort.postMessage("ok");
  } catch (error) {
    parentPort.postMessage(isFault(error) ? "trapped" : "refused");
  }
} else {
  const [wasm, file, out] = process.argv.slice(2);
  if (!out) { console.error("usage: node scripts/test/viewer-damaged-xbf.mjs MODULE.wasm FILE.xbf OUT.xbf"); process.exit(2); }
  const module = new WebAssembly.Module(readFileSync(wasm));
  const original = new Uint8Array(readFileSync(file));
  const open = bytes => new Promise((resolve) => {
    const worker = new Worker(new URL(import.meta.url), { workerData: { module, bytes } });
    const timer = setTimeout(() => { void worker.terminate(); resolve("hang"); }, 10_000);
    worker.once("message", (outcome) => { clearTimeout(timer); void worker.terminate(); resolve(outcome); });
    worker.once("error", () => { clearTimeout(timer); resolve("crashed"); });
  });
  for (let n = 0; n < 400; n += 1) for (const mode of ["flip", "huge", "cut"]) {
    const bytes = mutate(original, mode, 1, n);
    if (await open(bytes) === "trapped") {
      writeFileSync(out, bytes);
      console.log(`${path.basename(out)}: ${path.basename(file)} mutated (${mode} ${n}), which the module traps on as it opens it`);
      process.exit(0);
    }
  }
  console.error(`no mutation of ${file} traps the module as it opens it`);
  process.exit(1);
}
