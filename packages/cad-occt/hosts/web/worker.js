// A Worker running the view core: one instance of the module, holding at most one document. Module worker:
// new Worker("worker.js", { type: "module" }).
//
// One document per instance, always: a document's bytes may be anyone's (a share's link lets a stranger choose them),
// and a damaged file can trap the module or, without trapping, write past what it owns in the instance's memory. So
// each document is read by an instance of its own, made fresh from the compiled module when it is opened and let go
// when it is closed, and a trap costs that document alone: the instance is never entered again (`Core.enter`), every
// later request about it is refused (`gone`), and the next document opened here gets a fresh instance.
//
// Protocol (structured clone; ArrayBuffers are transferred):
//   request  { id, op, ...args }
//   reply    { id, ok: true, result, ms }  |  { id, ok: false, error, fault?, gone?, memory? }
//            (fault: the module trapped on the document, which is gone with its instance; memory: it ran out of
//            memory doing so; gone: no document is open here, or it is gone; malformed: its answer about the document
//            is not JSON, as a number it could not write, NaN or infinite, leaves it; budget: it needs more memory than
//            the budget lets an instance here take, a document too large for this device; unavailable: the module is
//            none this host runs, reporting no ABI or another, which no document changes)
// ops:
//   init   { module, budget? } | { url } -> { abi, instantiateMs, memoryBytes, occt, budgeted }
//          (`budget`: the most memory each instance here may take, in bytes, set in every instance at its start;
//          `budgeted`: whether one is set; `module`: the WebAssembly.Module the page compiled once, for every worker)
//   open   { bytes: Uint8Array, stem?, format?, budget? }  -> { doc: 1 }   (bytes transferred in; budget: this
//          document's share of the Worker's budget, at most it; stem: the name the document
//          goes by where its file names none; format "step" for a STEP's bytes, "dxf" for a DXF's, a drawing that
//          answers drawing alone). Refused while a document is open here.
//   structureBytes|shapeBytes|mesh|groupsBytes|elementsBytes|measureBytes  { part } -> Uint8Array
//   factBytes { part, kind, ordinal } -> Uint8Array
//   structure|groups|elements|measure|fact -> parsed JSON (same args as the *Bytes forms)
//   exportBytes { format }               -> Uint8Array: the document as a file (format: step, stl, threemf, glb)
//   drawingBytes|drawing {}              -> a DXF's drawing (include/viewcore.h, vc_drawing): its JSON's bytes, parsed
//   close  {}                            the document and its instance let go (its memory with it)
//   memory {}                            -> { memoryBytes }: the instance's, 0 with none
// `ms` is the time the worker spent in the call. Once its handler is set the worker says so, once: { ready: true }
// (a page waits for it before its first request, so none is sent to a worker still loading its modules). Requests
// are answered one at a time, in the order they came.
import { Core, isFault } from "./viewcore.js";

// A trap with the memory at its ceiling is the module having run out of it (an allocation that failed).
const OUT_OF_MEMORY_BYTES = 3.75 * 2 ** 30;

let module = null;
let budget = 0;
let core = null;
let doc = null;

const BINARY = new Set(["exportBytes", "structureBytes", "shapeBytes", "mesh", "groupsBytes", "elementsBytes", "measureBytes", "factBytes", "drawingBytes"]);
const JSONOPS = new Set(["structure", "groups", "elements", "measure", "fact", "drawing"]);

const gone = () => Object.assign(new Error("no document is open in this worker"), { gone: true });

async function handle(m) {
  switch (m.op) {
    case "init": {
      // An instance made now answers what the module is; the first document opened here is read by it. (A Worker
      // given the module's URL, as the core's benchmark starts one, compiles it itself.)
      core = m.module ? await Core.instantiate(m.module) : await Core.load(m.url);
      module = core.module;
      budget = Math.max(0, Math.floor(Number(m.budget) || 0));
      const budgeted = core.setBudget(budget);
      return { abi: core.x.vc_abi_version(), instantiateMs: core.instantiateMs, memoryBytes: core.memoryBytes,
               occt: core.occtVersion, budgeted };
    }
    case "open": {
      if (doc) throw new Error("this worker holds a document already: one document per instance");
      // A fresh instance for every document: none read here before leaves anything in it.
      if (!core || core.used) core = await Core.instantiate(module);
      // This document's share of the budget, where the page splits it among the instances that read the document.
      core.setBudget(Number(m.budget) > 0 ? Math.min(Number(m.budget), budget || Infinity) : budget);
      core.used = true;
      doc = m.format === "step" ? core.openStep(m.bytes, m.stem) : m.format === "dxf" ? core.openDxf(m.bytes)
        : core.openXbf(m.bytes, m.stem);
      return { doc: 1 };
    }
    case "close": {
      // The instance goes with its document, trapped or not: nothing is called in it (a fresh one reads the next).
      doc = null;
      core = null;
      return null;
    }
    case "memory": return { memoryBytes: core && !core.trapped ? core.memoryBytes : 0 };
    default: {
      if (!doc) throw gone();
      if (BINARY.has(m.op) || JSONOPS.has(m.op)) {
        const args = m.op === "structure" || m.op === "structureBytes" || m.op === "drawing" || m.op === "drawingBytes" ? [] :
          m.op === "fact" || m.op === "factBytes" ? [m.part, m.kind, m.ordinal] :
          m.op === "exportBytes" ? [m.format] : [m.part];
        if (!JSONOPS.has(m.op)) return doc[m.op](...args);
        try {
          return doc[m.op](...args);
        } catch (err) {
          if (!(err instanceof SyntaxError)) throw err;
          throw Object.assign(new Error(`its answer to ${m.op} is not JSON (${err.message})`), { malformed: true });
        }
      }
      throw new Error("unknown op " + m.op);
    }
  }
}

let queue = Promise.resolve();
self.onmessage = (e) => { queue = queue.then(() => answer(e)); };

async function answer(e) {
  const m = e.data;
  const t = performance.now();
  try {
    const result = await handle(m);
    const transfer = result instanceof Uint8Array ? [result.buffer] : [];
    self.postMessage({ id: m.id, ok: true, result, ms: performance.now() - t }, transfer);
  } catch (err) {
    const fault = isFault(err);
    const memory = fault && core && core.memoryBytes >= OUT_OF_MEMORY_BYTES;
    // Past the budget: the module's own refusal of it, whose first words are always `out of budget:` (a read, or the
    // allocation of the document's bytes) -- or, as a fallback for a refusal met where the module may not throw (it
    // traps), an instance that trapped with its memory at the budget.
    const overBudget = /(?:^|: )out of budget:/.test(String(err?.message || ""))
      || (Boolean(budget) && fault && core && core.memoryBytes >= budget * 0.95);
    if (fault) {
      // The document is gone with its instance: neither is touched again.
      doc = null;
      core = null;
    }
    self.postMessage({ id: m.id, ok: false, error: String(err && err.message || err),
      ...(fault ? { fault: true } : {}), ...(memory ? { memory: true } : {}), ...(err?.gone ? { gone: true } : {}),
      ...(err?.malformed ? { malformed: true } : {}), ...(overBudget ? { budget: true } : {}),
      ...(err?.unavailable ? { unavailable: true } : {}) });
  }
}

self.postMessage({ ready: true });
