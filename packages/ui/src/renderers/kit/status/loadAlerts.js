// Alerts for a file that failed to load. Nothing here knows what kind of file it
// is: a renderer hands over the file's name, the error its loader raised and (when
// the transport classified it) the failure record.

// The viewport's card shows one title, an explanation with a next step, and the
// complete diagnostic on demand; `summary` is the alert's short name. Each is said in the
// language of the `t` a renderer hands over (English unless it does); the diagnostic in
// `details` stays English, as it is reported.
import { english } from "../../../i18n/core.js";
import { isProgressEvent, progressKey } from "./progressEvent.js";

export function isViewerServiceFailure(failure, detail) {
  const kind = String(failure?.kind || "").toLowerCase();
  return ["service", "worker", "daemon", "broker", "status", "timeout"].includes(kind) || /\b(?:artifact|model) (?:worker|broker)\b|\bworker unavailable\b|\bservice unavailable\b|artifact request failed|lost its protocol|no cold retry|no unaccounted retry/i.test(detail);
}

// The client names each request's operation by a token (`@cad/core/client`'s `request`):
// a sentence says it in words, the details keep the token. A token this kit has no words for (a
// family's own read) is the file being loaded; an operation already in words is said as it is,
// the kit's own two by their keys.
const OPERATION_KEYS = Object.freeze({
  "engine-document": "alert.op.loadingModel", catalog: "alert.op.lookingUpFile", folder: "alert.op.readingFolder",
  search: "alert.op.searchingFolder", server: "alert.op.reachingViewer",
  "preparing display assets": "alert.op.preparingAssets", "loading geometry": "alert.op.loadingGeometry",
});
const operationWords = (operation, t) => OPERATION_KEYS[operation] ? t(OPERATION_KEYS[operation])
  : /\s/.test(operation) ? operation : t("alert.op.loadingFile");

export function failureAlert(fileRef, error, failure, compile = false, t = english) {
  const detail = String(failure?.detail || error || "").trim();
  let kind = failure?.kind || (/^(Failed to fetch|Load failed|NetworkError.*|network failed)$/i.test(detail)
    ? "network" : compile ? "compile" : "mesh");
  if (isViewerServiceFailure(failure, detail)) {
    kind = "service";
  }
  const operation = failure?.operation || (compile ? "preparing display assets" : "loading geometry");
  const diagnostics = [
    `File: ${fileRef}`, `Operation: ${operation}`,
    failure?.url && `Request: ${failure.method || "GET"} ${failure.url}`,
    failure?.status && `HTTP status: ${failure.status}`,
    detail
  ].filter(Boolean).join("\n");
  const common = { severity: "error", kind, details: diagnostics };
  if (kind === "network") return {
    ...common, summary: t("alert.network.summary"), title: t("alert.network.title"),
    message: t("alert.network.message", { operation: operationWords(operation, t), file: fileRef }),
    ...(failure?.method === "POST" ? {
      recovery: t("alert.network.recoveryPost")
    } : {}),
    reload: true
  };
  if (kind === "service") return {
    ...common, summary: t("alert.service.summary"), title: t("alert.prepareFailed"),
    message: ["status", "timeout"].includes(failure?.kind)
      ? t("alert.service.noResponse")
      : t("alert.service.unfinished"),
    recovery: t("alert.service.recovery"),
    reload: true
  };
  // The page reads a kernel document itself, by the view core (WebAssembly in a Worker): a browser that
  // cannot run it, or a document larger than it has memory for, is the person's to act on, never an issue to report.
  if (kind === "view-core-unavailable" || kind === "view-core-too-large") {
    const name = kind === "view-core-unavailable" ? "viewCore" : "tooLarge";
    return { ...common, summary: t(`alert.${name}.summary`), title: t(`alert.${name}.title`),
      message: t(`alert.${name}.message`, { file: fileRef }), reason: detail, recovery: t(`alert.${name}.recovery`),
      reportable: false, reload: kind === "view-core-too-large" };
  }
  // A read the person stopped: nothing failed, and Retry reads it again.
  if (kind === "view-core-cancelled") return { ...common, severity: "warning", summary: t("alert.cancelled.summary"), title: t("alert.cancelled.title"),
    message: t("alert.cancelled.message", { file: fileRef }), recovery: t("alert.cancelled.recovery"), reportable: false, reload: true };
  // The view core failed on this document alone (it trapped on its bytes, or its Worker stopped: a deadline passed, or
  // the Worker ended): the document is refused, every other one stays as it is, and opening it again reads it afresh.
  if (kind === "view-core-unreadable" || kind === "view-core-stopped") {
    const name = kind === "view-core-unreadable" ? "coreUnreadable" : "coreStopped";
    return { ...common, summary: t(`alert.${name}.summary`), title: t(`alert.${name}.title`),
      message: t(`alert.${name}.message`, { file: fileRef }), reason: detail, recovery: t(`alert.${name}.recovery`),
      reload: true };
  }
  // The page's KiCad reader ran past its deadline and its Worker was ended (`@cad/core`'s `lib/kicad/plotWorkerClient.js`):
  // the project's files are too large for this device, or written so that reading them never ends.
  if (kind === "kicad-plot-stopped") return { ...common, summary: t("alert.plotStopped.summary"), title: t("alert.plotStopped.title"),
    message: t("alert.plotStopped.message", { file: fileRef, seconds: failure?.seconds ?? "" }), reason: detail,
    recovery: t("alert.plotStopped.recovery"), reload: true };
  // The engine may not read the file (`code: "unreadable"`), so nothing is known about its contents:
  // on Windows, another program holding it, or saving, syncing or scanning it, or an account that
  // may not read it. The person's to free, and no issue of CAD's to report.
  if (failure?.payload?.code === "unreadable") return {
    ...common, summary: t("alert.unreadable.summary"), title: t("alert.unreadable.title"),
    message: t("alert.unreadable.message", { file: fileRef }),
    reason: detail,
    recovery: t("alert.unreadable.recovery"),
    reportable: false,
    reload: true
  };
  if (kind === "http" || kind === "response") return {
    ...common, summary: t("alert.request.summary"), title: t("alert.request.title"),
    message: failure?.status
      ? t("alert.request.status", { status: failure.status, operation: operationWords(operation, t), file: fileRef })
      : t("alert.request.unexpected", { operation: operationWords(operation, t), file: fileRef }),
    reason: detail,
    recovery: t("alert.request.recovery"),
    reload: true
  };
  return {
    ...common, summary: t(compile || kind === "compile" ? "alert.compile.summary" : "alert.load.summary"),
    title: t(compile || kind === "compile" ? "alert.prepareFailed" : "alert.load.title"),
    message: t(compile || kind === "compile" ? "alert.compile.message" : "alert.load.message", { file: fileRef }),
    reason: detail || t("alert.noDiagnostic"),
    recovery: compile || kind === "compile"
      ? t("alert.compile.recovery")
      : t("alert.load.recovery"),
    reload: true
  };
}

