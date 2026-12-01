import { useCallback, useEffect, useRef, useState } from "react";
import { DOCUMENT_MISSING, DOCUMENT_MOVED } from "@cad/core/client";
import { finalForBytes, LONG_READ_MS, READ_STOPPED } from "../kit/status/pageRead.js";

/** What a document's load is before anything is said of it: a read. */
export const OPENING = Object.freeze({ phase: "read", label: "Opening document", done: 0, total: 0, determinate: false });
// How long a read whose failure was no word on its bytes waits before it is read once more.
const RETRY_MS = 1000;
// How many times in a row a document whose files moved while they were read is opened again before that is its failure.
const MOVES = 3;

const nameOf = file => String(file || "").split(/[\\/]/).pop();
const missing = error => error?.code === DOCUMENT_MISSING || Number(error?.status) === 404;
const pause = (ms, signal) => new Promise((resolve, reject) => {
  const timer = setTimeout(resolve, ms);
  signal.addEventListener("abort", () => { clearTimeout(timer); reject(signal.reason); }, { once: true });
});
const aborted = error => error?.name === "AbortError" || error?.code === 20;

const IDLE = Object.freeze({ document: null, value: null, version: "", busy: true, progress: null, failure: null, faulted: null,
  gone: false, build: null, previewing: null, previewValue: null, previewVersion: "", previewFailure: null });

/**
 * ONE document on screen, for every renderer: opened through its host's documents (`CadDocuments`, `@cad/core/client`:
 * a local engine's, a share's, files in hand -- the hook never knows which), read into what the renderer draws by its
 * type's reader (`read`), and followed as it changes (`CadDocument.watch`) -- with one load state (`DocumentLoad`,
 * below) whatever the type, which `documentAlert` (`kit/status/documentAlert.js`) says in the viewer's words.
 *
 * - **First read.** The document is opened (`documents.open(file)`) and read; until a value is on screen the load is
 *   `busy` with `progress` (the reader's phases; `opening` before them). A first read that runs past `LONG_READ_MS`
 *   says how long, and offers Stop (`progress.stop`): the read is ended, and the person may Retry.
 * - **A new version** (a `version` change heard) is opened and read behind the value on screen, with that value as
 *   the reader's `previous` (whatever it may reuse), and replaces it when it is ready: the old one is released
 *   (`release`) only then, so the view never blinks and the camera stays. The load is `updating` meanwhile.
 * - **Failure.** A first read's failure is the load's `failure` (nothing on screen). A later version that cannot be
 *   read ends nothing: the value on screen stays, `failure.version` says which version could not be read, and the hook
 *   waits for the one after it (the version that failed is not read again). A failure that is no word on the bytes
 *   (the reader stopped, the bytes did not arrive: not `finalForBytes`) reads them once more first. A file that moved
 *   while it was read (`code` `cad-document-moved`) has the document opened again, at once. `retry()` opens and reads
 *   it afresh, the value on screen kept meanwhile; an engine that comes back (`connection`) retries a failure that may
 *   pass on its own.
 * - **Gone.** A document no longer there (its open refused as missing, or a `gone` change) is `gone`, and `onGone` is
 *   told once: the host is asked to reload (the file viewer then says what became of the file). Should it come back,
 *   its next version is read as any is.
 * - **Build.** A backend that builds the document says its build (`CadDocument.build`, then `build` changes): `build`.
 * - **Refused.** A backend that would not watch it (`refused`, in its words) leaves its changes unheard: that is the
 *   load's `failure` (the value on screen kept), and Retry asks again.
 * - **Preview.** `preview` (a `CadDocument` the renderer was handed, a model at other values of its parameters) is
 *   read by the same reader, with the value on screen and the preview before it as `previous`, and drawn in the
 *   document's place (`drawn`) once it is ready; `null` puts the document's own value back. A preview is never the
 *   document: `value`, `version` and `document` stay the document's, and its new versions are read as ever, under it.
 *   One that cannot be read leaves what is drawn as it is (`previewFailure`).
 * - **Faults.** `adopt(value, document, { fail })` is told of each value as it goes on screen, and answers what to undo
 *   when it leaves; `fail(error)` says the value on screen broke after it was drawn (`faulted`: its reader's core
 *   lost it), which `retry()` reads afresh.
 *
 * A document that never changes (no `watch`: a share's, files in hand) is read once.
 *
 * @template T
 * @param {{ documents: import('@cad/core/client').CadDocuments | null | undefined, file: string,
 *   read: import('./document.js').DocumentReader<T>, release?: (value: T) => void,
 *   adopt?: ((value: T, document: import('@cad/core/client').CadDocument, actions: { fail(error: unknown): void }) => (() => void) | void) | null,
 *   preview?: import('@cad/core/client').CadDocument | null, opening?: object | null, onGone?: (() => void) | null }} options
 * @returns {import('./document.js').DocumentLoad<T>}
 */
