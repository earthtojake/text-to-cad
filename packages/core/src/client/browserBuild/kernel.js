// The in-browser build's kernel (experimental, behind the page's `?browser-build` flag): Pyodide (CPython compiled to
// WebAssembly), the CAD kernel's Python binding built for it (OCP on OCCT 8.0.1), build123d and its dependencies, and
// cad's own library source, started in one Worker (`worker.js`), with the harness a preview runs under
// (`harness.py`). Nothing here is shipped: its files are staged beside the page by
// `scripts/bench/browser-build/stage.mjs`, under `<base>`:
//
//   <base>kernel.json          { pyodide: "pyodide/", packages: [{ file, bytes }], cad: { file, bytes } }
//   <base>pyodide/...          Pyodide's core (pyodide.mjs, its module, its standard library)
//   <base>wheels/<file>        one wheel per package
//   <base><cad.file>           cad's library source, one zip (`cad/**`)
//
// Every file is fetched from the page's own origin. `onProgress` hears the stages and the bytes come so far.

/**
 * Start the kernel. `base`: where the staged files are (a URL ending in "/"). `harness`: harness.py's text.
 * `fetchImpl`: the fetch the files come by (the page's; Pyodide's own fetches of the wheels are counted too, by
 * wrapping the global one for the start's length). Answers the kernel and its timings (ms): `manifest`, `download`
 * (every wheel and cad's source, in), `interpreter` (Pyodide started), `packages` (unpacked), `imports`.
 */
export async function startKernel({ base, harness, onProgress = () => {}, stdout = () => {}, stderr = () => {} }) {
  const now = () => performance.now();
  const timings = {};
  const begun = now();
  let t = now();
  const manifest = await (await fetch(`${base}kernel.json`)).json();
  timings.manifest = now() - t;
  const total = manifest.packages.reduce((sum, entry) => sum + (entry.bytes || 0), 0) + (manifest.cad.bytes || 0) + (manifest.pyodideBytes || 0);
  let done = 0;
  const said = (stage, extra = {}) => onProgress({ stage, done, total, ms: now() - begun, ...extra });
  // Every response body from `base` counted as it comes, the wheels Pyodide fetches itself among them.
  const original = globalThis.fetch;
  const counting = async (input, init) => {
    const response = await original(input, init);
    const url = String(input?.url ?? input);
    if (!response.body || !url.startsWith(new URL(base, globalThis.location?.href).href)) return response;
    const counted = response.body.pipeThrough(new TransformStream({
      transform(chunk, controller) { done += chunk.byteLength; said("download"); controller.enqueue(chunk); },
    }));
    return new Response(counted, { status: response.status, statusText: response.statusText, headers: response.headers });
  };
  globalThis.fetch = counting;
  try {
    t = now();
    said("download");
    const { loadPyodide } = await import(/* @vite-ignore */ `${base}${manifest.pyodide}pyodide.mjs`);
    // cad's source and the wheels come together, the interpreter starting meanwhile.
    const cadZip = counting(`${base}${manifest.cad.file}`).then((response) => response.arrayBuffer());
    const pyodide = await loadPyodide({ indexURL: `${base}${manifest.pyodide}`, stdout, stderr, packages: [] });
    timings.interpreter = now() - t;
    said("packages");
    t = now();
    await pyodide.loadPackage(manifest.packages.map((entry) => `${base}wheels/${entry.file}`),
      { messageCallback: () => {}, errorCallback: stderr, checkIntegrity: false });
    pyodide.FS.mkdirTree("/cad/src");
    pyodide.unpackArchive(await cadZip, "zip", { extractDir: "/cad/src" });
    timings.packages = now() - t;
    timings.download = now() - begun;
    said("imports");
    t = now();
    pyodide.FS.writeFile("/cad/harness.py", harness);
    pyodide.runPython("import sys; sys.path[:0] = ['/cad/src', '/cad']; import harness");
    const module = pyodide.pyimport("harness");
    timings.warm = JSON.parse(module.warm());
    timings.imports = now() - t;
    timings.total = now() - begun;
    said("ready");
    const call = (name, payload) => {
      const answer = module[name](typeof payload === "string" ? payload : JSON.stringify(payload));
      if (typeof answer === "string") return [JSON.parse(answer), null];
      const [report, bytes] = answer.toJs();
      answer.destroy();
      return [JSON.parse(report), bytes];
    };
    return {
      timings,
      bytes: done,
      /** The WebAssembly memory Pyodide holds, bytes. */
      heapBytes: () => pyodide._module.HEAPU8.length,
      /** The model's source, `{ path: text }`, under the kernel's work folder. */
      place: (files) => call("place", files)[0],
      /** `{ script, model, values, digest }` -> `{ report, xbf }` (`xbf` empty where refused). */
      preview(request) {
        const [report, xbf] = call("preview", request);
        return { report, xbf };
      },
    };
  } finally {
    globalThis.fetch = original;
  }
}