// The view core's refusals of a drawing, said of a drawing (`documentAlert`'s `drawing`): each alert's name, and the
// words it has of its own for one.
const DRAWING_WORDS = Object.freeze({
  "view-core-unavailable": ["viewCore", ["summary", "title"]], "view-core-too-large": ["tooLarge", ["summary", "title"]],
  "view-core-cancelled": ["cancelled", ["title"]], "view-core-unreadable": ["coreUnreadable", ["summary", "title", "message"]],
  "view-core-stopped": ["coreStopped", ["title", "message"]],
});

// A KiCad board's and schematic's own words for what a document's are said in (`documentAlert`'s `kicad`): its
// catalog unread, and a failure over the one on screen.
const KICAD_WORDS = Object.freeze({
  board: { open: "board.text.couldn_t_open_the_board", kept: "board.text.message_the_existing_board_remains_visible" },
  schematic: { open: "schematic.text.couldn_t_open_the_schematic", kept: "schematic.text.message_the_existing_schematic_remains_visible" },
});

/**
 * A document that would not load: `failureAlert`'s card, the page's readers' own refusals (the view core's: a browser
 * that cannot run it, a document too large for it, a read stopped; the KiCad reader's past its deadline, with its
 * `seconds`) said as such, and of a drawing in a drawing's words (`drawing`).
 */
function loadFailedAlert(fileRef, error, t, drawing) {
  const code = String(error?.code || "");
  const own = /^view-core-/.test(code) ? { kind: code } : code === "kicad-plot-stopped" ? { kind: code, operation: "plotting", seconds: error.seconds } : undefined;
  const alert = failureAlert(fileRef, error?.message || error, error?.failure || own, false, t);
  const words = drawing ? DRAWING_WORDS[code] : null;
  if (!words) return alert;
  const [name, fields] = words;
  return { ...alert, ...Object.fromEntries(fields.map(field => [field, t(`alert.${name}.drawing${field[0].toUpperCase()}${field.slice(1)}`, { file: fileRef })])) };
}

/**
 * The card of a view whose frame refuses the reader (an app host's that allows no WebAssembly): why, in one sentence,
 * the file's picture where the host keeps one, and the host's way to the browser where it offers one.
 */
