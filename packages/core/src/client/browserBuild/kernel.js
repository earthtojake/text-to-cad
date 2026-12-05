// The in-browser build's kernel (experimental, behind the page's `?browser-build` flag): Pyodide (CPython compiled to
// WebAssembly), the CAD kernel's Python binding built for it (OCP on OCCT 8.0.1), build123d and its dependencies, and
// cad's own library source, started in one Worker (`worker.js`), with the harness a preview runs under
// (`harness.py`). Nothing here is shipped: its files are staged beside the page by
// `scripts/bench/browser-build/stage.mjs`, under `<base>`:
//
//   <base>kernel.json          { version, pyodide: "pyodide/", packages: [{ file, bytes }], cad: { file, bytes } }
//   <base>pyodide/...          Pyodide's core (pyodide.mjs, its module, its standard library)
//   <base>wheels/<file>        one wheel per package
//   <base><cad.file>           cad's library source, one zip (`cad/**`)
//
// Every file is fetched from the page's own origin, and kept in the browser's Cache Storage for the next start
// (`openStore`). `onProgress` hears the stages and the bytes come so far, from the network and from that store.

/**
 * Start the kernel. `base`: where the staged files are (a URL ending in "/"). `harness`: harness.py's text.
 * `fetchImpl`: the fetch the files come by (the page's; Pyodide's own fetches of the wheels are counted too, by
 * wrapping the global one for the start's length). Answers the kernel and its timings (ms): `manifest`, `download`
 * (every wheel and cad's source, in), `interpreter` (Pyodide started), `packages` (unpacked), `imports`.
 */
const STORE = "cad-browser-build";

/** The Cache Storage cache of kernel `version`, the others of this page's origin deleted; null where there is none. */
async function openStore(version) {
  if (!globalThis.caches || !version) return null;
  try {
    const name = `${STORE}-${version}`;
    for (const key of await caches.keys()) if (key.startsWith(`${STORE}-`) && key !== name) await caches.delete(key);
    return await caches.open(name);
  } catch {
    return null;
  }
}

export async function startKernel({ base, harness, onProgress = () => {}, stdout = () => {}, stderr = () => {} }) {
  const now = () => performance.now();
  const timings = {};
  const begun = now();
  let t = now();
  const manifestUrl = new URL(`${base}kernel.json`, globalThis.location?.href).href;
  const manifest = await (await fetch(manifestUrl, { cache: "no-cache" })).json();
  timings.manifest = now() - t;
  const total = manifest.packages.reduce((sum, entry) => sum + (entry.bytes || 0), 0) + (manifest.cad.bytes || 0) + (manifest.pyodideBytes || 0);
  // The bytes come so far: from the network (`downloaded`), from this browser's store of them (`cached`).
  const counts = { downloaded: 0, cached: 0 };
  const said = (stage, extra = {}) => onProgress({ stage, done: counts.downloaded + counts.cached, total, ...counts, ms: now() - begun, ...extra });
  // The kernel's files kept in the browser's Cache Storage whatever its HTTP cache does (a proxy's headers, a
  // refresh): one cache per kernel (`manifest.version`, which names its pins and cad's source), earlier ones deleted.
  // A file is taken from it by its URL, else fetched and put there; none where the page has no Cache Storage.
  const store = await openStore(manifest.version);
  const baseHref = new URL(base, globalThis.location?.href).href;
  const original = globalThis.fetch;
  const counted = (response, key) => {
    if (!response.body) return response;
    const body = response.body.pipeThrough(new TransformStream({
      transform(chunk, controller) { counts[key] += chunk.byteLength; said("download"); controller.enqueue(chunk); },
    }));
    return new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
  };
  // Every response from `base` (but the manifest) through the store and counted, the wheels Pyodide fetches itself
  // among them.
  const counting = async (input, init) => {
    const url = new URL(String(input?.url ?? input), globalThis.location?.href).href;
    if (!url.startsWith(baseHref) || url === manifestUrl) return original(input, init);
    const hit = store ? await store.match(url).catch(() => undefined) : undefined;
    if (hit) return counted(hit, "cached");
    const response = await original(input, init);
    if (store && response.ok && response.body) {
      // Kept as it comes: one branch to the store, the other to the reader.
      const [kept, read] = response.body.tee();
      const headers = new Headers(response.headers);
      store.put(url, new Response(kept, { status: response.status, headers })).catch(() => {});
      return counted(new Response(read, { status: response.status, statusText: response.statusText, headers }), "downloaded");
    }
    return counted(response, "downloaded");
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
    // What came over the network, by the Worker's own resource timing (0 for what any cache answered).
    counts.transferred = performance.getEntriesByType("resource").filter((entry) => entry.name.startsWith(baseHref))
      .reduce((sum, entry) => sum + (entry.transferSize || 0), 0);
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
      bytes: counts,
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