export function useDocument({ documents, file, read, release = () => {}, adopt = null, preview = null, opening = OPENING, onGone = null }) {
  const [state, setState] = useState(() => ({ ...IDLE, progress: opening }));
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt(at => at + 1), []);
  // What the hook holds across reads and attempts: the value on screen and what to undo when it goes, the preview's.
  const held = useRef({ value: null, version: "", undo: null, previewValue: null, previewId: null, document: null, toldGone: false });
  const live = useRef(null);
  live.current = { read, release, adopt, onGone, opening, retry, failure: state.failure };

  const show = (value, version, document) => {
    const before = held.current;
    const undo = before.undo;
    held.current = { ...before, value, version, document, undo: null };
    undo?.();
    if (before.value !== null && before.value !== value) live.current.release(before.value);
    if (value !== null && live.current.adopt) {
      held.current.undo = live.current.adopt(value, document, {
        fail: error => { if (held.current.value === value) setState(current => ({ ...current, faulted: error })); },
      }) || null;
    }
  };
  const showPreview = (id, value, version) => {
    const before = held.current.previewValue;
    held.current = { ...held.current, previewId: id, previewValue: value };
    if (before !== null && before !== value) live.current.release(before);
    setState(current => ({ ...current, previewing: id, previewValue: value, previewVersion: version, previewFailure: null }));
  };
  // Everything held let go with the view.
  useEffect(() => () => {
    const { previewValue } = held.current;
    if (previewValue !== null) live.current.release(previewValue);
    show(null, "", null);
  }, []);

  useEffect(() => {
    if (!file) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    const name = nameOf(file);
    let unwatch = () => {};
    // The latest version heard and not yet read, the version that could not be read, and the one read once more.
    let heard = null;
    let failedVersion = null;
    let retried = null;
    let waking = null;
    const wake = () => { const resolve = waking; waking = null; resolve?.(); };
    const news = () => new Promise((resolve) => {
      waking = resolve;
      signal.addEventListener("abort", resolve, { once: true });
    });
    // Whether the document is near this device's memory as it is read (slower, and said so on a long read).
    let near = false;
    setState(current => ({ ...current, busy: true, failure: null, faulted: null, gone: false,
      progress: held.current.value !== null ? current.progress : current.progress || live.current.opening }));
    const started = performance.now();
    const stop = () => {
      controller.abort();
      setState(current => ({ ...current, busy: false, progress: null,
        failure: { error: Object.assign(new Error(`You stopped reading ${name}.`), { code: READ_STOPPED }), version: "", retryable: true, stopped: true } }));
    };
    const ticker = setInterval(() => {
      if (held.current.value !== null || signal.aborted) { clearInterval(ticker); return; }
      const ms = performance.now() - started;
      if (ms < LONG_READ_MS) return;
      setState(current => (current.value !== null || !current.busy ? current : {
        ...current, progress: { ...(current.progress || live.current.opening), elapsedMs: Math.round(ms), detail: `${Math.round(ms / 1000)} s`, nearMemory: near, stop } }));
    }, 1000);
    signal.addEventListener("abort", () => clearInterval(ticker), { once: true });
    const goneNow = () => {
      setState(current => ({ ...current, busy: false, progress: null, failure: null, gone: true }));
      if (held.current.toldGone) return;
      held.current.toldGone = true;
      live.current.onGone?.();
    };
    const follow = (document) => {
      unwatch();
      unwatch = document.watch?.((change) => {
        if (signal.aborted) return;
        if (change.type === "version") { heard = change.version; wake(); }
        else if (change.type === "gone") goneNow();
        else if (change.type === "build") setState(current => ({ ...current, build: change.build }));
        // The backend would not watch it: its changes go unheard, which is said (a Retry asks again).
        else if (change.type === "refused") {
          setState(current => ({ ...current, busy: false, failure: { error: Object.assign(new Error(change.error), { code: "cad-watch-refused" }),
            version: "", retryable: true, stopped: false } }));
        }
        // The engine came back: a failure that may pass on its own is tried again (its state is said again anyway).
        else if (change.type === "connection" && change.connected) {
          const failure = live.current.failure;
          if (failure?.retryable && !failure.stopped) live.current.retry();
        }
      }) || (() => {});
    };
    signal.addEventListener("abort", () => unwatch(), { once: true });

    (async () => {
      if (typeof documents?.open !== "function") throw new Error("This viewer cannot open a document: its host reads no document's files.");
      let document = null;
      let moves = 0;
      // Each attempt reads afresh, whatever is on screen (a Retry, a reader that broke).
      let force = true;
      for (;;) {
        if (!document || (heard && heard !== document.version)) {
          heard = null;
          document = await documents.open(file, { signal });
          if (signal.aborted) return;
          held.current.toldGone = false;
          follow(document);
          setState(current => ({ ...current, document: current.value === null ? document : current.document, gone: false, build: document.build ?? null }));
        }
        heard = null;
        if (force || document.version !== held.current.version) {
          force = false;
          let value;
          try {
            value = await live.current.read(document, {
              previous: held.current.value !== null ? [held.current.value] : [], signal,
              onProgress: (progress) => { if (held.current.value === null && !signal.aborted) setState(current => ({ ...current, progress })); },
              nearMemory: (flag) => { near = Boolean(flag); },
            });
          } catch (error) {
            if (signal.aborted || aborted(error)) throw error;
            // A file that moved while it was read: the document is opened again, and read at its version now.
            if (error?.code === DOCUMENT_MOVED && moves < MOVES) { moves += 1; document = null; force = true; continue; }
            if (held.current.value === null || missing(error)) throw error;
            // A failure that is no word on the bytes reads them once more.
            if (!finalForBytes(error) && retried !== document.version) {
              retried = document.version;
              await pause(RETRY_MS, signal);
              force = true;
              continue;
            }
            failedVersion = document.version;
            setState(current => ({ ...current, busy: false, failure: { error, version: document.version, retryable: !finalForBytes(error), stopped: false } }));
          }
          if (value !== undefined) {
            if (signal.aborted) { live.current.release(value); return; }
            moves = 0;
            failedVersion = null;
            show(value, document.version, document);
            clearInterval(ticker);
            setState(current => ({ ...current, document, value, version: document.version, busy: false, progress: null, failure: null, faulted: null }));
          }
        } else {
          setState(current => ({ ...current, busy: false }));
        }
        // A document that never changes has nothing to wait for.
        if (typeof document.watch !== "function") return;
        while (!signal.aborted && !(heard && heard !== held.current.version && heard !== failedVersion)) await news();
        if (signal.aborted) return;
        setState(current => ({ ...current, busy: true }));
      }
    })().catch((error) => {
      if (signal.aborted || aborted(error)) return;
      if (missing(error)) { goneNow(); return; }
      setState(current => ({ ...current, busy: false, progress: null,
        failure: { error, version: "", retryable: !finalForBytes(error), stopped: false } }));
    });
    return () => controller.abort();
  }, [documents, file, attempt]);

  // ---- a preview drawn in the document's place ----------------------------------------------------------------
  const ready = state.value !== null;
  useEffect(() => {
    if (!preview) {
      if (held.current.previewId === null) return undefined;
      showPreview(null, null, "");
      return undefined;
    }
    if (!ready || held.current.previewId === preview.id) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      // Everything held may be reused: a value moved back finds its parts.
      const previous = [held.current.value, held.current.previewValue].filter(value => value !== null);
      const value = await live.current.read(preview, { previous, signal, preview: true, onProgress: () => {}, nearMemory: () => {} });
      if (signal.aborted) { live.current.release(value); return; }
      showPreview(preview.id, value, preview.version);
    })().catch((error) => {
      if (signal.aborted || aborted(error)) return;
      setState(current => ({ ...current, previewFailure: error }));
    });
    return () => controller.abort();
  }, [preview, ready]);

  const drawn = state.previewing ? state.previewValue : state.value;
  return {
    document: state.document, value: state.value, version: state.version, busy: state.busy,
    updating: state.busy && state.value !== null, progress: state.value !== null ? null : state.progress,
    failure: state.failure, faulted: state.faulted, gone: state.gone, build: state.build,
    previewing: state.previewing, previewFailure: state.previewFailure, drawn,
    drawnVersion: state.previewing ? state.previewVersion : state.version, retry,
  };
}
