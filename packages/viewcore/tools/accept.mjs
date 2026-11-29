// What the view core makes of each file, for the acceptance parity (tools/accept.py): each file opened by a fresh
// instance of its module (an .xbf the lean one, a STEP the step one) in a thread of its own, its structure read, and
// every part measured. One line of JSON a file, in the order given:
//   {"file", "outcome": "ok" | "refused" | "trapped" | "hang" | "crashed", "error", "parts", "names", "keys",
//    "measures": [{"box", "volume"}...]}
//
//   node tools/accept.mjs --lean viewcore.wasm --step viewcore-step.wasm [--deadline SECONDS] FILE...
import { readFileSync } from "node:fs";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

if (!isMainThread) {
  const { Core, isFault } = await import("../hosts/web/viewcore.js");
  const { module, bytes, step } = workerData;
  const row = { outcome: "ok" };
  try {
    const core = await Core.instantiate(module, { log() {} });
    const doc = step ? core.openStep(bytes, "") : core.openXbf(bytes, "");
    const structure = doc.structure();
    row.parts = structure.prototypes.length;
    row.names = structure.prototypes.map((part) => part.name ?? null);
    row.keys = structure.prototypes.map((part) => part.key ?? null);
    row.measures = structure.prototypes.map((_, part) => {
      const measured = doc.measure(part);
      return { box: measured.box, volume: measured.volume };
    });
  } catch (error) {
    row.outcome = isFault(error) ? "trapped" : "refused";
    row.error = String(error?.message || error).split("\n")[0].slice(0, 300);
  }
  parentPort.postMessage(row);
} else {
  const args = process.argv.slice(2);
  const option = (name, fallback) => { const at = args.indexOf(name); return at < 0 ? fallback : args.splice(at, 2)[1]; };
  const lean = option("--lean"), step = option("--step"), deadline = Number(option("--deadline", 60));
  if (!lean || !step || !args.length) {
    console.error("usage: node tools/accept.mjs --lean viewcore.wasm --step viewcore-step.wasm [--deadline SECONDS] FILE...");
    process.exit(2);
  }
  const modules = { xbf: new WebAssembly.Module(readFileSync(lean)), step: new WebAssembly.Module(readFileSync(step)) };
  for (const file of args) {
    const isStep = /\.(step|stp)$/i.test(file);
    const row = await new Promise((resolve) => {
      const worker = new Worker(new URL(import.meta.url), {
        workerData: { module: modules[isStep ? "step" : "xbf"], bytes: new Uint8Array(readFileSync(file)), step: isStep },
        resourceLimits: { maxOldGenerationSizeMb: 512 },
      });
      const timer = setTimeout(() => { worker.terminate(); resolve({ outcome: "hang", error: `past ${deadline} s` }); },
        deadline * 1000);
      worker.once("message", (found) => { clearTimeout(timer); worker.terminate(); resolve(found); });
      worker.once("error", (error) => { clearTimeout(timer); resolve({ outcome: "crashed", error: String(error?.message || error) }); });
    });
    console.log(JSON.stringify({ file, ...row }));
  }
}
