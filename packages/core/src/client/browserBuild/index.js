// The in-browser build (EXPERIMENTAL, off unless asked for): a page with no engine behind it -- a share's -- previews a
// model's parameters by building the model's own script in the page, where today its Params tab is read-only
// (`unavailable`). Asked for by the page's address (`?browser-build`, or `?browser-build=eager` to start the kernel
// as the page opens) or by `localStorage["cad.browserBuild"] = "1"`; nothing changes without it.
//
// Where the script comes from: a share carries the source its model's build record names (`cad share`, unless
// `--no-source`), which no page reads otherwise; here it is read (`openShare`'s `source`), and the script is the one
// the `.xbf`'s closure names (`source.path` from the `.xbf`'s folder, `source.function` the model), checked by the
// SHA-256 the closure holds of it. The build is cad's own preview (`cad.engine.build.preview`, the code the engine's
// `POST /api/documents/<id>/preview` runs), in Pyodide in a Worker of its own (`worker.js`, `kernel.js`,
// `harness.py`), whose kernel files are staged beside the page (`scripts/bench/browser-build/stage.mjs`); its answer
// is an `.xbf`'s bytes, which the page's view core reads and draws as it does an engine's preview.
//
// What a real design must settle and this does not: the script is someone else's code, run in the reader's browser.
// Here it runs in a dedicated Worker of the page's origin, which holds no credential and no storage of the page's
// and reaches only that origin (the share page's policy, `connect-src 'self'`), but it is the share origin's Worker
// all the same; a real one would run it on an origin of its own (a sandboxed frame), with a policy of its own.

/** Where the staged kernel's files are, beside the page. */
export const BROWSER_BUILD_BASE = "/browser-build/";

/** Whether this page asked for the in-browser build, and when to start it: `"lazy"` (at the first preview), `"eager"`. */
export function browserBuildRequested(location = globalThis.location) {
  try {
    const asked = new URLSearchParams(location?.search || "").get("browser-build");
    if (asked !== null) return asked === "eager" ? "eager" : "lazy";
  } catch { /* no address */ }
  try { if (globalThis.localStorage?.getItem("cad.browserBuild") === "1") return "lazy"; } catch { /* no storage */ }
  return null;
}

const decoder = new TextDecoder();
const join = (folder, path) => {
  const parts = [];
  for (const segment of `${folder ? `${folder}/` : ""}${path}`.split("/")) {
    if (!segment || segment === ".") continue;
    if (segment === "..") parts.pop(); else parts.push(segment);
  }
  return parts.join("/");
};
const escaped = text => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** What the harness and a person read of the build as it goes: `globalThis.__cadBrowserBuild`. */
function createStatus() {
  const status = { state: "idle", progress: null, started: null, previews: [] };
  globalThis.__cadBrowserBuild = status;
  let element = null;
  const show = (text) => {
    if (!globalThis.document?.body) return;
    if (!element) {
      element = document.createElement("div");
      element.setAttribute("data-browser-build", "");
      element.setAttribute("role", "status");
      element.style.cssText = "position:fixed;left:12px;bottom:12px;z-index:2147483000;max-width:360px;padding:6px 10px;"
        + "border-radius:8px;font:12px/1.4 system-ui,sans-serif;background:rgba(20,20,24,.88);color:#fff;pointer-events:none";
      document.body.append(element);
    }
    element.setAttribute("data-state", status.state);
    element.textContent = text;
  };
  return { status, show };
}

const MB = bytes => (bytes / 1048576).toFixed(1);
const STAGES = { download: "downloading", packages: "unpacking", imports: "importing build123d and cad", ready: "ready" };

/**
 * `client` (a share's, `openShare`'s) with its model's parameters previewed by the in-browser build: its document's
 * `parameters` (`CadDocumentParameters`), each parameter the model's own script declares as a plain number writable.
 * The client as it was where the share carries no source.
 * @param {import("../types.js").CadFilesClient} client
 * @param {{ base?: string, eager?: boolean }} [options]
 */
