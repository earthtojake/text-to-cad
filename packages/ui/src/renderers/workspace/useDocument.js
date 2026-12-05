import { useCallback, useEffect, useRef, useState } from "react";
import { DOCUMENT_MISSING, DOCUMENT_MOVED } from "@cad/core/client";
import { finalForBytes, LONG_READ_MS, READ_STOPPED } from "../kit/status/pageRead.js";

/** What a document's load is before anything is said of it: a read. */
export const OPENING = Object.freeze({ phase: "read", label: "Opening document", done: 0, total: 0, determinate: false });
// How long a read whose failure was no word on its bytes waits before it is read once more.
const RETRY_MS = 1000;
// How many times in a row a document whose files moved while they were read is opened again at once; past it, it is
// read again at its next version (a build writing the file as it is read ends, and says so).
const MOVES = 3;
// Why a read was ended because a newer version was heard: it goes again, at the version the document is now.
const SUPERSEDED = "superseded";

const nameOf = file => String(file || "").split(/[\\/]/).pop();
const missing = error => error?.code === DOCUMENT_MISSING || Number(error?.status) === 404;
// A wait that ends with `signal` too: either way its listener goes, so a signal that outlives many waits keeps none.
const pause = (ms, signal) => new Promise((resolve, reject) => {
  const stop = () => { clearTimeout(timer); reject(signal.reason); };
  const timer = setTimeout(() => { signal.removeEventListener("abort", stop); resolve(); }, ms);
  signal.addEventListener("abort", stop, { once: true });
});

const IDLE = Object.freeze({ document: null, value: null, version: "", busy: true, progress: null, failure: null, faulted: null,
  gone: false, previewing: null, previewValue: null, previewVersion: "", previewFailure: null });

/**
 * ONE document on screen, for every renderer: opened through its host's documents (`CadDocuments`, `@cad/core/client`:
 * a local engine's, a share's, files in hand -- the hook never knows which), read into what the renderer draws by its
 * type's reader (`read`), and followed as it changes (`CadDocument.watch`) -- with one load state (`DocumentLoad`,
 * `document.ts`) whatever the type, which `documentAlert` (`kit/status/loadAlerts.js`) says in the viewer's words.
 *
 * - **First read.** The document is opened (`documents.open(file)`) and read; until a value is on screen the load is
 *   `busy` with `progress` (the reader's phases; `opening` before them). A first read that runs past `LONG_READ_MS`
 *   says how long, and offers Stop (`progress.stop`): the read is ended, and the person may Retry. A value the family
 *   already holds for the file (`initial`: a warm reopen) is drawn on the first render; the document is still opened,
 *   and read only where its version is not that value's.
 * - **A new version** (a `version` change heard) is opened and read behind the value on screen, with that value and
 *   its document as the reader's `previous` and `previousDocuments` (what it may reuse), and replaces it when it is
 *   ready. The value replaced is released (`release`) only once React has committed its replacement, so no frame
 *   draws a disposed one. A version heard while another is read ends that read (it would only be replaced) and the
 *   newest is opened and read: only the version heard last is drawn. The load is `updating` meanwhile.
 * - **Failure.** No failure ends the hook's following of the document: each is said (`failure`, with the version it
 *   was of) and the hook waits for the document's next news, which it reads as ever. A first read's failure is said
 *   with nothing on screen; a later version's over the value kept, the version that failed not read again. A failure
 *   that is no word on the bytes (the reader stopped, the bytes did not arrive: not `finalForBytes`) reads them once
 *   more first. A file that moved while it was read (`code` `cad-document-moved`) has the document opened again, at
 *   once, `MOVES` times in a row; then the next version heard is read. `retry()` opens and reads it afresh, the value
 *   on screen kept meanwhile; an engine that comes back (`connection`) retries a failure that may pass on its own.
 * - **Gone.** A document no longer there (its open or a read refused as missing, or a `gone` change) is `gone`, and
 *   `onGone` is told once: the host is asked to reload (the file viewer then says what became of the file). Should it
 *   come back, at any version, it is opened and read again.
 * - **Refused.** A backend that would not watch it (`refused`, in its words) leaves its changes unheard: that is the
 *   load's `failure` (the value on screen kept), until the next attempt (Retry) asks again; a read that lands meanwhile
 *   does not clear it.
 * - **Preview.** `preview` (a `CadDocument` the renderer was handed, a model at other values of its parameters) is
 *   read by the same reader, with the value on screen and the preview before it as `previous`, and drawn in the
 *   document's place (`drawn`) once it is ready; `null` puts the document's own value back. A preview is never the
 *   document: `value`, `version` and `document` stay the document's, and its new versions are read as ever, under it.
 *   One that cannot be read leaves what is drawn as it is (`previewFailure`).
 * - **What a value does after it is drawn.** `adopt(value, document, { fail, moved })` is told of each value as it
 *   goes on screen, and answers what to undo when it leaves. `fail(error)` says the value on screen broke after it was
 *   drawn (`faulted`: its reader's core lost it), which `retry()` reads afresh. `moved()` says a read the value made
 *   since (a sheet asked for later, a mesh read late) found its file moved or gone: the document is opened and read again.
 *
 * A document that never changes (no `watch`: a share's, files in hand) is read once.
 *
 * @template T
 * @param {import('./document.js').DocumentOptions<T>} options
 * @returns {import('./document.js').DocumentLoad<T>}
 */
