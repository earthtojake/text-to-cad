// The view core given damaged files: a fixed, seeded set of mutations of each file, each read by a fresh instance of
// the module in a thread of its own, and every outcome held to what may happen and what may not.
//
//   node tools/mutate.mjs --wasm MODULE.wasm --format xbf|step|dxf [--count N] [--seeds S,S...] [--most-traps RATE]
//                         [--most-hangs RATE] FILE...
//
// Mutations, in turn, of each file: bits flipped (one to eight), the file cut short, four 32-bit fields made huge
// (0x7fffffff), and for a STEP or a DXF its numbers changed now and then (one in fifty given another of up to nine
// digits). Each read opens the document and asks for its structure, then of every part its mesh, table, groups and
// measure, then the four exports; a DXF's, its drawing. An outcome is one of:
//   ok       it opened and every answer read as JSON
//   refused  the module said why in one line
//   trapped  the module trapped (OCCT reading what the file broke); the page lets that instance go
//   hang     a read past DEADLINE_SECONDS, which the page's deadline stops, that instance let go too
// and never:
//   invalid  an answer that is no JSON
//   memory   a module past MEMORY_CAP
//   crashed  the thread itself failed (a JavaScript error, Node out of memory): no outcome the page can hold
// The bars are a small fixture's: each read here takes well under a second and a few tens of MB honestly, and the
// module refuses past its own budget (256 MiB for a small file, README.md "Memory"), so a read past 10 s or a module
// past 320 MiB (the budget, the reserve its unwinding may take and the module's own 16 MiB) is a damaged file the core
// let run. The exit status is 1 on any of those three, or where more than --most-traps of the reads trapped or more
// than --most-hangs hung (each a ceiling over the rate reached, 0 by default: it falls when the reader improves, and is
// measured again when the files' bytes change, since a mutation is placed by its file's length). A trap and a hang are each
// contained to the instance; the page has no engine to fall back on, so a damaged file the engine opens is not
// refused for fear of either (README.md, "Damaged files"). One line of counts per file, seed and mode, then totals.
import { readFileSync } from "node:fs";
import { basename } from "node:path";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

const DEADLINE_SECONDS = 10;
const MEMORY_CAP = 320 * 2 ** 20;
const OUTCOMES = ["ok", "refused", "trapped", "invalid", "hang", "memory", "crashed"];
const WRONG = ["invalid", "memory", "crashed"];