export function withBrowserBuild(client, { base = BROWSER_BUILD_BASE, eager = false } = {}) {
  const source = client.source;
  const own = client.document;
  if (!source || own.kind !== "xbf") return client;
  const folder = own.file.split("/").slice(0, -1).join("/");
  const { status, show } = createStatus();
  show("In-browser build: on (it starts at the first parameter change)");

  // The source as text, read once, when first needed (a few files; the packs only the source names).
  let texts = null;
  const readSource = () => texts || (texts = (async () => {
    const files = {};
    for (const path of source.files.keys()) {
      const bytes = await source.read(path);
      if (bytes) files[path] = decoder.decode(bytes);
    }
    return files;
  })());

  // The model the `.xbf` names: its script by its path among the source's, its function and its script's SHA-256.
  let named = null;
  const modelOf = structure => {
    const said = structure?.closure?.source;
    if (said?.kind !== "script" || typeof said.path !== "string" || typeof said.function !== "string") return null;
    const script = join(folder, said.path);
    return source.files.has(script) ? { script, model: said.function, digest: typeof said.sha256 === "string" ? said.sha256 : null } : null;
  };

  // Rows read off the structure: each parameter writable unless the script (once read) shows it no plain number of
  // its own. Python's preview is the judge (`parameters.previewed`: `script_changed` for one it cannot set).
  const rows = structure => {
    const model = modelOf(structure);
    if (!model) return null;
    named = model;
    const text = texts && typeof texts === "object" && !texts.then ? texts[model.script] ?? null : null;
    return (structure.parameters || []).map(row => {
      const literal = text == null || new RegExp(`param\\(\\s*(["'])${escaped(String(row.name))}\\1\\s*,\\s*-?[\\d_.]+(?:[eE][-+]?\\d+)?\\s*[,)]`).test(text);
      return { ...row, writable: literal, reason: literal ? null : "expression", source: model.script.split("/").pop() };
    });
  };

  // The Worker, started once: its progress said on the page and to the harness.
  let worker = null;
  let next = 1;
  const waiting = new Map();
  let ready = null;
  const ask = (message, transfer = []) => new Promise((resolve, reject) => {
    const id = next++;
    waiting.set(id, { resolve, reject });
    worker.postMessage({ id, ...message }, transfer);
  });
  const start = () => ready || (ready = (async () => {
    status.state = "starting";
    status.started = { at: performance.now() };
    show("In-browser build: starting");
    worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module", name: "cad-browser-build" });
    worker.onmessage = ({ data }) => {
      if (data?.progress) {
        status.progress = data.progress;
        const { stage, done, total, downloaded, cached } = data.progress;
        show(`In-browser build: ${STAGES[stage] || stage}${stage === "download" ? ` ${MB(done)} / ${MB(total)} MB`
          + ` (${MB(downloaded)} MB downloaded, ${MB(cached)} MB from this browser's cache)` : ""}`);
        return;
      }
      const held = waiting.get(data?.id);
      if (!held) return;
      waiting.delete(data.id);
      if (data.ok) held.resolve(data.result); else held.reject(new Error(data.error));
    };
    worker.onerror = (event) => { for (const held of waiting.values()) held.reject(new Error(event.message || "the in-browser build's Worker failed")); waiting.clear(); };
    const [started, files] = await Promise.all([ask({ op: "start", base }), readSource()]);
    await ask({ op: "place", files });
    status.started = { ...status.started, ...started, readyAt: performance.now() };
    status.state = "ready";
    const { downloaded, cached, transferred } = started.bytes;
    show(`In-browser build: ready in ${(started.timings.total / 1000).toFixed(1)} s (${cached ? `${MB(cached)} MB from this browser's cache, ` : ""}`
      + `${MB(downloaded)} MB downloaded, ${MB(transferred)} MB over the network)`);
  })().catch((error) => { status.state = "failed"; show(`In-browser build: failed (${error.message})`); ready = null; throw error; }));
  if (eager) void start().catch(() => {});
  // The source read as the page opens, so the rows know which parameters are plain numbers.
  void readSource().then(files => { texts = files; }, () => {});

  let made = 0;
  const preview = async (values) => {
    if (!values || !Object.keys(values).length) return { document: null };
    const model = named;
    if (!model) throw Object.assign(new Error("The in-browser build found no script for this model in the share's source."), { code: "no_worker", hint: "" });
    const entry = { values, askedAt: performance.now() };
    status.previews.push(entry);
    await start();
    entry.readyAt = performance.now();
    status.state = "building";
    show("In-browser build: building the preview");
    const answer = await ask({ op: "preview", ...model, values });
    entry.answeredAt = performance.now();
    entry.workerMs = answer.ms;
    entry.report = { ...answer.report, structure: undefined };
    entry.heapBytes = answer.heapBytes;
    entry.bytes = answer.xbf?.byteLength ?? 0;
    status.state = "ready";
    if (!answer.report?.ok) {
      show(`In-browser build: refused (${answer.report?.code})`);
      throw Object.assign(new Error(answer.report?.error || "The preview did not build."), { code: answer.report?.code || "build_failed",
        hint: answer.report?.hint || "", detail: answer.report?.traceback || answer.report?.error || "" });
    }
    show(`In-browser build: preview built in ${answer.report.seconds.toFixed(2)} s`);
    const bytes = answer.xbf;
    const version = `browser-${++made}`;
    entry.version = version;
    const name = own.files[0].name;
    return { document: Object.freeze({
      id: `${own.id}~browser-${made}`, kind: "xbf", name: own.name, version,
      files: Object.freeze([{ name, size: bytes.byteLength, version }]),
      read: async (asked) => {
        if (asked !== name) throw Object.assign(new Error(`${asked} is no file of this preview.`), { status: 404 });
        return bytes;
      },
    }) };
  };

  const parameters = Object.freeze({ rows, preview });
  const document = Object.freeze({ ...own, parameters });
  return {
    ...client,
    document,
    documents: { open: async (ref, options) => { await client.documents.open(ref, options); return document; } },
    dispose() { worker?.terminate(); client.dispose(); },
  };
}
