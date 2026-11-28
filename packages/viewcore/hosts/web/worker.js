// A Worker running the view core. Module worker: new Worker("worker.js", { type: "module" }).
//
// Protocol (structured clone; ArrayBuffers are transferred):
//   request  { id, op, ...args }
//   reply    { id, ok: true, result, ms }  |  { id, ok: false, error, fault?, gone? }  (fault: the module faulted, below;
//            gone: the doc asked of is not open, as after a fault)
// ops:
//   init   { url } | { module }          -> { abi, capabilities, compileMs, fetchMs, instantiateMs, memoryBytes, occt }
//          (`capabilities`: what the module's build does beyond every build's, by name: "step" (it opens a STEP),
//          "step-export" (it writes one); [] for the lean module)
//          (`module`: a WebAssembly.Module the page compiled once, for several workers)
//   open   { bytes: Uint8Array, stem?, format? }  -> { doc }   (bytes is transferred in; stem: the file's, which
//          names the document where the file does not; format "step" for a STEP's bytes, the step module's)
//   structureBytes|shapeBytes|mesh|groupsBytes|elementsBytes|measureBytes  { doc, part } -> Uint8Array
//   factBytes { doc, part, kind, ordinal } -> Uint8Array
//   structure|groups|elements|measure|fact -> parsed JSON (same args as the *Bytes forms)
//   exportBytes { doc, format }          -> Uint8Array: the document as a file (format: step, stl, threemf, glb)
//   close  { doc }                       (the last doc closed lets the module's memory go: a fresh instance, where it
//          had grown past RELEASE_BYTES, since a WebAssembly memory never shrinks; so does a refused open with no
//          document held)
//   memory {}                            -> { memoryBytes }
// A call the module faults on (a WebAssembly trap) is refused, and the module is started again from its compiled
// code: every doc opened before is let go (it answers "no such doc"), and the page opens what it needs again.
// `ms` is the time the worker spent in the call. Once its handler is set the worker says so, once: { ready: true }
// (a page waits for it before its first request, so none is sent to a worker still loading its modules).
import { Core, isFault } from "./viewcore.js";

const RELEASE_BYTES = 256 * 2 ** 20;

let core = null;
const docs = new Map();
let next = 1;

const BINARY = new Set(["exportBytes", "structureBytes", "shapeBytes", "mesh", "groupsBytes", "elementsBytes", "measureBytes", "factBytes"]);
const JSONOPS = new Set(["structure", "groups", "elements", "measure", "fact"]);

async function handle(m) {
  switch (m.op) {
    case "init": {
      core = await Core.load(m.module || m.url);
      const capabilities = [...(core.can.readStep ? ["step"] : []), ...(core.can.writeStep ? ["step-export"] : [])];
      return { abi: core.x.vc_abi_version(), capabilities, compileMs: core.compileMs, fetchMs: core.fetchMs, instantiateMs: core.instantiateMs,
               memoryBytes: core.memoryBytes, occt: core.occtVersion };
    }
    case "open": {
      let doc;
      try {
        doc = m.format === "step" ? core.openStep(m.bytes, m.stem) : core.openXbf(m.bytes, m.stem);
      } catch (error) {
        // A refused read (a STEP that would not parse, one past memory) leaves what it grew: let it go where no
        // document is held. A fault is the handler's below.
        if (!docs.size && !isFault(error) && core.memoryBytes > RELEASE_BYTES) await core.renew();
        throw error;
      }
      const id = next++;
      docs.set(id, doc);
      return { doc: id };
    }
    case "close": {
      docs.get(m.doc)?.close();
      docs.delete(m.doc);
      if (!docs.size && core.memoryBytes > RELEASE_BYTES) await core.renew();
      return null;
    }
    case "memory": return { memoryBytes: core.memoryBytes };
    default: {
      const doc = docs.get(m.doc);
      if (!doc) throw Object.assign(new Error("no such doc " + m.doc), { gone: true });
      if (BINARY.has(m.op) || JSONOPS.has(m.op)) {
        const args = m.op === "structure" || m.op === "structureBytes" ? [] :
          m.op === "fact" || m.op === "factBytes" ? [m.part, m.kind, m.ordinal] :
          m.op === "exportBytes" ? [m.format] : [m.part];
        return doc[m.op](...args);
      }
      throw new Error("unknown op " + m.op);
    }
  }
}

// One request at a time, in the order they came: a request that came while the module is started again after a fault
// waits for the fresh one.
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
    let error = String(err && err.message || err);
    if (core && isFault(err)) {
      // A trap with the memory at its ceiling is the module having run out of it (an allocation that failed).
      if (core.memoryBytes >= 3.75 * 2 ** 30) error = `out of memory: ${error}`;
      docs.clear();
      try {
        await core.renew();
        error = `the view core faulted (${error}) and was started again; the documents opened before are let go`;
      } catch (again) {
        core = null;
        error = `the view core faulted (${error}) and could not be started again: ${again && again.message || again}`;
      }
    }
    self.postMessage({ id: m.id, ok: false, error, ...(core && isFault(err) ? { fault: true } : {}), ...(err?.gone ? { gone: true } : {}) });
  }
}

self.postMessage({ ready: true });