if (!isMainThread) {
  const { Core, isFault } = await import("../hosts/web/viewcore.js");
  const { module, bytes, format } = workerData;
  let outcome = "ok", detail = "";
  let core = null;
  try {
    core = await Core.instantiate(module, { log() {} });
    if (format === "dxf") {
      core.openDxf(bytes).drawing();  // a drawing is read whole when it opens
    } else {
      const doc = format === "step" ? core.openStep(bytes, "x") : core.openXbf(bytes, "x");
      const structure = doc.structure();
      for (let part = 0; part < structure.prototypes.length; part += 1) {
        doc.mesh(part);
        doc.elements(part);
        doc.groups(part);
        doc.measure(part);
      }
      for (const kind of ["stl", "glb", "threemf", "step"]) doc.exportBytes(kind);
    }
  } catch (error) {
    if (error instanceof SyntaxError) { outcome = "invalid"; detail = error.message; }
    else if (isFault(error)) { outcome = "trapped"; detail = error.message; }
    else { outcome = "refused"; detail = String(error?.message || error).split("\n")[0]; }
  }
  if (core && core.memoryBytes > MEMORY_CAP) { outcome = "memory"; detail = `${core.memoryBytes >> 20} MB`; }
  parentPort.postMessage({ outcome, detail });
} else {
  const args = process.argv.slice(2);
  const option = (name, fallback) => { const at = args.indexOf(name); return at < 0 ? fallback : args.splice(at, 2)[1]; };
  const wasm = option("--wasm"), format = option("--format"), count = Number(option("--count", 60));
  const seeds = String(option("--seeds", option("--seed", "1"))).split(",").map(Number);
  const mostTraps = Number(option("--most-traps", 0)), mostHangs = Number(option("--most-hangs", 0));
  if (!wasm || !["xbf", "step", "dxf"].includes(format) || !args.length) {
    console.error("usage: node tools/mutate.mjs --wasm MODULE.wasm --format xbf|step|dxf [--count N] [--seeds S,S...] [--most-traps RATE] FILE...");
    process.exit(2);
  }
  const module = new WebAssembly.Module(readFileSync(wasm));
  const modes = format === "xbf" ? ["flip", "cut", "huge"] : ["flip", "cut", "huge", "digits"];
  const run = (bytes) => new Promise((resolve) => {
    // The thread's own JavaScript heap bounded, so Node running out of memory is this read's crash, not the run's.
    const worker = new Worker(new URL(import.meta.url), { workerData: { module, bytes, format },
      resourceLimits: { maxOldGenerationSizeMb: 256 } });
    const timer = setTimeout(() => { worker.terminate(); resolve({ outcome: "hang", detail: `past ${DEADLINE_SECONDS} s` }); },
      DEADLINE_SECONDS * 1000);
    worker.once("message", (found) => { clearTimeout(timer); worker.terminate(); resolve(found); });
    worker.once("error", (error) => { clearTimeout(timer); resolve({ outcome: "crashed", detail: String(error?.message || error) }); });
    worker.once("exit", (code) => { clearTimeout(timer); resolve({ outcome: "crashed", detail: `the thread exited (${code})` }); });
  });
  const tally = () => Object.fromEntries(OUTCOMES.map((name) => [name, 0]));
  const totals = tally();
  const wrong = [];
  for (const file of args) for (const seed of seeds) {
    const original = new Uint8Array(readFileSync(file));
    for (const mode of modes) {
      const counts = tally();
      for (let n = 0; n < Math.ceil(count / modes.length); n += 1) {
        // A 31-bit linear congruential generator per mutation: the same file and seed give the same bytes anywhere.
        let state = (seed * 7919 + n * 104729 + modes.indexOf(mode) * 15485863) & 0x7fffffff;
        const random = () => { state = (Math.imul(state, 1103515245) + 12345) & 0x7fffffff; return state / 0x7fffffff; };
        let bytes = original.slice();
        if (mode === "flip") {
          for (let k = 0, flips = 1 + Math.floor(random() * 8); k < flips; k += 1) {
            bytes[Math.floor(random() * bytes.length)] ^= 1 << Math.floor(random() * 8);
          }
        } else if (mode === "cut") {
          bytes = bytes.slice(0, Math.floor(random() * bytes.length));
        } else if (mode === "huge") {
          for (let k = 0; k < 4; k += 1) bytes.set([0xff, 0xff, 0xff, 0x7f], Math.floor(random() * (bytes.length - 4)));
        } else {
          const text = new TextDecoder("latin1").decode(bytes).replace(/\d+/g, (digits) =>
            (random() < 0.02 ? String(Math.floor(random() * 1e9)) : digits));
          bytes = Uint8Array.from(text, (c) => c.charCodeAt(0));
        }
        const found = await run(bytes);
        counts[found.outcome] += 1;
        totals[found.outcome] += 1;
        if (WRONG.includes(found.outcome) || found.outcome === "hang") {
          wrong.push(`${basename(file)} seed ${seed} ${mode} ${n}: ${found.outcome} (${found.detail})`);
        }
      }
      console.log(`${basename(file)} seed ${seed} ${mode}: ${JSON.stringify(counts)}`);
    }
  }
  const reads = Object.values(totals).reduce((a, b) => a + b, 0);
  const rate = totals.trapped / reads, hangs = totals.hang / reads;
  console.log(`${format}: ${reads} reads, ${JSON.stringify(totals)}, trap rate ${rate.toFixed(3)} (at most ${mostTraps}),` +
    ` hang rate ${hangs.toFixed(4)} (at most ${mostHangs})`);
  for (const line of wrong) console.error(line);
  if (WRONG.some((name) => totals[name])) process.exit(1);
  if (rate > mostTraps) {
    console.error(`more of the reads trapped than before (${rate.toFixed(3)} > ${mostTraps})`);
    process.exit(1);
  }
  if (hangs > mostHangs) {
    console.error(`more of the reads hung than before (${hangs.toFixed(4)} > ${mostHangs})`);
    process.exit(1);
  }
}