function frameBlockedAlert(t, { drawing, picture, reason, openInBrowser }) {
  return { severity: "error", kind: "status", title: t(drawing ? "alert.frameBlocked.drawingTitle" : "alert.frameBlocked.title"),
    message: t(drawing ? "alert.frameBlocked.drawingMessage" : "alert.frameBlocked.message"),
    ...(drawing ? { reason } : { picture }), reportable: false, reload: false,
    ...(openInBrowser ? { action: { label: t("home.openBrowser"), onInvoke: openInBrowser } } : {}) };
}

/**
 * A slicer's print file, which holds a print's instructions and no model (`documentAlert`'s `sliced`): nothing to draw,
 * and nothing broken to retry or report.
 */
function slicedFileAlert(fileRef, t) {
  return { severity: "warning", reportable: false, summary: t("alert.sliced.summary"), title: t("alert.sliced.title"),
    message: t("alert.sliced.message", { file: fileRef }), recovery: t("alert.sliced.recovery") };
}

/**
 * THE alert of a document's load (`useDocument`'s `DocumentLoad`), as `useRendererShell` and the flat frame take it:
 * one composer for every renderer, in this order -- a frame that refuses the reader; the catalog unread with nothing on
 * screen; the open or the first read failed (over a value on screen, a card that can be put away); its last build
 * failed; a value on screen lacking some of its parts (`partial`: the family's own title, message and details); a
 * later version that could not be read, the one on screen kept; the reader of the value on screen broken
 * since; nothing to draw (`empty`), or a slicer's print file (`sliced`). A document gone says nothing: its host
 * reloads. `name` is the file as the view names it; `drawing` says it all of a drawing, `kicad` (`board`, `schematic`)
 * its opening and a failure over the one on screen of a KiCad board or schematic; `picture` and `openInBrowser`
 * are what a refused frame offers. A reader's refusal that says itself (its error's `alertIn(t)`: what was looked for
 * and how to put it right, in `t`'s words) is said in those words, over the card a failure has.
 * @param {{ value: unknown, failure: { error: any, version: string } | null, faulted?: unknown, gone?: boolean,
 *   build?: { state: string, failure: object | null } | null, retry(): void }} load  A document's load (`useDocument`'s).
 * @param {{ name: string, t?: (key: string, params?: Record<string, unknown>) => string, catalogError?: unknown,
 *   drawing?: boolean, kicad?: "board" | "schematic" | null, empty?: boolean, sliced?: boolean, picture?: string | null,
 *   openInBrowser?: (() => void) | null, partial?: { title: string, message: string, details?: string } | null }} options
 */
export function documentAlert(load, { name, t = english, catalogError = null, drawing = false, kicad = null, empty = false, sliced = false,
  picture = null, openInBrowser = null, partial = null }) {
  const shown = load.value !== null && load.value !== undefined;
  const failure = load.failure;
  const error = failure?.error;
  const words = KICAD_WORDS[kicad] || null;
  if (error?.blocked && !shown) return frameBlockedAlert(t, { drawing, picture, reason: String(error.message || ""), openInBrowser });
  if (catalogError && !shown) return {
    severity: "error", kind: "status", title: t(words?.open || (drawing ? "alert.openDrawingFailed" : "alert.openModelFailed")),
    message: t("alert.catalogFailed"), recovery: t("alert.catalogRecovery"), details: String(catalogError), reload: true
  };
  if (load.gone) return null;
  if (failure && (!shown || !failure.version)) {
    const alert = typeof error?.alertIn === "function"
      ? { ...failureAlert(name, error.message, undefined, false, t), ...error.alertIn(t), reason: undefined } : loadFailedAlert(name, error, t, drawing);
    return shown ? { ...alert, blocking: false, message: t(words?.kept || (drawing ? "alert.drawingStillShown" : "alert.modelStillShown"), { message: alert.message }) } : alert;
  }
  if (load.build?.state === "failed" && load.build.failure) return buildFailedAlert(name, load.build.failure, shown, t);
  // A value on screen that lacks some of its parts (one of its files would not read): said in the family's words.
  if (partial && shown) return { severity: "warning", kind: "partial", title: partial.title, message: partial.message,
    ...(partial.details ? { details: partial.details } : {}), blocking: false };
  // A later version that could not be read: the one on screen stays, and the view updates when a newer one reads.
  if (failure) return unreadVersionAlert(name, failure, t, load.retry);
  // The reader of the value on screen failed after it was drawn: what it answers has gone until a Retry.
  if (load.faulted && shown) return coreFailedAlert(name, load.faulted, load.retry, t);
  return sliced ? slicedFileAlert(name, t) : empty ? noGeometryAlert(name, t) : null;
}

