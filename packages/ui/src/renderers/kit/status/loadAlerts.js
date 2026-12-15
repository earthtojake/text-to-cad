// Alerts for a file that failed to load. Nothing here knows what kind of file it
// is: a renderer hands over the file's name, the error its loader raised and (when
// the transport classified it) the failure record.

// The viewport's card shows one title, an explanation with a next step, and the
// complete diagnostic on demand; `summary` is the alert's short name. Each is said in the
// language of the `t` a renderer hands over (English unless it does); the diagnostic in
// `details` stays English, as it is reported.
import { english } from "../../../i18n/core.js";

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
  // The service has not drawn this model (its store of a document's pieces answers 501: a hosted service a visitor
  // reads a document of before its owner's commit or page had it drawn, or one with no function that draws):
  // nothing failed, and nothing is the person's to retry or report.
  if (kind === "derived-not-offered") return { ...common, severity: "warning", summary: t("alert.notDrawn.summary"),
    title: t("alert.notDrawn.title"), message: t("alert.notDrawn.message"), recovery: t("alert.notDrawn.recovery"),
    reportable: false, reload: false };
  // A read the person stopped: nothing failed, and Retry reads it again.
  if (kind === "view-core-cancelled") return { ...common, severity: "warning", summary: t("alert.cancelled.summary"), title: t("alert.cancelled.title"),
    message: t("alert.cancelled.message", { file: fileRef }), recovery: t("alert.cancelled.recovery"), reportable: false, reload: true };
  // What its backend made of this document is no document's (`DOCUMENT_UNREADABLE`): the document is refused, every
  // other one stays as it is, and opening it again reads it afresh.
  if (kind === "view-core-unreadable") return { ...common, summary: t("alert.coreUnreadable.summary"), title: t("alert.coreUnreadable.title"),
    message: t("alert.coreUnreadable.message", { file: fileRef }), reason: detail, recovery: t("alert.coreUnreadable.recovery"),
    reload: true };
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

// A read's own refusals, said of a drawing (`documentAlert`'s `drawing`): each alert's name, and the words it has of
// its own for one.
const DRAWING_WORDS = Object.freeze({
  "view-core-cancelled": ["cancelled", ["title"]], "view-core-unreadable": ["coreUnreadable", ["summary", "title", "message"]],
});

/**
 * A document that would not load: `failureAlert`'s card, a read's own refusals (what its backend made of it is no
 * document's, a read stopped) said as such, and of a drawing in a drawing's words (`drawing`). A refusal that says
 * what it is itself (its `failure`: a request's, a reader's past its deadline) is said as that.
 */
function loadFailedAlert(fileRef, error, t, drawing) {
  const code = String(error?.code || "");
  const alert = failureAlert(fileRef, error?.message || error, error?.failure || (/^view-core-|^derived-not-offered$/.test(code) ? { kind: code } : undefined), false, t);
  const words = drawing ? DRAWING_WORDS[code] : null;
  if (!words) return alert;
  const [name, fields] = words;
  return { ...alert, ...Object.fromEntries(fields.map(field => [field, t(`alert.${name}.drawing${field[0].toUpperCase()}${field.slice(1)}`, { file: fileRef })])) };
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
 * one composer for every renderer, in this order -- the open or the first read failed (over a value on screen, a
 * card that can be put away); its last build failed; a value on screen lacking some of its parts (`partial`: the
 * family's own title, message and details); a later version that could not be read, the one on screen kept; nothing
 * to draw (`empty`), or a slicer's print file (`sliced`). A document gone says nothing: its host reloads. `name` is
 * the file as the view names it; `drawing` says it all of a drawing; `words` are a family's own for a failure said
 * over the value on screen (`kept(message)`, the message with what stays). A reader's refusal that says itself (its error's `alertIn(t)`: what was looked for and how to put it right, in `t`'s
 * words) is said in those words, over the card a failure has.
 * @param {{ value: unknown, failure: { error: any, version: string } | null, gone?: boolean,
 *   build?: { state: string, failure: object | null } | null, retry(): void }} load  A document's load (`useDocument`'s).
 * @param {{ name: string, t?: (key: string, params?: Record<string, unknown>) => string,
 *   drawing?: boolean, words?: { kept(message: string): string } | null, empty?: boolean, sliced?: boolean,
 *   partial?: { title: string, message: string, details?: string } | null }} options
 */
export function documentAlert(load, { name, t = english, drawing = false, words = null, empty = false, sliced = false,
  partial = null }) {
  const shown = load.value !== null && load.value !== undefined;
  const failure = load.failure;
  const error = failure?.error;
  if (load.gone) return null;
  if (failure && (!shown || !failure.version)) {
    const alert = typeof error?.alertIn === "function"
      ? { ...failureAlert(name, error.message, undefined, false, t), ...error.alertIn(t), reason: undefined } : loadFailedAlert(name, error, t, drawing);
    return shown ? { ...alert, blocking: false, message: words ? words.kept(alert.message) : t(drawing ? "alert.drawingStillShown" : "alert.modelStillShown", { message: alert.message }) } : alert;
  }
  // A value on screen that lacks some of its parts (one of its files would not read): said in the family's words.
  if (partial && shown) return { severity: "warning", kind: "partial", title: partial.title, message: partial.message,
    ...(partial.details ? { details: partial.details } : {}), blocking: false };
  // A later version that could not be read: the one on screen stays, and the view updates when a newer one reads.
  if (failure) return unreadVersionAlert(name, failure, t, load.retry);
  return sliced ? slicedFileAlert(name, t) : empty ? noGeometryAlert(name, t) : null;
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
