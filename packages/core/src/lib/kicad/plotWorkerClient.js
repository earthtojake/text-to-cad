/**
 * The KiCad reader, off the page's thread and held to a deadline: each plot is a request to a Worker of the reader
 * (`plotWorker.js`, started as every Worker of the shared packages is, `new Worker(new URL(...), { type: "module" })`,
 * which each host's build bundles: a file beside the page, or the CAD app's blob), one request at a time. A request
 * that runs past its deadline ends its Worker: the reader cannot be stopped inside, and a hostile project can make it
 * spin (a net class pattern that backtracks without end), so the Worker goes, the request is refused with
 * `KICAD_PLOT_STOPPED`, and the next one starts another. A request given up on (its signal) ends its Worker too. A
 * Worker that answered is kept for the next request, and let go after `KICAD_PLOT_IDLE_MS` with none.
 *
 * The deadline grows with the files' size (`kicadPlotDeadline`). Measured on this machine (Node 22, the reader as
 * the Worker runs it): a small board 13 ms, `pi_servo_hat` (0.3 MB) 105 ms, `twin_orbit` (0.9 MB) 0.6 s, a 6.2 MB
 * board 2.4 s (0.4 s a MB, the slowest per MB measured), and an 83 MB board 15 s. A slow device takes several times
 * that; the deadline is a minute and two seconds a MB more, five times the slowest rate measured on top of the
 * minute: an honest board of any size opens, and a spin is stopped within a minute or two.
 */
import { PlotError } from "./board.js";

/** The least time a plot may take before its Worker is ended, in milliseconds. */
export const KICAD_PLOT_DEADLINE_MS = 60_000;
/** And how much more each megabyte of the files gives it. */
export const KICAD_PLOT_MS_PER_MB = 2_000;
/** How long a Worker that answered is kept for the next request. */
export const KICAD_PLOT_IDLE_MS = 30_000;
/**
 * A plot whose Worker was ended at its deadline: its error's `code` (its `seconds`, the deadline it ran past), and the
 * kind of the failure record it carries (`failure`, as a request's refusal carries one), by which a page's alert says it.
 */
export const KICAD_PLOT_STOPPED = "kicad-plot-stopped";

/** A plot's deadline for files of `bytes` in all. */
export function kicadPlotDeadline(bytes) {
  return KICAD_PLOT_DEADLINE_MS + Math.ceil(Math.max(0, Number(bytes) || 0) / 2 ** 20) * KICAD_PLOT_MS_PER_MB;
}

const startWorker = () => new Worker(new URL("./plotWorker.js", import.meta.url), { type: "module" });

function abortError() {
  return typeof DOMException === "function" ? new DOMException("The operation was aborted.", "AbortError")
    : Object.assign(new Error("The operation was aborted."), { name: "AbortError" });
}

/** The error a Worker's refusal was, by its name: a `PlotError` stays one, so the page says it as the reader's. */
function refusalOf(error) {
  if (error?.name === "PlotError") return new PlotError(error.message);
  return Object.assign(new Error(error?.message || "The KiCad reader failed."), { name: error?.name || "Error" });
}

/**
 * The page's KiCad reader: `plot(request, { signal })` answers a request's payload (`plotFiles.js`'s
 * `plotKicadFiles`) from a Worker, or refuses it: the reader's `PlotError`, `KICAD_PLOT_STOPPED` at its deadline,
 * an AbortError when `signal` gives up on it.
 * @param {{ createWorker?: () => Worker, deadline?: (bytes: number) => number, idleMs?: number }} [options]
 *   `createWorker` and `deadline`: a test's stand-ins.
 */
export function createKicadPlotter({ createWorker = startWorker, deadline = kicadPlotDeadline, idleMs = KICAD_PLOT_IDLE_MS } = {}) {
  let spare = null;
  let spareTimer = null;
  let nextId = 1;
  let disposed = false;
  const take = () => {
    clearTimeout(spareTimer);
    const found = spare;
    spare = null;
    return found || createWorker();
  };
  const keep = (worker) => {
    if (disposed || spare) { worker.terminate(); return; }
    spare = worker;
    spareTimer = setTimeout(() => { if (spare === worker) { spare = null; worker.terminate(); } }, idleMs);
  };
  return {
    plot(request, { signal } = {}) {
      if (disposed) return Promise.reject(new Error("This KiCad reader has been closed."));
      if (signal?.aborted) return Promise.reject(abortError());
      const bytes = request.files.reduce((sum, [, file]) => sum + (file?.byteLength || 0), 0);
      const ms = deadline(bytes);
      let worker;
      try { worker = take(); } catch (error) {
        return Promise.reject(Object.assign(new Error(`This page cannot start the KiCad reader's Worker (${error?.message || error}).`), { cause: error }));
      }
      const id = nextId++;
      return new Promise((resolve, reject) => {
        let timer = null;
        const finish = (done, value, { kept = false } = {}) => {
          clearTimeout(timer);
          signal?.removeEventListener("abort", abort);
          worker.removeEventListener("message", answered);
          worker.removeEventListener("error", failed);
          if (kept) keep(worker); else worker.terminate();
          done(value);
        };
        const answered = (event) => {
          const message = event.data || {};
          if (message.id !== id) return;
          if (message.ok) finish(resolve, message.payload, { kept: true });
          else finish(reject, refusalOf(message.error), { kept: true });
        };
        const failed = (event) => {
          event?.preventDefault?.();
          finish(reject, new Error(`The KiCad reader stopped: ${event?.message || "its Worker failed"}.`));
        };
        const abort = () => finish(reject, abortError());
        worker.addEventListener("message", answered);
        worker.addEventListener("error", failed);
        signal?.addEventListener("abort", abort, { once: true });
        timer = setTimeout(() => {
          const seconds = Math.round(ms / 1000);
          const detail = `The KiCad reader did not finish within ${seconds} s, so it was stopped: this project's files may be too large for this device, or written so that reading them never ends.`;
          finish(reject, Object.assign(new Error(detail), { code: KICAD_PLOT_STOPPED, name: "PlotError", seconds,
            failure: { kind: KICAD_PLOT_STOPPED, operation: "plotting", seconds, detail } }));
        }, ms);
        try {
          // Cloned, never transferred: the files' bytes are their document's, which lends them.
          worker.postMessage({ type: "plot", id, request });
        } catch (error) {
          finish(reject, error);
        }
      });
    },
    dispose() {
      disposed = true;
      clearTimeout(spareTimer);
      spare?.terminate();
      spare = null;
    },
  };
}

let shared = null;
/** The page's one reader, made on its first plot: every host's documents share it. */
export function sharedKicadPlotter() {
  return shared || (shared = createKicadPlotter());
}
