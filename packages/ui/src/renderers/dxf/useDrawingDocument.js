/**
 * The drawing on screen: a `.dxf` read in the page as a kernel document is. The client says where it comes from
 * (`client.engineDocument`: its source, `CadEngineDocument`, with the page's view core: an engine's file, a share's,
 * a file in hand); the page reads its bytes and the view core draws them (`@cad/core`'s
 * `lib/drawing2d/drawingDocument.js`: `vc_open_dxf`, then `vc_drawing`), and the drawing is batched into paths once
 * (`prepareDrawing`). Nothing here parses DXF: what arrives is a flat list of five primitive shapes and text in
 * drawing coordinates, which is the whole of this renderer's input.
 *
 * Then it waits for the next version (the source's `next`, an engine's version route) about once a second, as a
 * kernel document's view does (`xbf/useXbfScene.js`): the file written again is read again, behind the drawing on
 * screen, which stays until the new one is ready. A later version that cannot be read ends nothing: the last good
 * drawing stays, `unread` says which version could not be read and why, and the page waits on for the one after it. A
 * failure that is no word on the bytes (the reader stopped, the bytes did not arrive) reads them once more first. A
 * first read's failure is the view's `error`. A document whose source has no `next` (a share's, a file's in hand) is
 * read once.
 *
 * A first read that runs long says how long, and offers Stop (`progress.stop`): the reader's Worker is ended, the
 * page stays as it is, and the person may Retry. Each Retry (`retry`) reads the drawing afresh.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { isAbortError } from "@cad/core/lib/renderAssetClient.js";
import { perfEnabled } from "@cad/core/lib/viewer/perfMarks.js";
import { prepareDrawing } from "@cad/core/lib/drawing2d/index.js";
import { earlierDrawing, loadDrawingDocument } from "@cad/core/lib/drawing2d/drawingDocument.js";
import { VIEW_CORE_UNREADABLE } from "@cad/core/lib/xbf/viewCore.js";
import { finalForBytes, goneFromEngine, LONG_READ_MS, READ_STOPPED } from "../kit/status/pageRead.js";

// How long a page waits before asking an engine that stopped answering again.
const RETRY_MS = 1000;
// The least time from one ask for the next version to the next.
const VERSION_PACE_MS = 1000;

const pause = (ms, signal) => new Promise((resolve, reject) => {
  const timer = setTimeout(resolve, ms);
  signal.addEventListener("abort", () => { clearTimeout(timer); reject(signal.reason); }, { once: true });
});

const nameOf = file => String(file || "").split(/[\\/]/).pop();

/** The drawing the core answered, batched; one this page cannot batch is refused as unreadable, final for its bytes. */
function prepared(document, file) {
  try {
    return prepareDrawing(document.payload);
  } catch (error) {
    throw Object.assign(new Error(`${nameOf(file) || "This drawing"} cannot be read in this page: ${error.message}`),
      { code: VIEW_CORE_UNREADABLE, cause: error });
  }
}

/**
 * @param {{ client: { engineDocument?: Function }, file: string }} options
 * @returns {{ drawing: object | null, document: object | null, error: unknown, loading: boolean, updating: boolean,
 *   progress: object | null, unread: { version: string, error: unknown } | null, retry: () => void }}
 *   `drawing`: the prepared drawing on screen (`prepareDrawing`); `document`: what it was read as (its version, its
 *   digest, its payload and how it was read); `loading`: nothing to show yet; `updating`: a later version read behind
 *   the one shown; `progress`: the loading line's, with Stop on a long first read.
 */