/**
 * The file's last build failed (`failed`: the engine's record of it -- the model, its error and the
 * stage it reached, its last progress event): over a model on screen, the last version that built,
 * the card is no block and can be put away; the error is said, and held whole in the details (the
 * stage in English, as the details are). The view updates by itself when a build succeeds, so there
 * is nothing to retry here.
 *
 * The engine says whether the error is a mistake in CAD's own code (`reportable`, the daemon's
 * `_reportable`: what telemetry counts as a crash of a build). One that is not -- the model's own
 * code, a library it called, the kernel refusing an operation, CAD refusing what the model gave --
 * is the model's to correct, and is no issue of the project's to report (`reportable: false`). A
 * record that does not say (an engine before it) is reportable, as every failure was.
 * @param {string} fileRef
 * @param {{ model?: string, error?: string, reportable?: boolean, progress?: { kind?: string, stage?: string, detail?: string } | null }} failed
 * @param {boolean} hasModel  A version of the file is on screen.
 * @param {(key: string, params?: Record<string, unknown>) => string} [t]
 */
export function buildFailedAlert(fileRef, failed, hasModel, t = english) {
  const error = String(failed?.error || "").trim() || t("alert.build.noDiagnostic");
  const reached = isProgressEvent(failed?.progress) ? english(progressKey(failed.progress)) : "";
  const stage = [reached, failed?.progress?.detail].filter(Boolean).join(" · ");
  const details = [`File: ${fileRef}`, failed?.model && `Model: ${failed.model}`, stage && `Stage: ${stage}`,
    "Operation: building the model", error].filter(Boolean).join("\n");
  // What was raised, the traceback's last line; the traceback itself is in the details.
  const raised = error.split("\n").map(line => line.trim()).filter(Boolean).at(-1);
  return {
    severity: "error", kind: "build", details, reason: raised,
    summary: t(hasModel ? "alert.update.summary" : "alert.build.summary"),
    title: t(hasModel ? "alert.update.title" : "alert.build.title"),
    message: hasModel ? t("alert.update.message") : t("alert.build.message", { file: fileRef }),
    recovery: t(failed?.reportable === true ? "alert.build.recoveryInternal" : "alert.build.recovery"),
    ...(failed?.reportable === false ? { reportable: false } : {}),
    ...(hasModel ? { blocking: false } : {})
  };
}

/**
 * A later version of the file that could not be read in the page (`unread`: its version and the error), said over the
 * version on screen, which stays: the view updates by itself when a newer one reads.
 */
export function unreadVersionAlert(fileRef, unread, t = english, onRetry = null) {
  const error = unread?.error;
  const reason = String(error?.message || error || "").trim();
  const details = [`File: ${fileRef}`, unread?.version && `Version: ${unread.version}`, "Operation: reading the latest version",
    error?.code && `Code: ${error.code}`, reason].filter(Boolean).join("\n");
  return {
    severity: "error", kind: "unread-version", details, reason,
    summary: t("alert.unreadVersion.summary"), title: t("alert.unreadVersion.title"),
    message: t("alert.unreadVersion.message", { file: fileRef }), recovery: t("alert.unreadVersion.recovery"),
    blocking: false, ...(onRetry ? { action: { label: t("alert.retry"), onInvoke: onRetry } } : {})
  };
}

/**
 * The page's reader of the document on screen failed after it was drawn (`error`: why): the model stays, picks have no
 * measurements, and `onRetry` reads it afresh. Never blocking.
 */
export function coreFailedAlert(fileRef, error, onRetry, t = english) {
  const reason = String(error?.message || error || "").trim();
  return { severity: "error", kind: "core-failed", reason, blocking: false,
    details: [`File: ${fileRef}`, "Operation: answering a pick", error?.code && `Code: ${error.code}`, reason].filter(Boolean).join("\n"),
    summary: t("alert.coreFailed.summary"), title: t("alert.coreFailed.title"), message: t("alert.coreFailed.message", { file: fileRef }),
    ...(onRetry ? { action: { label: t("alert.retry"), onInvoke: onRetry } } : {}) };
}

/** The file is listed, loading raised nothing, and nothing came out of it. */
export function noGeometryAlert(fileRef, t = english) {
  return {
    severity: "error",
    summary: t("alert.empty.summary"),
    title: t("alert.empty.title"),
    message: t("alert.empty.message", { file: fileRef }),
    recovery: t("alert.empty.recovery"),
    reload: true
  };
}
