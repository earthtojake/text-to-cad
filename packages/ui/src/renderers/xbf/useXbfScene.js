import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { isDocumentId } from "@cad/core/lib/cadRefs.js";
import { isAbortError } from "@cad/core/lib/renderAssetClient.js";
import { loadXbfDocument, readXbfSource, waitForXbfVersion } from "@cad/core/lib/xbf/xbfDocument.js";
import { createXbfScene } from "@cad/core/lib/xbf/xbfScene.js";

const SERVING = Object.freeze({ phase: "read", label: "Opening document", done: 0, total: 0, determinate: false });

/**
 * What the page says of a document before the engine has said anything: a STEP's is an import -- the
 * engine's reader parses it, then collects its parts (`cad.engine.serve`), and says so in progress
 * events the page hears (`engineDocument`'s `onProgress`), so the page starts on the first of them, the
 * read (`kit/status/progressEvent.js`); any other document's is a read.
 */
export const openingProgress = file => {
  const path = String(file || "").split(/[?#]/)[0];
  if (!/\.(step|stp)$/i.test(path)) return SERVING;
  return { kind: "import", stage: "read", job: path.split(/[\\/]/).pop(), outputs: [], detail: "", done: 0, total: null, elapsedMs: 0 };
};
// How long a page waits before asking an engine that stopped answering again.
const RETRY_MS = 1000;
// The least time from one ask for the next version to the next: the viewer holds an ask about this
// long, and a host whose calls share a few slots (the CAD app's) answers one at once.
const VERSION_PACE_MS = 1000;

const pause = (ms, signal) => new Promise((resolve, reject) => {
  const timer = setTimeout(resolve, ms);
  signal.addEventListener("abort", () => { clearTimeout(timer); reject(signal.reason); }, { once: true });
});

/**
 * A kernel document -- an `.xbf`, a model's, or a STEP -- as the scene on screen, kept current with the engine.
 *
 * The viewer's server says where the document is (`client.engineDocument`, through the viewer, with the client's
 * fetch and the page's view core); the page reads its `.xbf` and derives its structure and every part's buffer in
 * the browser (`loadXbfDocument`) and builds the scene (`createXbfScene`, the builder a snapshot calls too).
 * Each version read of a file (not a model) is counted for its Recents row (`changeRecents`'s `count`: its
 * part occurrences, of the version its bytes are). Then it waits on the engine for the next version (`waitForXbfVersion`), about once a second: a
 * build that rewrites the document, or a STEP written again, answers at once, and the new version
 * is read with the old one as `previous`, so only the parts the edit changed are meshed and every
 * other part keeps its buffer and the geometry already uploaded. The new scene replaces the old when
 * it is ready, so the old one stays on screen meanwhile and the camera stays where it is. The same
 * wait hears the document's build: a build writing it answers with each stage it reaches
 * (`building`), and one that fails with its error (`failed`), until another begins or one succeeds.
 *
 * A document the client serves as `final` (a share's: the document as it stood, with no engine
 * behind it) is read once, and nothing waits on a next version of it.
 *
 * A model's preview (`preview`: the URL the engine answered a page's look at other values of its parameters
 * with, `client.previewModelParameters`) is drawn in the document's place as it lands: its `.xbf` read as a
 * version's is, with the document and the preview before it as `previous`, so only the parts the values changed
 * are meshed, and swapped in when it is ready, the camera where it is and nothing said of a build (none is the
 * document's). It is never the document: `document` and `revision` stay the document's (its exports, its
 * slices, its tab's values), and the document's next version is read as ever, under the preview. `preview`
 * null puts the document's own scene back. One that cannot be read (the engine let it go) leaves the scene
 * as it is (`previewError`).
 *
 * @param {{ client: { engineDocument?: Function }, file: string, preview?: string | null }} options
 * @returns {{ scene: object | null, document: object | null, drawn: object | null, revision: string, busy: boolean, progress: object | null,
 *   error: unknown, empty: boolean, update: { version: string, fetched: number, kept: number, ms: number } | null,
 *   building: object | null, failed: { model?: string, error?: string, reportable?: boolean, progress?: object | null } | null,
 *   previewing: string | null, sceneRevision: string, previewError: unknown }}
 *   `update`: the last version that arrived after the first, how many parts it meshed or read from the cache and
 *   kept, and the milliseconds from the engine's answer to its scene. `drawn`: the document drawn now (the
 *   preview's, else the document's), whose elements a pick asks the facts of. `building`: the progress frame of the
 *   build writing the document now; `failed`: the last build of it that failed. `previewing`: the preview drawn
 *   now, else null; `sceneRevision`: the version of what is drawn (the preview's, else the document's).
 */
/**
 * Whether a document's read failed because the engine no longer holds it (its file deleted while it is
 * open, among others): the file viewer then opens the file again, which says so in the document's
 * own words ("This model is not saved"), not as a load that failed.
 */
export const goneFromEngine = error => Number(error?.status) === 404;

export function useXbfScene({ client, file, preview = null }) {
  const [state, setState] = useState({ scene: null, document: null, drawn: null, revision: "", busy: true, progress: openingProgress(file), error: null, empty: false, update: null,
    building: null, failed: null, previewing: null, sceneRevision: "", previewError: null });
  const held = useRef({ scene: null, document: null });
  // The preview drawn in the document's place, while there is one: its URL, scene and document.
  const shown = useRef({ url: null, scene: null, document: null });
  // The client's answer for the document now (its engine, its fetch, its view core): a preview is read as it is.
  const servedRef = useRef(null);
  const adopt = (scene, document) => {
    const previous = held.current;
    held.current = { ...held.current, scene, document };
    // The old scene first, then its document: parts the new version kept stay held by it.
    previous.scene?.dispose();
    previous.document?.release();
  };
  const show = (url, scene, document) => {
    const previous = shown.current;
    shown.current = { url, scene, document };
    previous.scene?.dispose();
    previous.document?.release();
  };
  useEffect(() => () => { show(null, null, null); adopt(null, null); }, []);
  useEffect(() => {
    if (!file) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    setState(current => ({ ...current, busy: true, progress: current.scene ? current.progress : openingProgress(file), error: null, building: null, failed: null }));
    // The engine's word on its import of the file, while the page has nothing on screen: each frame
    // is the loading line (a STEP's reader parsing it, then its parts collected, counted).
    const imported = frame => { if (!held.current.scene) setState(current => ({ ...current, progress: frame })); };
    (async () => {
      if (typeof client?.engineDocument !== "function") {
        throw new Error("This viewer cannot open an engine document: its host serves no engine.");
      }
      let served = await client.engineDocument(file, { signal, onProgress: imported });
      servedRef.current = served;
      let previous = held.current.document;
      let noticed = null;
      // The document's build as last heard, and its count (the engine's, which moves with each stage
      // and each outcome): the next wait is answered when it moves past it.
      let build = { building: null, failed: null };
      let counted = 0;
      for (;;) {
        const document = await loadXbfDocument(served, {
          previous, signal,
          onProgress: ({ phase, done, total, frame }) => {
            if (phase === "import") imported(frame);
            else if (!previous && phase === "geometry") setState(current => ({ ...current, progress: { phase: "geometry", label: "Loading parts", done, total, determinate: true } }));
          }
        });
        if (signal.aborted) { document.release(); return; }
        const scene = createXbfScene(THREE, document);
        const update = noticed === null ? null : {
          version: document.version, fetched: document.load.fetched.length, kept: document.load.kept.length,
          ms: Math.round(performance.now() - noticed)
        };
        adopt(scene, document);
        // What the page did to show it, for whoever reads the page (the browser suite, a measurement): what it read,
        // meshed and took from the browser's cache, and the core that did it (its Workers, and `memory()`).
        globalThis.__cadXbfLoad = { version: document.version, ...document.load, core: served.core };
        // A file's Recents row says how many part occurrences it holds: the page counted them, of the bytes it read
        // (their version), and says so; the engine reads no file to count it. A model's row is its run's.
        if (!isDocumentId(file) && typeof client.changeRecents === "function") {
          void client.changeRecents({ action: "count", path: file, parts: document.structure.instances.length, version: document.version })
            .catch(() => {});
        }
        // A preview on screen stays there: the document's new version is drawn once it is let go.
        const drawn = shown.current.scene;
        setState(current => ({ scene: drawn || scene, document, drawn: drawn ? shown.current.document : document, revision: document.version, busy: false, progress: null, error: null,
          empty: document.structure.instances.length === 0, update: update || held.current.update || null, ...build,
          previewing: drawn ? shown.current.url : null, sceneRevision: drawn ? current.sceneRevision : document.version,
          previewError: current.previewError }));
        held.current.update = update || held.current.update || null;
        previous = document;
        // A document as it stood (a share's) has no engine to wait on: this version is its only one.
        if (served.final) return;
        // The next version: the engine answers when a build lands or moves, else after its wait with this one.
        for (;;) {
          try {
            const asked = performance.now();
            const answer = await waitForXbfVersion(served.url, document.version, { signal, fetch: served.fetch, progress: counted });
            if (answer.progress !== null && answer.progress !== counted) {
              counted = answer.progress;
              build = { building: answer.building, failed: answer.failed };
              setState(current => ({ ...current, ...build }));
            }
            if (answer.version && answer.version !== document.version) { noticed = performance.now(); break; }
            const early = VERSION_PACE_MS - (performance.now() - asked);
            if (early > 0) await pause(early, signal);
          } catch (error) {
            if (signal.aborted || isAbortError(error)) throw error;
            // The engine went away (it was stopped, or a newer installation retired it): ask for it
            // again, which starts it, and read the document from it as it has it now.
            await pause(RETRY_MS, signal);
            served = await client.engineDocument(file, { signal, onProgress: imported });
            servedRef.current = served;
            noticed = performance.now();
            // An engine started afresh has heard of no build: its count starts again.
            counted = 0;
            build = { building: null, failed: null };
            break;
          }
        }
        setState(current => ({ ...current, busy: true }));
      }
    })().catch((error) => {
      if (signal.aborted || isAbortError(error)) return;
      setState(current => ({ ...current, busy: false, progress: null, error }));
    });
    return () => controller.abort();
  }, [client, file]);

  // ---- a preview of other values of the model's parameters, drawn in the document's place ----------------
  const ready = state.document !== null;
  useEffect(() => {
    if (!preview) {
      if (!shown.current.url) return undefined;
      // Let go: the document's own scene again, as it is now.
      show(null, null, null);
      setState(current => ({ ...current, scene: held.current.scene, drawn: held.current.document, previewing: null,
        sceneRevision: held.current.document?.version || current.revision, previewError: null }));
      return undefined;
    }
    const base = held.current.document;
    if (!base || shown.current.url === preview) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      // Every part the document or the preview on screen holds is kept: a value moved back finds its parts.
      const parts = new Map(base.parts);
      for (const [key, part] of shown.current.document?.parts || []) if (!parts.has(key)) parts.set(key, part);
      // The preview's bytes, its engine's what it knows of each parameter as the document's (the same model's worker).
      const live = { parameters: base.structure.parameters || null };
      const read = ({ signal: stop }) => readXbfSource(preview, { fetch: base.fetch, signal: stop }).then(found => ({ ...found, live }));
      const document = await loadXbfDocument({ ...servedRef.current, url: preview, read, final: true }, {
        previous: { source: base.source, structure: base.structure, look: base.look, lookKey: base.lookKey, parts }, signal });
      if (signal.aborted) { document.release(); return; }
      const scene = createXbfScene(THREE, document);
      // The preview it replaces goes, as an old version does; the document's own stays held for Reset.
      show(preview, scene, document);
      globalThis.__cadXbfLoad = { version: document.version, preview: true, ...document.load, core: servedRef.current?.core };
      setState(current => ({ ...current, scene, drawn: document, previewing: preview, sceneRevision: document.version, previewError: null }));
    })().catch((error) => {
      if (signal.aborted || isAbortError(error)) return;
      setState(current => ({ ...current, previewError: error }));
    });
    return () => controller.abort();
  }, [preview, ready]);
  return state;
}