export function useDrawingDocument({ client, file }) {
  const [state, setState] = useState(() => ({ file, drawing: null, document: null, error: null, busy: true, progress: null, unread: null }));
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt(at => at + 1), []);
  const shown = useRef(null);
  useEffect(() => {
    if (!file) {
      setState({ file, drawing: null, document: null, error: new Error("This drawing has no file to read."), busy: false, progress: null, unread: null });
      return undefined;
    }
    const controller = new AbortController();
    const { signal } = controller;
    // A drawing of another file is never shown under this one's name.
    if (shown.current?.file !== file) shown.current = null;
    setState(current => ({ ...current, file, ...(shown.current ? {} : { drawing: null, document: null }), busy: true, error: null, unread: null,
      progress: null }));
    const started = performance.now();
    let near = false;
    const stop = () => {
      controller.abort();
      setState(current => ({ ...current, busy: false, progress: null,
        error: Object.assign(new Error(`You stopped reading ${nameOf(file)}.`), { code: READ_STOPPED }) }));
    };
    const ticker = setInterval(() => {
      if (shown.current || signal.aborted) { clearInterval(ticker); return; }
      const ms = performance.now() - started;
      if (ms < LONG_READ_MS) return;
      setState(current => (current.drawing || !current.busy ? current
        : { ...current, progress: { elapsedMs: Math.round(ms), detail: `${Math.round(ms / 1000)} s`, nearMemory: near, stop } }));
    }, 1000);
    signal.addEventListener("abort", () => clearInterval(ticker), { once: true });
    (async () => {
      if (typeof client?.engineDocument !== "function" && typeof client?.drawing === "function") {
        // A share an earlier release made holds the server's drawing, not the file: drawn as it is, once.
        const payload = earlierDrawing(await client.drawing(file, { signal }));
        if (signal.aborted) return;
        const document = { source: { doc: "", kind: "dxf" }, payload, version: "", digest: "", load: { cached: false } };
        const drawing = prepared(document, file);
        clearInterval(ticker);
        shown.current = { file, document };
        setState({ file, drawing, document, error: null, busy: false, progress: null, unread: null });
        return;
      }
      if (typeof client?.engineDocument !== "function") {
        throw new Error("This viewer cannot open a drawing: its host reads no document's file.");
      }
      let served = await client.engineDocument(file, { signal });
      let previous = shown.current?.document || null;
      let heard = null;
      let unread = null;
      let retriedVersion = null;
      for (;;) {
        let read = heard;
        let document = null;
        let drawing = null;
        try {
          document = await loadDrawingDocument(served, { signal,
            onRead: ({ version, bytes }) => { read = version || read; near = Boolean(served.core?.nearBudget?.(bytes, "dxf")); } });
          drawing = prepared(document, file);
        } catch (error) {
          if (!previous || signal.aborted || isAbortError(error) || goneFromEngine(error)) throw error;
          if (!finalForBytes(error) && read !== retriedVersion) {
            retriedVersion = read;
            await pause(RETRY_MS, signal);
            continue;
          }
          unread = { version: read || "", error };
          setState(current => ({ ...current, busy: false, unread }));
          if (!unread.version) await pause(RETRY_MS, signal);
          document = null;
        }
        if (signal.aborted) return;
        if (document) {
          clearInterval(ticker);
          shown.current = { file, document };
          // What the page did to show it, for a harness that asks (`__cadgenPerf`): the version, how it was read, and the
          // core that read it.
          if (perfEnabled()) globalThis.__cadDrawingLoad = { version: document.version, digest: document.digest, ...document.load, core: served.core };
          setState({ file, drawing, document, error: null, busy: false, progress: null, unread: null });
          previous = document;
          unread = null;
        }
        // A drawing as it stood (a share's, a file's in hand) has nothing to wait on.
        if (typeof served.next !== "function") return;
        const after = unread?.version || previous.version;
        for (;;) {
          try {
            const asked = performance.now();
            const answer = await served.next(after, { signal });
            if (answer.version && answer.version !== previous.version && answer.version !== unread?.version) {
              heard = answer.version;
              break;
            }
            const early = VERSION_PACE_MS - (performance.now() - asked);
            if (early > 0) await pause(early, signal);
          } catch (error) {
            if (signal.aborted || isAbortError(error)) throw error;
            // The engine went away: ask for it again, which starts it, and read the drawing as it has it now.
            await pause(RETRY_MS, signal);
            served = await client.engineDocument(file, { signal });
            heard = null;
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
  const current = state.file === file;
  const drawing = current ? state.drawing : null;
  const busy = !current || state.busy;
  return { drawing, document: current ? state.document : null, error: current ? state.error : null, loading: busy && !drawing,
    updating: busy && Boolean(drawing), progress: current ? state.progress : null, unread: current ? state.unread : null, retry };
}
