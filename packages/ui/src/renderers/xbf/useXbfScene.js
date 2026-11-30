import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { isDocumentId } from "@cad/core/lib/cadRefs.js";
import { isAbortError } from "@cad/core/lib/renderAssetClient.js";
import { perfEnabled } from "@cad/core/lib/viewer/perfMarks.js";
import { loadXbfDocument } from "@cad/core/lib/xbf/xbfDocument.js";
import { createXbfScene } from "@cad/core/lib/xbf/xbfScene.js";
import { VIEW_CORE_STOPPED, VIEW_CORE_TOO_LARGE, VIEW_CORE_UNAVAILABLE, VIEW_CORE_UNREADABLE } from "@cad/core/lib/xbf/viewCore.js";

/** A read the person stopped (the loading line's Stop): its error's `code`. */
export const READ_STOPPED = "view-core-cancelled";
// How long a first read runs before the loading line says how long it has, and offers Stop.
const LONG_READ_MS = 10_000;

/**
 * Whether a read's failure is final for the bytes it read: the core trapped on them or answered what is no document's
 * (`VIEW_CORE_UNREADABLE`), they need more memory than this device lets the reader take (`VIEW_CORE_TOO_LARGE`), or
 * this page cannot run the reader at all (`VIEW_CORE_UNAVAILABLE`). Anything else -- the reader stopped (a deadline,
 * its Worker lost), the bytes did not arrive, the engine answered an error -- may read on another try.
 */
