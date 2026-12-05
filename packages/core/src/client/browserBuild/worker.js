// The in-browser build's Worker (experimental, behind the page's `?browser-build` flag): the kernel (`kernel.js`),
// started on the first request, and a model's previews built in it. It is given the model's source as text and
// answers `.xbf` bytes; it holds no credential, reads no storage and fetches nothing but the staged kernel's files
// from the page's own origin. Requests `{ id, op, ...}`, answers `{ id, ok, result }` or `{ id, ok: false, error }`,
// and `{ progress }` while the kernel starts:
//
//   start   { base }                                 -> { timings, bytes, heapBytes }
//   place   { files: { path: text } }                -> { files }
//   preview { script, model, values, digest }        -> { report, xbf, heapBytes, ms }  (xbf transferred)
import { startKernel } from "./kernel.js";

let kernel = null;

async function handle(message) {
  if (message.op === "start") {
    if (!kernel) {
      const harness = await (await fetch(new URL("./harness.py", import.meta.url))).text();
      kernel = startKernel({ base: message.base, harness, onProgress: (progress) => self.postMessage({ progress }),
        stdout: (line) => console.log(line), stderr: (line) => console.warn(line) });
    }
    const started = await kernel;
    return { timings: started.timings, bytes: started.bytes, heapBytes: started.heapBytes() };
  }
  if (!kernel) throw new Error("the in-browser build has not started");
  const started = await kernel;
  if (message.op === "place") return started.place(message.files);
  if (message.op === "preview") {
    const begun = performance.now();
    const { report, xbf } = started.preview({ script: message.script, model: message.model, values: message.values,
      digest: message.digest ?? null });
    return { report, xbf, heapBytes: started.heapBytes(), ms: performance.now() - begun };
  }
  throw new Error(`no op ${message.op}`);
}

self.onmessage = async (event) => {
  try {
    const result = await handle(event.data);
    self.postMessage({ id: event.data.id, ok: true, result }, result?.xbf?.buffer ? [result.xbf.buffer] : []);
  } catch (error) {
    self.postMessage({ id: event.data.id, ok: false, error: String(error?.message || error) });
  }
};