export function useDocument({ documents, file, read, release = () => {}, adopt = null, preview = null, opening = OPENING, onGone = null,
  initial = null }) {
  // A value the family holds already, drawn on the first render: asked once.
  const [start] = useState(() => (typeof initial === "function" ? initial() : null) || null);
  const [state, setState] = useState(() => (start
    ? { ...IDLE, document: start.document, value: start.value, version: start.document.version, progress: null }
    : { ...IDLE, progress: opening }));
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt(at => at + 1), []);
  // What the hook holds across reads and attempts: the value on screen, its document and what to undo when it goes, the
  // preview's, the values to release once React has committed what replaced them, and the refusal heard this attempt.
  const held = useRef(null);
  if (held.current === null) {
    held.current = { value: start ? start.value : null, version: start ? start.document.version : "", document: start ? start.document : null,
      undo: null, previewValue: null, previewId: null, previewDocument: null, releases: [], refusal: null, toldGone: false,
      onMoved: () => {}, mounted: false };
  }
  const live = useRef(null);
  live.current = { read, release, adopt, onGone, opening, retry, failure: state.failure };

  const adoptNow = (value, document) => {
    const h = held.current;
    if (value === null || !live.current.adopt) return;
    h.undo = live.current.adopt(value, document, {
      fail: error => { if (held.current.value === value) setState(current => ({ ...current, faulted: error })); },
      moved: () => { if (held.current.value === value) held.current.onMoved(); },
    }) || null;
  };
  const show = (value, version, document) => {
    const h = held.current;
    const undo = h.undo;
    h.undo = null;
    undo?.();
    if (h.value !== null && h.value !== value) h.releases.push(h.value);
    h.value = value;
    h.version = version;
    h.document = document;
    adoptNow(value, document);
  };
  const showPreview = (id, value, version, document) => {
    const h = held.current;
    if (h.previewValue !== null && h.previewValue !== value) h.releases.push(h.previewValue);
    h.previewId = id;
    h.previewValue = value;
    h.previewDocument = document;
    setState(current => ({ ...current, previewing: id, previewValue: value, previewVersion: version, previewFailure: null }));
  };
  // Values replaced are released only after React committed their replacements: no frame is drawn of a disposed one.
  useEffect(() => {
    for (const value of held.current.releases.splice(0)) live.current.release(value);
  });
  // Everything held let go with the view (a remount, as Strict Mode makes, keeps it).
  useEffect(() => {
    held.current.mounted = true;
    return () => {
      held.current.mounted = false;
      queueMicrotask(() => {
        const h = held.current;
        if (h.mounted) return;
        const undo = h.undo;
        h.undo = null;
        undo?.();
        for (const value of [h.previewValue, h.value]) if (value !== null) h.releases.push(value);
        h.previewValue = null;
        h.value = null;
        for (const value of h.releases.splice(0)) live.current.release(value);
      });
    };
  }, []);

  useEffect(() => {
    if (!file) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    const h = held.current;
    const name = nameOf(file);
    // A value drawn from `initial` is read again only where its document's version moved; any other attempt reads afresh.
    let force = attempt > 0 || !start;
    if (h.value !== null && !h.undo) adoptNow(h.value, h.document);
    // A new attempt asks again what an earlier one was refused.
    h.refusal = null;
    let unwatch = () => {};
    let document = null;
    let needOpen = true;
    // The latest version heard and not yet read, the version that could not be read, the one read once more, how many
    // times in a row a read found its file moved, and whether the document was gone.
    let heard = null;
    let failedVersion = null;
    let retried = null;
    let moves = 0;
    let wasGone = false;
    // The read under way: the version it reads, and what ends it; and whether it was ended for a newer version.
    let reading = null;
    let superseded = false;
    let waking = null;
    const wake = () => { const resolve = waking; waking = null; resolve?.(); };
    // What the loop waits for (`news`): a version heard, its file moved, or the view gone, which wakes it through this
    // one listener, never one for each wait (they would stay on the view's signal for as long as it is on screen).
    signal.addEventListener("abort", wake, { once: true });
    const news = () => new Promise((resolve) => { waking = resolve; });
    h.onMoved = () => { needOpen = true; force = true; wake(); };
    // Whether the document is near this device's memory as it is read (slower, and said so on a long read).
    let near = false;
    // What each read reports through: made once, outside every read, so that whatever a read hands them to (a document
    // that keeps them) keeps no value read here.
    const readProgress = (progress) => {
      if (held.current.value === null && reading && !reading.controller.signal.aborted) setState(current => ({ ...current, progress }));
    };
    const nearMemory = (flag) => { near = Boolean(flag); };
    setState(current => ({ ...current, busy: true, failure: null, faulted: null, gone: false,
      progress: h.value !== null ? current.progress : current.progress || live.current.opening }));
    const started = performance.now();
    const stop = () => {
      controller.abort();
      clearInterval(ticker);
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
    signal.addEventListener("abort", () => { clearInterval(ticker); unwatch(); }, { once: true });
    const fail = (error, version) => {
      clearInterval(ticker);
      setState(current => ({ ...current, busy: false, progress: null, failure: { error, version, retryable: !finalForBytes(error), stopped: false } }));
    };
    const goneNow = () => {
      wasGone = true;
      clearInterval(ticker);
      setState(current => ({ ...current, busy: false, progress: null, failure: null, gone: true }));
      if (held.current.toldGone) return;
      held.current.toldGone = true;
      live.current.onGone?.();
    };
    const follow = (opened) => {
      unwatch();
      unwatch = opened.watch?.((change) => {
        if (signal.aborted) return;
        if (change.type === "version") {
          heard = change.version;
          // A read of another version would only be replaced: it ends, and the newest is read.
          if (reading && reading.version !== change.version) { superseded = true; reading.controller.abort(SUPERSEDED); }
          wake();
        } else if (change.type === "gone") goneNow();
        // The backend would not watch it: its changes go unheard, which is said until the next attempt asks again.
        else if (change.type === "refused") {
          const failure = { error: Object.assign(new Error(change.error), { code: "cad-watch-refused" }), version: "", retryable: true, stopped: false };
          held.current.refusal = failure;
          setState(current => ({ ...current, failure }));
        } else if (change.type === "connection" && change.connected) {
          // The engine came back: a failure that may pass on its own is tried again (its state is said again anyway).
          const failure = live.current.failure;
          if (failure?.retryable && !failure.stopped && failure !== held.current.refusal) live.current.retry();
        }
      }) || (() => {});
    };

    (async () => {
      if (typeof documents?.open !== "function") {
        fail(new Error("This viewer cannot open a document: its host reads no document's files."), "");
        return;
      }
      for (;;) {
        if (signal.aborted) return;
        try {
          if (needOpen || !document || wasGone || (heard && heard !== document.version)) {
            const asked = heard;
            const opened = await documents.open(file, { signal });
            if (signal.aborted) return;
            needOpen = false;
            // A version heard while it was opened stays heard (it is opened next), unless the document opened is that
            // one; the version it was opened for is let go either way (the backend answered what it has now).
            if (heard === opened.version || heard === asked) heard = null;
            if (opened !== document) follow(opened);
            // Back after it was gone, at whatever version: read again.
            if (wasGone) { wasGone = false; force = true; }
            document = opened;
            held.current.toldGone = false;
            setState(current => ({ ...current, document: current.value === null ? opened : current.document, gone: false }));
          }
          if (force || document.version !== held.current.version) {
            force = false;
            const ended = new AbortController();
            const end = () => ended.abort(signal.reason);
            signal.addEventListener("abort", end, { once: true });
            reading = { version: document.version, controller: ended };
            const h = held.current;
            let value;
            try {
              value = await live.current.read(document, {
                previous: h.value !== null ? [h.value] : [], previousDocuments: h.value !== null && h.document ? [h.document] : [],
                signal: ended.signal,
                onProgress: readProgress,
                nearMemory,
              });
            } finally {
              reading = null;
              signal.removeEventListener("abort", end);
            }
            if (signal.aborted) { live.current.release(value); return; }
            // Read, but a newer version was heard meanwhile: it is not drawn; the newest is.
            if (ended.signal.aborted) { superseded = false; live.current.release(value); needOpen = true; force = true; continue; }
            moves = 0;
            failedVersion = null;
            retried = null;
            show(value, document.version, document);
            clearInterval(ticker);
            const opened = document;
            setState(current => ({ ...current, document: opened, value, version: opened.version, busy: false, progress: null,
              failure: held.current.refusal, faulted: null }));
          } else {
            setState(current => ({ ...current, busy: false }));
          }
        } catch (error) {
          if (signal.aborted) return;
          // Ended for a newer version: the document as it is now is read.
          if (superseded) {
            superseded = false;
            needOpen = true;
            force = true;
            continue;
          }
          if (error?.code === DOCUMENT_MOVED && moves < MOVES) { moves += 1; needOpen = true; force = true; continue; }
          if (missing(error)) {
            goneNow();
          } else if (document && error?.code !== DOCUMENT_MOVED && !finalForBytes(error) && retried !== document.version
            && held.current.value !== null) {
            // A failure that is no word on the bytes reads them once more.
            retried = document.version;
            try { await pause(RETRY_MS, signal); } catch { return; }
            force = true;
            continue;
          } else {
            moves = 0;
            failedVersion = document?.version ?? null;
            fail(error, document?.version ?? "");
          }
        }
        // A document that never changes, or none opened, has nothing to wait for; one that changes waits for its news.
        if (typeof document?.watch !== "function") return;
        while (!signal.aborted && !needOpen && !(heard && (wasGone || (heard !== held.current.version && heard !== failedVersion)))) await news();
        if (signal.aborted) return;
        setState(current => ({ ...current, busy: true }));
      }
    })().catch((error) => {
      if (!signal.aborted) fail(error, "");
    });
    return () => controller.abort();
  }, [documents, file, attempt]);

  // ---- a preview drawn in the document's place ----------------------------------------------------------------
  const ready = state.value !== null;
  useEffect(() => {
    if (!preview) {
      if (held.current.previewId === null) return undefined;
      showPreview(null, null, "", null);
      return undefined;
    }
    if (!ready || held.current.previewId === preview.id) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      // Everything held may be reused: a value moved back finds its parts.
      const h = held.current;
      const previous = [h.value, h.previewValue].filter(value => value !== null);
      const previousDocuments = [h.document, h.previewDocument].filter((document, at) => [h.value, h.previewValue][at] !== null);
      const value = await live.current.read(preview, { previous, previousDocuments, signal, preview: true, onProgress: () => {}, nearMemory: () => {} });
      if (signal.aborted) { live.current.release(value); return; }
      showPreview(preview.id, value, preview.version, preview);
    })().catch((error) => {
      if (signal.aborted || error?.name === "AbortError") return;
      setState(current => ({ ...current, previewFailure: error }));
    });
    return () => controller.abort();
  }, [preview, ready]);

  const drawn = state.previewing ? state.previewValue : state.value;
  return {
    document: state.document, value: state.value, version: state.version, busy: state.busy,
    updating: state.busy && state.value !== null, progress: state.value !== null ? null : state.progress,
    failure: state.failure, faulted: state.faulted, gone: state.gone,
    previewing: state.previewing, previewFailure: state.previewFailure, drawn,
    drawnVersion: state.previewing ? state.previewVersion : state.version, retry,
  };
}