export const finalForBytes = error => [VIEW_CORE_UNREADABLE, VIEW_CORE_TOO_LARGE, VIEW_CORE_UNAVAILABLE].includes(error?.code);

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
 * The client says where the document comes from (`client.engineDocument`: its source, `CadEngineDocument`, with the
 * page's view core); the page reads its bytes (`read`) and derives its structure and every part's buffer in
 * the browser (`loadXbfDocument`) and builds the scene (`createXbfScene`, the builder a snapshot calls too).
 * Each version read of a file (not a model) is counted for its Recents row (`changeRecents`'s `count`: its
 * part occurrences, of the version its bytes are). Then it waits for the next version (the source's `next`, an
 * engine's version route), about once a second: a
 * build that rewrites the document, or a STEP written again, answers at once, and the new version
 * is read with the old one as `previous`, so only the parts the edit changed are meshed and every
 * other part keeps its buffer and the geometry already uploaded. The new scene replaces the old when
 * it is ready, so the old one stays on screen meanwhile and the camera stays where it is. The same
 * wait hears the document's build: a build writing it answers with each stage it reaches
 * (`building`), and one that fails with its error (`failed`), until another begins or one succeeds.
 *
 * A later version that cannot be read (the view core refused its bytes, or they did not arrive) ends nothing: the
 * last good scene stays on screen, `unread` says which version could not be read and why, and the page waits on for
 * the one after it, which it reads as ever (the version that failed is not read again). A first read's failure is
 * the view's `error`.
 *
 * A document whose source has no `next` (a share's, a file's in hand: the document as it stood, with no engine
 * behind it) is read once, and nothing waits on a next version of it.
 *
 * A model's preview (`preview`: what the client answered a page's look at other values of its parameters
 * with, `client.previewModelParameters`'s `preview`: its id and its bytes' `read`) is drawn in the document's place
 * as it lands: its `.xbf` read as a
 * version's is, with the document and the preview before it as `previous`, so only the parts the values changed
 * are meshed, and swapped in when it is ready, the camera where it is and nothing said of a build (none is the
 * document's). It is never the document: `document` and `revision` stay the document's (its exports, its
 * slices, its tab's values), and the document's next version is read as ever, under the preview. `preview`
 * null puts the document's own scene back. One that cannot be read (the engine let it go) leaves the scene
 * as it is (`previewError`).
 *
 * @param {{ client: { engineDocument?: Function }, file: string,
 *   preview?: { id: string, read: (options?: { signal?: AbortSignal }) => Promise<{ bytes: Uint8Array, version: string }> } | null }} options
 * @returns {{ scene: object | null, document: object | null, drawn: object | null, revision: string, busy: boolean, progress: object | null,
 *   error: unknown, empty: boolean, update: { version: string, fetched: number, kept: number, ms: number } | null,
 *   building: object | null, failed: { model?: string, error?: string, reportable?: boolean, progress?: object | null } | null,
 *   previewing: string | null, sceneRevision: string, previewError: unknown, unread: { version: string, error: unknown } | null }}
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
    building: null, failed: null, previewing: null, sceneRevision: "", previewError: null, unread: null, coreFailed: null });
  // Each Retry reads the document afresh (the effect again, the scene on screen kept meanwhile).
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt(at => at + 1), []);

  const held = useRef({ scene: null, document: null });
  // The preview drawn in the document's place, while there is one: its id, scene and document.
  const shown = useRef({ id: null, scene: null, document: null });
  // The client's answer for the document now (its source, its view core): a preview is read by the same core.
  const servedRef = useRef(null);
  const adopt = (scene, document) => {
    const previous = held.current;
    held.current = { ...held.current, scene, document };
    // The old scene first, then its document: parts the new version kept stay held by it.
    previous.scene?.dispose();
    previous.document?.release();
  };
  const show = (id, scene, document) => {
    const previous = shown.current;
    shown.current = { id, scene, document };
    previous.scene?.dispose();
    previous.document?.release();
  };
  useEffect(() => () => { show(null, null, null); adopt(null, null); }, []);
  useEffect(() => {
    if (!file) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    setState(current => ({ ...current, busy: true, progress: current.scene ? current.progress : openingProgress(file), error: null, building: null, failed: null, unread: null,
      coreFailed: null }));
    // A first read that runs long says how long, and offers to stop it: the reader's Worker is ended (`viewCore.js`), the
    // page stays as it is, and the person may leave or Retry.
    const started = performance.now();
    // Whether the document read now runs close to this device's memory (slower, and said so).
    let near = false;
    const stop = () => {
      controller.abort();
      setState(current => ({ ...current, busy: false, progress: null,
        error: Object.assign(new Error(`You stopped reading ${String(file).split(/[\\/]/).pop()}.`), { code: READ_STOPPED }) }));
    };
    const ticker = setInterval(() => {
      if (held.current.scene || signal.aborted) { clearInterval(ticker); return; }
      const ms = performance.now() - started;
      if (ms < LONG_READ_MS) return;
      setState(current => (current.scene || !current.busy ? current : {
        ...current, progress: { ...(current.progress || openingProgress(file)), elapsedMs: Math.round(ms),
          detail: `${Math.round(ms / 1000)} s`, nearMemory: near, stop } }));
    }, 1000);
    signal.addEventListener("abort", () => clearInterval(ticker), { once: true });
    // The engine's word on its import of the file, while the page has nothing on screen: each frame
    // is the loading line (a STEP's reader parsing it, then its parts collected, counted).
    const imported = frame => { if (!held.current.scene) setState(current => ({ ...current, progress: frame })); };
    let unlisten = () => {};
    signal.addEventListener("abort", () => unlisten(), { once: true });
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
      // The version last heard of, and the one that could not be read, if one could not: it is not read again, and the
      // next wait is answered by the one after it.
      let heard = null;
      let unread = null;
      // The version read again once already, for a failure that was no word on its bytes.
      let retriedVersion = null;
      for (;;) {
        let read = heard;
        let document;
        try {
          document = await loadXbfDocument(served, {
            previous, signal,
            onRead: ({ version, bytes }) => { read = version || read; near = Boolean(served.core?.nearBudget?.(bytes, served.kind === "step" ? "step" : "xbf")); },
            onProgress: ({ phase, done, total }) => {
              if (!previous && phase === "geometry") setState(current => ({ ...current, progress: { phase: "geometry", label: "Loading parts", done, total, determinate: true } }));
            }
          });
        } catch (error) {
          // A later version that cannot be read (the core refused it, its file did not read) ends nothing: the last
          // good scene stays, the page says the new version could not be read, and it waits on for the next. A
          // first read's failure, one the engine no longer holds (404) and an abort are the view's, as ever.
          if (!previous || signal.aborted || isAbortError(error) || goneFromEngine(error)) throw error;
          // A failure that is no word on the bytes (the reader stopped, the bytes did not arrive) reads them once more.
          if (!finalForBytes(error) && read !== retriedVersion) {
            retriedVersion = read;
            await pause(RETRY_MS, signal);
            continue;
          }
          unread = { version: read || "", error };
          setState(current => ({ ...current, busy: false, unread }));
          // A version the page never learnt the name of is not asked after at once: the engine would answer it again.
          if (!unread.version) await pause(RETRY_MS, signal);
        }
        if (document && signal.aborted) { document.release(); return; }
        if (document) {
          const scene = createXbfScene(THREE, document);
          const update = noticed === null ? null : {
            version: document.version, fetched: document.load.fetched.length, kept: document.load.kept.length,
            ms: Math.round(performance.now() - noticed)
          };
          adopt(scene, document);
          clearInterval(ticker);
          // The reader of the document on screen failing later (a pick it trapped on, stopped twice) is said, with Retry.
          unlisten();
          unlisten = document.onCoreFailure?.(error => !signal.aborted && setState(current => ({ ...current, coreFailed: error }))) || (() => {});
          // What the page did to show it, for a harness that asks (`__cadgenPerf`, as it asks for the performance
          // measures: the browser suite, a measurement), never otherwise: what it read, meshed and took from the
          // browser's cache, its tree's name, and the core that did it (its Workers, and `memory()`).
          if (perfEnabled()) {
            globalThis.__cadXbfLoad = { version: document.version, name: document.structure.tree?.name ?? document.structure.name ?? "",
              ...document.load, core: served.core, ready: document.ready };
          }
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
            previewing: drawn ? shown.current.id : null, sceneRevision: drawn ? current.sceneRevision : document.version,
            previewError: current.previewError, unread: null }));
          held.current.update = update || held.current.update || null;
          previous = document;
          unread = null;
        }
        // A document as it stood (a share's, a file's in hand) has nothing to wait on: this version is its only one.
        if (typeof served.next !== "function") return;
        // The version waited past: the one that could not be read where one could not, else the one on screen.
        const after = unread?.version || previous.version;
        // The next version: the engine answers when a build lands or moves, else after its wait with this one.
        for (;;) {
          try {
            const asked = performance.now();
            const answer = await served.next(after, { signal, progress: counted });
            if (answer.progress !== null && answer.progress !== counted) {
              counted = answer.progress;
              build = { building: answer.building, failed: answer.failed };
              setState(current => ({ ...current, ...build }));
            }
            if (answer.version && answer.version !== previous.version && answer.version !== unread?.version) {
              heard = answer.version;
              noticed = performance.now();
              break;
            }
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
            heard = null;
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
  }, [client, file, attempt]);

  // ---- a preview of other values of the model's parameters, drawn in the document's place ----------------
  const ready = state.document !== null;
  useEffect(() => {
    if (!preview) {
      if (!shown.current.id) return undefined;
      // Let go: the document's own scene again, as it is now.
      show(null, null, null);
      setState(current => ({ ...current, scene: held.current.scene, drawn: held.current.document, previewing: null,
        sceneRevision: held.current.document?.version || current.revision, previewError: null }));
      return undefined;
    }
    const base = held.current.document;
    if (!base || shown.current.id === preview.id) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      // Every part the document or the preview on screen holds is kept: a value moved back finds its parts.
      const parts = new Map(base.parts);
      for (const [key, part] of shown.current.document?.parts || []) if (!parts.has(key)) parts.set(key, part);
      // The preview's bytes, its engine's what it knows of each parameter as the document's (the same model's worker).
      const live = { parameters: base.structure.parameters || null };
      const read = ({ signal: stop } = {}) => preview.read({ signal: stop }).then(found => ({ ...found, live }));
      const { doc, kind, name, core } = servedRef.current;
      const document = await loadXbfDocument({ doc, kind, name, core, read }, { previous: { structure: base.structure, parts }, signal });
      if (signal.aborted) { document.release(); return; }
      const scene = createXbfScene(THREE, document);
      // The preview it replaces goes, as an old version does; the document's own stays held for Reset.
      show(preview.id, scene, document);
      if (perfEnabled()) globalThis.__cadXbfLoad = { version: document.version, preview: true, ...document.load, core: servedRef.current?.core };
      setState(current => ({ ...current, scene, drawn: document, previewing: preview.id, sceneRevision: document.version, previewError: null }));
    })().catch((error) => {
      if (signal.aborted || isAbortError(error)) return;
      setState(current => ({ ...current, previewError: error }));
    });
    return () => controller.abort();
  }, [preview, ready]);
  return { ...state, retry };
}
